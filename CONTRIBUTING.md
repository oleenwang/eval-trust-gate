# Contributing to Judge Trust Gate

Thanks for helping. The free lite edition is intentionally small: **Python 3.10+ standard library only** (tested on CPython 3.10-3.13), no runtime dependencies, no network calls, no LLM API calls. Please keep it that way.

## Development workflow

```bash
cd free
python -m unittest discover -s tests -v       # must stay green
python tools/make_fixtures.py                 # regenerate examples (deterministic)
python -m evaltrust.cli report --input examples/clean.jsonl
```

If you change a fixture or a computed metric, update the expected numbers in `tests/test_fixtures.py` and `README.md`, and regenerate the saved reports in `examples_reports/` from the CLI (do not hand-edit reports). Add a test for every behaviour change, including edge cases and CLI exit codes.

## Guidelines

- Keep JSON output backwards compatible within a major version; add fields rather than renaming them silently.
- Never count a missing, empty, errored or unrecognised judge verdict as a pass. Fail closed on undefined kappa/agreement.
- Keep markdown reports ASCII-only. Do not add non-stdlib imports to `evaltrust/`.
- Keep documented defaults in `DEFAULT_CONFIG`, `README.md` and tests in sync.
- For statistical changes, include a hand-computed reference in the test (and a source for the formula in a comment).
- Docs must stay honest about limits: agreement != correctness, kappa paradox, small-sample uncertainty, observational probes. No fabricated benchmarks, testimonials or real-judge results.
- Be respectful in issues and reviews; do not post promotional links in other projects' issue trackers.

## Reporting bugs

Include the Python version, the command line, the exit code, and a minimal JSONL snippet with synthetic data only (never paste confidential eval data). If a report number looks wrong, say which fixture or record produced it and what you expected.

## License

By contributing you agree that your contributions are licensed under the MIT License in this repository.
