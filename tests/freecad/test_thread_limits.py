# SPDX-License-Identifier: LGPL-2.0-or-later
"""The thread formulas against the thread tables FreeCAD ships with its CAM workbench.

Those tables print the standards' values for about 600 threads. The formulas must give the
same, to the tables' last place, for every one of them the standards hold. The rows listed
here are wrong in FreeCAD's tables, each for the reason given.
"""

import csv
import os
import unittest

import Path

from protolathe.thread_limits import NoSuchThread, is_special, limits

IN = 25.4
TABLES = os.path.join(os.path.dirname(os.path.dirname(Path.__file__)), "Data", "Threads")  # in the CAM workbench
FAULTY = {
    ("imperial-external-2A", "9/16-14"): "major diameter 0.5510 to 0.5507",
    ("imperial-external-2A", "2-6"): "holds the values of 2-4.5",
    ("imperial-external-3A", "9/16-12"): "a copy of the 2A row",
    ("imperial-internal-2B", "1/4-20"): "largest pitch diameter is class 1B's",
    ("imperial-internal-3B", "1/4-20"): "largest pitch diameter cut short to 0.22",
    ("metric-external-6G", "M5.5 x 0.5"): "pitch diameter tolerance of no diameter range",
    ("metric-external-4G6G", "M5.5 x 0.5"): "pitch diameter tolerance of no diameter range",
    ("metric-external-6G", "M33 x 3.5"): "the deviation of pitch 1.5",
    ("metric-external-4G6G", "M33 x 3.5"): "the deviation of pitch 1.5",
    ("metric-external-6G", "M35 x 1.5"): "smallest minor diameter 33.92 for 32.92",
    ("metric-external-6G", "M52 x 5"): "pitch diameter tolerance of the range below",
    ("metric-external-4G6G", "M52 x 5"): "pitch diameter tolerance of the range below",
    ("metric-external-4G6G", "M11 x 1.5"): "pitch diameter tolerance 83, not a preferred number",
    ("metric-external-4G6G", "M22 x 2.5"): "pitch diameter tolerance 100 for 106",
    ("metric-external-4G6G", "M24 x 3"): "major diameter tolerance 395 for 375",
    ("metric-external-4G6G", "M27 x 2"): "largest major diameter 29.962 for 26.962",
}


def unified_size(name):
    """FreeCAD's name of a Unified thread as this module's size and threads per inch."""
    size, tpi = name.rsplit("-", 1)
    if size[:2] in ("11", "13") and "/" in size:  # 1-1/8 is written 11/8
        size = "1-" + size[1:]
    if size.isdigit() and not (int(size) <= 2 and float(tpi) <= 12):  # a number size, not 1 or 2 inches
        size = "#" + size
    return size, float(tpi)


class FreeCADTablesTest(unittest.TestCase):
    def test_the_formulas_give_what_the_tables_print(self):
        checked, outside, off = 0, 0, set()
        for table in ("imperial-external-2A", "imperial-external-3A", "imperial-internal-2B", "imperial-internal-3B",
                      "metric-external-6G", "metric-external-4G6G", "metric-internal-6H"):
            inch, internal = table.startswith("imperial"), "internal" in table
            with open(os.path.join(TABLES, table + ".csv"), encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            for row in rows:
                name = row["name"].strip()
                try:
                    if inch:
                        size, tpi = unified_size(name)
                        held, unit, last_place = limits("Imperial", size, IN / tpi, row["class"]), IN, 0.00011
                    else:
                        fit = {"6G": "6g", "4G6G": "4g6g", "6H": "6H"}[row["tol"]]
                        size, pitch = name.split()[0], float(row["pitch"])
                        if is_special("Metric", size, pitch):  # not in ISO 965's tables: M10 x 1.12, M16 x 1.6
                            raise NoSuchThread(name)
                        held, unit, last_place = limits("Metric", size, pitch, fit), 1, 0.0011
                except NoSuchThread:  # nor a size of the standard at all: M1.7 x 0.35
                    outside += 1
                    continue
                values = {"dPitchMin": held.pitch_diameter[0], "dPitchMax": held.pitch_diameter[1]}
                if internal:
                    values.update(dMinorMin=held.minor[0], dMinorMax=held.minor[1], dMajorMin=held.major[0])
                else:
                    values.update(dMajorMin=held.major[0], dMajorMax=held.major[1])
                    if not inch:  # FreeCAD's inch rows mix two conventions for an external minor diameter
                        values.update(dMinorMin=held.minor[0], dMinorMax=held.minor[1])
                for column, value in values.items():
                    checked += 1
                    # An inch internal minor diameter is printed to three places.
                    allowed = 0.0011 if inch and internal and "Minor" in column else last_place
                    if abs(value / unit - float(row[column])) > allowed:
                        off.add((table, name))
        self.assertEqual(off, set(FAULTY))
        self.assertGreater(checked, 3000)
        self.assertLess(outside, 40)
