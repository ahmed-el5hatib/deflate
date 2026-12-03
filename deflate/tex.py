"""LaTeX segmentation: separate editable prose from locked regions.

The only part of a .tex file this tool may edit is prose. Everything else is
"locked": math, code/verbatim, tables, figures, citations and cross-references,
the preamble, the bibliography, and any other environment on the locked list.

Segmentation is a single left-to-right scan. It returns a list of spans that
tile the file exactly, so every offset in the file belongs to exactly one span
and line numbers can be recovered from offsets.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field

# Environments whose entire body is locked (never edited).
LOCKED_ENVS = {
    # math
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "eqnarray", "eqnarray*", "math", "displaymath",
    "split", "cases", "matrix", "pmatrix", "bmatrix", "vmatrix", "array",
    "subequations",
    # code / verbatim
    "verbatim", "verbatim*", "Verbatim", "lstlisting", "minted", "alltt",
    "filecontents", "filecontents*", "comment",
    # tables
    "tabular", "tabular*", "tabularx", "tabulary", "longtable", "supertabular",
    "table", "table*", "threeparttable",
    # figures and floats
    "figure", "figure*", "wrapfigure", "sidewaysfigure", "tikzpicture", "pgfpicture",
    # algorithm floats, including custom algorithm boxes
    "algorithm", "algorithm*", "algorithmic", "algorithmicx", "algpseudocode",
    "algbox", "algboxf", "lstalgorithm",
    # bibliography
    "thebibliography", "IEEEbib",
}

# Commands whose arguments must never be edited. The command token and its
# bracketed/braced arguments are all locked.
LOCKED_CMDS = {
    "cite", "citep", "citet", "citealp", "citeauthor", "citeyear", "citetitle",
    "nocite", "ref", "eqref", "autoref", "cref", "Cref", "pageref", "nameref",
    "label", "url", "href", "code", "texttt", "verb", "lstinline",
    "includegraphics", "input", "include", "includeonly",
    "bibliography", "bibliographystyle", "bibliographyitem",
    "documentclass", "usepackage", "RequirePackage",
    "newcommand", "renewcommand", "providecommand", "def", "newenvironment",
    "renewenvironment", "newcounter", "setcounter", "setlength", "addtolength",
    "definecolor", "hypersetup", "newtheorem", "DeclareMathOperator",
    "vspace", "hspace", "rule", "color", "textcolor", "colorbox", "fcolorbox",
    "thanks", "IEEEauthorblockN", "IEEEauthorblockA", "markboth", "markright",
    "index", "glossary", "footnotemark", "footnotetext", "institute", "affil",
    "author", "date", "maketitle",
}

# Sectioning commands: the command token is locked, the title argument is
# "heading" (prose, but short-form rules only).
HEADING_CMDS = {
    "section", "subsection", "subsubsection", "paragraph", "subparagraph",
    "chapter", "title", "part",
}

MATH_OPENERS = {"$": "$", "$$": "$$", "\\(": "\\)", "\\[": "\\]"}


@dataclass
class Span:
    """A contiguous region of the file with one kind."""

    kind: str          # 'prose' | 'heading' | 'locked'
    start: int
    end: int
    label: str = ""    # e.g. 'equation', 'cite', 'preamble'

    @property
    def length(self) -> int:
        return self.end - self.start


@dataclass
class Document:
    text: str
    spans: list[Span] = field(default_factory=list)
    _line_starts: list[int] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        starts = [0]
        for i, ch in enumerate(self.text):
            if ch == "\n":
                starts.append(i + 1)
        self._line_starts = starts

    # -- offsets ---------------------------------------------------------
    def line_of(self, offset: int) -> int:
        """1-based line number for a character offset."""
        idx = bisect.bisect_right(self._line_starts, offset) - 1
        return idx + 1

    def col_of(self, offset: int) -> int:
        line = self.line_of(offset)
        return offset - self._line_starts[line - 1] + 1

    def line_text(self, line: int) -> str:
        start = self._line_starts[line - 1]
        end = self.text.find("\n", start)
        return self.text[start:] if end == -1 else self.text[start:end]

    # -- span views ------------------------------------------------------
    def spans_of(self, kind: str) -> list[Span]:
        return [s for s in self.spans if s.kind == kind]

    def locked_text(self) -> str:
        return "\x00".join(self.text[s.start:s.end] for s in self.spans if s.kind == "locked")

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.spans:
            if s.kind == "locked":
                key = s.label or "locked"
                out[key] = out.get(key, 0) + 1
        return out


def _match_brace(text: str, i: int) -> int:
    """Given text[i] == '{', return the index of the matching '}'. -1 if none."""
    depth = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _match_bracket(text: str, i: int) -> int:
    """Given text[i] == '[', return the index of the matching ']'."""
    depth = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


_CMD_RE = re.compile(r"\\([A-Za-z@]+\*?|.)")
_BEGIN_RE = re.compile(r"\\begin\s*\{\s*([^}]*?)\s*\}")
_END_RE = re.compile(r"\\end\s*\{\s*([^}]*?)\s*\}")


def _skip_optional_args(text: str, i: int) -> int:
    """Skip any run of [..] and {..} argument groups starting at i."""
    n = len(text)
    while i < n:
        # allow a little whitespace between arguments but not a newline
        j = i
        while j < n and text[j] in " \t":
            j += 1
        if j < n and text[j] == "[":
            end = _match_bracket(text, j)
            if end == -1:
                return i
            i = end + 1
            continue
        if j < n and text[j] == "{":
            end = _match_brace(text, j)
            if end == -1:
                return i
            i = end + 1
            continue
        return i
    return i


def _skip_brackets_only(text: str, i: int) -> int:
    """Skip a run of optional [..] arguments, leaving any {..} group in place."""
    n = len(text)
    while i < n:
        j = i
        while j < n and text[j] in " \t":
            j += 1
        if j < n and text[j] == "[":
            end = _match_bracket(text, j)
            if end == -1:
                return i
            i = end + 1
            continue
        return i
    return i


def _find_env_end(text: str, env: str, start: int) -> int:
    """Return the index just past \\end{env}, honouring nesting of the same env."""
    depth = 1
    i = start
    n = len(text)
    begin_re = re.compile(r"\\begin\s*\{\s*" + re.escape(env) + r"\s*\}")
    end_re = re.compile(r"\\end\s*\{\s*" + re.escape(env) + r"\s*\}")
    while i < n:
        mb = begin_re.search(text, i)
        me = end_re.search(text, i)
        if me is None:
            return n  # unbalanced: lock to end of file (safe)
        if mb is not None and mb.start() < me.start():
            depth += 1
            i = mb.end()
            continue
        depth -= 1
        if depth == 0:
            return me.end()
        i = me.end()
    return n


def _find_math_end(text: str, opener: str, body_start: int) -> int:
    """Return index just past the closing delimiter, or -1."""
    closer = MATH_OPENERS[opener]
    i = body_start
    n = len(text)
    while i < n:
        if text[i] == "\\":
            i += 2
            continue
        if text.startswith(closer, i):
            return i + len(closer)
        if closer == "$" and text[i] == "\n" and opener == "$":
            # an inline math span should not swallow a paragraph break;
            # an unterminated $ is treated as literal text by LaTeX too.
            nxt = text.find("\n", i)
            if nxt != -1 and text.count("$", body_start, nxt) == 0:
                return -1
        i += 1
    return -1


def segment(text: str) -> Document:
    """Split a LaTeX source into prose, heading and locked spans."""
    n = len(text)
    spans: list[Span] = []

    body_start = 0
    m = re.search(r"\\begin\s*\{\s*document\s*\}", text)
    if m:
        body_start = m.end()
        spans.append(Span("locked", 0, m.end(), "preamble"))

    body_end = n
    m = re.search(r"\\end\s*\{\s*document\s*\}", text)
    if m:
        body_end = m.start()

    def add_prose(a: int, b: int) -> None:
        if b > a:
            spans.append(Span("prose", a, b))

    i = body_start
    prose_start = body_start
    while i < body_end:
        ch = text[i]

        # escaped character or a spacing command: part of prose
        if ch == "\\" and i + 1 < n and text[i + 1] in "%&$#_{}":
            i += 2
            continue
        if ch == "\\" and i + 1 < n and text[i + 1] in ",;:! ":
            i += 2
            continue

        # comment
        if ch == "%":
            add_prose(prose_start, i)
            j = text.find("\n", i)
            j = body_end if j == -1 or j > body_end else j
            spans.append(Span("locked", i, j, "comment"))
            i = j
            prose_start = i
            continue

        # math
        if ch == "$":
            opener = "$$" if text.startswith("$$", i) else "$"
            end = _find_math_end(text, opener, i + len(opener))
            if end != -1:
                add_prose(prose_start, i)
                spans.append(Span("locked", i, end, "math"))
                i = end
                prose_start = i
                continue
            i += 1
            continue

        if ch == "\\":
            if text.startswith("\\(", i) or text.startswith("\\[", i):
                opener = text[i:i + 2]
                end = _find_math_end(text, opener, i + 2)
                if end != -1:
                    add_prose(prose_start, i)
                    spans.append(Span("locked", i, end, "math"))
                    i = end
                    prose_start = i
                    continue
                i += 2
                continue

            m = _CMD_RE.match(text, i)
            if not m:
                i += 1
                continue
            name = m.group(1)
            name = name.rstrip("*") if name.endswith("*") else name

            if name == "begin":
                mb = _BEGIN_RE.match(text, i)
                if mb:
                    env = mb.group(1)
                    if env in LOCKED_ENVS:
                        add_prose(prose_start, i)
                        end = _find_env_end(text, env, mb.end())
                        spans.append(Span("locked", i, end, env))
                        i = end
                        prose_start = i
                        continue
                    add_prose(prose_start, i)
                    spans.append(Span("locked", i, mb.end(), "begin:" + env))
                    i = mb.end()
                    prose_start = i
                    continue
                i = m.end()
                continue

            if name == "end":
                me = _END_RE.match(text, i)
                if me:
                    add_prose(prose_start, i)
                    spans.append(Span("locked", i, me.end(), "end:" + me.group(1)))
                    i = me.end()
                    prose_start = i
                    continue
                i = m.end()
                continue

            if name in HEADING_CMDS:
                add_prose(prose_start, i)
                j = _skip_brackets_only(text, m.end())
                spans.append(Span("locked", i, j, name))
                if j < n and text[j] == "{":
                    close = _match_brace(text, j)
                    if close != -1:
                        spans.append(Span("locked", j, j + 1, "brace"))
                        spans.append(Span("heading", j + 1, close, name))
                        spans.append(Span("locked", close, close + 1, "brace"))
                        i = close + 1
                        prose_start = i
                        continue
                i = j
                prose_start = i
                continue

            if name in LOCKED_CMDS or name == "verb":
                add_prose(prose_start, i)
                if name == "verb" or name == "lstinline":
                    # \verb|...| : the delimiter is the next character
                    k = m.end()
                    if k < n and text[k] in " \t":
                        k += 1
                    if k < n:
                        delim = text[k]
                        close = text.find(delim, k + 1)
                        close = body_end if close == -1 else min(close + 1, body_end)
                        spans.append(Span("locked", i, close, "verb"))
                        i = close
                        prose_start = i
                        continue
                j = _skip_optional_args(text, m.end())
                spans.append(Span("locked", i, j, name))
                i = j
                prose_start = i
                continue

            # any other control sequence: lock the token itself, keep scanning
            add_prose(prose_start, i)
            spans.append(Span("locked", i, m.end(), "cmd:" + name))
            i = m.end()
            prose_start = i
            continue

        i += 1

    add_prose(prose_start, body_end)
    if body_end < n:
        spans.append(Span("locked", body_end, n, "postamble"))

    # merge adjacent prose spans (can happen when a zero-width lock is emitted)
    merged: list[Span] = []
    for s in spans:
        if merged and s.kind == "prose" and merged[-1].kind == "prose" and merged[-1].end == s.start:
            merged[-1].end = s.end
        elif s.end > s.start:
            merged.append(s)
    return Document(text=text, spans=merged)


def read_document(path: str) -> Document:
    with open(path, "r", encoding="utf-8") as fh:
        return segment(fh.read())


def tiles_exactly(doc: Document) -> bool:
    """True when the spans cover the file with no gap and no overlap."""
    pos = 0
    for s in doc.spans:
        if s.start != pos:
            return False
        pos = s.end
    return pos == len(doc.text)
