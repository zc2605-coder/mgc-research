
"""Evidence-based financial actor network visualization."""

from textwrap import wrap

from .financing import (
    _text,
    _transaction_claims,
    _unique_values,
    _transaction_label,
    _observation_money,
)


def _node(x, y, label, subtitle, color):
    """Render a readable SVG node."""

    lines = wrap(str(label), width=32) or ["Unknown"]

    visible = lines[:3]

    if len(lines) > 3:
        visible[-1] += "..."

    chunks = [
        f'<g><title>{_text(label)} — {_text(subtitle)}</title>',
        f'<rect x="{x}" y="{y}" width="260" height="100" '
        f'rx="8" fill="#f8fafc" stroke="{color}" '
        'stroke-width="1.5"/>',
    ]

    for i, line in enumerate(visible):
        chunks.append(
            f'<text x="{x + 130}" y="{y + 22 + i * 15}" '
            'text-anchor="middle" font-size="12" '
            'fill="#1e293b">'
            f'{_text(line)}</text>'
        )

    chunks.append(
        f'<text x="{x + 130}" y="{y + 83}" '
        'text-anchor="middle" font-size="11" '
        f'font-weight="bold" fill="{color}">'
        f'{_text(subtitle)}</text></g>'
    )

    return "".join(chunks)


def _edge(x1, y1, x2, y2):
    """Candidate relationship, not a confirmed transfer."""

    middle = (y1 + y2) / 2

    return (
        f'<path d="M {x1} {y1} V {middle} '
        f'H {x2} V {y2}" '
        'stroke="#64748b" stroke-width="1.5" '
        'stroke-dasharray="6 4" fill="none"/>'
    )


def _amounts(transaction, claims):

    return list(dict.fromkeys(
        _observation_money(observation, claims)
        for observation in transaction.get(
            "amount_observations", []
        )
    ))


def _is_facility(transaction):

    return any(
        observation.get("amount_type") == "loan_agreement_amount"
        and observation.get("amount_scope") == "facility_total"
        for observation in transaction.get(
            "amount_observations", []
        )
    )


