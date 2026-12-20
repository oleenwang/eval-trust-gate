"""End-to-end CLI tests: exit codes, markdown, JSON shape and --out."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FREE_ROOT = Path(__file__).resolve().parent.parent
if str(FREE_ROOT) not in sys.path:
    sys.path.insert(0, str(FREE_ROOT))

PYTHON = sys.executable
TOP_KEYS = {"schema_version", "tool", "input", "config", "metrics", "missing_verdicts", "probes", "gates", "warnings", "verdict"}
METRIC_KEYS = {
    "kappa", "kappa_type", "cohen_kappa", "quadratic_weighted_kappa", "kappa_undefined_reason",
    "agreement_rate", "agree_count", "n_judged", "n_records", "n_missing_verdicts",
    "wilson_95_low", "wilson_95_high",
}


def run_cli(*args, cwd=FREE_ROOT, module="evaltrust.cli"):
    return subprocess.run(
        [PYTHON, "-m", module, *args], cwd=str(cwd),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def run_json(*args):
    proc = run_cli(*args, "--json")
    return proc, json.loads(proc.stdout)


class FixtureCliTests(unittest.TestCase):
    def test_clean_markdown_exit0(self):
        proc = run_cli("report", "--input", "examples/clean.jsonl")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = proc.stdout
        self.assertIn("**Verdict: PASS**", out)
        self.assertIn("Primary kappa: unweighted Cohen's kappa on pass/fail labels = 0.800", out)
        self.assertIn("Agreement rate (exact match): 90.0% (36/40)", out)
        self.assertIn("Wilson 95% CI for the agreement rate: [76.9%, 96.0%]", out)
        for heading in ("## Gates", "## Agreement and chance-corrected reliability", "## Missing-verdict guard",
                        "## Bias probes", "### Position bias", "### Verbosity bias", "### Repeat consistency",
                        "## Warnings", "## Verdict"):
            self.assertIn(heading, out)
        out.encode("ascii")  # the markdown renderer is ASCII-only for portability
        self.assertIn("not flagged", out)

    def test_biased_position_exit1(self):
        proc = run_cli("report", "--input", "examples/biased_position.jsonl")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        out = proc.stdout
        self.assertIn("**Verdict: FAIL**", out)
        self.assertIn("Failed gates:", out)
        self.assertIn("position_bias", out.replace("Position-bias", "position_bias"))
        self.assertIn("Order AB: 18/20 pass (90.0%); order BA: 2/20 pass (10.0%); delta (AB - BA) = +0.800", out)
        self.assertIn("Primary kappa: unweighted Cohen's kappa on pass/fail labels = 0.000", out)

    def test_verbose_low_agreement_exit1(self):
        proc = run_cli("report", "--input", "examples/verbose_low_agreement.jsonl")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        out = proc.stdout
        self.assertIn("**Verdict: FAIL**", out)
        self.assertIn("Primary kappa: quadratic weighted kappa on the ordinal scores = -0.083", out)
        self.assertIn("Agreement rate (exact match): 22.2% (8/36)", out)
        self.assertIn("|r| = 0.980", out)
        self.assertIn("Length field used: judge_reason_length", out)
        self.assertIn("consistency rate = 0.429", out)

    def test_missing_verdicts_exit1_then_exit0_when_explicitly_allowed(self):
        proc = run_cli("report", "--input", "examples/missing_verdicts.jsonl")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("**Verdict: FAIL**", proc.stdout)
        self.assertIn("Missing/errored judge verdicts: 4 of 36 (11.1%)", proc.stdout)
        self.assertIn("mv-007 (missing_judge)", proc.stdout)
        self.assertIn("mv-034 (judge_error)", proc.stdout)
        self.assertIn("Primary kappa: unweighted Cohen's kappa on pass/fail labels = 0.875", proc.stdout)
        allowed = run_cli("report", "--input", "examples/missing_verdicts.jsonl", "--allow-missing-verdicts")
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertIn("**Verdict: PASS**", allowed.stdout)
        self.assertIn("EXPLICITLY ALLOWED", allowed.stdout)
        self.assertIn("mv-007 (missing_judge)", allowed.stdout)

    def test_balanced_order_does_not_flag_clean(self):
        proc, data = run_json("report", "--input", "examples/clean.jsonl")
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(data["probes"]["position_bias"]["status"], "not_flagged")
        self.assertEqual(data["probes"]["verbosity_bias"]["status"], "not_flagged")
        self.assertEqual(data["probes"]["repeat_consistency"]["status"], "not_flagged")
        self.assertEqual(data["verdict"], "PASS")


class JsonShapeTests(unittest.TestCase):
    def test_clean_json_shape(self):
        proc, data = run_json("report", "--input", "examples/clean.jsonl")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(set(data.keys()), TOP_KEYS)
        self.assertEqual(data["schema_version"], "1.0")
        self.assertEqual(data["tool"], {"name": "evaltrust", "version": "1.0.0", "edition": "free-lite"})
        self.assertEqual(data["input"], {
            "path": "examples/clean.jsonl", "schema": "labels", "records": 40, "judged": 40,
            "missing_verdicts": 0, "judge_models": ["fixture-judge-clean"],
        })
        self.assertEqual(set(data["metrics"].keys()), METRIC_KEYS)
        self.assertAlmostEqual(data["metrics"]["kappa"], 0.8, places=12)
        self.assertEqual(data["metrics"]["kappa_type"], "cohen_unweighted")
        self.assertIsNone(data["metrics"]["quadratic_weighted_kappa"])
        self.assertIsNone(data["metrics"]["kappa_undefined_reason"])
        self.assertAlmostEqual(data["metrics"]["wilson_95_low"], 0.7694822477247771, places=12)
        self.assertEqual(data["missing_verdicts"]["count"], 0)
        self.assertEqual(data["missing_verdicts"]["item_ids"], [])
        self.assertEqual(data["missing_verdicts"]["details"], [])
        self.assertEqual(set(data["probes"].keys()), {"position_bias", "verbosity_bias", "repeat_consistency"})
        self.assertEqual(data["config"]["threshold_kappa"], 0.6)
        self.assertEqual(data["config"]["min_agreement"], 0.8)
        self.assertFalse(data["config"]["allow_missing_verdicts"])
        self.assertEqual(data["verdict"], "PASS")
        self.assertEqual(data["warnings"], [])
        self.assertEqual(len(data["gates"]), 6)
        for gate in data["gates"]:
            self.assertEqual(set(gate.keys()), {"id", "label", "kind", "status", "value", "threshold", "op", "comparator", "detail"})
            self.assertEqual(gate["status"], "pass")
        self.assertEqual(data["probes"]["repeat_consistency"]["unstable_item_ids"], ["clean-012"])

    def test_biased_json_reflects_failures(self):
        proc, data = run_json("report", "--input", "examples/biased_position.jsonl")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(data["verdict"], "FAIL")
        self.assertEqual(data["probes"]["position_bias"]["status"], "flagged")
        self.assertTrue(data["probes"]["position_bias"]["flagged"])
        failed = {g["id"] for g in data["gates"] if g["status"] == "fail"}
        self.assertEqual(failed, {"kappa", "agreement", "position_bias"})
        self.assertEqual(data["probes"]["verbosity_bias"]["status"], "not_applicable")
        self.assertEqual([g["id"] for g in data["gates"]].count("verbosity_bias"), 0)

    def test_scores_json_has_qwk_and_wilson(self):
        proc, data = run_json("report", "--input", "examples/verbose_low_agreement.jsonl")
        self.assertEqual(proc.returncode, 1)
        m = data["metrics"]
        self.assertEqual(data["input"]["schema"], "scores")
        self.assertEqual(m["kappa_type"], "quadratic_weighted")
        self.assertAlmostEqual(m["quadratic_weighted_kappa"], m["kappa"], places=12)
        self.assertLess(m["kappa"], 0.0)
        self.assertAlmostEqual(m["wilson_95_low"], 0.11716331975796465, places=12)
        self.assertAlmostEqual(m["wilson_95_high"], 0.38084702946118176, places=12)
        self.assertEqual(data["missing_verdicts"]["count"], 0)

    def test_missing_json_lists_reasons_and_ids(self):
        proc, data = run_json("report", "--input", "examples/missing_verdicts.jsonl")
        self.assertEqual(proc.returncode, 1)
        mv = data["missing_verdicts"]
        self.assertEqual(mv["count"], 4)
        self.assertEqual(mv["item_ids"], ["mv-007", "mv-016", "mv-025", "mv-034"])
        self.assertEqual([d["reason"] for d in mv["details"]],
                         ["missing_judge", "empty_judge", "missing_judge", "judge_error"])
        self.assertFalse(mv["allowed"])
        self.assertEqual(data["metrics"]["n_judged"], 32)
        self.assertEqual(data["verdict"], "FAIL")

    def test_json_never_contains_nan_or_infinity_tokens(self):
        for name in ("clean", "biased_position", "verbose_low_agreement", "missing_verdicts"):
            proc, _ = run_json("report", "--input", "examples/%s.jsonl" % name)
            for token in ("NaN", "Infinity", "-Infinity"):
                self.assertNotIn(token, proc.stdout, name)


class OutputFileTests(unittest.TestCase):
    def test_out_markdown_matches_stdout(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "nested" / "report.md"
            proc = run_cli("report", "--input", "examples/clean.jsonl", "--out", str(out))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(out.exists())
            self.assertEqual(out.read_text(encoding="utf-8"), proc.stdout)

    def test_out_json_matches_stdout_and_parses(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.json"
            proc = run_cli("report", "--input", "examples/verbose_low_agreement.jsonl", "--json", "--out", str(out))
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(out.read_text(encoding="utf-8"), proc.stdout)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8")), json.loads(proc.stdout))
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["verdict"], "FAIL")

    def test_out_unwritable_path_exits_2(self):
        with tempfile.TemporaryDirectory() as td:
            # A directory where a file is expected cannot be opened for writing.
            proc = run_cli("report", "--input", "examples/clean.jsonl", "--out", td)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("input error", proc.stderr)


class ExitCodeAndThresholdTests(unittest.TestCase):
    def test_thresholds_change_exit_code(self):
        self.assertEqual(run_cli("report", "--input", "examples/clean.jsonl", "--threshold-kappa", "0.81").returncode, 1)
        self.assertEqual(run_cli("report", "--input", "examples/clean.jsonl", "--min-agreement", "0.91").returncode, 1)
        self.assertEqual(run_cli("report", "--input", "examples/clean.jsonl", "--threshold-kappa", "0.8", "--min-agreement", "0.9").returncode, 0)

    def test_fail_under_flag_is_accepted_and_enforces(self):
        ok = run_cli("report", "--input", "examples/clean.jsonl", "--fail-under")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        bad = run_cli("report", "--input", "examples/biased_position.jsonl", "--fail-under", "--json")
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(json.loads(bad.stdout)["verdict"], "FAIL")

    def test_schema_flag_explicit(self):
        self.assertEqual(run_cli("report", "--input", "examples/clean.jsonl", "--schema", "labels").returncode, 0)
        self.assertEqual(run_cli("report", "--input", "examples/verbose_low_agreement.jsonl", "--schema", "scores").returncode, 1)
        wrong_labels = run_cli("report", "--input", "examples/verbose_low_agreement.jsonl", "--schema", "labels")
        self.assertEqual(wrong_labels.returncode, 2)
        self.assertIn("human label is missing", wrong_labels.stderr)
        wrong_scores = run_cli("report", "--input", "examples/clean.jsonl", "--schema", "scores")
        self.assertEqual(wrong_scores.returncode, 2)
        self.assertIn("human_score is missing", wrong_scores.stderr)

    def test_invalid_threshold_arguments_exit_2(self):
        for args in (["--threshold-kappa", "5"], ["--min-agreement", "-0.1"], ["--threshold-kappa", "nan"],
                     ["--min-position-group", "0"], ["--schema", "bogus"]):
            proc = run_cli("report", "--input", "examples/clean.jsonl", *args)
            self.assertEqual(proc.returncode, 2, args)

    def test_all_missing_verdicts_fail_closed_via_cli(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "all_missing.jsonl"
            path.write_text(
                '{"item_id":"a","human":"pass","judge":null}\n'
                '{"item_id":"b","human":"fail"}\n', encoding="utf-8")
            proc = run_cli("report", "--input", str(path), "--json")
            self.assertEqual(proc.returncode, 1)
            data = json.loads(proc.stdout)
            self.assertEqual(data["verdict"], "FAIL")
            self.assertIsNone(data["metrics"]["kappa"])
            self.assertIsNone(data["metrics"]["agreement_rate"])
            self.assertIsNone(data["metrics"]["wilson_95_low"])
            gates = {g["id"]: g["status"] for g in data["gates"]}
            self.assertEqual((gates["kappa"], gates["agreement"], gates["missing_verdicts"]), ("fail", "fail", "fail"))
            allowed = run_cli("report", "--input", str(path), "--json", "--allow-missing-verdicts")
            self.assertEqual(allowed.returncode, 1)
            data2 = json.loads(allowed.stdout)
            self.assertEqual(data2["verdict"], "FAIL")
            gates2 = {g["id"]: g["status"] for g in data2["gates"]}
            self.assertEqual((gates2["kappa"], gates2["agreement"], gates2["missing_verdicts"]), ("fail", "fail", "pass"))

    def test_allow_missing_does_not_override_low_calibration(self):
        proc = run_cli("report", "--input", "examples/biased_position.jsonl", "--allow-missing-verdicts")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("**Verdict: FAIL**", proc.stdout)


class BadInputTests(unittest.TestCase):
    def _bad_file(self, td, name, text):
        path = Path(td) / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_bad_jsonl_and_empty_input_exit_2(self):
        with tempfile.TemporaryDirectory() as td:
            cases = {
                "invalid.jsonl": '{"item_id":"a","judge":"pass","human":"pass"}\n{not json}\n',
                "not_object.jsonl": '[1, 2, 3]\n',
                "empty.jsonl": "\n   \n",
                "mixed.jsonl": ('{"item_id":"a","judge":"pass","human":"pass"}\n'
                                '{"item_id":"b","score":3,"human_score":3}\n'),
                "bad_human.jsonl": '{"item_id":"a","judge":"pass","human":"maybe"}\n',
                "no_item_id.jsonl": '{"judge":"pass","human":"pass"}\n',
            }
            for name, text in cases.items():
                path = self._bad_file(td, name, text)
                proc = run_cli("report", "--input", path)
                self.assertEqual(proc.returncode, 2, (name, proc.stdout, proc.stderr))
                self.assertEqual(proc.stdout, "", name)
                self.assertIn("input error", proc.stderr, name)

    def test_invalid_json_reports_line_number(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._bad_file(td, "bad.jsonl", '{"item_id":"a","judge":"pass","human":"pass"}\n{oops}\n')
            proc = run_cli("report", "--input", path)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("line 2", proc.stderr)

    def test_missing_input_file_exit_2(self):
        proc = run_cli("report", "--input", "examples/does-not-exist-xyz.jsonl")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("cannot read input file", proc.stderr)

    def test_missing_subcommand_or_required_argument_exits_2(self):
        self.assertEqual(run_cli().returncode, 2)
        self.assertEqual(run_cli("report").returncode, 2)
        self.assertEqual(run_cli("frobnicate", "--input", "x").returncode, 2)

    def test_module_shorthand_works(self):
        proc = run_cli("report", "--input", "examples/clean.jsonl", "--json", module="evaltrust")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["verdict"], "PASS")


if __name__ == "__main__":
    unittest.main()
