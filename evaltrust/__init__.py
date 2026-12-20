"""evaltrust - free lite edition of Judge Trust Gate (stdlib only, offline)."""
from .core import (
    DEFAULT_CONFIG,
    InputError,
    Record,
    Z_95,
    __version__,
    agreement_rate,
    analyze,
    analyze_raw,
    cohen_kappa,
    compute_metrics,
    detect_schema,
    load_jsonl,
    normalize_records,
    parse_jsonl_text,
    pearson_correlation,
    probe_position_bias,
    probe_repeat_consistency,
    probe_verbosity_bias,
    quadratic_weighted_kappa,
    two_proportion_z_test,
    wilson_interval,
)

__all__ = [
    "DEFAULT_CONFIG", "InputError", "Record", "Z_95", "__version__",
    "agreement_rate", "analyze", "analyze_raw", "cohen_kappa", "compute_metrics",
    "detect_schema", "load_jsonl", "normalize_records", "parse_jsonl_text",
    "pearson_correlation", "probe_position_bias", "probe_repeat_consistency",
    "probe_verbosity_bias", "quadratic_weighted_kappa", "two_proportion_z_test",
    "wilson_interval",
]
