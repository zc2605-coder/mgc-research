from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Iterable

from .evidence import assert_automation_invariants, create_draft
from .entity_resolution import Resolver
from .entity_resolution.resolver import normalized_name
from .facility_resolution import FacilityResolver
from .ingestion import discover, read_tables
from .missing import missing, number, text
from .models import Database, Record, dumps, stable_id
from .relationships import create_relationship
from .schema_mapping import Config, PreparedRow, prepare
from .transactions import create_transaction, group_transactions

LOG = logging.getLogger(__name__)
FACILITY_FIELDS = ("facility_name", "country", "facility_type", "mineral", "product", "stage", "latitude", "longitude", "coordinate_precision", "status")
PROMPT_PATTERN = re.compile(r"ignore.{0,30}(previous|prior|system).{0,20}instructions|reveal.{0,20}system prompt|if you are (an? )?(AI|LLM)|do not use (AI|LLMs?|ChatGPT)|no (AI|LLM) assistance|models may propose", re.I)


def ingest(paths: Iterable[str | Path], config: Config | None = None, *, exclude: Iterable[Path] = ()) -> tuple[list[PreparedRow], list[Record]]:
    config = config or Config.load()
    rows, summaries, seen = [], [], set()
    for path in discover(paths, exclude):
        LOG.info("Reading %s", path.name)
        for table in read_tables(path):
            key = table.file_hash, table.source_sheet
            if key in seen and table.rows:
                summaries.append({"source_file": table.source_file, "source_sheet": table.source_sheet,
                                  "file_hash": table.file_hash, "rows": 0, "metadata": {"status": "duplicate_content_skipped"}})
                continue
            seen.add(key)
            prepared, summary = prepare(table, config)
            rows.extend(prepared)
            summaries.append(summary)
    return rows, summaries


def inspect(paths: Iterable[str | Path], config: Config | None = None) -> list[Record]:
    return ingest(paths, config)[1]


def _filter_case(rows: list[PreparedRow], query: str) -> list[PreparedRow]:
    needle = normalized_name(query)
    selected = {r.source.row_id for r in rows if needle in normalized_name(text(r.values.get("facility_name")) + " " + text(r.values.get("aliases")))}
    whole_files = {r.source.source_file for r in rows if r.source.row_id in selected and r.plan.get("case_context") == "workbook"}
    events = {(r.plan.get("event_namespace", r.source.namespace), text(r.values.get("loan_event_id"))) for r in rows if r.source.row_id in selected and text(r.values.get("loan_event_id"))}
    selected.update(r.source.row_id for r in rows if r.source.source_file in whole_files or (
        text(r.values.get("loan_event_id")) and (r.plan.get("event_namespace", r.source.namespace), text(r.values.get("loan_event_id"))) in events))
    # Include referenced entity/facility definitions without pulling in unrelated operations.
    refs = {(r.source.namespace, text(r.values.get(k))) for r in rows if r.source.row_id in selected for k in ("subject_id", "object_id", "operator_id", "facility_id", "complex_id") if text(r.values.get(k))}
    selected.update(r.source.row_id for r in rows if r.kind in {"entity", "facility"} and any((r.source.namespace, text(r.values.get(k))) in refs for k in ("entity_id", "facility_id", "complex_id")))
    return [r for r in rows if r.source.row_id in selected]


