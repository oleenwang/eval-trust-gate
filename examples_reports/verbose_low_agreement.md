# Judge Trust Gate - Reliability Report

**Verdict: FAIL**

Failed gates: Kappa (quadratic_weighted); Agreement rate; Verbosity-bias probe (correlation); Repeat-consistency probe.

- Schema: scores (ordinal numeric scores).
- Records: 36 (judged: 36, missing verdicts: 0).
- Judge model(s): fixture-judge-verbose.
- Thresholds: kappa >= 0.60; agreement >= 0.80; missing verdicts allowed: no.
- Input file: examples/verbose_low_agreement.jsonl.

## Gates

| Check | Status | Observed | Rule | Detail |
|---|---|---|---|---|
| Kappa (quadratic_weighted) | FAIL | -0.083 | >= | kappa -0.083 < 0.600 |
| Agreement rate | FAIL | 0.222 | >= | agreement 0.222 < 0.800 |
| No missing verdicts | PASS | 0 missing | == 0 (or explicitly allowed) | no missing or errored judge verdicts |
| Verbosity-bias probe (correlation) | FAIL | \|r\| = 0.980 | \|r\| < 0.30 with n >= 10 | \|r\|=0.980 is at or above 0.300 with n=36 |
| Repeat-consistency probe | FAIL | consistency = 0.429 | consistency >= 0.80 with >= 5 comparable items | repeat consistency 0.429 is below 0.800 across 14 items |

## Agreement and chance-corrected reliability

- Records: 36 total; 36 with a present judge verdict; 0 missing/errored.
- Agreement rate (exact match): 22.2% (8/36).
- Wilson 95% CI for the agreement rate: [11.7%, 38.1%]. This interval is for the agreement proportion, not for kappa.
- Primary kappa: quadratic weighted kappa on the ordinal scores = -0.083.
- Unweighted Cohen's kappa (secondary; treats each distinct score as a nominal category) = 0.027.
- Agreement above means exact numeric equality of judge and human scores.

## Missing-verdict guard

- Missing/errored judge verdicts: 0 of 36 (0.0%).
- Status: OK - every record carries a usable judge verdict.

## Bias probes

### Position bias

- Status: not applicable.
- Method: compare pass rates between presentation-order groups (AB vs BA); two-sided pooled two-proportion z-test reported as a descriptive p-value.
- Reason: no records carry an 'order' field.

### Verbosity bias

- Status: FLAGGED.
- Method: Pearson correlation between judge verdict (labels coded pass=1, fail=0) and length field.
- Length field used: judge_reason_length (judge_reason_length takes precedence over output_tokens when present).
- Paired records: 36; Pearson r = 0.980; |r| = 0.980.
- Rule: flagged only when n >= 10 and |r| >= 0.30.
- Assessment: |r|=0.980 is at or above 0.300 with n=36.
- Caveat: correlation is association, not causation. Longer answers can genuinely be better; this probe cannot tell which.

### Repeat consistency

- Status: FLAGGED.
- Method: share of items whose valid judge_repeats entries are all identical; items with fewer than two valid repeats are not comparable.
- Items carrying judge_repeats: 14; comparable (>= 2 valid repeats): 14; consistent: 6; consistency rate = 0.429.
- Unstable item IDs: verb-001, verb-002, verb-003, verb-004, verb-005, verb-006, verb-007, verb-008
- Invalid/missing entries inside judge_repeats: 0.
- Rule: flagged only when at least 5 items are comparable and consistency < 0.80.
- Assessment: repeat consistency 0.429 is below 0.800 across 14 items.

## Warnings

- None.

## Verdict

At least one enforced gate failed. A missing verdict is never counted as a pass. Treat this judge or this rubric as not yet trustworthy for gated decisions.

---
Generated offline by evaltrust 1.0.0 (free-lite). Statistical checks on the supplied sample only; they do not prove correctness. See docs/limitations.md.
