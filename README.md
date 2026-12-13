# deflate

![deflate reporting violations in a LaTeX file, with the fix for each](docs/cli.png)


A deterministic checker and fixer for AI-tell writing patterns in LaTeX academic
prose. No model, no API call, no rewriting service: a rule engine plus a
verifier. Same input always gives the same output, and every change is shown as
a diff before you accept it.

Point it at a `.tex` file. It edits only prose. Math, code, verbatim, tables,
figures, `\cite`/`\ref`/`\eqref`/`\label` arguments, the preamble and the
bibliography are locked and never touched.

## How to use

Python 3.10 or newer, standard library only, nothing to install. Run it from the
repo root, or install it and get a `deflate` command:

```bash
pip install .
deflate paper.tex --diff
```

From the repo root:

```bash
python3 -m deflate paper.tex                  # report
python3 -m deflate paper.tex --diff           # report plus unified diff
python3 -m deflate paper.tex --write out.tex  # patch, verify, write
```

Read the diff before you accept the patch. The tool never writes anything when
the verifier fails.

### Worked example

Everything below is real output from this repo, run on
[`examples/dirty.tex`](examples/dirty.tex). That file trips every rule on
purpose, and it carries tells inside math, a table, a figure, a verbatim block,
a comment and the bibliography to show those are never touched.

**1. The report.** `python3 -m deflate examples/dirty.tex`

```
deflate 0.1  examples/dirty.tex
prose 528 words, 41 sentences, 25 paragraphs | locked: cite 1, code 1, comment 1, eqref 1, equation 1, figure 1, label 1, maketitle 1, math 1, postamble 1, preamble 1, ref 1, section 3, table 1, thebibliography 1, verbatim 1

VIOLATIONS  57 (error 31, warn 19, info 7; fixable 31, flag-only 26)
  R01 inflated word [error, fix] 6
    L12:79  'delve into' -> 'look at'
              "delve into"
    L16:40  'utilize' -> 'use'
              "utilize"
    L20:68  'a testament to' -> 'evidence of'
              "a testament to"
    L20:114  'pivotal' -> 'central'
              "pivotal"
    L42:101  'seamless' -> 'smooth'
              "seamless"
    L63:22  'underscore' -> 'show'
              "underscore"
```

Each violation carries the line, the column, the matched text, the rule and a
severity. The full report, all 57 of them grouped by rule, is
[`examples/report.txt`](examples/report.txt).

**2. The diff.** `python3 -m deflate examples/dirty.tex --diff --write examples/patched.tex`
shows before and after for every change. Four of them, verbatim:

```diff
-The collector — a small agent — drains the queue every 10\,ms. The queue is drained by the collector at a rate of 10\,ms, and the records are stored in a ring buffer. This is not a tool, but a mirror of the deployment. A tempting approach would be to poll the queue continuously.
+The collector, a small agent, drains the queue every 10\,ms. The queue is drained by the collector at a rate of 10\,ms, and the records are stored in a ring buffer. This is not a tool, but a mirror of the deployment. A tempting approach would be to poll the queue continuously.

-The service serves as a bridge between the two tiers and stands as a testament to careful engineering, marking a pivotal moment in log transport.
+The service is a bridge between the two tiers and is evidence of careful engineering, marking a central moment in log transport.

-“Honestly,” the operator said, “the counters are fine.” Here's the thing: the system is not just fast, but also small. Overall, it works. In conclusion, the future looks bright.
+"Honestly," the operator said, "the counters are fine." The system is fast and small. It works. The future looks bright.

-Overall, the results underscore the importance of careful engineering, reflecting a commitment to quality.
+The results show the importance of careful engineering, reflecting a commitment to quality.
```

Those four lines are R04 (dash connector), R01 + R10 (`serves as`, `stands as`,
`a testament to`, `pivotal`), R17 + R02 + R03 + R08 (curly quotes, the
`Here's the thing:` run-up, `not just X but also Y`, and the `Overall,` /
`In conclusion,` openers), and R08 + R01 again at the end. Notice what did
**not** change: the captions (still `pivotal` and `seamless`, still with their
em dash), the `%` comment, the `\cite` keys, `$x \in \{0,1\}$`, and the
numeric range `1,024.5--1,031.2`. The complete diff is
[`examples/diff.txt`](examples/diff.txt).

**3. The verifier.** Every run is checked before anything is written:

```
VERIFY  PASS
  ok   numbers      numbers: identical
  ok   citations    cite/ref keys (6): identical
  ok   math         math spans: 1 -> 1
  ok   locked regions locked spans and prose spans unchanged
  ok   sentences    41 -> 40 sentences (allowed up to 41: 0 split(s) from fixes)
  ok   words        528 -> 487 words (-7.8%)
```

**4. Running it again changes nothing.** `python3 -m deflate examples/patched.tex`

