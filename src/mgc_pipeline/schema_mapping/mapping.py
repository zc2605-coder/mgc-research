from __future__ import annotations

import fnmatch
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ..errors import ConfigurationError
from ..missing import missing, text
from ..models import Record, SourceRow, SourceTable


def normalize(value: Any) -> str:
    return re.sub(r"[^\w]+", "_", unicodedata.normalize("NFKC", str(value)).casefold()).strip("_")


ALIASES: dict[str, list[str]] = {
    "facility_name": ["facility", "facility_name", "mine_name", "mine", "project_name", "asset_name", "mining_site"],
    "complex_id": ["complex_id", "asset_complex_id"], "complex_name": ["complex_name", "asset_complex"],
    "facility_id": ["facility_id", "mine_id", "site_id"],
    "entity_name": ["entity_name", "company", "company_name", "organization", "organization_name", "legal_name"],
    "entity_id": ["entity_id", "company_id", "organization_id"],
    "entity_type": ["entity_type", "organization_type"], "jurisdiction": ["jurisdiction", "country_of_incorporation"],
    "operator": ["operator", "operator_name"], "operator_id": ["operator_id"],
    "owner": ["owner", "shareholder", "equity_holder"], "ownership_pct": ["ownership_pct", "ownership_percent", "ownership_percentage", "equity_percentage", "ownership_%"],
    "country": ["country", "host_country", "country_of_activity"],
    "mineral": ["mineral", "minerals", "commodity", "transition_minerals"],
    "product": ["product", "products"], "stage": ["stage", "production_stage"],
    "facility_type": ["facility_type", "asset_type"], "latitude": ["latitude", "lat"], "longitude": ["longitude", "lon", "lng", "long"],
    "coordinate_precision": ["coordinate_precision", "location_precision", "precision"],
    "transaction_id": ["transaction_id", "loan_id"], "parent_id": ["parent_id", "parent_transaction_id"],
    "loan_event_id": ["loan_event_id", "event_id"], "tranche": ["tranche", "loan_event_tranche"],
    "borrower": ["borrower", "borrower_acquirer", "recipient", "direct_receiving_agencies"], "lender": ["lender", "seller_lender", "financier", "funding_agencies"],
    "amount": ["amount", "loan_amount", "transaction_amount"], "currency": ["currency", "original_currency"],
    "amount_type": ["amount_type"], "transaction_type": ["transaction_type"],
    "amount_scope": ["amount_scope"], "price_basis": ["price_basis"],
    "date": ["date", "commitment_date", "transaction_date"],
    "source_url": ["source_url", "url", "evidence_url", "all_source_urls"],
    "source_record_id": ["source_record_id", "record_id"], "source_record_aliases": ["source_record_aliases"],
    "source_date": ["source_date", "publication_date"], "page_section": ["page_section", "page", "section", "page_section_reference"],
    "effective_date": ["effective_date", "valid_from"], "end_date": ["end_date", "valid_to"],
    "observation_date": ["observation_date", "accessed", "access_date"],
    "review_state": ["review_state", "review_status"], "researcher": ["researcher"], "reviewer": ["reviewer"],
    "missing_code": ["missing_code"], "aliases": ["aliases", "alias"],
    "relationship_id": ["relationship_id"], "relationship_type": ["relationship_type", "relation_type"],
    "subject_id": ["subject_id", "source_id"], "object_id": ["object_id", "target_id"],
    "subject_name": ["subject_name"], "object_name": ["object_name"], "subject_type": ["subject_type"], "object_type": ["object_type"],
    "value": ["value"], "denominator": ["denominator"], "direct_or_indirect": ["direct_or_indirect"],
    "claim_id": ["claim_id", "evidence_id"], "field": ["field", "claim_field"],
    "supporting_text": ["supporting_text", "supporting_summary", "short_supporting_passage", "fact", "supports"],
    "evidence_ids": ["evidence_ids", "evidence_id_s"], "issue_id": ["issue_id", "item_id", "task_id"],
    "question": ["question", "question_task", "issue", "action"], "status": ["status"],
    "owner_person": ["owner_person", "assignee"], "next_action": ["next_action"], "due_date": ["due_date"],
    "hours": ["hours"], "search_attempts": ["search_attempts"], "blocker": ["blocker"],
}


