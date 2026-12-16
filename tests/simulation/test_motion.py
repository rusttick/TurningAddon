import unittest

from PathTurnSimulation.dexel.motion import (
    sample_turning,
    sample_turning_moves,
    sample_turning_path,
    thread_cuts,
    thread_rings,
)


class TurningMotionTests(unittest.TestCase):
    def test_coordinate_free_commands_do_not_locate_tool(self):
        for name in ("G0", "G00", "G1", "G01"):
            for params in ({}, {"F": 100}):
                for locating_name, rapid in (("G0", True), ("G1", False)):
                    with self.subTest(name=name, params=params, locating_name=locating_name):
                        commands = [
                            (name, params),
                            (locating_name, {"X": -4, "Z": 2}),
                            ("G1", {"Z": 4}),
                        ]
                        expected = [
                            ((-4, 0, 2), rapid),
                            ((-4, 0, 3), False),
                            ((-4, 0, 4), False),
                        ]
                        initial = (2, 0, -1)
                        self.assertEqual(
                            sample_turning_path(commands, 1, initial), (expected, [1, 3]))
                        self.assertEqual(sample_turning_moves(commands, 1, initial), expected)
                        self.assertEqual(
                            sample_turning(commands, 1, initial),
                            [point for point, _ in expected])

    def test_only_coordinate_free_commands_produce_no_samples_or_boundaries(self):
        commands = [(name, {"F": 100}) for name in ("G0", "G00", "G1", "G01")]
        self.assertEqual(sample_turning_path(commands, 1), ([], []))

    def test_feed_only_commands_between_moves_do_not_add_boundaries(self):
        commands = [
            ("G0", {"X": 4, "Z": 2}),
            ("G1", {"F": 100}),
            ("G1", {"Z": 4}),
        ]
        self.assertEqual(sample_turning_path(commands, 1), ([
            ((4, 0, 2), True),
            ((4, 0, 3), False),
            ((4, 0, 4), False),
        ], [1, 3]))

    def test_first_coordinate_move_preserves_modal_and_initial_coordinates(self):
        for params, expected in (
            ({"X": 8, "Z": 2}, (5, 0, 3)),
            ({"Z": 2}, (1, 0, 3)),
            ({"X": 0}, (1, 0, 1)),
            ({"Y": 0}, (1, 0, 1)),
        ):
            with self.subTest(params=params):
                commands = [
                    ("G1", {"F": 100}),
                    ("G91", {}),
                    ("G7", {}),
                    ("G1", params),
                ]
                self.assertEqual(
                    sample_turning_path(commands, 1, initial=(1, 0, 1)),
                    ([(expected, False)], [1]))


class ThreadRingTests(unittest.TestCase):
    PITCH, END = 2.0, -12.5

    def rings(self, start, end):
        return [(round(x, 6), round(z, 6)) for x, z in thread_rings(start, end, self.PITCH, self.END)]

    def test_a_pass_cuts_one_ring_a_pitch_up_to_its_end(self):
        self.assertEqual(self.rings((10, -5), (10, -12.5)), [(10, -6.5), (10, -8.5), (10, -10.5), (10, -12.5)])

    def test_every_pass_and_every_piece_of_one_falls_on_the_same_rings(self):
        whole = set(self.rings((10, 3), (10, -12.5)))
        pieces = [3 - 15.5 * step / 7 for step in range(8)]
        parts = [ring for a, b in zip(pieces, pieces[1:]) for ring in self.rings((10, a), (10, b))]
        self.assertEqual(set(parts), whole)
        self.assertEqual({z for _, z in self.rings((9, 1), (9, -12.5))}, {z for _, z in whole if z <= 1})

    def test_a_sloping_pass_cuts_each_ring_at_its_own_radius(self):
        self.assertEqual(self.rings((10, -8.5), (12, -12.5)), [(10, -8.5), (11, -10.5), (12, -12.5)])

    def test_only_moves_along_a_thread_become_rings(self):
        thread = (self.PITCH, self.END)
        plunge, along = ((12, -5), (10, -5)), ((10, -5), (10, -9))
        self.assertEqual(thread_cuts(*plunge, thread), [plunge])
        self.assertEqual(thread_cuts(*along, None), [along])
        self.assertEqual(thread_cuts(*along, thread), [((10, -6.5), (10, -6.5)), ((10, -8.5), (10, -8.5))])

    def test_a_pitch_must_be_positive(self):
        for pitch in (0, -1, float("nan")):
            with self.assertRaises(ValueError):
                thread_rings((10, 0), (10, -5), pitch, 0)


if __name__ == "__main__":
    unittest.main()
