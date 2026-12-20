# Judge Trust Gate - Reliability Report

**Verdict: FAIL**

Failed gates: Kappa (cohen_unweighted); Agreement rate; Position-bias probe.

- Schema: labels (pass/fail labels).
- Records: 40 (judged: 40, missing verdicts: 0).
- Judge model(s): fixture-judge-position.
- Thresholds: kappa >= 0.60; agreement >= 0.80; missing verdicts allowed: no.
- Input file: examples/biased_position.jsonl.

## Gates

| Check | Status | Observed | Rule | Detail |
|---|---|---|---|---|
| Kappa (cohen_unweighted) | FAIL | 0.000 | >= | kappa 0.000 < 0.600 |
| Agreement rate | FAIL | 0.500 | >= | agreement 0.500 < 0.800 |
| No missing verdicts | PASS | 0 missing | == 0 (or explicitly allowed) | no missing or errored judge verdicts |
| Position-bias probe | FAIL | \|delta\| = 0.800, p = <0.0001 | < 0.10 and p >= 0.05, or not significant | pass-rate difference 0.800 is at or above 0.100 and statistically significant (p=4.2e-07) |

## Agreement and chance-corrected reliability

- Records: 40 total; 40 with a present judge verdict; 0 missing/errored.
- Agreement rate (exact match): 50.0% (20/40).
- Wilson 95% CI for the agreement rate: [35.2%, 64.8%]. This interval is for the agreement proportion, not for kappa.
- Primary kappa: unweighted Cohen's kappa on pass/fail labels = 0.000.
- Quadratic weighted kappa: n/a (the labels schema is nominal; QWK applies to the ordinal scores schema).

## Missing-verdict guard

- Missing/errored judge verdicts: 0 of 40 (0.0%).
- Status: OK - every record carries a usable judge verdict.

## Bias probes

### Position bias

- Status: FLAGGED.
- Method: compare pass rates between presentation-order groups (AB vs BA); two-sided pooled two-proportion z-test reported as a descriptive p-value.
- Order AB: 18/20 pass (90.0%); order BA: 2/20 pass (10.0%); delta (AB - BA) = +0.800; z = 5.060, two-sided p = <0.0001.
- Rule: flagged only when both arms have >= 5 judged records, |delta| >= 0.10 and two-sided p < 0.05.
- Assessment: pass-rate difference 0.800 is at or above 0.100 and statistically significant (p=4.2e-07).
- Caveat: this compares different records grouped by order; unless order was randomised or the same items were judged in both orders, group differences can reflect item mix rather than position bias.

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
