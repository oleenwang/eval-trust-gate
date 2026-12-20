"""Input validation, bias probes, missing-verdict guard and gate behaviour."""
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

FREE_ROOT = Path(__file__).resolve().parent.parent
if str(FREE_ROOT) not in sys.path:
    sys.path.insert(0, str(FREE_ROOT))

from evaltrust.core import (  # noqa: E402
    InputError,
    analyze,
    analyze_raw,
    detect_schema,
    load_jsonl,
    normalize_records,
    parse_jsonl_text,
)


def label_item(i, judge="pass", human="pass", **extra):
    rec = {"item_id": "i%03d" % i, "judge_model": "judge-x", "judge": judge, "human": human}
    rec.update(extra)
    return rec


def score_item(i, score, human, **extra):
    rec = {"item_id": "s%03d" % i, "judge_model": "judge-x", "score": score, "human_score": human}
    rec.update(extra)
    return rec


def run(records, **cfg):
    return analyze_raw(records, "auto", cfg or None)


def make_calibrated_labels(n_pairs=10):
    """n_pairs pass-human + n_pairs fail-human; one error in each direction."""
    recs = []
    for i in range(n_pairs):
        recs.append(label_item(i, "pass", "pass"))
    for i in range(n_pairs):
        recs.append(label_item(n_pairs + i, "fail", "fail"))
    recs[0]["judge"] = "fail"       # one false fail
    recs[n_pairs]["judge"] = "pass"  # one false pass
    return recs


class SchemaAndNormalizationTests(unittest.TestCase):
    def test_auto_detects_labels(self):
        raw = [label_item(1), label_item(2, "fail", "fail")]
        self.assertEqual(detect_schema(raw), "labels")

    def test_auto_detects_scores(self):
        raw = [score_item(1, 4, 5), score_item(2, 0.2, 0.1)]
        self.assertEqual(detect_schema(raw), "scores")

    def test_mixed_schema_raises(self):
        raw = [label_item(1), score_item(2, 4, 4)]
        with self.assertRaises(InputError) as ctx:
            detect_schema(raw, "auto")
        self.assertIn("mixed schema", str(ctx.exception))

    def test_explicit_schema_overrides_detection(self):
        self.assertEqual(detect_schema([score_item(1, 3, 3)], "scores"), "scores")
        self.assertEqual(detect_schema([label_item(1)], "labels"), "labels")
        with self.assertRaises(InputError):
            detect_schema([label_item(1)], "bogus")

    def test_explicit_wrong_schema_fails_on_missing_human(self):
        with self.assertRaises(InputError):
            analyze_raw([score_item(1, 3, 3)], "labels")

    def test_undetectable_records_raise(self):
        with self.assertRaises(InputError):
            detect_schema([{"item_id": "x", "foo": 1}], "auto")

    def test_empty_input_raises(self):
        with self.assertRaises(InputError):
            detect_schema([], "auto")
        with self.assertRaises(InputError):
            normalize_records([], "labels")
        with self.assertRaises(InputError):
            analyze([])

    def test_label_aliases_and_numeric_zero_one(self):
        raw = [
            label_item(1, "pass", "PASS"),
            label_item(2, True, 1),
            label_item(3, 0.8, "yes"),
            label_item(4, 0, False),
            label_item(5, "fail", "no"),
            label_item(6, "FAIL", 0.2),
            label_item(7, "0.0", 0),
            label_item(8, "1", "true"),
            label_item(9, "passed", "failed"),  # deliberate disagreement
        ]
        res = run(raw)
        self.assertEqual(res["input"]["schema"], "labels")
        self.assertEqual(res["metrics"]["n_judged"], 9)
        self.assertEqual(res["metrics"]["agree_count"], 8)
        self.assertAlmostEqual(res["metrics"]["agreement_rate"], 8 / 9, places=12)
        self.assertFalse(res["missing_verdicts"]["count"])

    def test_score_mode_accepts_numeric_strings(self):
        raw = [score_item(1, "4", 4.0), score_item(2, 0.5, "0.5"), score_item(3, 2, 2)]
        res = run(raw)
        self.assertEqual(res["input"]["schema"], "scores")
        n = normalize_records(raw, "scores")
        self.assertEqual([r.judge for r in n], [4.0, 0.5, 2.0])
        self.assertEqual(res["metrics"]["agreement_rate"], 1.0)
        self.assertEqual(res["metrics"]["quadratic_weighted_kappa"], 1.0)

    def test_lowercase_order_is_normalised(self):
        raw = [label_item(1, order="ab"), label_item(2, order=" ba "), label_item(3, order=None)]
        records = normalize_records(raw, "labels")
        self.assertEqual([r.order for r in records], ["AB", "BA", None])

    def test_invalid_order_raises(self):
        with self.assertRaises(InputError) as ctx:
            normalize_records([label_item(1, order="AA")], "labels")
        self.assertIn("order", str(ctx.exception))

    def test_unknown_extra_fields_are_ignored(self):
        rec = label_item(1, extra_field={"anything": [1, 2, 3]}, category="grounded")
        res = run([rec, label_item(2, "fail", "fail")])
        self.assertEqual(res["verdict"], "PASS")

    def test_missing_item_id_and_empty_item_id_raise(self):
        raw = [{"judge": "pass", "human": "pass"}]
        with self.assertRaises(InputError):
            normalize_records(raw, "labels")
        with self.assertRaises(InputError):
            normalize_records([label_item(1, item_id="   ")], "labels")
        with self.assertRaises(InputError):
            normalize_records([label_item(1, item_id=True)], "labels")
        # numeric ids are accepted and coerced to strings
        recs = normalize_records([{"item_id": 7, "judge": "pass", "human": "pass"}], "labels")
        self.assertEqual(recs[0].item_id, "7")

    def test_duplicate_item_id_same_model_raises(self):
        raw = [label_item(1), label_item(2), dict(label_item(1, "fail", "pass"))]
        raw[2]["item_id"] = raw[0]["item_id"]
        with self.assertRaises(InputError) as ctx:
            normalize_records(raw, "labels")
        self.assertIn("duplicate item_id", str(ctx.exception))

    def test_same_item_id_for_different_models_is_allowed(self):
        raw = [label_item(1, judge_model="judge-a"), label_item(1, judge_model="judge-b")]
        res = run(raw)
        self.assertEqual(res["input"]["records"], 2)
        self.assertEqual(res["input"]["judge_models"], ["judge-a", "judge-b"])
        self.assertTrue(any("multiple judge_model values" in w for w in res["warnings"]))


