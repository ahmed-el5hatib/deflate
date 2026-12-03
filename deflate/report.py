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
