# SPDX-License-Identifier: LGPL-2.0-or-later
"""Thread limits from the standards' formulas, against values printed in the standards' tables."""

import pytest

from protolathe.thread_limits import (
    METRIC_SIZES,
    UNIFIED_SIZES,
    NoSuchThread,
    blanks,
    classes,
    default_class,
    designation,
    is_special,
    limits,
    nearest_size,
    pitches,
    usual_pitch,
)

IN = 25.4


def inch(standard_size, tpi, fit):
    """A Unified thread's limits in inches: major, pitch diameter and minor, each (min, max)."""
    held = limits("Imperial", standard_size, IN / tpi, fit)
    return tuple(tuple(None if value is None else round(value / IN, 4) for value in pair)
                 for pair in (held.major, held.pitch_diameter, held.minor))


def metric(size, pitch, fit):
    held = limits("Metric", size, pitch, fit)
    return held.major, held.pitch_diameter, held.minor


def test_unified_external_threads():
    major, pitch_diameter, _ = inch("1", 8, "2A")
    assert (major, pitch_diameter) == ((0.9830, 0.9980), (0.9100, 0.9168))
    major, pitch_diameter, _ = inch("1", 8, "3A")
    assert (major, pitch_diameter) == ((0.9850, 1.0000), (0.9137, 0.9188))
    major, pitch_diameter, _ = inch("1/4", 20, "2A")
    assert (major, pitch_diameter) == ((0.2408, 0.2489), (0.2127, 0.2164))
    major, pitch_diameter, _ = inch("#2", 56, "2A")
    assert (major, pitch_diameter) == ((0.0813, 0.0854), (0.0717, 0.0738))
    # Class 1A has 2A's allowance, a pitch diameter tolerance half as wide again, and a wider major one.
    major, pitch_diameter, _ = inch("1/4", 20, "1A")
    assert (major, pitch_diameter) == ((0.2367, 0.2489), (0.2108, 0.2164))


def test_unified_internal_threads():
    major, pitch_diameter, minor = inch("1", 8, "2B")
    assert (major, pitch_diameter, minor) == ((1.0, None), (0.9188, 0.9276), (0.865, 0.890))
    _, pitch_diameter, minor = inch("1", 8, "3B")
    assert (pitch_diameter, minor) == ((0.9188, 0.9254), (0.865, 0.8797))
    _, pitch_diameter, minor = inch("1/4", 20, "3B")
    assert (pitch_diameter, minor) == ((0.2175, 0.2211), (0.196, 0.2067))
    _, pitch_diameter, minor = inch("#0", 80, "2B")
    assert (pitch_diameter, minor) == ((0.0519, 0.0542), (0.0465, 0.0514))


def test_a_unified_series_sets_the_engagement_its_tolerances_rest_on():
    # 9/16: 12 is coarse and 18 fine, on an engagement of one diameter; 24 is extra fine and 16 a
    # constant pitch, on nine pitches.
    assert inch("9/16", 12, "2A")[1] == (0.5016, 0.5068)
    assert inch("9/16", 18, "2A")[1] == (0.5205, 0.5250)
    assert inch("9/16", 24, "2A")[1] == (pytest.approx(0.5303, abs=0.00011), 0.5342)
    assert inch("9/16", 16, "2A")[1] == (0.5158, 0.5205)
    assert [designation("Imperial", "9/16", IN / tpi) for tpi in (12, 18, 24, 16, 14)] == [
        "9/16-12 UNC", "9/16-18 UNF", "9/16-24 UNEF", "9/16-16 UN", "9/16-14 UNS"]
    assert designation("Imperial", "#10", IN / 32) == "#10-32 UNF"
    assert designation("Imperial", "1", IN / 8) == "1-8 UNC"
    assert designation("Imperial", "2", IN / 4.5) == "2-4.5 UNC"


def test_metric_external_threads():
    assert metric("M10", 1.5, "6g") == ((9.732, 9.968), (8.862, 8.994), (pytest.approx(7.938, abs=5e-4), 8.344))
    assert metric("M10", 1.5, "4g6g")[:2] == ((9.732, 9.968), (8.909, 8.994))
    assert metric("M10", 1.5, "6h")[:2] == ((9.764, 10.0), (8.894, 9.026))
    assert metric("M10", 1.5, "4h")[:2] == ((9.850, 10.0), (8.941, 9.026))
    assert metric("M10", 1.5, "8g")[:2] == ((9.593, 9.968), (8.782, 8.994))
    assert metric("M8", 1.25, "6g")[:2] == ((7.760, 7.972), (7.042, 7.160))
    assert metric("M6", 1, "6g")[:2] == ((5.794, 5.974), (5.212, 5.324))
    assert metric("M24", 3, "6g")[:2] == ((23.577, 23.952), (21.803, 22.003))
    assert metric("M2", 0.4, "6g")[:2] == ((1.886, 1.981), (1.654, 1.721))
    assert metric("M64", 6, "6g")[:2] == ((63.320, 63.920), (59.743, 60.023))


