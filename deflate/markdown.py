"""Markdown and plain-text segmentation.

The same contract as the LaTeX segmenter: every character belongs to exactly one
span, and only prose is editable. Locked here:

  * YAML front matter
  * fenced code blocks (``` or ~~~), including the fence lines
  * inline code spans
  * images, and the URL half of a link
  * raw HTML tags and comments
  * autolinks and bare URLs

Headings become heading spans, so only the short-form rules run on them.
"""

from __future__ import annotations

import re

from .tex import Document, Span

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*)$")
_INLINE_CODE = re.compile(r"(`+)(.+?)\1")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_URL = re.compile(r"\[[^\]]*\]\(([^)]*)\)")
_HTML = re.compile(r"<!--.*?-->|<[^>\n]+>")
_AUTOLINK = re.compile(r"<https?://[^>\s]+>|(?<![\w(])(?:https?://)[^\s)>\]]+")


def _inline_spans(text: str, a: int, b: int) -> list[Span]:
    """Locked spans inside one prose line range."""
    found: list[tuple[int, int, str]] = []
    segment = text[a:b]

    def add(m: re.Match, label: str, group: int | None = None) -> None:
        s, e = (m.span(group) if group is not None else m.span())
        found.append((a + s, a + e, label))

    for m in _HTML.finditer(segment):
        add(m, "html")
    for m in _IMAGE.finditer(segment):
        add(m, "image")
    for m in _LINK_URL.finditer(segment):
        add(m, "link", 1)
    for m in _INLINE_CODE.finditer(segment):
        add(m, "code")
    for m in _AUTOLINK.finditer(segment):
        add(m, "url")

    # keep the outermost non-overlapping spans, left to right
    found.sort(key=lambda t: (t[0], -(t[1] - t[0])))
    out: list[Span] = []
    last = -1
    for s, e, label in found:
        if s < last or e <= s:
            continue
        out.append(Span("locked", s, e, label))
        last = e
    return out


def segment(text: str) -> Document:
    """Split Markdown (or plain text) into prose, heading and locked spans."""
    spans: list[Span] = []
    n = len(text)
    i = 0
    prose_start = 0

    def flush(upto: int) -> None:
        nonlocal prose_start
        if upto > prose_start:
            _prose_with_inline(spans, text, prose_start, upto)
        prose_start = upto

    # front matter
    if text.startswith("---\n"):
        end = text.find("\n---", 3)
        if end != -1:
            end = text.find("\n", end + 1)
            end = n if end == -1 else end + 1
            spans.append(Span("locked", 0, end, "frontmatter"))
            i = prose_start = end

    while i < n:
        line_end = text.find("\n", i)
        line_end = n if line_end == -1 else line_end
        line = text[i:line_end]

        fence = _FENCE.match(line)
        if fence:
            flush(i)
            marker = fence.group(1)
            close = re.compile(r"^ {0,3}" + re.escape(marker[0]) + r"{" + str(len(marker)) + r",}\s*$")
            j = line_end + 1
            end = n
            while j < n:
                le = text.find("\n", j)
                le = n if le == -1 else le
                if close.match(text[j:le]):
                    end = min(le + 1, n)
                    break
                j = le + 1
            spans.append(Span("locked", i, end, "code"))
            i = prose_start = end
            continue

        head = _HEADING.match(line)
        if head:
            flush(i)
            hashes = len(head.group(1))
            spans.append(Span("locked", i, i + hashes, "cmd:heading"))
            start = i + hashes
            while start < line_end and text[start] == " ":
                start += 1
            if start > i + hashes:
                spans.append(Span("locked", i + hashes, start, "brace"))
            if start < line_end:
                spans.append(Span("heading", start, line_end))
            spans.append(Span("locked", line_end, min(line_end + 1, n), "brace"))
            i = prose_start = min(line_end + 1, n)
            continue

        i = line_end + 1

    flush(n)
    return Document(text=text, spans=spans)


def _prose_with_inline(spans: list[Span], text: str, a: int, b: int) -> None:
    """Prose span for a..b, minus the inline constructs inside it."""
    cursor = a
    for span in _inline_spans(text, a, b):
        if span.start > cursor:
            spans.append(Span("prose", cursor, span.start))
        spans.append(span)
        cursor = span.end
    if b > cursor:
        spans.append(Span("prose", cursor, b))


def segment_plain(text: str) -> Document:
    """Plain text: everything is prose, nothing is locked."""
    return Document(text=text, spans=[Span("prose", 0, len(text))] if text else [])
