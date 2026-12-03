"""Detection and mechanical repair.

The engine walks only the prose and heading spans produced by tex.segment(),
splits them into paragraphs and sentences, runs the rule catalogue, applies the
mechanical fixes, and rebuilds the file by re-concatenating every span. Locked
spans are copied through byte for byte, so no fix can reach math, code, tables,
figures, citations or the bibliography.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from . import rules as R
from .tex import Document, Span, segment

ABBREV = {
    "e.g.", "i.e.", "et al.", "fig.", "figs.", "sec.", "secs.", "eq.", "eqs.",
    "ref.", "refs.", "vs.", "cf.", "resp.", "no.", "nos.", "pp.", "p.", "ch.",
    "vol.", "dr.", "mr.", "ms.", "prof.", "al.", "approx.", "ca.", "etc.",
}

SEVERITY_ORDER = {"error": 0, "warn": 1, "info": 2}


@dataclass
class Violation:
    rule_id: str
    rule_name: str
    severity: str
    ref: str
    line: int
    col: int
    text: str
    message: str
    fixable: bool
    replacement: str | None
    unit_kind: str

    def as_dict(self) -> dict:
        return {
            "rule": self.rule_id, "name": self.rule_name, "severity": self.severity,
            "ref": self.ref, "line": self.line, "col": self.col,
            "text": self.text, "message": self.message,
            "fixable": self.fixable, "replacement": self.replacement,
        }


@dataclass
class Change:
    rule_id: str
    rule_name: str
    line: int
    before: str
    after: str

    def as_dict(self) -> dict:
        return {"rule": self.rule_id, "name": self.rule_name, "line": self.line,
                "before": self.before, "after": self.after}


@dataclass
class Analysis:
    doc: Document
    violations: list[Violation] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    output_text: str = ""
    splits: int = 0
    deleted_sentences: int = 0
    stats_in: dict = field(default_factory=dict)
    stats_out: dict = field(default_factory=dict)

    def counts_by_rule(self) -> dict[str, int]:
        return dict(Counter(v.rule_id for v in self.violations))


# ---------------------------------------------------------------------------
# Sentence and paragraph splitting
# ---------------------------------------------------------------------------

_LAST_TOKEN = re.compile(r"[\w.]+$")


def _last_token(text: str, end: int) -> str:
    m = _LAST_TOKEN.search(text[:end + 1])
    return m.group(0) if m else ""


def _is_abbrev(token: str) -> bool:
    low = token.lower()
    if low in ABBREV:
        return True
    # a single capital initial, as in "A. Smith"
    return len(low) == 2 and low[0].isalpha() and low[1] == "." and token[0].isupper()


def split_sentences(text: str) -> list[tuple[int, int]]:
    """Return contiguous (start, end) sentence spans that tile the text."""
    spans: list[tuple[int, int]] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] in ".!?":
            j = i + 1
            while j < n and text[j] in ".\"')\u201d\u2019]":
                j += 1
            if j < n and text[j] in " \n\t":
                k = j
                while k < n and text[k] in " \n\t":
                    k += 1
                if k < n and (text[k].isupper() or text[k] in "\\$("):
                    token = _last_token(text, i)
                    if not _is_abbrev(token):
                        spans.append((start, j))
                        start = k
                        i = k
                        continue
        i += 1
    if start < n:
        spans.append((start, n))
    if not spans:
        return [(0, n)] if n else []
    # make the spans contiguous: each one owns the whitespace up to the next
    tiled = [(spans[i][0], spans[i + 1][0]) for i in range(len(spans) - 1)]
    tiled.append((spans[-1][0], n))
    return tiled


_PAR_BREAK = re.compile(r"\n[ \t]*\n+|\n[ \t]*\\par\b")


def split_paragraphs(text: str) -> list[tuple[int, int]]:
    """Return contiguous (start, end) paragraph spans that tile the text.

    A paragraph owns the blank line that follows it, so re-concatenating the
    spans reproduces the original text exactly.
    """
    out: list[tuple[int, int]] = []
    start = 0
    for m in _PAR_BREAK.finditer(text):
        out.append((start, m.end()))
        start = m.end()
    out.append((start, len(text)))
    return [(a, b) for a, b in out if b > a]


# ---------------------------------------------------------------------------
# Repair helpers
# ---------------------------------------------------------------------------

def tidy(sentence: str, capitalize: bool = True) -> str:
    """Whitespace and capitalisation repair after a fix. Deterministic."""
    m = re.match(r"^(\s*)(.*?)(\s*)$", sentence, re.S)
    if not m:
        return sentence
    lead, core, trail = m.groups()
    if not core:
        return " " if (lead or trail) else ""
    core = re.sub(r"[ \t]{2,}", " ", core)
    core = re.sub(r"[ \t]+([,.;:!?])", r"\1", core)
    core = re.sub(r"\(\s+", "(", core)
    core = re.sub(r"\s+\)", ")", core)
    core = re.sub(r"\s+([\]\)])", r"\1", core)
    if capitalize and core[:1].islower() and not core.startswith("\\"):
        core = core[0].upper() + core[1:]
    return lead + core + trail


_HEADING_BEFORE = re.compile(
    r"\\(?:section|subsection|subsubsection|paragraph|subparagraph|chapter|title|part)"
    r"\*?(?:\[[^\]]*\])?\{[^{}]*\}$")


def starts_sentence(text: str, offset: int) -> bool:
    """True when offset begins a sentence or a block of prose in the whole file."""
    n = len(text)
    i = offset
    while i < n and text[i] in " \t\n":
        i += 1
    j = i - 1
    saw_blank_line = False
    while j >= 0 and text[j] in " \t\n":
        if text[j] == "\n":
            k = j - 1
            while k >= 0 and text[k] in " \t":
                k -= 1
            if k >= 0 and text[k] == "\n":
                saw_blank_line = True
        j -= 1
    if j < 0:
        return True
    if saw_blank_line:
        return True
    # text that follows a sectioning command starts a block
    if _HEADING_BEFORE.search(text[max(0, j - 200):j + 1]):
        return True
    # a closing quote or bracket can sit between the stop and the next sentence
    while j >= 0 and text[j] in "\"')]}\u201d\u2019:":
        j -= 1
    if j < 0:
        return True
    return text[j] in ".!?"


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------

# An abstract is a single paragraph by convention, so the long-paragraph rule
# says nothing useful inside one.
_ABSTRACT_RE = re.compile(r"\\begin\s*\{\s*abstract\s*\}.*?\\end\s*\{\s*abstract\s*\}", re.S)


def _paragraph_hits(para: str, para_start: int, sentences: list[tuple[int, int]],
                    in_abstract: bool = False) -> list[R.Hit]:
    hits: list[R.Hit] = []
    sents = [para[a:b] for a, b in sentences]
    words = R._word_count(para)

    # R07 duplicated opener
    openers = []
    for s in sents:
        toks = re.findall(r"[A-Za-z']+", s)[:2]
        openers.append(" ".join(t.lower() for t in toks))
    counts = Counter(o for o in openers if o)
    reported = set()
    seen = Counter()
    for idx, o in enumerate(openers):
        if not o:
            continue
        seen[o] += 1
        if counts[o] >= 3 and seen[o] >= 3 and o not in reported:
            reported.add(o)
            hits.append(R.Hit(R.R07, 0, min(len(para), 40),
                              f"opener '{o}...' repeats {counts[o]} times in this paragraph; "
                              f"merge or change the subject", None))

    # R15 long paragraph (skipped inside an abstract)
    if not in_abstract and (words > 150 or len(sents) > 8):
        hits.append(R.Hit(R.R15, 0, min(len(para), 40),
                          f"{words} words in {len(sents)} sentences; split by topic", None))

    # R19 one-line closer
    if len(sents) == 1:
        core = sents[0].strip()
        low = core.lower()
        if R._word_count(core) <= 8 and any(low.startswith(c) for c in R.CLOSER_OPENERS):
            hits.append(R.Hit(R.R19, 0, len(para),
                              "short paragraph that restates the point instead of adding to it", None))
    return hits


def _unit_hits(text: str, kind: str) -> list[R.Hit]:
    detectors = R.HEADING_RULES if kind == "heading" else R.SENTENCE_RULES
    hits: list[R.Hit] = []
    for det in detectors:
        for h in det(text, kind):
            if kind == "heading" and h.rule.id in R.HEADING_SKIP:
                continue
            hits.append(h)
    return hits


def _span_starts_block(doc: Document, index: int) -> bool:
    """True when the prose span at index opens a new block of text."""
    for s in reversed(doc.spans[:index]):
        if s.kind != "locked":
            continue
        label = s.label
        if label in ("comment", "brace") or label.startswith(("end:", "begin:", "cmd:")):
            return True
        return label in ("maketitle", "title", "section", "subsection",
                         "subsubsection", "paragraph", "chapter", "part")
    return True


def analyse(doc: Document, only: set[str] | None = None,
            ignore: set[str] | None = None,
            min_severity: str | None = None,
            decide=None, config=None) -> Analysis:
    """Analyse a document.

    `decide`, when given, is called once per fixable change as
    ``decide(Change)`` before the change is applied, and returns True to apply
    it. Declined changes are still reported, as flag-only violations.
    """
    text = doc.text
    analysis = Analysis(doc=doc, output_text=text)

    floor = min_severity or (config.min_severity if config else None)

    def eff(rule: R.Rule) -> str:
        return config.severity_of(rule.id, rule.severity) if config else rule.severity

    def wanted(rule: R.Rule) -> bool:
        if config and not config.enabled(rule.id):
            return False
        if only and rule.id not in only:
            return False
        if ignore and rule.id in ignore:
            return False
        if floor and SEVERITY_ORDER[eff(rule)] > SEVERITY_ORDER[floor]:
            return False
        return True

    def allowed(h: R.Hit, unit: str) -> bool:
        return not (config and config.whitelisted(unit[h.start:h.end]))

    abstract_ranges = [(m.start(), m.end()) for m in _ABSTRACT_RE.finditer(text)]

    def in_abstract(offset: int) -> bool:
        return any(a <= offset < b for a, b in abstract_ranges)

    new_parts: list[str] = []
    in_words = in_sents = in_pars = 0
    out_words = out_sents = out_pars = 0

    for span_index, span in enumerate(doc.spans):
        if span.kind == "locked":
            new_parts.append(text[span.start:span.end])
            continue

        span_text = text[span.start:span.end]
        block_start = _span_starts_block(doc, span_index)

        if span.kind == "heading":
            hits = [h for h in _unit_hits(span_text, "heading")
                    if wanted(h.rule) and allowed(h, span_text)]
            new_text, applied, dropped = _apply(hits, span_text, span.start, doc, analysis, "heading",
                                                decide=decide, config=config)
            analysis.violations.extend(applied)
            analysis.violations.extend(dropped)
            in_words += R._word_count(span_text)
            out_words += R._word_count(new_text)
            new_parts.append(new_text)
            continue

        out_span: list[str] = []
        for p_a, p_b in split_paragraphs(span_text):
            para_full = span_text[p_a:p_b]
            core = para_full.rstrip()
            tail = para_full[len(core):]      # blank line(s) that end the paragraph
            para = core
            sents = split_sentences(para)
            in_pars += 1
            in_sents += len(sents)
            in_words += R._word_count(para)

            # paragraph-level rules
            for h in _paragraph_hits(para, span.start + p_a, sents,
                                     in_abstract(span.start + p_a)):
                if not wanted(h.rule) or not allowed(h, para):
                    continue
                analysis.violations.append(Violation(
                    h.rule.id, h.rule.name, eff(h.rule), h.rule.ref,
                    doc.line_of(span.start + p_a + h.start),
                    doc.col_of(span.start + p_a + h.start),
                    para[h.start:h.end].strip(), h.message, False, None, "paragraph"))

            rebuilt: list[str] = []
            for s_a, s_b in sents:
                sent = para[s_a:s_b]
                hits = [h for h in _unit_hits(sent, "sentence")
                        if wanted(h.rule) and allowed(h, sent)]
                new_sent, applied, dropped = _apply(hits, sent, span.start + p_a + s_a,
                                                    doc, analysis, "sentence",
                                                    capitalize=(starts_sentence(text, span.start + p_a + s_a)
                                                                or (p_a == 0 and s_a == 0 and block_start)),
                                                    decide=decide, config=config)
                analysis.violations.extend(applied)
                analysis.violations.extend(dropped)
                rebuilt.append(new_sent)
            new_para = re.sub(r"[ \t]{2,}", " ", "".join(rebuilt))
            out_pars += 1
            out_sents += len(split_sentences(new_para))
            out_words += R._word_count(new_para)
            out_span.append(new_para + tail)
        new_parts.append("".join(out_span))

    analysis.output_text = "".join(new_parts)
    analysis.stats_in = {"words": in_words, "sentences": in_sents, "paragraphs": in_pars,
                         "locked": doc.counts()}
    analysis.stats_out = {"words": out_words, "sentences": out_sents, "paragraphs": out_pars}
    return analysis


def _apply(hits: list[R.Hit], unit: str, unit_start: int, doc: Document,
           analysis: Analysis, kind: str, capitalize: bool = True, decide=None,
           config=None):
    """Apply non-overlapping fixes to one unit; return (new_text, violations, dropped).

    With `decide`, each candidate change is offered to it first and declined
    changes are reported instead of applied.
    """
    def eff(rule: R.Rule) -> str:
        return config.severity_of(rule.id, rule.severity) if config else rule.severity

    violations: list[Violation] = []
    fixable = sorted([h for h in hits if h.replacement is not None], key=lambda h: (h.start, -h.end))
    keep: list[R.Hit] = []
    last_end = -1
    dropped: list[Violation] = []

    for h in fixable:
        if h.start < last_end:
            dropped.append(Violation(
                h.rule.id, h.rule.name, eff(h.rule), h.rule.ref,
                doc.line_of(unit_start + h.start), doc.col_of(unit_start + h.start),
                unit[h.start:h.end], h.message + " (overlaps another fix; apply by hand)",
                False, None, kind))
            continue
        keep.append(h)
        last_end = h.end

    declined: list[R.Hit] = []
    if decide is not None:
        accepted: list[R.Hit] = []
        for h in sorted(keep, key=lambda h: h.start):
            change = Change(h.rule.id, h.rule.name, doc.line_of(unit_start + h.start),
                            unit[h.start:h.end], h.replacement or "")
            if decide(change):
                accepted.append(h)
            else:
                declined.append(h)
        keep = accepted

    flag_only = [h for h in hits if h.replacement is None]

    new_unit = unit
    for h in sorted(keep, key=lambda h: h.start, reverse=True):
        new_unit = new_unit[:h.start] + (h.replacement or "") + new_unit[h.end:]
        analysis.changes.append(Change(h.rule.id, h.rule.name,
                                       doc.line_of(unit_start + h.start),
                                       unit[h.start:h.end], h.replacement or ""))
        analysis.splits += h.splits
        if h.deletes_sentence:
            analysis.deleted_sentences += 1

    if keep:
        new_unit = tidy(new_unit, capitalize=capitalize)

    for h in keep:
        violations.append(Violation(
            h.rule.id, h.rule.name, eff(h.rule), h.rule.ref,
            doc.line_of(unit_start + h.start), doc.col_of(unit_start + h.start),
            unit[h.start:h.end], h.message, True, h.replacement, kind))
    for h in flag_only:
        violations.append(Violation(
            h.rule.id, h.rule.name, eff(h.rule), h.rule.ref,
            doc.line_of(unit_start + h.start), doc.col_of(unit_start + h.start),
            unit[h.start:h.end], h.message, False, None, kind))
    for h in declined:
        violations.append(Violation(
            h.rule.id, h.rule.name, eff(h.rule), h.rule.ref,
            doc.line_of(unit_start + h.start), doc.col_of(unit_start + h.start),
            unit[h.start:h.end], h.message + " (declined; left as written)", False, None, kind))
    violations.sort(key=lambda v: (v.line, v.col))
    return new_unit, violations, dropped


def run(text: str, only=None, ignore=None, min_severity=None, decide=None,
        config=None) -> Analysis:
    return analyse(segment(text), only=only, ignore=ignore, min_severity=min_severity,
                   decide=decide, config=config)
