"""Tests for Prometheus exposition format parser."""
import math

from app.metrics.parser import parse_metrics


def test_parse_simple_gauge():
    text = 'node_load1 0.52\n'
    result = parse_metrics(text)
    assert "node_load1" in result
    assert result["node_load1"] == [({}, 0.52)]


def test_parse_metric_with_labels():
    text = 'node_cpu_seconds_total{cpu="0",mode="idle"} 12345.67\n'
    result = parse_metrics(text)
    assert "node_cpu_seconds_total" in result
    labels, value = result["node_cpu_seconds_total"][0]
    assert labels == {"cpu": "0", "mode": "idle"}
    assert value == 12345.67


def test_parse_multiple_metrics():
    text = """# HELP node_load1 1m load average.
# TYPE node_load1 gauge
node_load1 0.52
# HELP node_load5 5m load average.
# TYPE node_load5 gauge
node_load5 0.48
"""
    result = parse_metrics(text)
    assert len(result) == 2
    assert result["node_load1"] == [({}, 0.52)]
    assert result["node_load5"] == [({}, 0.48)]


def test_parse_multiple_label_sets():
    text = """node_cpu_seconds_total{cpu="0",mode="idle"} 100
node_cpu_seconds_total{cpu="0",mode="user"} 50
node_cpu_seconds_total{cpu="1",mode="idle"} 200
"""
    result = parse_metrics(text)
    assert len(result["node_cpu_seconds_total"]) == 3


def test_parse_empty_input():
    assert parse_metrics("") == {}


def test_parse_comments_only():
    text = "# HELP some metric\n# TYPE some gauge\n"
    assert parse_metrics(text) == {}


def test_parse_malformed_lines_skipped():
    text = """node_load1 0.5
this is not a valid metric line
node_load5 0.3
"""
    result = parse_metrics(text)
    assert len(result) == 2
    assert "node_load1" in result
    assert "node_load5" in result


def test_parse_scientific_notation():
    text = 'node_memory_MemTotal_bytes 1.6777216e+10\n'
    result = parse_metrics(text)
    assert result["node_memory_MemTotal_bytes"][0][1] == 1.6777216e+10


def test_parse_inf_values():
    text = """metric_a +Inf
metric_b -Inf
"""
    result = parse_metrics(text)
    assert result["metric_a"][0][1] == float('inf')
    assert result["metric_b"][0][1] == float('-inf')


def test_parse_nan_value():
    text = 'metric_nan NaN\n'
    result = parse_metrics(text)
    assert math.isnan(result["metric_nan"][0][1])


def test_parse_filesystem_metrics():
    text = """node_filesystem_size_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 5.0e+10
node_filesystem_avail_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 3.0e+10
node_filesystem_size_bytes{device="tmpfs",fstype="tmpfs",mountpoint="/tmp"} 1.0e+9
"""
    result = parse_metrics(text)
    assert len(result["node_filesystem_size_bytes"]) == 2
