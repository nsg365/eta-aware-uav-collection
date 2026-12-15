# Next steps: from course project to paper

Written 28 Nov 2026, after the course demo; updated 13 Dec 2026 with the overloaded-scenario
results (§2). Read this first when picking the project up again.

## 1. Where things stand

The course project is finished: simulator (Phase 1), baselines and wake rule (Phase 2), PPO
(Phase 3) and evaluation (Phase 4) are on `main`.

Main result: PPO matches the shortest tour (PDR 0.973 vs 0.972 on ten unseen networks, no paired
difference significant) and beats every heuristic (data greedy 0.907) and a tabular Q-learning
baseline adapted from Bouhamed et al. 2020 (0.718). One model trained on 100-sensor networks
transfers to hotspot networks with up to 2000 sensors and 20 clusters. In every case built to
favour leaving the tour (small buffers, event bursts), a trained agent either follows the tour or
does worse, because every detour breaks promises made to other clusters.

| What | Where |
|---|---|
| All Phase 3 results and reasoning | `docs/handoff/phase3.md` (§1–14) |
| RL result tables and plots | `results_phase3_ppo/README.md` |
| Phase 4 robustness results | `results_phase4/` |
| Paper draft | `paper/` (build: `cd paper && tectonic main.tex`) |
| Demo page | `demo/phase3/` (build: `python3 demo/phase3/build.py`, needs `results/`) |

## 2. Overloaded scenario: where PPO should beat the tour (decided 8 Dec 2026)

### What sir asked for

In a meeting about why RL does not beat the tour, sir made three points:

1. **Split the metric.** Packet delivery means readings sent from the CH to the UAV. A reading lost
   because a CH buffer was full is not a delivery loss; it is a separate metric, the overflow
   loss. Report both.
2. **Penalise overflow in the reward**, so the UAV learns to go to a CH that is about to overflow,
   even if that costs more flight energy. That is acceptable.
3. **Give clusters different generation rates.** With equal rates the shortest tour is close to
   optimal (our results so far). If a far cluster generates much faster than the others, the tour
   still visits it once per lap and it overflows every lap; a learned policy can visit it more
   often.

The claim to test: *in normal conditions PPO matches the tour, which is near-optimal; in
overloaded conditions PPO beats it, at the cost of more UAV energy.*

### Why this can work where the earlier tests did not

- With fixed (not bursty) rates, the UAV learns each cluster's rate within the first lap; the
  estimated rate and buffer are already in its observation. The information problem that stopped
  PPO under bursts goes away.
- A CH sleeps until its promised time, so the UAV cannot just arrive early. To visit a fast cluster
  twice per lap it must promise it a shorter return at each visit. The agent therefore needs both
  the overflow penalty and a choice of promise length. Simply detouring to full CHs, without
  shorter promises, lost badly in the small-buffer test (PDR 0.716 against 0.896). The results
  below show that four promise lengths (0.5–1.5 × P) are too coarse; 35 lengths in 0.05 × P steps
  work.

### Tasks

RL work is done by Nihar. Classical algorithms and simulator work: Prakruthi first, Shreya second.
Writing up and presenting the results (paper, demo page, results tables, ablation runs): Thiaana.

