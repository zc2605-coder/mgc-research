"""Portable Python workbook export with a lossless JSON companion."""
from __future__ import annotations

import json
import os
import math
import tempfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.utils import get_column_letter

from ..errors import PipelineError
from ..models import Database, TABLE_COLUMNS, dumps


def check_destination(path: Path, force: bool = False) -> None:
    if path.suffix.lower() != ".xlsx":
        raise PipelineError("Workbook output must use .xlsx")
    for target in (path, path.with_suffix(".json")):
        if target.exists() and not force:
            raise PipelineError(f"Output exists: {target}. Choose a new name; --force explicitly replaces it.")


def export(db: Database, path: Path, *, force: bool = False) -> None:
    check_destination(path, force)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    body_font = Font(name="Arial", size=10)
    body_alignment = Alignment(vertical="top", wrap_text=True)
    for table, columns in TABLE_COLUMNS.items():
        rows = db.tables[table]
        headers = list(columns) + sorted({k for r in rows for k in r} - set(columns))
        sheet = workbook.create_sheet(table)
        sheet.append(headers)
        sheet.freeze_panes = "C2"
        sheet.sheet_view.showGridLines = False
        widths = {}
        for header in headers:
            width = 34 if header.endswith("_id") or header.endswith("_ids") else 26
            if header == "source_hash":
                width = 68
            if header in {"canonical_name", "question", "message", "source_file", "source_url", "raw_values", "supporting_text", "details", "attributes", "value", "raw_value"}:
                width = 56
            widths[header] = max(width, min(36, len(header)+2))
        for i, row in enumerate(rows):
            values = []
            for key in headers:
                value = row.get(key)
                if isinstance(value, (dict, list, tuple)):
                    value = dumps(value)
                if isinstance(value, Decimal):
                    # Excel's 15-digit numeric precision cannot represent arbitrary decimals.
                    value = float(value) if len(value.as_tuple().digits) <= 15 else str(value)
                limit = 240 if key in {"raw_values", "metadata", "mapping", "attributes", "details", "related_ids", "unmapped_columns"} else 700
                if isinstance(value, str) and (value.startswith("@json:") or len(value) > limit or any(ord(c) < 32 and c not in "\t\n\r" for c in value)):
                    value = f"@json:{table}:{i}:{key}"
                values.append(value)
            sheet.append(values)
            for cell in sheet.iter_rows(min_row=i+2, max_row=i+2, max_col=len(headers)):
                for item in cell:
                    if isinstance(item.value, str):
                        item.data_type = "s"
                    item.font = body_font
                    item.alignment = body_alignment
                    if isinstance(item.value, (int, float)) and not isinstance(item.value, bool):
                        item.number_format = "#,##0" if float(item.value).is_integer() else "#,##0.########"
            lines = max((sum(max(1, math.ceil(len(line)/(widths[key]-3))) for line in str(value or "").split("\n")) for key, value in zip(headers, values)), default=1)
            sheet.row_dimensions[i+2].height = min(240, max(26, lines*14+6))
        for j, header in enumerate(headers, 1):
            cell = sheet.cell(1, j)
            cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="243B53")
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            sheet.column_dimensions[get_column_letter(j)].width = widths[header]
        sheet.row_dimensions[1].height = 32
        sheet.auto_filter.ref = sheet.dimensions
        if "review_state" in headers:
            col = get_column_letter(headers.index("review_state") + 1)
            validation = DataValidation(type="list", formula1='"draft,researcher_checked,peer_checked,approved,unresolved"', allow_blank=False)
            validation.errorTitle = "Review state"
            validation.error = "Choose a documented review state. Human verification is required."
            validation.showErrorMessage = True
            sheet.add_data_validation(validation)
            validation.add(f"{col}2:{col}{max(2,len(rows)+1)}")
    workbook.properties.title = "Mapping Global China research integration"
    workbook.properties.description = "Automated draft observations. Source verification and approval remain human-reviewed. Full raw values are retained in the JSON companion."
    workbook.properties.creator = "mgc-pipeline"
    # Stage both files before replacing destinations. No input file is edited.
    with tempfile.TemporaryDirectory(prefix=".mgc-export-", dir=path.parent) as temp:
        staged_xlsx, staged_json = Path(temp)/path.name, Path(temp)/path.with_suffix(".json").name
        staged_json.write_text(dumps({"schema_version": "1", "tables": db.tables}), encoding="utf-8")
        workbook.save(staged_xlsx)
        workbook.close()
        os.replace(staged_json, path.with_suffix(".json"))
        os.replace(staged_xlsx, path)


def read_output(path: Path) -> Database:
    if path.suffix.lower() == ".json":
        content = json.loads(path.read_text(encoding="utf-8"))
        if content.get("schema_version") != "1":
            raise PipelineError("Unsupported output schema version")
        db = Database()
        db.tables.update(content["tables"])
        return db
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=False)
    db = Database()
    companion = None
    try:
        missing_sheets = set(TABLE_COLUMNS) - set(workbook.sheetnames)
        if missing_sheets:
            raise PipelineError(f"Not a complete pipeline workbook; missing {sorted(missing_sheets)}")
        for name in TABLE_COLUMNS:
            iterator = workbook[name].iter_rows(values_only=True)
            headers = list(next(iterator))
            if not set(TABLE_COLUMNS[name]) <= set(headers):
                raise PipelineError(f"Missing required columns in {name}")
            for values in iterator:
                if not any(v is not None for v in values):
                    continue
                row = dict(zip(headers, values))
                for key, value in row.items():
                    if isinstance(value, str) and value.startswith("@json:"):
                        if companion is None:
                            if not path.with_suffix(".json").exists():
                                raise PipelineError("JSON companion required for long source values")
                            companion = json.loads(path.with_suffix(".json").read_text())
                        _, table, index, field = value.split(":", 3)
                        if table != name or field != key:
                            raise PipelineError("Invalid JSON companion reference")
                        row[key] = companion["tables"][table][int(index)][field]
                    elif isinstance(value, str) and value[:1] in {"[", "{"}:
                        try:
                            row[key] = json.loads(value)
                        except json.JSONDecodeError:
                            pass
                db.add(name, row)
    finally:
        workbook.close()
    return db
