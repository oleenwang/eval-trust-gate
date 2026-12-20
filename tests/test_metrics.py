"""Hand-computed unit tests for kappa, QWK, Wilson CI, correlation and z-test."""
import math
import sys
import unittest
from pathlib import Path

FREE_ROOT = Path(__file__).resolve().parent.parent
if str(FREE_ROOT) not in sys.path:
    sys.path.insert(0, str(FREE_ROOT))

from evaltrust.core import (  # noqa: E402
    Z_95,
    agreement_rate,
    cohen_kappa,
    pearson_correlation,
    quadratic_weighted_kappa,
    two_proportion_z_test,
    wilson_interval,
)


class CohenKappaTests(unittest.TestCase):
    def test_hand_computed_binary(self):
        # Confusion: judge pass 25 = 20 human pass + 5 human fail;
        # judge fail 25 = 10 human pass + 15 human fail.
        # po = (20+15)/50 = 0.7; pe = 0.5*0.6 + 0.5*0.4 = 0.5; kappa = 0.2/0.5 = 0.4
        judge = ["pass"] * 25 + ["fail"] * 25
        human = ["pass"] * 20 + ["fail"] * 5 + ["pass"] * 10 + ["fail"] * 15
        self.assertAlmostEqual(cohen_kappa(judge, human), 0.4, places=12)
        self.assertAlmostEqual(agreement_rate(judge, human), 0.7, places=12)

    def test_perfect_agreement(self):
        self.assertEqual(cohen_kappa(["pass", "fail", "pass", "fail"], ["pass", "fail", "pass", "fail"]), 1.0)
        self.assertEqual(cohen_kappa([1, 2, 3, 2, 1], [1, 2, 3, 2, 1]), 1.0)

    def test_balanced_independent_ratings_give_zero(self):
        judge = ["pass", "pass", "fail", "fail"]
        human = ["pass", "fail", "pass", "fail"]
        self.assertAlmostEqual(cohen_kappa(judge, human), 0.0, places=12)

    def test_systematic_disagreement_gives_minus_one(self):
        self.assertAlmostEqual(cohen_kappa(["pass", "fail"], ["fail", "pass"]), -1.0, places=12)

    def test_multiclass_hand_computed(self):
        # Matrix rows judge / cols human:
        # [[4,1,0],[1,3,0],[0,1,2]]; po = 9/12 = .75
        # pe = (5*5 + 4*5 + 3*2)/144 = 51/144
        # kappa = (0.75 - 51/144) / (1 - 51/144) = 57/93 = 0.6129032258064516
        matrix = [[4, 1, 0], [1, 3, 0], [0, 1, 2]]
        judge, human = [], []
        for i, row in enumerate(matrix):
            for j, count in enumerate(row):
                judge.extend([i] * count)
                human.extend([j] * count)
        self.assertEqual(len(judge), 12)
        self.assertAlmostEqual(cohen_kappa(judge, human), 57 / 93, places=12)

    def test_symmetry_in_raters(self):
        judge = ["a", "b", "a", "c", "b", "a"]
        human = ["a", "b", "b", "c", "b", "a"]
        self.assertAlmostEqual(cohen_kappa(judge, human), cohen_kappa(human, judge), places=12)

    def test_single_shared_class_is_undefined(self):
        self.assertIsNone(cohen_kappa(["pass", "pass"], ["pass", "pass"]))

    def test_both_constant_on_different_classes_is_zero_not_undefined(self):
        # pe = 0, po = 0 -> kappa = 0.0 (defined, not None)
        self.assertEqual(cohen_kappa(["pass", "pass"], ["fail", "fail"]), 0.0)

    def test_empty_is_none(self):
        self.assertIsNone(cohen_kappa([], []))
        self.assertIsNone(agreement_rate([], []))

    def test_length_mismatch_raises(self):
        with self.assertRaises(ValueError):
            cohen_kappa(["pass"], ["pass", "fail"])

    def test_kappa_paradox_high_agreement_low_kappa(self):
        # 88% raw agreement yet kappa is slightly negative: the classic
        # prevalence problem (skewed marginals inflate expected agreement).
        judge = ["pass"] * 93 + ["fail"] * 7
        human = ["pass"] * 88 + ["fail"] * 5 + ["pass"] * 7
        self.assertAlmostEqual(agreement_rate(judge, human), 0.88, places=12)
        self.assertAlmostEqual(cohen_kappa(judge, human), -0.007 / 0.113, places=10)
        self.assertLess(cohen_kappa(judge, human), 0.0)