def test_metric_internal_threads():
    assert metric("M10", 1.5, "6H") == ((10.0, None), (9.026, 9.206), (8.376, 8.676))
    assert metric("M10", 1.5, "5H")[1:] == ((9.026, 9.166), (8.376, 8.612))
    assert metric("M10", 1.5, "7H")[1:] == ((9.026, 9.250), (8.376, 8.751))
    assert metric("M10", 1.5, "6G") == ((10.032, None), (9.058, 9.238), (8.408, 8.708))
    assert metric("M6", 1, "6H")[1:] == ((5.350, 5.500), (4.917, 5.153))
    assert metric("M64", 6, "6H")[1:] == ((60.103, 60.478), (57.505, 58.305))
    assert metric("M200", 3, "6H")[1:] == ((198.051, 198.386), (196.752, 197.252))


def test_a_thread_the_standard_does_not_have():
    for size, pitch, fit in (("M4", 0.7, "8g"), ("M1.4", 0.3, "6H"), ("M10", 1.5, "2A"), ("M9.5", 1, "6g"),
                             ("M10", 0.1, "6g"), ("M10", 9, "6g"), (400.0, 4, "6g"), (0.5, 0.2, "6g")):
        with pytest.raises(NoSuchThread):
            limits("Metric", size, pitch, fit)
    with pytest.raises(NoSuchThread):
        limits("Imperial", "1", IN / 8, "6g")
    with pytest.raises(ValueError):
        limits("Whitworth", "1", IN / 8, "2A")


def test_a_special_unified_thread_has_the_formulas_on_nine_pitches():
    # 0.800-20 UNS: a diameter of no listed size. Its tolerance on the pitch diameter:
    # 0.0015 x cube root of 0.8 + 0.0015 x root of 9/20 + 0.015 x cube root of 1/20 squared = 0.0044.
    assert designation("Imperial", 0.8 * IN, IN / 20) == "0.8000-20 UNS"
    assert is_special("Imperial", 0.8 * IN, IN / 20) and is_special("Imperial", "1", IN / 14)
    assert not is_special("Imperial", "1", IN / 8) and not is_special("Imperial", 1.0 * IN, IN / 20)
    held = limits("Imperial", 0.8 * IN, IN / 20, "2A")
    assert [round(value / IN, 4) for value in held.major] == [0.7906, 0.7987]
    assert [round(value / IN, 4) for value in held.pitch_diameter] == [0.7618, 0.7662]
    # A typed pitch on a listed size is special too: 1-14 UNS.
    assert designation("Imperial", "1", IN / 14) == "1-14 UNS"
    low, high = limits("Imperial", "1", IN / 14, "2A").pitch_diameter
    assert round((high - low) / IN, 4) == 0.0053  # on nine pitches; on one diameter it would be 0.0056
    # A diameter that is a listed size's is that size.
    assert limits("Imperial", 1.0 * IN, IN / 8, "2A") == limits("Imperial", "1", IN / 8, "2A")


def test_a_special_metric_thread_has_the_formulas_the_tables_came_from():
    assert is_special("Metric", "M10", 3) and is_special("Metric", 13.0, 1.5) and not is_special("Metric", "M10", 1.5)
    assert designation("Metric", 13.0, 1.5) == "M13 x 1.5"
    # M13 is no listed size, but 1.5 on its diameter range is in the tables: the limits of M12 x 1.5, a mm up.
    listed, special = limits("Metric", "M12", 1.5, "6g"), limits("Metric", 13.0, 1.5, "6g")
    assert [round(a - b, 6) for a, b in zip(special.major + special.pitch_diameter,
                                            listed.major + listed.pitch_diameter, strict=True)] == [1.0] * 4
    # A pitch the tables do not give that range: 90 x P^0.4 x d^0.1, to the nearest preferred number.
    held = limits("Metric", "M10", 2, "6g")
    assert held.major == (9.682, 9.962)
    assert held.pitch_diameter == (pytest.approx(8.513), pytest.approx(8.663))  # 150 wide: 90 x 2^0.4 x 7.92^0.1
    # A pitch of no table at all: its deviation and tolerances come from the formulas as well.
    held = limits("Metric", "M10", 1.1, "6g")
    assert held.major == (pytest.approx(9.782), pytest.approx(9.972))  # g: 15 + 11 P = 27.1, so 28; 190 wide
    # Where the tables do have the cell, the formula lands on it or a preferred number beside it.
    assert limits("Metric", "M10", 1.5, "6g").pitch_diameter == (8.862, 8.994)


