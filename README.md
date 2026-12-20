# Judge Trust Gate (lite)

**Audit the trustworthiness of LLM-as-judge / eval results before you gate on them.**

A green eval only means the judge said "pass". Judge Trust Gate is a free, MIT-licensed, zero-dependency Python tool that checks whether the judge agrees with your human labels above chance, how uncertain that agreement is, and whether obvious biases could be inflating the score. It runs fully offline with the Python standard library (Python 3.10+; tested on CPython 3.10-3.13). No install, no API keys, no network, no data leaving your machine.

```
python -m evaltrust.cli report --input examples/clean.jsonl
```

```
**Verdict: PASS**
| Check | Status | Observed | Rule | Detail |
|---|---|---|---|---|
| Kappa (cohen_unweighted) | PASS | 0.800 | >= | kappa 0.800 >= 0.600 |
...
```

The numbers above come from the synthetic `examples/clean.jsonl` fixture. Every number in every report is computed from the input data.

## Why

An LLM judge is a measurement instrument, not ground truth. It can favour whichever option appears first, reward longer answers, flip between runs, or return nothing at all while the pipeline quietly counts "no verdict" as "no failure". Judge Trust Gate is the calibration and false-green guard in front of your eval: bring a labelled sample, get a reproducible PASS/FAIL gate, a markdown report and machine-readable JSON.

It does **not** replace promptfoo, DeepEval or your eval runner. It audits the judge whose output those tools produce.

## Install-free quickstart

Requirements: Python 3.10 or newer (tested on CPython 3.10-3.13). Nothing else. Run from this `free/` directory (the one containing `evaltrust/` so `python -m evaltrust.cli` can import it).

```bash
# 1. See a healthy synthetic judge: exit code 0
python -m evaltrust.cli report --input examples/clean.jsonl

# 2. See a position-biased judge: exit code 1, position probe flagged
python -m evaltrust.cli report --input examples/biased_position.jsonl

# 3. See a verbose, low-agreement, repeat-inconsistent judge: exit code 1
python -m evaltrust.cli report --input examples/verbose_low_agreement.jsonl

# 4. See missing verdicts fail the gate even though calibration passes
python -m evaltrust.cli report --input examples/missing_verdicts.jsonl
python -m evaltrust.cli report --input examples/missing_verdicts.jsonl --allow-missing-verdicts  # explicit exception: exit 0

# 5. Machine-readable output and a saved report
python -m evaltrust.cli report --input examples/clean.jsonl --json --out reports/clean.json
python -m evaltrust.cli report --input examples/clean.jsonl --threshold-kappa 0.60 --min-agreement 0.80 --out reports/clean.md --fail-under

# 6. Regenerate the deterministic fixtures and run the tests
python tools/make_fixtures.py
python -m unittest discover -s tests -v
```

The report is always printed to stdout; `--out PATH` also writes it to a file (markdown, or JSON when `--json` is given). Exit codes: **0** all enforced gates pass, **1** at least one gate fails, **2** bad input, bad arguments or unwritable output.

## Input schema (canonical JSONL)

One JSON object per line (UTF-8, blank lines ignored, BOM tolerated). A file must be homogeneous: either the **labels** shape or the **scores** shape. `--schema auto` (default) detects which; `--schema labels|scores` forces it and still validates every record.

**Shape (a) - pass/fail labels**

```json
{"item_id":"gsm-001","judge_model":"judge-v1","judge":"pass","human":"pass","order":"AB","judge_reason_length":182,"judge_repeats":["pass","pass","fail"]}
```

**Shape (b) - ordinal numeric scores** (for example a 1-5 rubric)

```json
{"item_id":"math-014","judge_model":"judge-v1","score":4,"human_score":5,"order":"BA","judge_reason_length":240}
```

