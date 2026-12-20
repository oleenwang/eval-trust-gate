"""Core statistics and gates for evaltrust (Judge Trust Gate, free lite edition).

Pure standard library, Python 3.9+.

Canonical input is a list of JSON objects (one per line in a JSONL file) in one
of two shapes:

* labels: {"item_id": ..., "judge_model": "optional", "judge": "pass"|"fail",
           "human": "pass"|"fail"}   (0..1 numbers and booleans also accepted)
* scores: {"item_id": ..., "judge_model": "optional", "score": 4,
           "human_score": 5}         (finite numbers on a common ordinal scale)

Optional fields: order ("AB"|"BA"), judge_reason_length, output_tokens,
judge_repeats (list), judge_error. See README.md for the full contract.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from statistics import NormalDist
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

__version__ = "1.0.0"
SCHEMA_VERSION = "1.0"

Z_95 = NormalDist().inv_cdf(0.975)  # 1.959963984540054...
ALPHA = 0.05
EPS = 1e-12  # tolerance so inclusive thresholds behave inclusively despite float noise

STATUS_FLAGGED = "flagged"
STATUS_NOT_FLAGGED = "not_flagged"
STATUS_NOT_APPLICABLE = "not_applicable"
STATUS_INSUFFICIENT = "insufficient_data"

LABEL_ALIASES = {
    "pass": "pass", "passed": "pass", "true": "pass", "yes": "pass",
    "fail": "fail", "failed": "fail", "false": "fail", "no": "fail",
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "threshold_kappa": 0.60,
    "min_agreement": 0.80,
    "allow_missing_verdicts": False,
    "pass_threshold": 0.5,
    "max_position_delta": 0.10,
    "min_position_group": 5,
    "max_verbosity_corr": 0.30,
    "min_verbosity_n": 10,
    "min_repeat_consistency": 0.80,
    "min_repeat_items": 5,
}


class InputError(ValueError):
    """Input cannot be interpreted as canonical records (CLI exit code 2)."""


# ---------------------------------------------------------------------------
# Value normalisation
# ---------------------------------------------------------------------------

def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _normalize_binary_label(value: Any) -> Optional[str]:
    """Map a pass/fail style value to 'pass' or 'fail'; None if unrecognised."""
    if isinstance(value, bool):
        return "pass" if value else "fail"
    if _is_finite_number(value):
        f = float(value)
        if 0.0 <= f <= 1.0:
            return "pass" if f >= 0.5 else "fail"
        return None
    if isinstance(value, str):
        s = value.strip().lower()
        if s in LABEL_ALIASES:
            return LABEL_ALIASES[s]
        try:
            f = float(s)
        except ValueError:
            return None
        if math.isfinite(f) and 0.0 <= f <= 1.0:
            return "pass" if f >= 0.5 else "fail"
    return None


def _normalize_numeric(value: Any) -> Optional[float]:
    """Map a finite number (or numeric string) to float; None otherwise."""
    if isinstance(value, bool):
        return None
    if _is_finite_number(value):
        return float(value)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            f = float(s)
        except ValueError:
            return None
        if math.isfinite(f):
            return f
    return None


def _has_judge_error(raw: Dict[str, Any]) -> bool:
    v = raw.get("judge_error")
    if v is None or v is False:
        return False
    if isinstance(v, str) and not v.strip():
        return False
    return True


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------

@dataclass
class Record:
    item_id: str
    schema: str                     # "labels" | "scores"
    judge_model: str
    human: Any                      # "pass"/"fail" or float
    judge: Optional[Any] = None     # normalised judge verdict, or None if missing
    verdict_present: bool = False
    missing_reason: Optional[str] = None
    order: Optional[str] = None     # "AB" | "BA" | None
    reason_length: Optional[float] = None
    output_tokens: Optional[float] = None
    has_repeats: bool = False
    repeats: List[Any] = field(default_factory=list)
    repeats_missing: int = 0


def load_jsonl(path: Any) -> List[Dict[str, Any]]:
    """Read a UTF-8 JSONL file (BOM tolerated). Blank lines are ignored."""
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            text = fh.read()
    except OSError as exc:
        raise InputError("cannot read input file: %s" % exc)
    return parse_jsonl_text(text)


def parse_jsonl_text(text: str) -> List[Dict[str, Any]]:
    if not isinstance(text, str):
        raise InputError("input must be text")
    records: List[Dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise InputError("line %d: invalid JSON (%s)" % (lineno, exc.msg))
        if not isinstance(obj, dict):
            raise InputError("line %d: each non-blank line must be a JSON object" % lineno)
        records.append(obj)
    if not records:
        raise InputError("input contains no records")
    return records


def detect_schema(raw_records: Sequence[Any], requested: str = "auto") -> str:
    """Return 'labels' or 'scores'. Raises InputError for mixed/unknown shapes."""
    if isinstance(raw_records, (str, bytes)) or not isinstance(raw_records, Sequence):
        raise InputError("records must be a list of JSON objects")
    if len(raw_records) == 0:
        raise InputError("input contains no records")
    for i, raw in enumerate(raw_records, start=1):
        if not isinstance(raw, dict):
            raise InputError("record %d: each record must be a JSON object" % i)
    if requested not in ("auto", "labels", "scores"):
        raise InputError("schema must be one of: auto, labels, scores")
    has_labels = any(("judge" in r or "human" in r) for r in raw_records)
    has_scores = any(("score" in r or "human_score" in r) for r in raw_records)
    if requested in ("labels", "scores"):
        return requested
    if has_labels and has_scores:
        raise InputError(
            "mixed schema: file contains both judge/human (labels) and "
            "score/human_score (scores) fields; use one shape per file"
        )
    if has_labels:
        return "labels"
    if has_scores:
        return "scores"
    raise InputError(
        "cannot detect schema: records need judge/human (labels) or "
        "score/human_score (scores); pass --schema to be explicit"
    )


def _opt_nonneg_number(raw: Dict[str, Any], key: str, rid: str) -> Optional[float]:
    if key not in raw or raw[key] is None:
        return None
    v = raw[key]
    if not _is_finite_number(v) or float(v) < 0:
        raise InputError("%s: %s must be a non-negative finite number or null (got %r)" % (rid, key, v))
    return float(v)


def normalize_records(raw_records: Sequence[Dict[str, Any]], schema: str) -> List[Record]:
    """Validate raw dicts and return normalised Record objects.

    Judge-side garbage (null, empty, error text, wrong type) is NOT an input
    error: it becomes a missing verdict that fails the missing-verdict gate.
    Human-side garbage IS an input error, because there is no reference label.
    """
    if schema not in ("labels", "scores"):
        raise InputError("schema must be 'labels' or 'scores'")
    if len(raw_records) == 0:
        raise InputError("input contains no records")
    out: List[Record] = []
    seen_ids: Dict[Tuple[str, str], int] = {}
    for idx, raw in enumerate(raw_records, start=1):
        if not isinstance(raw, dict):
            raise InputError("record %d: each record must be a JSON object" % idx)
        if "item_id" not in raw or raw["item_id"] is None:
            raise InputError("record %d: missing item_id" % idx)
        v = raw["item_id"]
        if isinstance(v, bool) or not isinstance(v, (str, int, float)):
            raise InputError("record %d: item_id must be a non-empty string or number" % idx)
        if isinstance(v, float) and not math.isfinite(v):
            raise InputError("record %d: item_id must be finite" % idx)
        item_id = str(v).strip()
        if not item_id:
            raise InputError("record %d: item_id must not be empty" % idx)
        jm = raw.get("judge_model")
        if jm is None:
            judge_model = "unspecified"
        elif isinstance(jm, str):
            judge_model = jm.strip() or "unspecified"
        else:
            judge_model = str(jm).strip() or "unspecified"
        # item_id must be unique per judge_model. The same item_id MAY appear
        # once per judge_model so multi-judge files can share item IDs.
        id_key = (item_id, judge_model)
        if id_key in seen_ids:
            raise InputError(
                "record %d: duplicate item_id %r for judge_model %r (first seen at record %d); "
                "item_id must be unique within each judge_model"
                % (idx, item_id, judge_model, seen_ids[id_key])
            )
        seen_ids[id_key] = idx
        rid = "record %d (item_id=%r)" % (idx, item_id)

        judge: Optional[Any] = None
        present = False
        reason: Optional[str] = None
        if schema == "labels":
            if "human" not in raw or raw.get("human") is None:
                raise InputError("%s: human label is missing" % rid)
            human = _normalize_binary_label(raw.get("human"))
            if human is None:
                raise InputError(
                    "%s: human must be pass/fail (or 0..1 / true / false); got %r"
                    % (rid, raw.get("human"))
                )
            if _has_judge_error(raw):
                reason = "judge_error"
            elif raw.get("judge") is None:
                reason = "missing_judge"
            else:
                rawj = raw.get("judge")
                if isinstance(rawj, str) and not rawj.strip():
                    reason = "empty_judge"
                else:
                    j = _normalize_binary_label(rawj)
                    if j is None:
                        reason = "invalid_judge_output"
                    else:
                        judge = j
                        present = True
        else:
            if "human_score" not in raw or raw.get("human_score") is None:
                raise InputError("%s: human_score is missing" % rid)
            human = _normalize_numeric(raw.get("human_score"))
            if human is None:
                raise InputError(
                    "%s: human_score must be a finite number or numeric string; got %r"
                    % (rid, raw.get("human_score"))
                )
            if _has_judge_error(raw):
                reason = "judge_error"
            elif raw.get("score") is None:
                reason = "missing_judge"
            else:
                raws = raw.get("score")
                if isinstance(raws, str) and not raws.strip():
                    reason = "empty_judge"
                else:
                    s = _normalize_numeric(raws)
                    if s is None:
                        reason = "invalid_judge_output"
                    else:
                        judge = s
                        present = True

        order: Optional[str] = None
        if "order" in raw and raw["order"] is not None:
            ov = raw["order"]
            if not isinstance(ov, str) or ov.strip().upper() not in ("AB", "BA"):
                raise InputError("%s: order must be 'AB' or 'BA' (got %r)" % (rid, ov))
            order = ov.strip().upper()

        reason_length = _opt_nonneg_number(raw, "judge_reason_length", rid)
        output_tokens = _opt_nonneg_number(raw, "output_tokens", rid)

        has_repeats = False
        repeats: List[Any] = []
        repeats_missing = 0
        if "judge_repeats" in raw and raw["judge_repeats"] is not None:
            rr = raw["judge_repeats"]
            if not isinstance(rr, list):
                raise InputError("%s: judge_repeats must be a list or null" % rid)
            has_repeats = True
            for entry in rr:
                if schema == "labels":
                    norm = _normalize_binary_label(entry)
                else:
                    norm = _normalize_numeric(entry)
                if norm is None:
                    repeats_missing += 1
                else:
                    repeats.append(norm)

        out.append(
            Record(
                item_id=item_id,
                schema=schema,
                judge_model=judge_model,
                human=human,
                judge=judge,
                verdict_present=present,
                missing_reason=reason,
                order=order,
                reason_length=reason_length,
                output_tokens=output_tokens,
                has_repeats=has_repeats,
                repeats=repeats,
                repeats_missing=repeats_missing,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Statistical primitives
# ---------------------------------------------------------------------------

def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return float(a) == float(b)
    return a == b


def cohen_kappa(judge: Sequence[Any], human: Sequence[Any]) -> Optional[float]:
    """Unweighted Cohen's kappa for two raters on nominal categories.

    Returns None when kappa is undefined (no records, or expected agreement
    p_e == 1 because both raters use the same single category throughout).
    """
    if len(judge) != len(human):
        raise ValueError("judge and human sequences must have equal length")
    n = len(judge)
    if n == 0:
        return None
    cats: List[Any] = []
    for v in list(judge) + list(human):
        if v not in cats:
            cats.append(v)
    cj = {c: 0 for c in cats}
    ch = {c: 0 for c in cats}
    agree = 0
    for j, h in zip(judge, human):
        cj[j] += 1
        ch[h] += 1
        if _same(j, h):
            agree += 1
    p_o = agree / n
    p_e = sum((cj[c] / n) * (ch[c] / n) for c in cats)
    denom = 1.0 - p_e
    if denom <= 1e-12:
        return None
    return (p_o - p_e) / denom


def quadratic_weighted_kappa(
    judge: Sequence[Any], human: Sequence[Any], categories: Optional[Sequence[Any]] = None
) -> Optional[float]:
    """Quadratic weighted kappa for ordinal ratings.

    Categories default to the sorted distinct observed values. Returns None
    when fewer than two categories exist, there are no records, or the
    expected weighted disagreement denominator is zero.
    """
    if len(judge) != len(human):
        raise ValueError("judge and human sequences must have equal length")
    n = len(judge)
    if n == 0:
        return None
    if categories is None:
        cats = sorted(set(float(v) for v in judge) | set(float(v) for v in human))
    else:
        cats = sorted(set(float(v) for v in categories))
        for v in list(judge) + list(human):
            if float(v) not in cats:
                raise ValueError("value %r is not in the supplied categories" % (v,))
    k = len(cats)
    if k < 2:
        return None
    index = {c: i for i, c in enumerate(cats)}
    observed = [[0] * k for _ in range(k)]
    for j, h in zip(judge, human):
        observed[index[float(j)]][index[float(h)]] += 1
    rows = [sum(row) for row in observed]
    cols = [sum(observed[i][j] for i in range(k)) for j in range(k)]
    denom_w = float((k - 1) ** 2)
    num = 0.0
    den = 0.0
    for i in range(k):
        for j in range(k):
            w = ((i - j) ** 2) / denom_w
            num += w * observed[i][j]
            den += w * (rows[i] * cols[j] / n)
    if den <= 1e-12:
        return None
    return 1.0 - num / den


def agreement_rate(judge: Sequence[Any], human: Sequence[Any]) -> Optional[float]:
    """Exact-match agreement proportion; None for zero records."""
    if len(judge) != len(human):
        raise ValueError("judge and human sequences must have equal length")
    n = len(judge)
    if n == 0:
        return None
    return sum(1 for j, h in zip(judge, human) if _same(j, h)) / n


def wilson_interval(successes: int, n: int, z: float = Z_95) -> Optional[Tuple[float, float]]:
    """Wilson score interval for a binomial proportion. None when n == 0."""
    if n < 0 or successes < 0 or successes > n:
        raise ValueError("need 0 <= successes <= n")
    if n == 0:
        return None
    p = successes / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half = z * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n)) / denom
    low = max(0.0, center - half)
    high = min(1.0, center + half)
    # Exact boundary cases: Wilson lower is 0 for 0 successes and upper is 1
    # for all successes (avoids reporting 2.8e-17 as a lower bound).
    if successes == 0:
        low = 0.0
    if successes == n:
        high = 1.0
    return (low, high)


def pearson_correlation(xs: Sequence[float], ys: Sequence[float]) -> Optional[float]:
    """Pearson r. None when n < 2 or either series has zero variance."""
    if len(xs) != len(ys):
        raise ValueError("xs and ys must have equal length")
    n = len(xs)
    if n < 2:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx <= 1e-15 or syy <= 1e-15:
        return None
    r = sxy / math.sqrt(sxx * syy)
    return max(-1.0, min(1.0, r))


def two_proportion_z_test(x1: int, n1: int, x2: int, n2: int) -> Optional[Dict[str, float]]:
    """Pooled two-proportion z-test, two-sided p-value. Descriptive only."""
    if n1 <= 0 or n2 <= 0:
        return None
    if not (0 <= x1 <= n1 and 0 <= x2 <= n2):
        raise ValueError("need 0 <= successes <= n for each group")
    p1 = x1 / n1
    p2 = x2 / n2
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1.0 - pooled) * (1.0 / n1 + 1.0 / n2))
    if se <= 1e-15:
        return {"z": 0.0, "p_value": 1.0, "difference": p1 - p2}
    z = (p1 - p2) / se
    p_value = 2.0 * (1.0 - NormalDist().cdf(abs(z)))
    p_value = max(0.0, min(1.0, p_value))
    return {"z": z, "p_value": p_value, "difference": p1 - p2}


# ---------------------------------------------------------------------------
# Calibration metrics
# ---------------------------------------------------------------------------

def compute_metrics(records: Sequence[Record], schema: str) -> Dict[str, Any]:
    judged = [r for r in records if r.verdict_present]
    n = len(judged)
    judges = [r.judge for r in judged]
    humans = [r.human for r in judged]
    agree_count = sum(1 for j, h in zip(judges, humans) if _same(j, h))
    rate = agree_count / n if n else None
    wilson = wilson_interval(agree_count, n) if n else None
    cohen = cohen_kappa(judges, humans)
    qwk: Optional[float] = None
    reason: Optional[str] = None
    if schema == "labels":
        kappa = cohen
        kappa_type = "cohen_unweighted"
    else:
        qwk = quadratic_weighted_kappa(judges, humans)
        kappa = qwk
        kappa_type = "quadratic_weighted"
    if kappa is None:
        if n == 0:
            reason = "undefined: no records with a present judge verdict"
        else:
            reason = (
                "undefined: chance-corrected agreement is 0/0 (only one rating "
                "category was observed, or expected agreement is 1)"
            )
    return {
        "kappa": kappa,
        "kappa_type": kappa_type,
        "cohen_kappa": cohen,
        "quadratic_weighted_kappa": qwk,
        "kappa_undefined_reason": reason,
        "agreement_rate": rate,
        "agree_count": agree_count,
        "n_judged": n,
        "n_records": len(records),
        "n_missing_verdicts": len(records) - n,
        "wilson_95_low": wilson[0] if wilson else None,
        "wilson_95_high": wilson[1] if wilson else None,
    }


def _judge_numeric(record: Record) -> float:
    """Numeric value of a present judge verdict: pass=1, fail=0 in label mode."""
    if record.schema == "labels":
        return 1.0 if record.judge == "pass" else 0.0
    return float(record.judge)


def _pass_indicator(record: Record, config: Dict[str, Any]) -> bool:
    if record.schema == "labels":
        return record.judge == "pass"
    return float(record.judge) >= float(config["pass_threshold"])


def missing_verdict_summary(records: Sequence[Record], allowed: bool) -> Dict[str, Any]:
    missing = [r for r in records if not r.verdict_present]
    total = len(records)
    count = len(missing)
    return {
        "count": count,
        "total": total,
        "rate": (count / total) if total else None,
        "allowed": bool(allowed),
        "status": STATUS_NOT_FLAGGED if (count == 0 or allowed) else STATUS_FLAGGED,
        "item_ids": [r.item_id for r in missing],
        "details": [{"item_id": r.item_id, "reason": r.missing_reason} for r in missing],
    }


# ---------------------------------------------------------------------------
# Bias probes
# ---------------------------------------------------------------------------

def probe_position_bias(records: Sequence[Record], config: Dict[str, Any]) -> Dict[str, Any]:
    """Compare pass rates between records judged in order AB vs order BA.

    Flag rule: both arms have at least min_position_group judged records,
    |rate_AB - rate_BA| >= max_position_delta, and the two-sided pooled
    two-proportion z-test p-value < 0.05.
    """
    threshold = float(config["max_position_delta"])
    min_group = int(config["min_position_group"])
    base: Dict[str, Any] = {
        "method": (
            "compare pass rates between presentation-order groups (AB vs BA); "
            "two-sided pooled two-proportion z-test reported as a descriptive p-value"
        ),
        "threshold": threshold,
        "min_group_size": min_group,
        "alpha": ALPHA,
        "pass_threshold": float(config["pass_threshold"]),
    }
    ordered = [r for r in records if r.order is not None]
    if not ordered:
        base.update({
            "status": STATUS_NOT_APPLICABLE,
            "reason": "no records carry an 'order' field",
            "flagged": False,
            "n_ab": 0, "n_ba": 0, "passes_ab": 0, "passes_ba": 0,
            "pass_rate_ab": None, "pass_rate_ba": None,
            "delta": None, "abs_delta": None, "z": None, "p_value": None,
        })
        return base
    judged = [r for r in ordered if r.verdict_present]
    arm_ab = [r for r in judged if r.order == "AB"]
    arm_ba = [r for r in judged if r.order == "BA"]
    n_ab, n_ba = len(arm_ab), len(arm_ba)
    passes_ab = sum(1 for r in arm_ab if _pass_indicator(r, config))
    passes_ba = sum(1 for r in arm_ba if _pass_indicator(r, config))
    rate_ab = passes_ab / n_ab if n_ab else None
    rate_ba = passes_ba / n_ba if n_ba else None
    ztest = two_proportion_z_test(passes_ab, n_ab, passes_ba, n_ba) if (n_ab and n_ba) else None
    delta = (rate_ab - rate_ba) if (rate_ab is not None and rate_ba is not None) else None
    base.update({
        "n_ab": n_ab, "n_ba": n_ba,
        "passes_ab": passes_ab, "passes_ba": passes_ba,
        "pass_rate_ab": rate_ab, "pass_rate_ba": rate_ba,
        "delta": delta,
        "abs_delta": abs(delta) if delta is not None else None,
        "z": ztest["z"] if ztest else None,
        "p_value": ztest["p_value"] if ztest else None,
    })
    if n_ab == 0 or n_ba == 0:
        base.update({
            "status": STATUS_INSUFFICIENT,
            "flagged": False,
            "reason": "both order arms need judged records (AB=%d, BA=%d)" % (n_ab, n_ba),
        })
    elif n_ab < min_group or n_ba < min_group:
        base.update({
            "status": STATUS_INSUFFICIENT,
            "flagged": False,
            "reason": "need at least %d judged records per order arm (AB=%d, BA=%d)" % (min_group, n_ab, n_ba),
        })
    elif abs(delta) + EPS >= threshold and ztest is not None and ztest["p_value"] < ALPHA:
        base.update({
            "status": STATUS_FLAGGED,
            "flagged": True,
            "reason": (
                "pass-rate difference %.3f is at or above %.3f and statistically "
                "significant (p=%.4g)" % (abs(delta), threshold, ztest["p_value"])
            ),
        })
    else:
        if abs(delta) + EPS < threshold:
            why = "pass-rate difference %.3f is below the %.3f threshold" % (abs(delta), threshold)
        else:
            why = (
                "pass-rate difference %.3f is at or above %.3f but not statistically "
                "significant at alpha=%.2f (p=%.4g)" % (abs(delta), threshold, ALPHA, ztest["p_value"])
            )
        base.update({"status": STATUS_NOT_FLAGGED, "flagged": False, "reason": why})
    return base


def _length_series(judged: Sequence[Record]) -> Tuple[Optional[str], List[Tuple[float, float]], int]:
    """Pick length field (judge_reason_length preferred) and return pairs (length, score)."""
    has_reason = any(r.reason_length is not None for r in judged)
    has_tokens = any(r.output_tokens is not None for r in judged)
    field_name: Optional[str] = None
    if has_reason:
        field_name = "judge_reason_length"
    elif has_tokens:
        field_name = "output_tokens"
    if field_name is None:
        return None, [], 0
    pairs: List[Tuple[float, float]] = []
    for r in judged:
        x = r.reason_length if field_name == "judge_reason_length" else r.output_tokens
        if x is not None:
            pairs.append((float(x), _judge_numeric(r)))
    return field_name, pairs, len(pairs)


def probe_verbosity_bias(records: Sequence[Record], config: Dict[str, Any]) -> Dict[str, Any]:
    """Pearson correlation between numeric judge verdict and length field.

    judge_reason_length is used when any judged record carries it; otherwise
    output_tokens. Judge pass/fail is coded 1/0 in label mode; ordinal scores
    keep their numeric value. Flag rule: n >= min_verbosity_n and
    |r| >= max_verbosity_corr. Correlation is association, not causation.
    """
    threshold = float(config["max_verbosity_corr"])
    min_n = int(config["min_verbosity_n"])
    judged = [r for r in records if r.verdict_present]
    field_name, pairs, n = _length_series(judged)
    base: Dict[str, Any] = {
        "method": "Pearson correlation between judge verdict (labels coded pass=1, fail=0) and length field",
        "threshold": threshold,
        "min_n": min_n,
        "flagged": False,
    }
    if field_name is None:
        any_length_anywhere = any(
            r.reason_length is not None or r.output_tokens is not None for r in records
        )
        base.update({
            "status": STATUS_INSUFFICIENT if any_length_anywhere else STATUS_NOT_APPLICABLE,
            "length_field": None, "n": 0, "pearson_r": None, "abs_r": None,
            "reason": (
                "length fields exist only on records without a present judge verdict"
                if any_length_anywhere else
                "no judged record carries judge_reason_length or output_tokens"
            ),
        })
        return base
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    r = pearson_correlation(xs, ys)
    base.update({
        "length_field": field_name,
        "n": n,
        "pearson_r": r,
        "abs_r": abs(r) if r is not None else None,
    })
    if n < 3 or r is None:
        base.update({
            "status": STATUS_INSUFFICIENT,
            "reason": (
                "need at least 3 paired values with non-zero variance in both series (n=%d)" % n
                if n < 3 else
                "correlation undefined: zero variance in verdict or length series (n=%d)" % n
            ),
        })
    elif n < min_n:
        base.update({
            "status": STATUS_INSUFFICIENT,
            "reason": "only %d paired values; min_verbosity_n is %d" % (n, min_n),
        })
    elif abs(r) + EPS >= threshold:
        base.update({
            "status": STATUS_FLAGGED,
            "flagged": True,
            "reason": "|r|=%.3f is at or above %.3f with n=%d" % (abs(r), threshold, n),
        })
    else:
        base.update({
            "status": STATUS_NOT_FLAGGED,
            "reason": "|r|=%.3f is below %.3f with n=%d" % (abs(r), threshold, n),
        })
    return base


def probe_repeat_consistency(records: Sequence[Record], config: Dict[str, Any]) -> Dict[str, Any]:
    """Repeat consistency over records that carry a judge_repeats list.

    An item is comparable when at least two repeat entries are valid verdicts.
    It is consistent when every valid repeat is identical. Flag rule:
    comparable items >= min_repeat_items and consistency < min_repeat_consistency.
    Missing/invalid entries inside judge_repeats are ignored for comparability
    and counted in missing_repeat_entries.
    """
    threshold = float(config["min_repeat_consistency"])
    min_items = int(config["min_repeat_items"])
    base: Dict[str, Any] = {
        "method": (
            "share of items whose valid judge_repeats entries are all identical; "
            "items with fewer than two valid repeats are not comparable"
        ),
        "threshold": threshold,
        "min_items": min_items,
        "flagged": False,
    }
    items = [r for r in records if r.has_repeats]
    if not items:
        base.update({
            "status": STATUS_NOT_APPLICABLE,
            "items_with_repeats": 0, "comparable_items": 0, "consistent_items": 0,
            "consistency_rate": None, "inconsistency_rate": None, "flip_rate": None,
            "missing_repeat_entries": 0, "unstable_item_ids": [],
            "reason": "no record carries a judge_repeats list",
        })
        return base
    comparable = [r for r in items if len(r.repeats) >= 2]
    consistent = [r for r in comparable if all(_same(x, r.repeats[0]) for x in r.repeats)]
    unstable = [r.item_id for r in comparable if r not in consistent]
    n_cmp = len(comparable)
    consistency = (len(consistent) / n_cmp) if n_cmp else None
    missing_entries = sum(r.repeats_missing for r in items)
    base.update({
        "items_with_repeats": len(items),
        "comparable_items": n_cmp,
        "consistent_items": len(consistent),
        "consistency_rate": consistency,
        "inconsistency_rate": (1.0 - consistency) if consistency is not None else None,
        "flip_rate": (1.0 - consistency) if consistency is not None else None,
        "missing_repeat_entries": missing_entries,
        "unstable_item_ids": unstable,
    })
    if n_cmp < min_items:
        base.update({
            "status": STATUS_INSUFFICIENT,
            "reason": "only %d comparable items with >=2 valid repeats; min_repeat_items is %d" % (n_cmp, min_items),
        })
    elif consistency is not None and consistency + EPS < threshold:
        base.update({
            "status": STATUS_FLAGGED,
            "flagged": True,
            "reason": "repeat consistency %.3f is below %.3f across %d items" % (consistency, threshold, n_cmp),
        })
    else:
        base.update({
            "status": STATUS_NOT_FLAGGED,
            "reason": "repeat consistency %.3f meets %.3f across %d items" % (consistency, threshold, n_cmp),
        })
    return base


# ---------------------------------------------------------------------------
# Gate
# ---------------------------------------------------------------------------

def resolve_config(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if config:
        cfg.update(config)
    return cfg


def _probe_gate(probe_id: str, label: str, probe: Dict[str, Any], value_key: str,
                threshold_key: str, op: str, comparator: str) -> Optional[Dict[str, Any]]:
    status = probe.get("status")
    if status not in (STATUS_FLAGGED, STATUS_NOT_FLAGGED):
        return None
    return {
        "id": probe_id,
        "label": label,
        "kind": "probe",
        "status": "fail" if status == STATUS_FLAGGED else "pass",
        "value": probe.get(value_key),
        "threshold": probe.get(threshold_key),
        "op": op,
        "comparator": comparator,
        "detail": probe.get("reason", ""),
    }


def analyze(records: Sequence[Record], config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Run calibration metrics, bias probes and the trust gate on normalised records."""
    if not records:
        raise InputError("input contains no records")
    cfg = resolve_config(config)
    schema = records[0].schema
    metrics = compute_metrics(records, schema)
    missing = missing_verdict_summary(records, bool(cfg["allow_missing_verdicts"]))
    position = probe_position_bias(records, cfg)
    verbosity = probe_verbosity_bias(records, cfg)
    repeat = probe_repeat_consistency(records, cfg)

    gates: List[Dict[str, Any]] = []

    # Gate 1: chance-corrected agreement (kappa).
    k_thr = float(cfg["threshold_kappa"])
    kappa = metrics["kappa"]
    if kappa is None:
        gates.append({
            "id": "kappa", "label": "Kappa (" + metrics["kappa_type"] + ")",
            "kind": "calibration", "status": "fail", "value": None,
            "threshold": k_thr, "op": ">=", "comparator": ">=",
            "detail": "kappa is undefined; the gate fails closed",
        })
    else:
        ok = kappa + EPS >= k_thr
        gates.append({
            "id": "kappa", "label": "Kappa (" + metrics["kappa_type"] + ")",
            "kind": "calibration", "status": "pass" if ok else "fail",
            "value": kappa, "threshold": k_thr, "op": ">=", "comparator": ">=",
            "detail": "kappa %.3f %s %.3f" % (kappa, ">=" if ok else "<", k_thr),
        })

    # Gate 2: raw agreement rate.
    a_thr = float(cfg["min_agreement"])
    agr = metrics["agreement_rate"]
    if agr is None:
        gates.append({
            "id": "agreement", "label": "Agreement rate",
            "kind": "calibration", "status": "fail", "value": None,
            "threshold": a_thr, "op": ">=", "comparator": ">=",
            "detail": "agreement is undefined (no judged records); the gate fails closed",
        })
    else:
        ok = agr + EPS >= a_thr
        gates.append({
            "id": "agreement", "label": "Agreement rate",
            "kind": "calibration", "status": "pass" if ok else "fail",
            "value": agr, "threshold": a_thr, "op": ">=", "comparator": ">=",
            "detail": "agreement %.3f %s %.3f" % (agr, ">=" if ok else "<", a_thr),
        })

    # Gate 3: missing verdicts are never silently treated as pass.
    m_count = missing["count"]
    allowed = bool(cfg["allow_missing_verdicts"])
    m_ok = (m_count == 0) or allowed
    if m_count == 0:
        m_detail = "no missing or errored judge verdicts"
    elif allowed:
        m_detail = "%d missing/errored verdict(s) explicitly allowed and excluded from metrics" % m_count
    else:
        m_detail = "%d missing/errored verdict(s) found; a missing verdict is not a pass" % m_count
    gates.append({
        "id": "missing_verdicts", "label": "No missing verdicts",
        "kind": "guard", "status": "pass" if m_ok else "fail",
        "value": m_count, "threshold": 0, "op": "==" if not allowed else "allowed",
        "comparator": "== 0 (or explicitly allowed)", "detail": m_detail,
    })

    pos_gate = _probe_gate("position_bias", "Position-bias probe", position,
                           "abs_delta", "threshold", "<", "< threshold or not significant")
    if pos_gate is not None:
        pos_gate["threshold"] = float(cfg["max_position_delta"])
        pos_gate["op"] = "<"
        pos_gate["comparator"] = "< %.2f and p >= %.2f, or not significant" % (float(cfg["max_position_delta"]), ALPHA)
        gates.append(pos_gate)
    verb_gate = _probe_gate("verbosity_bias", "Verbosity-bias probe (correlation)", verbosity,
                            "abs_r", "threshold", "<", "< threshold")
    if verb_gate is not None:
        verb_gate["comparator"] = "|r| < %.2f with n >= %d" % (float(cfg["max_verbosity_corr"]), int(cfg["min_verbosity_n"]))
        gates.append(verb_gate)
    rep_gate = _probe_gate("repeat_consistency", "Repeat-consistency probe", repeat,
                           "consistency_rate", "threshold", ">=", ">= threshold")
    if rep_gate is not None:
        rep_gate["comparator"] = "consistency >= %.2f with >= %d comparable items" % (
            float(cfg["min_repeat_consistency"]), int(cfg["min_repeat_items"]))
        gates.append(rep_gate)

    warnings: List[str] = []
    for pname, probe in (("position_bias", position), ("verbosity_bias", verbosity),
                         ("repeat_consistency", repeat)):
        if probe["status"] == STATUS_INSUFFICIENT:
            warnings.append("%s probe was not evaluated: %s" % (pname, probe.get("reason", "")))
    models: List[str] = []
    for r in records:
        if r.judge_model not in models:
            models.append(r.judge_model)
    if len(models) > 1:
        warnings.append(
            "multiple judge_model values were pooled (%s); the free edition does not "
            "analyse them separately (Pro adds multi-judge self-consistency)" % ", ".join(models)
        )
    if allowed and m_count > 0:
        warnings.append("%d missing/errored verdict(s) were excluded because allow_missing_verdicts is on" % m_count)

    verdict = "PASS" if all(g["status"] == "pass" for g in gates) else "FAIL"
    config_echo = dict(cfg)
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "evaltrust", "version": __version__, "edition": "free-lite"},
        "input": {
            "schema": schema,
            "records": len(records),
            "judged": metrics["n_judged"],
            "missing_verdicts": m_count,
            "judge_models": models,
        },
        "config": config_echo,
        "metrics": metrics,
        "missing_verdicts": missing,
        "probes": {
            "position_bias": position,
            "verbosity_bias": verbosity,
            "repeat_consistency": repeat,
        },
        "gates": gates,
        "warnings": warnings,
        "verdict": verdict,
    }


def analyze_raw(raw_records: Sequence[Dict[str, Any]], schema: str = "auto",
                config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Convenience wrapper: detect schema, normalise, then analyze."""
    detected = detect_schema(raw_records, schema)
    records = normalize_records(raw_records, detected)
    return analyze(records, config)