def test_the_size_a_diameter_is_nearest():
    assert nearest_size("Imperial", 0.437 * IN).name == "7/16"
    assert nearest_size("Imperial", 0.983 * IN).name == "1"
    assert nearest_size("Imperial", 0.182 * IN).name == "#10"
    assert nearest_size("Metric", 9.73).name == "M10"


def test_every_listed_thread_has_limits_in_order():
    """Each size at its pitches, in each class: min under max, and minor under pitch diameter under major."""
    count = 0
    for standard, listed in (("Imperial", UNIFIED_SIZES), ("Metric", METRIC_SIZES)):
        for size in listed:
            for pitch, _ in pitches(standard):
                if pitch > size.diameter / 4:
                    continue
                for internal in (False, True):
                    for fit in classes(standard, internal):
                        try:
                            held = limits(standard, size.name, pitch, fit)
                        except NoSuchThread:
                            continue
                        count += 1
                        assert held.minor[0] < held.minor[1] < held.pitch_diameter[1], (size.name, pitch, fit)
                        assert held.pitch_diameter[0] < held.pitch_diameter[1] < size.diameter + 0.2
                        assert held.major[0] <= size.diameter + 0.2
                        if not internal:
                            assert held.pitch_diameter[1] < held.major[0] < held.major[1] <= size.diameter
    assert count > 10000


def test_the_lists_the_panel_offers():
    assert [tpi for _, tpi in pitches("Imperial")][:5] == [80, 72, 64, 56, 48]
    assert (IN / 27, 27) in pitches("Imperial")
    assert [pitch for pitch, _ in pitches("Metric")][:3] == [0.2, 0.25, 0.3]
    assert usual_pitch("Imperial", 0.437 * IN) == pytest.approx(IN / 14)  # 7/16-14 UNC
    assert usual_pitch("Imperial", 0.058 * IN) == pytest.approx(IN / 80)  # #0-80 UNF: it has no coarse thread
    assert usual_pitch("Metric", 9.8) == 1.5
    assert usual_pitch("Metric", 150) == 6
    assert (default_class("Imperial"), default_class("Metric", internal=True)) == ("2A", "6H")


def test_what_a_diameter_is_a_blank_for():
    assert blanks(0.437 * IN, IN / 20) == [("7/16-20 UNF", ["3A"])]
    assert blanks(0.9905 * IN, IN / 8) == [("1-8 UNC", ["1A", "2A", "3A"])]
    assert blanks(0.9840 * IN, IN / 8) == [("1-8 UNC", ["1A", "2A"])]
    assert blanks(9.85, 1.5) == [("M10 x 1.5", ["4h", "4g6g", "6h", "6g", "8g"])]
    assert blanks(9.95, 1.5) == [("M10 x 1.5", ["4h", "4g6g", "6h", "6g", "8g"])]
    assert blanks(9.99, 1.5) == [("M10 x 1.5", ["4h", "6h"])]
    assert blanks(0.876 * IN, IN / 8, internal=True) == [("1-8 UNC", ["1B", "2B", "3B"])]
    assert blanks(8.5, 1.5, internal=True) == [("M10 x 1.5", ["5H", "6H", "7H", "6G"])]
    assert blanks(20.0, IN / 11.5) == []  # no standard has that pitch
    assert blanks(0.7 * IN, IN / 8) == []
    assert blanks(0.99 * IN, IN / 14) == []  # 1-14 is a special thread, and only listed ones are named


def test_a_bore_is_for_a_bigger_thread():
    # 1-8 UNC-2B is bored 0.865 to 0.890, 3/8-16 UNC-2B 0.307 to 0.321, M10 x 1.5 8.376 to 8.676.
    for standard, bore, name, pitch in (("Imperial", 0.876 * IN, "1", IN / 8), ("Imperial", 0.865 * IN, "1", IN / 8),
                                        ("Imperial", 0.890 * IN, "1", IN / 8), ("Imperial", 0.3125 * IN, "3/8", IN / 16),
                                        ("Metric", 8.5, "M10", 1.5)):
        assert nearest_size(standard, bore, internal=True).name == name  # taken as a coarse thread's
        assert nearest_size(standard, bore, pitch, internal=True).name == name
        assert usual_pitch(standard, bore, internal=True) == pytest.approx(pitch)
    assert nearest_size("Imperial", 0.922 * IN, IN / 12, internal=True).name == "1"  # 1-12 UNF
    assert nearest_size("Imperial", 0.900 * IN, IN / 8, internal=True).name == "1"  # bored too big, not 1-1/16 too small


def test_the_bore_of_a_thread_is_a_blank_for_it():
    assert ("1-8 UNC", ["1B", "2B", "3B"]) in blanks(0.876 * IN, IN / 8, internal=True)
