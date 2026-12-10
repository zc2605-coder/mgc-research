"""Escaped, self-contained HTML and lossless JSON reports."""
from __future__ import annotations

import re
from html import escape
from pathlib import Path
from urllib.parse import urlparse

from ..errors import PipelineError
from ..models import dumps
from ..research.store import atomic_json
from .ownership import render_ownership
from .financing import render_financing
from .financial_network import render_financial_network

STYLE = """
body{font:16px/1.6 system-ui,sans-serif;background:#f3f5f4;color:#19352e;margin:0}
main{max-width:1120px;margin:auto;padding:36px 24px}h1{font-size:34px;line-height:1.2}
h2{font-size:22px;margin-top:32px}p{max-width:85ch}a{color:#006b57}
.label{font-size:12px;letter-spacing:.12em;color:#53756b;text-transform:uppercase}
.banner{border-left:4px solid #bc8100;background:#fff4d9;padding:12px 18px;border-radius:4px}
.card{background:white;border:1px solid #d9e2de;border-radius:10px;padding:20px;margin:14px 0}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{border-bottom:1px solid #dce4df;padding:10px;text-align:left;vertical-align:top;overflow-wrap:anywhere}
.scroll{overflow:auto}blockquote{white-space:pre-wrap;margin:12px 0;padding-left:16px;border-left:3px solid #9fbbb0}
code{font-size:13px;overflow-wrap:anywhere}input{padding:12px;border:1px solid #9eb3ab;border-radius:5px;font:inherit;max-width:90%}
button{background:#155d49;color:white;border:0;border-radius:5px;padding:13px 20px;cursor:pointer;font:inherit}
form{display:flex;gap:12px;flex-wrap:wrap;align-items:end}label{display:flex;flex-direction:column;gap:5px}
small{color:#527166}summary{cursor:pointer}footer{margin-top:36px;color:#527166}
.overview{border-top:4px solid #155d49}.overview h3{margin:0 0 4px;font-size:21px}.facts{display:grid;grid-template-columns:minmax(0,15em) minmax(0,1fr);gap:6px 18px;margin:14px 0}
.facts dt{color:#527166}.facts dd{margin:0}.sub{color:#527166;margin-top:-6px}.tag{font-size:12px;color:#527166;border:1px solid #c9d6d0;border-radius:10px;padding:1px 7px;margin-left:6px;white-space:nowrap}
.attention{background:#f7faf8;border-radius:8px;padding:10px 14px;margin-top:12px}details.researcher>summary{font-size:22px;font-weight:600;margin:32px 0 8px}
@media(max-width:600px){main{padding:22px 14px}h1{font-size:27px}.facts{grid-template-columns:1fr}.facts dt{margin-top:8px}}
"""


def e(value) -> str:
    return escape(dumps(value) if isinstance(value, (dict, list)) else str(value if value is not None else "—"))


