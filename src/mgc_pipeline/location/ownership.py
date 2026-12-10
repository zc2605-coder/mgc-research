
"""Visualize candidate ownership chains in self-contained HTML reports."""

from __future__ import annotations

from html import escape
from textwrap import wrap


def _text(value):
    return escape(str(value if value is not None else "Unknown"))


def _node(x, y, label, fill, stroke):
    lines = wrap(str(label or "Unknown"), width=36)
    lines = lines[:3]

    parts = [
        f'<rect x="{x}" y="{y}" width="300" height="80" '
        f'rx="10" fill="{fill}" stroke="{stroke}"/>',
        f'<text x="{x + 150}" y="{y + 22}" '
        'text-anchor="middle" font-size="13" '
        'font-weight="600" fill="#19352e">'
    ]

    for i, line in enumerate(lines):
        parts.append(
            f'<tspan x="{x + 150}" dy="{0 if i == 0 else 17}">'
            f'{_text(line)}</tspan>'
        )

    parts.append("</text>")
    return "".join(parts)
def _render_equity_graph(target, relations, names):
    """Render a multi-shareholder SVG diagram."""

    if not relations:
        return ""

    n = len(relations)

    node_width = 300
    spacing = 40
    margin = 30

    width = max(
        640,
        n * node_width + (n - 1) * spacing + 2 * margin
    )

    height = 300
    center = width / 2

    chunks = [
        '<div class="scroll">',
        f'<svg viewBox="0 0 {width} {height}" '
        f'width="{width}" role="img" '
        'aria-label="Candidate equity relationships" '
        'xmlns="http://www.w3.org/2000/svg">'
    ]

    for i, relation in enumerate(relations):

        holder = relation.get("subject_id")
        name = names.get(holder, holder)

        try:
            percentage = float(relation.get("value"))

            if 0 <= percentage <= 100:
                share = f"{percentage:g}%"
            else:
                share = "Share unknown"

        except (TypeError, ValueError):
            share = "Share unknown"

        x = (
            center
            - (n * node_width + (n - 1) * spacing) / 2
            + i * (node_width + spacing)
        )

        cx = x + node_width / 2

        target_x = center + (
            (i + 1) / (n + 1) - 0.5
        ) * 240

        chunks.extend([
            _node(
                x, 15, name,
                "#dbeafe", "#5282ba"
            ),

            f'<path d="M{cx} 95 V145 '
            f'H{target_x} V205" '
            'fill="none" stroke="#64748b" '
            'stroke-width="2"/>',

            f'<path d="M{target_x - 6} 197 '
            f'L{target_x} 206 '
            f'L{target_x + 6} 197" '
            'fill="none" stroke="#64748b" '
            'stroke-width="2"/>',

            f'<text x="{cx + 10}" y="120" '
            'font-size="14" font-weight="600" '
            f'fill="#19352e">{_text(share)}</text>'
        ])

    chunks.append(
        _node(
            center - 150,
            210,
            names.get(target, target),
            "#dcfce7",
            "#45966a"
        )
    )

    chunks.append("</svg></div>")

    return "".join(chunks)
def _render_structured_equity(result):
    """Render equity relationships from imported datasets."""

    tables = result.get("tables", {})

    names = {
        row["object_id"]: row.get("canonical_name") or row["object_id"]
        for row in tables.get("Entities", [])
    }
    # Equity can also point at a site or complex; name complexes by their sites.
    sites = tables.get("Complexes_Facilities", [])
    for row in sites:
        name = row.get("canonical_name") or row["object_id"]
        children = [
            r.get("canonical_name") for r in sites
            if r.get("complex_id") == row["object_id"] and r.get("canonical_name")
        ]
        if children:
            name = f'{", ".join(children)} complex ({name})'
        names.setdefault(row["object_id"], name)

    groups = {}

    for relation in tables.get("Relationships", []):
        if relation.get("relationship_type") != "equity":
            continue

        target = relation.get("object_id")
        holder = relation.get("subject_id")

        if not target or not holder:
            continue

        groups.setdefault(target, []).append(relation)

    chunks = []

    for target, relations in groups.items():

        chunks.append(
            '<article class="card">'
            '<h3>Structured equity relationships</h3>'
            f'<p><strong>{_text(names.get(target, target))}</strong></p>'
            '<p class="sub">Imported dataset records; '
            'ownership and dates require verification.</p>'
        )
        chunks.append(
            _render_equity_graph(target, relations, names)
        )

        for relation in relations:

            holder = relation.get("subject_id")
            name = names.get(holder, holder)
            value = relation.get("value")

            try:
                share = f"{float(value):g}%"
            except (TypeError, ValueError):
                share = "Share unknown"

            chunks.extend([
                '<div style="margin:16px 0">',
                '<strong>',
                _text(name),
                f' - {_text(share)}</strong>',
            ])

            try:
                percentage = float(value)

                if 0 <= percentage <= 100:
                    chunks.append(
                        '<div style="background:#e5e7eb;'
                        'height:18px;border-radius:5px">'
                        f'<div style="width:{percentage}%;'
                        'height:18px;background:#5282ba;'
                        'border-radius:5px"></div></div>'
                    )

            except (TypeError, ValueError):
                pass

            chunks.extend([
                '<details>',
                '<summary>Evidence and review details</summary>',
                f'<p>Source: {_text(relation.get("source_namespace"))}</p>',
                f'<p>Relationship ID: {_text(relation.get("relationship_id"))}</p>',
                f'<p>Evidence IDs: {_text(relation.get("evidence_ids"))}</p>',
                f'<p>Denominator: {_text(relation.get("denominator"))}</p>',
                f'<p>Effective date: {_text(relation.get("effective_date"))}</p>',
                f'<p>End date: {_text(relation.get("end_date"))}</p>',
                f'<p>Review state: {_text(relation.get("review_state"))}</p>',
                '</details></div>'
            ])

        chunks.append('</article>')

    return "".join(chunks)