```
VIOLATIONS  23 (error 0, warn 16, info 7; fixable 0, flag-only 23)
  R01R inflated word (check context) [warn, flag] 4
    L12:18  'crucial': often a technical qualifier; keep if the claim needs it
FIXES  none (nothing mechanical to change)
```

Zero fixable hits and zero changes: the fixes are idempotent. What is left is
the 23 flag-only hits, which are the sentences a rule engine should not touch.
The full second report is
[`examples/rerun-report.txt`](examples/rerun-report.txt).

| file | what it is |
|------|------------|
| [`examples/dirty.tex`](examples/dirty.tex) | the input, with tells inside locked regions too |
| [`examples/report.txt`](examples/report.txt) | full report on the input |
| [`examples/patched.tex`](examples/patched.tex) | the patched output |
| [`examples/diff.txt`](examples/diff.txt) | the unified diff of every change |
| [`examples/rerun-report.txt`](examples/rerun-report.txt) | report on the patched file, showing idempotency |

### Run the tests

```bash
python3 -m unittest discover -s tests -t .
```

## What it fixes automatically

Only patterns with one correct mechanical repair:

| rule | pattern | example |
|------|---------|---------|
| R01 | inflated word with a plain equivalent | `utilize` -> `use`, `delve into` -> `look at`, `pivotal` -> `central` |
| R02 | staged run-up | `It is worth noting that X.` -> `X.` |
| R03 | simple `not only X but also Y` after a copula | `is not only fast but also secure` -> `is fast and secure` |
| R04 | em dash used as a connector | `the agent — a small one — drains` -> `the agent, a small one, drains` |
| R05 | wordy filler with a shorter form | `in order to` -> `to`, `due to the fact that` -> `because` |
| R06 | redundant hedge pair | `could potentially` -> `could` |
| R08 | editorialising sentence opener | `Moreover, ` / `Furthermore, ` / `Overall, ` deleted |
| R10 | copula avoidance before an article | `serves as a bridge` -> `is a bridge`, `boasts` -> `has` |
| R16 | chat residue in a whole sentence | `I hope this helps.` deleted |
| R17 | curly quotes | `“x”` -> `"x"` |

## What it only flags

Patterns whose repair needs a judgement about meaning. The tool reports the
line, the matched text and the reason, and leaves the sentence alone:

- **R03R** `not X but Y` where the negative half carries a clause (`This is not a tool, but a mirror of the deployment.`)
- **R07** the same two-word sentence opener three or more times in one paragraph
- **R09** inflated significance (`serves as a testament`, `marks a pivotal moment`, `the future looks bright`)
- **R11** unnamed authority (`experts believe`, `studies show`) with no citation
- **R12** forced triads of evaluative adjectives (`fast, reliable, and scalable`). A three-item list of nouns or methods (`identification, estimation, and inference`) is normal technical writing and is not flagged
- **R13** passive whose `by` phrase names people or an organisation (`is implemented by the on-call team`), or an impersonal frame (`it was found that`). A passive with a thing as the actor (`is suppressed by the feedback loop`, `can be verified by inspection`) is ordinary scientific writing and is not flagged
- **R14** sentences over 40 words
- **R15** paragraphs over 150 words or 8 sentences, outside an `abstract` environment
- **R18** vague association (`in connection with`)
- **R19** one-line closer that restates the point
- **R20** participial tail that asserts significance (`, highlighting the importance`)
- **R21** title-case heading
- **R01R** words that are AI tells in a blog post and routine technical vocabulary in a paper (`robust`, `crucial`, `significant`, `novel`). Flagged with a note, never replaced, so `unpaired robustness checks` survives.

Complex passive voice, sentence reordering and any sentence whose claim you
might be changing are out of scope for a rule engine. They are flagged for you
to rewrite, never rewritten.

## Reviewing changes one at a time

`-i` asks about every fix before it is applied:

```
$ python3 -m deflate paper.tex -i --write out.tex

  change 1: line 12  R01 inflated word
  - delve into
  + look at
  apply? [y]es / [n]o / [a]ll / [q]uit:
```

`y` applies, `n` keeps the sentence as written, `a` accepts everything left,
`q` stops asking. A declined change is not applied, but it still appears in the
report as a flag, so nothing silently disappears. The verifier runs on the
patched text afterwards exactly as it does without `-i`, and a failure still
refuses the write.

## Markdown and plain text

The same rules run on Markdown and on plain text; the file extension decides
(`.tex` LaTeX, `.md`/`.markdown` Markdown, anything else plain text) and
`--input-format latex|markdown|text` overrides it.

```bash
python3 -m deflate notes.md --write notes.out.md
```

In Markdown, these are locked and never edited: YAML front matter, fenced code
blocks, inline code spans, the URL half of a link, images, raw HTML tags and
autolinks. Headings get the short-form rules only. The verifier re-reads the
output with the same segmenter, so a change that breaks a fence or a link fails
the same way a broken math span does.

## Report formats

