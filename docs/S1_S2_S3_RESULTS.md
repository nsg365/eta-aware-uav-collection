# S1, S2 and S3 — Implementation and Experimental Results

## Overview

This document records the implementation and evaluation work completed for S1, S2 and S3 in the MLAWN WSN-UAV project.

The work covers:
- **S1:** Delivery-adjusted packet delivery ratio.
- **S2:** Comparative evaluation of cluster-head (CH) wake modes.
- **S3:** UAV communication-range configuration update.

The S2 evaluation compares `always_on`, `duty_cycle` and `scheduled` CH wake modes under normal and overloaded traffic conditions.

---

## S1 — Delivery-Adjusted Packet Delivery Ratio

### Objective

The conventional packet delivery ratio (PDR) counts all generated readings in its denominator. This can make buffer-overflow losses difficult to distinguish from other packet losses.

S1 adds a second metric that adjusts the denominator to exclude readings explicitly lost due to buffer overflow.

### Metrics

The original PDR is retained:

\[
PDR = \frac{\text{delivered}}{\text{generated}}
\]

The additional delivery-adjusted PDR is:

\[
PDR_{\text{delivery}} =
\frac{\text{delivered}}{\text{generated} - \text{overflow}}
\]

The following quantities are retained:
- Generated readings.
- Delivered readings.
- Buffer-overflow readings.
- Original PDR.
- Delivery-adjusted PDR.

The adjusted metric excludes only buffer-overflow losses. It does not exclude losses caused by sensor-to-CH transmission failures, dead CHs, or readings still buffered at simulation end.

When the denominator is zero, the metric follows the project's `nan()` convention and is represented as `null` in exported results.

### Outcome

The original PDR remains available for comparison with existing results. The additional metric provides a complementary view of delivery performance after accounting for buffer-overflow losses.

---

## S2 — Comparative Evaluation of CH Wake Modes

### Objective

Evaluate the energy and communication trade-offs of three CH wake modes:

1. `always_on`
2. `duty_cycle`
3. `scheduled`

The comparison is performed under normal and overloaded traffic conditions.

### Experimental design

| Parameter | Setting |
|---|---|
| Number of sensors | 1,000 |
| Target cluster counts | 5, 10, 15, 20 |
| Random seeds | 1–10 |
| Simulation duration | 7,200 seconds |
| Routing | `tour` |
| Reading rate | 0.1 |
| UAV mean speed | 10 |
| UAV speed standard deviation | 0 |
| UAV speed jitter | 0.1 (±10%) |
| UAV delay probability | 0 |
| CH failure rate | \(2.78 \times 10^{-5}\) |
| Time-based bursts | Disabled |
| ETA minimum samples | 5 |
| Adaptive late margin | 20 |

The same topology is used for all wake modes within a given target-cluster-count and seed combination.

Traffic scenarios:

| Scenario | `fastClusterShare` | `fastClusterRateFactor` |
|---|---:|---:|
| Normal | 0.0 | 3.0 |
| Overload | 0.5 | 3.0 |

The experiment contains:

\[
4 \text{ topologies} \times 10 \text{ seeds}
\times 2 \text{ traffic scenarios} \times 3 \text{ wake modes}
= 240 \text{ runs}
\]

### Evaluation metrics

The analysis includes:
- Original PDR and delivery-adjusted PDR.
- Generated, delivered and overflow readings.
- Sensor energy consumption and energy distribution.
- Cluster residual-energy fairness.
- First-node-death and dead-node metrics.
- Primary failures, backup promotions and data lost during failover.
- Missed wake windows and meeting success.
- CH Wi-Fi awake fraction and scheduled-window energy.
- UAV flight time and distance.
- ETA prediction error.

Paired comparisons use matched topology/seed runs for the wake-mode comparisons. Multiple-comparison correction uses the Benjamini–Hochberg procedure.

Survival analysis uses Kaplan–Meier estimates and pairwise log-rank tests. The log-rank tests are unpaired and do not preserve topology/seed matching.

### Energy results

Mean total sensor energy consumption per run:

| Traffic scenario | Always-on (J) | Duty-cycle (J) | Scheduled (J) |
|---|---:|---:|---:|
| Normal | 30,068.145 | 5,258.826 | 2,565.809 |
| Overload | 30,194.898 | 5,388.955 | 2,699.762 |

Scheduled mode reduces mean sensor energy consumption by approximately:

| Comparison | Normal | Overload |
|---|---:|---:|
| Scheduled vs. always-on | 91.5% | 91.1% |
| Scheduled vs. duty-cycle | 51.2% | 49.9% |

These results show a substantial energy-efficiency improvement for scheduled wake mode in the tested configurations.

### Packet delivery results

Mean PDR:

| Traffic scenario | Always-on | Duty-cycle | Scheduled |
|---|---:|---:|---:|
| Normal | 97.991% | 97.478% | 98.489% |
| Overload | 68.637% | 58.044% | 61.330% |

Mean delivery-adjusted PDR:

| Traffic scenario | Always-on | Duty-cycle | Scheduled |
|---|---:|---:|---:|
| Normal | 98.057% | 98.553% | 98.691% |
| Overload | 97.423% | 97.934% | 98.114% |

Interpretation:

- Under normal traffic, scheduled mode has the highest mean PDR and delivery-adjusted PDR.
- Under overload, always-on has the highest mean original PDR.
- Scheduled mode performs better than duty-cycle in mean PDR under overload.
- Delivery-adjusted PDR is high across all three modes under overload, but this metric must be interpreted alongside the buffer-overflow ratio because it excludes overflow losses from its denominator.

