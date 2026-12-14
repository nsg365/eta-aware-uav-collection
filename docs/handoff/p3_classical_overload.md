# P3: Overload Scenario Calibration and Classical Routing Evaluation

## 1. Objective

P3 evaluates whether a rate-aware classical UAV routing policy can outperform the regular tour under heterogeneous cluster traffic and overload conditions.

The objectives were to:

- Calibrate an overloaded scenario in which the regular tour loses at least approximately 10% of generated data to buffer overflow.
- Evaluate whether the remaining non-overflowed traffic can be collected reliably by the UAV.
- Compare five classical routing policies on the same 10 network seeds.
- Determine whether the rate-aware tour improves performance over the regular tour before proceeding with any further work.

## 2. Experimental configuration

Configuration files: `configs/phase3_five_policy_overload.toml` (overloaded) and
`configs/phase3_five_policy_normal.toml` (normal load, `fastClusterShare = 0`, §7a).

| Parameter | Value |
|---|---:|
| Number of sensors | 100 |
| Seeds | 1–10 |
| Simulation duration | 7200 s |
| UAV range | 30 m |
| Fast-cluster share | 0.20 |
| Fast-cluster rate factor | 5.0 |
| Buffer capacity | 600 |
| Wake mode | Scheduled |
| UAV speed jitter | 0.1 |
| UAV delay probability | 0.0 |
| CH failure rate | 2.78 × 10⁻⁵ |

All five policies were evaluated using the same experiment configuration and seeds.

## 3. Routing policies

1. Regular tour (`tour`)
2. Rate-aware tour (`rate-aware-tour`)
3. Nearest feasible (`nearest-feasible`)
4. Data greedy (`data-greedy`)
5. Energy-data score (`energy-data-score`)

## 4. Five-policy results

Results are reported as mean ± standard deviation across 10 seeds.

| Routing policy | Raw PDR | Delivery-adjusted PDR | Overflow ratio | Primary CH energy (J) | Meeting success |
|---|---:|---:|---:|---:|---:|
| Regular tour | 0.8214 ± 0.0619 | 0.9731 ± 0.0052 | 0.1559 ± 0.0631 | 15.9403 ± 0.8273 | 1.0000 ± 0.0000 |
| Rate-aware tour | **0.8766 ± 0.0603** | 0.9719 ± 0.0064 | **0.0981 ± 0.0603** | 44.5678 ± 6.1824 | 0.9347 ± 0.0135 |
| Nearest feasible | 0.5044 ± 0.1622 | 0.8677 ± 0.0883 | 0.4297 ± 0.1465 | 98.2733 ± 32.7490 | 0.9253 ± 0.0336 |
| Data greedy | 0.7542 ± 0.0630 | 0.9204 ± 0.0332 | 0.1807 ± 0.0606 | 239.9106 ± 12.6640 | 0.3569 ± 0.0731 |
| Energy-data score | 0.6666 ± 0.0639 | 0.8869 ± 0.0261 | 0.2485 ± 0.0654 | 240.8155 ± 17.2749 | 0.3133 ± 0.0696 |

## 5. Aggregate packet accounting

The following values are summed across the 10 runs for each policy.

| Policy | Generated | Delivered | Overflow | Aggregate overflow ratio | In buffer at end | Lost at dead CH |
|---|---:|---:|---:|---:|---:|---:|
| Regular tour | 1,311,441 | 1,070,341 | 211,611 | 16.14% | 28,199 | 1,290 |
| Rate-aware tour | 1,311,441 | 1,142,973 | 135,591 | 10.34% | 31,614 | 1,263 |
| Nearest feasible | 1,311,441 | 663,718 | 562,976 | 42.93% | 81,869 | 2,878 |
| Data greedy | 1,310,211 | 984,420 | 242,718 | 18.53% | 80,420 | 2,653 |
| Energy-data score | 1,308,860 | 867,438 | 331,858 | 25.35% | 103,666 | 5,898 |

For the regular tour:

- Aggregate overflow ratio: 16.14%.
- Delivery-adjusted PDR: 97.32%.

For the rate-aware tour:

- Aggregate overflow ratio: 10.34%.
- Delivery-adjusted PDR: 97.20%.

Packet accounting balances across generated, delivered, overflowed, buffered and dead-CH losses for all five policies. Other recorded loss categories (`lost_154` and `lost_wifi`) are zero in these runs.

The regular tour exceeds the required approximately 10% overflow threshold. The high delivery-adjusted PDR (97.32% for regular tour and 97.20% for rate-aware tour) indicates that most packets that avoid overflow are delivered. However, some packets remain buffered at the end of the simulation, so this result should be interpreted as evidence of high collection effectiveness rather than proof that all generated traffic is collectable.

## 6. Paired statistical comparison: rate-aware tour vs regular tour

Paired comparisons use the same 10 network seeds.