The terminal report is the default. `--format md` prints the same findings as
Markdown (a summary table, then one section per rule), which is what you want in
a pull request comment or a review note; `--format html` writes one standalone
HTML file with no scripts and no external assets, which is what you want to send
to a co-author. `--report FILE` saves whichever format you chose instead of only
printing it. `--json` stays available for pipelines.

## Project config

Drop a `.deflate.json` next to the paper, or pass `--config FILE`, and the run
picks it up. The full example is
[`docs/deflate.config.example.json`](docs/deflate.config.example.json):

```json
{
  "deflate": {"ignore": ["R14"], "min_severity": "info"},
  "rules": {
    "R15": {"enabled": false},
    "R13": {"severity": "warn"}
  },
  "whitelist": {"terms": ["leverage", "novel", "robust", "key factor"]}
}
```

- `deflate.ignore` switches rules off entirely; `rules.<ID>.enabled = false`
  does the same per rule.
- `rules.<ID>.severity` raises or lowers one rule for this project, and the new
  severity drives both the report and `--fail-on`.
- `whitelist.terms` is matched against the exact text a rule matched, so a
  whitelisted term is never replaced and never flagged. That is how you keep a
  word that is ordinary vocabulary in your field.

An unreadable or malformed config stops the run with exit code 3 rather than
being ignored.

## The verifier

Every run is checked before anything is written. If any check fails, the tool
refuses to write output and exits non-zero.

1. **numbers**: every numeric token in the file, same multiset
2. **citations**: every `\cite` / `\ref` / `\eqref` / `\label` key, same multiset
3. **math**: every math span, same content
4. **locked regions**: byte-identical outside prose, same span structure
5. **sentences**: the count may only grow by the number of splits a fix performed
6. **words**: total prose word count stays within 15% of the original

## Usage

```bash
python3 -m deflate paper.tex                    # report only
python3 -m deflate paper.tex --diff             # report plus unified diff
python3 -m deflate paper.tex --write out.tex    # patch, verify, write
python3 -m deflate paper.tex -i --write out.tex # review each change, then write
python3 -m deflate paper.tex --json             # machine-readable report
python3 -m deflate paper.tex --format md        # Markdown report
python3 -m deflate paper.tex --format html --report report.html
python3 -m deflate paper.tex --only R01,R02     # run a subset
python3 -m deflate paper.tex --ignore R13,R15   # skip rules
python3 -m deflate paper.tex --fail-on error    # exit 1 if any error-level hit
python3 -m deflate --list-rules                 # the rule table
```

## Exit codes

| code | meaning |
|------|---------|
| 0 | ran, nothing at or above `--fail-on` |
| 1 | ran, violations at or above `--fail-on` |
| 2 | verifier failed, output refused |
| 3 | input or usage error |

## Tests

```bash
python3 -m unittest discover -s tests -t .
```

The CI workflow example in [`.github/workflows/deflate.yml`](.github/workflows/deflate.yml)
installs the package, runs the tests, writes a Markdown report for the sample as
a build artifact, and runs the tool on `examples/patched.tex` with
`--fail-on error` so a regression in the fixer or the verifier fails the build.

51 tests: segmentation, per-rule detection, fixer output, verifier failures,
sentence splitting, CLI behaviour, idempotency, and a clean-prose fixture that
must report nothing.

Fixtures under `tests/fixtures/`:

- `dirty.tex` trips every rule, and carries tells inside locked regions to prove
  they are never touched
- `clean.tex` is ordinary technical prose and must produce zero violations
- `locked.tex` has tells only inside locked regions and must produce zero

## False positives

The rules were checked against published academic prose, not only against this
repo's fixtures: 31 abstracts and introductions from 12 arXiv fields, 6,940
words, run report-only. That audit cut the flag rate from 8.79 to 4.61 hits per
1,000 words by narrowing four rules, and it is written up in
[`docs/false-positive-audit.md`](docs/false-positive-audit.md), with the numbers
before and after and the reason for each change.

## Scope and honesty

- This is a style tool. It removes patterns that make prose read like machine
  output. It does not claim any text will pass an AI detector, and detector
  scores are not evidence of authorship either way.
- The verifier guards the things a rule engine can break: numbers, citations,
  math, locked regions, sentence count. It cannot prove meaning is unchanged.
  Read the diff.
- A single flagged word is not proof of anything. Clusters are the signal, which
  is why the report groups by rule and shows counts.

## Credits

The pattern catalogue is adapted from
[blader/humanizer](https://github.com/blader/humanizer) (MIT), which is built on
Wikipedia's [Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing).
[brandonwise/humanizer](https://github.com/brandonwise/humanizer) and
[haidrrrry/humanize-ai-writing](https://github.com/haidrrrry/humanize-ai-writing)
were used as additional checklists.

The rule set is adapted, not copied: the prose-writing patterns that only make
sense in blog or chat text were dropped, the LaTeX-specific protections were
added, and each rule was classified as mechanically fixable or flag-only. Where
the public lists disagree with each other, this tool picks the conservative
reading and flags instead of editing.

## License

MIT. See `LICENSE`.
