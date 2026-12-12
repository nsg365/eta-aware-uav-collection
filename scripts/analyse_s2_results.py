
from pathlib import Path
import re

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from scipy.stats import wilcoxon

from lifelines import KaplanMeierFitter
from lifelines.statistics import logrank_test

ROOT = Path("results/s2_wake_modes")
OUT = Path("results/s2_wake_modes_analysis")

EXPECTED_TARGETS = [5, 10, 15, 20]
EXPECTED_SEEDS = set(range(1, 11))
EXPECTED_MODES = ["always_on", "duty_cycle", "scheduled"]
EXPECTED_SCENARIOS = ["normal", "overload"]

METRICS = [
    "data.pdr",
    "data.pdr_delivery",
    "data.generated",
    "data.delivered",
    "data.overflow",
    "data.overflow_ratio",
    "energy.sensor_total_J",
    "energy.sensor_mean_J",
    "energy.primary_ch_mean_J",
    "energy.non_primary_mean_J",
    "energy.wifi_total_J",
    "energy.jain_cluster_residual",
    "lifetime.first_node_death_s",
    "lifetime.dead_nodes_at_end",
    "reliability.primary_failures",
    "reliability.backup_promotions",
    "reliability.lost_during_failover",
    "wake.windows_missed",
    "wake.missed_window_fraction",
    "wake.meeting_success_rate",
    "wake.ch_wifi_awake_fraction",
    "wake.scheduled_window_energy_J",
    "uav.flight_time_s",
    "uav.distance_m",
    "eta.mae_s",
    "eta.rmse_s",
]

PLOT_METRICS = [
    ("energy.sensor_total_J", "Total sensor energy (J)"),
    ("data.pdr", "Packet delivery ratio"),
    ("data.pdr_delivery", "Delivery-adjusted PDR"),
    ("data.overflow_ratio", "Buffer overflow ratio"),
    ("lifetime.first_node_death_s", "First node death time (s)"),
    ("reliability.primary_failures", "Primary failures"),
]

MODE_SPECIFIC_METRICS = {
    "wake.windows_missed",
    "wake.missed_window_fraction",
    "wake.meeting_success_rate",
    "wake.scheduled_window_energy_J",
}

SURVIVAL_METRICS = {
    "lifetime.first_node_death_s",
}

