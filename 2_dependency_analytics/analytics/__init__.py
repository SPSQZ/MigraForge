"""Analytics, multi-target comparison, and ROI modules for MigraForge (Member 2)."""

from .baseline_analyzer import analyze_baseline
from .complexity import analyze_python_complexity
from .metric_normalizer import determine_status, normalize_target
from .recommendation import build_recommendation
from .roi_analyzer import analyze_roi
from .target_comparator import compare_targets

__all__ = [
    "analyze_baseline",
    "analyze_python_complexity",
    "analyze_roi",
    "build_recommendation",
    "compare_targets",
    "determine_status",
    "normalize_target",
]
