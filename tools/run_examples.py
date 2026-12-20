#!/usr/bin/env python3
"""Run the free CLI on every fixture and save reports + exit codes.

From the free/ directory:
    python tools/run_examples.py
Writes markdown and JSON reports for each case into ../examples_reports/ by
default and an exit_codes.json summary. Returns non-zero if an exit code does
not match the expected one (clean/allowed -> 0, the three failing fixtures -> 1).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Tuple

FREE = Path(__file__).resolve().parent.parent
DEFAULT_OUT = FREE / "examples_reports"

CASES: List[Tuple[str, List[str], int]] = [
    ("clean", ["--input", "examples/clean.jsonl"], 0),
    ("biased_position", ["--input", "examples/biased_position.jsonl"], 1),
    ("verbose_low_agreement", ["--input", "examples/verbose_low_agreement.jsonl"], 1),
    ("missing_verdicts", ["--input", "examples/missing_verdicts.jsonl"], 1),
    ("missing_verdicts_allowed", ["--input", "examples/missing_verdicts.jsonl", "--allow-missing-verdicts"], 0),
]


def run_cli(args: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "evaltrust.cli", "report", *args],
                          cwd=str(FREE), capture_output=True, text=True, encoding="utf-8", errors="replace")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run the free CLI on all fixtures and save reports.")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    exit_codes: Dict[str, Dict[str, int]] = {}
    problems = 0
    for name, base_args, expected in CASES:
        md_proc = run_cli(base_args + ["--out", str(out_dir / (name + ".md"))])
        js_proc = run_cli(base_args + ["--json", "--out", str(out_dir / (name + ".json"))])
        exit_codes[name] = {"markdown": md_proc.returncode, "json": js_proc.returncode, "expected": expected}
        if md_proc.returncode != expected or js_proc.returncode != expected:
            problems += 1
        data = json.loads(js_proc.stdout)
        print("%-26s exit=%d (expected %d) verdict=%s kappa=%s agreement=%s" % (
            name, js_proc.returncode, expected, data["verdict"],
            "null" if data["metrics"]["kappa"] is None else "%.4f" % data["metrics"]["kappa"],
            "null" if data["metrics"]["agreement_rate"] is None else "%.4f" % data["metrics"]["agreement_rate"]))
        if md_proc.stderr.strip():
            print("  markdown stderr:", md_proc.stderr.strip())
        if js_proc.stderr.strip():
            print("  json stderr:", js_proc.stderr.strip())
    with open(out_dir / "exit_codes.json", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(exit_codes, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print("wrote reports and exit_codes.json to %s" % out_dir)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
