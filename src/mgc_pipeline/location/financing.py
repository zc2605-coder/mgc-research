
"""Financial visualization with explicit evidence and aggregation limits."""

from html import escape


def _text(value):
    if value is None or value == "":
        return "Unknown"
    return escape(str(value))


def _money(value, currency):
    try:
        amount = float(value)
        if amount >= 1e9:
            label = f"{amount / 1e9:.3g} billion"
        elif amount >= 1e6:
            label = f"{amount / 1e6:.3g} million"
        else:
            label = f"{amount:,.2f}"
    except (ValueError, TypeError):
        label = value

    return f"{_text(label)} {_text(currency)}"


def _transaction_claims(transaction, claims):
    """Retrieve original evidence for a financing candidate."""
    return [
        claims[claim_id]
        for claim_id in transaction.get("claim_ids", [])
        if claim_id in claims
    ]


def _unique_values(rows, field):
    """Preserve distinct reported values without selecting one."""
    values = []

    for row in rows:
        value = row.get(field)

        if isinstance(value, (list, tuple)):
            items = value
        else:
            items = [value]

        for item in items:
            if item is not None and item != "":
                if item not in values:
                    values.append(item)

    return values


def _transaction_label(transaction, claims):
    """Generate a readable label from reported event semantics."""
    rows = _transaction_claims(transaction, claims)

    observations = transaction.get("amount_observations", [])

    amount_types = _unique_values(
        observations, "amount_type"
    )

    financing_types = _unique_values(
        rows, "financing_type"
    )

    tranche_labels = _unique_values(
        rows, "tranche_label"
    )

    labels = {
        "loan_agreement_amount": "Loan agreement",
        "loan_tranche": "Loan tranche",
        "lender_contribution": "Lender contribution",
        "acquisition_consideration": "Acquisition price",
    }

    if tranche_labels:
        return " / ".join(map(str, tranche_labels))

    if len(amount_types) == 1:
        kind = amount_types[0]

        if kind == "loan_agreement_amount":
            if len(financing_types) == 1:
                return str(financing_types[0]).replace(
                    "_", " "
                ).capitalize()

        if kind in labels:
            return labels[kind]

    return (
        transaction.get("source_event_id")
        or "Financing candidate"
    )


def _observation_money(observation, claims):
    """Display original currency symbols without inferring USD."""
    claim = claims.get(observation.get("claim_id"), {})

    currency = (
        observation.get("currency")
        or claim.get("currency")
    )

    symbol = (
        observation.get("currency_symbol")
        or claim.get("currency_symbol")
    )

    if currency:
        return _money(observation.get("value"), currency)

    if symbol:
        return _money(
            observation.get("value"),
            f"{symbol} (unresolved currency)"
        )

    return _money(observation.get("value"), None)


def _render_transaction_metadata(transaction, claims):
    """Expose extracted parties, dates and financing purpose."""
    rows = _transaction_claims(transaction, claims)

    fields = [
        ("Reported date", "effective_date"),
        ("Borrower", "borrower_mentions"),
        ("Signatories", "signatory_mentions"),
        ("Reported lender(s)", "lender_text"),
        ("Party attribution", "party_attribution"),
        ("Target", "target_mention"),
        ("Financing type", "financing_type"),
        ("Tranche", "tranche_label"),
        ("Equity interest financed (%)",
         "purpose_equity_percentage"),
        ("Equity path", "purpose_equity_path"),
    ]

    chunks = []

    for label, field in fields:
        values = _unique_values(rows, field)

        if not values:
            continue

        content = " / ".join(
            _text(value) for value in values
        )

        chunks.append(
            f'<p><strong>{_text(label)}:</strong> '
            f'{content}</p>'
        )

    return "".join(chunks)


def _render_transaction(transaction, claims, transactions):
    event_id = transaction.get("transaction_candidate_id")
    label = _transaction_label(transaction, claims)

    chunks = [
        '<article class="card">',
        f'<h3>{_text(label)}</h3>',
        '<p class="sub">Document financing candidate — '
        'human review required</p>',
    ]

    chunks.append(
        _render_transaction_metadata(transaction, claims)
    )

    for observation in transaction.get("amount_observations", []):
        chunks.extend([
            '<div style="padding:12px;margin:8px 0;'
            'border-left:4px solid #5282ba;'
            'background:rgba(82,130,186,0.08)">',
            '<strong style="font-size:22px">',
            _observation_money(observation, claims),
            '</strong>',
            f'<p>Amount type: '
            f'{_text(observation.get("amount_type"))}</p>',
            f'<p>Amount role: '
            f'{_text(observation.get("amount_role"))}</p>',
            f'<p>Amount scope: '
            f'{_text(observation.get("amount_scope"))}</p>',
            '</div>',
        ])

    parents = transaction.get("parent_candidate_ids", [])


    if parents:
        chunks.append('<h4>Possible parent financing events</h4>')

        for parent_id in parents:
            parent = transactions.get(parent_id, {})
            
            parent_label = (
                _transaction_label(parent, claims)
                if parent else parent_id
            )

            chunks.append(
                '<div style="border-left:3px solid #d97706;'
                'padding:10px;margin:8px 0">'
                f'{_text(parent_label)}'
                '</div>'
            )

    chunks.extend([
        f'<p>Parent link status: '
        f'{_text(transaction.get("parent_link_status"))}</p>',
        f'<p>Aggregation status: '
        f'{_text(transaction.get("aggregation_status"))}</p>',
        '<details>',
        '<summary>Sources and evidence</summary>',
    ])

    for claim_id in transaction.get("claim_ids", []):
        claim = claims.get(claim_id, {})

        chunks.extend([
            '<blockquote>',
            f'<p>Actor: {_text(claim.get("actor_mention"))}</p>',
            f'<p>Target: {_text(claim.get("target_mention"))}</p>',
            f'<p>Date: {_text(claim.get("effective_date"))}</p>',
            f'<p>Source: {_text(claim.get("source_title") or claim.get("source_id"))}</p>',
            f'<p>Page: {_text(claim.get("page"))}</p>',
            f'<p>{_text(claim.get("supporting_text"))}</p>',
            f'<p>Claim ID: {_text(claim_id)}</p>',
            f'<p>Review state: {_text(claim.get("review_state"))}</p>',
            '</blockquote>',
        ])

    chunks.extend(['</details>', '</article>'])

    return "".join(chunks)


