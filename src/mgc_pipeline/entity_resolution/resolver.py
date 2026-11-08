from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from ..missing import missing, text
from ..models import Database, Record, stable_id


def normalized_name(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"[^\w]+", " ", value).strip()


class Resolver:
    """Exact matches are provisional identities; fuzzy candidates never merge."""

    def __init__(self, db: Database, allowed_types: set[str], table: str):
        self.db, self.allowed_types, self.table = db, allowed_types, table
        self.objects: dict[str, Record] = {}
        self.external: dict[tuple[str, str, str], set[str]] = {}
        self.names: dict[tuple[str, str], set[str]] = {}

    def resolve(self, name: Any, *, kind: str, namespace: str, external_id: Any = None,
                jurisdiction: Any = None, aliases: Any = None, alias_dictionary: Record | None = None,
                explicit_key: str | None = None) -> tuple[str | None, Record]:
        if kind not in self.allowed_types:
            raise ValueError(f"Invalid identity type: {kind}")
        label = text(name)
        ext = text(external_id)
        if not label and not ext:
            return None, {"method": "missing", "confidence": 0, "manual_review": True}
        label = label or ext
        # Only a supplied alias dictionary authorizes this deterministic spelling substitution.
        normalized_aliases = {normalized_name(k): v for k, v in (alias_dictionary or {}).items()}
        canonical = text(normalized_aliases.get(normalized_name(label), label))
        norm = normalized_name(canonical)
        country = normalized_name(text(jurisdiction))
        key = (namespace, kind, ext)
        candidates = self.external.get(key, set()) if ext else set()
        method = "source_identifier" if candidates else "new"
        if len(candidates) == 1:
            found = self.objects[next(iter(candidates))]
            if normalized_name(found["canonical_name"]) != norm and norm not in {normalized_name(a) for a in found["aliases"]}:
                found["manual_review"] = True
                self.db.issue("identifier_name_change", found["object_id"], "The same source identifier has another name; verify alias versus identifier reuse", incoming_name=label, existing_name=found["canonical_name"])
            old_country = normalized_name(text(found.get("jurisdiction") or found.get("country")))
            if country and old_country and country != old_country:
                candidates = set()
                method = "identifier_collision"
        if not candidates and not ext:
            # Without an external ID, conservative normalized name + jurisdiction matching.
            possible = self.names.get((kind, norm), set())
            candidates = {i for i in possible if normalized_name(text(self.objects[i].get("jurisdiction") or self.objects[i].get("country"))) == country}
            # Unknown jurisdiction only matches within the original namespace.
            if not country:
                candidates = {i for i in candidates if self.objects[i]["identity_namespace"] == namespace}
            if candidates:
                method = "configured_alias" if canonical != label else "exact_normalized"
        if explicit_key:
            target = stable_id("obj", kind, "configured", explicit_key)
            candidates = {target} if target in self.objects else set()
            method = "configured_identity"
        if len(candidates) == 1:
            object_id = next(iter(candidates))
        else:
            seed = explicit_key or (ext if ext else norm)
            object_id = stable_id("obj", kind, "configured", explicit_key) if explicit_key else stable_id("obj", kind, namespace, seed, country)
            if object_id not in self.objects:
                row = {"object_id": object_id, "object_type": kind, "canonical_name": canonical,
                       "jurisdiction": text(jurisdiction) if kind == "entity" else "",
                       "country": text(jurisdiction) if kind != "entity" else "",
                       "aliases": [], "identifiers": [], "manual_review": False, "review_state": "draft",
                       "attributes": {}, "identity_namespace": namespace}
                self.objects[object_id] = row
                self.db.add(self.table, row)
            if candidates or method == "identifier_collision":
                self.db.issue("ambiguous_identity", object_id, "Ambiguous or conflicting source identifier; no merge performed", candidates=sorted(candidates), namespace=namespace, external_id=ext)
                self.objects[object_id]["manual_review"] = True
        row = self.objects[object_id]
        alias_values = [label] + (aliases if isinstance(aliases, list) else re.split(r"[;|]", text(aliases)))
        row["aliases"] = sorted(set(row["aliases"] + [text(v) for v in alias_values if text(v)]))
        if ext:
            identifier = {"namespace": namespace, "id": ext}
            if identifier not in row["identifiers"]:
                row["identifiers"].append(identifier)
            self.external.setdefault(key, set()).add(object_id)
        self.names.setdefault((kind, norm), set()).add(object_id)
        return object_id, {"method": method, "confidence": 1.0 if method != "new" else None, "manual_review": row["manual_review"]}

    def lookup(self, namespace: str, ext: Any, kind: str) -> str | None:
        values = self.external.get((namespace, kind, text(ext)), set())
        return next(iter(values)) if len(values) == 1 else None

    def flag_candidates(self, threshold: float = 0.86) -> None:
        items = sorted(self.objects.values(), key=lambda r: r["object_id"])
        # Exact/alias overlaps get reviewed even if a long legal-name variant scores poorly.
        for index, a in enumerate(items):
            names_a = {normalized_name(x) for x in [a["canonical_name"], *a["aliases"]]}
            for b in items[index+1:]:
                if a["object_type"] != b["object_type"]:
                    continue
                ca = text(a.get("jurisdiction") or a.get("country"))
                cb = text(b.get("jurisdiction") or b.get("country"))
                if ca and cb and normalized_name(ca) != normalized_name(cb):
                    continue
                names_b = {normalized_name(x) for x in [b["canonical_name"], *b["aliases"]]}
                na, nb = normalized_name(a["canonical_name"]), normalized_name(b["canonical_name"])
                if names_a & names_b:
                    score = 1.0
                elif na[:2] != nb[:2] or min(len(na), len(nb)) / max(len(na), len(nb), 1) < 0.6:
                    continue
                else:
                    score = SequenceMatcher(None, na, nb).ratio()
                if score >= threshold:
                    a["manual_review"] = b["manual_review"] = True
                    self.db.issue("possible_entity_duplicate" if a["object_type"] == "entity" else "duplicate_facility", a["object_id"],
                                  "Possible duplicate; researcher must accept or reject the match", candidate_id=b["object_id"], confidence=round(score, 4))
