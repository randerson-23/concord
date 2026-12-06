"""RoE pages: browsable pages for a rules-of-engagement repository (item 34, D42).

One index, a page per message, header and trailer once, every field by tag and every code set, in
the house style of :mod:`concord.site`. Each element shows the quote and page it was taken from.
All text is escaped; there is no JavaScript; output is deterministic.
"""

from __future__ import annotations

from html import escape

from concord.ir import Citation
from concord.roe import RoeMessage, RoeRef, RoeSpec
from concord.site import STYLE_CSS, slugify

USER_DEFINED = (range(5000, 10000), range(20000, 40000))


def is_user_defined(tag: int) -> bool:
    return any(tag in r for r in USER_DEFINED)


def message_slugs(spec: RoeSpec) -> dict[str, str]:
    """Message type -> unique page slug."""
    used: set[str] = set()
    out: dict[str, str] = {}
    for m in spec.messages:
        base = slugify(m.name)
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        used.add(slug)
        out[m.msg_type] = slug
    return out


def _cite(c: Citation) -> str:
    where = f"p.{c.page}" if c.page else ""
    quote = f"<q>{escape(c.quote)}</q>" if c.quote else ""
    return f'<span class="cite">{escape(c.source_id)} {where}</span> {quote}'.strip()


def _page(title: str, body: str, root: str = "") -> str:
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title>"
        f'<link rel="stylesheet" href="{root}style.css"></head>\n'
        f'<body><p><a href="{root}index.html">Index</a> · <a href="{root}fields.html">Fields</a>'
        f' · <a href="{root}codesets.html">Code sets</a></p>\n{body}\n</body></html>\n'
    )


def _refs_table(spec: RoeSpec, refs: list[RoeRef], root: str) -> str:
    rows = []
    for r in refs:
        f = spec.fields.get(r.tag)
        name = escape(f.name) if f else "?"
        dtype = escape(f.datatype) if f else "?"
        codes = (
            f' <a href="{root}codesets.html#t{r.tag}">{len(f.codes)} values</a>'
            if f and f.codes
            else ""
        )
        notes = []
        if r.conditional:
            notes.append("conditional")
        if r.group_tag is not None:
            notes.append(f"in group {r.group_tag}")
        note = f" <small>({escape(', '.join(notes))})</small>" if notes else ""
        rows.append(
            f'<tr><td><a href="{root}fields.html#t{r.tag}">{r.tag}</a></td><td>{name}</td>'
            f"<td>{dtype}</td><td>{escape(r.presence)}{note}</td>"
            f"<td>{codes}</td><td>{_cite(r.citation)}</td></tr>"
        )
    head = (
        "<tr><th>Tag</th><th>Name</th><th>Type</th><th>Presence</th><th>Codes</th>"
        "<th>Source</th></tr>"
    )
    return f"<table>{head}{''.join(rows)}</table>"


def _message_page(spec: RoeSpec, m: RoeMessage) -> str:
    parts = [
        f"<h1>{escape(m.name)}</h1>",
        f"<p>MsgType <code>{escape(m.msg_type)}</code> · {escape(m.section)} · "
        f"{_cite(m.citation)}</p>",
    ]
    if spec.header or spec.trailer:
        links = [
            f'<a href="../components.html#{n}">{label}</a>'
            for n, label, refs in (
                ("header", "Standard header", spec.header),
                ("trailer", "Standard trailer", spec.trailer),
            )
            if refs
        ]
        parts.append(f"<p>Also carries: {' and '.join(links)}.</p>")
    parts.append(_refs_table(spec, m.refs, "../"))
    return _page(m.name, "\n".join(parts), "../")


