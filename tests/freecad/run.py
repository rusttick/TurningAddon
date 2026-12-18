# SPDX-License-Identifier: LGPL-2.0-or-later
"""Run the tests that need FreeCAD. From the repository root:

    freecadcmd tests/freecad/run.py

The addon must be installed (or linked) in FreeCAD's Mod folder, with LibLathe available.
"""

import os
import sys
import unittest

import FreeCAD

# The tests read lengths in messages in millimetres, whatever units the user works in. For this run only: not saved.
FreeCAD.Units.setSchema(0)

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "protolathe")]

suite = unittest.defaultTestLoader.discover(HERE, pattern="test_*.py")
result = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(suite)
sys.stdout.flush()
if not result.wasSuccessful():
    raise SystemExit(1)