class HumanAndJudgeValidationTests(unittest.TestCase):
    def test_invalid_human_label_raises(self):
        with self.assertRaises(InputError) as ctx:
            normalize_records([label_item(1, "pass", "maybe")], "labels")
        self.assertIn("human must be pass/fail", str(ctx.exception))

    def test_missing_human_label_raises(self):
        with self.assertRaises(InputError):
            normalize_records([{"item_id": "x", "judge": "pass"}], "labels")

    def test_invalid_human_score_raises(self):
        for bad in (None, "abc", True, float("nan"), float("inf")):
            with self.assertRaises(InputError):
                normalize_records([{"item_id": "x", "score": 3, "human_score": bad}], "scores")
        with self.assertRaises(InputError):
            normalize_records([{"item_id": "x", "score": 3}], "scores")

    def test_unrecognised_judge_label_counts_as_missing_not_input_error(self):
        raw = [
            label_item(1, "pass", "pass"),
            label_item(2, "fail", "fail"),
            label_item(3, "maybe", "pass"),
            label_item(4, 7, "pass"),
            label_item(5, {"verdict": "pass"}, "pass"),
        ]
        res = run(raw)
        self.assertEqual(res["input"]["judged"], 2)
        self.assertEqual(res["missing_verdicts"]["count"], 3)
        reasons = {d["item_id"]: d["reason"] for d in res["missing_verdicts"]["details"]}
        self.assertEqual(reasons["i003"], "invalid_judge_output")
        self.assertEqual(reasons["i004"], "invalid_judge_output")
        self.assertEqual(reasons["i005"], "invalid_judge_output")
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual({g["id"]: g["status"] for g in res["gates"]}["missing_verdicts"], "fail")

    def test_missing_judge_key_null_and_empty_are_missing(self):
        raw = [
            {"item_id": "a", "human": "pass", "judge": None},
            {"item_id": "b", "human": "pass", "judge": ""},
            {"item_id": "c", "human": "pass", "judge": "   "},
            {"item_id": "d", "human": "pass"},
        ]
        res = run(raw)
        self.assertEqual(res["missing_verdicts"]["count"], 4)
        self.assertEqual(res["missing_verdicts"]["item_ids"], ["a", "b", "c", "d"])
        reasons = {d["item_id"]: d["reason"] for d in res["missing_verdicts"]["details"]}
        self.assertEqual(reasons, {"a": "missing_judge", "b": "empty_judge", "c": "empty_judge", "d": "missing_judge"})
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIsNone(res["metrics"]["kappa"])
        self.assertIsNone(res["metrics"]["agreement_rate"])
        self.assertIsNone(res["metrics"]["wilson_95_low"])

    def test_judge_error_marks_verdict_missing_even_with_stale_value(self):
        raw = [
            label_item(1, "pass", "pass", judge_error="upstream timeout"),
            label_item(2, "pass", "pass"),
            label_item(3, "fail", "fail"),
            label_item(4, "pass", "pass", judge_error="   "),  # blank error is ignored
        ]
        res = run(raw)
        self.assertEqual(res["missing_verdicts"]["item_ids"], ["i001"])
        self.assertEqual(res["missing_verdicts"]["details"][0]["reason"], "judge_error")
        self.assertEqual(res["metrics"]["n_judged"], 3)

    def test_score_mode_invalid_judge_values_are_missing(self):
        raw = [
            score_item(1, 4, 4),
            score_item(2, None, 4),
            score_item(3, "", 4),
            score_item(4, "N/A", 4),
            score_item(5, True, 4),
            score_item(6, float("nan"), 4),
            score_item(7, 4, 4, judge_error="timeout"),
        ]
        res = run(raw)
        self.assertEqual(res["input"]["schema"], "scores")
        self.assertEqual(res["missing_verdicts"]["count"], 6)
        reasons = {d["item_id"]: d["reason"] for d in res["missing_verdicts"]["details"]}
        self.assertEqual(reasons["s002"], "missing_judge")
        self.assertEqual(reasons["s003"], "empty_judge")
        self.assertEqual(reasons["s004"], "invalid_judge_output")
        self.assertEqual(reasons["s005"], "invalid_judge_output")
        self.assertEqual(reasons["s006"], "invalid_judge_output")
        self.assertEqual(reasons["s007"], "judge_error")

    def test_missing_verdicts_excluded_from_metrics_and_fail_by_default(self):
        # Build a clean 4-record subset with full agreement instead, so the gate can pass.
        base = [label_item(1, "pass", "pass"), label_item(2, "fail", "fail"),
                label_item(3, "pass", "pass"), label_item(4, "fail", "fail")]
        blocked = run(base + [label_item(5, None, "pass"), label_item(6, "", "fail")])
        self.assertEqual(blocked["metrics"]["n_judged"], 4)
        self.assertEqual(blocked["metrics"]["kappa"], 1.0)
        self.assertEqual(blocked["metrics"]["agreement_rate"], 1.0)
        self.assertEqual(blocked["verdict"], "FAIL")
        g = {x["id"]: x["status"] for x in blocked["gates"]}
        self.assertEqual((g["kappa"], g["agreement"], g["missing_verdicts"]), ("pass", "pass", "fail"))
        allowed = run(base + [label_item(5, None, "pass"), label_item(6, "", "fail")],
                      allow_missing_verdicts=True)
        self.assertEqual(allowed["metrics"]["n_judged"], 4)
        self.assertEqual(allowed["missing_verdicts"]["count"], 2)
        self.assertTrue(allowed["missing_verdicts"]["allowed"])
        self.assertEqual(allowed["missing_verdicts"]["status"], "not_flagged")
        self.assertEqual(allowed["verdict"], "PASS")
        self.assertEqual({x["id"]: x["status"] for x in allowed["gates"]}["missing_verdicts"], "pass")
        self.assertTrue(any("excluded" in w for w in allowed["warnings"]))

    def test_all_missing_fails_closed_even_when_allowed(self):
        raw = [{"item_id": "a", "human": "pass", "judge": None}, {"item_id": "b", "human": "fail"}]
        res = run(raw)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertIsNone(res["metrics"]["kappa"])
        self.assertEqual({g["id"]: g["status"] for g in res["gates"]}["kappa"], "fail")
        allowed = run(raw, allow_missing_verdicts=True)
        self.assertEqual(allowed["verdict"], "FAIL")
        self.assertEqual({g["id"]: g["status"] for g in allowed["gates"]}["missing_verdicts"], "pass")
        self.assertIsNone(allowed["metrics"]["kappa"])

    def test_one_class_ratings_fail_closed(self):
        raw = [label_item(i, "pass", "pass") for i in range(6)]
        res = run(raw)
        self.assertEqual(res["metrics"]["agreement_rate"], 1.0)
        self.assertIsNone(res["metrics"]["kappa"])
        self.assertIn("undefined", res["metrics"]["kappa_undefined_reason"])
        self.assertEqual(res["verdict"], "FAIL")
        g = {x["id"]: x["status"] for x in res["gates"]}
        self.assertEqual((g["kappa"], g["agreement"]), ("fail", "pass"))

    def test_negative_or_non_numeric_length_raises(self):
        for bad in (-1, "long", True, float("inf")):
            with self.assertRaises(InputError):
                normalize_records([label_item(1, judge_reason_length=bad)], "labels")
            with self.assertRaises(InputError):
                normalize_records([label_item(1, output_tokens=bad)], "labels")

    def test_non_list_judge_repeats_raises(self):
        with self.assertRaises(InputError):
            normalize_records([label_item(1, judge_repeats="pass")], "labels")


