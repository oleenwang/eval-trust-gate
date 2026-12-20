"""Command-line interface for the free lite edition (stdlib only).

    python -m evaltrust.cli report --input data.jsonl [--out report.md] [--json]

Exit codes: 0 = all enforced gates pass, 1 = at least one gate fails,
2 = bad input, bad arguments, or unreadable/unwritable files.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import (
    DEFAULT_CONFIG,
    InputError,
    __version__,
    analyze,
    detect_schema,
    load_jsonl,
    normalize_records,
)
from .report import render_markdown


def _finite(value: str) -> float:
    try:
        f = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("not a number: %r" % value)
    if not math.isfinite(f):
        raise argparse.ArgumentTypeError("must be finite: %r" % value)
    return f


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evaltrust.cli",
        description="Judge Trust Gate (free lite): offline trust checks for LLM-as-judge results.",
    )
    parser.add_argument("--version", action="version", version="evaltrust " + __version__)
    sub = parser.add_subparsers(dest="command", required=True)
    rep = sub.add_parser("report", help="audit one canonical JSONL file and print a report")
    rep.add_argument("--input", required=True, help="canonical JSONL file (one JSON object per line)")
    rep.add_argument("--schema", choices=["auto", "labels", "scores"], default="auto",
                     help="input shape; auto (default) requires the file to be homogeneous")
    rep.add_argument("--threshold-kappa", type=_finite, default=DEFAULT_CONFIG["threshold_kappa"],
                     help="minimum kappa; default %(default)s")
    rep.add_argument("--min-agreement", type=_finite, default=DEFAULT_CONFIG["min_agreement"],
                     help="minimum raw agreement rate; default %(default)s")
    rep.add_argument("--out", metavar="PATH",
                     help="also write the report to PATH (markdown, or JSON when --json is given); stdout is still printed")
    rep.add_argument("--json", action="store_true", help="print the machine-readable JSON report instead of markdown")
    rep.add_argument("--fail-under", action="store_true",
                     help="explicitly request CI-style exit codes (0 pass / 1 fail). Enforcement is already the default; "
                          "the flag is accepted so CI command lines can state the intent")
    rep.add_argument("--allow-missing-verdicts", action="store_true",
                     help="explicitly allow missing/errored judge verdicts: they stay reported and listed, are excluded "
                          "from metrics, and the missing-verdict gate passes; without this flag they fail the gate")
    rep.add_argument("--pass-threshold", type=_finite, default=DEFAULT_CONFIG["pass_threshold"],
                     help="scores schema only: judge score >= this counts as a pass for the position probe; default %(default)s")
    rep.add_argument("--max-position-delta", type=_finite, default=DEFAULT_CONFIG["max_position_delta"],
                     help="maximum allowed |pass rate AB - pass rate BA| before the position probe flags; default %(default)s")
    rep.add_argument("--min-position-group", type=int, default=DEFAULT_CONFIG["min_position_group"],
                     help="minimum judged records per order arm; default %(default)s")
    rep.add_argument("--max-verbosity-corr", type=_finite, default=DEFAULT_CONFIG["max_verbosity_corr"],
                     help="maximum allowed |Pearson r| between judge verdict and length; default %(default)s")
    rep.add_argument("--min-verbosity-n", type=int, default=DEFAULT_CONFIG["min_verbosity_n"],
                     help="minimum paired records before the verbosity probe can flag; default %(default)s")
    rep.add_argument("--min-repeat-consistency", type=_finite, default=DEFAULT_CONFIG["min_repeat_consistency"],
                     help="minimum repeat-consistency rate; default %(default)s")
    rep.add_argument("--min-repeat-items", type=int, default=DEFAULT_CONFIG["min_repeat_items"],
                     help="minimum comparable items before the repeat probe can flag; default %(default)s")
    return parser


def config_from_args(args: argparse.Namespace) -> Dict[str, Any]:
    cfg: Dict[str, Any] = {
        "threshold_kappa": args.threshold_kappa,
        "min_agreement": args.min_agreement,
        "allow_missing_verdicts": bool(args.allow_missing_verdicts),
        "pass_threshold": args.pass_threshold,
        "max_position_delta": args.max_position_delta,
        "min_position_group": args.min_position_group,
        "max_verbosity_corr": args.max_verbosity_corr,
        "min_verbosity_n": args.min_verbosity_n,
        "min_repeat_consistency": args.min_repeat_consistency,
        "min_repeat_items": args.min_repeat_items,
    }
    checks = [
        ("threshold_kappa", -1.0, 1.0), ("min_agreement", 0.0, 1.0),
        ("max_position_delta", 0.0, 1.0), ("max_verbosity_corr", 0.0, 1.0),
        ("min_repeat_consistency", 0.0, 1.0),
    ]
    for key, lo, hi in checks:
        if not (lo <= cfg[key] <= hi):
            raise InputError("--%s must be between %s and %s (got %s)" % (key.replace("_", "-"), lo, hi, cfg[key]))
    for key in ("min_position_group", "min_verbosity_n", "min_repeat_items"):
        if cfg[key] < 1:
            raise InputError("--%s must be at least 1 (got %s)" % (key.replace("_", "-"), cfg[key]))
    return cfg


def _utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


def main(argv: Optional[List[str]] = None) -> int:
    _utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command != "report":
        parser.error("unknown command")
    try:
        cfg = config_from_args(args)
        raw = load_jsonl(args.input)
        schema = detect_schema(raw, args.schema)
        records = normalize_records(raw, schema)
        result = analyze(records, cfg)
        result["input"]["path"] = str(args.input)
        if args.json:
            output = json.dumps(result, indent=2, ensure_ascii=True, allow_nan=False)
        else:
            output = render_markdown(result)
        if args.out:
            out_path = Path(args.out)
            try:
                if str(out_path.parent) not in ("", "."):
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(output)
                    if not output.endswith("\n"):
                        fh.write("\n")
            except OSError as exc:
                raise InputError("cannot write --out file: %s" % exc)
        # Write exactly what went to --out (no doubled trailing newline).
        sys.stdout.write(output if output.endswith("\n") else output + "\n")
        return 0 if result["verdict"] == "PASS" else 1
    except InputError as exc:
        sys.stderr.write("evaltrust: input error: %s\n" % exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
