"""Report rendering: text for a terminal, JSON for a pipeline."""

from __future__ import annotations

import json
from collections import Counter

from .engine import Analysis, SEVERITY_ORDER
from .verify import VerifyReport


def _summary_counts(analysis: Analysis) -> dict:
    sev = Counter(v.severity for v in analysis.violations)
    fixable = sum(1 for v in analysis.violations if v.fixable)
    return {
        "violations": len(analysis.violations),
        "by_severity": {k: sev.get(k, 0) for k in ("error", "warn", "info")},
        "fixable": fixable,
        "flag_only": len(analysis.violations) - fixable,
        "fixes_applied": len(analysis.changes),
        "sentence_splits": analysis.splits,
        "sentences_removed": analysis.deleted_sentences,
    }


def as_dict(analysis: Analysis, verify_report: VerifyReport | None, path: str) -> dict:
    return {
        "file": path,
        "stats_in": analysis.stats_in,
        "stats_out": analysis.stats_out,
        "summary": _summary_counts(analysis),
        "violations": [v.as_dict() for v in analysis.violations],
        "changes": [c.as_dict() for c in analysis.changes],
        "verify": {
            "ok": verify_report.ok if verify_report else None,
            "checks": [{"name": c.name, "ok": c.ok, "detail": c.detail}
                       for c in (verify_report.checks if verify_report else [])],
        },
    }


def render(analysis: Analysis, verify_report: VerifyReport | None, path: str,
           show_diff: bool = False, max_per_rule: int = 0) -> str:
    s = _summary_counts(analysis)
    st = analysis.stats_in
    locked = st.get("locked", {})
    locked_bits = ", ".join(f"{k} {v}" for k, v in sorted(locked.items())
                            if not k.startswith(("cmd:", "begin:", "end:", "brace")))
    lines: list[str] = []
    lines.append(f"deflate 0.1  {path}")
    lines.append(f"prose {st['words']} words, {st['sentences']} sentences, "
                 f"{st['paragraphs']} paragraphs"
                 + (f" | locked: {locked_bits}" if locked_bits else ""))
    lines.append("")

    if not analysis.violations:
        lines.append("VIOLATIONS  none")
    else:
        lines.append(f"VIOLATIONS  {s['violations']} "
                     f"(error {s['by_severity']['error']}, warn {s['by_severity']['warn']}, "
                     f"info {s['by_severity']['info']}; fixable {s['fixable']}, "
                     f"flag-only {s['flag_only']})")
        grouped: dict[str, list] = {}
        for v in analysis.violations:
            grouped.setdefault(v.rule_id, []).append(v)
        ordered = sorted(grouped.items(),
                         key=lambda kv: (SEVERITY_ORDER[kv[1][0].severity], kv[0]))
        for rid, vs in ordered:
            head = vs[0]
            tag = "fix" if head.fixable else "flag"
            lines.append(f"  {rid} {head.rule_name} [{head.severity}, {tag}] {len(vs)}")
            shown = vs if max_per_rule <= 0 else vs[:max_per_rule]
            for v in shown:
                snippet = v.text.replace("\n", " ")
                if len(snippet) > 90:
                    snippet = snippet[:87] + "..."
                lines.append(f"    L{v.line}:{v.col}  {v.message}")
                if snippet:
                    lines.append(f"              \"{snippet}\"")
            if max_per_rule > 0 and len(vs) > max_per_rule:
                lines.append(f"    ... {len(vs) - max_per_rule} more")
    lines.append("")

    if analysis.changes:
        lines.append(f"FIXES  {s['fixes_applied']} applied "
                     f"(sentence splits {s['sentence_splits']}, "
                     f"sentences removed {s['sentences_removed']})")
        by_rule = Counter(c.rule_id for c in analysis.changes)
        lines.append("  " + ", ".join(f"{k} {v}" for k, v in sorted(by_rule.items())))
    else:
        lines.append("FIXES  none (nothing mechanical to change)")
    lines.append("")

    if verify_report is not None:
        lines.append(f"VERIFY  {'PASS' if verify_report.ok else 'FAIL - output not written'}")
        for c in verify_report.checks:
            lines.append(f"  {'ok  ' if c.ok else 'FAIL'} {c.name:12s} {c.detail}")
        lines.append("")

    if show_diff:
        lines.append("DIFF")
        lines.append(verify_report.diff.rstrip("\n") if verify_report and verify_report.diff
                     else "(no changes)")
    return "\n".join(lines)