def table(rows: list[dict], fields: list[tuple[str, str]]) -> str:
    if not rows:
        return "<p><small>No results in this search scope; this does not establish absence.</small></p>"
    heads = "".join(f"<th>{e(label)}</th>" for _, label in fields)
    body = "".join("<tr>" + "".join(f"<td>{e(row.get(key))}</td>" for key, _ in fields) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div>'


def source_link(url: str | None) -> str:
    if url and urlparse(url).scheme in {"https", "http"} and not urlparse(url).username:
        return f'<a href="{escape(url, quote=True)}" rel="noopener noreferrer" target="_blank">Open original source</a>'
    return "Local file / no web URL provided"

OBJECT_TYPES = {"asset_complex": "Mine or mining complex", "facility": "Mine site or facility", "unclassified_asset": "Asset (level unclear)"}
MATCH_REASONS = {"exact_name_or_alias": "Exact name or alias", "name_contains": "Name contains the search",
                 "country": "Located in the searched country", "selected_candidate": "Selected by you"}
COVERAGE = {"draft_candidates": "Found", "no_supported_extraction": "Nothing extracted", "conflict": "Conflicting values"}
FIELD_LABELS = {"mineral": "Mineral", "product": "Product", "stage": "Stage", "operator": "Operator", "owner": "Owner",
                "location": "Location", "ownership_percentage": "Ownership share (%)", "financing_amount": "Financing amount",
                "financing_type": "Financing type"}
PROFILE_ROWS = [("Mineral", ("mineral", "primary_minerals")), ("Country", ("country",)), ("Mining type", ("type_of_exploitation",)),
                ("Value-chain stage", ("stream_type",)), ("In commercial operation since", ("commercial_operation_year",)),
                ("Status", ("status",)), ("Operator or owner company", ("operator_owner",)),
                ("Controlling shareholder", ("controlling_shareholder",)), ("Chinese ownership", ("level_of_chinese_ownership",)),
                ("Host-government ownership", ("level_of_host_government_ownership",)),
                ("Chinese control of mineral products", ("chinese_control_of_mineral_products",)),
                ("Acquired", ("acquisition_year",)), ("Previous owners", ("previous_owners",)),
                ("Later owner", ("subsequent_owner", "subsequent_owner_acquisition_year"))]


def _plain(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip() if value is not None else ""


def _observations(asset: dict, key: str) -> list[str]:
    values = [a.get("value") for a in (asset.get("attributes") or {}).get(key, [])] or [asset.get(key)]
    out: list[str] = []
    for value in values:
        # Mineral lists arrive as "Copper|Molybdenum" or "Copper; cobalt"; list each once.
        parts = re.split(r"\s*[|;]\s*", _plain(value)) if key in {"mineral", "primary_minerals"} else [_plain(value)]
        for text in parts:
            text = text[:1].upper() + text[1:] if key in {"mineral", "primary_minerals"} else text
            if text and text.casefold() not in {"none", "nan", "n/a"} and text.casefold() not in {o.casefold() for o in out}:
                out.append(text)
    return out


def _percent(value) -> str:
    try:
        return f"{float(value):g}%"
    except (TypeError, ValueError):
        return f"{value}%"


def _money(amount: float, currency: str) -> str:
    for size, word in ((1e9, "bn"), (1e6, "m")):
        if abs(amount) >= size:
            return f"{currency} {amount / size:,.2f} {word}"
    return f"{currency} {amount:,.0f}"


def overview(result: dict) -> str:
    """Plain-language summary of each matched place from the structured datasets."""
    data = result["tables"]
    names = {x["object_id"]: x.get("canonical_name") or x["object_id"] for x in data["Entities"]}
    assets = {a["object_id"]: a for a in data["Complexes_Facilities"]}
    cards = []
    for candidate in result["candidates"]:
        if not candidate.get("selected", True):
            continue
        own = assets.get(candidate["object_id"], {})
        # The place itself, its parent complex, and sites inside it when the place is a complex.
        ids = {candidate["object_id"], *([own["complex_id"]] if own.get("complex_id") else [])}
        ids |= {a["object_id"] for a in assets.values() if a.get("complex_id") == candidate["object_id"]}
        rows = []
        for label, keys in PROFILE_ROWS:
            values: list[str] = []
            for asset_id in ids:
                for key in keys:
                    for v in _observations(assets.get(asset_id, {}), key):
                        if v not in values:
                            values.append(v)
            if values:
                note = ' <span class="tag">differs between records</span>' if len(values) > 1 and label not in {"Mineral", "Previous owners"} else ""
                rows.append((label, e((", " if label == "Mineral" else " / ").join(values)) + note))
        operators = {oid for oid, name in names.items() if any(name in v for a in ids for v in _observations(assets.get(a, {}), "operator_owner"))}
        holders = []
        for r in data["Relationships"]:
            if r.get("relationship_type") == "equity" and (r.get("object_id") in ids | operators) and r.get("subject_id") in names:
                share = f' ({_percent(r["value"])})' if r.get("value") is not None else ""
                label = names[r["subject_id"]] + share
                if label not in holders:
                    holders.append(label)
        if holders:
            rows.append(("Equity holders", e("; ".join(holders[:8])) + (f' <span class="tag">+{len(holders) - 8} more</span>' if len(holders) > 8 else "")))
        txns = [t for t in data["Transactions_Crosswalk"] if t.get("facility_id") in ids and not t.get("synthetic")]
        finance = [t for t in txns if t.get("amount_type") != "acquisition_price"]
        if finance:
            lenders: dict[str, int] = {}
            for t in finance:
                for lid in t.get("lender_ids") or []:
                    lenders[names.get(lid, lid)] = lenders.get(names.get(lid, lid), 0) + 1
            top = sorted(lenders, key=lambda n: (-lenders[n], n))[:5]
            years = sorted({int(float(t["commitment_year"])) for t in finance if _plain(t.get("commitment_year")).replace(".0", "").isdigit()})
            counted = [t for t in finance if t.get("aggregation_status") == "candidate"]
            usd = [float(t["amount_usd_nominal"]) for t in counted if _plain(t.get("amount_usd_nominal")).replace(".", "", 1).isdigit()]
            line = f"{len(finance)} financing records"
            if years:
                line += f", committed {years[0]}–{years[-1]}" if len(years) > 1 else f", committed {years[0]}"
            rows.append(("Chinese financing", e(line)))
            if usd and len(usd) == len(counted):
                rows.append(("Total, not double-counted", e(_money(sum(usd), "USD") + f" (nominal) across {len(counted)} commitments counted under the source's aggregation rules") + ' <span class="tag">draft total</span>'))
            if top:
                rows.append(("Main lenders", e(", ".join(top))))
        for t in txns:
            if t.get("amount_type") == "acquisition_price" and t.get("amount") is not None:
                rows.append(("Acquisition", e(_money(float(t["amount"]), t.get("currency") or "")) + (f" ({e(_plain(t.get('date')))})" if t.get("date") else "")))
        if not rows:
            rows.append(("Structured data", "No dataset record for this place yet."))
        facts = "".join(f"<dt>{label}</dt><dd>{value}</dd>" for label, value in rows)
        cards.append((len(rows), f'<section class="card overview"><h3>{e(candidate.get("name"))}</h3><p class="sub">{e(candidate.get("country"))} · '
                     f'{e(MATCH_REASONS.get(candidate.get("match_reason"), candidate.get("match_reason")))}</p><dl class="facts">{facts}</dl>'
                     '<small>From the imported datasets (AidData, research workbooks). Each value is a draft; where records differ, all values are shown.</small></section>'))
    # The fullest records first; further matches stay one click away.
    cards.sort(key=lambda c: -c[0])
    html = "".join(c[1] for c in cards[:2])
    if len(cards) > 2:
        html += f'<details class="card"><summary>Other matching records ({len(cards) - 2})</summary>' + "".join(c[1] for c in cards[2:]) + "</details>"
    return html


def _merge_claims(claims: list[dict]) -> list[tuple[dict, list[dict]]]:
    """Group drafts that repeat the same statement in several documents."""
    groups: dict[tuple, list[dict]] = {}
    for claim in claims:
        key = (claim.get("field"), dumps(claim.get("value")), " ".join(str(claim.get("supporting_text") or "").split()).casefold())
        groups.setdefault(key, []).append(claim)
    return [(items[0], items[1:]) for items in groups.values()]


def render(results: list[dict] = (), *, interactive: bool = False, error: str = "") -> str:
    chunks = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
              f'<title>MGC · Location Research</title><style>{STYLE}</style><main>',
              '<div class="label">Mapping Global China · Research Workspace</div><h1>Start with a place. Find research leads.</h1>',
              '<p>Search imported data and registered sources for assets, companies, relationships, transactions, and original evidence.</p>',
              '<p class="banner">All results are drafts. Place matching, source verification, conflict resolution, and approval require human research and independent review.</p>']
    if interactive:
        current = results[0]["query"] if results else {}
        chunks.append(f'<div class="card"><form method="get" action="/"><label>Location, mine, or country<input name="place" required maxlength="200" value="{e(current.get("place", ""))}" placeholder="e.g. TFM / Brazil / Example Copper Mine"></label><label>Country filter (optional; use the dataset label)<input name="country" maxlength="200" value="{e(current.get("country", ""))}"></label><button type="submit">Search</button><button name="format" value="json" type="submit">Download JSON</button></form><small>A search reads every registered report and usually takes 10–20 seconds; the results appear below when it finishes. Search uses the data and source snapshots loaded at startup. Restart after adding inputs.</small></div>')
    if error:
        chunks.append(f'<p class="banner">{e(error)}</p>')
    for result in results:
        data = result["tables"]
        claims = result.get("field_claims", [])
        merged = _merge_claims(claims)
        chunks.append(f'<h2>Results for “{e(result["query"]["place"])}”</h2><p>{len(result["candidates"])} matching place(s) · '
                      f'{len(merged)} facts quoted from reports · {len(result["document_claims"])} report passages · {len(data["Evidence_Claim_Checks"])} dataset records</p>')
        if any(i["issue_type"] == "ambiguous_place" for i in result["issues"]):
            chunks.append('<p class="banner">Multiple candidates or asset levels remain unresolved. Candidate counts are not counts of confirmed mines.</p>')
        chunks.append(table([{**c, "why": MATCH_REASONS.get(c.get("match_reason"), c.get("match_reason")), "type": OBJECT_TYPES.get(c.get("object_type"), c.get("object_type"))} for c in result["candidates"]],
                            [("name", "Place"), ("country", "Country"), ("type", "Type"), ("why", "Why it matched")]))
        # 1. What the datasets say about each place.
        chunks.append('<h2>Overview</h2><p class="sub">What the imported datasets record about each place, in one card.</p>' + overview(result))
        attention = [(len(result.get("conflict_groups") or []), "conflicting values"), (len(result.get("unlinked_same_file_transactions") or []), "transactions not yet linked to this place"),
                     (sum(1 for s_ in result["source_coverage"] if s_.get("access_status") == "unavailable"), "sources that could not be retrieved"),
                     (len(result["issues"]), "follow-up items")]
        items = ", ".join(f"{n} {label}" for n, label in attention if n)
        if items:
            chunks.append(f'<p class="attention"><strong>Needs a researcher:</strong> {e(items)}. See “Details for researchers” below.</p>')
        # Graphs: ownership and financing structure, details folded.
        chunks.append(render_ownership(result))
        chunks.append(render_financing(result))
        network = render_financial_network(result)
        if network:
            chunks.append('<details class="card"><summary><strong>Financial actor network</strong>: '
                          'lenders, borrowers, signatories and mines for each loan</summary>' + network + '</details>')
        # 2. What the reports say, one card per distinct statement.
        chunks.append('<h2>What the reports say</h2><p class="sub">Extracted field drafts: each card quotes the sentence it comes from. '
                      'Missing fields mean nothing was extracted, not that the fact is absent.</p>')
        if len(merged) < len(claims):
            chunks.append(f'<p><small>{len(claims)} drafts, merged into {len(merged)} distinct statements where the same sentence appears in several documents.</small></p>')
        chunks.append(table([{"label": FIELD_LABELS.get(c["field"], c["field"]), "state": COVERAGE.get(c.get("status"), c.get("status")), **c} for c in result.get("field_coverage", [])],
                            [("label", "Field"), ("draft_claims", "Drafts"), ("state", "Result")]))
        for claim, repeats in _merge_claims(result.get("field_claims", [])):
            currency_note = ""
            if claim["field"] == "financing_amount":
                currency_note = f' · Currency: {e(claim.get("currency") or "unresolved")} ({e(claim.get("currency_symbol"))})'
            anchors = "".join(f'<small>Association anchor — requires review</small><blockquote>{e(s["text"])}</blockquote>'
                              for s in claim.get("evidence_spans", []) if s["role"] == "association_anchor")
            detail = {k: claim.get(k) for k in ("candidate_object_ids", "object_candidate", "actor_mention", "actor_entity_candidates",
                "observation_kind", "target_attribution", "evidence_spans", "borrower_mentions", "signatory_mentions", "lender_text", "party_attribution",
                "table_id", "table_row", "table_column", "table_headers", "table_row_values", "table_method", "table_bbox", "table_cell_bbox", "table_text_sha256", "text_offset_basis",
                "direct_or_indirect", "denominator", "target_type", "intermediary_entity_mention", "ownership_wording", "percentage_stated",
                "location_preposition", "location_area_type", "location_country_mention", "location_level", "actor_attribution", "acquired_share_percent", "currency", "currency_symbol", "amount_type", "amount_scope", "amount_role", "price_basis",
                "narrative_event_id", "narrative_parent_event_id", "related_narrative_event_id", "purpose_equity_percentage", "purpose_equity_path", "tranche_label",
                "source_event_id", "source_parent_event_id", "aggregation_status", "effective_date", "effective_date_precision",
                "date_candidates", "date_attribution", "source_date", "source_file", "context_text", "context_char_start", "context_char_end", "extraction_rule", "source_hash", "page_text_sha256", "source_snapshot_id",
                "char_start", "char_end", "ocr_review_required", "ocr_provenance") if claim.get(k) is not None}
            also = "".join(f'<li>{e(r.get("source_title") or r["source_id"])} · {e(r.get("page_section") or r.get("page"))}</li>' for r in repeats)
            also = f'<details><summary>Same statement in {len(repeats)} more document(s)</summary><ul>{also}</ul></details>' if repeats else ""
            shown = ", ".join(map(str, claim["value"])) if isinstance(claim["value"], list) else claim["value"]
            facts = [f"About: {claim['target_mention']}" if claim.get("target_mention") else "",
                     f"Actor: {claim['actor_mention']}" if claim.get("actor_mention") else "",
                     f"Effective date: {claim['effective_date']}" if claim.get("effective_date") else "",
                     f"Meaning: {claim['amount_type']}" if claim.get("amount_type") else ""]
            facts_line = " · ".join([*(e(f) for f in facts if f), *([currency_note.removeprefix(" · ")] if currency_note else [])])
            chunks.append(f'<article class="card" id="{e(claim["claim_id"])}"><strong>{e(FIELD_LABELS.get(claim["field"], claim["field"]))}: {e(shown)}</strong><span class="tag">draft</span>'
                          f'<p><small>{facts_line}</small></p>'
                          f'{anchors}<blockquote>{e(claim["supporting_text"])}</blockquote><small>{source_link(claim.get("source_url"))} · '
                          f'{e(claim.get("source_title") or claim["source_id"])} · {e(claim.get("page_section") or claim.get("page"))}</small>'
                          f'{also}<details><summary>Scope and provenance</summary>{table([{"key": k, "value": v} for k,v in detail.items()], [("key", "Field"), ("value", "Value")])}</details></article>')
        if result["document_claims"]:
            chunks.append(f'<details class="card"><summary>Evidence passages (not yet established as facts) ({len(result["document_claims"])})</summary>')
            for claim in result["document_claims"]:
                chunks.append(f'<article class="card"><strong>{e(claim.get("source_title") or claim["source_id"])}</strong> · {e(claim["page_section"])}<blockquote>{e(claim["value"])}</blockquote><small>{source_link(claim.get("source_url"))} · Retrieved {e(claim.get("retrieved_at"))} · draft</small></article>')
            chunks.append('</details>')
        # 3. Everything a researcher needs for checking, folded away.
        chunks.append('<details class="researcher"><summary>Details for researchers</summary>'
                      '<p class="sub">Candidate selection, ownership chains, all records, source coverage and follow-up tasks.</p>')
        chunks.append("<h2>Candidate selection</h2>")
        for candidate in result["candidates"]:
            chunks.append(
                '<details class="card">'
                f'<summary>{e(candidate.get("name"))} '
                f'— {e(candidate.get("country"))}</summary>'
                f'<p><strong>Candidate ID:</strong> '
                f'{e(candidate.get("object_id"))}</p>'
                f'<p><strong>Type:</strong> '
                f'{e(candidate.get("object_type"))}</p>'
                f'<p><strong>Match reason:</strong> '
                f'{e(candidate.get("match_reason"))}</p>'
                '<p><small>Candidate identity has not been '
                'independently confirmed.</small></p>'
                '<form method="get" action="/">'
                f'<input type="hidden" name="place" value="{e(result["query"]["place"])}">'
                f'<input type="hidden" name="country" value="{e(result["query"].get("country", ""))}">'
                f'<button type="submit" name="candidate_id" value="{e(candidate.get("object_id"))}">'
                'Select this candidate</button>'
                '</form>'
                '</details>'
            )
        if result.get("ownership_chain_candidates"):
            chunks.append('<h2>Ownership chain candidates</h2><p>An asset-owner statement and an upstream holding statement share a registered entity name. The intermediate entity may hold other assets, and its own share in this asset is not stated, so no indirect interest is calculated.</p>'
                          + table([{**c, "upstream_text": "; ".join(f'{h["holder_mention"] or "unnamed holder"} holds {h["percentage"]}% of {c["intermediate_entity"]} ({h["source_id"]}, p.{h["page"]})' for h in c["upstream_holdings"]),
                                    "owner_text": f'{len(c["asset_owner_claim_ids"])} statement(s): asset owned by {c["intermediate_entity"]}',
                                    "interest_text": "Not calculated — intermediate share in the asset not stated"} for c in result["ownership_chain_candidates"]],
                                  [("upstream_text", "Upstream holding"), ("owner_text", "Asset owner"), ("interest_text", "Indirect interest"), ("note", "Next action")]))
        if result.get("related_entity_claims"):
            chunks.append('<h2>Related entity and business-perimeter statements</h2><p>Statements about registered companies or business perimeters around this asset. They are not asset-level fields: a 100% holding in a company, or a price for a business, is not a holding in or a price for the mine.</p>')
            for claim in [c for c in result["related_entity_claims"] if c["field"] != "financing_type"]:
                money = f' · {e(claim.get("currency") or "currency unresolved")} · {e(claim.get("amount_type"))}' if claim["field"] == "financing_amount" else ""
                chunks.append(f'<article class="card"><strong>{e(claim["field"])}: {e(claim["value"])}</strong>{money} · draft'
                              f'<p>{e(claim["related_entity_name"])} ({e(claim["target_type"])}) · Actor: {e(claim.get("actor_mention"))} ({e(claim.get("actor_attribution", "explicit"))}) · Effective date: {e(claim.get("effective_date"))}</p>'
                              f'<blockquote>{e(claim["supporting_text"])}</blockquote><small>{source_link(claim.get("source_url"))} · {e(claim.get("source_title") or claim["source_id"])} · {e(claim.get("page_section") or claim.get("page"))}</small></article>')
        if result.get("alias_leads"):
            chunks.append('<h2>Names defined in source documents</h2><p>Report definitions that name a registered target. A definition can refer to a legal entity or business rather than the asset. Review before adding a term to the catalogue.</p>'
                          + table(result["alias_leads"], [("defined_term", "Defined term"), ("names_registered_target", "Names"), ("status", "Status"), ("definition_text", "Definition"), ("source_title", "Source"), ("page", "Page")]))
        if result.get("table_evidence"):
            chunks.append('<h2>Table evidence for review</h2><p>These are machine-read cells. Matching a name does not confirm a facility or a fact. Merged cells are left empty, and unsupported layouts remain evidence only. Full cells and coordinates are in JSON; previews show at most 30 rows.</p>')
            for item in result["table_evidence"]:
                rows = item["rows"]
                width = max((len(r) for r in rows), default=0)
                preview = [{"row": i, **{str(c["column"]): c["text"] for c in row}} for i,row in enumerate(rows[:30], 1)]
                chunks.append(f'<article class="card"><strong>{e(item.get("source_title") or item["source_id"])}</strong> · {e(item["page_section"])} · draft'
                              f'<p>{e(item["structure_status"])} · {e(item["table_method"])} · {source_link(item.get("source_url"))}</p>'
                              + table(preview, [("row", "Row"), *[(str(i), f"Column {i}") for i in range(1,width+1)]])
                              + f'<details><summary>Matched cells and provenance</summary><pre>{e({k:item.get(k) for k in ("matched_cells", "table_bbox", "source_hash", "source_index_sha256", "table_text_sha256", "text_offset_basis")})}</pre></details></article>')
        if result.get("conflict_groups"):
            chunks.append('<h2>Conflicting field drafts</h2><p>Both versions are retained. No preferred value has been selected.</p>' + table(result["conflict_groups"],
                          [("field", "Field"), ("values", "Source values"), ("effective_date", "Stated date"), ("status", "Review reason"), ("claim_ids", "Claim IDs")]))
        if result.get("transaction_candidates"):
            chunks.append('<details class="card"><summary>Document transaction candidates — excluded from aggregation</summary>' + table(result["transaction_candidates"],
                          [("transaction_candidate_id", "Candidate ID"), ("source_event_id", "Source event ID"), ("amount_observations", "Amount observations"), ("parent_candidate_ids", "Parent candidates"),
                           ("claim_ids", "Amount claims"), ("aggregation_status", "Aggregation status")]) + '</details>')
        if result.get("event_match_candidates"):
            chunks.append('<h2>Possible repeated loans</h2><p>These observations may describe one event. They remain separate and excluded from totals until reviewed.</p>' + table(result["event_match_candidates"],
                          [("claim_ids", "Claims"), ("observations", "Source observations"), ("amount_comparison", "Amount comparison"), ("source_independence", "Source independence"), ("status", "Status")]))
        chunks.append('<h2>Facility information</h2>' + table(data["Complexes_Facilities"], [("canonical_name", "Name"), ("mineral", "Mineral"), ("latitude", "Latitude"), ("longitude", "Longitude"), ("review_state", "Status")]))
        chunks.append('<h2>Companies, relationships, and transactions</h2>' + table(data["Entities"], [("object_id", "Entity ID"), ("canonical_name", "Company name"), ("jurisdiction", "Jurisdiction")]))
        for label, name, fields in [
            ("Relationships", "Relationships", [("subject_id", "Subject"), ("relationship_type", "Relationships"), ("object_id", "Object"), ("value", "Value"), ("effective_date", "Date")]),
            ("Transactions", "Transactions_Crosswalk", [("transaction_id", "Transaction ID"), ("amount_type", "Amount type"), ("amount", "Amount"), ("currency", "Currency"), ("parent_id", "Parent transaction"), ("aggregation_status", "Aggregation status")]),
            ("Structured drafts and provenance", "Evidence_Claim_Checks", [("object_id", "Object"), ("field", "Field"), ("value", "Source value"), ("source_file", "File"), ("source_sheet", "Sheet"), ("source_row", "Row"), ("source_url", "Source URL"), ("effective_date", "Effective date"), ("retrieved_at", "Retrieved at"), ("review_state", "Review status")]),
            ("Data QC", "QC_Report", [("code", "Check"), ("severity", "Severity"), ("message", "Description")]),
        ]:
            chunks.append(f'<details class="card"><summary>{label}（{len(data[name])}）</summary>{table(data[name], fields)}</details>')
        if result.get("unlinked_same_file_transactions"):
            chunks.append('<h2>Unlinked transactions in the same input file</h2><p>These rows come from the file that defines this asset but name no facility. They are not attributed to the asset and are excluded from totals until a researcher links or rejects them.</p>'
                          + table(result["unlinked_same_file_transactions"], [("source_transaction_id", "Source ID"), ("transaction_type", "Type"), ("amount", "Amount"), ("currency", "Currency"),
                                  ("date", "Date"), ("acquirer_names", "Acquirer"), ("seller_names", "Seller"), ("next_action", "Next action")]))
        if result["discovery_hits"]:
            chunks.append(f'<details class="card"><summary>Discovery leads (catalogues, not factual evidence) ({len(result["discovery_hits"])})</summary>')
            for claim in result["discovery_hits"]:
                chunks.append(f'<article class="card"><strong>{e(claim.get("source_title") or claim["source_id"])}</strong> · {e(claim["page_section"])}<blockquote>{e(claim["value"])}</blockquote><small>{source_link(claim.get("source_url"))} · Retrieved {e(claim.get("retrieved_at"))} · draft</small></article>')
            chunks.append('</details>')
        chunks.append('<h2>Required-source coverage</h2>' + table(result["required_sources"], [("family", "Source family"), ("registered", "Registered"), ("retrieved", "Retrieved"), ("matched_passages", "Matched passages"), ("verified", "Verified"), ("status", "Status")]))
        chunks.append('<details class="card"><summary>Source access records</summary>' + table(result["source_coverage"], [("source_id", "Source"), ("access_status", "Access status"), ("retrieved_at", "Retrieval date"), ("published_date", "Publication date"), ("matched_passages", "Matches"), ("error", "Error")]) + '</details>')
        chunks.append('<h2>Human follow-up</h2>' + table(result["issues"], [("issue_type", "Type"), ("question", "Next action"), ("source_id", "Source"), ("alerts", "Source alert")]))
        chunks.append('</details>')
        chunks.append(f'<p><small>{e(result["scope"]["limitations"])} {e(result.get("extraction_scope", {}).get("limitations", ""))}</small></p>')
    chunks.append('<footer>MGC Research · Foundation v0.2 · Traceable drafts, human approval</footer></main></html>')
    return "".join(chunks)


def save_reports(results: list[dict], output: Path) -> dict[str, str]:
    # Fail before any write. Researcher-edited runs must never be overwritten.
    if output.exists():
        raise PipelineError(f"Output directory exists: {output}; choose a new run directory")
    output.mkdir(parents=True)
    atomic_json(output / "results.json", {"schema_version": "location-search/1", "results": results})
    (output / "report.html").write_text(render(results), encoding="utf-8")
    return {"html": str((output / "report.html").resolve()), "json": str((output / "results.json").resolve())}
