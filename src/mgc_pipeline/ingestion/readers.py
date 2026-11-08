from __future__ import annotations

import csv
import hashlib
import io
import json
import stat
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Iterator

import openpyxl

from ..errors import IngestionError
from ..models import SourceTable

SUPPORTED = {".csv", ".tsv", ".xlsx", ".json", ".zip"}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "outputs", "research", ".pytest_cache", "build", "dist"}
MAX_BYTES = 256 * 1024 * 1024
MAX_MEMBERS = 2000
MAX_ROWS = 500_000


def discover(paths: Iterable[str | Path], exclude: Iterable[Path] = ()) -> list[Path]:
    excluded = {p.resolve() for p in exclude}
    result: set[Path] = set()
    for value in paths:
        path = Path(value).expanduser().resolve()
        if not path.exists():
            raise IngestionError(f"Input does not exist: {path}")
        if path.is_file():
            if path not in excluded:
                result.add(path)
            continue
        import os
        for root, directories, files in os.walk(path, followlinks=False):
            directories[:] = sorted(d for d in directories if d not in SKIP_DIRS and not Path(root, d).is_symlink())
            for name in files:
                item = Path(root, name)
                if item.suffix.lower() in SUPPORTED and not name.startswith(("~$", "._")) and not item.is_symlink() and item.resolve() not in excluded:
                    result.add(item)
    return sorted(result)


def _flatten(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in obj.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict) and value:
            nested = _flatten(value, name)
            if set(nested) & set(result):
                raise IngestionError(f"JSON path collision: {name}")
            result.update(nested)
        else:
            if name in result:
                raise IngestionError(f"JSON path collision: {name}")
            result[name] = value
    return result


def _json_tables(value: Any, path: str = "$") -> Iterator[tuple[str, list[Any]]]:
    if isinstance(value, list):
        yield path, value
    elif isinstance(value, dict):
        def contains_table(item: Any) -> bool:
            if isinstance(item, list):
                return bool(item) and all(isinstance(row, dict) for row in item)
            return isinstance(item, dict) and any(contains_table(v) for v in item.values())
        arrays = [(k, v) for k, v in value.items() if contains_table(v)]
        if not arrays:
            yield path, [value]
            return
        for key, item in arrays:
            yield from _json_tables(item, f"{path}.{key}")
        table_keys = {k for k, _ in arrays}
        scalars = {k: v for k, v in value.items() if k not in table_keys}
        if not arrays or scalars:
            yield path, [scalars if arrays else value]
    else:
        yield path, [{"value": value}]


def read_tables(path: Path, *, max_bytes: int = MAX_BYTES) -> Iterator[SourceTable]:
    if path.stat().st_size > max_bytes:
        raise IngestionError(f"Input exceeds {max_bytes} byte limit: {path}")
    try:
        yield from _read(str(path), path.read_bytes(), max_bytes, 0, {"remaining": max_bytes})
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError(f"Cannot read {path}: {exc}") from exc


def _read(name: str, data: bytes, budget: int, depth: int, limits: dict[str, int]) -> Iterator[SourceTable]:
    suffix = Path(name).suffix.lower()
    digest = hashlib.sha256(data).hexdigest()
    if suffix == ".zip":
        if depth >= 3:
            raise IngestionError(f"ZIP nesting limit exceeded: {name}")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            expanded = sum(x.file_size for x in infos)
            if len(infos) > MAX_MEMBERS or expanded > limits["remaining"]:
                raise IngestionError(f"ZIP expansion limit exceeded: {name}")
            limits["remaining"] -= expanded
            if len({x.filename for x in infos}) != len(infos):
                raise IngestionError(f"Duplicate ZIP member names: {name}")
            for info in sorted(infos, key=lambda x: x.filename):
                member = PurePosixPath(info.filename.replace("\\", "/"))
                if member.is_absolute() or ".." in member.parts or ":" in member.parts[0] or stat.S_ISLNK(info.external_attr >> 16):
                    raise IngestionError(f"Unsafe ZIP member: {info.filename}")
                if info.is_dir() or "__MACOSX" in member.parts or member.name.startswith("._"):
                    continue
                full = name + "!" + info.filename
                if member.suffix.lower() not in SUPPORTED:
                    yield SourceTable(full, "", digest, [], {"status": "unsupported_archive_member", "bytes": info.file_size})
                    continue
                yield from _read(full, archive.read(info), budget, depth + 1, limits)
    elif suffix in {".csv", ".tsv"}:
        encoding = "utf-8-sig"
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            encoding = "utf-16"
        try:
            content = data.decode(encoding)
        except UnicodeDecodeError as exc:
            raise IngestionError(f"Unknown text encoding in {name}; convert to UTF-8 or UTF-16") from exc
        try:
            dialect = csv.Sniffer().sniff(content[:32768], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel_tab if suffix == ".tsv" else csv.excel
        reader = csv.reader(io.StringIO(content, newline=""), dialect)
        rows = []
        last_line = 0
        for row in reader:
            rows.append((last_line + 1, row))
            last_line = reader.line_num
            if len(rows) > MAX_ROWS:
                raise IngestionError(f"Row limit exceeded in {name}")
        yield SourceTable(name, "", digest, rows, {"encoding": encoding, "delimiter": dialect.delimiter, "row_number_basis": "physical start line"})
    elif suffix == ".xlsx":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            expanded = sum(x.file_size for x in z.infolist())
            if expanded > limits["remaining"] or len(z.infolist()) > MAX_MEMBERS:
                raise IngestionError(f"XLSX expansion limit exceeded: {name}")
            limits["remaining"] -= expanded
        workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
        cache = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in workbook:
                if sheet.max_row and sheet.max_row > MAX_ROWS:
                    raise IngestionError(f"Row limit exceeded in {name}!{sheet.title}")
                rows, formulas = [], {}
                for i, (cells, cached) in enumerate(zip(sheet.iter_rows(), cache[sheet.title].iter_rows()), 1):
                    values = []
                    for cell, result in zip(cells, cached):
                        if cell.data_type == "f":
                            formulas[cell.coordinate] = {"formula": cell.value, "cached_value": result.value}
                            values.append(result.value)
                        else:
                            value = cell.value
                            # Excel numeric cells formatted as fixed-width IDs retain zero padding.
                            fmt = cell.number_format
                            if isinstance(value, (int, float)) and fmt and set(fmt) == {"0"} and len(fmt) > 1 and float(value).is_integer():
                                value = str(int(value)).zfill(len(fmt))
                            values.append(value)
                    if any(v is not None for v in values):
                        rows.append((i, values))
                yield SourceTable(name, sheet.title, digest, rows, {"visibility": sheet.sheet_state, "formulas": formulas, "row_number_basis": "Excel row"})
        finally:
            workbook.close()
            cache.close()
    elif suffix == ".json":
        value = json.loads(data.decode("utf-8-sig"))
        for table_name, records in _json_tables(value):
            if len(records) > MAX_ROWS:
                raise IngestionError(f"JSON row limit exceeded: {name}")
            flattened = [_flatten(x) if isinstance(x, dict) else {"value": x} for x in records]
            columns = list(dict.fromkeys(k for r in flattened for k in r))
            rows = [(0, columns)] + [(i, [r.get(k) for k in columns]) for i, r in enumerate(flattened, 1)]
            yield SourceTable(name, table_name, digest, rows, {"row_number_basis": "1-based array item; sheet is JSON path"})
    else:
        yield SourceTable(name, "", digest, [], {"status": "unsupported_file", "bytes": len(data)})
