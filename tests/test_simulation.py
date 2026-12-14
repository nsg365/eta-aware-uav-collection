"""Integration tests: run the ns-3 program on a small topology. Skipped if it is not built."""

import csv
import json
import subprocess

import pytest

from clustering.topology import TopologyParams, build_topology, write_topology
from experiments.run_experiment import ns3_binary

pytestmark = pytest.mark.skipif(not ns3_binary().exists(),
                                reason="ns-3 program not built (see docs/SETUP.md)")

SIM_TIME = 900.0


@pytest.fixture(scope="module")
def topology(tmp_path_factory):
    d = tmp_path_factory.mktemp("topo")
    p = TopologyParams(num_sensors=40, seed=3, sensor_range_m=80.0)
    write_topology(d, p, *build_topology(p))
    return d


def run(topology, out, **kw):
    args = {"topologyDir": topology, "outDir": out, "simTime": SIM_TIME, **kw}
    subprocess.run([str(ns3_binary())] + [f"--{k}={v}" for k, v in args.items()],
                   check=True, capture_output=True)
    return json.loads((out / "metrics.json").read_text())


@pytest.mark.parametrize("mode", ["always_on", "duty_cycle", "scheduled"])
def test_readings_are_conserved(topology, tmp_path, mode):
    d = run(topology, tmp_path, wakeMode=mode)["data"]
    accounted = (d["delivered"] + d["overflow"] + d["lost_154"] + d["lost_wifi"]
                 + d["lost_ch_dead"] + d["in_buffer_at_end"])
    assert d["generated"] > 0
    assert d["generated"] == accounted


@pytest.mark.parametrize("mode", ["duty_cycle", "scheduled"])
def test_readings_are_conserved_with_failures_and_delays(topology, tmp_path, mode):
    d = run(topology, tmp_path, wakeMode=mode, chFailureRate=0.002, heartbeatInterval=10,
            uavDelayProb=0.2, uavDelayMin=10, uavDelayMax=30)["data"]
    accounted = (d["delivered"] + d["overflow"] + d["lost_154"] + d["lost_wifi"]
                 + d["lost_ch_dead"] + d["in_buffer_at_end"])
    assert d["generated"] == accounted


def test_failed_primary_is_replaced_by_a_working_backup(topology, tmp_path):
    # Failures push backups into the primary role; every promoted node must actually run its
    # CH app afterwards, including promotions late in the run (regression: ns-3 start times are
    # relative, so a backup promoted at t used to start at 2t).
    T = 1800
    m = run(topology, tmp_path, wakeMode="scheduled", simTime=T, chFailureRate=0.001,
            heartbeatInterval=10)
    r = m["reliability"]
    assert r["backup_promotions"] > 0
    assert r["primary_failures"] == (r["backup_promotions"] + r["failures_no_backup"]
                                     + r["failures_backup_dead"])
    initial = {int(row["primary_id"]) for row in csv.DictReader(open(topology / "clusters.csv"))}
    nodes = list(csv.DictReader(open(tmp_path / "per_node.csv")))
    promoted = [n for n in nodes if n["role"] == "primary" and int(n["node_id"]) not in initial
                and n["alive"] == "1"]
    assert promoted
    sleep_only = 0.00015 * 3.0 * T
    for n in promoted:
        assert float(n["wifi_J"]) > 1.5 * sleep_only, n


def test_always_on_wifi_energy_matches_idle_power(topology, tmp_path):
    # Regression guard for D2: the ns-3 radio model must not stop accounting part-way.
    # Large E0 so no CH dies; CH Wi-Fi energy >= idle floor I_idle * V * T.
    m = run(topology, tmp_path, wakeMode="always_on", initialEnergy=4000, simTime=1500)
    k = m["run"]["num_clusters"]
    floor = 0.10 * 3.0 * 1500 * k
    assert floor <= m["energy"]["wifi_total_J"] <= 1.05 * floor


def test_scheduled_mode_sleeps_and_meets(topology, tmp_path):
    m = run( topology, tmp_path, wakeMode="scheduled")
    assert m["wake"]["meeting_success_rate"] > 0.9
    assert m["wake"]["ch_wifi_awake_fraction"] < 0.1


def test_same_seed_is_deterministic(topology, tmp_path):
    a = run(topology, tmp_path / "a", wakeMode="scheduled", seed=5)
    b = run(topology, tmp_path / "b", wakeMode="scheduled", seed=5)
    for m in (a, b):
        m["run"].pop("wall_time_s")
        m["run"].pop("topology_dir")
    assert a == b


