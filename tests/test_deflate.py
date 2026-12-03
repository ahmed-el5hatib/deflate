"""Tests for deflate. Run with: python3 -m unittest discover -s tests -t ."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from deflate import cli, engine, markdown, report, rules, tex, verify  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures")


def fixture(name: str) -> str:
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return fh.read()


class Segmentation(unittest.TestCase):
    def test_spans_tile_the_file(self):
        for name in ("dirty.tex", "clean.tex", "locked.tex"):
            with self.subTest(fixture=name):
                self.assertTrue(tex.tiles_exactly(tex.segment(fixture(name))))

    def test_preamble_is_locked(self):
        doc = tex.segment(fixture("dirty.tex"))
        first = doc.spans[0]
        self.assertEqual(first.kind, "locked")
        self.assertEqual(first.label, "preamble")
        self.assertTrue(doc.text[first.start:first.end].startswith("\\documentclass"))

    def test_bibliography_is_locked(self):
        doc = tex.segment(fixture("dirty.tex"))
        labels = [s.label for s in doc.spans if s.kind == "locked"]
        self.assertIn("thebibliography", labels)

    def test_math_code_table_figure_are_locked(self):
        doc = tex.segment(fixture("dirty.tex"))
        labels = {s.label for s in doc.spans if s.kind == "locked"}
        for env in ("equation", "verbatim", "table", "figure", "math"):
            with self.subTest(env=env):
                self.assertIn(env, labels)

    def test_citation_and_reference_commands_are_locked(self):
        doc = tex.segment(fixture("dirty.tex"))
        labels = {s.label for s in doc.spans if s.kind == "locked"}
        for cmd in ("cite", "eqref", "ref", "label", "code"):
            with self.subTest(cmd=cmd):
                self.assertIn(cmd, labels)

    def test_heading_title_is_editable_prose(self):
        doc = tex.segment(fixture("dirty.tex"))
        headings = [doc.text[s.start:s.end] for s in doc.spans if s.kind == "heading"]
        self.assertIn("Introduction and Motivation Overview", headings)

    def test_unbalanced_math_locks_to_end_without_crashing(self):
        doc = tex.segment("\\begin{document}\ntext $x + y\nmore text\n")
        self.assertTrue(tex.tiles_exactly(doc))


class LockedRegionsAreNeverEdited(unittest.TestCase):
    def test_tells_inside_locked_regions_are_not_reported(self):
        analysis = engine.run(fixture("locked.tex"))
        self.assertEqual([v.as_dict() for v in analysis.violations], [])

    def test_locked_text_is_byte_identical_after_a_run(self):
        text = fixture("dirty.tex")
        analysis = engine.run(text)
        doc_out = tex.segment(analysis.output_text)
        self.assertEqual(analysis.doc.locked_text(), doc_out.locked_text())


class RuleCoverage(unittest.TestCase):
    def test_every_rule_fires_on_the_dirty_fixture(self):
        found = {v.rule_id for v in engine.run(fixture("dirty.tex")).violations}
        for rid in rules.RULES:
            with self.subTest(rule=rid):
                self.assertIn(rid, found)

    def test_every_violation_carries_line_text_rule_and_severity(self):
        for v in engine.run(fixture("dirty.tex")).violations:
            with self.subTest(rule=v.rule_id):
                self.assertGreaterEqual(v.line, 1)
                self.assertTrue(v.text.strip())
                self.assertIn(v.severity, ("error", "warn", "info"))
                self.assertIn(v.rule_id, rules.RULES)

    def test_line_numbers_point_at_the_offending_line(self):
        text = fixture("dirty.tex")
        lines = text.splitlines()
        analysis = engine.run(text)
        for v in analysis.violations:
            with self.subTest(rule=v.rule_id, line=v.line):
                needle = v.text.strip().split("\n")[0][:25]
                self.assertIn(needle, lines[v.line - 1])


class MechanicalFixes(unittest.TestCase):
    def setUp(self):
        self.text = fixture("dirty.tex")
        self.analysis = engine.run(self.text)

    def test_fixes_are_applied_and_verified(self):
        rep = verify.verify(self.analysis.doc, self.analysis.output_text,
                            self.analysis.splits, self.analysis.stats_in, self.analysis.stats_out)
        self.assertTrue(rep.ok, [c.detail for c in rep.failures])
        self.assertGreater(len(self.analysis.changes), 20)

    def test_numbers_are_unchanged(self):
        self.assertEqual(verify.numbers(self.text), verify.numbers(self.analysis.output_text))

    def test_citation_keys_are_unchanged(self):
        self.assertEqual(verify.citation_keys(self.text),
                         verify.citation_keys(self.analysis.output_text))

    def test_inflated_word_is_replaced(self):
        self.assertIn("utilize", self.text)
        self.assertNotIn("utilize", self.analysis.output_text)
        self.assertIn("we use a dedicated timer", self.analysis.output_text)

    def test_runup_is_deleted_and_sentence_still_starts_capitalised(self):
        self.assertIn("It is worth noting that log shippers", self.text)
        self.assertIn("Log shippers are crucial", self.analysis.output_text)

    def test_not_only_is_folded(self):
        self.assertIn("which is simple and fast", self.analysis.output_text)

    def test_em_dash_becomes_comma(self):
        self.assertNotIn("\u2014", self.analysis.output_text.split("\\begin{table}")[0])
        self.assertIn("The collector, a small agent, drains the queue", self.analysis.output_text)

    def test_filler_is_replaced(self):
        self.assertNotIn("In order to", self.analysis.output_text)
        self.assertNotIn("Due to the fact that", self.analysis.output_text)

    def test_stacked_hedge_is_collapsed(self):
        self.assertIn("we could reduce the drain rate", self.analysis.output_text)

    def test_copula_is_restored(self):
        self.assertIn("The service is a bridge", self.analysis.output_text)

    def test_chat_residue_sentence_is_removed(self):
        self.assertNotIn("I hope this helps", self.analysis.output_text)

    def test_curly_quotes_become_straight(self):
        self.assertNotIn("\u201c", self.analysis.output_text)
        self.assertIn('"Honestly," the operator said', self.analysis.output_text)

    def test_paragraph_breaks_survive(self):
        self.assertEqual(self.text.count("\n\n"), self.analysis.output_text.count("\n\n"))

    def test_second_pass_changes_nothing(self):
        again = engine.run(self.analysis.output_text)
        self.assertEqual(again.changes, [])
        self.assertEqual([v for v in again.violations if v.fixable], [])


class NoFalsePositives(unittest.TestCase):
    def test_clean_academic_prose_reports_nothing(self):
        analysis = engine.run(fixture("clean.tex"))
        self.assertEqual([v.as_dict() for v in analysis.violations], [])

    def test_clean_prose_is_left_untouched(self):
        text = fixture("clean.tex")
        self.assertEqual(engine.run(text).output_text, text)

    def test_dash_between_digits_is_a_range_not_a_connector(self):
        analysis = engine.run("\\begin{document}\nThe queue held 1,024.5--1,031.2 records.\n\\end{document}")
        self.assertEqual([v for v in analysis.violations if v.rule_id == "R04"], [])

    def test_here_is_inside_a_sentence_is_not_a_runup(self):
        analysis = engine.run("\\begin{document}\nThe prose here is plain and short.\n\\end{document}")
        self.assertEqual([v for v in analysis.violations if v.rule_id == "R02"], [])

    def test_rather_than_is_not_flagged(self):
        analysis = engine.run("\\begin{document}\nThe sender raises an error rather than reuse a sequence number.\n\\end{document}")
        self.assertEqual([v for v in analysis.violations if v.rule_id.startswith("R03")], [])

    def test_robust_is_flagged_but_not_replaced(self):
        analysis = engine.run("\\begin{document}\nWe report unpaired robustness checks.\n\\end{document}")
        self.assertEqual(analysis.changes, [])


class Verifier(unittest.TestCase):
    def setUp(self):
        self.text = fixture("clean.tex")
        self.doc = tex.segment(self.text)
        self.stats = {"words": 100, "sentences": 10, "paragraphs": 5, "locked": {}}

    def _verify(self, out, splits=0, stats_in=None, stats_out=None):
        return verify.verify(self.doc, out, splits,
                             stats_in or self.stats, stats_out or self.stats)

    def test_identical_text_passes(self):
        self.assertTrue(self._verify(self.text).ok)

    def test_changed_number_fails(self):
        bad = self.text.replace("512", "513", 1)
        rep = self._verify(bad)
        self.assertFalse(rep.ok)
        self.assertIn("numbers", [c.name for c in rep.failures])

    def test_dropped_citation_fails(self):
        bad = self.text.replace("\\cite{lindqvist25}", "", 1)
        rep = self._verify(bad)
        self.assertFalse(rep.ok)
        self.assertIn("citations", [c.name for c in rep.failures])

    def test_edited_math_fails(self):
        doc = tex.segment("\\begin{document}\nValue $a+b$ here.\n\\end{document}")
        out = "\\begin{document}\nValue $a+c$ here.\n\\end{document}"
        rep = verify.verify(doc, out, 0, self.stats, self.stats)
        self.assertFalse(rep.ok)
        self.assertIn("math", [c.name for c in rep.failures])

    def test_edited_locked_region_fails(self):
        bad = self.text.replace("\\caption{Measured cost per stage.}",
                                "\\caption{Measured cost per phase.}", 1)
        rep = self._verify(bad)
        self.assertFalse(rep.ok)
        self.assertIn("locked regions", [c.name for c in rep.failures])

    def test_sentence_count_growth_is_allowed_only_with_splits(self):
        grown = self.text.replace("The collector has two stages.",
                                  "The collector has two stages. It is simple.", 1)
        stats_out = dict(self.stats, sentences=11)
        self.assertFalse(self._verify(grown, 0, stats_out=stats_out).ok)
        self.assertTrue(self._verify(grown, 1, stats_out=stats_out).ok)

    def test_word_count_blowout_fails(self):
        stats_out = dict(self.stats, words=40)
        rep = self._verify(self.text, stats_out=stats_out)
        self.assertFalse(rep.ok)
        self.assertIn("words", [c.name for c in rep.failures])

    def test_diff_is_unified_and_mentions_both_files(self):
        rep = self._verify(self.text.replace("The collector has two stages.",
                                             "The collector has 2 stages.", 1))
        self.assertIn("--- ", rep.diff)
        self.assertIn("+++ ", rep.diff)


class SentenceSplitting(unittest.TestCase):
    def test_abbreviations_do_not_split(self):
        text = "We use a timer, e.g. the T2 timer, and Fig. 3 shows it. It works."
        parts = engine.split_sentences(text)
        self.assertEqual(len(parts), 2)

    def test_et_al_does_not_split(self):
        parts = engine.split_sentences("As Okafor et al. report, the queue drains. It is fast.")
        self.assertEqual(len(parts), 2)

    def test_spans_are_contiguous(self):
        text = "One. Two. Three."
        parts = engine.split_sentences(text)
        self.assertEqual(parts[0][0], 0)
        self.assertEqual(parts[-1][1], len(text))
        for a, b in zip(parts, parts[1:]):
            self.assertEqual(a[1], b[0])


class CommandLine(unittest.TestCase):
    def test_json_report_has_the_expected_shape(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main([os.path.join(FIXTURES, "dirty.tex"), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["file"].split(os.sep)[-1], "dirty.tex")
        self.assertGreater(data["summary"]["violations"], 20)
        self.assertTrue(data["verify"]["ok"])
        self.assertTrue(all({"rule", "line", "text", "severity"} <= set(v) for v in data["violations"]))

    def test_write_creates_the_patched_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.tex")
            with redirect_stdout(io.StringIO()):
                code = cli.main([os.path.join(FIXTURES, "dirty.tex"), "--write", out])
            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(out))
            with open(out, encoding="utf-8") as fh:
                self.assertIn("Log shippers", fh.read())

    def test_write_is_refused_when_the_verifier_fails(self):
        analysis = engine.run(fixture("dirty.tex"))
        analysis.output_text = analysis.output_text.replace("12 repetitions", "13 repetitions", 1)
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.tex")
            with mock.patch.object(engine, "analyse", return_value=analysis):
                with redirect_stdout(io.StringIO()):
                    code = cli.main([os.path.join(FIXTURES, "dirty.tex"), "--write", out])
            self.assertEqual(code, 2)
            self.assertFalse(os.path.exists(out))

    def test_fail_on_error_exit_code(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([os.path.join(FIXTURES, "dirty.tex"), "--fail-on", "error"]), 1)
            self.assertEqual(cli.main([os.path.join(FIXTURES, "clean.tex"), "--fail-on", "error"]), 0)

    def test_only_and_ignore_filter_rules(self):
        analysis = engine.run(fixture("dirty.tex"), only={"R01"})
        self.assertEqual({v.rule_id for v in analysis.violations}, {"R01"})
        analysis = engine.run(fixture("dirty.tex"), ignore={"R01"})
        self.assertNotIn("R01", {v.rule_id for v in analysis.violations})

    def test_list_rules_prints_the_table(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(cli.main(["x.tex", "--list-rules"]), 0)
        self.assertIn("R01", buf.getvalue())

    def test_missing_file_returns_usage_error(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["/nonexistent/x.tex"]), 3)

    def test_text_report_groups_by_rule_with_line_numbers(self):
        analysis = engine.run(fixture("dirty.tex"))
        rep = verify.verify(analysis.doc, analysis.output_text, analysis.splits,
                            analysis.stats_in, analysis.stats_out)
        text = report.render(analysis, rep, "dirty.tex")
        self.assertIn("R01 inflated word", text)
        self.assertIn("L", text)
        self.assertIn("VERIFY  PASS", text)


if __name__ == "__main__":
    unittest.main()


class FalsePositiveGuards(unittest.TestCase):
    """Guards added after the open-access audit (docs/false-positive-audit.md)."""

    def hits(self, text: str, rule: str) -> list:
        body = "\\begin{document}\n" + text + "\n\\end{document}"
        return [v for v in engine.run(body).violations if v.rule_id == rule]

    # R12: a triad tell is three evaluative adjectives, not a list of nouns
    def test_r12_flags_evaluative_adjectives(self):
        self.assertEqual(len(self.hits("The pipeline is fast, reliable, and scalable.", "R12")), 1)

    def test_r12_ignores_a_list_of_nouns(self):
        self.assertEqual(self.hits("We report identification, estimation, and inference.", "R12"), [])

    def test_r12_ignores_a_list_of_methods(self):
        self.assertEqual(self.hits("The tools are parsing, indexing, and retrieval.", "R12"), [])

    # R13: a by-phrase only hides an actor when the actor is people
    def test_r13_flags_a_team(self):
        self.assertEqual(len(self.hits("The design is implemented by the on-call team.", "R13")), 1)

    def test_r13_flags_an_organisation(self):
        self.assertEqual(len(self.hits("The design was validated by an external lab.", "R13")), 1)

    def test_r13_ignores_a_technical_passive(self):
        self.assertEqual(self.hits("The output can be verified by inspection.", "R13"), [])

    def test_r13_ignores_a_thing_as_actor(self):
        self.assertEqual(self.hits("The noise is suppressed by the feedback loop.", "R13"), [])

    # R01 / R01R: words that are literal in technical writing are never replaced
    def test_illuminating_is_flagged_not_replaced(self):
        analysis = engine.run("\\begin{document}\nIlluminating the sample changes the phase.\n\\end{document}")
        self.assertEqual([c.rule_id for c in analysis.changes if c.rule_id == "R01"], [])
        self.assertTrue([v for v in analysis.violations if v.rule_id == "R01R"])

    def test_paradigm_is_flagged_not_replaced(self):
        analysis = engine.run("\\begin{document}\nThe paradigm shift is measurable.\n\\end{document}")
        self.assertEqual([c.rule_id for c in analysis.changes if c.rule_id == "R01"], [])
        self.assertTrue([v for v in analysis.violations if v.rule_id == "R01R"])

    def test_leverage_is_still_replaced(self):
        analysis = engine.run("\\begin{document}\nWe leverage the existing harness.\n\\end{document}")
        self.assertIn("leverage", [c.before for c in analysis.changes])

    def test_key_exchange_is_not_flagged(self):
        self.assertEqual(self.hits("The protocol performs a key exchange first.", "R01R"), [])

    def test_key_factor_is_flagged(self):
        self.assertEqual(len(self.hits("Cost is a key factor here.", "R01R")), 1)

    # R10: only a copula swap that keeps a grammatical noun phrase
    def test_serves_as_before_an_article_is_fixed(self):
        analysis = engine.run("\\begin{document}\nThe service serves as a bridge between tiers.\n\\end{document}")
        self.assertTrue([c for c in analysis.changes if c.rule_id == "R10"])

    def test_serve_as_before_a_bare_noun_is_not_fixed(self):
        analysis = engine.run("\\begin{document}\nThese values serve as input to the solver.\n\\end{document}")
        self.assertEqual([c for c in analysis.changes if c.rule_id == "R10"], [])

    # R15: an abstract is one paragraph by convention
    def test_long_abstract_is_not_flagged(self):
        long_abstract = " ".join(["This sentence reports one measured result."] * 9)
        body = "\\begin{document}\n\\begin{abstract}\n" + long_abstract + "\n\\end{abstract}\n\\end{document}"
        self.assertEqual([v for v in engine.run(body).violations if v.rule_id == "R15"], [])

    def test_long_body_paragraph_is_still_flagged(self):
        long_para = " ".join(["This sentence reports one measured result."] * 9)
        body = "\\begin{document}\n" + long_para + "\n\\end{document}"
        self.assertEqual(len([v for v in engine.run(body).violations if v.rule_id == "R15"]), 1)


class Interactive(unittest.TestCase):
    """Per-change accept/reject: only accepted changes reach the output."""

    TEXT = ("\\begin{document}\n"
            "We utilize the tool. We delve into the data. We showcase the result.\n"
            "\\end{document}\n")

    def run_cli(self, answers: str):
        out_dir = tempfile.mkdtemp()
        src = os.path.join(out_dir, "in.tex")
        dst = os.path.join(out_dir, "out.tex")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(self.TEXT)
        buf = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(answers)), redirect_stdout(buf):
            code = cli.main([src, "--interactive", "--write", dst])
        written = ""
        if os.path.exists(dst):
            with open(dst, encoding="utf-8") as fh:
                written = fh.read()
        return code, buf.getvalue(), written

    def test_yes_then_no_applies_only_the_first_change(self):
        code, out, written = self.run_cli("y\nn\nn\n")
        self.assertEqual(code, 0)
        self.assertIn("use", written)
        self.assertIn("delve", written)
        self.assertIn("showcase", written)
        self.assertIn("2 declined", out)

    def test_all_applies_every_change(self):
        code, out, written = self.run_cli("a\n")
        self.assertEqual(code, 0)
        self.assertIn("use", written)
        self.assertIn("look at", written)
        self.assertIn("show", written)
        self.assertIn("0 declined", out)

    def test_quit_leaves_the_file_alone(self):
        code, out, written = self.run_cli("q\n")
        self.assertEqual(code, 0)
        self.assertEqual(written, self.TEXT)
        self.assertIn("0 accepted", out)

    def test_end_of_input_declines_the_rest(self):
        code, out, written = self.run_cli("")
        self.assertEqual(code, 0)
        self.assertEqual(written, self.TEXT)
        self.assertIn("0 accepted", out)

    def test_declined_changes_are_still_reported(self):
        code, out, _ = self.run_cli("n\nn\nn\n")
        self.assertEqual(code, 0)
        self.assertIn("declined; left as written", out)


class ProjectConfig(unittest.TestCase):
    """`.deflate.json`: whitelist, per-rule off, per-rule severity."""

    TEXT = ("\\begin{document}\n"
            "We leverage the scheduler. The design is implemented by the on-call team.\n"
            "\\end{document}\n")

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.src = os.path.join(self.dir, "paper.tex")
        with open(self.src, "w", encoding="utf-8") as fh:
            fh.write(self.TEXT)

    def write_config(self, data: dict) -> str:
        path = os.path.join(self.dir, ".deflate.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        return path

    def run_cli(self, *extra):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main([self.src, *extra])
        return code, buf.getvalue()

    def test_whitelist_suppresses_a_term(self):
        self.write_config({"whitelist": {"terms": ["leverage"]}})
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertNotIn("R01 inflated word", out)

    def test_rule_can_be_switched_off(self):
        self.write_config({"deflate": {"ignore": ["R13"]}})
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertNotIn("R13", out)

    def test_rule_can_be_disabled_by_table(self):
        self.write_config({"rules": {"R13": {"enabled": False}}})
        code, out = self.run_cli()
        self.assertEqual(code, 0)
        self.assertNotIn("R13", out)

    def test_severity_override_shows_and_gates(self):
        self.write_config({"rules": {"R13": {"severity": "error"}}})
        code, out = self.run_cli("--fail-on", "error")
        self.assertEqual(code, 1)
        self.assertIn("R13 passive with hidden actor [error, flag]", out)

    def test_config_is_discovered_next_to_the_input(self):
        self.write_config({"whitelist": {"terms": ["leverage"]}})
        code, out = self.run_cli()
        self.assertIn("config  ", out)
        self.assertIn(".deflate.json", out)

    def test_explicit_config_path(self):
        path = os.path.join(self.dir, "custom.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"whitelist": {"terms": ["leverage"]}}, fh)
        code, out = self.run_cli("--config", path)
        self.assertIn("custom.json", out)

    def test_bad_config_exits_three(self):
        path = os.path.join(self.dir, "bad.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        code, _ = self.run_cli("--config", path)
        self.assertEqual(code, 3)

    def test_bad_severity_is_rejected(self):
        self.write_config({"rules": {"R13": {"severity": "critical"}}})
        code, _ = self.run_cli()
        self.assertEqual(code, 3)


class ReportFormats(unittest.TestCase):
    """Markdown and HTML reports carry the same facts as the text report."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.src = os.path.join(self.dir, "paper.tex")
        with open(self.src, "w", encoding="utf-8") as fh:
            fh.write("\\begin{document}\nWe utilize the tool. The design is fast, reliable, and scalable.\n\\end{document}\n")

    def run_cli(self, *extra):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main([self.src, *extra])
        return code, buf.getvalue()

    def test_markdown_has_table_and_sections(self):
        code, out = self.run_cli("--format", "md")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("# deflate report"))
        self.assertIn("| rule | severity | count | what |", out)
        self.assertIn("| R01 | error |", out)
        self.assertIn("### R01 inflated word (error, fix)", out)
        self.assertIn("**Verifier: PASS**", out)

    def test_html_is_standalone_and_escaped(self):
        code, out = self.run_cli("--format", "html")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("<!doctype html>"))
        self.assertTrue(out.rstrip().endswith("</html>"))
        self.assertIn("<table>", out)
        self.assertNotIn("<script", out)

    def test_report_file_is_written(self):
        path = os.path.join(self.dir, "report.md")
        code, out = self.run_cli("--format", "md", "--report", path)
        self.assertEqual(code, 0)
        self.assertIn("wrote ", out)
        with open(path, encoding="utf-8") as fh:
            self.assertIn("# deflate report", fh.read())