class QuadraticWeightedKappaTests(unittest.TestCase):
    def test_hand_computed_three_categories(self):
        # Matrix rows judge / cols human: [[6,2,0],[1,7,1],[0,1,2]], N=20
        # Quadratic weights (i-j)^2/(3-1)^2.
        # Sum w*O = .25*(2+1+1+1) + 1*(0+0) = 1.25
        # Row totals [8,9,3], col totals [7,10,3]:
        # Sum w*E = .25*(4.0+3.15+1.35+1.5) + (1.2+1.05) = 4.75
        # kappa = 1 - 1.25/4.75 = 1 - 5/19 = 14/19 = 0.7368421052631579
        matrix = [[6, 2, 0], [1, 7, 1], [0, 1, 2]]
        judge, human = [], []
        for i, row in enumerate(matrix):
            for j, count in enumerate(row):
                judge.extend([i] * count)
                human.extend([j] * count)
        self.assertEqual(len(judge), 20)
        self.assertAlmostEqual(quadratic_weighted_kappa(judge, human), 14 / 19, places=12)

    def test_perfect_agreement_is_one(self):
        self.assertEqual(quadratic_weighted_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]), 1.0)

    def test_binary_qwk_equals_unweighted_kappa(self):
        judge = [0, 0, 0, 1, 1, 1, 1, 1, 0, 1, 0, 0]
        human = [0, 0, 1, 1, 1, 0, 1, 1, 0, 0, 0, 1]
        self.assertAlmostEqual(quadratic_weighted_kappa(judge, human), cohen_kappa(judge, human), places=12)

    def test_single_category_is_undefined(self):
        self.assertIsNone(quadratic_weighted_kappa([3, 3, 3], [3, 3, 3]))

    def test_empty_is_none(self):
        self.assertIsNone(quadratic_weighted_kappa([], []))

    def test_length_mismatch_raises(self):
        with self.assertRaises(ValueError):
            quadratic_weighted_kappa([1, 2], [1])

    def test_unknown_explicit_category_raises(self):
        with self.assertRaises(ValueError):
            quadratic_weighted_kappa([1, 2], [1, 2], categories=[1])

    def test_ordinal_linear_shift_has_positive_kappa(self):
        # judge is always one level above human on a 5-level scale
        judge = [2, 3, 4, 5, 2, 3, 4, 5, 3, 4]
        human = [1, 2, 3, 4, 1, 2, 3, 4, 2, 3]
        # Weighted kappa stays positive for a consistent ordinal shift.
        self.assertGreater(quadratic_weighted_kappa(judge, human), 0.0)