class PositionProbeTests(unittest.TestCase):
    def test_biased_fixture_shape_is_flagged(self):
        raw = []
        for i in range(20):
            raw.append(label_item(i, "pass" if i < 18 else "fail", "pass" if i % 2 == 0 else "fail", order="AB"))
        for i in range(20):
            raw.append(label_item(100 + i, "pass" if i < 2 else "fail", "pass" if i % 2 == 0 else "fail", order="BA"))
        res = run(raw)
        p = res["probes"]["position_bias"]
        self.assertEqual(p["status"], "flagged")
        self.assertTrue(p["flagged"])
        self.assertEqual((p["n_ab"], p["n_ba"], p["passes_ab"], p["passes_ba"]), (20, 20, 18, 2))
        self.assertAlmostEqual(p["pass_rate_ab"], 0.9, places=12)
        self.assertAlmostEqual(p["pass_rate_ba"], 0.1, places=12)
        self.assertAlmostEqual(p["delta"], 0.8, places=12)
        self.assertAlmostEqual(p["abs_delta"], 0.8, places=12)
        # pooled p = 0.5, se = sqrt(0.25 * (1/20 + 1/20)) = sqrt(0.025), z = 0.8 / se
        self.assertAlmostEqual(p["z"], 0.8 / math.sqrt(0.025), places=9)
        self.assertLess(p["p_value"], 1e-5)
        self.assertEqual(res["verdict"], "FAIL")
        g = {x["id"]: x["status"] for x in res["gates"]}
        self.assertEqual(g["position_bias"], "fail")

    def test_equal_rates_are_not_flagged(self):
        raw = []
        for arm in ("AB", "BA"):
            for i in range(20):
                raw.append(label_item(len(raw), "pass" if i < 10 else "fail", "pass" if i < 10 else "fail", order=arm))
        p = run(raw)["probes"]["position_bias"]
        self.assertEqual(p["status"], "not_flagged")
        self.assertFalse(p["flagged"])
        self.assertEqual(p["delta"], 0.0)
        self.assertEqual(p["p_value"], 1.0)

    def test_effect_above_threshold_but_not_significant_is_not_flagged(self):
        raw = []
        for i in range(20):
            raw.append(label_item(len(raw), "pass" if i < 10 else "fail", "pass" if i < 10 else "fail", order="AB"))
        for i in range(20):
            raw.append(label_item(len(raw), "pass" if i < 8 else "fail", "pass" if i < 8 else "fail", order="BA"))
        p = run(raw)["probes"]["position_bias"]
        self.assertAlmostEqual(p["delta"], 0.1, places=12)
        self.assertGreater(p["p_value"], 0.05)
        self.assertEqual(p["status"], "not_flagged")
        self.assertIn("not statistically significant", p["reason"])

    def test_small_arm_is_insufficient_not_flagged(self):
        raw = []
        for i in range(4):
            raw.append(label_item(len(raw), "pass", "pass", order="AB"))
        for i in range(20):
            raw.append(label_item(len(raw), "pass" if i < 2 else "fail", "pass" if i < 2 else "fail", order="BA"))
        res = run(raw)
        p = res["probes"]["position_bias"]
        self.assertEqual(p["status"], "insufficient_data")
        self.assertEqual(p["n_ab"], 4)
        self.assertFalse(p["flagged"])
        self.assertNotIn("position_bias", [g["id"] for g in res["gates"]])
        self.assertTrue(any("position_bias" in w for w in res["warnings"]))
        self.assertEqual(res["verdict"], "PASS")  # calibration perfect; probe merely not evaluated

    def test_one_arm_missing_is_insufficient(self):
        raw = [label_item(i, "pass", "pass", order="AB") for i in range(10)]
        p = run(raw)["probes"]["position_bias"]
        self.assertEqual(p["status"], "insufficient_data")
        self.assertEqual(p["n_ba"], 0)
        self.assertIsNone(p["pass_rate_ba"])
        self.assertIsNone(p["delta"])

    def test_no_order_field_is_not_applicable(self):
        res = run(make_calibrated_labels())
        p = res["probes"]["position_bias"]
        self.assertEqual(p["status"], "not_applicable")
        self.assertNotIn("position_bias", [g["id"] for g in res["gates"]])

    def test_score_mode_pass_threshold_controls_position_probe(self):
        raw = []
        for i in range(10):
            raw.append(score_item(len(raw), 0.9, 0.9, order="AB"))
        for i in range(10):
            raw.append(score_item(len(raw), 0.1, 0.1, order="BA"))
        strict = run(raw)
        self.assertEqual(strict["metrics"]["kappa"], 1.0)
        p = strict["probes"]["position_bias"]
        self.assertEqual(p["status"], "flagged")
        self.assertEqual((p["passes_ab"], p["passes_ba"]), (10, 0))
        self.assertEqual(strict["verdict"], "FAIL")
        lenient = run(raw, pass_threshold=0.05)
        p2 = lenient["probes"]["position_bias"]
        self.assertEqual((p2["passes_ab"], p2["passes_ba"]), (10, 10))
        self.assertAlmostEqual(p2["delta"], 0.0, places=12)
        self.assertEqual(p2["status"], "not_flagged")