The results do not establish that scheduled mode is universally best for packet delivery.

### Buffer overflow

Mean overflow ratios:

| Traffic scenario | Always-on | Duty-cycle | Scheduled |
|---|---:|---:|---:|
| Normal | 0.0683% | 1.1061% | 0.2081% |
| Overload | 29.55% | 40.77% | 37.52% |

Overloaded traffic causes substantial buffer overflow in all three modes. This remains an important limitation of the tested configurations.

### Wake behaviour

The scheduled mode has a much smaller CH Wi-Fi awake fraction than the other modes.

Approximate observed fractions:
- Always-on: 98.35%.
- Duty-cycle: 9.8%.
- Scheduled: approximately 0.35–0.38%.

This is consistent with the lower sensor energy consumption observed in scheduled mode.

### Lifetime and death-cause audit

The experiment records both energy depletion and injected primary CH failures. These are distinct events:

1. Energy depletion is detected by the simulator's energy-check mechanism.
2. Injected primary CH failure marks a primary CH as dead independently of its residual battery energy.

The current lifetime metrics count all dead sensors and do not directly distinguish these causes.

An audit of all 240 `per_node.csv` files classified dead nodes by their final residual energy. A non-positive residual was treated as consistent with energy depletion; a positive residual suggests a non-energy death, such as an injected CH failure. This is a diagnostic classification, not an explicit simulator-recorded death cause.

Aggregated audit:

| Scenario | Wake mode | Runs | Dead nodes | Residual ≤ 0 | Residual > 0 |
|---|---|---:|---:|---:|---:|
| Normal | Always-on | 40 | 2,091 | 2,024 | 67 |
| Normal | Duty-cycle | 40 | 68 | 0 | 68 |
| Normal | Scheduled | 40 | 68 | 0 | 68 |
| Overload | Always-on | 40 | 2,090 | 2,023 | 67 |
| Overload | Duty-cycle | 40 | 68 | 0 | 68 |
| Overload | Scheduled | 40 | 68 | 0 | 68 |

Duty-cycle and scheduled have identical dead-node counts and residual-energy classifications across all 40 matched runs in each traffic scenario.

Neither mode experiences an energy-depletion death during the 7,200-second simulation. Consequently, the current results do not establish which of these two modes has a longer battery-limited lifetime.

The first-node-death and survival results for these modes are therefore influenced by injected CH failures and should not be interpreted as a direct comparison of battery lifetime.

### S2 conclusions

The current experiment supports the following conclusions:

1. Scheduled wake mode substantially reduces sensor energy consumption compared with both always-on and duty-cycle operation.
2. Scheduled mode provides competitive delivery performance under normal traffic.
3. Under overloaded traffic, all modes experience substantial buffer overflow, and always-on achieves the highest mean original PDR.
4. Duty-cycle and scheduled modes have identical observed failure/death outcomes in the current matched runs.
5. A separate energy-lifetime experiment, or explicit death-cause tracking, would be required to establish the relative battery-limited lifetime of duty-cycle and scheduled modes.

The 240-run wake-mode comparison is complete. The lifetime limitation is documented rather than treated as evidence of an unmeasured lifetime improvement.

### S2 result locations

Raw experiment results:

```text
results/s2_wake_modes/
├── s2_wake_modes_target_05/
├── s2_wake_modes_target_10/
├── s2_wake_modes_target_15/
└── s2_wake_modes_target_20/
```

Each topology directory contains per-run outputs, including `runs.csv` and per-run node metrics.

Analysis outputs:

```text
results/s2_wake_modes_analysis/
```

The analysis directory contains summary CSVs, paired statistical-test outputs, survival-analysis outputs and plots. The death-cause audit produces:

```text
death_cause_audit_per_run.csv
death_cause_audit_summary.csv
```

The experiment driver and analysis scripts are:

```text
scripts/run_s2_wake_modes.py
scripts/analyse_s2_results.py
scripts/audit_s2_death_causes.py
```

---

## S3 — UAV Communication Range

### Objective

Update the default UAV communication range to 30 metres.

### Implementation

The default UAV range was changed from 80 metres to 30 metres in:

- `configs/gaussian_hotspot.toml`
- `clustering/topology.py`

The topology configuration supports an explicit override, so experiments that require a different range can still specify one.

The Gaussian hotspot configuration was also updated as part of the topology setup:
- Sensor count: 1,000.
- UAV range: 30 metres.
- Maximum cluster size: 150.
- Hotspot count: 8.

### Validation

Tests verify the 30-metre default and the ability to override it explicitly.

---

## Validation summary

The project test suite was run after the energy-accounting correction and reported:

```text
56 passed
```

The corrected primary-listening energy accounting is included in the energy-depletion calculation. This ensures that accumulated primary listening energy and the active primary-role interval contribute to the sensor's residual-energy calculation.

---

## Overall summary

S1, S2 and S3 provide the following improvements:

- **S1:** Adds delivery-adjusted PDR while retaining the original packet delivery metric.
- **S2:** Provides a 240-run comparison of three CH wake modes under normal and overloaded traffic, including energy, delivery, reliability, wake behaviour and survival analysis.
- **S3:** Sets the default UAV communication range to 30 metres while retaining explicit configurability.

The most significant S2 finding is that scheduled wake mode achieves substantial energy savings while maintaining competitive delivery performance. The experiment also identifies the need to distinguish injected CH failures from energy-depletion deaths when interpreting network lifetime.