def test_missed_promises_are_retried_and_counted_once(topology, tmp_path):
    # UAV delays make it miss some promised windows. Each miss is counted once; most are
    # recovered in a retry window (eq. 20), and no CH fails because of a missed meeting.
    m = run(topology, tmp_path, wakeMode="scheduled", simTime=3600,
            uavDelayProb=0.2, uavDelayMin=25, uavDelayMax=40)
    w, r = m["wake"], m["reliability"]
    assert w["windows_missed"] > 0
    assert r["promise_violations"] == w["windows_missed"]
    assert r["retry_attempts"] >= w["windows_missed"]
    assert 0 < r["retry_successes"] <= w["windows_missed"]
    assert r["primary_failures"] == 0

def test_delivery_adjusted_pdr_excludes_only_overflow(topology, tmp_path):
    d = run(topology, tmp_path)["data"]

    assert d["generated"] > 0

    # Original PDR must retain its existing definition.
    assert d["pdr"] == pytest.approx(
        d["delivered"] / d["generated"]
    )

    # The adjusted PDR excludes only buffer overflow.
    denominator = d["generated"] - d["overflow"]
    assert denominator > 0
    assert d["pdr_delivery"] == pytest.approx(
        d["delivered"] / denominator
    )


def test_delivery_adjusted_pdr_is_null_when_all_readings_overflow(topology, tmp_path):
    d = run(topology, tmp_path, bufferCapacity=0)["data"]

    assert d["generated"] > 0
    assert d["overflow"] == d["generated"]
    assert d["delivered"] == 0

    # Original PDR remains defined because generated > 0.
    assert d["pdr"] == 0.0

    # Adjusted PDR has a zero denominator.
    assert d["pdr_delivery"] is None

def test_cluster_generation_rates_are_fixed_and_seeded(topology, tmp_path):
    kwargs = dict(
        wakeMode="scheduled",
        seed=7,
        fastClusterShare=0.5,
        fastClusterRateFactor=3.0,
    )

    run(topology, tmp_path / "a", **kwargs)
    run(topology, tmp_path / "b", **kwargs)

    with open(tmp_path / "a" / "per_cluster.csv", newline="") as f:
        rows_a = list(csv.DictReader(f))
    with open(tmp_path / "b" / "per_cluster.csv", newline="") as f:
        rows_b = list(csv.DictReader(f))

    multipliers_a = [float(row["traffic_multiplier"]) for row in rows_a]
    multipliers_b = [float(row["traffic_multiplier"]) for row in rows_b]

    assert multipliers_a == multipliers_b
    expected_fast = int(0.5 * len(rows_a) + 0.5)
    assert multipliers_a.count(3.0) == expected_fast
    assert multipliers_a.count(1.0) == len(rows_a) - expected_fast

    run(topology, tmp_path / "disabled", wakeMode="scheduled", seed=7)
    with open(tmp_path / "disabled" / "per_cluster.csv", newline="") as f:
        disabled_rows = list(csv.DictReader(f))
    assert all(float(row["traffic_multiplier"]) == 1.0 for row in disabled_rows)

def test_rate_aware_tour_runs_and_conserves_readings(topology, tmp_path):
    m = run(topology, tmp_path, wakeMode="scheduled",
            routing="rate-aware-tour")

    d = m["data"]
    accounted = (d["delivered"] + d["overflow"] + d["lost_154"]
                 + d["lost_wifi"] + d["lost_ch_dead"]
                 + d["in_buffer_at_end"])

    assert m["run"]["routing"] == "rate-aware-tour"
    assert d["generated"] > 0
    assert d["generated"] == accounted


def test_rate_aware_tour_is_the_tour_under_normal_load(topology, tmp_path):
    # With equal rates no buffer fills within one lap, so the planned double-visit cycle adds
    # no extra visits and promises 1 x P: every result must equal the plain tour's.
    out = {}
    for routing in ("tour", "rate-aware-tour"):
        m = run(topology, tmp_path / routing, wakeMode="scheduled", seed=5, routing=routing,
                fastClusterShare=0.0)
        for key in ("wall_time_s", "topology_dir", "routing"):
            m["run"].pop(key)
        out[routing] = m
    assert out["rate-aware-tour"] == out["tour"]
