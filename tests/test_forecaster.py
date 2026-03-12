"""Tests for the trend forecasting engine."""
import pytest

from app.forecaster import compute_trends, linear_regression


class TestLinearRegression:
    def test_perfect_positive_slope(self):
        xs = [0.0, 1.0, 2.0, 3.0]
        ys = [10.0, 20.0, 30.0, 40.0]
        slope, intercept, r2 = linear_regression(xs, ys)
        assert slope == pytest.approx(10.0)
        assert intercept == pytest.approx(10.0)
        assert r2 == pytest.approx(1.0)

    def test_flat_line(self):
        xs = [0.0, 1.0, 2.0, 3.0]
        ys = [50.0, 50.0, 50.0, 50.0]
        slope, intercept, r2 = linear_regression(xs, ys)
        assert slope == pytest.approx(0.0)
        assert intercept == pytest.approx(50.0)
        # R² is 0 when ss_tot is 0 (no variance)
        assert r2 == pytest.approx(0.0)

    def test_negative_slope(self):
        xs = [0.0, 1.0, 2.0, 3.0]
        ys = [80.0, 70.0, 60.0, 50.0]
        slope, intercept, r2 = linear_regression(xs, ys)
        assert slope == pytest.approx(-10.0)
        assert intercept == pytest.approx(80.0)
        assert r2 == pytest.approx(1.0)

    def test_single_point(self):
        slope, intercept, r2 = linear_regression([0.0], [42.0])
        assert slope == 0.0
        assert intercept == 42.0
        assert r2 == 0.0

    def test_two_points(self):
        slope, intercept, r2 = linear_regression([0.0, 1.0], [10.0, 30.0])
        assert slope == pytest.approx(20.0)
        assert intercept == pytest.approx(10.0)
        assert r2 == pytest.approx(1.0)

    def test_noisy_data(self):
        xs = [0.0, 1.0, 2.0, 3.0, 4.0]
        ys = [10.0, 15.0, 12.0, 18.0, 20.0]
        slope, intercept, r2 = linear_regression(xs, ys)
        assert slope > 0  # generally upward
        assert 0 < r2 < 1  # imperfect fit


class TestComputeTrends:
    def test_basic_cpu_trend(self):
        weekly_data = {
            "cpu": [10.0, 12.0, 14.0, 16.0, 18.0, 20.0],
        }
        results = compute_trends("srv-1", weekly_data)
        assert len(results) == 1
        t = results[0]
        assert t.hostname == "srv-1"
        assert t.metric == "cpu"
        assert t.weeks == 6
        assert t.slope_per_week == pytest.approx(2.0, abs=0.01)
        assert t.current_value == pytest.approx(20.0)
        assert t.predicted_4w > t.current_value
        assert t.predicted_12w > t.predicted_4w

    def test_cpu_and_ram(self):
        weekly_data = {
            "cpu": [30.0, 32.0, 34.0, 36.0],
            "ram": [50.0, 52.0, 54.0, 56.0],
        }
        results = compute_trends("srv-2", weekly_data)
        assert len(results) == 2
        metrics = {t.metric for t in results}
        assert metrics == {"cpu", "ram"}

    def test_too_few_data_points(self):
        weekly_data = {
            "cpu": [40.0, 42.0],  # only 2 points, need >= 3
        }
        results = compute_trends("srv-3", weekly_data)
        assert len(results) == 0

    def test_empty_data(self):
        results = compute_trends("srv-4", {})
        assert len(results) == 0

    def test_capacity_warning_triggered(self):
        # Steeply rising to exceed 90% within 12 weeks
        weekly_data = {
            "cpu": [60.0, 63.0, 66.0, 69.0, 72.0, 75.0],
        }
        results = compute_trends("srv-5", weekly_data)
        assert len(results) == 1
        t = results[0]
        assert t.alert == "capacity_warning"
        assert t.predicted_12w >= 90.0

    def test_no_capacity_warning_for_flat(self):
        weekly_data = {
            "cpu": [30.0, 31.0, 29.0, 30.0, 31.0, 30.0],
        }
        results = compute_trends("srv-6", weekly_data)
        assert len(results) == 1
        assert results[0].alert is None

    def test_no_capacity_warning_for_declining(self):
        weekly_data = {
            "ram": [80.0, 75.0, 70.0, 65.0, 60.0, 55.0],
        }
        results = compute_trends("srv-7", weekly_data)
        assert len(results) == 1
        assert results[0].alert is None
        assert results[0].slope_per_week < 0

    def test_predictions_clamped_to_0_100(self):
        # Extreme decline — prediction should not go below 0
        weekly_data = {
            "cpu": [20.0, 15.0, 10.0, 5.0],
        }
        results = compute_trends("srv-8", weekly_data)
        assert len(results) == 1
        assert results[0].predicted_12w >= 0.0

        # Extreme rise — prediction should not go above 100
        weekly_data_high = {
            "ram": [85.0, 90.0, 95.0, 98.0],
        }
        results_high = compute_trends("srv-9", weekly_data_high)
        assert len(results_high) == 1
        assert results_high[0].predicted_12w <= 100.0

    def test_r_squared_in_range(self):
        weekly_data = {
            "cpu": [10.0, 20.0, 15.0, 25.0, 30.0],
        }
        results = compute_trends("srv-10", weekly_data)
        assert len(results) == 1
        assert 0.0 <= results[0].r_squared <= 1.0
