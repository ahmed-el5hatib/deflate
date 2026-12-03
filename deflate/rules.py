"""Rule catalogue: detectors and mechanical fixers.

The rule set is adapted from an existing humanizer checklist; the three public
skill files (blader, brandonwise, haidrrrry) supply the pattern catalogue behind
it. Where a public list and the checklist disagree, the checklist wins, and the
public entry is kept only if it does not contradict it.

Every rule is deterministic: same input, same output, no model, no randomness.
A rule either fixes mechanically (replacement is a string) or flags only
(replacement is None) when the repair needs a judgement about meaning.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    severity: str      # 'error' | 'warn' | 'info'
    ref: str           # cross-reference into the source rule catalogue
    fixable: bool
    description: str


@dataclass
class Hit:
    rule: Rule
    start: int                 # offset relative to the unit text
    end: int
    message: str
    replacement: str | None = None
    splits: int = 0            # sentence splits implied by the fix
    deletes_sentence: bool = False
    # absolute offsets are filled in by the engine
    abs_start: int = 0
    abs_end: int = 0


# ---------------------------------------------------------------------------
# Rule table
# ---------------------------------------------------------------------------

RULES: dict[str, Rule] = {}


def _rule(rid: str, name: str, severity: str, ref: str, fixable: bool, desc: str) -> Rule:
    r = Rule(rid, name, severity, ref, fixable, desc)
    RULES[rid] = r
    return r


R01 = _rule("R01", "inflated word", "error", "C11", True,
            "AI vocabulary with a plain equivalent. Substituted mechanically.")
R01R = _rule("R01R", "inflated word (check context)", "warn", "C11", False,
             "Word on the AI list that is often a technical term here. Flagged, not replaced.")
R02 = _rule("R02", "staged run-up", "error", "C4", True,
            "Opener that announces the point instead of making it. Deleted.")
R03 = _rule("R03", "not-X-but-Y", "error", "C1", True,
            "Negative contrast where the negative half adds no claim. Simple forms folded to 'X and Y'.")
R03R = _rule("R03R", "not-X-but-Y (needs rewrite)", "warn", "C1", False,
             "Negative contrast whose repair needs a new clause. Flagged only.")
R04 = _rule("R04", "dash as connector", "error", "C8", True,
            "Em dash used to join clauses. Replaced by a period or a comma.")
R05 = _rule("R05", "filler phrase", "error", "C11", True,
            "Wordy construction with a shorter equivalent. Replaced.")
R06 = _rule("R06", "stacked qualifier", "error", "C9", True,
            "Redundant hedge pair. Collapsed to one hedge.")
R06R = _rule("R06R", "hedging phrase", "warn", "C9", False,
             "Hedge that may be load-bearing. Flagged only.")
R07 = _rule("R07", "duplicated opener", "warn", "C7", False,
            "The same two-word sentence opening repeated in one paragraph. Needs a merge or a new subject.")
R08 = _rule("R08", "editorialising opener", "error", "C7", True,
            "Sentence-initial moreover/furthermore/additionally and friends. Deleted.")
R09 = _rule("R09", "inflated significance", "warn", "C12", False,
            "A fact dressed as a milestone. Keep the fact, drop the framing.")
R10 = _rule("R10", "copula avoidance", "error", "C11", True,
            "serves as / stands as before an article, instead of is. Replaced by the plain copula.")
R11 = _rule("R11", "vague attribution", "warn", "C9", False,
            "An unnamed authority stands in for a source. Name it or cut the claim.")
R12 = _rule("R12", "forced triad", "info", "C6", False,
            "Three evaluative adjectives in a row. A list of nouns or methods is not flagged.")
R13 = _rule("R13", "passive with hidden actor", "info", "C10", False,
            "Passive whose 'by' phrase names people, or an impersonal frame. Name the actor if clearer.")
R14 = _rule("R14", "long sentence", "warn", "C14", False,
            "Over 40 words. Split at a real clause boundary.")
R15 = _rule("R15", "long paragraph", "info", "C14", False,
            "Over 150 words or 8 sentences. Split by topic.")
R16 = _rule("R16", "chatbot residue", "error", "C4", True,
            "Chat wrapper or offer left in the text. Sentence deleted.")
R17 = _rule("R17", "curly quote", "error", "C8", True,
            "Smart quotes. Replaced by straight quotes.")
R18 = _rule("R18", "vague association", "warn", "C13", False,
            "Says two things are connected without saying how.")
R19 = _rule("R19", "one-line closer", "info", "C2", False,
            "Short paragraph that restates the point instead of adding to it.")
R20 = _rule("R20", "shallow -ing clause", "warn", "C12", False,
            "Participial tail that asserts significance. Keep the fact, cut the tail.")
R21 = _rule("R21", "title-case heading", "info", "C7", False,
            "Heading capitalises every word. Sentence case unless it is a proper name.")

ALL_RULES = list(RULES.values())


# ---------------------------------------------------------------------------
# Vocabulary tables
# ---------------------------------------------------------------------------

# Word or phrase -> plain replacement. Longest phrases first at match time.
FIX_WORDS: dict[str, str] = {
    # multiword first
    "delve into": "look at", "delves into": "looks at", "delving into": "looking at",
    "deep dive into": "close look at", "a deep dive": "a close look",
    "embark on": "start", "embarks on": "starts", "embarking on": "starting",
    "in the realm of": "in", "a testament to": "evidence of", "testament to": "evidence of",
    "plays a crucial role in": "is central to", "play a crucial role in": "are central to",
    # single words
    "showcase": "show", "showcases": "shows", "showcasing": "showing", "showcased": "showed",
    "seamless": "smooth", "seamlessly": "smoothly", "seamlessness": "smoothness",
    "leverage": "use", "leverages": "uses", "leveraging": "using", "leveraged": "used",
    "foster": "encourage", "fosters": "encourages", "fostering": "encouraging", "fostered": "encouraged",
    "holistic": "whole", "myriad": "many", "plethora": "many",
    "cornerstone": "base", "realm": "area",
    "groundbreaking": "new", "renowned": "well known",
    "meticulous": "careful", "meticulously": "carefully",
    "vibrant": "lively",
    "utilize": "use", "utilizes": "uses", "utilizing": "using", "utilized": "used",
    "facilitate": "help", "facilitates": "helps", "facilitating": "helping", "facilitated": "helped",
    "encompass": "include", "encompasses": "includes", "encompassing": "including",
    "bolster": "support", "bolsters": "supports", "bolstered": "supported", "bolstering": "supporting",
    "intricate": "complex", "intricacies": "details",
    "enduring": "lasting",
    "pivotal": "central",
    "unpack": "explain", "unpacks": "explains", "unpacking": "explaining",
    "underscore": "show", "underscores": "shows", "underscoring": "showing",
    "impactful": "effective",
    "transformative": "far-reaching",
}

# Words that are tells in a blog post but routine technical vocabulary in a
# paper. Flagged for the author to judge, never replaced.
FLAG_WORDS: dict[str, str] = {
    "robust": "often a statistical or engineering term (robustness checks, robust estimation)",
    "crucial": "often a technical qualifier; keep if the claim needs it",
    "comprehensive": "often part of a title or a named survey",
    "significant": "a statistical term of art; check whether it means p<0.05 here",
    "novel": "a claim word; the paper may mean it literally",
    "landscape of": "figurative use is a tell; technical use (energy landscape) is not",
    "valuable": "check whether it adds a claim",
    "synergy": "usually empty",
    "paramount": "usually empty",
    "multifaceted": "usually empty",
    "invaluable": "usually empty",
    "beacon": "usually empty",
    "nestled": "usually empty",
    "garner": "usually empty",
    "elevate": "usually empty",
    "unlock": "usually empty",
    "unleash": "usually empty",
    "harness": "usually empty",
    "catalyze": "usually empty",
    "interplay": "usually empty",
    "tapestry": "usually empty",
    "testament": "usually empty",
    "quietly": "usually empty",
    # collocations that are tells where the bare word is not
    "key factor": "often padding; the fact can usually stand alone",
    "key role": "often padding; the fact can usually stand alone",
    "key driver": "often padding; the fact can usually stand alone",
    "key insight": "often padding; the fact can usually stand alone",
    "key takeaway": "often padding; the fact can usually stand alone",
    "key element": "often padding; the fact can usually stand alone",
    "key component": "often padding; the fact can usually stand alone",
    "key aspect": "often padding; the fact can usually stand alone",
    "key challenge": "often padding; the fact can usually stand alone",
    # literal in several fields, figurative otherwise: never replaced
    "illuminate": "literal in optics and imaging; figurative use is the tell",
    "illuminates": "literal in optics and imaging; figurative use is the tell",
    "illuminating": "literal in optics and imaging; figurative use is the tell",
    "paradigm": "a real term of art (paradigm shift, programming paradigm)",
}

# Run-up phrases: deleted outright. Longest first.
RUNUPS = [
    "it is worth noting that", "it is worth mentioning that",
    "it is important to note that", "it is important to mention that",
    "it should be noted that", "it is interesting to note that",
    "it goes without saying that", "needless to say,",
    "without further ado,", "at the end of the day,",
    "the fact of the matter is that", "what this means is that",
    "as we can see,", "as we have seen,", "as we will see,",
    "here's the thing:", "here is the thing:", "here's what you need to know:",
    "let us", "let's", "here's", "here is", "here are",
    "it is clear that", "it is evident that",
]

# Filler phrases with a shorter equivalent.
FILLERS: dict[str, str] = {
    "in order to": "to", "in order for": "for",
    "due to the fact that": "because", "owing to the fact that": "because",
    "on account of the fact that": "because", "in spite of the fact that": "although",
    "at this point in time": "now", "in the event that": "if",
    "a large number of": "many", "a majority of": "most",
    "has the ability to": "can", "have the ability to": "can",
    "is able to": "can", "are able to": "can",
    "for the purpose of": "to", "prior to": "before", "subsequent to": "after",
    "in the near future": "soon", "with the exception of": "except",
    "in a timely manner": "promptly",
}

# Redundant hedge pairs.
QUALIFIERS: dict[str, str] = {
    "could potentially": "could", "may possibly": "may", "might possibly": "might",
    "would possibly": "would", "can potentially": "can", "could possibly": "could",
    "might arguably": "might", "could arguably": "could", "may arguably": "may",
    "possibly might": "might", "potentially could": "could",
}

QUALIFIER_FLAGS = ["it could be argued that", "it is also possible that", "to be fair",
                   "arguably", "somewhat", "it may be that"]

# Editorialising sentence openers (deleted).
DISCOURSE = ["moreover,", "furthermore,", "additionally,", "notably,", "importantly,",
             "in conclusion,", "in summary,", "overall,", "ultimately,", "firstly,",
             "secondly,", "thirdly,", "lastly,"]

SIGNIFICANCE = [
    "plays a crucial role", "plays a key role", "plays a pivotal role",
    "marks a pivotal moment", "marks a significant milestone",
    "serves as a testament", "stands as a testament", "is a testament to",
    "underscores the importance", "underscore the importance",
    "highlights the significance", "the future looks bright",
    "exciting times ahead", "setting the stage for", "indelible mark",
    "evolving landscape", "game-changer", "leaves a lasting legacy",
    "reflects a broader", "stands as a symbol",
]

COPULA: dict[str, str] = {
    "serves as": "is", "serve as": "are", "served as": "was",
    "stands as": "is", "stand as": "are",
    "functions as": "is", "function as": "are",
    "operates as": "is", "operate as": "are",
    "boasts": "has", "boast": "have",
}

ATTRIBUTION = ["experts believe", "experts argue", "studies show", "studies have shown",
               "research shows", "research suggests", "it is widely believed",
               "some critics argue", "industry reports", "observers have cited",
               "many argue", "it is generally accepted", "scientists say",
               "it is commonly known"]

CHAT = ["i hope this helps", "hope this helps", "let me know if", "great question",
        "certainly!", "of course!", "as an ai", "you're absolutely right",
        "would you like me to", "here is an overview", "i'd be happy to",
        "let me know what you think", "feel free to"]

ASSOCIATION = ["in connection with", "in association with", "in relation to"]

ING_TAILS = ["highlighting", "underscoring", "emphasizing", "ensuring", "reflecting",
             "symbolizing", "contributing to", "cultivating", "fostering",
             "encompassing", "showcasing", "illustrating the importance"]

CLOSER_OPENERS = ["that is", "that's", "this shows", "this is the", "these are the",
                  "read that again", "let that sink in", "that distinction",
                  "this matters", "that's the real"]

CURLY = {"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'",
         "\u2013": None, "\u2014": None}  # dashes handled by R04


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _phrase_regex(phrases) -> re.Pattern:
    ordered = sorted(phrases, key=len, reverse=True)
    alt = "|".join(re.escape(p) for p in ordered)
    return re.compile(r"(?<![\w-])(?:" + alt + r")(?![\w-])", re.IGNORECASE)


def _match_case(src: str, repl: str) -> str:
    if src.isupper() and len(src) > 1:
        return repl.upper()
    if src[:1].isupper():
        return repl[:1].upper() + repl[1:]
    return repl


_FIX_RE = _phrase_regex(FIX_WORDS.keys())
_FLAG_RE = _phrase_regex(FLAG_WORDS.keys())
_RUNUP_RE = _phrase_regex(RUNUPS)
_FILLER_RE = _phrase_regex(FILLERS.keys())
_QUAL_RE = _phrase_regex(QUALIFIERS.keys())
_QUALFLAG_RE = _phrase_regex(QUALIFIER_FLAGS)
_SIG_RE = _phrase_regex(SIGNIFICANCE)
_COPULA_RE = _phrase_regex(COPULA.keys())
_ARTICLE_AFTER = re.compile(r"\s+(?:a|an|the)\b", re.IGNORECASE)
_ATTR_RE = _phrase_regex(ATTRIBUTION)
_CHAT_RE = _phrase_regex(CHAT)
_ASSOC_RE = _phrase_regex(ASSOCIATION)
_ING_RE = re.compile(r",\s+(" + "|".join(re.escape(p) for p in ING_TAILS) + r")\b", re.IGNORECASE)
_DISCOURSE_RE = re.compile(r"(?<![.!?]\s)(?<!^)\b(" + "|".join(re.escape(d) for d in DISCOURSE) + r")\s+",
                           re.IGNORECASE)


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’\-]*", text))


# ---------------------------------------------------------------------------
# Sentence-level detectors
# ---------------------------------------------------------------------------

def detect_inflated(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    for m in _FIX_RE.finditer(text):
        src = m.group(0)
        repl = FIX_WORDS[src.lower()]
        new = _match_case(src, repl)
        if new != src:
            out.append(Hit(R01, m.start(), m.end(), f"'{src}' -> '{new}'", new))
    for m in _FLAG_RE.finditer(text):
        src = m.group(0)
        out.append(Hit(R01R, m.start(), m.end(),
                       f"'{src}': {FLAG_WORDS[src.lower()]}", None))
    return out


# Run-ups that are ordinary English in the middle of a sentence: only a
# sentence-initial match is a tell.
RUNUP_ANCHORED = {"here is", "here are", "here's", "it is clear that",
                  "it is evident that", "as we can see,", "as we will see,"}


def detect_runup(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    lead = len(text) - len(text.lstrip())
    for m in _RUNUP_RE.finditer(text):
        if m.group(0).lower() in RUNUP_ANCHORED and m.start() != lead:
            continue
        start, end = m.start(), m.end()
        # swallow one following space so the join is clean
        if end < len(text) and text[end] == " ":
            end += 1
        out.append(Hit(R02, start, end, f"run-up '{m.group(0).strip()}' removed", ""))
    return out


_NOT_ONLY = re.compile(
    r"\bnot\s+(?:only|just|merely|simply)\s+(?P<x>[^,;:.!?]+?)\s*,?\s*but\s+(?:also\s+)?(?P<y>[^,;:.!?]+?)(?=[,;:.!?]|$)",
    re.IGNORECASE)
_NOT_X_BUT_Y_LOOSE = re.compile(
    r"\bnot\s+\w[\w\s'-]{0,40}?,\s*but\b"
    r"|\bmore than just\b"
    r"|\bis not\s+\w[\w\s'-]{0,30}?\.\s+It is\b"
    r"|\bnot\s+(?:merely|just|only|simply)\s+\w[\w\s'-]{0,30}?,\s*it is\b",
    re.IGNORECASE)
_COPULA_BEFORE = re.compile(r"\b(?:is|are|was|were|be|been|being|remains|seems?)\s+$", re.IGNORECASE)


def detect_not_x_but_y(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    covered: list[tuple[int, int]] = []
    for m in _NOT_ONLY.finditer(text):
        x = m.group("x").strip()
        y = m.group("y").strip()
        covered.append((m.start(), m.end()))
        before = text[max(0, m.start() - 20):m.start()]
        words_x = _word_count(x)
        words_y = _word_count(y)
        safe = (words_x <= 10 and words_y <= 10
                and "that" not in x.lower().split()
                and "," not in x and "," not in y
                and _COPULA_BEFORE.search(before) is not None)
        if safe:
            repl = f"{x} and {y}"
            out.append(Hit(R03, m.start(), m.end(), f"'not only X but also Y' -> 'X and Y'", repl))
        else:
            out.append(Hit(R03R, m.start(), m.end(),
                           "negative contrast; state the positive claim directly", None))
    for m in _NOT_X_BUT_Y_LOOSE.finditer(text):
        if any(a <= m.start() < b for a, b in covered):
            continue
        out.append(Hit(R03R, m.start(), m.end(),
                       "negative contrast; state the positive claim directly", None))
    return out


_DASH_RE = re.compile(r"(?:\s*(?:\u2014|---)\s*)|(?:\s+--\s+)")


def detect_dash(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    for m in _DASH_RE.finditer(text):
        # a dash between digits is a numeric range, not a connector
        left = text[m.start() - 1] if m.start() > 0 else ""
        right = text[m.end()] if m.end() < len(text) else ""
        if left.isdigit() and right.isdigit():
            continue
        after = text[m.end():m.end() + 40].lstrip()
        nxt = after[:1]
        if nxt and (nxt.isupper() or nxt in "\\$"):
            repl, splits = ". ", 1
        else:
            repl, splits = ", ", 0
        out.append(Hit(R04, m.start(), m.end(),
                       f"dash connector replaced by '{repl.strip() or ','}'", repl, splits=splits))
    return out


def detect_filler(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    for m in _FILLER_RE.finditer(text):
        src = m.group(0)
        repl = _match_case(src, FILLERS[src.lower()])
        out.append(Hit(R05, m.start(), m.end(), f"'{src}' -> '{repl}'", repl))
    return out


def detect_qualifier(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    for m in _QUAL_RE.finditer(text):
        src = m.group(0)
        repl = _match_case(src, QUALIFIERS[src.lower()])
        out.append(Hit(R06, m.start(), m.end(), f"stacked hedge '{src}' -> '{repl}'", repl))
    for m in _QUALFLAG_RE.finditer(text):
        out.append(Hit(R06R, m.start(), m.end(), f"hedge '{m.group(0)}' - check the claim needs it", None))
    return out


def detect_discourse(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    stripped = text.lstrip()
    lead = len(text) - len(stripped)
    for word in DISCOURSE:
        if stripped.lower().startswith(word + " "):
            out.append(Hit(R08, lead, lead + len(word) + 1,
                           f"editorialising opener '{word.strip()}' removed", ""))
            break
    return out


def detect_significance(text: str, kind: str) -> list[Hit]:
    return [Hit(R09, m.start(), m.end(),
                f"significance inflation '{m.group(0)}' - keep the fact, drop the framing", None)
            for m in _SIG_RE.finditer(text)]


def detect_copula(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    for m in _COPULA_RE.finditer(text):
        src = m.group(0)
        # "serve as a baseline" -> "is a baseline" is safe; "serve as baseline"
        # or "serve as input to" would need a rewrite, so leave those alone.
        if src.lower().endswith("as") and not _ARTICLE_AFTER.match(text, m.end()):
            continue
        repl = _match_case(src, COPULA[src.lower()])
        out.append(Hit(R10, m.start(), m.end(), f"copula avoidance '{src}' -> '{repl}'", repl))
    return out


def detect_attribution(text: str, kind: str) -> list[Hit]:
    return [Hit(R11, m.start(), m.end(),
                f"unnamed authority '{m.group(0)}' - name the source or cut the claim", None)
            for m in _ATTR_RE.finditer(text)]


# Evaluative adjectives: the triad tell is three interchangeable praise words.
# A three-item list of nouns or methods ("identification, estimation, and
# inference") is ordinary technical writing and is not flagged.
TRIAD_ADJECTIVES = {
    "fast", "reliable", "scalable", "secure", "efficient", "robust", "powerful",
    "flexible", "simple", "easy", "modern", "intuitive", "comprehensive",
    "seamless", "innovative", "affordable", "accurate", "sustainable",
    "transparent", "accessible", "responsive", "lightweight", "portable",
    "versatile", "practical", "proven", "cutting-edge", "state-of-the-art",
    "high-quality", "well-designed", "user-friendly", "cost-effective",
    "world-class", "reliable", "clean", "clear", "smooth",
}

_TRIAD_RE = re.compile(r"\b([a-z][a-z-]{2,}),\s+([a-z][a-z-]{2,}),?\s+and\s+([a-z][a-z-]{2,})\b")


def detect_triad(text: str, kind: str) -> list[Hit]:
    if _word_count(text) < 5:
        return []
    out = []
    for m in _TRIAD_RE.finditer(text):
        items = [w.lower() for w in m.groups()]
        if not all(w in TRIAD_ADJECTIVES for w in items):
            continue
        out.append(Hit(R12, m.start(), m.end(),
                       f"three-item list '{m.group(0)}' - use the count the meaning needs", None))
    return out


# A by-phrase only hides an actor when the actor is a person or a group of
# people. "can be verified by inspection" and "is suppressed by the feedback
# loop" are ordinary scientific passive and are not flagged.
_AGENT_NOUNS = (
    r"(?:(?:an?|the)\s+(?:[\w-]+\s+){0,2})?"
    r"(?:us|me|them|him|her|everyone|someone|people|many|some|others|"
    r"researchers?|authors?|experts?|users?|practitioners?|engineers?|"
    r"scientists?|developers?|analysts?|reviewers?|editors?|designers?|"
    r"operators?|colleagues?|students?|teachers?|readers?|customers?|clients?|"
    r"staff|teams?|community|communities|management|committee|group|"
    r"labs?|institutes?|departments?|universit(?:y|ies)|compan(?:y|ies)|"
    r"vendors?|manufacturers?|suppliers?|providers?|contractors?|"
    r"agenc(?:y|ies)|firms?|organi[sz]ations?)"
)
_PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being)\s+(?:\w+(?:ed|en)|built|done|made|shown|given|taken|"
    r"known|seen|found|held|sent|left|set)\s+by\s+" + _AGENT_NOUNS + r"\b", re.IGNORECASE)
_IMPERSONAL_RE = re.compile(
    r"\b(?:it (?:was|is) (?:found|observed|noted|shown) that|it can be seen that)\b", re.IGNORECASE)


def detect_passive(text: str, kind: str) -> list[Hit]:
    out = [Hit(R13, m.start(), m.end(),
               f"passive with a by-phrase '{m.group(0)}' - name the actor if it is clearer", None)
           for m in _PASSIVE_RE.finditer(text)]
    out += [Hit(R13, m.start(), m.end(),
                f"impersonal frame '{m.group(0)}' - name the actor", None)
            for m in _IMPERSONAL_RE.finditer(text)]
    return out


def detect_long_sentence(text: str, kind: str) -> list[Hit]:
    if kind != "sentence":
        return []
    n = _word_count(text)
    if n > 40:
        return [Hit(R14, 0, len(text), f"{n} words - split at a clause boundary", None)]
    return []


def detect_chat(text: str, kind: str) -> list[Hit]:
    out: list[Hit] = []
    for m in _CHAT_RE.finditer(text):
        if kind == "sentence" and _word_count(text) <= 12:
            out.append(Hit(R16, 0, len(text), f"chat residue '{m.group(0)}' - sentence removed",
                           "", deletes_sentence=True))
        else:
            out.append(Hit(R16, m.start(), m.end(), f"chat residue '{m.group(0)}' - remove it", None))
    return out


_CURLY_RE = re.compile("[\u201c\u201d\u2018\u2019]")


def detect_curly(text: str, kind: str) -> list[Hit]:
    return [Hit(R17, m.start(), m.end(),
                f"curly quote '{m.group(0)}' -> '{CURLY[m.group(0)]}'", CURLY[m.group(0)])
            for m in _CURLY_RE.finditer(text)]


def detect_association(text: str, kind: str) -> list[Hit]:
    return [Hit(R18, m.start(), m.end(),
                f"vague association '{m.group(0)}' - name the relationship", None)
            for m in _ASSOC_RE.finditer(text)]


def detect_ing_tail(text: str, kind: str) -> list[Hit]:
    return [Hit(R20, m.start(), m.end(),
                f"participial tail '{m.group(1)}' asserts significance - cut it or state the fact", None)
            for m in _ING_RE.finditer(text)]


SENTENCE_RULES = [
    detect_inflated, detect_runup, detect_not_x_but_y, detect_dash, detect_filler,
    detect_qualifier, detect_discourse, detect_significance, detect_copula,
    detect_attribution, detect_triad, detect_passive, detect_long_sentence,
    detect_chat, detect_curly, detect_association, detect_ing_tail,
]

# Rules that make no sense on a heading (a title is not a sentence).
HEADING_SKIP = {"R02", "R04", "R13", "R14", "R15", "R19", "R16", "R03R"}


def detect_heading_title_case(text: str, kind: str) -> list[Hit]:
    words = re.findall(r"[A-Za-z][A-Za-z'\-]*", text)
    if len(words) < 3:
        return []
    caps = sum(1 for w in words[1:] if w[:1].isupper())
    if caps / max(1, len(words) - 1) >= 0.6:
        return [Hit(R21, 0, len(text), "title case in a heading - use sentence case", None)]
    return []


HEADING_RULES = [detect_heading_title_case, detect_inflated, detect_filler, detect_curly,
                 detect_copula, detect_dash]