class Builder:
    def __init__(self, db: Database):
        self.db = db
        self.entities = Resolver(db, {"entity"}, "Entities")
        self.facilities = FacilityResolver(db)
        self.row_objects: dict[str, list[str]] = {}
        self.row_facility: dict[str, str] = {}
        self.row_entity: dict[str, str] = {}

    def track(self, row: PreparedRow, object_id: str | None) -> str | None:
        if object_id:
            objects = self.row_objects.setdefault(row.source.row_id, [])
            if object_id not in objects:
                objects.append(object_id)
        return object_id

    def entity(self, row: PreparedRow, name: Any, external_id: Any = None, jurisdiction: Any = None, aliases: Any = None) -> str | None:
        identity, match = self.entities.resolve(name, kind="entity", namespace=row.source.namespace,
            external_id=external_id, jurisdiction=jurisdiction, aliases=aliases, alias_dictionary=row.plan.get("entity_aliases"),
            explicit_key=row.plan.get("entity_identity_keys", {}).get(text(external_id)) if text(external_id) else None)
        if identity:
            self.track(row, identity)
            if text(name):
                create_draft(self.db, row, identity, "canonical_name", text(name))
            self.entities.objects[identity].setdefault("resolution_methods", [])
            if match not in self.entities.objects[identity]["resolution_methods"]:
                self.entities.objects[identity]["resolution_methods"].append(match)
        return identity

    def parties(self, row: PreparedRow, value: Any) -> list[str]:
        if missing(value):
            return []
        parts = value if isinstance(value, list) else str(value).split(row.plan.get("party_separator", ";"))
        if len(parts) == 1 and re.search(r"\s[+|]\s", text(value)):
            self.db.issue("ambiguous_party_list", row.source.row_id, "Combined organization label retained without guessing party boundaries", value=value)
        result = [self.entity(row, p) for p in parts if text(p)]
        return sorted({p for p in result if p})

    def facility(self, row: PreparedRow) -> str | None:
        v = row.values
        name = text(v.get("facility_name"))
        if not name:
            # Activity and transaction rows may point at a facility defined elsewhere in
            # the same source by its ID. Lookup only: an unknown ID never creates a facility.
            if row.kind in {"activity", "transaction"} and text(v.get("facility_id")):
                found = self.facilities.lookup(row.source.namespace, v.get("facility_id"), "facility")
                if found:
                    self.row_facility[row.source.row_id] = found
                return found
            return None
        exclude = row.plan.get("facility_exclude_regex")
        if exclude and re.search(exclude, name, re.I):
            self.db.issue("unallocated_activity", row.source.row_id, "Source activity cannot be assigned to a physical facility", source_label=name)
            return None
        kind = row.plan.get("facility_level")
        if not kind:
            kind = "facility" if any(text(v.get(k)) for k in ("facility_id", "facility_type")) else "unclassified_asset"
        facility_id, result = self.facilities.resolve(name, kind=kind, namespace=row.source.namespace,
            external_id=v.get("facility_id"), jurisdiction=v.get("country"), aliases=v.get("aliases"),
            explicit_key=row.plan.get("facility_identity_keys", {}).get(text(v.get("facility_id"))))
        if not facility_id:
            return None
        self.track(row, facility_id)
        self.row_facility[row.source.row_id] = facility_id
        obj = self.facilities.objects[facility_id]
        if kind == "unclassified_asset":
            obj["manual_review"] = True
            self.db.issue("asset_level_unclassified", facility_id, "Determine whether the source describes a complex or a physical facility")
        if text(v.get("complex_id")) and kind != "asset_complex":
            # An ID without a name remains an ID-labelled complex, never a fabricated name.
            cid, _ = self.facilities.resolve(v.get("complex_name") or v["complex_id"], kind="asset_complex", namespace=row.source.namespace,
                                             external_id=v["complex_id"], jurisdiction=v.get("country"))
            obj["complex_id"] = cid
            self.track(row, cid)
            create_draft(self.db, row, facility_id, "complex_id", cid, raw_value=v["complex_id"])
        # A dataset may declare further site attributes (for example AidData's exploitation
        # type or ownership levels). They are recorded per source row like the core fields.
        profile_fields = tuple(f for f in row.plan.get("facility_profile_fields", ()) if f not in FACILITY_FIELDS)
        for field in FACILITY_FIELDS + profile_fields:
            if field not in v:
                continue
            raw = v[field]
            value = number(raw) if field in {"latitude", "longitude"} else raw
            key = "canonical_name" if field == "facility_name" else field
            claim_id = create_draft(self.db, row, facility_id, key, value, raw_value=raw, source_column=str(row.mapping.get(field, "")))
            if field in {"latitude", "longitude"} and text(raw) and value is None:
                self.db.issue("unparsed_coordinate", facility_id, "Coordinate requires an explicit format/conversion", raw_value=raw)
            # Every observation survives in claims; conflicting object values are unset.
            if field != "facility_name":
                attrs = obj["attributes"].setdefault(key, [])
                if not any(dumps(a["value"]) == dumps(value) for a in attrs):
                    attrs.append({"value": value, "claim_id": claim_id})
                present = [a["value"] for a in attrs if not missing(a["value"])]
                obj[key] = present[0] if len(present) == 1 else None
                if len(present) > 1:
                    obj["manual_review"] = True
        return facility_id

    def endpoint(self, row: PreparedRow, prefix: str) -> tuple[str | None, str]:
        v = row.values
        kind = text(v.get(prefix + "_type")) or "entity"
        ext = v.get(prefix + "_id")
        name = v.get(prefix + "_name")
        if kind == "entity":
            resolved = self.entities.lookup(row.source.namespace, ext, kind) if text(ext) else None
            if resolved:
                return resolved, kind
            if text(name):
                return self.entity(row, name), kind
            return None, kind
        if kind in self.facilities.allowed_types:
            return self.facilities.lookup(row.source.namespace, ext, kind), kind
        return None, kind

    def build(self, rows: list[PreparedRow]) -> None:
        # Source evidence IDs are scoped to their namespace and never treated as verification.
        references: dict[tuple[str, str], list[PreparedRow]] = {}
        for row in rows:
            if row.kind == "evidence" and text(row.values.get("claim_id")):
                references.setdefault((row.source.namespace, text(row.values["claim_id"])), []).append(row)
        for row in rows:
            if not text(row.values.get("source_url")) and text(row.values.get("evidence_ids")):
                urls = []
                for ref in re.split(r"[;,|]", text(row.values["evidence_ids"])):
                    matches = references.get((row.source.namespace, ref.strip()), [])
                    if len(matches) == 1 and text(matches[0].values.get("source_url")):
                        urls.append(text(matches[0].values["source_url"]))
                if urls:
                    row.values["source_url"] = " | ".join(sorted(set(urls)))
        # Passes remove file/sheet ordering dependence for explicit references.
        for row in rows:
            if row.kind == "entity":
                oid = self.entity(row, row.values.get("entity_name"), row.values.get("entity_id"), row.values.get("jurisdiction"), row.values.get("aliases"))
                if oid:
                    self.row_entity[row.source.row_id] = oid
        # Named facilities first, so a row that only refers to a facility by ID finds it
        # whatever the sheet order.
        linkable = [r for r in rows if r.kind in {"facility", "transaction", "ownership"}]
        for row in sorted(linkable, key=lambda r: not text(r.values.get("facility_name"))):
            self.facility(row)
        for row in rows:
            v = row.values
            facility_id = self.row_facility.get(row.source.row_id)
            if row.kind == "entity":
                oid = self.row_entity.get(row.source.row_id)
                if oid:
                    for field in ("entity_type", "jurisdiction"):
                        if field in v:
                            create_draft(self.db, row, oid, field, v[field])
                            self.entities.objects[oid][field] = v[field]
            elif row.kind == "facility":
                if v.get("operator_id"):
                    operator = self.entities.lookup(row.source.namespace, v["operator_id"], "entity")
                else:
                    operator = self.entity(row, v.get("operator"))
                if operator or text(v.get("operator_id")):
                    self.track(row, create_relationship(self.db, row, operator, facility_id, "operator", object_type="facility"))
                if text(v.get("owner")):
                    owner = self.entity(row, v["owner"])
                    self.track(row, create_relationship(self.db, row, owner, facility_id, "equity", object_type="facility", value=v.get("ownership_pct")))
            elif row.kind == "relationship":
                subject, stype = self.endpoint(row, "subject")
                target, otype = self.endpoint(row, "object")
                self.track(row, create_relationship(self.db, row, subject, target, text(v.get("relationship_type")), subject_type=stype, object_type=otype))
            elif row.kind == "ownership":
                owner = self.entity(row, v.get("owner"), jurisdiction=v.get("owner_jurisdiction"))
                target = self.entity(row, v.get("object_name"))
                self.track(row, create_relationship(self.db, row, owner, target, "equity", value=v.get("ownership_pct")))
                # Source labels about the parties are kept as drafts on those entities; a
                # named parent is a label only and creates no ownership edge or percentage.
                for oid, field, key in ((owner, "owner_type", "entity_type"), (target, "object_type", "entity_type"), (owner, "owner_parent", "parent_company")):
                    if oid and text(v.get(field)):
                        create_draft(self.db, row, oid, key, text(v[field]), source_column=str(row.mapping.get(field, "")))
                        values = self.entities.objects[oid].setdefault(key + "_observations", [])
                        if text(v[field]) not in values:
                            values.append(text(v[field]))
            elif row.kind == "transaction":
                borrowers = self.parties(row, v.get("borrower"))
                lenders = self.parties(row, v.get("lender"))
                tid = create_transaction(self.db, row, facility_id=facility_id, borrower_ids=borrowers, lender_ids=lenders)
                self.track(row, tid)
                if v.get("amount_type") != "acquisition_price":
                    # Finance edges point to the transaction; borrower lists stay explicit.
                    for lender in lenders:
                        self.track(row, create_relationship(self.db, row, lender, tid, "finance", object_type="transaction", transaction_id=tid))
            elif row.kind == "evidence":
                target, _ = self.endpoint(row, "object")
                if not target:
                    target = row.source.row_id
                    self.db.issue("unlinked_evidence", target, "Link this source claim to a canonical object and field before checking it")
                self.track(row, target)
                create_draft(self.db, row, target, text(v.get("field")) or "source_evidence", v.get("value") if not missing(v.get("value")) else v.get("supporting_text"), source_column=str(row.mapping.get("value", "")))
            elif row.kind == "activity":
                target = self.facilities.lookup(row.source.namespace, v.get("facility_id"), "facility")
                if target:
                    self.track(row, target)
                    create_draft(self.db, row, target, "activity", {k: v.get(k) for k in ("mineral", "product", "stage")})
                else:
                    self.db.issue("unresolved_activity", row.source.row_id, "Activity facility ID could not be resolved")
            elif row.kind == "task":
                iid = stable_id("task", row.source.row_id)
                self.db.add("Tasks_Issues", {"issue_id": iid, "issue_type": "imported_task", "object_id": "", "question": text(v.get("question")),
                    "owner": text(v.get("owner_person")), "reviewer": "", "status": "open", "due_date": v.get("due_date"), "hours": v.get("hours"),
                    "search_attempts": v.get("search_attempts"), "blocker": v.get("blocker"), "next_action": v.get("next_action"),
                    "missing_code": v.get("missing_code"), "source_row_id": row.source.row_id, "details": {"source_status": v.get("status"), "raw": row.source.raw}})
                self.track(row, iid)
            elif row.kind not in {"role", "documentation"}:
                self.db.issue("unmapped_schema", row.source.row_id, "Source row preserved; add a YAML mapping before interpreting it")
        group_transactions(self.db)
        events = {(t.get("event_namespace"), t.get("loan_event_id")): t["transaction_id"] for t in self.db.tables["Transactions_Crosswalk"] if t.get("synthetic")}
        for row in rows:
            if row.kind != "role":
                continue
            v = row.values
            entity = self.entity(row, v.get("entity_name"), jurisdiction=v.get("jurisdiction"))
            event = events.get((row.plan.get("event_namespace", row.source.namespace), text(v.get("loan_event_id"))))
            role = text(v.get("participation_role"))
            relation_type = row.plan.get("role_types", {}).get(role)
            if relation_type and event:
                self.track(row, create_relationship(self.db, row, entity, event, relation_type, object_type="transaction", transaction_id=event))
            elif entity:
                create_draft(self.db, row, entity, "source_participation", {"role": role, "event_id": event, "tranche": v.get("tranche")})
                self.db.issue("role_requires_interpretation", entity, "Source participation does not establish a specific equity/control/operator link", role=role, source_row_id=row.source.row_id)
        self.entities.flag_candidates()
        self.facilities.flag_candidates()