| Field | Required | Meaning |
|---|---|---|
| `item_id` | yes | Non-empty string or number, coerced to string. Must be unique **within each `judge_model`**; the same `item_id` may appear once per model (multi-judge files). |
| `judge_model` | no | Free-text judge identifier. Defaults to `"unspecified"`. The free edition reports the values but pools all records. |
| `judge` + `human` | labels shape | `"pass"`/`"fail"` (case-insensitive; `true`/`false`, `yes`/`no` and numbers in 0..1 with >= 0.5 = pass are also accepted). In labels mode kappa is unweighted Cohen's kappa. |
| `score` + `human_score` | scores shape | Finite numbers on one common ordinal scale. In scores mode the primary kappa is quadratic weighted kappa over the observed distinct values. |
| `order` | no | `"AB"` or `"BA"` (case-insensitive). Feeds the position probe. Invalid non-null values are an input error. |
| `judge_reason_length` | no | Non-negative finite number (characters/words - your unit). Preferred verbosity length field when present on any judged record. |
| `output_tokens` | no | Non-negative finite number; fallback length field when no judged record has `judge_reason_length`. |
| `judge_repeats` | no | List of repeated judge outputs for this item. Valid entries are normalised like the judge verdict; null/empty/unrecognised entries are ignored and counted as missing repeat entries. |
| `judge_error` | no | Non-empty value marks the judge verdict as missing/errored, even if a stale `judge`/`score` value is also present. |

Unknown extra fields are ignored.

**Human side vs judge side.** Human-side values must be valid; an invalid or missing human label/reference is bad input (exit 2) because there is no reference to calibrate against. Judge-side values that are missing, `null`, empty/whitespace, `judge_error`, an error string such as `"ERROR: timeout"`, or otherwise not a valid verdict are **missing verdicts**. They are never treated as pass or fail, they are excluded from metrics, they are listed in the report, and they fail the gate unless `--allow-missing-verdicts` is passed explicitly.

## What it computes

**Agreement rate** - exact match between judge and human on records with a present judge verdict. Label mode compares `pass`/`fail`; scores mode compares numeric equality.

**Wilson 95% CI** - Wilson score interval for the agreement proportion (`z = 1.959964`). It is an interval for agreement, not for kappa.

**Cohen's kappa** - `(p_o - p_e) / (1 - p_e)` on nominal labels. Kappa is `null` (undefined) when there is no judged record or when chance agreement `p_e = 1` (both raters used one category throughout). An undefined kappa fails the kappa gate closed; it is not silently skipped. For the scores shape the primary kappa is **quadratic weighted kappa** with weights `(i-j)^2/(K-1)^2` over the sorted distinct observed values; unweighted Cohen's kappa over the distinct scores is also reported. The labels shape reports unweighted Cohen's kappa and `quadratic_weighted_kappa: null`.

**Position-bias probe** - among judged records carrying `order`, compares judge pass rates in the AB vs BA arms (labels: `pass`; scores: `score >= --pass-threshold`, default 0.5). Reports arm counts, pass rates, `delta = rate_AB - rate_BA`, a pooled two-proportion z statistic and two-sided p-value. **Flagged** only when both arms have at least `--min-position-group` (5) judged records, `|delta| >= --max-position-delta` (0.10) and `p < 0.05`. `not_applicable` when no record has `order`; `insufficient_data` when an arm is too small (a warning, not evaluated, and not a fail).

**Verbosity-bias probe** - Pearson correlation between the numeric judge verdict (labels: pass=1, fail=0) and length. `judge_reason_length` is used when any judged record carries it, otherwise `output_tokens`. **Flagged** only when `n >= --min-verbosity-n` (10) and `|r| >= --max-verbosity-corr` (0.30). Fewer than 10 pairs, fewer than 3 pairs or zero variance is `insufficient_data` (r shown when computable). Association is not causation: longer answers can genuinely be better.

**Repeat-consistency probe** - for records with a `judge_repeats` list, an item is comparable when at least two repeat entries are valid. Consistency is the share of comparable items whose valid repeats are all identical; `flip_rate` equals `1 - consistency` here. **Flagged** only when comparable items `>= --min-repeat-items` (5) and consistency `< --min-repeat-consistency` (0.80). Fewer comparable items is `insufficient_data`.