class VerbosityProbeTests(unittest.TestCase):
    def _correlated_score_records(self, n=12, with_tokens=False, with_reason=True, humans=None):
        raw = []
        scores = [1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5, 5][:n]
        for i in range(n):
            extra = {}
            if with_reason:
                extra["judge_reason_length"] = 50 + 25 * i
            if with_tokens:
                extra["output_tokens"] = 20 + 10 * i
            human = humans[i] if humans else ((i * 3) % 5) + 1
            raw.append(score_item(i, scores[i], human, **extra))
        return raw

    def test_positive_correlation_is_flagged(self):
        res = run(self._correlated_score_records())
        v = res["probes"]["verbosity_bias"]
        self.assertEqual(v["status"], "flagged")
        self.assertTrue(v["flagged"])
        self.assertEqual(v["length_field"], "judge_reason_length")
        self.assertEqual(v["n"], 12)
        self.assertGreater(v["pearson_r"], 0.85)
        self.assertGreaterEqual(v["abs_r"], v["threshold"])
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual({g["id"]: g["status"] for g in res["gates"]}["verbosity_bias"], "fail")

    def test_output_tokens_is_used_when_reason_length_absent(self):
        raw = []
        scores = [1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5, 5]
        for i in range(12):
            raw.append(score_item(i, scores[i], ((i * 2) % 5) + 1, output_tokens=30 + 20 * i))
        v = run(raw)["probes"]["verbosity_bias"]
        self.assertEqual(v["length_field"], "output_tokens")
        self.assertEqual(v["status"], "flagged")
        self.assertGreater(v["pearson_r"], 0.8)

    def test_judge_reason_length_takes_precedence_when_both_present(self):
        raw = self._correlated_score_records(with_tokens=True)
        # Make output_tokens vary inconsistently so using it would change the result.
        for i, rec in enumerate(raw):
            rec["output_tokens"] = 100 + (i % 2) * 10
        v = run(raw)["probes"]["verbosity_bias"]
        self.assertEqual(v["length_field"], "judge_reason_length")
        self.assertGreater(v["pearson_r"], 0.85)
        self.assertEqual(v["status"], "flagged")

    def test_below_min_n_is_insufficient_data(self):
        raw = self._correlated_score_records(n=6)
        res = run(raw)
        v = res["probes"]["verbosity_bias"]
        self.assertEqual(v["status"], "insufficient_data")
        self.assertEqual(v["n"], 6)
        self.assertIsNotNone(v["pearson_r"])
        self.assertGreater(v["pearson_r"], 0.8)
        self.assertFalse(v["flagged"])
        self.assertNotIn("verbosity_bias", [g["id"] for g in res["gates"]])
        self.assertTrue(any("verbosity_bias" in w for w in res["warnings"]))

    def test_zero_variance_is_insufficient_data(self):
        raw = [label_item(i, "pass", "pass" if i % 2 == 0 else "fail", judge_reason_length=100 + 10 * i) for i in range(12)]
        v = run(raw)["probes"]["verbosity_bias"]
        self.assertEqual(v["status"], "insufficient_data")
        self.assertIsNone(v["pearson_r"])
        self.assertIn("zero variance", v["reason"])

    def test_no_length_fields_is_not_applicable(self):
        v = run(make_calibrated_labels())["probes"]["verbosity_bias"]
        self.assertEqual(v["status"], "not_applicable")
        self.assertIsNone(v["length_field"])

    def test_length_only_on_records_with_missing_verdict_is_insufficient(self):
        raw = [
            {"item_id": "a", "human": "pass", "judge": None, "judge_reason_length": 100},
            {"item_id": "b", "human": "fail", "judge": None, "output_tokens": 50},
        ]
        v = run(raw)["probes"]["verbosity_bias"]
        self.assertEqual(v["status"], "insufficient_data")
        self.assertEqual(v["n"], 0)

    def test_label_mode_uses_pass_one_fail_zero(self):
        raw = []
        for i in range(12):
            judge = "pass" if i >= 6 else "fail"
            raw.append(label_item(i, judge, "pass" if i % 2 == 0 else "fail", judge_reason_length=100 + 40 * i))
        v = run(raw)["probes"]["verbosity_bias"]
        self.assertEqual(v["status"], "flagged")
        self.assertGreater(v["pearson_r"], 0.8)