def render_json(analysis: Analysis, verify_report: VerifyReport | None, path: str) -> str:
    return json.dumps(as_dict(analysis, verify_report, path), indent=2, ensure_ascii=False)


def _groups(analysis: Analysis) -> list[tuple[str, list]]:
    grouped: dict[str, list] = {}
    for v in analysis.violations:
        grouped.setdefault(v.rule_id, []).append(v)
    return sorted(grouped.items(), key=lambda kv: (SEVERITY_ORDER[kv[1][0].severity], kv[0]))


def render_markdown(analysis: Analysis, verify_report: VerifyReport | None, path: str,
                    max_per_rule: int = 0) -> str:
    """A Markdown report: readable in a PR comment or a review doc."""
    s = _summary_counts(analysis)
    st = analysis.stats_in
    out = [f"# deflate report: `{path}`", ""]
    out.append(f"{st['words']} words, {st['sentences']} sentences, "
               f"{st['paragraphs']} paragraphs.")
    out.append("")
    if not analysis.violations:
        out.append("**No violations.**")
    else:
        out.append(f"**{s['violations']} violations** "
                   f"(error {s['by_severity']['error']}, warn {s['by_severity']['warn']}, "
                   f"info {s['by_severity']['info']}; fixable {s['fixable']}, "
                   f"flag-only {s['flag_only']})")
        out.append("")
        out.append("| rule | severity | count | what |")
        out.append("|------|----------|------:|------|")
        for rid, vs in _groups(analysis):
            head = vs[0]
            out.append(f"| {rid} | {head.severity} | {len(vs)} | {head.rule_name} |")
        for rid, vs in _groups(analysis):
            head = vs[0]
            tag = "fix" if head.fixable else "flag"
            out.append("")
            out.append(f"### {rid} {head.rule_name} ({head.severity}, {tag}) - {len(vs)}")
            out.append("")
            shown = vs if max_per_rule <= 0 else vs[:max_per_rule]
            for v in shown:
                snippet = v.text.replace("\n", " ")
                if len(snippet) > 90:
                    snippet = snippet[:87] + "..."
                where = f"line {v.line}:{v.col}"
                out.append(f"- `{where}` {v.message}" + (f" - `{snippet}`" if snippet else ""))
            if max_per_rule > 0 and len(vs) > max_per_rule:
                out.append(f"- ... {len(vs) - max_per_rule} more")
    out.append("")
    if analysis.changes:
        by_rule = Counter(c.rule_id for c in analysis.changes)
        out.append(f"**{s['fixes_applied']} fixes applied**: "
                   + ", ".join(f"{k} {v}" for k, v in sorted(by_rule.items())))
    else:
        out.append("**No fixes applied.**")
    out.append("")
    if verify_report is not None:
        out.append(f"**Verifier: {'PASS' if verify_report.ok else 'FAIL'}**")
        out.append("")
        out.append("| check | result | detail |")
        out.append("|-------|--------|--------|")
        for c in verify_report.checks:
            out.append(f"| {c.name} | {'ok' if c.ok else 'FAIL'} | {c.detail} |")
    out.append("")
    return "\n".join(out)