def _render_acquisition_timeline(selected):
    """Render reported acquisition events without inferring cumulative shares."""

    if not selected:
        return ""

    chunks = [
        '<div style="margin:24px 0">',
        '<h3>Acquisition timeline</h3>',
        '<p class="sub">Reported acquisition events. '
        'Percentages are not cumulative ownership shares.</p>',
        '<div style="border-left:3px solid #94a3b8;'
        'margin-left:12px;padding-left:24px">'
    ]

    for key, evidence in selected:

        claim = evidence[0]

        actor = claim.get("actor_mention") or "Unknown shareholder"
        target = claim.get("target_mention") or "Unknown target"
        date = key[3] or "Date unknown"
        percentage = key[2]
        holding_type = key[5] or "Not specified"

        chunks.extend([
            '<div style="position:relative;margin:24px 0">',

            '<span style="position:absolute;left:-32px;'
            'top:4px;width:13px;height:13px;'
            'border-radius:50%;background:#5282ba"></span>',

            f'<small>{_text(date)}</small>',

            f'<h3 style="margin:6px 0">{_text(actor)}</h3>',

            f'<strong style="font-size:24px;color:#285d91">'
            f'{percentage:g}%</strong>',

            '<div style="background:#e5e7eb;'
            'height:12px;border-radius:6px;margin:8px 0">',

            f'<div style="width:{percentage}%;height:12px;'
            'background:#5282ba;border-radius:6px"></div>',

            '</div>',

            f'<p>Target: {_text(target)}</p>',

            f'<p>Holding type: {_text(holding_type)}</p>',

            '<details>',
            '<summary>Sources and evidence</summary>'
        ])

        for source in evidence:
            chunks.extend([
                '<blockquote>',
                f'<p>Source: {_text(source.get("source_title") or source.get("source_id"))}</p>',
                f'<p>Page: {_text(source.get("page"))}</p>',
                f'<p>{_text(source.get("supporting_text"))}</p>',
                f'<p>Claim ID: {_text(source.get("claim_id"))}</p>',
                f'<p>Denominator: {_text(source.get("denominator"))}</p>',
                f'<p>Review state: {_text(source.get("review_state"))}</p>',
                '</blockquote>'
            ])

        chunks.extend([
            '</details>',
            '</div>'
        ])

    chunks.append('</div></div>')

    return "".join(chunks)

def _render_reported_ownership(result):
    """Render reported holdings and historical acquisitions."""

    claims = result.get("field_claims", [])

    groups = {}

    for claim in claims:

        if claim.get("field") != "ownership_percentage":
            continue

        actor = claim.get("actor_mention") or "Unknown shareholder"
        target = claim.get("target_mention") or "Unknown target"
        date = claim.get("effective_date")
        kind = claim.get("observation_kind")
        value = claim.get("value")
        holding_type = claim.get("direct_or_indirect")

        try:
            percentage = float(value)

            if not 0 <= percentage <= 100:
                continue

        except (TypeError, ValueError):
            continue

        key = (
            actor.casefold(),
            target.casefold(),
            percentage,
            date,
            kind,
            holding_type,
            claim.get("denominator")
        )

        groups.setdefault(key, []).append(claim)

    if not groups:
        return ""

    chunks = []

    sections = [
        ("Ownership history", "acquired_interest"),
        ("Reported equity holdings", "holding")
    ]

    for title, observation_kind in sections:

        selected = [
            (key, evidence)
            for key, evidence in groups.items()
            if key[4] == observation_kind
        ]

        if not selected:
            continue

        selected.sort(key=lambda item: item[0][3] or "9999")
        if observation_kind == "acquired_interest":
            chunks.append(_render_acquisition_timeline(selected))
            continue

        chunks.extend([
            '<details class="card">',
            f'<summary><strong>{title}</strong> ({len(selected)} reported in documents)</summary>',
            '<p class="sub">Reported ownership observations. '
            'Identity, dates and percentages require human verification.</p>'
        ])

        for key, evidence in selected:

            claim = evidence[0]

            actor = claim.get("actor_mention")
            target = claim.get("target_mention")
            percentage = key[2]
            date = key[3] or "Date unknown"
            holding_type = key[5] or "Not specified"

            chunks.extend([
                '<div style="border-left:3px solid #5282ba;'
                'padding:12px 16px;margin:18px 0">',

                f'<small>{_text(date)}</small>',

                f'<h3 style="margin:4px 0">'
                f'{_text(actor)} - {percentage:g}%</h3>',

                f'<p>Target: {_text(target)}</p>',

                f'<p>Holding type: {_text(holding_type)}</p>',

                '<details>',
                f'<summary>Evidence and review details '
                f'({len(evidence)} observations)</summary>'
            ])

            for source in evidence:

                chunks.extend([
                    '<blockquote>',

                    f'<p>Source: '
                    f'{_text(source.get("source_title") or source.get("source_id"))}</p>',

                    f'<p>Page: {_text(source.get("page"))}</p>',

                    f'<p>{_text(source.get("supporting_text"))}</p>',

                    f'<p>Claim ID: {_text(source.get("claim_id"))}</p>',

                    f'<p>Denominator: {_text(source.get("denominator"))}</p>',

                    f'<p>Review state: {_text(source.get("review_state"))}</p>',

                    '</blockquote>'
                ])

            chunks.extend([
                '</details>',
                '</div>'
            ])

        chunks.append('</details>')

    return "".join(chunks)
