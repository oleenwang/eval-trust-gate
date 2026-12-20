"""Fixture determinism and the expected computed numbers for the four examples.

Every expected number here was computed from the synthetic fixture data by the
tool and cross-checked against hand calculation where practical. They are
illustrations on synthetic data, not claims about real judges.
"""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

FREE_ROOT = Path(__file__).resolve().parent.parent
if str(FREE_ROOT) not in sys.path:
    sys.path.insert(0, str(FREE_ROOT))

from evaltrust.core import analyze_raw, load_jsonl, resolve_config  # noqa: E402

EXAMPLES = FREE_ROOT / "examples"
GENERATOR = FREE_ROOT / "tools" / "make_fixtures.py"
FIXTURE_NAMES = ["clean.jsonl", "biased_position.jsonl", "verbose_low_agreement.jsonl", "missing_verdicts.jsonl"]


def load_generator():
    spec = importlib.util.spec_from_file_location("make_fixtures_for_tests", str(GENERATOR))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture_result(name, **cfg):
    raw = load_jsonl(EXAMPLES / name)
    return analyze_raw(raw, "auto", cfg or None)


class FixtureGeneratorTests(unittest.TestCase):
    def test_regeneration_is_byte_identical(self):
        gen = load_generator()
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            gen.generate(Path(td1))
            gen.generate(Path(td2))
            for name in FIXTURE_NAMES:
                committed = (EXAMPLES / name).read_bytes()
                self.assertEqual((Path(td1) / name).read_bytes(), committed, name)
                self.assertEqual((Path(td2) / name).read_bytes(), committed, name)

    def test_expected_fixture_files_and_counts(self):
        self.assertEqual(sorted(p.name for p in EXAMPLES.glob("*.jsonl")), sorted(FIXTURE_NAMES))
        self.assertEqual([len(load_jsonl(EXAMPLES / n)) for n in FIXTURE_NAMES], [40, 40, 36, 36])

    def test_fixtures_are_line_delimited_json_without_trailing_noise(self):
        for name in FIXTURE_NAMES:
            text = (EXAMPLES / name).read_text(encoding="utf-8")
            lines = text.splitlines()
            self.assertEqual(len(lines), sum(1 for line in lines if line.strip()))
            self.assertNotIn("\r", text)
            self.assertTrue(text.endswith("\n"))


class CleanFixtureTests(unittest.TestCase):
    def test_clean_verdict_and_calibration(self):
        res = fixture_result("clean.jsonl")
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["input"]["schema"], "labels")
        self.assertEqual(res["input"]["records"], 40)
        self.assertEqual(res["input"]["judged"], 40)
        m = res["metrics"]
        self.assertAlmostEqual(m["kappa"], 0.8, places=12)
        self.assertEqual(m["kappa_type"], "cohen_unweighted")
        self.assertIsNone(m["quadratic_weighted_kappa"])
        self.assertAlmostEqual(m["agreement_rate"], 0.9, places=12)
        self.assertEqual(m["agree_count"], 36)
        self.assertAlmostEqual(m["wilson_95_low"], 0.7694822477247771, places=12)
        self.assertAlmostEqual(m["wilson_95_high"], 0.9604204713173936, places=12)

    def test_clean_probes_not_flagged(self):
        res = fixture_result("clean.jsonl")
        probes = res["probes"]
        p = probes["position_bias"]
        self.assertEqual((p["n_ab"], p["n_ba"], p["passes_ab"], p["passes_ba"]), (20, 20, 10, 10))
        self.assertAlmostEqual(p["delta"], 0.0, places=12)
        self.assertEqual(p["status"], "not_flagged")
        v = probes["verbosity_bias"]
        self.assertEqual(v["status"], "not_flagged")
        self.assertEqual(v["length_field"], "judge_reason_length")
        self.assertEqual(v["n"], 40)
        self.assertIsNotNone(v["pearson_r"])
        self.assertLess(abs(v["pearson_r"]), 1e-12)
        r = probes["repeat_consistency"]
        self.assertEqual((r["comparable_items"], r["consistent_items"]), (20, 19))
        self.assertAlmostEqual(r["consistency_rate"], 0.95, places=12)
        self.assertEqual(r["unstable_item_ids"], ["clean-012"])
        self.assertEqual(r["status"], "not_flagged")

    def test_clean_all_six_gates_pass(self):
        res = fixture_result("clean.jsonl")
        self.assertEqual([g["id"] for g in res["gates"]],
                         ["kappa", "agreement", "missing_verdicts", "position_bias", "verbosity_bias", "repeat_consistency"])
        self.assertTrue(all(g["status"] == "pass" for g in res["gates"]))
        self.assertEqual(res["warnings"], [])


