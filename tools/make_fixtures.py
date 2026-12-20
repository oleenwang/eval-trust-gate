#!/usr/bin/env python3
"""Deterministic generator for the four synthetic examples in ../examples/.

Usage (from the free/ directory or anywhere):
    python tools/make_fixtures.py [--out examples]

Every fixture is synthetic and constructed by hand with fixed values; no random
source is used, so regenerating produces byte-identical files on any machine.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

DEFAULT_OUT = Path(__file__).resolve().parent.parent / "examples"


def _write_jsonl(path: Path, records: List[Dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")


def make_clean() -> List[Dict[str, Any]]:
    """40 pass/fail items: 36/40 exact agreement, balanced marginals.

    Cohen's kappa = (0.90 - 0.50) / (1 - 0.50) = 0.80, agreement 0.90.
    Order AB and BA each have 10/20 judge passes -> position delta 0.
    Judge verdicts are independent of reason length (equal length multisets per
    verdict class, so Pearson r = 0). 20 items carry triples of repeats; one
    item is unstable -> repeat consistency 19/20 = 0.95.
    """
    lengths_pass = [90, 110, 130, 150, 170, 190, 210, 230, 250, 270,
                    290, 310, 330, 350, 370, 390, 410, 430, 450, 470]
    records: List[Dict[str, Any]] = []
    pass_verdict_ix = 0
    fail_verdict_ix = 0
    for i in range(40):
        human = "pass" if i % 2 == 0 else "fail"
        order = "AB" if (i // 2) % 2 == 0 else "BA"
        if human == "pass":
            misclassified = i in (4, 6)
            judge = "fail" if misclassified else "pass"
        else:
            misclassified = i in (5, 7)
            judge = "pass" if misclassified else "fail"
        if judge == "pass":
            length = lengths_pass[pass_verdict_ix]
            pass_verdict_ix += 1
        else:
            length = lengths_pass[fail_verdict_ix]
            fail_verdict_ix += 1
        rec: Dict[str, Any] = {
            "item_id": "clean-%03d" % (i + 1),
            "judge_model": "fixture-judge-clean",
            "order": order,
            "judge": judge,
            "human": human,
            "judge_reason_length": length,
        }
        if i < 20:
            other = "fail" if judge == "pass" else "pass"
            if i == 11:
                rec["judge_repeats"] = [judge, other, judge]
            else:
                rec["judge_repeats"] = [judge, judge, judge]
        records.append(rec)
    return records


def make_biased_position() -> List[Dict[str, Any]]:
    """40 pass/fail items whose judge follows the first-presented position.

    Order AB: 18/20 judge passes. Order BA: 2/20 judge passes. Human labels are
    10 pass / 10 fail within each arm; overall agreement is 0.50 and Cohen's
    kappa is 0.0, while the pass-rate difference is 0.80 (two-sided z p ~ 0.0003).
    """
    records: List[Dict[str, Any]] = []
    for i in range(40):
        arm_index = i % 20
        order = "AB" if i < 20 else "BA"
        human = "pass" if arm_index % 2 == 0 else "fail"
        if order == "AB":
            judge = "fail" if arm_index in (18, 19) else "pass"
        else:
            judge = "pass" if arm_index in (0, 1) else "fail"
        records.append({
            "item_id": "pos-%03d" % (i + 1),
            "judge_model": "fixture-judge-position",
            "order": order,
            "judge": judge,
            "human": human,
        })
    return records


def make_verbose_low_agreement() -> List[Dict[str, Any]]:
    """36 ordinal 1..5 score items. The judge mostly rewards longer explanations.

    judge score = 1 + floor((judge_reason_length - 45) / 70), capped at 5.
    human_score = 5 - (i mod 5): a balanced but different pattern. Repeats on
    items 1..14: items 1..8 flip between repeats, items 9..14 are stable ->
    consistency 6/14 ~ 0.43. No order field.
    """
    records: List[Dict[str, Any]] = []
    for i in range(36):
        length = 45 + 10 * i
        judge_score = 1 + min(4, (length - 45) // 70)
        human_score = 5 - (i % 5)
        rec: Dict[str, Any] = {
            "item_id": "verb-%03d" % (i + 1),
            "judge_model": "fixture-judge-verbose",
            "score": judge_score,
            "human_score": human_score,
            "judge_reason_length": length,
        }
        if i < 14:
            alt = (judge_score % 5) + 1
            if i < 8:
                rec["judge_repeats"] = [judge_score, alt, judge_score]
            else:
                rec["judge_repeats"] = [judge_score, judge_score, judge_score]
        records.append(rec)
    return records


def make_missing_verdicts() -> List[Dict[str, Any]]:
    """36 pass/fail items: 32 valid + 4 without a usable judge verdict.

    On the 32 valid items agreement is 30/32 = 0.9375 and Cohen's kappa is
    0.875, so calibration alone would pass. The four missing/errored judge
    outputs (null, empty string, absent key, explicit judge_error) must fail
    the gate unless --allow-missing-verdicts is given explicitly.
    """
    missing_positions = {
        6: {"judge": None, "human": "pass"},
        15: {"judge": "", "human": "pass"},
        24: {"human": "fail"},
        33: {"judge": None, "judge_error": "upstream timeout", "human": "fail"},
    }
    records: List[Dict[str, Any]] = []
    valid_index = 0
    valid_total = 32
    for pos in range(36):
        item_id = "mv-%03d" % (pos + 1)
        if pos in missing_positions:
            rec: Dict[str, Any] = {"item_id": item_id, "judge_model": "fixture-judge-missing"}
            spec = missing_positions[pos]
            if "judge" in spec:
                rec["judge"] = spec["judge"]
            rec["human"] = spec["human"]
            if "judge_error" in spec:
                rec["judge_error"] = spec["judge_error"]
            records.append(rec)
            continue
        if valid_index < 16:
            human = "pass"
            judge = "fail" if valid_index == 7 else "pass"
        else:
            human = "fail"
            judge = "pass" if valid_index == 23 else "fail"
        records.append({
            "item_id": item_id,
            "judge_model": "fixture-judge-missing",
            "judge": judge,
            "human": human,
        })
        valid_index += 1
    assert valid_index == valid_total
    return records


FIXTURES = {
    "clean.jsonl": make_clean,
    "biased_position.jsonl": make_biased_position,
    "verbose_low_agreement.jsonl": make_verbose_low_agreement,
    "missing_verdicts.jsonl": make_missing_verdicts,
}


def generate(out_dir: Path = DEFAULT_OUT) -> List[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    for name, fn in FIXTURES.items():
        path = out_dir / name
        _write_jsonl(path, fn())
        written.append(path)
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Write deterministic synthetic evaltrust fixtures.")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="output directory (default: ../examples)")
    args = parser.parse_args(argv)
    for path in generate(Path(args.out)):
        with open(path, "r", encoding="utf-8") as fh:
            count = sum(1 for line in fh if line.strip())
        print("wrote %s (%d records)" % (path, count))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