| Metric | Mean paired difference (rate-aware − tour) | 95% CI | p-value |
|---|---:|---:|---:|
| Raw PDR | +0.05528 | [0.02688, 0.08367] | 0.00171 |
| Delivery-adjusted PDR | −0.00111 | [−0.00507, 0.00284] | 0.54042 |
| Overflow ratio | −0.05779 | [−0.08411, −0.03148] | 0.00077 |
| Primary CH energy (J) | +28.62757 | [24.37924, 32.87590] | <0.00001 |
| Meeting success | −0.06530 | [−0.07494, −0.05566] | <0.00001 |

Additional observations:

- Raw PDR improved in 9 out of 10 seeds.
- Overflow decreased in 9 out of 10 seeds.
- Delivery-adjusted PDR did not improve significantly.
- Primary CH energy increased in all 10 seeds.
- Meeting success decreased in all 10 seeds.

For overflow ratio, a negative paired difference is an improvement.

## 7. Interpretation and trade-offs

The rate-aware tour achieved the best raw PDR and lowest overflow ratio among the five evaluated policies.

Compared with the regular tour, it:

- Increased raw PDR by approximately 5.53 percentage points.
- Reduced overflow ratio by approximately 5.78 percentage points.
- Did not produce a statistically significant improvement in delivery-adjusted PDR.
- Required substantially more primary CH energy.
- Had lower meeting success.

The results suggest that additional visits to fast-generating clusters reduce buffer overflow, but the improvement comes at an energy and meeting-reliability cost.

The distinction between raw PDR and delivery-adjusted PDR is important. The rate-aware policy reduces the number of packets lost to overflow, but does not significantly improve delivery reliability for packets that survive overflow.

## 7a. Normal load (`fastClusterShare = 0`)

Configuration: `configs/phase3_five_policy_normal.toml` (as above, with every cluster at the same
rate). Mean ± standard deviation across the same 10 seeds.

| Routing policy | Raw PDR | Delivery-adjusted PDR | Overflow ratio | Primary CH energy (J) | Meeting success |
|---|---:|---:|---:|---:|---:|
| Regular tour | 0.9738 ± 0.0064 | 0.9738 ± 0.0064 | 0.0000 ± 0.0000 | 15.6875 ± 0.7580 | 1.0000 ± 0.0000 |
| Rate-aware tour | 0.9738 ± 0.0064 | 0.9738 ± 0.0064 | 0.0000 ± 0.0000 | 15.6875 ± 0.7580 | 1.0000 ± 0.0000 |
| Nearest feasible | 0.6158 ± 0.1779 | 0.8347 ± 0.1020 | 0.2758 ± 0.1394 | 98.0823 ± 32.7677 | 0.9253 ± 0.0336 |
| Data greedy | 0.9140 ± 0.0555 | 0.9192 ± 0.0455 | 0.0062 ± 0.0138 | 242.3122 ± 28.8291 | 0.2900 ± 0.0806 |
| Energy-data score | 0.8610 ± 0.0429 | 0.8777 ± 0.0286 | 0.0195 ± 0.0190 | 224.0821 ± 26.4720 | 0.2053 ± 0.0590 |

With equal rates no cluster's buffer fills within one lap, so the rate-aware tour adds no extra
visits and promises one period at every visit: its results are identical to the regular tour on
all 10 seeds (every metric, paired difference exactly 0). The test
`test_rate_aware_tour_is_the_tour_under_normal_load` checks this. The rate-aware tour therefore
costs nothing under normal load and only changes the route when some cluster would overflow.

## 8. P3 conclusion

The overloaded scenario was successfully calibrated:

- The regular tour experienced 16.14% aggregate overflow, exceeding the approximately 10% target.
- The rate-aware tour significantly reduced aggregate overflow to 10.34%.
- The paired comparison showed statistically significant improvement in raw PDR and overflow ratio.
- The results also reveal energy and meeting-success trade-offs.
- Under normal load the rate-aware tour is identical to the regular tour (§7a).

**Conclusion:** The P3 condition that the rate-aware tour should outperform the regular tour is satisfied for raw PDR and overflow under the calibrated overloaded scenario. The improvement is not universal across all metrics.

## 9. Reproduction

Run the five-policy experiment with:

```bash
python3 -m experiments.run_experiment configs/phase3_five_policy_overload.toml -j 8
python3 -m experiments.run_experiment configs/phase3_five_policy_normal.toml -j 8
```

Results: `results/phase3_five_policy_overload/runs.csv` and
`results/phase3_five_policy_normal/runs.csv` (one row per policy and seed).

The paired statistical analysis should be reproducible from `runs.csv`, matching policies by seed.

## 10. Scope

This document records only Prakruthi's P3 responsibility: overload calibration and comparison of the five classical routing policies.

It does not cover PPO training, RL evaluation, paper updates, demo updates or other team members' tasks.