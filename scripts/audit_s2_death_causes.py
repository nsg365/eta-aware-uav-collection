
from pathlib import Path
import pandas as pd

ROOT = Path("results/s2_wake_modes")
OUT = Path("results/s2_wake_modes_analysis")
OUT.mkdir(parents=True, exist_ok=True)

files = sorted(ROOT.glob("**/per_node.csv"))

if not files:
    raise SystemExit("No per_node.csv files found.")

records = []

for path in files:
    df = pd.read_csv(path)

    # Extract experiment information from the directory structure.
    target = int(path.parents[3].name.split("_")[-1])
    seed = int(path.parents[1].name[1:])
    variant = path.parent.name

    scenario, wake_mode = variant.split("_", 1)

    # Identify dead nodes.
    dead = df[~df["alive"].astype(bool)].copy()

    energy_deaths = int((dead["residual_J"] <= 0).sum())
    positive_residual_deaths = int((dead["residual_J"] > 0).sum())

    records.append({
        "target_clusters": target,
        "seed": seed,
        "scenario": scenario,
        "wake_mode": wake_mode,
        "variant": variant,
        "total_nodes": len(df),
        "dead_nodes": len(dead),
        "energy_deaths_residual_le_zero": energy_deaths,
        "positive_residual_deaths": positive_residual_deaths,
        "alive_nodes": int(df["alive"].astype(bool).sum()),
    })

per_run = pd.DataFrame(records)

# Save one row per experiment run.
per_run.to_csv(OUT / "death_cause_audit_per_run.csv", index=False)

# Aggregate across all runs for each scenario and wake mode.
summary = (
    per_run.groupby(["scenario", "wake_mode"])
    .agg(
        runs=("seed", "count"),
        total_dead_nodes=("dead_nodes", "sum"),
        total_energy_deaths=("energy_deaths_residual_le_zero", "sum"),
        total_positive_residual_deaths=("positive_residual_deaths", "sum"),
        mean_dead_nodes_per_run=("dead_nodes", "mean"),
        runs_with_deaths=("dead_nodes", lambda x: (x > 0).sum()),
    )
    .reset_index()
)

summary.to_csv(OUT / "death_cause_audit_summary.csv", index=False)

print("\n=== DEATH-CAUSE AUDIT: ALL RUNS ===")
print(summary.to_string(index=False))

print("\n=== DUTY-CYCLE VS SCHEDULED: MATCHED RUN COMPARISON ===")

for scenario in ["normal", "overload"]:
    subset = per_run[per_run["scenario"] == scenario]

    pivot = subset.pivot(
        index=["target_clusters", "seed"],
        columns="wake_mode",
        values=[
            "dead_nodes",
            "energy_deaths_residual_le_zero",
            "positive_residual_deaths",
        ],
    )

    print(f"\nScenario: {scenario}")

    for metric in [
        "dead_nodes",
        "energy_deaths_residual_le_zero",
        "positive_residual_deaths",
    ]:
        if ("duty_cycle" not in pivot[metric].columns or
                "scheduled" not in pivot[metric].columns):
            continue

        duty = pivot[(metric, "duty_cycle")]
        scheduled = pivot[(metric, "scheduled")]

        print(
            f"{metric}: "
            f"identical={(duty == scheduled).all()}, "
            f"different_pairs={(duty != scheduled).sum()}"
        )

print("\nSaved:")
print(OUT / "death_cause_audit_per_run.csv")
print(OUT / "death_cause_audit_summary.csv")