| # | Owner | Task | Needs |
|---|---|---|---|
| R1 | Nihar | **Done (8 Dec).** ns-3 reports overflow as the 8th bridge total; new reward weight `beta_o` (overflow penalty) and `fill_shaping` (potential-based shaping on estimated buffer fill) in `routing/env.py`; test `test_overflow_is_reported_and_penalised`; `docs/MDP.md` §4; training config `configs/phase3_ppo_overload.toml` (variants `A4P_ovf` and `A4P_ref`). Old models give the same results as before. | – |
| P1 | Prakruthi | **Done (merged, PR #15).** **Different generation rates per cluster** in the simulator. New `[simulation]` settings for the share of fast clusters and their rate factor (fixed for the whole mission, drawn from their own random stream so every policy with the same seed gets the same fast clusters). Reuse `World::TrafficMultiplier` from the event bursts. Write each cluster's factor into `per_cluster.csv`. Off by default, with results unchanged when off (add a test like the burst one). | – |
| P2 | Prakruthi | **Changed (13 Dec): planned double-visit cycle.** The first version (detour when a promise is due) loses to the tour, like every unplanned detour rule we tried (9–15 PDR points worse). The version that works plans the detours: the tour plus a second visit to every cluster whose buffer fills in less than one lap (bufferCapacity / estimated rate < P), on the cheapest tour edge 25–75 % of the way round, each visit promising the planned time until the next one. Python version: `double_visit_plan` in `routing/env.py`. Prakruthi's C++ port gives the same numbers (PDR 0.877 against 0.821, overflow 9.9 % against 15.6 %, 93.8 % on time); identical to the tour under normal load (test and `docs/handoff/p3_classical_overload.md` §7a). Original task: **Rate-aware tour** (new classical baseline, `--routing=rate-aware-tour`). Follow the tour, but at a visit to a cluster whose estimated time to overflow, (B_max − estimated buffer) / estimated rate, is shorter than one lap, promise it a shorter return (for example 0.5 × P) and insert the extra visit when that promise is due. `RoutingPolicy::PromiseFactor()` already lets a policy choose the promise length. Reviewers will ask for this baseline. | P1 |
| P3 | Prakruthi | **Done** (`docs/handoff/p3_classical_overload.md`). Final values: 20 % fast clusters at 5× rate, buffer 600 readings (tour loses 15.6 % to overflow); the RL runs already use them. **Calibrate the scenario and check there is room to win.** Pick the share of fast clusters, their rate factor and the buffer size so that the tour loses at least about 10 % of the data to overflow while the total load is still within what the UAV can collect. Run tour, rate-aware tour, nearest feasible, data greedy and energy–data score on 10 networks (seeds 1–10, reduced noise). **If the rate-aware tour does not beat the tour, stop and rethink before any RL training.** | P1, P2 |
| S1 | Shreya | **Done (merged, PR #16).** **Split the metric.** In `metrics.json` keep `data.pdr` (old definition, for comparison) and add `data.pdr_delivery` = delivered / (generated − overflow); keep `overflow` and `overflow_ratio`. Readings lost on the sensor–CH hop, at a dead CH or still buffered at the end stay in the denominator (they are delivery losses). Carry the new field through `analysis/aggregate.py` and `scripts/export_phase3_results.py`. | – |
| S2 | Shreya | **Done (merged, PR #16)**, results in `docs/S1_S2_S3_RESULTS.md`. **Wake-rule comparison**: always-on and duty-cycled CHs against the scheduled wake rule, with the reduced noise, in the normal and the overloaded scenario. | P1 for the overloaded part |
| S3 | Shreya | **Done (merged, PR #16).** **Clean-up**: set the `uav_range_m` default in `configs/gaussian_hotspot.toml` and `clustering/topology.py` to 30 m (all our runs already use 30 m). | – |
| R2 | Nihar | **Done on the provisional values**, see the results below; to repeat once P3 fixes the values. Add P3's rate settings to `configs/phase3_ppo_overload.toml`; train `A4P_ovf` and `A4P_ref` (about 40 min each); tune `beta_o` and `fill_shaping`. | P1, P3 |
| R3 | Nihar | **Done (14 Dec)**: `configs/phase3_overload_final.toml`, tables with `python3 scripts/overload_tables.py` (writes `results/phase3_overload_final/tables.md`); headline in the results section below. Development runs: `configs/phase3_overload_eval.toml`. Evaluation config: normal and overloaded scenario, 10 held-out networks, PPO against tour, rate-aware tour, heuristics and Q-learning, paired CIs; report PDR (delivery), overflow loss and UAV energy. | R2, P2, S1 |
| T1 | Thiaana | Update the paper (`paper/`), the demo page (`demo/phase3/`) and `results_phase3_ppo/` with the overloaded-scenario results: new tables and figures, delivery PDR and overflow loss reported separately, the claim "matches the tour in normal conditions, beats it when overloaded" only as far as R3 supports it. | R3 |
| T2 | Thiaana | Statistics and figures for R3: paired differences with CIs for delivery PDR, overflow loss and UAV energy, normal against overloaded scenario, in the style of `results_phase4/`. | R3 |
| T3 | Thiaana | **Ablations A7–A9** (no backup CH, takeover on a missed meeting, no survey lap): the switches exist (Phase 4); run them on 10 networks with the reduced noise and add them to `results_phase4/`. | – |
| T4 | Thiaana | **Q-learning in `results_phase3_ppo/`**: its runs are in `results/qlearning_*` and on the demo page, but not in the exported tables and plots; add it to `scripts/export_phase3_results.py`. | – |

Order: P1 first (everything depends on it); S1, S3, T3 and T4 in parallel at any time; then P2 and
P3; then R2 and R3; then T1 and T2. P1 and P2 change the simulator, so open one pull request per task and run
`python3 -m pytest -q` before asking for a merge.

### Results so far (provisional scenario, 10 held-out networks)

PDR is the old definition (delivered / generated); overflow is the share of readings lost to full
buffers. CH energy is the total CH Wi-Fi energy per run.

| Policy | Normal PDR | Overloaded PDR | Overflow | On time | CH energy |
|---|---|---|---|---|---|
| Tour | 0.974 | 0.821 | 15.6 % | 100 % | 0.46 kJ |
| Planned double-visit cycle (P2) | 0.974 (is the tour) | 0.877 | 9.9 % | 93 % | 1.3 kJ |
| PPO warm-started from the tour (`A4P_ovf`, `A4P_ovf2`, `A4P_ovf3`) | 0.974 | 0.821 | 15.6 % | 100 % | 0.47 kJ |
| PPO from the planned cycle, β_m 1, β_c 0.25 (`A4P_mix`) | 0.955 | 0.931 | 3.2 % | 68 % | 5.2 kJ |
| as above, β_m 1.25, β_c 0.4 (`A4P_mix_m125`) | 0.961 | 0.880 | 8.8 % | 80 % | 3.2 kJ |
| as above, β_m 1.5, β_c 0.5 (`A4P_mix_m15`) | 0.974 | 0.845 | 11.4 % | 77 % | 3.7 kJ |
| as above, β_m 2, β_c 1 (`A4P_mix_c`) | 0.963 | 0.797 | 17.1 % | 91 % | 1.5 kJ |

On-time and CH-energy columns are for the overloaded case. What we learned:

1. **Started from the tour, PPO stays on the tour**, with or without the overflow penalty, finer
   promise lengths, a pull towards the tour that ends early, or 1M training steps. Every small
   change from the tour is worse (a detour breaks the promises made to other clusters), so PPO
   never reaches a better plan that needs many changes at once.
2. **Started from the planned cycle (`teacher = "double"`), PPO beats the tour when overloaded**,
   by up to 11 PDR points, mostly by cutting overflow. The price is missed meetings and CH energy:
   at the largest gain each primary CH uses about a third of its battery in 2 h (tour: 3 %).
   Raising the penalties for missed meetings (β_m) and CH energy (β_c) trades gain for fewer missed
   meetings, which gives a curve for the paper.
3. **Under normal load PPO does not yet match the tour while keeping the gain.** Training on a mix
   of normal and overloaded episodes (`scenarios`) was not enough; keeping a weak pull towards the
   teacher (`bc_floor` 0.3) matched the tour under normal load but lost the overloaded gain.
4. **The gains hold over three training seeds** (0, 1, 2; `--seed`), PDR minus tour, mean ±
   standard deviation over seeds:

   | Setting | Overloaded | On time | CH energy | Normal |
   |---|---|---|---|---|
   | `A4P_mix` | +10.3 ± 0.6 points (wins on all 30 network–seed pairs) | 71 % | 4.8 kJ | −2.6 ± 0.8 |
   | `A4P_mix_m125` | +7.4 ± 1.7 points (29 of 30) | 77 % | 3.7 kJ | −1.6 ± 0.3 |

   The loss under normal load is just as consistent (every network, every seed).

**Final evaluation (R3, 14 Dec).** In evaluation the PPO policies now fly the tour unless, after
the survey lap, some cluster's buffer fills in less than one period (`gate = "overflow"` in
`routing/evaluate.py`, the same test as the planned cycle); this is part of the method and is
reported as such. P3's final values are the ones used throughout, so no retraining was needed.

| Policy | Normal: PDR − tour | Overloaded: PDR − tour | On time | Primary CH energy |
|---|---|---|---|---|
| Rate-aware tour (planned cycle) | 0.00 (is the tour) | +5.5 ± 2.8 (9/10) | 93 % | 45 J |
| PPO `A4P_mix` + gate, 3 seeds | 0.00 (is the tour) | **+10.3 ± 2.4** (10/10) | 71 % | 156 J |
| PPO `A4P_mix_m125` + gate, 3 seeds | 0.00 (is the tour) | +7.4 ± 2.5 (10/10) | 77 % | 124 J |
| Phase 3 PPO A4 (from the tour) | −0.5 | −1.6 | 91 % | 57 J |
| Tour | — | — | 100 % | 16 J |

(± is the 95 % interval over the 10 networks; on-time and CH energy are for the overloaded case.)
So the claim holds: the same as the tour under normal load, better when overloaded. The price is
CH energy and missed meetings, not UAV energy (UAV energy is about 1 % lower than the tour's).
Next: T1 and T2 (Thiaana) from these tables.

### Risks

- The planned double-visit cycle is a strong classical baseline: +5.5 points at 93 % on time and
  1.3 kJ. PPO at the same gain (`A4P_mix_m125`) misses more meetings and uses more CH energy.
  Reviewers will compare the two, so PPO has to beat the planned cycle at equal cost, or be
  presented as learning to improve on it.
- "PPO beats the tour in overloaded cases" must be shown, not assumed; P3 tells us early whether
  the gain exists.

## 3. Other open items

1. **Retrain on the reduced noise** (Nihar) (`configs/phase3_ppo_sir.toml`, handoff §12): A1–A4P on
   100-sensor networks (about 35–40 min each), A4M on the full mix (3–4 h). Then rerun the
   Gaussian, CH-sweep and burst evaluations with the new models.
2. **A stronger learning baseline** (Nihar): retrain Q-learning for its full schedule, and add one deep-RL
   method from a published UAV data-collection paper.

## 4. How to resume

```bash
cd wsn-uav && git pull
export PATH=/Library/Frameworks/Python.framework/Versions/3.14/bin:/opt/homebrew/bin:$PATH   # this Mac
(cd ../ns3-workspace/ns-3.47 && ./ns3 build wsn-uav)
python3 -m pytest -q                      # 59 tests

# regenerate the results the demo page and paper read (git-ignored), about 1 h in total
python3 -m experiments.run_experiment configs/phase3_eval.toml -j 8
python3 -m analysis.aggregate results/phase3_eval/runs.csv
python3 -m experiments.run_experiment configs/phase3_gaussian_scaling.toml -j 8
for t in 05 10 15 20; do python3 -m experiments.run_experiment configs/phase3_ch_sweep_$t.toml -j 8; done
python3 -m experiments.run_experiment configs/phase3_bursts_eval.toml -j 8
for f in configs/qlearning/*.toml; do python3 -m experiments.run_experiment $f -j 8; done
python3 demo/phase3/build.py
```

Team rules that still apply: work on a branch and open a pull request, never push to `main`.