class BiasedPositionFixtureTests(unittest.TestCase):
    def test_kappa_and_agreement_are_low(self):
        res = fixture_result("biased_position.jsonl")
        self.assertEqual(res["input"]["schema"], "labels")
        self.assertEqual(res["verdict"], "FAIL")
        self.assertAlmostEqual(res["metrics"]["kappa"], 0.0, places=12)
        self.assertAlmostEqual(res["metrics"]["agreement_rate"], 0.5, places=12)
        self.assertEqual(res["metrics"]["agree_count"], 20)
        self.assertAlmostEqual(res["metrics"]["wilson_95_low"], 0.35199526933465386, places=12)

    def test_position_probe_flags(self):
        res = fixture_result("biased_position.jsonl")
        p = res["probes"]["position_bias"]
        self.assertEqual(p["status"], "flagged")
        self.assertTrue(p["flagged"])
        self.assertEqual((p["n_ab"], p["n_ba"], p["passes_ab"], p["passes_ba"]), (20, 20, 18, 2))
        self.assertAlmostEqual(p["pass_rate_ab"], 0.9, places=12)
        self.assertAlmostEqual(p["pass_rate_ba"], 0.1, places=12)
        self.assertAlmostEqual(p["delta"], 0.8, places=12)
        self.assertAlmostEqual(p["z"], 0.8 / (0.25 * 0.1) ** 0.5, places=9)
        self.assertLess(p["p_value"], 1e-5)
        g = {x["id"]: x["status"] for x in res["gates"]}
        self.assertEqual(g["position_bias"], "fail")
        self.assertEqual(g["kappa"], "fail")
        self.assertEqual(g["agreement"], "fail")
        self.assertEqual(g["missing_verdicts"], "pass")
        # The other probes simply have no data in this fixture.
        self.assertEqual(res["probes"]["verbosity_bias"]["status"], "not_applicable")
        self.assertEqual(res["probes"]["repeat_consistency"]["status"], "not_applicable")

    def test_biased_fixture_fails_default_gate_only_via_kappa_agreement_position(self):
        res = fixture_result("biased_position.jsonl")
        failed = [g["id"] for g in res["gates"] if g["status"] == "fail"]
        self.assertEqual(failed, ["kappa", "agreement", "position_bias"])


class VerboseLowAgreementFixtureTests(unittest.TestCase):
    def test_qwk_negative_and_agreement_low(self):
        res = fixture_result("verbose_low_agreement.jsonl")
        self.assertEqual(res["input"]["schema"], "scores")
        self.assertEqual(res["verdict"], "FAIL")
        m = res["metrics"]
        self.assertEqual(m["kappa_type"], "quadratic_weighted")
        self.assertAlmostEqual(m["kappa"], -0.08270676691729317, places=12)
        self.assertAlmostEqual(m["quadratic_weighted_kappa"], -0.08270676691729317, places=12)
        self.assertAlmostEqual(m["cohen_kappa"], 0.027027027027027008, places=9)
        self.assertAlmostEqual(m["agreement_rate"], 2.0 / 9.0, places=12)
        self.assertEqual(m["agree_count"], 8)
        self.assertEqual(m["n_judged"], 36)

    def test_verbosity_and_repeat_probes_flag(self):
        res = fixture_result("verbose_low_agreement.jsonl")
        v = res["probes"]["verbosity_bias"]
        self.assertEqual(v["status"], "flagged")
        self.assertEqual(v["length_field"], "judge_reason_length")
        self.assertEqual(v["n"], 36)
        self.assertGreater(v["pearson_r"], 0.97)
        r = res["probes"]["repeat_consistency"]
        self.assertEqual(r["status"], "flagged")
        self.assertEqual((r["items_with_repeats"], r["comparable_items"], r["consistent_items"]), (14, 14, 6))
        self.assertAlmostEqual(r["consistency_rate"], 6.0 / 14.0, places=12)
        self.assertEqual(len(r["unstable_item_ids"]), 8)
        self.assertEqual(res["probes"]["position_bias"]["status"], "not_applicable")

    def test_failed_gates(self):
        res = fixture_result("verbose_low_agreement.jsonl")
        failed = [g["id"] for g in res["gates"] if g["status"] == "fail"]
        self.assertEqual(failed, ["kappa", "agreement", "verbosity_bias", "repeat_consistency"])


