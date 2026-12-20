# Judge Trust Gate - Reliability Report

**Verdict: PASS**

- Schema: labels (pass/fail labels).
- Records: 40 (judged: 40, missing verdicts: 0).
- Judge model(s): fixture-judge-clean.
- Thresholds: kappa >= 0.60; agreement >= 0.80; missing verdicts allowed: no.
- Input file: examples/clean.jsonl.

## Gates

| Check | Status | Observed | Rule | Detail |
|---|---|---|---|---|
| Kappa (cohen_unweighted) | PASS | 0.800 | >= | kappa 0.800 >= 0.600 |
| Agreement rate | PASS | 0.900 | >= | agreement 0.900 >= 0.800 |
| No missing verdicts | PASS | 0 missing | == 0 (or explicitly allowed) | no missing or errored judge verdicts |
| Position-bias probe | PASS | \|delta\| = 0.000, p = 1.0000 | < 0.10 and p >= 0.05, or not significant | pass-rate difference 0.000 is below the 0.100 threshold |
| Verbosity-bias probe (correlation) | PASS | \|r\| = 0.000 | \|r\| < 0.30 with n >= 10 | \|r\|=0.000 is below 0.300 with n=40 |
| Repeat-consistency probe | PASS | consistency = 0.950 | consistency >= 0.80 with >= 5 comparable items | repeat consistency 0.950 meets 0.800 across 20 items |

## Agreement and chance-corrected reliability

- Records: 40 total; 40 with a present judge verdict; 0 missing/errored.
- Agreement rate (exact match): 90.0% (36/40).
- Wilson 95% CI for the agreement rate: [76.9%, 96.0%]. This interval is for the agreement proportion, not for kappa.
- Primary kappa: unweighted Cohen's kappa on pass/fail labels = 0.800.
- Quadratic weighted kappa: n/a (the labels schema is nominal; QWK applies to the ordinal scores schema).

## Missing-verdict guard

- Missing/errored judge verdicts: 0 of 40 (0.0%).
- Status: OK - every record carries a usable judge verdict.

## Bias probes

### Position bias

- Status: not flagged.
- Method: compare pass rates between presentation-order groups (AB vs BA); two-sided pooled two-proportion z-test reported as a descriptive p-value.
- Order AB: 10/20 pass (50.0%); order BA: 10/20 pass (50.0%); delta (AB - BA) = +0.000; z = 0.000, two-sided p = 1.0000.
- Rule: flagged only when both arms have >= 5 judged records, |delta| >= 0.10 and two-sided p < 0.05.
- Assessment: pass-rate difference 0.000 is below the 0.100 threshold.
- Caveat: this compares different records grouped by order; unless order was randomised or the same items were judged in both orders, group differences can reflect item mix rather than position bias.

### Verbosity bias

- Status: not flagged.
- Method: Pearson correlation between judge verdict (labels coded pass=1, fail=0) and length field.
- Length field used: judge_reason_length (judge_reason_length takes precedence over output_tokens when present).
- Paired records: 40; Pearson r = 0.000; |r| = 0.000.
- Rule: flagged only when n >= 10 and |r| >= 0.30.
- Assessment: |r|=0.000 is below 0.300 with n=40.
- Caveat: correlation is association, not causation. Longer answers can genuinely be better; this probe cannot tell which.

### Repeat consistency

- Status: not flagged.
- Method: share of items whose valid judge_repeats entries are all identical; items with fewer than two valid repeats are not comparable.
- Items carrying judge_repeats: 20; comparable (>= 2 valid repeats): 20; consistent: 19; consistency rate = 0.950.
- Unstable item IDs: clean-012
- Invalid/missing entries inside judge_repeats: 0.
- Rule: flagged only when at least 5 items are comparable and consistency < 0.80.
- Assessment: repeat consistency 0.950 meets 0.800 across 20 items.

## Warnings

- None.

## Verdict

All enforced gates passed on this sample. Insufficient-data probes, if any, are listed as warnings and were not evaluated.

---
Generated offline by evaltrust 1.0.0 (free-lite). Statistical checks on the supplied sample only; they do not prove correctness. See docs/limitations.md.
