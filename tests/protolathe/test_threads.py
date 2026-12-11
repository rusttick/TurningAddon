# SPDX-License-Identifier: LGPL-2.0-or-later
"""What a thread that stops in solid material needs beyond its end."""

import dataclasses
import math

import pytest

from protolathe.machine import SLX
from protolathe.threads import end_overrun, flank_reach

TAN_30 = math.tan(math.radians(30))
# A 60 degree insert with a 0.1 wide flat, reference point at the middle of the flat, 6 high.
INSERT = [(0, -0.05, 0, 0.05), (0, 0.05, 6, 0.05 + 6 * TAN_30), (6, 0.05 + 6 * TAN_30, 6, -0.05 - 6 * TAN_30),
          (6, -0.05 - 6 * TAN_30, 0, -0.05)]


def test_the_flank_reaches_as_far_as_the_thread_is_deep():
    assert flank_reach(INSERT, 1.3) == pytest.approx(0.05 + 1.3 * TAN_30)
    assert flank_reach(INSERT, 0.0) == pytest.approx(0.05)


def test_an_insert_shallower_than_the_thread_reaches_with_all_of_it():
    assert flank_reach(INSERT, 10.0) == pytest.approx(0.05 + 6 * TAN_30)


def test_only_the_chuck_side_counts():
    leaning = [(0, 0, 5, 3), (5, 3, 5, 0), (5, 0, 0, 0)]  # a tool that lies wholly on the tailstock side
    assert flank_reach(leaning, 2.0) == 0.0


def test_the_overrun_assumed_for_an_angled_infeed():
    # Not known for this control until machine round 3 D4: assumed, on the safe side.
    assert SLX.thread_infeed_overruns
    assert end_overrun(1.3, 29.5, SLX) == pytest.approx(1.3 * math.tan(math.radians(29.5)))
    assert end_overrun(1.3, 0.0, SLX) == 0.0
    assert end_overrun(1.3, 29.5, dataclasses.replace(SLX, thread_infeed_overruns=False)) == 0.0