class MarkdownInput(unittest.TestCase):
    """Markdown and plain text: same rules, own locked regions."""

    MD = ("# A heading\n"
          "\n"
          "We utilize a ring buffer, and the queue is drained by the collector.\n"
          "\n"
          "```c\n"
          "// delve into this and utilize that\n"
          "```\n"
          "\n"
          "See the [spec](https://example.com/spec) and the `send_seq` field.\n")

    def cli(self, name: str, text: str, *extra):
        tmp = tempfile.mkdtemp()
        src = os.path.join(tmp, name)
        with open(src, "w", encoding="utf-8") as fh:
            fh.write(text)
        out = os.path.join(tmp, "out" + os.path.splitext(name)[1])
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli.main([src, "--write", out, *extra])
        written = ""
        if os.path.exists(out):
            with open(out, encoding="utf-8") as fh:
                written = fh.read()
        return code, buf.getvalue(), written

    def test_markdown_segments_tile(self):
        doc = markdown.segment(self.MD)
        self.assertTrue(tex.tiles_exactly(doc))
        self.assertTrue(any(s.kind == "heading" for s in doc.spans))

    def test_markdown_code_block_is_locked(self):
        code, out, written = self.cli("note.md", self.MD)
        self.assertEqual(code, 0)
        self.assertIn("// delve into this and utilize that", written)
        self.assertIn("We use a ring buffer", written)

    def test_markdown_link_and_inline_code_are_locked(self):
        code, _, written = self.cli("note.md", self.MD)
        self.assertEqual(code, 0)
        self.assertIn("(https://example.com/spec)", written)
        self.assertIn("`send_seq`", written)

    def test_markdown_verifier_passes(self):
        code, out, _ = self.cli("note.md", self.MD)
        self.assertEqual(code, 0)
        self.assertIn("VERIFY  PASS", out)

    def test_plain_text_is_all_prose(self):
        doc = markdown.segment_plain("Just a line with utilize in it.\n")
        self.assertEqual([s.kind for s in doc.spans], ["prose"])

    def test_txt_input_runs_as_plain_text(self):
        code, out, written = self.cli("note.txt", "We utilize the tool.\n")
        self.assertEqual(code, 0)
        self.assertIn("We use the tool.", written)

    def test_input_format_override(self):
        code, out, _ = self.cli("note.md", self.MD, "--input-format", "text")
        self.assertEqual(code, 0)
        self.assertIn("VERIFY  PASS", out)