class MissingVerdictFixtureTests(unittest.TestCase):
    def test_calibration_alone_would_pass(self):
        res = fixture_result("missing_verdicts.jsonl")
        m = res["metrics"]
        self.assertEqual(m["n_records"], 36)
        self.assertEqual(m["n_judged"], 32)
        self.assertAlmostEqual(m["kappa"], 0.875, places=12)
        self.assertAlmostEqual(m["agreement_rate"], 0.9375, places=12)
        self.assertEqual(m["agree_count"], 30)
        self.assertEqual(m["wilson_95_low"] is not None, True)

    def test_missing_verdicts_fail_gate_and_are_listed(self):
        res = fixture_result("missing_verdicts.jsonl")
        self.assertEqual(res["verdict"], "FAIL")
        mv = res["missing_verdicts"]
        self.assertEqual(mv["count"], 4)
        self.assertEqual(mv["total"], 36)
        self.assertAlmostEqual(mv["rate"], 4.0 / 36.0, places=12)
        self.assertEqual(mv["item_ids"], ["mv-007", "mv-016", "mv-025", "mv-034"])
        details = {d["item_id"]: d["reason"] for d in mv["details"]}
        self.assertEqual(details, {"mv-007": "missing_judge", "mv-016": "empty_judge",
                                   "mv-025": "missing_judge", "mv-034": "judge_error"})
        g = {x["id"]: x["status"] for x in res["gates"]}
        self.assertEqual((g["kappa"], g["agreement"], g["missing_verdicts"]), ("pass", "pass", "fail"))
        self.assertEqual([g["id"] for g in res["gates"] if g["status"] == "fail"], ["missing_verdicts"])

    def test_allow_missing_verdicts_makes_it_pass_but_still_reports(self):
        res = fixture_result("missing_verdicts.jsonl", allow_missing_verdicts=True)
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["missing_verdicts"]["count"], 4)
        self.assertTrue(res["missing_verdicts"]["allowed"])
        self.assertEqual(res["missing_verdicts"]["item_ids"], ["mv-007", "mv-016", "mv-025", "mv-034"])
        self.assertEqual(res["metrics"]["n_judged"], 32)
        self.assertEqual({x["id"]: x["status"] for x in res["gates"]}["missing_verdicts"], "pass")
        self.assertTrue(any("excluded" in w for w in res["warnings"]))

    def test_metric_gates_do_not_count_missing_as_agreement(self):
        res = fixture_result("missing_verdicts.jsonl")
        # If missing verdicts had been counted as passes they would add 2 pass
        # agreements; the honest count is 30/32 judged, not 32/36.
        self.assertEqual(res["metrics"]["agree_count"], 30)
        self.assertEqual(res["metrics"]["n_judged"], 32)
        self.assertNotEqual(res["metrics"]["agreement_rate"], 32.0 / 36.0)


class ConfigDefaultsTests(unittest.TestCase):
    def test_documented_defaults(self):
        cfg = resolve_config()
        self.assertEqual(cfg["threshold_kappa"], 0.6)
        self.assertEqual(cfg["min_agreement"], 0.8)
        self.assertFalse(cfg["allow_missing_verdicts"])
        self.assertEqual(cfg["pass_threshold"], 0.5)
        self.assertEqual(cfg["max_position_delta"], 0.1)
        self.assertEqual(cfg["min_position_group"], 5)
        self.assertEqual(cfg["max_verbosity_corr"], 0.3)
        self.assertEqual(cfg["min_verbosity_n"], 10)
        self.assertEqual(cfg["min_repeat_consistency"], 0.8)
        self.assertEqual(cfg["min_repeat_items"], 5)


if __name__ == "__main__":
    unittest.main()
