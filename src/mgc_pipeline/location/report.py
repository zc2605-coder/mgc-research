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
        chunks.append(f'<div class="card"><form method="get" action="/"><label>Location, mine, or country<input name="place" required maxlength="200" value="{e(current.get("place", ""))}" placeholder="e.g. TFM / Brazil / Example Copper Mine"></label><label>Country filter (optional; use the dataset label)<input name="country" maxlength="200" value="{e(current.get("country", ""))}"></label><button type="submit">Search</button><button name="format" value="json" type="submit">Download JSON</button></form><small>Search uses the data and source snapshots loaded at startup. Restart after adding inputs.</small></div>')
    if error:
        chunks.append(f'<p class="banner">{e(error)}</p>')
    for result in results:
        data = result["tables"]
        chunks.append(f'<h2>Query: {e(result["query"]["place"])}</h2><p>{len(result["candidates"])} place candidates · {len(data["Evidence_Claim_Checks"])} structured drafts · {len(result["document_claims"])} evidence passages</p>')
        if any(i["issue_type"] == "ambiguous_place" for i in result["issues"]):
            chunks.append('<p class="banner">Multiple candidates or asset levels remain unresolved. Candidate counts are not counts of confirmed mines.</p>')
        chunks.append(table(result["candidates"], [("name", "Place candidate"), ("country", "Country"), ("object_type", "Type"), ("match_reason", "Match reason")]))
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
        chunks.append('<h2>Facility information</h2>' + table(data["Complexes_Facilities"], [("canonical_name", "Name"), ("mineral", "Mineral"), ("latitude", "Latitude"), ("longitude", "Longitude"), ("review_state", "Status")]))
        chunks.append('<h2>Companies, relationships, and transactions</h2>' + table(data["Entities"], [("object_id", "Entity ID"), ("canonical_name", "Company name"), ("jurisdiction", "Jurisdiction")]))
        for label, name, fields in [
            ("Relationships", "Relationships", [("subject_id", "Subject"), ("relationship_type", "Relationships"), ("object_id", "Object"), ("value", "Value"), ("effective_date", "Date")]),
            ("Transactions", "Transactions_Crosswalk", [("transaction_id", "Transaction ID"), ("amount_type", "Amount type"), ("amount", "Amount"), ("currency", "Currency"), ("parent_id", "Parent transaction"), ("aggregation_status", "Aggregation status")]),
            ("Structured drafts and provenance", "Evidence_Claim_Checks", [
           ("object_id", "Object"),("field", "Field"), ("value", "Source value"),("source_file", "File"), ("source_sheet", "Sheet"),("source_row", "Row"), ("source_url", "Source URL"),("effective_date", "Effective date"),("retrieved_at", "Retrieved at"),("review_state", "Review status"),]),
            ("Data QC", "QC_Report", [("code", "Check"), ("severity", "Severity"), ("message", "Description")]),
        ]:
            chunks.append(f'<details class="card"><summary>{label}（{len(data[name])}）</summary>{table(data[name], fields)}</details>')
        for heading, name in [("Evidence passages (not yet established as facts)", "document_claims"), ("Discovery leads (catalogues, not factual evidence)", "discovery_hits")]:
            chunks.append(f'<h2>{heading}</h2>')
            for claim in result[name]:
                chunks.append(f'<article class="card"><strong>{e(claim.get("source_title") or claim["source_id"])}</strong> · {e(claim["page_section"])}<blockquote>{e(claim["value"])}</blockquote><small>{source_link(claim.get("source_url"))} · Retrieved {e(claim.get("retrieved_at"))} · draft</small></article>')
        chunks.append('<h2>Required-source coverage</h2>' + table(result["required_sources"], [("family", "Source family"), ("registered", "Registered"), ("retrieved", "Retrieved"), ("matched_passages", "Matched passages"), ("verified", "Verified"), ("status", "Status")]))
        chunks.append( '<details class="card">'  '<summary>Source access records</summary>' + table(result["source_coverage"], [ ("source_id", "Source"), ("access_status", "Access status"),  ("retrieved_at", "Retrieval date"), ("published_date", "Publication date"), ("matched_passages", "Matches"),  ("error", "Error"), ]) + '</details>')
        chunks.append('<h2>Human follow-up</h2>' + table(result["issues"], [("issue_type", "Type"), ("question", "Next action"), ("source_id", "Source"), ("alerts", "Source alert")]))
        chunks.append(f'<p><small>{e(result["scope"]["limitations"])}</small></p>')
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