def _render_financing_graph(transactions, claims):
    """Visualize candidate event links without confirming them."""

    by_id = {
        t["transaction_candidate_id"]: t
        for t in transactions
        if t.get("transaction_candidate_id")
    }

    groups = {}

    for child in transactions:
        for parent_id in child.get("parent_candidate_ids", []):
            if parent_id not in by_id:
                continue

            if parent_id == child.get("transaction_candidate_id"):
                continue

            groups.setdefault(parent_id, []).append(child)

    if not groups:
        return ""

    chunks = [
        '<h3>Financing relationship graph</h3>',
        '<p class="sub">Dashed links represent candidate '
        'relationships requiring human review. '
        'No amounts are aggregated.</p>',
    ]

    def node(x, y, transaction):
        label = str(_transaction_label(transaction, claims))

        rows = _transaction_claims(transaction, claims)

        amounts = list(dict.fromkeys(
            _observation_money(a, claims)
            for a in transaction.get("amount_observations", [])
        ))

        amount = amounts[0] if amounts else "Unknown amount"

        if len(amounts) > 1:
            amount += f" (+{len(amounts) - 1} observations)"

        dates = _unique_values(rows, "effective_date")
        date_label = " / ".join(map(str, dates))

        short_label = label[:32]
        if len(label) > 32:
            short_label += "..."

        short_amount = amount.replace(
            " (unresolved currency)", ""
        )

        return (
            f'<g><title>{_text(label)} — {amount}</title>'
            f'<rect x="{x}" y="{y}" width="240" '
            'height="80" rx="8" fill="#eff6ff" '
            'stroke="#5282ba"/>'
            f'<text x="{x + 120}" y="{y + 20}" '
            'text-anchor="middle" font-size="12" '
            'fill="#1e293b">'
            f'{_text(short_label)}</text>'
            f'<text x="{x + 120}" y="{y + 42}" '
            'text-anchor="middle" font-size="13" '
            'font-weight="bold" fill="#285d91">'
            f'{short_amount}</text>'
            f'<text x="{x + 120}" y="{y + 63}" '
            'text-anchor="middle" font-size="11" '
            'fill="#64748b">'
            f'{_text(date_label or "Date unknown")}'
            '</text></g>'
        )


        

    for parent_id, children in groups.items():
        parent = by_id[parent_id]

        width = max(300, len(children) * 270)
        center = width / 2

        chunks.extend([
            '<div style="overflow-x:auto;margin:20px 0">',
            f'<svg viewBox="0 0 {width} 270" '
            f'width="{width}" height="270" '
            'role="img" aria-label="Candidate financing relationships" '
            'xmlns="http://www.w3.org/2000/svg">',
        ])

        for i, child in enumerate(children):
            x = i * 270 + 15
            child_center = x + 120

            chunks.append(
                f'<path d="M {center} 100 '
                f'V 130 H {child_center} V 165" '
                'stroke="#d97706" stroke-width="2" '
                'stroke-dasharray="6 4" fill="none"/>'
            )

        chunks.append(node(center - 120, 20, parent))

        for i, child in enumerate(children):
            chunks.append(node(i * 270 + 15, 165, child))

        chunks.extend([
            '</svg>',
            '</div>',
        ])

    return "".join(chunks)

def render_financing(result: dict) -> str:
    """Render financing candidates without automatic aggregation."""

    transactions = result.get("transaction_candidates", [])

    if not transactions:
        return ""

    claims = {
        claim["claim_id"]: claim
        for claim in result.get("field_claims", [])
        if claim.get("claim_id")
    }

    by_id = {
        transaction["transaction_candidate_id"]: transaction
        for transaction in transactions
        if transaction.get("transaction_candidate_id")
    }

    chunks = [
        '<section class="card">',
        '<h2>Financing visualization</h2>',
        '<p class="banner">Reported financing candidates. '
        'Amounts are not automatically aggregated. '
        'Parent-child links and event identities require '
        'human review.</p>',
        f'<p>{len(transactions)} financing candidates</p>',
    ]
    chunks.append(
        _render_financing_graph(transactions, claims)
    )
    chunks.append(
        '<details><summary>Financing details: '
        f'{len(transactions)} candidates, with amounts and sources</summary>'
    )
    for transaction in transactions:
        chunks.append(
            _render_transaction(transaction, claims, by_id)
        )
    chunks.append('</details>')

    chunks.append('</section>')

    return "".join(chunks)
