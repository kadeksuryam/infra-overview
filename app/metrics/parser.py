"""Prometheus exposition format parser.

Parses text metrics into a dict of metric_name -> list of (labels, value) tuples.
"""
from __future__ import annotations

import re

# Matches: metric_name{label="value",...} value
_METRIC_LINE = re.compile(
    r'^([a-zA-Z_:][a-zA-Z0-9_:]*)'  # metric name
    r'(?:\{([^}]*)\})?'              # optional labels
    r'\s+([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?|[+-]?Inf|NaN)$'  # value
)
_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')

MetricsData = dict[str, list[tuple[dict[str, str], float]]]


def parse_metrics(text: str) -> MetricsData:
    """Parse Prometheus exposition format text into structured data."""
    result: MetricsData = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        m = _METRIC_LINE.match(line)
        if not m:
            continue
        name = m.group(1)
        labels_str = m.group(2) or ""
        value_str = m.group(3)

        # Parse value
        if value_str in ('+Inf', 'Inf'):
            value = float('inf')
        elif value_str == '-Inf':
            value = float('-inf')
        elif value_str == 'NaN':
            value = float('nan')
        else:
            try:
                value = float(value_str)
            except ValueError:
                continue

        # Parse labels
        labels: dict[str, str] = {}
        if labels_str:
            for lm in _LABEL_RE.finditer(labels_str):
                labels[lm.group(1)] = lm.group(2)

        result.setdefault(name, []).append((labels, value))
    return result