@dataclass
class Config:
    profiles: list[Record]

    @classmethod
    def load(cls, paths: list[str | Path] | None = None) -> "Config":
        root = Path(__file__).resolve().parents[1] / "config" / "datasets"
        files = sorted(root.glob("*.yaml"))
        for path in paths or []:
            p = Path(path)
            files.extend(sorted(p.glob("*.yaml")) if p.is_dir() else [p])
        profiles: dict[str, Record] = {}
        for file in files:
            try:
                data = yaml.safe_load(file.read_text())
            except (OSError, yaml.YAMLError) as exc:
                raise ConfigurationError(f"Cannot load YAML {file}: {exc}") from exc
            if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not isinstance(data.get("tables", {}), dict):
                raise ConfigurationError(f"Profile {file} requires id and a tables mapping")
            if not isinstance(data.get("match", {}), dict):
                raise ConfigurationError(f"Invalid match in {file}")
            for plan in data.get("tables", {}).values():
                if not isinstance(plan, dict):
                    raise ConfigurationError(f"Table plans must be mappings: {file}")
                if "review_state" in plan.get("defaults", {}) and plan["defaults"]["review_state"] != "draft":
                    raise ConfigurationError("Configuration cannot promote review state")
            profiles[data["id"]] = data
        return cls(list(profiles.values()))

    def plan(self, table: SourceTable) -> Record:
        matches = []
        filename = Path(table.source_file.split("!")[-1]).name
        for profile in self.profiles:
            pattern = profile.get("match", {}).get("filename", "__disabled__")
            if fnmatch.fnmatchcase(filename.casefold(), str(pattern).casefold()):
                matches.append(profile)
        if len(matches) > 1:
            raise ConfigurationError(f"Multiple profiles match {filename}: {[p['id'] for p in matches]}")
        base: Record = {"namespace": normalize(filename.rsplit(".", 1)[0]), "profile": "auto"}
        if matches:
            profile = matches[0]
            base.update({k: v for k, v in profile.items() if k not in {"tables", "match", "id"}})
            base["profile"] = profile["id"]
            selected = [p for key, p in profile.get("tables", {}).items() if key != "*" and fnmatch.fnmatchcase(table.source_sheet, key)]
            if len(selected) > 1:
                raise ConfigurationError(f"Overlapping table rules: {filename}!{table.source_sheet}")
            base.update(profile.get("tables", {}).get("*", {}))
            if selected:
                base.update(selected[0])
        return base


@dataclass
class PreparedRow:
    source: SourceRow
    values: Record
    mapping: Record
    plan: Record
    kind: str


def _kind(columns: set[str], sheet: str) -> str:
    name = normalize(sheet)
    if "row_type" in columns:
        return "mixed"
    if "issue" in name or "task" in name or "question_task" in columns:
        return "task"
    if "claim_id" in columns or "evidence_id" in columns or name == "evidence":
        return "evidence"
    if "relationship_type" in columns or "relationship_id" in columns:
        return "relationship"
    if "entity_id" in columns or name == "entities":
        return "entity"
    if "transaction_id" in columns or "loan_event_id" in columns or "loan_amount" in columns or ("amount" in columns and "lender" in columns):
        return "transaction"
    if "facility_id" in columns or "facility_name" in columns or "mine_name" in columns or "mining_site" in columns or "project_name" in columns:
        return "facility"
    return "unmapped"


def infer_type(values: list[Any]) -> str:
    present = [v for v in values if not missing(v)]
    if not present:
        return "empty"
    if all(isinstance(v, bool) for v in present):
        return "boolean"
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in present):
        return "number"
    if all(re.fullmatch(r"\d{4}-\d\d-\d\d(?:T.*)?", str(v)) for v in present):
        return "date"
    if all(str(v).startswith(("http://", "https://")) for v in present):
        return "url"
    return "text_or_mixed"


def transform(raw: Record, spec: Any) -> Any:
    if isinstance(spec, str):
        return raw.get(normalize(spec))
    if not isinstance(spec, dict):
        raise ConfigurationError(f"Invalid field mapping {spec!r}")
    if "literal" in spec:
        return spec["literal"]
    value = raw.get(normalize(spec.get("column", "")))
    if missing(value):
        return spec.get("default")
    if "split" in spec:
        parts = str(value).split(spec["split"])
        index = spec.get("index", 0)
        value = parts[index].strip() if -len(parts) <= index < len(parts) else None
    if value is not None and "regex" in spec:
        match = re.search(spec["regex"], str(value))
        value = match.group(spec.get("group", 1)) if match else None
    if "map" in spec:
        value = spec["map"].get(text(value), spec.get("default"))
    return value