class RepeatProbeTests(unittest.TestCase):
    def _repeat_records(self, unstable_indices, n=10):
        raw = []
        for i in range(n):
            judge = "pass" if i % 2 == 0 else "fail"
            other = "fail" if judge == "pass" else "pass"
            repeats = [judge, other if i in unstable_indices else judge, judge]
            raw.append(label_item(i, judge, judge, judge_repeats=repeats))
        return raw

    def test_consistency_at_threshold_is_not_flagged(self):
        # 8/10 = 0.80 exactly meets the default 0.80 threshold (flag only when below)
        res = run(self._repeat_records({2, 5}))
        rp = res["probes"]["repeat_consistency"]
        self.assertEqual((rp["items_with_repeats"], rp["comparable_items"], rp["consistent_items"]), (10, 10, 8))
        self.assertAlmostEqual(rp["consistency_rate"], 0.8, places=12)
        self.assertEqual(rp["status"], "not_flagged")
        self.assertEqual(rp["unstable_item_ids"], ["i002", "i005"])
        self.assertEqual(res["verdict"], "PASS")

    def test_low_consistency_is_flagged(self):
        res = run(self._repeat_records({1, 2, 5}))
        rp = res["probes"]["repeat_consistency"]
        self.assertAlmostEqual(rp["consistency_rate"], 0.7, places=12)
        self.assertAlmostEqual(rp["inconsistency_rate"], 0.3, places=12)
        self.assertAlmostEqual(rp["flip_rate"], 0.3, places=12)
        self.assertEqual(rp["status"], "flagged")
        self.assertTrue(rp["flagged"])
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual({g["id"]: g["status"] for g in res["gates"]}["repeat_consistency"], "fail")

    def test_too_few_comparable_items_is_insufficient(self):
        res = run(self._repeat_records({1}, n=4))
        rp = res["probes"]["repeat_consistency"]
        self.assertEqual(rp["status"], "insufficient_data")
        self.assertEqual(rp["comparable_items"], 4)
        self.assertAlmostEqual(rp["consistency_rate"], 0.75, places=12)
        self.assertNotIn("repeat_consistency", [g["id"] for g in res["gates"]])
        self.assertTrue(any("repeat_consistency" in w for w in res["warnings"]))

    def test_no_repeats_is_not_applicable(self):
        rp = run(make_calibrated_labels())["probes"]["repeat_consistency"]
        self.assertEqual(rp["status"], "not_applicable")

    def test_missing_and_invalid_repeat_entries(self):
        raw = [
            label_item(1, "pass", "pass", judge_repeats=["pass", None, "pass", "error", ""]),
            label_item(2, "fail", "fail", judge_repeats=["fail", None]),  # only one valid -> not comparable
            label_item(3, "fail", "fail", judge_repeats=["fail", "FAIL", "false"]),
        ]
        rp = run(raw)["probes"]["repeat_consistency"]
        self.assertEqual(rp["items_with_repeats"], 3)
        self.assertEqual(rp["comparable_items"], 2)
        self.assertEqual(rp["consistent_items"], 2)
        self.assertEqual(rp["missing_repeat_entries"], 4)  # 3 in record 1 + 1 in record 2
        self.assertEqual(rp["consistency_rate"], 1.0)
        self.assertEqual(rp["status"], "insufficient_data")  # 2 comparable < default min 5

    def test_score_mode_repeats_and_empty_list(self):
        raw = []
        for i in range(6):
            repeats = [2, 2, 2] if i < 3 else [2, 3, 2]
            raw.append(score_item(i, 2, 2, judge_repeats=repeats))
        rp = run(raw)["probes"]["repeat_consistency"]
        self.assertEqual((rp["comparable_items"], rp["consistent_items"]), (6, 3))
        self.assertAlmostEqual(rp["consistency_rate"], 0.5, places=12)
        self.assertEqual(rp["status"], "flagged")
        empty = run([label_item(1, judge_repeats=[])])["probes"]["repeat_consistency"]
        self.assertEqual(empty["status"], "insufficient_data")
        self.assertEqual(empty["comparable_items"], 0)