def render_ownership(result: dict) -> str:
    """Render ownership hypotheses without inferring asset-level shares."""

    chains = result.get("ownership_chain_candidates", [])

    chunks = [
        '<h2>Ownership visualization</h2>',
        '<p class="sub">Candidate ownership relationships '
        'extracted from registered sources.</p>'
    ]
    structured_equity = _render_structured_equity(result)
    reported_ownership = _render_reported_ownership(result)

    if structured_equity:
        chunks.append(structured_equity)

    if reported_ownership:
        chunks.append(reported_ownership)

    if not chains and not structured_equity and not reported_ownership:
        chunks.append(
            '<p><small>No ownership chain identified in this '
            'search scope. This does not establish absence '
            'of ownership relationships.</small></p>'
        )
        return "".join(chunks)

    candidates = {
        c.get("object_id"): c.get("name")
        for c in result.get("candidates", [])
    }

    chain_count = sum(len(c.get("upstream_holdings", [])) for c in chains)
    if chain_count:
        chunks.append(
            '<details class="card"><summary><strong>Candidate ownership chains</strong> '
            f'({chain_count} from documents)</summary>'
        )

    for chain in chains:
        intermediate = chain.get("intermediate_entity")
        assets = [
            candidates.get(i) or i
            for i in chain.get("asset_candidate_ids", [])
        ]

        asset_name = ", ".join(assets) or "Unresolved asset"

        for holding in chain.get("upstream_holdings", []):
            holder = holding.get("holder_mention")
            percentage = holding.get("percentage")

            share = (
                f"{percentage}%"
                if percentage is not None
                else "Share unknown"
            )

            source = holding.get("source_id")
            page = holding.get("page")

            chunks.extend([
                '<article class="card">',
                '<strong>Candidate ownership chain</strong>',
                '<div class="scroll">',
                '<svg viewBox="0 0 640 410" '
                'width="640" role="img" '
                'aria-label="Candidate ownership chain" '
                'xmlns="http://www.w3.org/2000/svg">',

                _node(
                    170, 10, holder,
                    "#dbeafe", "#5282ba"
                ),

                '<path d="M320 90 V145" '
                'stroke="#64748b" stroke-width="2"/>',

                '<path d="M314 137 L320 146 L326 137" '
                'fill="none" stroke="#64748b" '
                'stroke-width="2"/>',

                '<text x="332" y="115" font-size="13" '
                f'fill="#19352e">{_text(share)}</text>',

                _node(
                    170, 150, intermediate,
                    "#ede9fe", "#8b75c6"
                ),

                '<path d="M320 230 V305" '
                'stroke="#64748b" stroke-width="2" '
                'stroke-dasharray="6 4"/>',

                '<path d="M314 297 L320 306 L326 297" '
                'fill="none" stroke="#64748b" '
                'stroke-width="2"/>',

                '<text x="332" y="260" font-size="12" '
                'fill="#19352e">Reported owner</text>',

                '<text x="332" y="277" font-size="12" '
                'fill="#19352e">Asset share unknown</text>',

                _node(
                    170, 310, asset_name,
                    "#dcfce7", "#45966a"
                ),

                '</svg></div>',

                '<details>',
                '<summary>Evidence and review details</summary>',

                f'<p>Source: {_text(source)}'
                f' · Page: {_text(page)}</p>',

                '<p>Holding type: '
                f'{_text(holding.get("direct_or_indirect"))}</p>',

                '<p>Review state: '
                f'{_text(chain.get("review_state", "draft"))}</p>',

                '<p>Effective interest: not calculated.</p>',

                f'<p>{_text(chain.get("note"))}</p>',

                '</details></article>'
            ])

    if chain_count:
        chunks.append('</details>')

    return "".join(chunks)
