"""Tables for the overloaded-scenario evaluation (configs/phase3_overload_final.toml).

Usage:  python3 scripts/overload_tables.py [results/phase3_overload_final/runs.csv]
Writes: results/phase3_overload_final/tables.md (and prints it)

For each condition (normal, overloaded) and policy: PDR (delivered / generated), delivery PDR
(delivered / (generated - overflow)), overflow ratio, meetings on time, CH Wi-Fi energy, mean
primary CH energy and UAV energy, as means over the 10 networks. PDR minus tour is paired by
network, with a 95 % t-interval and wins / ties / losses. A policy evaluated for several training
seeds is shown once: its values are averaged over the seeds for each network first, and the spread
of its mean PDR gain across seeds is given separately.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

REPO = Path(__file__).resolve().parents[1]

NAMES = {
    "tour": "Tour",
    "rate_aware_tour": "Rate-aware tour (planned double-visit cycle)",
    "nearest_feasible": "Nearest feasible",
    "data_greedy": "Data greedy",
    "energy_data_score": "Energy–data score",
    "q_learning": "Q-learning",
    "ppo_A4": "PPO A4 (warm-started from the tour)",
    "ppo_mix": "PPO A4P_mix (β_m 1, β_c 0.25) + gate",
    "ppo_mix_m125": "PPO A4P_mix_m125 (β_m 1.25, β_c 0.4) + gate",
    "ppo_mix_m15": "PPO A4P_mix_m15 (β_m 1.5, β_c 0.5) + gate",
    "ppo_mix_c": "PPO A4P_mix_c (β_m 2, β_c 1) + gate",
}


def ci95(x: pd.Series) -> float:
    x = x.dropna()
    return float(stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 1 else np.nan


def load(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    m = df.variant.str.extract(r"^(?P<policy>.+?)(?:_s(?P<tseed>\d+))?_(?P<cond>normal|overload)$")
    df = pd.concat([df, m], axis=1)
    df["tseed"] = df.tseed.fillna("0").astype(int)
    df["ovf"] = df["data.overflow"] / df["data.generated"]
    df["uav_kJ"] = (df["uav.flight_energy_J_est"] + df["uav.hover_energy_J_est"]) / 1000
    df["ch_kJ"] = df["energy.wifi_total_J"] / 1000
    return df


COLS = {"data.pdr": "PDR", "data.pdr_delivery": "Delivery PDR", "ovf": "Overflow",
        "wake.meeting_success_rate": "On time", "ch_kJ": "CH Wi-Fi (kJ)",
        "energy.primary_ch_mean_J": "Primary CH (J)", "uav_kJ": "UAV (kJ)"}


def table(df: pd.DataFrame, cond: str) -> str:
    d = df[df.cond == cond]
    per_net = d.groupby(["policy", "run.seed"])[list(COLS)].mean()  # average training seeds
    tour = per_net.loc["tour", "data.pdr"]
    lines = [f"| Policy | {' | '.join(COLS.values())} | PDR − tour (points, 95 % CI) | W/T/L | Seeds |",
             "|---|" + "---|" * (len(COLS) + 3)]
    for p in [p for p in NAMES if p in per_net.index.get_level_values(0)]:
        x = per_net.loc[p]
        diff = (x["data.pdr"] - tour) * 100
        seeds = d[d.policy == p].tseed.nunique()
        spread = ""
        if seeds > 1:
            x_s = d[d.policy == p].set_index("run.seed")
            g = pd.Series({t: (x_s[x_s.tseed == t]["data.pdr"] - tour).mean() * 100
                           for t in sorted(x_s.tseed.unique())})
            spread = f" (± {g.std(ddof=1):.1f} across seeds)"
        vals = [f"{x[c].mean():.3f}" if c in ("data.pdr", "data.pdr_delivery", "ovf", "wake.meeting_success_rate")
                else f"{x[c].mean():.2f}" for c in COLS]
        wtl = f"{(diff > 1e-9).sum()}/{(diff.abs() <= 1e-9).sum()}/{(diff < -1e-9).sum()}"
        gain = "—" if p == "tour" else f"{diff.mean():+.2f} ± {ci95(diff):.2f}{spread}"
        lines.append(f"| {NAMES[p]} | {' | '.join(vals)} | {gain} | {'—' if p == 'tour' else wtl} | {seeds} |")
    return "\n".join(lines)


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "results" / "phase3_overload_final" / "runs.csv"
    df = load(path)
    out = [f"# Overloaded-scenario evaluation\n\nSource: `{path.relative_to(REPO) if path.is_relative_to(REPO) else path}` "
           f"({df['run.seed'].nunique()} networks). Means over networks; Overflow is the share of "
           "readings lost to full buffers; CH Wi-Fi is the total over all CHs per run.\n"]
    for cond, title in (("normal", "Normal load (equal rates)"), ("overload", "Overloaded (20 % of clusters 5× faster)")):
        out.append(f"## {title}\n\n{table(df, cond)}\n")
    text = "\n".join(out)
    path.with_name("tables.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