def prepare(table: SourceTable, config: Config) -> tuple[list[PreparedRow], Record]:
    plan = config.plan(table)
    if not table.rows:
        return [], {"source_file": table.source_file, "source_sheet": table.source_sheet, "metadata": table.metadata, "rows": 0}
    known = {normalize(a) for v in ALIASES.values() for a in v} | {"canonical_name", "name", "row_type"}
    def score(row: tuple[int, list[Any]]) -> float:
        values = [str(v) for v in row[1] if v is not None]
        return sum(normalize(v) in known for v in values) * 10 + sum(len(v) < 70 for v in values) - sum(len(v) > 100 for v in values) * 5
    header_number = plan.get("header_row")
    if header_number is None:
        header = max(table.rows[:20], key=score)
    else:
        found = [r for r in table.rows if r[0] == header_number]
        if not found:
            raise ConfigurationError(f"Header row {header_number} absent in {table.source_file}!{table.source_sheet}")
        header = found[0]
    headers = []
    counts: dict[str, int] = {}
    duplicates = []
    for i, item in enumerate(header[1]):
        base = normalize(item) if item is not None else f"unnamed_{i+1}"
        counts[base] = counts.get(base, 0) + 1
        name = base if counts[base] == 1 else f"{base}__{counts[base]}"
        if counts[base] > 1:
            duplicates.append(base)
        headers.append(name)
    kind = plan.get("kind", _kind(set(headers), table.source_sheet))
    mapping: Record = {}
    ambiguous: Record = {}
    for destination, aliases in ALIASES.items():
        options = [h for h in headers if h in {normalize(a) for a in aliases}]
        if len(options) == 1:
            mapping[destination] = options[0]
        elif len(options) > 1:
            ambiguous[destination] = options
    if kind in {"facility", "entity"}:
        destination = "facility_name" if kind == "facility" else "entity_name"
        if destination not in mapping:
            for column in ("canonical_name", "name"):
                if column in headers:
                    mapping[destination] = column
                    break
    mapping.update(plan.get("columns", {}))
    # Optional schema variations can be expressed without requiring absent columns.
    for destination, spec in plan.get("optional_columns", {}).items():
        col = normalize(spec if isinstance(spec, str) else spec.get("column", ""))
        if col in headers:
            mapping[destination] = spec
    # None explicitly disables an unsafe default alias.
    mapping = {k: v for k, v in mapping.items() if v is not None}
    for destination in plan.get("columns", {}):
        ambiguous.pop(destination, None)
    for destination, spec in mapping.items():
        column = normalize(spec if isinstance(spec, str) else spec.get("column", ""))
        if column and column not in headers:
            raise ConfigurationError(f"Mapped column {column!r} absent in {table.source_file}!{table.source_sheet}")
    output = []
    for number, cells in table.rows:
        if number <= header[0]:
            continue
        if not any(not missing(x) for x in cells):
            continue
        raw = {h: cells[i] if i < len(cells) else None for i, h in enumerate(headers)}
        for i in range(len(headers), len(cells)):
            raw[f"extra_column_{i+1}"] = cells[i]
        row_kind = text(raw.get("row_type")) if kind == "mixed" else kind
        row_plan = dict(plan)
        row_mapping = dict(mapping)
        overrides = plan.get("row_rules", {}).get(row_kind, {})
        row_plan.update({k: v for k, v in overrides.items() if k != "columns"})
        row_mapping.update(overrides.get("columns", {}))
        row_mapping = {k: v for k, v in row_mapping.items() if v is not None}
        values = {key: transform(raw, spec) for key, spec in row_mapping.items()}
        for key, value in row_plan.get("defaults", {}).items():
            if missing(values.get(key)):
                values[key] = value
        for key, substitutions in row_plan.get("value_maps", {}).items():
            if key in values:
                values[key] = substitutions.get(text(values[key]), values[key])
        source = SourceRow(table.source_file, table.source_sheet, number, table.file_hash, row_plan["namespace"], raw,
                           text(values.get("source_record_id")))
        output.append(PreparedRow(source, values, row_mapping, row_plan, row_kind))
    summary = {"source_file": table.source_file, "source_sheet": table.source_sheet, "file_hash": table.file_hash,
               "header_row": header[0], "headers": headers, "original_headers": header[1], "rows": len(output),
               "kind": kind, "profile": plan.get("profile"), "mapping": mapping, "ambiguous_mappings": ambiguous,
               "duplicate_columns": duplicates, "preamble": [r for r in table.rows if r[0] < header[0]], "metadata": table.metadata,
               "column_types": {h: infer_type([r.source.raw.get(h) for r in output[:100]]) for h in headers}}
    return output, summary
