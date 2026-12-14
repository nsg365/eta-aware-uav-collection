"""Gymnasium environment: one episode = one ns-3 mission with --routing=external.

The ns-3 program flies the survey lap itself, then at every decision epoch writes one line on a
pipe (see ExternalPolicy in simulation/ns3/wsn-uav/routing-policy.h) and waits for the next
cluster id. This module turns that line into a fixed-size observation, an action mask and a
reward. docs/MDP.md is the specification; keep the two in sync.

Clusters are presented in slots sorted by flight time from the UAV (nearest first, the current
cluster last), padded to k_max slots (K_MAX = 40 unless a variant sets k_max). The action is a slot index, so one policy works across
topologies with different cluster counts.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import gymnasium as gym
import numpy as np

from clustering.topology import TopologyParams, build_topology, write_topology
from experiments.run_experiment import REPO, ns3_binary, sim_args

K_MAX = 40  # default slot count; old models were trained with it
SLOT_FEATURES = 13
GLOBAL_FEATURES = 3
TOTALS = 8  # delivered generated windows_missed retry_successes flight_s hover_s ch_wifi_J overflow
CLUSTER_FIELDS = 10  # meet_x meet_y buffer rate energy since until_promise missed never late_q

# Defaults of the ns-3 program (simulation/ns3/wsn-uav/config.h) that the env needs.
SIM_DEFAULTS = {
    "simTime": 7200.0, "readingRate": 0.1, "initialEnergy": 500.0, "uavSpeed": 10.0,
    "planSpeedFactor": 0.9, "hoverBudget": 3.0, "flightPower": 150.0, "hoverPower": 170.0,
    "wakeHalfWidth": 20.0, "wifiIdleCurrent": 0.10, "supplyVoltage": 3.0, "bufferCapacity": 2000,
}


@dataclass
class EnvSettings:
    """One PPO variant. `simulation` is passed to ns-3 as --key=value, like an experiment."""
    seeds: list[int]
    simulation: dict = field(default_factory=dict)
    topology_config: Path = REPO / "configs" / "default.toml"
    num_sensors: int = 100
    k_max: int = K_MAX          # observation slots; networks with more clusters cannot be run
    areas: tuple = ()           # training: field sizes [m] to draw networks from, at the density of
                                # num_sensors per area_m^2 of topology_config; () = topology_config as is
    networks: tuple = ()        # training: network types to draw from, each a dict with a "name" and
                                # [topology] overrides (e.g. num_sensors, deployment_mode); the seed
                                # picks one; () = topology_config as is
    scenarios: tuple = ()       # training: [simulation] overrides to draw from, one at random per
                                # episode (e.g. normal and overloaded); () = simulation as is
    risk_in_obs: bool = False   # A2+: lateness quantile per cluster in the observation
    beta_d: float = 1.0         # delivered data
    beta_e: float = 0.2         # UAV flight + hover energy
    beta_m: float = 1.0         # missed scheduled meetings
    beta_c: float = 0.0         # CH Wi-Fi energy (all CH-capable nodes)
    beta_r: float = 0.0         # A4: lateness risk of the chosen cluster
    beta_o: float = 0.0         # readings lost to full CH buffers (overflow), in data units
    promise_factors: tuple = (1.0,)  # promise lengths (x P) the policy may choose; (1,) = fixed
    shaping: bool = False       # potential-based shaping on promises that can no longer be kept
    fill_shaping: float = 0.0   # weight of potential-based shaping on estimated buffer fill
    teacher: str = "tour"       # warm-start teacher: "tour", or "double" (fast clusters twice per lap)
    gamma: float = 0.99         # discount per t0 seconds, used by the shaping term
    t0: float = 15.0
    cache: Path = REPO / "results" / "rl_cache"


def network_size(s: EnvSettings, seed: int) -> tuple[int, float | None]:
    """(sensors, field size) of a training network. With `areas`, the seed picks the field size
    and the sensor count keeps the density of the base layout, so cluster counts vary."""
    if not s.areas:
        return s.num_sensors, None
    area = float(s.areas[seed % len(s.areas)])
    base = TopologyParams.from_toml(s.topology_config).area_m
    return round(s.num_sensors * (area / base) ** 2), area


def ensure_topology(s: EnvSettings, seed: int) -> Path:
    """Phase 0 output for (num_sensors, seed), built once and shared by all env processes."""
    if s.networks:
        net = dict(s.networks[seed % len(s.networks)])
        size = net.pop("name")
        overrides = {"num_sensors": s.num_sensors, **net, "seed": seed}
    else:
        n, area = network_size(s, seed)
        size = f"n{n}" if area is None else f"n{n}_a{area:g}"
        overrides = {"num_sensors": n, "seed": seed, "area_m": area}
    out = s.cache / "topologies" / Path(s.topology_config).stem / size / f"s{seed}"
    if not (out / "clusters.csv").exists():
        p = TopologyParams.from_toml(s.topology_config, **overrides)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(dir=out.parent))
        write_topology(tmp, p, *build_topology(p))
        try:
            tmp.rename(out)
        except OSError:  # another process finished first
            pass
    return out


def promise_period(meet: np.ndarray, tour: np.ndarray, sim: dict) -> float:
    """P of UavApp::PromisePeriod: one tour lap at planSpeedFactor*uavSpeed plus hoverBudget."""
    pts = meet[tour]
    legs = np.linalg.norm(np.roll(pts, -1, axis=0) - pts, axis=1)
    return float(np.sum(legs / (sim["planSpeedFactor"] * sim["uavSpeed"]) + sim["hoverBudget"]))


def double_visit_plan(meet: np.ndarray, tour: np.ndarray, rate: np.ndarray, sim: dict,
                      P: float) -> tuple[list[int], np.ndarray]:
    """Teacher for the overloaded scenario: the tour, plus a second visit to every cluster whose
    buffer fills in less than one period (bufferCapacity / rate < P). The second visit goes on the
    cheapest tour edge 25-75 % of a lap after the first. Returns the visit sequence (one lap) and,
    for each position, the planned time until the same cluster is visited again, computed like P
    (legs at planSpeedFactor * uavSpeed plus hoverBudget per stop)."""
    T = [int(k) for k in tour]
    n = len(T)
    fast = set(np.flatnonzero(sim["bufferCapacity"] / np.maximum(rate, 1e-9) < P).tolist())
    dist = lambda a, b: float(np.linalg.norm(meet[a] - meet[b]))
    cum = np.concatenate([[0.0], np.cumsum([dist(T[i], T[(i + 1) % n]) for i in range(n)])])
    lap = cum[-1]
    extra: dict[int, list[int]] = {}
    for i, f in enumerate(T):
        if f not in fast:
            continue
        best = None
        for j in range(n):
            a, b = T[j], T[(j + 1) % n]
            if f in (a, b) or not 0.25 <= ((cum[j] - cum[i]) % lap) / lap <= 0.75:
                continue
            cost = dist(a, f) + dist(f, b) - dist(a, b)
            if best is None or cost < best[0]:
                best = (cost, j)
        if best:
            extra.setdefault(best[1], []).append(f)
    seq = [x for j in range(n) for x in [T[j], *extra.get(j, [])]]
    m = len(seq)
    leg = np.array([dist(seq[k], seq[(k + 1) % m]) for k in range(m)])
    v, hover = sim["planSpeedFactor"] * sim["uavSpeed"], sim["hoverBudget"]
    gaps = np.empty(m)
    for k in range(m):
        span = next(d for d in range(1, m + 1) if seq[(k + d) % m] == seq[k])
        gaps[k] = sum(leg[(k + d) % m] for d in range(span)) / v + span * hover
    return seq, gaps


def parse(line: str) -> tuple[str, dict]:
    head, totals, *rest = line.split("|")
    h = head.split()
    msg = {"totals": np.array(totals.split(), dtype=float)}
    if h[0] == "D":
        msg.update(now=float(h[1]), current=int(h[2]), x=float(h[3]), y=float(h[4]),
                   clusters=np.array(rest[0].split(), dtype=float).reshape(-1, CLUSTER_FIELDS))
    return h[0], msg


class WsnUavEnv(gym.Env):
    metadata = {"render_modes": []}

    def __init__(self, settings: EnvSettings, out_dir: Path | None = None):
        self.s = settings
        self.out_dir = out_dir  # keep metrics.json of every episode here (evaluation)
        self.observation_space = gym.spaces.Box(
            -np.inf, np.inf, (settings.k_max * SLOT_FEATURES + GLOBAL_FEATURES,), np.float32)
        self.nf = len(settings.promise_factors)
        self.action_space = gym.spaces.Discrete(settings.k_max * self.nf)
        self.proc: subprocess.Popen | None = None
        self.episode = 0
        self.scen: dict = {}  # this episode's scenario (EnvSettings.scenarios)
        self.seed_now = settings.seeds[0]

    # ---- episode control

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self._close()
        options = options or {}
        self.seed_now = int(options.get("seed", self.np_random.choice(self.s.seeds)))
        self.scen = (dict(self.s.scenarios[self.np_random.integers(len(self.s.scenarios))])
                     if self.s.scenarios else {})
        self._load_topology(Path(options["topology"]) if "topology" in options
                            else ensure_topology(self.s, self.seed_now))
        self._spawn(options.get("out"))
        kind, msg = self._read()
        if kind != "D":
            raise RuntimeError("mission ended before the survey lap finished; raise simTime")
        self.prev_totals = msg["totals"]
        self.episode += 1
        self.plan = None  # double-visit teacher, built on first use
        return self._observe(msg), {}

    def step(self, action):
        if not self.mask[int(action)]:
            raise ValueError(f"masked action {action}")
        slot, j = divmod(int(action), self.nf)
        cluster = int(self.slot_cluster[slot])
        risk = self._risk(self.last_msg, cluster) if self.s.beta_r else 0.0
        before = self.last_msg
        factor = self.s.promise_factors[j]
        if self.plan is not None:
            seq = self.plan[0]
            for d in range(2):  # the planned cluster, or the one after it if that was skipped
                if seq[(self.plan_pos + d) % len(seq)] == cluster:
                    self.plan_pos = (self.plan_pos + d + 1) % len(seq)
                    break
        self.fact.write(f"{cluster} {factor}\n" if self.nf > 1 else f"{cluster}\n")
        self.fact.flush()
        kind, msg = self._read()
        reward, parts = self._reward(msg["totals"])
        self.prev_totals = msg["totals"]
        if self.s.beta_r:
            reward -= self.s.beta_r * risk
            parts["risk"] = risk
        now = msg.get("now", self.sim["simTime"])
        parts["dt"] = now - before["now"]
        if self.s.shaping or self.s.fill_shaping:
            # F = gamma^(dt/t0) * Phi(s') - Phi(s), Phi in _potential. Potential-based, so it does
            # not change which policy is optimal (Ng et al. 1999): it charges a broken promise when
            # it becomes unavoidable, and (fill_shaping) rewards emptying nearly full buffers as
            # soon as it happens instead of only when overflow is avoided later.
            phi_after = 0.0 if kind == "E" else self._potential(msg)
            f = self.s.gamma ** (parts["dt"] / self.s.t0) * phi_after - self._potential(before)
            reward += f
            parts["shaping"] = f
        if kind == "E":
            self._finish()
            return np.zeros(self.observation_space.shape, np.float32), reward, True, False, parts
        return self._observe(msg), reward, False, False, parts

    def action_masks(self) -> np.ndarray:
        return self.mask.copy()

    def expert_action(self) -> int:
        """Action of the warm-start teacher. "tour": the successor of the current cluster in tour
        order, with the standard promise (1 x P). "double": the next stop of double_visit_plan,
        promising the planned time until the next visit (nearest allowed promise length)."""
        cur = self.last_msg["current"]
        if self.s.teacher == "double":
            return self._plan_action(cur)
        return self.tour_action()

    def tour_action(self) -> int:
        """The tour's choice here: the successor of the current cluster, promising 1 x P."""
        cur = self.last_msg["current"]
        target = self.tour[0] if cur < 0 else self.tour_next[cur]
        slot = int(np.flatnonzero(self.slot_cluster == target)[0])
        return slot * self.nf + list(self.s.promise_factors).index(1.0)

    def overflow_expected(self) -> bool:
        """True if some cluster's buffer fills in less than one period at its estimated rate
        (bufferCapacity / rate < P), the test double_visit_plan uses to add a second visit."""
        rate = self.last_msg["clusters"][:, 3]
        return bool(np.any(self.sim["bufferCapacity"] / np.maximum(rate, 1e-9) < self.P))

    def _plan_action(self, cur: int) -> int:
        if self.plan is None:
            rate = self.last_msg["clusters"][:, 3]
            self.plan = double_visit_plan(self.meet, self.tour, rate, self.sim, self.P)
            seq = self.plan[0]
            self.plan_pos = (seq.index(cur) + 1) % len(seq) if cur >= 0 else 0
        seq, gaps = self.plan
        k = self.plan_pos
        if seq[k] == cur:
            k = (k + 1) % len(seq)
        slot = int(np.flatnonzero(self.slot_cluster == seq[k])[0])
        j = int(np.argmin(np.abs(np.asarray(self.s.promise_factors) - gaps[k] / self.P)))
        return slot * self.nf + j

    def close(self):
        self._close()

    # ---- ns-3 process

    def _load_topology(self, topo: Path) -> None:
        self.topo = topo
        c = np.genfromtxt(topo / "clusters.csv", delimiter=",", names=True)
        self.meet = np.column_stack([c["meet_x"], c["meet_y"]])
        tour = np.empty(len(c), dtype=int)
        tour[c["tour_index"].astype(int)] = c["cluster_id"].astype(int)
        self.K = len(c)
        self.tour = tour
        self.tour_next = np.empty(self.K, dtype=int)
        self.tour_next[tour] = np.roll(tour, -1)
        if self.K > self.s.k_max:
            raise ValueError(f"{self.K} clusters > k_max={self.s.k_max}")
        n = sum(1 for _ in open(topo / "nodes.csv")) - 1
        self.sim = {**SIM_DEFAULTS, **self.s.simulation, **self.scen}
        self.P = promise_period(self.meet, tour, self.sim)
        self.span = float(np.abs(self.meet).max()) or 1.0
        # Readings generated network-wide during one average stop: the data scale.
        self.d_scale = n * self.sim["readingRate"] * self.P / self.K
        self.e_scale = self.sim["hoverPower"] * self.P / self.K
        # Energy of one CH listening through one fixed scheduled window (2 w idle).
        self.c_scale = (2 * self.sim["wakeHalfWidth"] * self.sim["wifiIdleCurrent"]
                        * self.sim["supplyVoltage"])

    def _spawn(self, out: Path | None) -> None:
        obs_r, obs_w = os.pipe()
        act_r, act_w = os.pipe()
        if out is None:
            out = self.out_dir / f"s{self.seed_now}" if self.out_dir else \
                self.s.cache / "episodes" / f"pid{os.getpid()}"
        sim = {**self.s.simulation, **self.scen, "routing": "external", "seed": self.seed_now,
               "topologyDir": str(self.topo), "outDir": str(out),
               "bridgeFdIn": act_r, "bridgeFdOut": obs_w}
        self.log = tempfile.NamedTemporaryFile("w+", prefix="wsn-uav-", suffix=".log", delete=False)
        self.proc = subprocess.Popen([str(ns3_binary())] + sim_args(sim), cwd=REPO,
                                     pass_fds=(act_r, obs_w), stdout=self.log, stderr=self.log)
        os.close(obs_w)
        os.close(act_r)
        self.fobs = os.fdopen(obs_r, "r")
        self.fact = os.fdopen(act_w, "w")

    def _read(self) -> tuple[str, dict]:
        line = self.fobs.readline()
        if not line:
            self.proc.wait()
            self.log.seek(0)
            raise RuntimeError(f"ns-3 exited ({self.proc.returncode}):\n{self.log.read()[-2000:]}")
        return parse(line)

    def _finish(self) -> None:
        self.fact.close()
        self.fobs.close()
        if self.proc.wait() != 0:
            self.log.seek(0)
            raise RuntimeError(f"ns-3 failed ({self.proc.returncode}):\n{self.log.read()[-2000:]}")
        self._close()

    def _close(self) -> None:
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.kill()
                self.proc.wait()
            for f in (self.fact, self.fobs, self.log):
                try:
                    f.close()
                except OSError:
                    pass
            os.unlink(self.log.name)
            self.proc = None

    # ---- MDP (docs/MDP.md)

    def _observe(self, msg: dict) -> np.ndarray:
        self.last_msg = msg
        now, x, y, cur = msg["now"], msg["x"], msg["y"], msg["current"]
        cl = msg["clusters"]
        travel = np.hypot(cl[:, 0] - x, cl[:, 1] - y) / self.sim["uavSpeed"]
        is_cur = np.arange(self.K) == cur
        order = np.lexsort((travel, is_cur))  # nearest first, current cluster last
        self.slot_cluster = np.full(self.s.k_max, -1)
        self.slot_cluster[:self.K] = order
        slot_mask = np.zeros(self.s.k_max, bool)
        slot_mask[:self.K] = ~is_cur[order]
        self.mask = np.repeat(slot_mask, self.nf)  # action = slot * nf + promise-factor index

        P = self.P
        never = cl[:, 8] > 0.5
        promised = cl[:, 6] >= 0
        slack = np.where(promised, cl[:, 6] - travel, 0.0)
        f = np.zeros((self.s.k_max, SLOT_FEATURES), np.float32)
        f[:self.K] = np.column_stack([
            np.ones(self.K),
            travel / P,
            (cl[:, 0] - x) / self.span,
            (cl[:, 1] - y) / self.span,
            np.minimum(cl[:, 2] / self.d_scale, 5.0),
            cl[:, 3] * P / self.d_scale,
            np.where(never, 1.0, cl[:, 4] / self.sim["initialEnergy"]),
            np.minimum(np.where(never, now, cl[:, 5]) / P, 5.0),
            promised,
            np.clip(slack / P, -2.0, 2.0),
            np.minimum(cl[:, 7] / 5.0, 1.0),
            never,
            cl[:, 9] / P if self.s.risk_in_obs else np.zeros(self.K),
        ])[order]
        g = np.array([now / self.sim["simTime"], x / self.span, y / self.span], np.float32)
        return np.concatenate([f.ravel(), g])

    def _reward(self, totals: np.ndarray) -> tuple[float, dict]:
        d = totals - self.prev_totals
        data = d[0] / self.d_scale
        uav = (d[4] * self.sim["flightPower"] + d[5] * self.sim["hoverPower"]) / self.e_scale
        missed = d[2]
        ch = d[6] / self.c_scale
        overflow = d[7] / self.d_scale
        r = (self.s.beta_d * data - self.s.beta_e * uav - self.s.beta_m * missed
             - self.s.beta_c * ch - self.s.beta_o * overflow)
        return float(r), {"data": data, "uav_energy": uav, "missed": missed, "ch_energy": ch,
                          "overflow": overflow}

    def _late_width(self, cl: np.ndarray) -> np.ndarray:
        return cl[:, 9] if self.sim.get("adaptiveWindow", True) else \
            np.full(len(cl), self.sim["wakeHalfWidth"])

    def _potential(self, msg: dict) -> float:
        """Sum of two terms, each on only when switched on:
        shaping: -beta_m x number of outstanding promises the UAV can no longer keep even by
        flying straight there now (arrival after the end of the CH's listening window);
        fill_shaping: -fill_shaping x sum over clusters of (estimated buffer / B_max)^2, so
        emptying a nearly full buffer raises the potential far more than emptying a light one.
        Both use only UAV-side estimates."""
        cl = msg["clusters"]
        phi = 0.0
        if self.s.shaping:
            travel = np.hypot(cl[:, 0] - msg["x"], cl[:, 1] - msg["y"]) / self.sim["uavSpeed"]
            lost = (cl[:, 6] >= 0) & (travel > cl[:, 6] + self._late_width(cl))
            phi -= self.s.beta_m * float(lost.sum())
        if self.s.fill_shaping:
            fill = np.clip(cl[:, 2] / self.sim["bufferCapacity"], 0.0, 1.0)
            phi -= self.s.fill_shaping * float(np.sum(fill ** 2))
        return phi

    def _risk(self, msg: dict, k: int) -> float:
        """Lateness risk of flying to cluster k now (eq. 30 in spirit): how far a pessimistic
        arrival (flight time + lateness quantile) would fall after the end of k's listening
        window, in units of P. 0 if k has no outstanding promise. Uses only UAV-side estimates.
        With the adaptive window the late width is that same quantile, so this is the nominal
        lateness beyond the promise; with the fixed window it is the quantile beyond +w."""
        c = msg["clusters"][k]
        if c[6] < 0:
            return 0.0
        travel = np.hypot(c[0] - msg["x"], c[1] - msg["y"]) / self.sim["uavSpeed"]
        late_width = c[9] if self.sim.get("adaptiveWindow", True) else self.sim["wakeHalfWidth"]
        return float(max(0.0, travel + c[9] - (c[6] + late_width)) / self.P)


def make_env(settings: EnvSettings, rank: int = 0, out_dir: Path | None = None):
    def _init():
        return WsnUavEnv(settings, out_dir)
    return _init