_HTML_HEAD = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>deflate report</title>
<style>
  body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; max-width: 52rem;
         margin: 2rem auto; padding: 0 1rem; line-height: 1.5; color: #1b1b1b; }
  h1 { font-size: 1.3rem; } h2 { font-size: 1.05rem; margin-top: 1.8rem; }
  table { border-collapse: collapse; width: 100%; margin: .6rem 0 1rem; font-size: .92rem; }
  th, td { text-align: left; padding: .3rem .5rem; border-bottom: 1px solid #e3e3e3; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; }
  code { background: #f4f4f4; padding: .05rem .25rem; border-radius: 3px; }
  .sev-error { color: #a11; } .sev-warn { color: #8a5a00; } .sev-info { color: #335; }
  .ok { color: #116611; } .fail { color: #a11; font-weight: 600; }
  ul { padding-left: 1.2rem; }
</style>
</head>
<body>
"""


def render_html(analysis: Analysis, verify_report: VerifyReport | None, path: str,
                max_per_rule: int = 0) -> str:
    """A standalone HTML report, no assets and no scripts."""
    from html import escape

    s = _summary_counts(analysis)
    st = analysis.stats_in
    out = [_HTML_HEAD]
    out.append(f"<h1>deflate report: <code>{escape(path)}</code></h1>")
    out.append(f"<p>{st['words']} words, {st['sentences']} sentences, "
               f"{st['paragraphs']} paragraphs.</p>")
    if not analysis.violations:
        out.append("<p><strong>No violations.</strong></p>")
    else:
        out.append(f"<p><strong>{s['violations']} violations</strong> "
                   f"(error {s['by_severity']['error']}, warn {s['by_severity']['warn']}, "
                   f"info {s['by_severity']['info']}; fixable {s['fixable']}, "
                   f"flag-only {s['flag_only']})</p>")
        out.append("<table><thead><tr><th>rule</th><th>severity</th><th>count</th>"
                   "<th>what</th></tr></thead><tbody>")
        for rid, vs in _groups(analysis):
            head = vs[0]
            out.append(f"<tr><td>{escape(rid)}</td>"
                       f"<td class=\"sev-{head.severity}\">{head.severity}</td>"
                       f"<td class=\"num\">{len(vs)}</td>"
                       f"<td>{escape(head.rule_name)}</td></tr>")
        out.append("</tbody></table>")
        for rid, vs in _groups(analysis):
            head = vs[0]
            tag = "fix" if head.fixable else "flag"
            out.append(f"<h2>{escape(rid)} {escape(head.rule_name)} "
                       f"({head.severity}, {tag}) - {len(vs)}</h2><ul>")
            shown = vs if max_per_rule <= 0 else vs[:max_per_rule]
            for v in shown:
                snippet = v.text.replace("\n", " ")
                if len(snippet) > 90:
                    snippet = snippet[:87] + "..."
                line = f"line {v.line}:{v.col}"
                out.append(f"<li><code>{escape(line)}</code> {escape(v.message)}"
                           + (f" - <code>{escape(snippet)}</code>" if snippet else "")
                           + "</li>")
            if max_per_rule > 0 and len(vs) > max_per_rule:
                out.append(f"<li>... {len(vs) - max_per_rule} more</li>")
            out.append("</ul>")
    if analysis.changes:
        by_rule = Counter(c.rule_id for c in analysis.changes)
        out.append(f"<p><strong>{s['fixes_applied']} fixes applied</strong>: "
                   + escape(", ".join(f"{k} {v}" for k, v in sorted(by_rule.items())))
                   + "</p>")
    else:
        out.append("<p><strong>No fixes applied.</strong></p>")
    if verify_report is not None:
        out.append(f"<h2>Verifier: <span class=\"{'ok' if verify_report.ok else 'fail'}\">"
                   f"{'PASS' if verify_report.ok else 'FAIL'}</span></h2>")
        out.append("<table><thead><tr><th>check</th><th>result</th><th>detail</th></tr>"
                   "</thead><tbody>")
        for c in verify_report.checks:
            out.append(f"<tr><td>{escape(c.name)}</td>"
                       f"<td class=\"{'ok' if c.ok else 'fail'}\">{'ok' if c.ok else 'FAIL'}</td>"
                       f"<td>{escape(c.detail)}</td></tr>")
        out.append("</tbody></table>")
    out.append("</body></html>")
    return "\n".join(out)