def _render_network(transaction, children, claims):

    rows = _transaction_claims(transaction, claims)

    borrowers = _unique_values(rows, "borrower_mentions")
    signatories = _unique_values(rows, "signatory_mentions")
    targets = _unique_values(rows, "target_mention")
    dates = _unique_values(rows, "effective_date")
    equity = _unique_values(rows, "purpose_equity_percentage")

    lenders = []

    for child in children:

        child_rows = _transaction_claims(child, claims)

        names = _unique_values(child_rows, "lender_text")

        amounts = _amounts(child, claims)

        if names:
            lenders.append((
                " / ".join(map(str, names)),
                amounts,
                _transaction_label(child, claims),
            ))

    if not lenders:

        names = _unique_values(rows, "lender_text")

        if names:
            lenders.append((
                " / ".join(map(str, names)),
                [],
                "Reported lender group",
            ))

    parties = [
        (str(name), "Borrower")
        for name in borrowers
    ]

    parties.extend(
        (str(name), "Signatory")
        for name in signatories
    )

    count = max(len(lenders), len(parties), len(targets), 1)

    width = max(600, count * 290)
    center = width / 2

    def position(index, total):
        return (width - total * 290) / 2 + index * 290 + 15

    chunks = [
        '<article class="card">',
        f'<h3>{_text(_transaction_label(transaction, claims))}</h3>',
        '<p>Reported date: '
        f'{_text(" / ".join(map(str, dates)) or "Unknown")}</p>',
        '<div style="overflow-x:auto">',
        f'<svg viewBox="0 0 {width} 620" '
        f'width="{width}" height="620" '
        'role="img" aria-label="Financial actor network" '
        'xmlns="http://www.w3.org/2000/svg">',
    ]

    # Level 1: reported lenders or lender groups.

    for i, (name, amounts, label) in enumerate(lenders):

        x = position(i, len(lenders))

        chunks.append(
            _edge(x + 130, 120, center, 180)
        )

        chunks.append(
            _node(x, 20, name, label, "#2563eb")
        )

    # Level 2: financing agreement.

    facility_amounts = _amounts(transaction, claims)

    chunks.append(
        _node(
            center - 130,
            180,
            _transaction_label(transaction, claims),
            "Reported financing agreement",
            "#2563eb",
        )
    )

    # Level 3: borrowers and signatories.
    # Their roles are preserved separately.

    for i, (name, role) in enumerate(parties):

        x = position(i, len(parties))

        chunks.append(
            _edge(center, 280, x + 130, 340)
        )

        chunks.append(
            _node(x, 340, name, role, "#b45309")
        )

    # Level 4: reported acquisition targets.
    # Connect to the financing event, not to an
    # inferred company ownership relationship.

    for i, target in enumerate(targets):

        x = position(i, len(targets))

        chunks.append(
            f'<path d="M {center - 130} 230 '
            f'H 5 V 470 H {x + 130} V 500" '
            'stroke="#15803d" stroke-width="1.5" '
            'stroke-dasharray="6 4" fill="none"/>'
        )

        chunks.append(
            _node(
                x,
                500,
                target,
                "Reported financing target",
                "#15803d",
            )
        )

    chunks.extend(["</svg>", "</div>"])

    # Preserve complete monetary observations.

    chunks.append("<h4>Reported facility amounts</h4>")

    for amount in facility_amounts:
        chunks.append(f"<p>{amount}</p>")

    if equity:
        chunks.append(
            "<p>Reported equity interest financed (%): "
            f'{_text(" / ".join(map(str, equity)))}</p>'
        )

    # Never allocate a collective amount to each lender.

    if lenders:
        chunks.append("<h4>Reported lender contributions</h4>")

        for name, amounts, label in lenders:

            chunks.append(
                f"<p><strong>{_text(name)}</strong>"
                f" — {_text(label)}</p>"
            )

            for amount in amounts:
                chunks.append(f"<p>{amount}</p>")

    # Evidence and event identifiers.

    chunks.extend([
        "<details>",
        "<summary>Network sources and evidence</summary>",
        "<p>Transaction candidate ID: "
        f'{_text(transaction.get("transaction_candidate_id"))}</p>',
    ])

    evidence_rows = list(rows)

    for child in children:
        evidence_rows.extend(
            _transaction_claims(child, claims)
        )

    seen = set()

    for claim in evidence_rows:

        claim_id = claim.get("claim_id")

        if claim_id in seen:
            continue

        seen.add(claim_id)

        chunks.extend([
            "<blockquote>",
            f'<p>Source: {_text(claim.get("source_title") or claim.get("source_id"))}</p>',
            f'<p>Page: {_text(claim.get("page"))}</p>',
            f'<p>Claim ID: {_text(claim_id)}</p>',
            f'<p>{_text(claim.get("supporting_text"))}</p>',
            "</blockquote>",
        ])

    chunks.extend(["</details>", "</article>"])

    return "".join(chunks)


def render_financial_network(result: dict) -> str:
    """Render independent candidate financing networks."""

    transactions = result.get("transaction_candidates", [])

    claims = {
        claim["claim_id"]: claim
        for claim in result.get("field_claims", [])
        if claim.get("claim_id")
    }

    facilities = [
        transaction
        for transaction in transactions
        if _is_facility(transaction)
    ]

    if not facilities:
        return ""

    chunks = [
        '<section class="card">',
        "<h2>Financial actor network</h2>",
        '<p class="banner">'
        "Candidate relationships — human review required. "
        "No automatic identity matching, currency conversion "
        "or financial aggregation is performed. "
        "Signatories are not automatically borrowers."
        "</p>",
    ]

    for facility in facilities:

        facility_id = facility.get("transaction_candidate_id")

        children = [
            transaction
            for transaction in transactions
            if facility_id
            and facility_id in transaction.get(
                "parent_candidate_ids", []
            )
            and transaction.get("transaction_candidate_id")
            != facility_id
            and transaction.get("parent_link_status")
            != "cyclic_source_labels_require_review"
        ]

        chunks.append(
            _render_network(facility, children, claims)
        )

    chunks.append("</section>")

    return "".join(chunks)
