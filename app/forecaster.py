"""Trend computation with linear regression — pure math, no external dependencies."""
from __future__ import annotations

from app.models import TrendResult

# Threshold for capacity warning alerts
CAPACITY_THRESHOLD = 90.0
# Minimum R² to consider a trend meaningful
MIN_R_SQUARED = 0.3


def linear_regression(xs: list[float], ys: list[float]) -> tuple[float, float, float]:
    """Compute slope, intercept, and R² for simple linear regression.

    Returns (slope, intercept, r_squared).
    """
    n = len(xs)
    if n < 2:
        return 0.0, ys[0] if ys else 0.0, 0.0

    sum_x = sum(xs)
    sum_y = sum(ys)
    sum_xy = sum(x * y for x, y in zip(xs, ys))
    sum_x2 = sum(x * x for x in xs)

    denom = n * sum_x2 - sum_x * sum_x
    if denom == 0:
        return 0.0, sum_y / n, 0.0

    slope = (n * sum_xy - sum_x * sum_y) / denom
    intercept = (sum_y - slope * sum_x) / n

    # R² calculation
    y_mean = sum_y / n
    ss_tot = sum((y - y_mean) ** 2 for y in ys)
    ss_res = sum((y - (slope * x + intercept)) ** 2 for x, y in zip(xs, ys))

    r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0.0

    return slope, intercept, max(0.0, r_squared)


def compute_trends(
    hostname: str,
    weekly_data: dict[str, list[float]],
) -> list[TrendResult]:
    """Compute trend results for a server from weekly average data points.

    Args:
        hostname: Server hostname.
        weekly_data: Mapping of metric name ("cpu", "ram") to list of weekly
                     averages ordered oldest-to-newest.

    Returns:
        List of TrendResult objects (one per metric with enough data).
    """
    results: list[TrendResult] = []

    for metric, values in weekly_data.items():
        if len(values) < 3:
            continue

        xs = list(range(len(values)))  # week indices: 0, 1, 2, ...
        slope, intercept, r_squared = linear_regression(xs, values)

        current_value = values[-1]
        last_x = xs[-1]

        predicted_4w = slope * (last_x + 4) + intercept
        predicted_12w = slope * (last_x + 12) + intercept

        # Clamp predictions to [0, 100]
        predicted_4w = max(0.0, min(100.0, predicted_4w))
        predicted_12w = max(0.0, min(100.0, predicted_12w))

        alert = None
        if (r_squared >= MIN_R_SQUARED and slope > 0
                and predicted_12w >= CAPACITY_THRESHOLD):
            alert = "capacity_warning"

        results.append(TrendResult(
            hostname=hostname,
            metric=metric,
            weeks=len(values),
            slope_per_week=round(slope, 3),
            current_value=round(current_value, 1),
            predicted_4w=round(predicted_4w, 1),
            predicted_12w=round(predicted_12w, 1),
            r_squared=round(r_squared, 3),
            alert=alert,
        ))

    return results
