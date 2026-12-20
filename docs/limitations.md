# Limitations: what a PASS from Judge Trust Gate does and does not mean

Judge Trust Gate is a screening tool for the statistical trustworthiness of an LLM-as-judge on a labelled sample. It is deliberately narrow. Read this before treating a PASS as permission to ship, and before treating a FAIL as proof that the judge is broken.

## 1. Agreement is not correctness

The tool compares the judge to the human labels **you supply**. If those labels are wrong, biased, inconsistent or unrepresentative, the calibration numbers inherit those problems. High judge-human agreement can mean the judge is good, or that the judge and the humans share the same blind spot. Always report agreement against humans as evidence about a measurement process, not as a certificate that the outputs are correct. Ground truth for open-ended tasks is frequently contested.

## 2. A PASS is about this sample, at this time

The report covers the records in one JSONL file, judged by one judge configuration. It says nothing certain about:

- other task categories, languages, difficulty levels or user groups not represented in the sample;
- production traffic drawn from a different distribution than the calibration set;
- a future judge model, prompt, rubric, tool set or decoding configuration;
- long-term drift after deployment.

Re-run the gate whenever the judge prompt, rubric, model version or decoding settings change, and on a schedule. Re-use a frozen calibration set for comparability, and refresh it periodically to catch distribution shift.

## 3. Small samples and uncertainty

A point estimate from a small sample is noisy. The Wilson 95% interval describes uncertainty in the agreement rate; it is not an interval for kappa and does not cover sampling bias. A 90% agreement estimate from 20 records has a wide interval; the synthetic 36/40 clean fixture's interval is already about 77% to 96%. Small calibration sets can pass a gate by luck. Treat 50-100 labelled items per important stratum as a starting point for collecting data, not as a guarantee of precision; rare events need more.

A probe reported as `insufficient_data` was **not evaluated**. Its status is not a pass. The overall verdict can still be PASS if all enforced checks pass, but the warning means bias risk in that dimension is unknown. Do not describe such a judge as "checked for position bias" without qualification.

## 4. Kappa caveats

- **Kappa paradox.** Raw agreement can be high while kappa is low or negative when the two raters' marginals are heavily skewed. The classic example: 88% agreement with both raters almost always saying "pass" gives a slightly negative kappa. Judge Trust Gate reports agreement, kappa and the Wilson interval together so you can see this rather than relying on one number.
- **Undefined kappa.** If only one category is observed (for example every record is pass/pass), expected agreement is 1 and kappa is 0/0. The tool reports `null`, explains why, and fails the kappa gate closed. With `--allow-missing-verdicts` and every verdict missing, the calibration gates still fail.
- **Thresholds are conventions.** Defaults (kappa >= 0.60, agreement >= 0.80) are engineering guardrails, not scientific or legal standards. Different tasks need different thresholds, and a single threshold can encourage gaming if it is the only target.
- **Weights are a choice.** Scores mode uses quadratic weights. Other weightings (linear, ordinal) would produce different values. The unweighted kappa on the same scores is reported as a secondary number.
- **Two raters, no multi-rater generalisation.** Do not read the kappa as a generalisation coefficient across many judges or many annotators.

## 5. Probe-specific limits

**Position bias (free).** The probe compares pass rates between *different records* grouped by `order`. If AB records and BA records differ in quality or difficulty (item mix), a difference may have nothing to do with position. The pooled two-proportion z-test assumes independent records and adequate expected counts; it is reported as descriptive evidence. Only randomising order, or judging the same items in both orders, supports a causal reading. In scores mode "pass" is `score >= --pass-threshold` (default 0.5); for a 1-5 scale the default is rarely the right threshold, so set it explicitly or rely on labels mode. Not flagged does not mean no bias; it means the configured rule (effect size plus p < 0.05 plus minimum group size) did not trigger.

**Pairwise first-position win rate (Pro).** The exact binomial test assumes independent non-tie decisions and a fair 50/50 baseline with positions balanced. If all records use one order, a high first-position win rate cannot be separated from genuine preference for whichever option sat first. Ties are excluded from the test; if ties are common, the non-tie subset may be unrepresentative. A flag shows first-position advantage in this sample, not which mechanism caused it.

