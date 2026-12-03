"""Verifier: prove the repair did not change anything it must not change.

Every check compares the input file with the patched file. A failure means the
CLI refuses to write output; nothing is written on a failed verification.

Checks
  1. numbers        every numeric token, same multiset
  2. citations      every \\cite/\\ref/\\eqref/\\label key, same multiset
  3. math           every math span, same multiset (whitespace-normalised)
  4. locked regions byte-identical outside prose, and the same span structure
  5. sentences      count may only grow by the number of splits a fix performed
  6. words          total prose word count stays within a band
"""

from __future__ import annotations

import difflib
import re
from collections import Counter
from dataclasses import dataclass, field

from .tex import Document, segment

_NUMBER_RE = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")
_CITE_RE = re.compile(
    r"\\(cite[a-zA-Z]*|nocite|ref|eqref|autoref|cref|Cref|pageref|label)\*?"
    r"(?:\[[^\]]*\])*\{([^}]*)\}")


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


@dataclass
class VerifyReport:
    checks: list[Check] = field(default_factory=list)
    diff: str = ""

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.ok]


def numbers(text: str) -> Counter:
    out: Counter = Counter()
    for m in _NUMBER_RE.finditer(text):
        out[m.group(0).replace(",", "")] += 1
    return out


def citation_keys(text: str) -> Counter:
    out: Counter = Counter()
    for m in _CITE_RE.finditer(text):
        cmd = m.group(1)
        for key in m.group(2).split(","):
            key = key.strip()
            if key:
                out[f"{cmd}:{key}"] += 1
    return out


def math_spans(doc: Document) -> Counter:
    out: Counter = Counter()
    for s in doc.spans:
        if s.label == "math":
            body = re.sub(r"\s+", " ", doc.text[s.start:s.end]).strip()
            out[body] += 1
    return out


def _fmt_counter_diff(a: Counter, b: Counter, label: str) -> str:
    missing = a - b
    added = b - a
    bits = []
    if missing:
        bits.append("lost " + ", ".join(f"{k}x{v}" if v > 1 else k for k, v in missing.items())[:200])
    if added:
        bits.append("added " + ", ".join(f"{k}x{v}" if v > 1 else k for k, v in added.items())[:200])
    return f"{label}: " + ("; ".join(bits) if bits else "identical")


def verify(doc_in: Document, text_out: str, allowed_splits: int = 0,
           stats_in: dict | None = None, stats_out: dict | None = None,
           from_name: str = "in.tex", to_name: str = "out.tex",
           segmenter=None) -> VerifyReport:
    """Check the patched text against the original.

    `segmenter` re-splits the output the same way the input was split, so a
    Markdown document is verified as Markdown and a LaTeX one as LaTeX.
    """
    doc_out = (segmenter or segment)(text_out)
    rep = VerifyReport()

    # 1. numbers
    n_in, n_out = numbers(doc_in.text), numbers(text_out)
    rep.checks.append(Check("numbers", n_in == n_out, _fmt_counter_diff(n_in, n_out, "numbers")))

    # 2. citations and cross-references
    c_in, c_out = citation_keys(doc_in.text), citation_keys(text_out)
    rep.checks.append(Check("citations", c_in == c_out,
                            _fmt_counter_diff(c_in, c_out, f"cite/ref keys ({sum(c_in.values())})")))

    # 3. math
    m_in, m_out = math_spans(doc_in), math_spans(doc_out)
    rep.checks.append(Check("math", m_in == m_out,
                            f"math spans: {sum(m_in.values())} -> {sum(m_out.values())}"
                            + ("" if m_in == m_out else " (content differs)")))

    # 4. locked regions and structure
    locked_same = doc_in.locked_text() == doc_out.locked_text()
    labels_in = [s.label for s in doc_in.spans if s.kind == "locked"]
    labels_out = [s.label for s in doc_out.spans if s.kind == "locked"]
    structure_same = labels_in == labels_out
    prose_in = len([s for s in doc_in.spans if s.kind == "prose"])
    prose_out = len([s for s in doc_out.spans if s.kind == "prose"])
    rep.checks.append(Check(
        "locked regions", locked_same and structure_same and prose_in == prose_out,
        "locked spans and prose spans unchanged" if (locked_same and structure_same and prose_in == prose_out)
        else f"locked text identical={locked_same}, span labels identical={structure_same}, "
             f"prose spans {prose_in} -> {prose_out}"))

    # 5. sentence count
    if stats_in and stats_out:
        s_in, s_out = stats_in["sentences"], stats_out["sentences"]
        limit = s_in + allowed_splits
        rep.checks.append(Check(
            "sentences", s_out <= limit,
            f"{s_in} -> {s_out} sentences (allowed up to {limit}: {allowed_splits} split(s) from fixes)"))

        # 6. word count band
        w_in, w_out = stats_in["words"], stats_out["words"]
        lo, hi = w_in * 0.85, w_in * 1.15
        rep.checks.append(Check(
            "words", lo <= w_out <= hi,
            f"{w_in} -> {w_out} words ({100 * (w_out - w_in) / max(1, w_in):+.1f}%)"))

    # unified diff
    diff = difflib.unified_diff(
        doc_in.text.splitlines(keepends=True),
        text_out.splitlines(keepends=True),
        fromfile=from_name, tofile=to_name, n=2)
    rep.diff = "".join(diff)
    return rep