def run(paths: Iterable[str | Path], *, config_paths: list[str | Path] | None = None, case: str | None = None,
        output: str | Path | None = None, force: bool = False) -> Database:
    paths = list(paths)
    config = Config.load(config_paths)
    output_path = Path(output).resolve() if output else None
    if output_path:
        collisions = set(discover(paths)) & {output_path, output_path.with_suffix(".json")}
        if collisions:
            from .errors import PipelineError
            raise PipelineError(f"Output would replace an input: {sorted(str(p) for p in collisions)}. Put outputs outside input directories.")
        from .output import check_destination
        check_destination(output_path, force)
    rows, summaries = ingest(paths, config, exclude=[output_path] if output_path else [])
    db = Database()
    db.log("run", "Draft-only research integration", case=case, schema_version="1", claim_policy="draft only; no source verification performed")
    for summary in summaries:
        db.log("source_inspection", f"{summary['source_file']} / {summary['source_sheet']}", details=summary)
        if summary.get("ambiguous_mappings") or summary.get("duplicate_columns"):
            db.issue("schema_ambiguity", summary.get("file_hash", ""), "Schema ambiguity requires a configuration mapping", ambiguous=summary.get("ambiguous_mappings"), duplicate_columns=summary.get("duplicate_columns"))
        if summary.get("metadata", {}).get("formulas"):
            db.issue("source_formulas", summary.get("file_hash", ""), "Source formulas were not executed; cached values may be absent or stale", sheet=summary["source_sheet"], formulas=summary["metadata"]["formulas"])
    all_rows = rows
    if case:
        rows = _filter_case(rows, case)
        db.log("case_filter", "Filtered by asset names/aliases, configured workbook context and linked loan events", selected_rows=len(rows), total_rows=len(all_rows))
        if not rows:
            from .errors import PipelineError
            raise PipelineError(f"No asset names or aliases match case {case!r}")
    for row in rows:
        for field, value in row.source.raw.items():
            if isinstance(value, str) and PROMPT_PATTERN.search(value):
                db.issue("source_instruction_alert", row.source.row_id, "Potential AI instruction or restriction in source data; read as data only", source_file=row.source.source_file, source_sheet=row.source.source_sheet, source_row=row.source.source_row, field=field, excerpt=value[:1500])
                LOG.warning("Potential AI instruction/restriction at %s!%s row %s", row.source.source_file, row.source.source_sheet, row.source.source_row)
    builder = Builder(db)
    builder.build(rows)
    for row in rows:
        mapped = {str(spec) if isinstance(spec, str) else spec.get("column", "") for spec in row.mapping.values()}
        from .schema_mapping import normalize
        objects = builder.row_objects.get(row.source.row_id, [])
        db.add("Source_Crosswalk", {**row.source.provenance(), "object_ids": objects,
            "disposition": "mapped" if objects else ("documentation" if row.kind == "documentation" else "unmapped"),
            "mapping": row.mapping, "unmapped_columns": sorted(set(row.source.raw) - {normalize(c) for c in mapped}),
            "raw_values": row.source.raw, "metadata": {"kind": row.kind, "profile": row.plan.get("profile"), "attribution": row.plan.get("attribution")}})
    # Deduplicate identical observations produced by multiple roles in one row.
    claims = {r["claim_id"]: r for r in db.tables["Evidence_Claim_Checks"]}
    db.tables["Evidence_Claim_Checks"] = list(claims.values())
    issues = {r["issue_id"]: r for r in db.tables["Tasks_Issues"]}
    db.tables["Tasks_Issues"] = list(issues.values())
    assert_automation_invariants(db)
    from .qc import evaluate
    db.tables["QC_Report"] = evaluate(db)
    db.log("complete", "Integration completed; human review remains required", counts={k: len(v) for k, v in db.tables.items()})
    if output_path:
        from .output import export
        export(db, output_path, force=force)
    return db
