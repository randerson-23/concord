"""A static page for a spec diff (item 48, D61): counts by severity, then one row per change.

Used by ``concord diff --out`` and ``concord app``. Shared ``style.css``, no JavaScript, every value
escaped. Breaking changes come first, then additive, then cosmetic.
"""

from __future__ import annotations

import html

from concord.diff import SEVERITIES, DiffReport


def render_diff(report: DiffReport, old_name: str, new_name: str) -> str:
    title = f"{old_name} to {new_name}"
    counts = ", ".join(f"{len(report.by_severity(s))} {s}" for s in SEVERITIES)
    body = [f"<h1>{html.escape(title)}</h1>", f"<p>{html.escape(counts)}.</p>"]
    for sev in SEVERITIES:
        group = report.by_severity(sev)
        if not group:
            continue
        rows = "".join(
            f"<tr><td><code>{html.escape(c.path)}</code></td><td>{html.escape(c.kind)}</td>"
            f"<td>{html.escape(_show(c.old))}</td><td>{html.escape(_show(c.new))}</td></tr>"
            for c in group
        )
        body.append(
            f"<h2>{sev.capitalize()} ({len(group)})</h2><table>"
            "<tr><th>Where</th><th>Kind</th><th>Old</th><th>New</th></tr>" + rows + "</table>"
        )
    if not report.changes:
        body.append("<p>No differences.</p>")
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{html.escape(title)}</title><link rel="stylesheet" href="style.css"></head><body>'
        + "".join(body)
        + "</body></html>\n"
    )


def _show(value: object) -> str:
    return "" if value is None else str(value)
