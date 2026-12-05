"""Rules-of-engagement diff: what changed between two versions of a public spec (item 33, D41).

Messages are matched by message type and field references by tag, the header and trailer as the
pseudo-messages ``StandardHeader`` and ``StandardTrailer``. The severity follows the same idea as
the algo diff (D9): *breaking* when a message that was accepted may now be rejected or mean
something else, *additive* when the old integration keeps working, *cosmetic* for wording.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from pathlib import Path

from concord.diff import Change, DiffReport, Severity
from concord.ir import Citation
from concord.pdf import Page, read_pdf
from concord.roe import RoeField, RoeRef, RoeSpec, build_roe, synopsis
from concord.tables import extract_fields

_RANK = {"required": 1, "optional": 0}


def _c(c: Citation | None) -> str | None:
    return synopsis(c) if c is not None else None


def diff_roe(old: RoeSpec, new: RoeSpec, *, provenance: bool = False) -> DiffReport:
    """Classify every change from ``old`` to ``new``, with the citations of both sides."""
    changes: list[Change] = []

    def add(
        sev: Severity,
        path: str,
        kind: str,
        msg: str,
        oc: Citation | None = None,
        nc: Citation | None = None,
        o: str | None = None,
        n: str | None = None,
    ) -> None:
        changes.append(Change(sev, path, kind, msg, o, n, _c(oc), _c(nc)))

    old_m = {m.msg_type: m for m in old.messages}
    new_m = {m.msg_type: m for m in new.messages}
    for t in sorted(old_m.keys() - new_m.keys()):
        m = old_m[t]
        add(
            "breaking",
            _mpath(t),
            "message_removed",
            f"message {m.name} removed",
            m.citation,
            None,
            m.name,
        )
    for t in sorted(new_m.keys() - old_m.keys()):
        m = new_m[t]
        add(
            "additive",
            _mpath(t),
            "message_added",
            f"message {m.name} added",
            None,
            m.citation,
            None,
            m.name,
        )
    for t in sorted(old_m.keys() & new_m.keys()):
        o, n = old_m[t], new_m[t]
        if o.name != n.name:
            msg = f"renamed {o.name} -> {n.name}"
            add(
                "cosmetic",
                _mpath(t),
                "message_renamed",
                msg,
                o.citation,
                n.citation,
                o.name,
                n.name,
            )
        _diff_refs(_mpath(t), o.refs, n.refs, add, provenance)
    _diff_refs("Header", old.header, new.header, add, provenance)
    _diff_refs("Trailer", old.trailer, new.trailer, add, provenance)
    _diff_fields(old.fields, new.fields, add, provenance)
    changes.sort(key=lambda c: (c.path, c.kind, c.message))
    return DiffReport(changes)


def _mpath(msg_type: str) -> str:
    return f"Message[@msgType='{msg_type}']"


def _diff_refs(prefix, old: Sequence[RoeRef], new: Sequence[RoeRef], add, provenance: bool) -> None:
    o_map, n_map = {r.tag: r for r in old}, {r.tag: r for r in new}
    for tag in sorted(o_map.keys() - n_map.keys()):
        r = o_map[tag]
        path = f"{prefix}/FieldRef[@tag='{tag}']"
        add(
            "breaking",
            path,
            "field_removed",
            f"field {tag} removed from the message",
            r.citation,
            None,
            r.presence,
        )
    for tag in sorted(n_map.keys() - o_map.keys()):
        r = n_map[tag]
        required = r.presence == "required"
        sev: Severity = "breaking" if required else "additive"
        what = "new required field" if required else "new optional field"
        add(
            sev,
            f"{prefix}/FieldRef[@tag='{tag}']",
            "field_added",
            f"{what} {tag}",
            None,
            r.citation,
            None,
            r.presence,
        )
    for tag in sorted(o_map.keys() & n_map.keys()):
        o, n = o_map[tag], n_map[tag]
        path = f"{prefix}/FieldRef[@tag='{tag}']"
        if o.presence != n.presence:
            sev = "breaking" if _RANK[n.presence] > _RANK[o.presence] else "additive"
            msg = f"{o.presence} -> {n.presence}"
            add(sev, path, "presence_changed", msg, o.citation, n.citation, o.presence, n.presence)
        elif provenance and _drift(o.citation, n.citation):
            add(
                "cosmetic",
                path,
                "provenance_changed",
                "the source citation moved",
                o.citation,
                n.citation,
            )


def _diff_fields(old: dict[int, RoeField], new: dict[int, RoeField], add, provenance: bool) -> None:
    for tag in sorted(old.keys() & new.keys()):
        o, n = old[tag], new[tag]
        path = f"Field[@tag='{tag}']"
        if o.datatype != n.datatype:
            msg = f"type {o.datatype} -> {n.datatype}"
            add(
                "breaking",
                path,
                "type_changed",
                msg,
                o.citation,
                n.citation,
                o.datatype,
                n.datatype,
            )
        if o.name != n.name:
            msg = f"name {o.name} -> {n.name}"
            add("cosmetic", path, "name_changed", msg, o.citation, n.citation, o.name, n.name)
        o_codes, n_codes = {c.value: c for c in o.codes}, {c.value: c for c in n.codes}
        for v in sorted(o_codes.keys() - n_codes.keys()):
            c = o_codes[v]
            msg = f"value {v!r} removed from the code set"
            add(
                "breaking",
                f"{path}/Code[@value='{v}']",
                "code_removed",
                msg,
                c.citation,
                None,
                c.meaning,
            )
        for v in sorted(n_codes.keys() - o_codes.keys()):
            c = n_codes[v]
            msg = f"value {v!r} added to the code set"
            add(
                "additive",
                f"{path}/Code[@value='{v}']",
                "code_added",
                msg,
                None,
                c.citation,
                None,
                c.meaning,
            )
        for v in sorted(o_codes.keys() & n_codes.keys()):
            oc, nc = o_codes[v], n_codes[v]
            where = f"{path}/Code[@value='{v}']"
            if oc.meaning != nc.meaning:
                msg = f"meaning {oc.meaning} -> {nc.meaning}"
                add(
                    "cosmetic",
                    where,
                    "code_renamed",
                    msg,
                    oc.citation,
                    nc.citation,
                    oc.meaning,
                    nc.meaning,
                )
            elif provenance and _drift(oc.citation, nc.citation):
                add(
                    "cosmetic",
                    where,
                    "provenance_changed",
                    "the source citation moved",
                    oc.citation,
                    nc.citation,
                )


def _drift(a: Citation, b: Citation) -> bool:
    return a.source_id == b.source_id and (a.page, a.quote) != (b.page, b.quote)


def changes_html(report: DiffReport, title: str) -> str:
    """A standalone page of the changes, grouped by severity. No JavaScript."""
    from concord.diff import SEVERITIES

    parts = [f"<h1>{html.escape(title)}</h1>"]
    counts = ", ".join(f"{len(report.by_severity(s))} {s}" for s in SEVERITIES)
    parts.append(f"<p>{html.escape(counts)}</p>")
    for sev in SEVERITIES:
        group = report.by_severity(sev)
        if not group:
            continue
        parts.append(f"<h2>{sev.capitalize()} ({len(group)})</h2>")
        for c in group:
            cites = "".join(
                f"<br><small>{label}: {html.escape(text)}</small>"
                for label, text in (("was", c.old_citation), ("now", c.new_citation))
                if text
            )
            parts.append(
                f'<div class="change {sev}"><strong>{html.escape(c.path)}</strong> '
                f"{html.escape(c.message)}{cites}</div>"
            )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title><style>"
        "body{font:15px system-ui,sans-serif;margin:2rem auto;max-width:70rem;padding:0 1rem}"
        ".change{margin:.6rem 0;padding-left:.6rem;border-left:4px solid #888}"
        ".breaking{border-color:#b00020}.additive{border-color:#1b6e2d}"
        "small{color:#555}</style></head>\n<body>" + "\n".join(parts) + "</body></html>\n"
    )


def roe_from_pages(pages: Sequence[Page], source_id: str) -> RoeSpec:
    """The rules of engagement of a document: its field tables as an :class:`RoeSpec`."""
    return build_roe(extract_fields(pages, source_id).facts, source_id)


def diff_pdfs(
    old: str | Path, new: str | Path, source_id: str, *, provenance: bool = False
) -> DiffReport:
    """Extract both PDFs and diff their rules of engagement (no model call)."""
    return diff_roe(
        roe_from_pages(read_pdf(old), source_id),
        roe_from_pages(read_pdf(new), source_id),
        provenance=provenance,
    )
