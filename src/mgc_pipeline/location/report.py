"""Escaped, self-contained HTML and lossless JSON reports."""
from __future__ import annotations

from html import escape
from pathlib import Path
from urllib.parse import urlparse

from ..errors import PipelineError
from ..models import dumps
from ..research.store import atomic_json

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
@media(max-width:600px){main{padding:22px 14px}h1{font-size:27px}}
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
        chunks.append(f'<h2>Query: {e(result["query"]["place"])}</h2><p>{len(result["candidates"])} place candidates · {len(data["Evidence_Claim_Checks"])} imported drafts · {len(result.get("field_claims", []))} extracted field drafts · {len(result["document_claims"])} evidence passages</p>')
        if any(i["issue_type"] == "ambiguous_place" for i in result["issues"]):
            chunks.append('<p class="banner">Multiple candidates or asset levels remain unresolved. Candidate counts are not counts of confirmed mines.</p>')
        chunks.append(table(result["candidates"], [("name", "Place candidate"), ("country", "Country"), ("object_type", "Type"), ("match_reason", "Match reason"), ("object_id", "Candidate ID"), ("selected", "Included")]))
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
        chunks.append('<h2>Extracted field drafts</h2><p>Fields come from statement rules, bounded context or explicit asset rows in tables. Check context anchors or the original table headers and row before accepting an association. Candidate links and company identities remain unconfirmed. Missing fields mean no supported extraction, not verified absence.</p>')
        chunks.append(table(result.get("field_coverage", []), [("field", "Field"), ("draft_claims", "Drafts"), ("status", "Coverage")]))
        for claim in result.get("field_claims", []):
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
            chunks.append(f'<article class="card" id="{e(claim["claim_id"])}"><strong>{e(claim["field"])}: {e(claim["value"])}</strong> · draft'
                          f'<p><small>Meaning: {e(claim.get("amount_type") or claim.get("observation_kind", "statement"))}{currency_note} · Association: {e(claim.get("target_attribution", "explicit table row" if claim.get("table_id") else "explicit statement"))}</small></p>'
                          f'<p>{e(claim["target_mention"])} · Actor: {e(claim.get("actor_mention"))} · Effective date: {e(claim.get("effective_date"))}</p>'
                          f'{anchors}<blockquote>{e(claim["supporting_text"])}</blockquote><small>{source_link(claim.get("source_url"))} · '
                          f'{e(claim.get("source_title") or claim["source_id"])} · {e(claim.get("page_section") or claim.get("page"))}</small>'
                          f'<details><summary>Scope and provenance</summary>{table([{"key": k, "value": v} for k,v in detail.items()], [("key", "Field"), ("value", "Value")])}</details></article>')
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
        for heading, name in [("Evidence passages (not yet established as facts)", "document_claims"), ("Discovery leads (catalogues, not factual evidence)", "discovery_hits")]:
            chunks.append(f'<h2>{heading}</h2>')
            for claim in result[name]:
                chunks.append(f'<article class="card"><strong>{e(claim.get("source_title") or claim["source_id"])}</strong> · {e(claim["page_section"])}<blockquote>{e(claim["value"])}</blockquote><small>{source_link(claim.get("source_url"))} · Retrieved {e(claim.get("retrieved_at"))} · draft</small></article>')
        chunks.append('<h2>Required-source coverage</h2>' + table(result["required_sources"], [("family", "Source family"), ("registered", "Registered"), ("retrieved", "Retrieved"), ("matched_passages", "Matched passages"), ("verified", "Verified"), ("status", "Status")]))
        chunks.append('<details class="card"><summary>Source access records</summary>' + table(result["source_coverage"], [("source_id", "Source"), ("access_status", "Access status"), ("retrieved_at", "Retrieval date"), ("published_date", "Publication date"), ("matched_passages", "Matches"), ("error", "Error")]) + '</details>')
        chunks.append('<h2>Human follow-up</h2>' + table(result["issues"], [("issue_type", "Type"), ("question", "Next action"), ("source_id", "Source"), ("alerts", "Source alert")]))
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
