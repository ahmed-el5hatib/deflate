"""Command line interface.

  python3 -m deflate.cli paper.tex                 report only
  python3 -m deflate.cli paper.tex --write out.tex report, patch, verify, write
  python3 -m deflate.cli paper.tex --diff          include the unified diff
  python3 -m deflate.cli paper.tex --json          machine-readable report

Exit codes
  0  ran, no violations at or above --fail-on
  1  ran, violations at or above --fail-on
  2  verifier failed: output refused
  3  input or usage error
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import config, engine, markdown, report, rules, tex, verify


def _parse_rule_list(value: str | None) -> set[str] | None:
    if not value:
        return None
    out = set()
    for part in value.replace(" ", "").split(","):
        if not part:
            continue
        rid = part.upper()
        if rid not in rules.RULES:
            raise SystemExit(f"unknown rule id: {part}")
        out.add(rid)
    return out


def _interactive_decider():
    """Ask about each change on the terminal. Empty answer means yes."""
    state = {"n": 0, "all": False, "quit": False}

    def decide(change) -> bool:
        if state["quit"]:
            return False
        if state["all"]:
            return True
        state["n"] += 1
        print(f"\n  change {state['n']}: line {change.line}  {change.rule_id} {change.rule_name}")
        print(f"  - {change.before}")
        print(f"  + {change.after}")
        while True:
            try:
                answer = input("  apply? [y]es / [n]o / [a]ll / [q]uit: ").strip().lower()
            except EOFError:
                print()
                state["quit"] = True
                return False
            if answer in ("", "y", "yes"):
                return True
            if answer in ("n", "no"):
                return False
            if answer in ("a", "all"):
                state["all"] = True
                return True
            if answer in ("q", "quit"):
                state["quit"] = True
                return False
    return decide


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="deflate",
        description="Deterministic AI-tell detector and mechanical fixer for LaTeX prose. "
                    "No model, no rewriting service: a rule engine plus a verifier.")
    p.add_argument("tex", help="input .tex file")
    p.add_argument("--write", metavar="OUT", help="write the patched file here (only if the verifier passes)")
    p.add_argument("--diff", action="store_true", help="print a unified diff of every change")
    p.add_argument("--json", action="store_true", help="machine-readable report")
    p.add_argument("--input-format", choices=["auto", "latex", "markdown", "text"], default="auto",
                   help="how to read the input (default: by file extension, .tex = latex)")
    p.add_argument("--format", choices=["text", "md", "html"], default="text",
                   help="report format on stdout (default: text)")
    p.add_argument("--report", metavar="FILE", help="also write the report to this file")
    p.add_argument("--only", metavar="R01,R02", help="run only these rules")
    p.add_argument("--ignore", metavar="R13,R15", help="skip these rules")
    p.add_argument("--min-severity", choices=["error", "warn", "info"], help="report only at or above this severity")
    p.add_argument("--fail-on", choices=["error", "warn", "info", "never"], default="never",
                   help="exit 1 if a violation at or above this severity exists (default: never)")
    p.add_argument("--max-per-rule", type=int, default=0,
                   help="print at most N examples per rule (0 = all)")
    p.add_argument("--list-rules", action="store_true", help="print the rule table and exit")
    p.add_argument("--config", metavar="FILE",
                   help="project config (.deflate.json); defaults to one next to the input file")
    p.add_argument("-i", "--interactive", action="store_true",
                   help="ask before applying each change: y(es), n(o), a(ll), q(uit)")
    args = p.parse_args(argv)

    if args.list_rules:
        for r in rules.ALL_RULES:
            print(f"{r.id:5s} {r.severity:6s} {'fix' if r.fixable else 'flag':5s} "
                  f"ref {r.ref:3s}  {r.name}: {r.description}")
        return 0

    try:
        with open(args.tex, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        print(f"deflate: cannot read {args.tex}: {exc}", file=sys.stderr)
        return 3

    cfg = None
    cfg_path = args.config or config.discover(args.tex)
    if cfg_path:
        try:
            cfg = config.load(cfg_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"deflate: bad config {cfg_path}: {exc}", file=sys.stderr)
            return 3

    only = _parse_rule_list(args.only)
    ignore = _parse_rule_list(args.ignore)
    decide = _interactive_decider() if args.interactive else None
    fmt = args.input_format
    if fmt == "auto":
        ext = os.path.splitext(args.tex)[1].lower()
        fmt = ("latex" if ext in (".tex", ".latex", ".ltx")
               else "markdown" if ext in (".md", ".markdown", ".mdown")
               else "text")
    if fmt == "latex":
        doc = tex.segment(text)
    elif fmt == "markdown":
        doc = markdown.segment(text)
    else:
        doc = markdown.segment_plain(text)
    analysis = engine.analyse(doc, only=only, ignore=ignore, min_severity=args.min_severity,
                              decide=decide, config=cfg)

    segmenter = {"latex": tex.segment, "markdown": markdown.segment,
                 "text": markdown.segment_plain}[fmt]
    vrep = verify.verify(analysis.doc, analysis.output_text,
                         allowed_splits=analysis.splits,
                         stats_in=analysis.stats_in, stats_out=analysis.stats_out,
                         from_name=args.tex, to_name=args.write or "<output>",
                         segmenter=segmenter)

    if cfg and not args.json:
        print(f"config  {cfg.path}")

    if args.json:
        rendered = report.render_json(analysis, vrep, args.tex)
    elif args.format == "md":
        rendered = report.render_markdown(analysis, vrep, args.tex,
                                          max_per_rule=args.max_per_rule)
    elif args.format == "html":
        rendered = report.render_html(analysis, vrep, args.tex,
                                      max_per_rule=args.max_per_rule)
    else:
        rendered = report.render(analysis, vrep, args.tex, show_diff=args.diff,
                                 max_per_rule=args.max_per_rule)
    print(rendered)

    if args.report:
        try:
            with open(args.report, "w", encoding="utf-8") as fh:
                fh.write(rendered + "\n")
        except OSError as exc:
            print(f"deflate: cannot write {args.report}: {exc}", file=sys.stderr)
            return 3
        print(f"\nwrote {args.report}")

    if args.interactive:
        declined = sum(1 for v in analysis.violations if "(declined" in v.message)
        print(f"\ninteractive: {len(analysis.changes)} accepted, {declined} declined "
              f"(declined changes stay in the report as flags)")

    if args.write:
        if not vrep.ok:
            print("\nrefused: the verifier failed, so no output was written", file=sys.stderr)
            return 2
        with open(args.write, "w", encoding="utf-8") as fh:
            fh.write(analysis.output_text)
        if not args.json:
            print(f"\nwrote {args.write}")

    if args.fail_on != "never" and analysis.violations:
        order = engine.SEVERITY_ORDER
        worst = min(order[v.severity] for v in analysis.violations)
        if worst <= order[args.fail_on]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