def load_results():
    files = sorted(ROOT.rglob("runs.csv"))

    if len(files) != 4:
        raise ValueError(
            f"Expected 4 runs.csv files, found {len(files)}"
        )

    frames = []

    for path in files:
        match = re.search(r"target_(\d+)", str(path))
        if not match:
            raise ValueError(f"Cannot identify target from {path}")

        target = int(match.group(1))
        df = pd.read_csv(path)
        df["target_clusters"] = target
        frames.append(df)

    data = pd.concat(frames, ignore_index=True)

    required = [
        "variant", "run.seed", "run.num_clusters",
        "run.num_sensors", "run.wake_mode",
        *METRICS,
    ]

    missing = [c for c in required if c not in data.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    data["seed"] = pd.to_numeric(data["run.seed"])
    data["scenario"] = data["variant"].str.extract(
        r"^(normal|overload)_"
    )[0]
    data["wake_mode"] = data["run.wake_mode"]

    if data["scenario"].isna().any():
        raise ValueError("Could not identify scenario for some rows")

    return data


def validate(data):
    print("\n========== VALIDATION ==========")

    assert len(data) == 240, f"Expected 240 rows, got {len(data)}"
    assert set(data["target_clusters"]) == set(EXPECTED_TARGETS)
    assert set(data["seed"]) == EXPECTED_SEEDS
    assert set(data["scenario"]) == set(EXPECTED_SCENARIOS)
    assert set(data["wake_mode"]) == set(EXPECTED_MODES)

    key = ["target_clusters", "seed", "scenario", "wake_mode"]

    duplicates = data[data.duplicated(key, keep=False)]
    if len(duplicates):
        raise ValueError(
            "Duplicate target/seed/scenario/wake-mode combinations:\n"
            + duplicates[key].to_string(index=False)
        )

    counts = data.groupby(
        ["target_clusters", "scenario", "wake_mode"]
    ).size()

    if not (counts == 10).all():
        raise ValueError(
            "Some topology/scenario/mode groups do not contain 10 runs:\n"
            + counts.to_string()
        )

    print("Total rows:", len(data))
    print("Targets:", sorted(data["target_clusters"].unique()))
    print("Seeds:", sorted(data["seed"].unique()))
    print("Scenarios:", sorted(data["scenario"].unique()))
    print("Wake modes:", sorted(data["wake_mode"].unique()))
    print("All 24 groups contain exactly 10 runs.")
    print("No duplicate experiment combinations.")
    print("VALIDATION PASSED")


def make_summaries(data):
    available = [m for m in METRICS if m in data.columns]

    # Detailed summary: each topology, scenario, and wake mode.
    detailed = (
        data.groupby(
            ["target_clusters", "scenario", "wake_mode"]
        )[available]
        .agg(["mean", "std"])
        .reset_index()
    )

    detailed.to_csv(
        OUT / "summary_by_topology.csv", index=False
    )

    # Overall summary: 4 topology settings x 10 seeds.
    overall = (
        data.groupby(["scenario", "wake_mode"])[available]
        .agg(["mean", "std", "median"])
        .reset_index()
    )

    overall.to_csv(
        OUT / "overall_summary.csv", index=False
    )

    print("\nSaved summary tables.")
    return detailed, overall


def paired_tests(data):
    """
    Compare wake modes using matched topology and seed.
    Positive difference means the first mode has a larger value.
    """

    comparisons = [
        ("scheduled", "duty_cycle"),
        ("scheduled", "always_on"),
        ("duty_cycle", "always_on"),
    ]

    rows = []

    for scenario in EXPECTED_SCENARIOS:
        subset = data[data["scenario"] == scenario]

        for metric in METRICS:

            # Exclude metrics that are not comparable across all modes.
            if metric in MODE_SPECIFIC_METRICS:
                continue

            # Censored lifetime data is analysed separately.
            if metric in SURVIVAL_METRICS:
                continue

            if metric not in subset.columns:
                continue

            for first, second in comparisons:

                a = subset[
                    subset["wake_mode"] == first
                ].set_index(["target_clusters", "seed"])[metric]

                b = subset[
                    subset["wake_mode"] == second
                ].set_index(["target_clusters", "seed"])[metric]

                paired = pd.concat(
                    [a.rename("a"), b.rename("b")],
                    axis=1,
                    join="inner",
                ).dropna()

                if len(paired) != 40:
                    raise ValueError(
                        f"Expected 40 matched pairs for "
                        f"{scenario}/{metric}/{first}/{second}; "
                        f"found {len(paired)}"
                    )

                diff = paired["a"] - paired["b"]

                if np.allclose(diff, 0):
                    p_value = 1.0
                else:
                    p_value = wilcoxon(
                        paired["a"],
                        paired["b"],
                        alternative="two-sided",
                    ).pvalue

                rows.append({
                    "scenario": scenario,
                    "metric": metric,
                    "comparison": f"{first} - {second}",
                    "n_pairs": len(paired),
                    "mean_first": paired["a"].mean(),
                    "mean_second": paired["b"].mean(),
                    "mean_paired_difference": diff.mean(),
                    "median_paired_difference": diff.median(),
                    "p_value_wilcoxon": p_value,
                })

    result = pd.DataFrame(rows)

    # Benjamini-Hochberg correction within each traffic scenario.
    result["p_value_BH"] = np.nan

    for scenario in EXPECTED_SCENARIOS:
        indices = result.index[result["scenario"] == scenario]
        p = result.loc[indices, "p_value_wilcoxon"].to_numpy()

        order = np.argsort(p)
        ranked = p[order]
        m = len(ranked)

        adjusted = ranked * m / np.arange(1, m + 1)
        adjusted = np.minimum.accumulate(adjusted[::-1])[::-1]
        adjusted = np.clip(adjusted, 0, 1)

        restored = np.empty(m)
        restored[order] = adjusted

        result.loc[indices, "p_value_BH"] = restored

    result.to_csv(
        OUT / "paired_statistical_tests.csv",
        index=False,
    )

    print("\nSaved paired statistical tests.")

    return result

def survival_analysis(data):
    """
    Kaplan-Meier analysis of time to first node death.

    Assumption:
        first_node_death_censored = 1 means censored.
        first_node_death_censored = 0 means death observed.
    """

    time_col = "lifetime.first_node_death_s"
    censor_col = "lifetime.first_node_death_censored"

    required_columns = {
        time_col,
        censor_col,
        "scenario",
        "wake_mode",
    }

    missing = required_columns - set(data.columns)

    if missing:
        raise ValueError(
            f"Missing survival-analysis columns: {sorted(missing)}"
        )

    survival_data = data.copy()

    survival_data[time_col] = pd.to_numeric(
        survival_data[time_col],
        errors="coerce",
    )

    survival_data[censor_col] = pd.to_numeric(
        survival_data[censor_col],
        errors="coerce",
    )

    survival_data = survival_data.dropna(
        subset=[time_col, censor_col]
    )

    # Verify that the censoring indicator is binary.
    censor_values = set(survival_data[censor_col].unique())

    if not censor_values.issubset({0, 1}):
        raise ValueError(
            f"Unexpected censoring values: {censor_values}"
        )

    # lifelines expects event_observed=True when death occurred.
    survival_data["event_observed"] = (
        1 - survival_data[censor_col]
    ).astype(int)

    print("\nSurvival-data censoring audit:")
    print(
        survival_data.groupby(
            ["scenario", "wake_mode"]
        )["event_observed"].agg(
            total="count",
            observed_deaths="sum",
            censored=lambda x: (x == 0).sum(),
        )
    )

    modes = [
        "always_on",
        "duty_cycle",
        "scheduled",
    ]

    comparisons = [
        ("scheduled", "duty_cycle"),
        ("scheduled", "always_on"),
        ("duty_cycle", "always_on"),
    ]

    summary_rows = []
    test_rows = []

    for scenario in EXPECTED_SCENARIOS:

        subset = survival_data[
            survival_data["scenario"] == scenario
        ]

        # Kaplan-Meier plot for this scenario.
        fig, ax = plt.subplots(figsize=(8, 5))

        for mode in modes:

            group = subset[
                subset["wake_mode"] == mode
            ]

            if group.empty:
                continue

            kmf = KaplanMeierFitter()

            kmf.fit(
                durations=group[time_col],
                event_observed=group["event_observed"],
                label=mode,
            )

            kmf.plot_survival_function(
                ax=ax,
                ci_show=True,
                show_censors=True,
            )

            summary_rows.append({
                "scenario": scenario,
                "wake_mode": mode,
                "n_runs": len(group),
                "observed_deaths": int(
                    group["event_observed"].sum()
                ),
                "censored_runs": int(
                    (group["event_observed"] == 0).sum()
                ),
                "median_first_node_death_s": (
                    kmf.median_survival_time_
                ),
            })

        ax.set_title(
            f"Time to First Node Death - {scenario}"
        )
        ax.set_xlabel("Simulation time (seconds)")
        ax.set_ylabel("Probability of no node death yet")
        ax.set_ylim(0, 1.05)
        ax.grid(True, alpha=0.3)
        ax.legend(title="Wake mode")

        fig.tight_layout()

        fig.savefig(
            OUT / f"kaplan_meier_{scenario}.png",
            dpi=300,
        )

        plt.close(fig)

        # Pairwise log-rank tests.
        for first, second in comparisons:

            a = subset[
                subset["wake_mode"] == first
            ]

            b = subset[
                subset["wake_mode"] == second
            ]

            if a.empty or b.empty:
                continue

            test = logrank_test(
                a[time_col],
                b[time_col],
                event_observed_A=a["event_observed"],
                event_observed_B=b["event_observed"],
            )

            test_rows.append({
                "scenario": scenario,
                "comparison": f"{first} - {second}",
                "n_first": len(a),
                "n_second": len(b),
                "p_value_logrank": test.p_value,
            })

    # Save survival summaries.
    summary = pd.DataFrame(summary_rows)

    summary.to_csv(
        OUT / "survival_summary.csv",
        index=False,
    )

    # Save log-rank tests with BH correction.
    tests = pd.DataFrame(test_rows)
    tests["p_value_BH"] = np.nan

    for scenario in EXPECTED_SCENARIOS:

        indices = tests.index[
            tests["scenario"] == scenario
        ]

        p = tests.loc[
            indices, "p_value_logrank"
        ].to_numpy()

        if len(p) == 0:
            continue

        order = np.argsort(p)
        ranked = p[order]
        m = len(ranked)

        adjusted = ranked * m / np.arange(1, m + 1)
        adjusted = np.minimum.accumulate(adjusted[::-1])[::-1]
        adjusted = np.clip(adjusted, 0, 1)

        restored = np.empty(m)
        restored[order] = adjusted

        tests.loc[indices, "p_value_BH"] = restored

    tests.to_csv(
        OUT / "survival_logrank_tests.csv",
        index=False,
    )

    print("\nSaved survival analysis.")
    print("\nSurvival summary:")
    print(summary.to_string(index=False))

    print("\nLog-rank tests:")
    print(tests.to_string(index=False))

    return summary, tests

def make_plots(data):
    colors = {
        "always_on": None,
        "duty_cycle": None,
        "scheduled": None,
    }

    for metric, ylabel in PLOT_METRICS:
        if metric not in data.columns:
            continue

        for scenario in EXPECTED_SCENARIOS:
            subset = data[data["scenario"] == scenario]

            fig, ax = plt.subplots(figsize=(9, 5))

            positions = []
            values = []
            labels = []
            position = 1

            for target in EXPECTED_TARGETS:
                for mode in EXPECTED_MODES:
                    group = subset[
                        (subset["target_clusters"] == target)
                        & (subset["wake_mode"] == mode)
                    ][metric].dropna()

                    values.append(group.to_numpy())
                    positions.append(position)
                    labels.append(f"{target}\n{mode}")
                    position += 1

                position += 0.7

            ax.boxplot(values, positions=positions)

            ax.set_xticks(positions)
            ax.set_xticklabels(labels, rotation=45, ha="right")
            ax.set_ylabel(ylabel)
            ax.set_title(
                f"{ylabel}: {scenario.capitalize()} traffic"
            )
            ax.grid(axis="y", alpha=0.3)

            fig.tight_layout()

            filename = (
                f"{metric.replace('.', '_')}_{scenario}.png"
            )
            fig.savefig(OUT / filename, dpi=200)
            plt.close(fig)

    print("Saved plots.")


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    data = load_results()
    validate(data)

    detailed, overall = make_summaries(data)
    tests = paired_tests(data)
    survival_summary, survival_tests = survival_analysis(data)
    make_plots(data)

    print("\n========== OVERALL SUMMARY ==========")
    print(overall.to_string(index=False))

    print("\n========== PAIRED TESTS ==========")
    important = tests[
        tests["metric"].isin([
            "energy.sensor_total_J",
            "data.pdr",
            "data.pdr_delivery",
            "data.overflow_ratio",
            "lifetime.first_node_death_s",
            "reliability.primary_failures",
        ])
    ]

    print(important.to_string(index=False))

    print(f"\nAll analysis outputs saved under: {OUT}")


if __name__ == "__main__":
    main()