**Verbosity bias.** The tool measures correlation (and in Pro, an OLS slope and R-squared) between judge verdict and length. Longer answers can genuinely be more complete, so a positive slope is a prompt for investigation, not proof of shallow judging. Only one length field is used per analysis (`judge_reason_length` takes precedence over `output_tokens`); if both exist and differ in meaning, only the first is tested. Correlation and linear regression do not establish causation. In labels mode the verdict is coded 1/0, so the slope is in pass-probability units per length unit.

**Repeat consistency.** Consistency is the share of items with at least two valid repeats whose repeats are all identical. All-equal agreement can itself be high by chance for binary verdicts, so low consistency is more informative than high consistency. Items with fewer than two valid repeats are not comparable. The free tool does not measure judge drift over time.

**Multi-judge self-consistency (Pro).** Per-judge calibration uses each model's own records against the pooled human labels. Cross-judge agreement is computed only on shared `item_id`s with present verdicts from both models. Agreement between judges measures consistency, not correctness; two judges can agree and both be wrong. These checks are diagnostic and do not change the gate verdict.

## 6. Missing-verdict guard is structural, not semantic

The guard counts a judge-side value as missing when it is absent, null, empty/whitespace, flagged by `judge_error`, or not a recognised verdict/score. This catches errors, refusals, timeouts, crashes and abstentions that were not mapped to a valid verdict. It does not catch a confident wrong verdict, a subtly malformed rationale, a hallucinated citation or a refusal phrased as "fail". Mapping abstentions to `null` (not `pass` and not `fail`) is the safest convention; if you choose to map them to fail, the missing-verdict guard will not see them. `--allow-missing-verdicts` is for explicitly audited exceptions; every excluded item remains listed in the report.

## 7. Input handling assumptions

- One file is homogeneous (all labels or all scores). Mixed files are rejected with exit 2.
- Raw agreement in scores mode requires exact numeric equality. Floating-point scores that are almost equal count as disagreement; round consistently before export if needed.
- Human-side values are trusted as the reference and validated strictly. Judge-side garbage is treated as a missing verdict.
- `item_id` must be unique within a `judge_model`. The same `item_id` may appear once per model.
- Extra fields are ignored. The free edition pools multiple `judge_model` values in one file; only Pro reports per-judge results.
- `judge_repeats` must be a list attached to a record; repeated *rows* with duplicated `item_id` under the same model are rejected rather than aggregated.

## 8. Adapters (Pro)

The promptfoo, DeepEval and OpenAI Evals style adapters are best-effort shape sniffers written offline against common export layouts. They were verified only against the tiny synthetic examples shipped with the kit, not against live exports from current versions of those tools. They skip rows without an explicit binary reference label or a usable judge verdict and report counts and reasons. Free-text expected answers are never interpreted as labels. Inspect the summary and spot-check converted rows before trusting a report built from adapter output. If your export shape is unsupported, write canonical JSONL directly.

## 9. Statistical screening, not a full bias audit

The probes cover a handful of well-known failure modes. They do not test sycophancy, cultural or demographic bias, prompt-injection susceptibility, benchmark contamination, data leakage, self-preference directly, or judge errors on rare subgroups. Multiple probes also increase the chance of a false alarm when there is no real bias; effect-size thresholds and significance checks reduce but do not eliminate this. Conversely, a non-significant result is not proof of absence. Nothing here substitutes for domain review of the rubric and labels.

## 10. Offline, deterministic and synthetic evidence only

Everything runs with the Python standard library and no network calls. No LLM is called, and no real-model judge behaviour is measured by this repository. The fixtures are synthetic constructions; the numbers in the README and saved reports are computed from those synthetic files and are not claims about real judges or published benchmarks. The Pro guide names published papers for motivation only; consult the originals for their exact scope and results. The GitHub Actions workflows have been executed on GitHub-hosted `ubuntu-latest` runners: the unittest matrix passed on CPython 3.10-3.13, and the example trust gate passed on `examples/clean.jsonl`. The original build was tested locally on CPython 3.12.14 on Windows; CPython 3.10-3.13 is the tested and supported range.
