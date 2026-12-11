"""Double-visit teacher (routing/env.py double_visit_plan): no ns-3 needed."""

import numpy as np
import pytest

from routing.env import double_visit_plan, promise_period

SIM = {"bufferCapacity": 600, "planSpeedFactor": 0.9, "uavSpeed": 10.0, "hoverBudget": 3.0}
# Eight meeting points on a 400 m square, visited in this order.
MEET = np.array([[0, 0], [200, 0], [400, 0], [400, 200], [400, 400], [200, 400], [0, 400], [0, 200]],
                float)
TOUR = np.arange(8)


def test_equal_rates_give_the_tour():
    P = promise_period(MEET, TOUR, SIM)
    seq, gaps = double_visit_plan(MEET, TOUR, np.full(8, 0.5), SIM, P)
    assert seq == list(TOUR)
    assert gaps == pytest.approx(np.full(8, P))


def test_fast_cluster_is_visited_twice():
    P = promise_period(MEET, TOUR, SIM)
    rate = np.full(8, 0.5)
    rate[0] = 2 * SIM["bufferCapacity"] / P  # fills in half a period
    seq, gaps = double_visit_plan(MEET, TOUR, rate, SIM, P)
    assert seq.count(0) == 2 and all(seq.count(k) == 1 for k in range(1, 8))
    # The two gaps of the fast cluster add up to one lap of the new sequence, and both are
    # shorter than P; every other cluster waits one whole lap, which is now longer than P.
    lap = gaps[seq.index(1)]
    first, second = [k for k, c in enumerate(seq) if c == 0]
    assert gaps[first] + gaps[second] == pytest.approx(lap)
    assert lap > P
    assert max(gaps[first], gaps[second]) < P
    # The second visit is on an edge 25-75 % of the way round the tour (by distance).
    assert seq[second - 1] in (2, 3, 4, 5, 6)