**Missing-verdict guard** - counts, rates and lists every missing/errored judge verdict with a reason (`missing_judge`, `empty_judge`, `invalid_judge_output`, `judge_error`). Fails the gate when count > 0 unless `--allow-missing-verdicts` is explicit; in that case items stay listed, are excluded from every metric and probe, and the gate passes with a warning.

### Gate rules (free edition)

Overall verdict is **PASS** only when every enforced check passes:

1. `kappa` - defined and `>= --threshold-kappa` (default 0.60).
2. `agreement` - defined and `>= --min-agreement` (default 0.80).
3. `missing_verdicts` - count is 0, or `--allow-missing-verdicts` was given.
4. `position_bias` - only when the probe is evaluated (`not_flagged` passes, `flagged` fails).
5. `verbosity_bias` - only when evaluated.
6. `repeat_consistency` - only when evaluated.

Probes with `not_applicable` or `insufficient_data` are not gate entries; insufficient probes are listed under `warnings` because absence of evidence is not evidence of absence. Threshold comparisons on kappa/agreement/deltas are inclusive with a tiny floating-point tolerance. The full machine-readable shape is produced by any fixture with `--json`; top-level keys are `schema_version`, `tool`, `input`, `config`, `metrics`, `missing_verdicts`, `probes`, `gates`, `warnings`, `verdict`.

## Synthetic fixtures and their computed results

All four files in `examples/` are synthetic and deterministic, produced by `tools/make_fixtures.py` (no randomness, byte-identical when regenerated). Saved reports and a JSON per fixture are in `examples_reports/`. These illustrate the statistics; they are not measurements of any real judge.

| Fixture | Shape | Verdict (exit) | Kappa | Agreement (Wilson 95% CI) | Probes |
|---|---|---|---|---|---|
| `clean.jsonl` (40) | labels | **PASS** (0) | Cohen 0.800 | 90.0% (36/40), [76.9%, 96.0%] | position: not flagged (delta 0.000); verbosity: not flagged (r 0.000, n 40); repeat: not flagged (19/20 = 0.950) |
| `biased_position.jsonl` (40) | labels | **FAIL** (1) | Cohen 0.000 | 50.0% (20/40), [35.2%, 64.8%] | position: **flagged** (AB 18/20 = 90% vs BA 2/20 = 10%, delta +0.800, p ~ 4.2e-7); verbosity/repeat: not applicable |
| `verbose_low_agreement.jsonl` (36) | scores | **FAIL** (1) | QWK -0.083 (unweighted Cohen 0.027) | 22.2% (8/36), [11.7%, 38.1%] | position: not applicable; verbosity: **flagged** (r 0.980, n 36); repeat: **flagged** (6/14 = 0.429) |
| `missing_verdicts.jsonl` (36) | labels | **FAIL** (1); PASS (0) with `--allow-missing-verdicts` | Cohen 0.875 (on 32 judged) | 93.8% (30/32), [79.9%, 98.3%] | missing: **4 of 36** fail the gate (`mv-007`, `mv-016`, `mv-025`, `mv-034`); calibration alone would pass |

The `missing_verdicts` fixture is the "no verdict is not a pass" case: the four judge-side values are `null`, `""`, an absent `judge` key, and `judge_error: "upstream timeout"`.

## CLI reference

```
python -m evaltrust.cli report --input data.jsonl [options]
```

