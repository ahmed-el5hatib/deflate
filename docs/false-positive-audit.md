# False-positive audit

Rule engines fail on real prose, not on the fixtures you write for them. This
audit measures how often each rule fires on published academic writing, then
records what was changed because of it.

## Corpus

31 documents, 6,940 words, pulled from 12 arXiv categories:

- 24 abstracts (one per paper, two papers per category), wrapped in a LaTeX
  `abstract` environment the way a real paper carries them
- 7 introduction excerpts, about four paragraphs each, from cs.LG, cs.DC,
  math.ST, physics.optics, q-bio.NC, econ.EM and astro-ph.CO

Categories covered: cs.LG, cs.DC, cs.CL, math.ST, stat.ME, physics.optics,
cond-mat.stat-mech, q-bio.NC, econ.EM, astro-ph.CO, eess.SP, hep-th.

The text itself is not in this repository. Nothing is quoted, and no paper is
named; only counts are recorded here. The tool ran report-only, so no fix was
applied to any of it.

## Result

Hits per 1,000 words, before and after the changes below:

| rule | severity | before | after | per 1k before | per 1k after |
|------|----------|-------:|------:|--------------:|-------------:|
| R01 inflated word | error (fix) | 4 | 3 | 0.58 | 0.43 |
| R01R inflated word (check context) | warn (flag) | 14 | 8 | 2.02 | 1.15 |
| R10 copula avoidance | error (fix) | 2 | 2 | 0.29 | 0.29 |
| R12 forced triad | info (flag) | 2 | 0 | 0.29 | 0.00 |
| R13 passive with hidden actor | info (flag) | 8 | 0 | 1.15 | 0.00 |
| R14 long sentence | warn (flag) | 17 | 17 | 2.45 | 2.45 |
| R15 long paragraph | info (flag) | 14 | 2 | 2.02 | 0.29 |
| **total** | | **61** | **32** | **8.79** | **4.61** |

## What changed, and why

**R12 forced triad.** The detector matched any three lowercase words joined by
commas, so a list of nouns or methods fired it. Both hits in the corpus were
lists of technical nouns, not the three-praise-words pattern. The rule now fires
only when all three items are evaluative adjectives from a fixed list, so
`fast, reliable, and scalable` is still flagged and
`identification, estimation, and inference` is not.

**R13 passive with hidden actor.** Every one of the eight hits was ordinary
scientific passive with a thing as the actor: an output verified by inspection,
a noise term suppressed by a feedback loop, a parameter modified by an
instrument. A `by` phrase only hides an actor when the actor is a person or an
organisation, so the rule now requires a human or organisational noun there
(`by the on-call team`, `by an external lab`), or matches the impersonal frame
separately.

**R15 long paragraph.** An abstract is a single paragraph by convention, so the
rule fired on 14 of 24 abstracts without saying anything useful. Paragraphs
inside a LaTeX `abstract` environment are now exempt. The two remaining hits are
genuinely long introduction paragraphs.

**R01 inflated word.** `illuminate`/`illuminating` and `paradigm` were being
replaced mechanically. Both are literal in technical writing (illuminating a
sample; a programming paradigm; a paradigm shift), and `paradigm` -> `model`
would corrupt `paradigm shift`. They moved to the flag-only list.

**R01R inflated word (check context).** `key` and `landscape` fired on ordinary
technical usage (`key exchange`, `energy landscape`). The bare words were
replaced by the collocations that are actually tells: `key factor`, `key role`,
`key insight` and friends, plus `landscape of`. That cut the count from 14 to 8;
the rest are `novel` used as a claim word and `comprehensive` in a survey, both
of which deserve a human look rather than an edit.

**R10 copula avoidance.** `serve as` was replaced even where no article follows,
which produces an ungrammatical sentence (`these values are input to the
solver`). The rule now requires an article after the phrase. Both remaining hits
are of the safe kind.

## What is left

R14 (long sentence) still fires 17 times in 6,940 words, and that is correct:
published sentences are long. It is a warn, flag-only, and the author decides.
R01 `leverage` is replaced mechanically and stays: `we leverage X` -> `we use X`
is meaning-preserving in every instance seen.

## Limits

Abstracts and introductions only, one language, one snapshot in time, 31
documents. It is enough to catch the guards above, not enough to claim a general
false-positive rate for full papers. The corpus is regenerable from the arXiv
API, but the exact papers will not be the same on a later run.
