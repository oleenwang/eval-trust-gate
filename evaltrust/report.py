"""Markdown rendering for evaltrust (ASCII-only so it prints safely anywhere)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .core import ALPHA

STATUS_DISPLAY = {
    "pass": "PASS",
    "fail": "FAIL",
    "flagged": "FLAGGED",
    "not_flagged": "not flagged",
    "not_applicable": "not applicable",
    "insufficient_data": "insufficient data",
    "analysed": "analysed",
}


def _num(x: Optional[float], spec: str = ".3f") -> str:
    return "n/a" if x is None else format(float(x), spec)


def _pct(x: Optional[float], spec: str = ".1f") -> str:
    return "n/a" if x is None else (format(100.0 * float(x), spec) + "%")


def _pval(p: Optional[float]) -> str:
    if p is None:
        return "n/a"
    if p < 0.0001:
        return "<0.0001"
    return format(p, ".4f")


def _signed(x: Optional[float], spec: str = "+.3f") -> str:
    return "n/a" if x is None else format(float(x), spec)


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _gate_observed(gate: Dict[str, Any], result: Dict[str, Any]) -> str:
    gid = gate["id"]
    v = gate.get("value")
    if gid == "kappa":
        return "undefined" if v is None else format(float(v), ".3f")
    if gid == "agreement":
        return "undefined" if v is None else format(float(v), ".3f")
    if gid == "missing_verdicts":
        return "%s missing" % v
    if gid == "position_bias":
        p = result["probes"]["position_bias"].get("p_value")
        return "|delta| = %s, p = %s" % (_num(v), _pval(p))
    if gid == "verbosity_bias":
        return "|r| = %s" % _num(v)
    if gid == "repeat_consistency":
        return "consistency = %s" % _num(v)
    if gid == "pairwise_first_position_bias":
        return "first-position win rate = %s" % _num(v)
    return _num(v) if isinstance(v, (int, float)) else str(v)


def _render_gates(result: Dict[str, Any]) -> List[str]:
    lines = ["## Gates", "", "| Check | Status | Observed | Rule | Detail |", "|---|---|---|---|---|"]
    for g in result["gates"]:
        status = STATUS_DISPLAY.get(g["status"], g["status"]).upper()
        lines.append("| %s | %s | %s | %s | %s |" % (
            _cell(g.get("label", g["id"])), status, _cell(_gate_observed(g, result)),
            _cell(g.get("comparator", g.get("op", ""))), _cell(g.get("detail", "")),
        ))
    lines.append("")
    return lines


def _render_metrics(result: Dict[str, Any]) -> List[str]:
    m = result["metrics"]
    schema = result["input"]["schema"]
    lines = ["## Agreement and chance-corrected reliability", ""]
    lines.append("- Records: %d total; %d with a present judge verdict; %d missing/errored." % (
        m["n_records"], m["n_judged"], m["n_missing_verdicts"]))
    if m["n_judged"] == 0:
        lines.append("- Agreement rate: n/a (no judged records).")
        lines.append("- Wilson 95%% CI: n/a.")
    else:
        lines.append("- Agreement rate (exact match): %s (%d/%d)." % (
            _pct(m["agreement_rate"]), m["agree_count"], m["n_judged"]))
        lines.append("- Wilson 95%% CI for the agreement rate: [%s, %s]. This interval is for the agreement proportion, not for kappa." % (
            _pct(m["wilson_95_low"]), _pct(m["wilson_95_high"])))
    if schema == "labels":
        lines.append("- Primary kappa: unweighted Cohen's kappa on pass/fail labels = %s." % _num(m["kappa"]))
        lines.append("- Quadratic weighted kappa: n/a (the labels schema is nominal; QWK applies to the ordinal scores schema).")
    else:
        lines.append("- Primary kappa: quadratic weighted kappa on the ordinal scores = %s." % _num(m["kappa"]))
        lines.append("- Unweighted Cohen's kappa (secondary; treats each distinct score as a nominal category) = %s." % _num(m["cohen_kappa"]))
        lines.append("- Agreement above means exact numeric equality of judge and human scores.")
    if m["kappa"] is None and m.get("kappa_undefined_reason"):
        lines.append("- Kappa note: %s" % m["kappa_undefined_reason"])
    lines.append("")
    return lines


def _render_missing(result: Dict[str, Any]) -> List[str]:
    mv = result["missing_verdicts"]
    lines = ["## Missing-verdict guard", ""]
    lines.append("- Missing/errored judge verdicts: %d of %d (%s)." % (
        mv["count"], mv["total"], _pct(mv["rate"])))
    if mv["count"] == 0:
        lines.append("- Status: OK - every record carries a usable judge verdict.")
    elif mv["allowed"]:
        lines.append("- Status: EXPLICITLY ALLOWED - these records are excluded from every metric and probe; they are not counted as passes.")
    else:
        lines.append("- Status: FAILED - a missing, empty, errored or unrecognised judge verdict is NOT a pass; the missing-verdict gate fails unless --allow-missing-verdicts is given explicitly.")
    if mv["details"]:
        shown = mv["details"][:50]
        lines.append("- Items: " + ", ".join("%s (%s)" % (d["item_id"], d["reason"]) for d in shown)
                     + (" ... and %d more" % (len(mv["details"]) - len(shown)) if len(mv["details"]) > len(shown) else ""))
    lines.append("")
    return lines


def _render_position(p: Dict[str, Any], cfg: Dict[str, Any], schema: str) -> List[str]:
    lines = ["### Position bias", ""]
    lines.append("- Status: %s." % STATUS_DISPLAY.get(p["status"], p["status"]))
    lines.append("- Method: %s." % p["method"])
    if p["status"] == "not_applicable":
        lines.append("- Reason: %s." % p.get("reason", ""))
        lines.append("")
        return lines
    lines.append("- Order AB: %d/%d pass (%s); order BA: %d/%d pass (%s); delta (AB - BA) = %s; z = %s, two-sided p = %s." % (
        p["passes_ab"], p["n_ab"], _pct(p["pass_rate_ab"]),
        p["passes_ba"], p["n_ba"], _pct(p["pass_rate_ba"]),
        _signed(p["delta"]), _num(p.get("z")), _pval(p.get("p_value"))))
    lines.append("- Rule: flagged only when both arms have >= %d judged records, |delta| >= %.2f and two-sided p < %.2f." % (
        int(cfg["min_position_group"]), float(cfg["max_position_delta"]), ALPHA))
    if schema == "scores":
        lines.append("- Pass in the scores schema means judge score >= %.3g (configurable with --pass-threshold)." % float(cfg["pass_threshold"]))
    if p.get("reason"):
        lines.append("- Assessment: %s." % p["reason"])
    lines.append("- Caveat: this compares different records grouped by order; unless order was randomised or the same items were judged in both orders, group differences can reflect item mix rather than position bias.")
    lines.append("")
    return lines


def _render_verbosity(v: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    lines = ["### Verbosity bias", ""]
    lines.append("- Status: %s." % STATUS_DISPLAY.get(v["status"], v["status"]))
    lines.append("- Method: %s." % v["method"])
    if v["status"] == "not_applicable":
        lines.append("- Reason: %s." % v.get("reason", ""))
        lines.append("")
        return lines
    if v.get("length_field"):
        lines.append("- Length field used: %s (judge_reason_length takes precedence over output_tokens when present)." % v["length_field"])
        lines.append("- Paired records: %d; Pearson r = %s; |r| = %s." % (v["n"], _num(v["pearson_r"]), _num(v["abs_r"])))
    lines.append("- Rule: flagged only when n >= %d and |r| >= %.2f." % (int(cfg["min_verbosity_n"]), float(cfg["max_verbosity_corr"])))
    if v.get("reason"):
        lines.append("- Assessment: %s." % v["reason"])
    lines.append("- Caveat: correlation is association, not causation. Longer answers can genuinely be better; this probe cannot tell which.")
    lines.append("")
    return lines


def _render_repeat(rp: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    lines = ["### Repeat consistency", ""]
    lines.append("- Status: %s." % STATUS_DISPLAY.get(rp["status"], rp["status"]))
    lines.append("- Method: %s." % rp["method"])
    if rp["status"] == "not_applicable":
        lines.append("- Reason: %s." % rp.get("reason", ""))
        lines.append("")
        return lines
    lines.append("- Items carrying judge_repeats: %d; comparable (>= 2 valid repeats): %d; consistent: %d; consistency rate = %s." % (
        rp["items_with_repeats"], rp["comparable_items"], rp["consistent_items"], _num(rp["consistency_rate"])))
    if rp.get("unstable_item_ids"):
        lines.append("- Unstable item IDs: " + ", ".join(str(x) for x in rp["unstable_item_ids"][:50]))
    lines.append("- Invalid/missing entries inside judge_repeats: %d." % rp.get("missing_repeat_entries", 0))
    lines.append("- Rule: flagged only when at least %d items are comparable and consistency < %.2f." % (
        int(cfg["min_repeat_items"]), float(cfg["min_repeat_consistency"])))
    if rp.get("reason"):
        lines.append("- Assessment: %s." % rp["reason"])
    lines.append("")
    return lines


def render_markdown(result: Dict[str, Any]) -> str:
    """Render a full human-readable report from an analyze() result."""
    cfg = result["config"]
    schema = result["input"]["schema"]
    lines: List[str] = []
    lines.append("# Judge Trust Gate - Reliability Report")
    lines.append("")
    lines.append("**Verdict: %s**" % result["verdict"])
    lines.append("")
    if result["verdict"] != "PASS":
        failed = [g.get("label", g["id"]) for g in result["gates"] if g["status"] != "pass"]
        lines.append("Failed gates: %s." % "; ".join(failed))
        lines.append("")
    lines.append("- Schema: %s (%s)." % (schema, "pass/fail labels" if schema == "labels" else "ordinal numeric scores"))
    lines.append("- Records: %d (judged: %d, missing verdicts: %d)." % (
        result["input"]["records"], result["input"]["judged"], result["input"]["missing_verdicts"]))
    lines.append("- Judge model(s): %s." % ", ".join(result["input"].get("judge_models") or ["unspecified"]))
    lines.append("- Thresholds: kappa >= %.2f; agreement >= %.2f; missing verdicts allowed: %s." % (
        float(cfg["threshold_kappa"]), float(cfg["min_agreement"]),
        "yes (explicit)" if cfg["allow_missing_verdicts"] else "no"))
    if result["input"].get("path"):
        lines.append("- Input file: %s." % result["input"]["path"])
    lines.append("")
    lines.extend(_render_gates(result))
    lines.extend(_render_metrics(result))
    lines.extend(_render_missing(result))
    lines.append("## Bias probes")
    lines.append("")
    probes = result["probes"]
    lines.extend(_render_position(probes["position_bias"], cfg, schema))
    lines.extend(_render_verbosity(probes["verbosity_bias"], cfg))
    lines.extend(_render_repeat(probes["repeat_consistency"], cfg))

    pro = result.get("pro")
    if isinstance(pro, dict):
        lines.extend(render_pro_sections(pro, result))

    lines.append("## Warnings")
    lines.append("")
    if result.get("warnings"):
        for w in result["warnings"]:
            lines.append("- %s" % w)
    else:
        lines.append("- None.")
    lines.append("")
    lines.append("## Verdict")
    lines.append("")
    if result["verdict"] == "PASS":
        lines.append("All enforced gates passed on this sample. Insufficient-data probes, if any, are listed as warnings and were not evaluated.")
    else:
        lines.append("At least one enforced gate failed. A missing verdict is never counted as a pass. Treat this judge or this rubric as not yet trustworthy for gated decisions.")
    lines.append("")
    lines.append("---")
    lines.append("Generated offline by %s %s (%s). Statistical checks on the supplied sample only; they do not prove correctness. See docs/limitations.md." % (
        result["tool"]["name"], result["tool"]["version"], result["tool"].get("edition", "")))
    lines.append("")
    return "\n".join(lines)


def render_pro_sections(pro: Dict[str, Any], result: Dict[str, Any]) -> List[str]:
    """Markdown sections for the Pro extras (used by evaltrust_pro)."""
    lines: List[str] = ["## Pro analyses", ""]
    reg = pro.get("length_bias_regression") or {}
    lines.append("### Length-bias regression")
    lines.append("")
    lines.append("- Status: %s." % STATUS_DISPLAY.get(reg.get("status"), str(reg.get("status"))))
    if reg.get("status") in ("not_applicable", "insufficient_data"):
        lines.append("- Reason: %s." % reg.get("reason", ""))
    if reg.get("slope") is not None:
        lines.append("- Length field: %s; n = %s." % (reg.get("length_field"), reg.get("n")))
        lines.append("- OLS slope = %s per length unit (%s per 1000 units); intercept = %s; Pearson r = %s; R-squared = %s." % (
            _num(reg.get("slope"), ".5f"), _num(reg.get("slope_per_1000_units")),
            _num(reg.get("intercept")), _num(reg.get("pearson_r")), _num(reg.get("r_squared"))))
    if reg.get("reason"):
        lines.append("- Assessment: %s." % reg["reason"])
    lines.append("- Interpretation: the slope is the fitted change in judge score per one unit of length, not a causal effect.")
    lines.append("")

    pw = pro.get("pairwise_win_rate") or {}
    lines.append("### Pairwise win-rate significance (first-position advantage)")
    lines.append("")
    lines.append("- Status: %s." % STATUS_DISPLAY.get(pw.get("status"), str(pw.get("status"))))
    if pw.get("status") == "not_applicable":
        lines.append("- Reason: %s." % pw.get("reason", ""))
    else:
        lines.append("- Method: %s." % pw.get("method"))
        lines.append("- Decisions (non-ties): %s; ties: %s; first-position wins: %s; first-position win rate = %s; A wins = %s, B wins = %s (A win rate = %s)." % (
            pw.get("n_decisions"), pw.get("n_ties"), pw.get("first_position_wins"),
            _num(pw.get("first_position_win_rate")), pw.get("a_wins"), pw.get("b_wins"), _num(pw.get("a_win_rate"))))
        lines.append("- Exact two-sided binomial p-value for first-position win rate vs 0.50: %s." % _pval(pw.get("p_value")))
        if pw.get("reason"):
            lines.append("- Assessment: %s." % pw["reason"])
        lines.append("- Rule: flagged only when decisions >= %s, |first-position win rate - 0.50| >= %.2f and p < %.2f." % (
            pw.get("min_decisions"), float(pw.get("min_effect", 0.0)), float(pw.get("alpha", 0.05))))
        lines.append("- Caveat: interpret the first-position win rate only when AB and BA orders are both present and randomised. Ties are excluded from the test and reported separately.")
    lines.append("")

    mj = pro.get("multi_judge") or {}
    lines.append("### Multi-judge self-consistency")
    lines.append("")
    lines.append("- Status: %s." % STATUS_DISPLAY.get(mj.get("status"), str(mj.get("status"))))
    if mj.get("status") == "not_applicable":
        lines.append("- Reason: %s." % mj.get("reason", ""))
    else:
        lines.append("")
        lines.append("| Judge model | Records | Judged | Kappa | Agreement | Wilson 95% low | Wilson 95% high | Verdict |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for model, m in (mj.get("per_model") or {}).items():
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                _cell(model), m.get("n_records"), m.get("n_judged"), _num(m.get("kappa")),
                _num(m.get("agreement_rate")), _num(m.get("wilson_95_low")), _num(m.get("wilson_95_high")), m.get("verdict")))
        lines.append("")
        lines.append("| Model pair | Shared items | Agreement | Kappa |")
        lines.append("|---|---|---|---|")
        for pair, c in (mj.get("cross_judge") or {}).items():
            lines.append("| %s | %s | %s | %s |" % (
                _cell(pair), c.get("shared_items"), _num(c.get("agreement_rate")), _num(c.get("cohen_kappa"))))
        lines.append("")
        if mj.get("mean_cross_judge_agreement") is not None:
            lines.append("- Mean cross-judge agreement on shared items: %s." % _num(mj.get("mean_cross_judge_agreement")))
        lines.append("- Cross-judge agreement is consistency between judges, not correctness: two judges can agree and both be wrong. These checks are diagnostic and do not change the gate verdict.")
    lines.append("")
    return lines
