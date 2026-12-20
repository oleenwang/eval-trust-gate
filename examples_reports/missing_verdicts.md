# Judge Trust Gate - Reliability Report

**Verdict: FAIL**

Failed gates: No missing verdicts.

- Schema: labels (pass/fail labels).
- Records: 36 (judged: 32, missing verdicts: 4).
- Judge model(s): fixture-judge-missing.
- Thresholds: kappa >= 0.60; agreement >= 0.80; missing verdicts allowed: no.
- Input file: examples/missing_verdicts.jsonl.

## Gates

| Check | Status | Observed | Rule | Detail |
|---|---|---|---|---|
| Kappa (cohen_unweighted) | PASS | 0.875 | >= | kappa 0.875 >= 0.600 |
| Agreement rate | PASS | 0.938 | >= | agreement 0.938 >= 0.800 |
| No missing verdicts | FAIL | 4 missing | == 0 (or explicitly allowed) | 4 missing/errored verdict(s) found; a missing verdict is not a pass |

## Agreement and chance-corrected reliability

- Records: 36 total; 32 with a present judge verdict; 4 missing/errored.
- Agreement rate (exact match): 93.8% (30/32).
- Wilson 95% CI for the agreement rate: [79.9%, 98.3%]. This interval is for the agreement proportion, not for kappa.
- Primary kappa: unweighted Cohen's kappa on pass/fail labels = 0.875.
- Quadratic weighted kappa: n/a (the labels schema is nominal; QWK applies to the ordinal scores schema).

## Missing-verdict guard

- Missing/errored judge verdicts: 4 of 36 (11.1%).
- Status: FAILED - a missing, empty, errored or unrecognised judge verdict is NOT a pass; the missing-verdict gate fails unless --allow-missing-verdicts is given explicitly.
- Items: mv-007 (missing_judge), mv-016 (empty_judge), mv-025 (missing_judge), mv-034 (judge_error)

## Bias probes

### Position bias

- Status: not applicable.
- Method: compare pass rates between presentation-order groups (AB vs BA); two-sided pooled two-proportion z-test reported as a descriptive p-value.
- Reason: no records carry an 'order' field.

### Verbosity bias

- Status: not applicable.
- Method: Pearson correlation between judge verdict (labels coded pass=1, fail=0) and length field.
- Reason: no judged record carries judge_reason_length or output_tokens.

### Repeat consistency

- Status: not applicable.
- Method: share of items whose valid judge_repeats entries are all identical; items with fewer than two valid repeats are not comparable.
- Reason: no record carries a judge_repeats list.

## Warnings

- None.

## Verdict

At least one enforced gate failed. A missing verdict is never counted as a pass. Treat this judge or this rubric as not yet trustworthy for gated decisions.

---
Generated offline by evaltrust 1.0.0 (free-lite). Statistical checks on the supplied sample only; they do not prove correctness. See docs/limitations.md.