| Option | Default | Meaning |
|---|---|---|
| `--input PATH` | required | Canonical JSONL file. |
| `--schema auto\|labels\|scores` | auto | Input shape; auto requires a homogeneous file. |
| `--threshold-kappa FLOAT` | 0.60 | Minimum kappa. |
| `--min-agreement FLOAT` | 0.80 | Minimum raw agreement rate. |
| `--out PATH` | - | Also write the selected output (markdown, or JSON with `--json`) to PATH. Parent directories are created. |
| `--json` | off | Print JSON instead of markdown. |
| `--fail-under` | off | Explicitly request CI-style exit codes (0 pass / 1 fail). Enforcement is already the default; the flag exists so CI command lines can state intent. |
| `--allow-missing-verdicts` | off | Explicitly allow missing/errored judge verdicts (still listed and excluded from metrics). |
| `--pass-threshold FLOAT` | 0.5 | Scores shape only: judge score at or above this counts as a pass for the position probe. |
| `--max-position-delta FLOAT` | 0.10 | Position effect threshold. |
| `--min-position-group INT` | 5 | Minimum judged records per order arm. |
| `--max-verbosity-corr FLOAT` | 0.30 | Absolute Pearson r threshold. |
| `--min-verbosity-n INT` | 10 | Minimum paired records for the verbosity probe. |
| `--min-repeat-consistency FLOAT` | 0.80 | Minimum repeat consistency. |
| `--min-repeat-items INT` | 5 | Minimum comparable items for the repeat probe. |
| `--version` | - | Print version. |

`python -m evaltrust ...` is a shorthand for `python -m evaltrust.cli ...`. Invalid arguments exit 2 via argparse. `--json` output is generated with `allow_nan=False`; undefined numbers are JSON `null`. The built-in report text is ASCII-only; the only non-ASCII characters that can appear come from literal item IDs or paths in your data. The CLI writes stdout as UTF-8.

## What it does NOT prove

Read [docs/limitations.md](docs/limitations.md) before relying on a PASS. In short: it measures statistical agreement and bias signals on the labelled sample you provide. It cannot prove the judge is correct, that your labels are right, or that results generalise to production or to new rubric/model versions. Kappa can be low or negative when agreement is high but classes are skewed (the kappa paradox); a single-class sample makes kappa undefined and the gate fails closed. The Wilson interval is for agreement, not kappa. Position, verbosity and repeat probes are screening signals with stated thresholds, not causal experiments. `insufficient_data` is not a pass. Missing-verdict detection catches structurally unusable judge outputs, not confident wrong answers. No LLM is called and no external research numbers are embedded: every statistic comes from your data. The Pro adapters are best-effort converters verified only on synthetic examples.

## Tests, CI and repository layout

```
evaltrust/            stdlib-only package: core.py, report.py, cli.py, __main__.py
examples/             four synthetic JSONL fixtures
tools/make_fixtures.py deterministic fixture generator
tests/                unittest suite (test_metrics.py, test_probes.py, test_fixtures.py, test_cli.py)
docs/limitations.md   honest limits in detail
examples_reports/     saved reports/JSON from running the CLI on every fixture
TEST_OUTPUT.txt       saved unittest output and CLI fixture run log
.github/workflows/test.yml         runs the unittest suite (matrix Python 3.10-3.13, zero pip installs)
.github/workflows/trust-gate.yml   example gate: runs the CLI on examples/clean.jsonl and fails below thresholds
```

Local run: `python -m unittest discover -s tests -v` (135 tests at v1.0.0; tested locally on CPython 3.12.14 on Windows). `TEST_OUTPUT.txt` records the commands and results from this build. On GitHub Actions, `test.yml` runs the same suite on CPython 3.10-3.13 and checks that fixture regeneration leaves `examples/` unchanged; `trust-gate.yml` runs the gate on `examples/clean.jsonl`.

## License

MIT - see [LICENSE](LICENSE).

## Optional Pro Kit

The free lite edition above is complete on its own and is not a crippled demo. A separate paid Pro Kit (launch price $9 for the first 20 copies, then $19; manual delivery) adds a self-contained HTML reliability card, CSV summary, length-bias OLS regression, pairwise first-position win-rate significance, multi-judge self-consistency, best-effort adapters for promptfoo / DeepEval / OpenAI Evals style exports, annotation and PR-gate templates, and a longer playbook guide. It is MIT-licensed and uses this same free core. Nothing in this repository requires buying it.

Repository: https://github.com/oleenwang/eval-trust-gate (to be published by the maintainer; update this placeholder if the name changes).
