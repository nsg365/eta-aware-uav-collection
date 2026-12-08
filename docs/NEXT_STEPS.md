# Next steps: from course project to paper

Written 28 Nov 2026, after the course demo. Read this first when picking the project up again.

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

## 2. Is it publishable?

Not yet as a regular conference paper. A reviewer would say:

1. The proposed RL method ties a simple baseline (the tour), so the paper must be pitched around
   the wake rule and the "tour is near-optimal under promises" finding, with PPO as evidence.
2. The only learning baseline (Q-learning) is weak: small state, about 53k updates while its
   exploration was set to decay over 100k.
3. The wake rule is not compared with always-on and duty-cycled CHs in the final setting (the
   simulator has both wake modes, so this is cheap).
4. Agents were trained with the older noise; the retrain on 9–11 m/s
   (`configs/phase3_ppo_sir.toml`, §12 of the handoff) did not finish.

Realistic target: **IEEE WF-IoT 2027, deadline 1 March 2027** (has a UAV / advanced air mobility
track). Confirm the date on the official site. ICUAS '27 (5 Feb 2027) is possible but less on
topic.

## 3. Overloaded scenario: where PPO should beat the tour (decided 8 Dec 2026)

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
  the overflow penalty and a choice of promise length (0.5–1.5 × P). Simply detouring to full CHs,
  without shorter promises, lost badly in the small-buffer test (PDR 0.716 against 0.896).

### Tasks

RL work is done by Nihar. Classical algorithms and simulator work: Prakruthi first, Shreya second.

| # | Owner | Task | Needs |
|---|---|---|---|
| R1 | Nihar | **Done (8 Dec).** ns-3 reports overflow as the 8th bridge total; new reward weight `beta_o` (overflow penalty) and `fill_shaping` (potential-based shaping on estimated buffer fill) in `routing/env.py`; test `test_overflow_is_reported_and_penalised`; `docs/MDP.md` §4; training config `configs/phase3_ppo_overload.toml` (variants `A4P_ovf` and `A4P_ref`). Old models give the same results as before. | – |
| P1 | Prakruthi | **Different generation rates per cluster** in the simulator. New `[simulation]` settings for the share of fast clusters and their rate factor (fixed for the whole mission, drawn from their own random stream so every policy with the same seed gets the same fast clusters). Reuse `World::TrafficMultiplier` from the event bursts. Write each cluster's factor into `per_cluster.csv`. Off by default, with results unchanged when off (add a test like the burst one). | – |
| P2 | Prakruthi | **Rate-aware tour** (new classical baseline, `--routing=rate-aware-tour`). Follow the tour, but at a visit to a cluster whose estimated time to overflow, (B_max − estimated buffer) / estimated rate, is shorter than one lap, promise it a shorter return (for example 0.5 × P) and insert the extra visit when that promise is due. `RoutingPolicy::PromiseFactor()` already lets a policy choose the promise length. Reviewers will ask for this baseline. | P1 |
| P3 | Prakruthi | **Calibrate the scenario and check there is room to win.** Pick the share of fast clusters, their rate factor and the buffer size so that the tour loses at least about 10 % of the data to overflow while the total load is still within what the UAV can collect. Run tour, rate-aware tour, nearest feasible, data greedy and energy–data score on 10 networks (seeds 1–10, reduced noise). **If the rate-aware tour does not beat the tour, stop and rethink before any RL training.** | P1, P2 |
| S1 | Shreya | **Split the metric.** In `metrics.json` keep `data.pdr` (old definition, for comparison) and add `data.pdr_delivery` = delivered / (generated − overflow); keep `overflow` and `overflow_ratio`. Readings lost on the sensor–CH hop, at a dead CH or still buffered at the end stay in the denominator (they are delivery losses). Carry the new field through `analysis/aggregate.py` and `scripts/export_phase3_results.py`. | – |
| S2 | Shreya | **Wake-rule comparison**: always-on and duty-cycled CHs against the scheduled wake rule, with the reduced noise, in the normal and the overloaded scenario. | P1 for the overloaded part |
| S3 | Shreya | **Clean-up**: set the `uav_range_m` default in `configs/gaussian_hotspot.toml` and `clustering/topology.py` to 30 m (all our runs already use 30 m). | – |
| R2 | Nihar | Add P3's rate settings to `configs/phase3_ppo_overload.toml`; train `A4P_ovf` and `A4P_ref` (about 40 min each); tune `beta_o` and `fill_shaping`. | P1, P3 |
| R3 | Nihar | Evaluation config: normal and overloaded scenario, 10 held-out networks, PPO against tour, rate-aware tour, heuristics and Q-learning, paired CIs; report PDR (delivery), overflow loss and UAV energy. | R2, P2, S1 |
| R4 | Nihar | Update the paper, demo page and `results_phase3_ppo/`. | R3 |

Order: P1 first (everything depends on it); S1 and S3 in parallel at any time; then P2 and P3; then
R2 to R4. P1 and P2 change the simulator, so open one pull request per task and run
`python3 -m pytest -q` before asking for a merge.

### Risks

- The rate-aware tour may be about as good as PPO. PPO's value would then be that it learns this
  behaviour without it being designed by hand: still a valid claim, but a weaker one.
- "PPO beats the tour in overloaded cases" must be shown, not assumed; P3 tells us early whether
  the gain exists.

## 4. Other open items

1. **Retrain on the reduced noise** (`configs/phase3_ppo_sir.toml`, handoff §12): A1–A4P on
   100-sensor networks (about 35–40 min each), A4M on the full mix (3–4 h). Then rerun the
   Gaussian, CH-sweep and burst evaluations with the new models.
2. **A stronger learning baseline**: retrain Q-learning for its full schedule, and add one deep-RL
   method from a published UAV data-collection paper.
3. **Ablations A7–A9** (no backup CH, takeover on a missed meeting, no survey lap): switches exist
   (Thiaana, Phase 4); full runs still to do.
4. **Q-learning in `results_phase3_ppo/`**: its runs are in `results/qlearning_*` and on the demo
   page, but not yet in the exported tables and plots (`scripts/export_phase3_results.py`).

## 5. How to resume

```bash
cd wsn-uav && git pull
export PATH=/Library/Frameworks/Python.framework/Versions/3.14/bin:/opt/homebrew/bin:$PATH   # this Mac
(cd ../ns3-workspace/ns-3.47 && ./ns3 build wsn-uav)
python3 -m pytest -q                      # 50 tests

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
