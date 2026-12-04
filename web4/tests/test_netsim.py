from server.core.netsim import FAILURES, NetworkExperiment, WorkloadConfig


def _cfg(**kwargs):
    base = dict(preset="metro-edge", seed=9, requests=10, transactions=8,
                data_fetches=5, duration_ms=1500)
    base.update(kwargs)
    return WorkloadConfig(**base)


def test_result_shape_and_workload_counts():
    result = NetworkExperiment(_cfg()).run()
    metrics = result["metrics"]
    assert metrics["attempts"] == 23
    assert metrics["completed"] + metrics["failed"] == metrics["attempts"]
    assert set(metrics) >= {"latency_p50_ms", "latency_p95_ms", "throughput_rps",
                            "delivery_ratio", "energy_kwh"}
    assert result["histogram"]
    assert sum(bucket["count"] for bucket in result["histogram"]) == metrics["completed"]


def test_same_seed_is_reproducible():
    first = NetworkExperiment(_cfg(seed=123)).run()
    second = NetworkExperiment(_cfg(seed=123)).run()
    assert first["trace_hash"] == second["trace_hash"]
    assert first["metrics"] == second["metrics"]


def test_different_seed_changes_trace():
    a = NetworkExperiment(_cfg(seed=1)).run()
    b = NetworkExperiment(_cfg(seed=2)).run()
    assert a["trace_hash"] != b["trace_hash"]


def test_all_failure_modes_run():
    for mode in FAILURES:
        result = NetworkExperiment(_cfg(failure=mode)).run()
        assert result["config"]["failure"] == mode
        assert result["metrics"]["attempts"] == 23


def test_packet_loss_increases_drops():
    base = NetworkExperiment(_cfg(seed=4)).run()
    lossy = NetworkExperiment(_cfg(seed=4, failure="packet-loss")).run()
    assert lossy["metrics"]["drop_events"] > base["metrics"]["drop_events"]


def test_validator_down_reduces_consensus_participants():
    result = NetworkExperiment(_cfg(failure="validator-down")).run()
    assert any("offline" in note for note in result["failure_notes"])
    down = [n for n in result["topology"]["nodes"] if n["down"]]
    assert len(down) == 1


def test_latency_percentile_ordering_and_ranges():
    metrics = NetworkExperiment(_cfg(seed=6)).run()["metrics"]
    assert metrics["latency_p50_ms"] <= metrics["latency_p95_ms"] <= metrics["latency_p99_ms"]
    assert 0 <= metrics["delivery_ratio"] <= 1
    assert metrics["bytes_mb"] > 0
    assert metrics["events_processed"] > 0


def test_trace_is_bounded():
    result = NetworkExperiment(WorkloadConfig(preset="web4-global", seed=3, requests=200,
                                              transactions=200, data_fetches=100,
                                              duration_ms=5000)).run()
    assert len(result["trace"]) <= 900
    assert result["trace_overflow"] > 0


def test_topology_links_carry_utilization_stats():
    result = NetworkExperiment(_cfg()).run()
    assert result["links"]
    assert "utilization" in result["links"][0]
    assert result["topology"]["stats"]["nodes"] > 0