class WilsonTests(unittest.TestCase):
    def test_known_value_5_of_10(self):
        low, high = wilson_interval(5, 10)
        self.assertAlmostEqual(low, 0.23659309051256405, places=12)
        self.assertAlmostEqual(high, 0.763406909487436, places=12)

    def test_zero_successes(self):
        low, high = wilson_interval(0, 10)
        self.assertAlmostEqual(low, 0.0, places=12)
        self.assertAlmostEqual(high, 0.27753279986288915, places=12)

    def test_all_successes(self):
        low, high = wilson_interval(10, 10)
        self.assertAlmostEqual(low, 0.7224672001371109, places=12)
        self.assertAlmostEqual(high, 1.0, places=12)

    def test_36_of_40_clean_fixture(self):
        low, high = wilson_interval(36, 40)
        self.assertAlmostEqual(low, 0.7694822477247771, places=12)
        self.assertAlmostEqual(high, 0.9604204713173936, places=12)

    def test_zero_n_is_none(self):
        self.assertIsNone(wilson_interval(0, 0))

    def test_invalid_counts_raise(self):
        with self.assertRaises(ValueError):
            wilson_interval(-1, 10)
        with self.assertRaises(ValueError):
            wilson_interval(11, 10)
        with self.assertRaises(ValueError):
            wilson_interval(0, -1)

    def test_interval_contains_proportion_and_is_bounded(self):
        for n in (1, 5, 20, 100):
            for k in range(0, n + 1, max(1, n // 7)):
                low, high = wilson_interval(k, n)
                self.assertGreaterEqual(low, 0.0)
                self.assertLessEqual(high, 1.0)
                self.assertLessEqual(low, k / n)
                self.assertGreaterEqual(high, k / n)
                self.assertLess(low, high) if 0 < k < n else self.assertLessEqual(low, high)

    def test_99_percent_interval_is_wider_than_95(self):
        low95, high95 = wilson_interval(18, 40)
        low99, high99 = wilson_interval(18, 40, z=2.5758293035489004)
        self.assertGreater(high99 - low99, high95 - low95)

    def test_standard_normal_quantile(self):
        self.assertAlmostEqual(Z_95, 1.959963984540054, places=12)


class CorrelationAndZTest(unittest.TestCase):
    def test_pearson_exact_values(self):
        self.assertAlmostEqual(pearson_correlation([1, 2, 3], [2, 4, 6]), 1.0, places=12)
        self.assertAlmostEqual(pearson_correlation([1, 2, 3], [6, 4, 2]), -1.0, places=12)
        # cov = 1, var_x = 2, var_y = 2 -> r = 0.5
        self.assertAlmostEqual(pearson_correlation([1, 2, 3], [1, 3, 2]), 0.5, places=12)
        self.assertAlmostEqual(pearson_correlation([1, 2, 3, 4], [4, 3, 2, 1]), -1.0, places=12)

    def test_pearson_zero_covariance(self):
        # mean x = mean y = 2.5; cov = (-1.5)(-0.5) + (-0.5)(1.5) + (0.5)(-1.5) + (1.5)(0.5) = 0
        self.assertAlmostEqual(pearson_correlation([1, 2, 3, 4], [2, 4, 1, 3]), 0.0, places=12)

    def test_pearson_zero_variance_is_none(self):
        self.assertIsNone(pearson_correlation([1, 1, 1], [1, 2, 3]))
        self.assertIsNone(pearson_correlation([1, 2, 3], [5, 5, 5]))

    def test_pearson_too_short_is_none(self):
        self.assertIsNone(pearson_correlation([], []))
        self.assertIsNone(pearson_correlation([1], [2]))

    def test_pearson_length_mismatch_raises(self):
        with self.assertRaises(ValueError):
            pearson_correlation([1, 2], [1, 2, 3])

    def test_two_proportion_z_known_value(self):
        res = two_proportion_z_test(9, 10, 1, 10)
        self.assertAlmostEqual(res["z"], 3.577708763999664, places=9)
        self.assertAlmostEqual(res["p_value"], 0.0003466193511347804, places=12)
        self.assertAlmostEqual(res["difference"], 0.8, places=12)

    def test_two_proportion_equal_rates_p_is_one(self):
        res = two_proportion_z_test(5, 10, 10, 20)
        self.assertEqual(res["z"], 0.0)
        self.assertEqual(res["p_value"], 1.0)

    def test_two_proportion_all_zero_or_all_one_p_is_one(self):
        self.assertEqual(two_proportion_z_test(0, 10, 0, 20)["p_value"], 1.0)
        self.assertEqual(two_proportion_z_test(10, 10, 20, 20)["p_value"], 1.0)

    def test_two_proportion_invalid_inputs(self):
        self.assertIsNone(two_proportion_z_test(0, 0, 1, 10))
        self.assertIsNone(two_proportion_z_test(1, 10, 0, 0))
        with self.assertRaises(ValueError):
            two_proportion_z_test(11, 10, 1, 10)

    def test_two_proportion_symmetry(self):
        a = two_proportion_z_test(18, 20, 2, 20)
        b = two_proportion_z_test(2, 20, 18, 20)
        self.assertAlmostEqual(a["p_value"], b["p_value"], places=15)
        self.assertAlmostEqual(a["z"], -b["z"], places=12)


if __name__ == "__main__":
    unittest.main()