def render_roe_site(spec: RoeSpec) -> dict[str, str]:
    """Relative path -> content, in a stable order."""
    slugs = message_slugs(spec)
    files: dict[str, str] = {"style.css": STYLE_CSS}
    code_sets = sum(1 for f in spec.fields.values() if f.codes)
    used_by: dict[int, list[RoeMessage]] = {}
    for m in spec.messages:
        for r in m.refs:
            used_by.setdefault(r.tag, []).append(m)

    rows = []
    for m in spec.messages:
        req = sum(1 for r in m.refs if r.presence == "required")
        rows.append(
            f'<tr><td><a href="messages/{slugs[m.msg_type]}.html">{escape(m.name)}</a></td>'
            f"<td><code>{escape(m.msg_type)}</code></td><td>{req}</td>"
            f"<td>{len(m.refs) - req}</td></tr>"
        )
    summary = f"{len(spec.messages)} messages, {len(spec.fields)} fields, {code_sets} code sets" + (
        f"; {spec.unplaced} rows in sections without a message type" if spec.unplaced else ""
    )
    index = [
        f"<h1>{escape(spec.source_id)}: rules of engagement</h1>",
        f"<p>{escape(summary)}. Every element below carries the page and quote it came from.</p>",
        "<table><tr><th>Message</th><th>MsgType</th><th>Required</th><th>Optional</th></tr>"
        + "".join(rows)
        + "</table>",
    ]
    if spec.header or spec.trailer:
        index.append('<p><a href="components.html">Standard header and trailer</a></p>')
    files["index.html"] = _page(f"{spec.source_id} rules of engagement", "\n".join(index))
    for m in spec.messages:
        files[f"messages/{slugs[m.msg_type]}.html"] = _message_page(spec, m)

    comp = []
    sections = (
        ("header", "Standard header", spec.header),
        ("trailer", "Standard trailer", spec.trailer),
    )
    for key, label, refs in sections:
        if refs:
            comp.append(f'<h2 id="{key}">{label}</h2>{_refs_table(spec, refs, "")}')
    if comp:
        body = "<h1>Header and trailer</h1>" + "".join(comp)
        files["components.html"] = _page("Header and trailer", body)

    frows = []
    for tag in sorted(spec.fields):
        f = spec.fields[tag]
        users = ", ".join(
            f'<a href="messages/{slugs[m.msg_type]}.html">{escape(m.name)}</a>'
            for m in used_by.get(tag, [])
        )
        badges = []
        if is_user_defined(tag):
            badges.append('<span class="badge">user-defined</span>')
        if f.doc_name:
            badges.append(f'<span class="badge">document says {escape(f.doc_name)}</span>')
        frows.append(
            f'<tr id="t{tag}"><td>{tag}</td><td>{escape(f.name)} {" ".join(badges)}</td>'
            f"<td>{escape(f.datatype)}</td><td>{users or '-'}</td><td>{_cite(f.citation)}</td></tr>"
        )
    files["fields.html"] = _page(
        "Fields",
        "<h1>Fields</h1><table><tr><th>Tag</th><th>Name</th><th>Type</th><th>Used by</th>"
        f"<th>Source</th></tr>{''.join(frows)}</table>",
    )

    crows = []
    for tag in sorted(spec.fields):
        f = spec.fields[tag]
        if not f.codes:
            continue
        codes = "".join(
            f"<tr><td><code>{escape(c.value)}</code></td><td>{escape(c.meaning)}</td>"
            f"<td>{_cite(c.citation)}</td></tr>"
            for c in f.codes
        )
        crows.append(
            f'<h2 id="t{tag}">{tag} {escape(f.name)}</h2>'
            f"<table><tr><th>Value</th><th>Meaning</th><th>Source</th></tr>{codes}</table>"
        )
    files["codesets.html"] = _page("Code sets", "<h1>Code sets</h1>" + "".join(crows))
    return dict(sorted(files.items()))


def element_counts(spec: RoeSpec) -> tuple[int, int]:
    """(cited, total) over fields, codes, messages and field refs; each is cited by construction."""
    elements = [f.citation for f in spec.fields.values()]
    elements += [c.citation for f in spec.fields.values() for c in f.codes]
    elements += [m.citation for m in spec.messages]
    elements += [r.citation for m in spec.messages for r in m.refs]
    elements += [r.citation for r in (*spec.header, *spec.trailer)]
    return sum(1 for c in elements if c is not None and c.quote), len(elements)