class GateConfigTests(unittest.TestCase):
    def test_overall_pass_shape_and_gate_ids(self):
        res = run(make_calibrated_labels())
        # N=20, judge pass 10 / human pass 10, agreement 18/20=0.9 -> kappa 0.8
        self.assertEqual(res["verdict"], "PASS")
        self.assertAlmostEqual(res["metrics"]["agreement_rate"], 0.9, places=12)
        self.assertAlmostEqual(res["metrics"]["kappa"], 0.8, places=12)
        self.assertEqual(res["metrics"]["kappa_type"], "cohen_unweighted")
        self.assertIsNone(res["metrics"]["quadratic_weighted_kappa"])
        self.assertEqual(res["schema_version"], "1.0")
        self.assertEqual(res["tool"]["name"], "evaltrust")
        self.assertEqual([g["id"] for g in res["gates"]], ["kappa", "agreement", "missing_verdicts"])
        self.assertTrue(all(g["status"] == "pass" for g in res["gates"]))
        self.assertEqual(res["warnings"], [])

    def test_thresholds_are_inclusive(self):
        res = run(make_calibrated_labels(), threshold_kappa=0.8, min_agreement=0.9)
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(run(make_calibrated_labels(), threshold_kappa=0.8001)["verdict"], "FAIL")
        self.assertEqual(run(make_calibrated_labels(), min_agreement=0.9001)["verdict"], "FAIL")
        self.assertEqual(run(make_calibrated_labels(), threshold_kappa=0.6, min_agreement=0.8)["verdict"], "PASS")

    def test_scores_schema_uses_qwk_as_primary(self):
        raw = [score_item(i, j, h) for i, (j, h) in enumerate([(1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (2, 2), (3, 3), (4, 4)])]
        res = run(raw)
        m = res["metrics"]
        self.assertEqual(m["kappa_type"], "quadratic_weighted")
        self.assertEqual(m["kappa"], 1.0)
        self.assertEqual(m["quadratic_weighted_kappa"], 1.0)
        self.assertEqual(m["cohen_kappa"], 1.0)
        self.assertEqual(res["verdict"], "PASS")

    def test_config_echo_and_custom_probe_thresholds(self):
        raw = self._weak_verbosity_records()
        strict = run(raw)
        # Calibration is perfect here; only the verbosity probe should fail the gate.
        self.assertEqual({g["id"]: g["status"] for g in strict["gates"]},
                         {"kappa": "pass", "agreement": "pass", "missing_verdicts": "pass", "verbosity_bias": "fail"})
        self.assertEqual(strict["verdict"], "FAIL")
        relaxed = run(raw, max_verbosity_corr=0.999)
        self.assertEqual(relaxed["probes"]["verbosity_bias"]["status"], "not_flagged")
        self.assertEqual(relaxed["config"]["max_verbosity_corr"], 0.999)
        self.assertEqual(relaxed["verdict"], "PASS")

    def _weak_verbosity_records(self):
        scores = [1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5, 5]
        return [score_item(i, scores[i], scores[i], judge_reason_length=50 + 25 * i) for i in range(12)]

    def test_result_is_json_serialisable_without_nan(self):
        for raw in (make_calibrated_labels(), [{"item_id": "a", "human": "pass", "judge": None}]):
            text = json.dumps(run(raw), allow_nan=False)
            self.assertNotIn("NaN", text)
            self.assertNotIn("Infinity", text)


class JsonlParsingTests(unittest.TestCase):
    def test_parse_blank_lines_and_bad_json(self):
        recs = parse_jsonl_text('\n{"item_id":"a","judge":"pass","human":"pass"}\n\n')
        self.assertEqual(len(recs), 1)
        with self.assertRaises(InputError) as ctx:
            parse_jsonl_text('{"item_id":"a"}\n{oops}\n')
        self.assertIn("line 2", str(ctx.exception))
        with self.assertRaises(InputError) as ctx2:
            parse_jsonl_text('[1,2,3]\n')
        self.assertIn("JSON object", str(ctx2.exception))
        with self.assertRaises(InputError):
            parse_jsonl_text("")

    def test_load_jsonl_tolerates_bom_and_crlf(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bom.jsonl"
            with open(path, "wb") as fh:
                fh.write(b"\xef\xbb\xbf" + b'{"item_id":"a","judge":"pass","human":"pass"}\r\n\r\n')
            recs = load_jsonl(path)
            self.assertEqual(recs[0]["item_id"], "a")

    def test_load_jsonl_missing_file_raises_input_error(self):
        with self.assertRaises(InputError):
            load_jsonl("definitely-not-a-real-file-xyz.jsonl")


if __name__ == "__main__":
    unittest.main()
