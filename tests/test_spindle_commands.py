import unittest

from PathTurnScripts.PathTurnSpindle import (
    CSS,
    RPM,
    spindle_commands,
    feed_rate,
    rpm_at,
    settings_problems,
    surface_speed_shown,
    surface_speed_stored,
    turning_settings,
)


def controller(**values):
    from types import SimpleNamespace
    defaults = dict(SpindleSpeed=0, TurnSpindleMode="RPM", TurnSurfaceSpeed=0, TurnMaxSpindleSpeed=0,
                    TurnFeedMode="Per minute", TurnFeedPerRev=0, HorizFeed=0, VertFeed=0)
    return SimpleNamespace(**{**defaults, **values})


class TurningSettingsTests(unittest.TestCase):
    """What the simulator times its moves from, and what it asks for when something is missing."""

    def test_fixed_rpm_and_feed_per_minute(self):
        settings = turning_settings(controller(SpindleSpeed=600, HorizFeed=127.0))
        self.assertEqual(settings_problems(settings), [])
        self.assertEqual(rpm_at(settings, 10), 600)
        self.assertAlmostEqual(feed_rate(settings, 10), 127.0 / 60)

    def test_constant_surface_speed_and_feed_per_revolution(self):
        settings = turning_settings(controller(
            TurnSpindleMode="CSS", TurnSurfaceSpeed=120.0, TurnMaxSpindleSpeed=2500,
            TurnFeedMode="Per revolution", TurnFeedPerRev=0.1))
        self.assertEqual(settings_problems(settings), [])  # nothing needed from fixed RPM or feed per minute
        self.assertAlmostEqual(rpm_at(settings, 19.05), 120000 / (2 * 3.141592653589793 * 19.05))  # 1002 RPM
        self.assertEqual(rpm_at(settings, 2.0), 2500)  # capped near the centre
        self.assertEqual(rpm_at(settings, 0), 2500)
        self.assertAlmostEqual(feed_rate(settings, 19.05), 0.1 * rpm_at(settings, 19.05) / 60)
        self.assertGreater(feed_rate(settings, 5), feed_rate(settings, 19.05))  # faster on a small diameter

    def test_what_is_missing(self):
        self.assertEqual(settings_problems(turning_settings(controller())),
                         ["a spindle speed", "a feed per minute"])
        css = controller(TurnSpindleMode="CSS", TurnFeedMode="Per revolution")
        self.assertEqual(settings_problems(turning_settings(css)),
                         ["a surface speed", "a maximum spindle speed", "a feed per revolution"])

    def test_a_thread_runs_at_fixed_rpm_and_feeds_its_pitch(self):
        tool = controller(SpindleSpeed=300, TurnSpindleMode="CSS", TurnSurfaceSpeed=120.0, TurnMaxSpindleSpeed=2500)
        settings = turning_settings(tool, constant_surface_speed_allowed=False, pitch=3.175)
        self.assertEqual(settings_problems(settings), [])
        self.assertEqual(rpm_at(settings, 12), 300)
        self.assertAlmostEqual(feed_rate(settings, 12), 3.175 * 300 / 60)


class SpindleCommandTests(unittest.TestCase):
    def test_surface_speed_units(self):
        self.assertAlmostEqual(surface_speed_stored(400, "ft/min"), 121.92)
        self.assertAlmostEqual(surface_speed_shown(121.92, "ft/min"), 400)
        self.assertEqual(surface_speed_stored(120, "m/min"), 120)
        self.assertEqual(surface_speed_shown(120, "m/min"), 120)
        for speed in (55, 250.5, 400, 1200):  # a round trip gives back what was typed
            self.assertAlmostEqual(surface_speed_shown(surface_speed_stored(speed, "ft/min"), "ft/min"), speed)

    def test_css_sets_surface_speed_and_restores_fixed_rpm(self):
        self.assertEqual(
            spindle_commands(CSS, True, 1200, 180, 2500, 3000),
            (
                ("G96", {"S": 180, "D": 2500}),
                ("G97", {"S": 1200}),
            ),
        )

    def test_rpm_mode_does_not_add_spindle_commands(self):
        self.assertEqual(spindle_commands(RPM, True, 0, 0, 0), ())

    def test_css_on_fixed_rpm_only_operation_emits_g97(self):
        self.assertEqual(
            spindle_commands(CSS, False, 1200, 0, 0, 3000),
            (("G97", {"S": 1200}),),
        )

    def test_css_requires_valid_speed_and_rpm_limits(self):
        cases = (
            (CSS, True, 1200, 0, 2500, 3000),
            (CSS, True, 1200, float("nan"), 2500, 3000),
            (CSS, True, 1200, 180, 0, 3000),
            (CSS, True, 0, 180, 2500, 3000),
            (CSS, True, float("inf"), 180, 2500, 3000),
            (CSS, True, 1200, 180, 3500, 3000),
            (CSS, True, 3500, 180, 3000, 3000),
        )
        for args in cases:
            with self.subTest(args=args), self.assertRaises(ValueError):
                spindle_commands(*args)

    def test_unknown_mode_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown spindle"):
            spindle_commands("variable", True, 1200, 180, 2500, 3000)

    def test_css_is_rejected_for_imperial_output(self):
        with self.assertRaisesRegex(ValueError, "imperial output"):
            spindle_commands(CSS, True, 1200, 180, 2500, 3000, imperial_output=True)

    def test_fixed_rpm_only_operation_allows_imperial_output(self):
        self.assertEqual(
            spindle_commands(CSS, False, 1200, 0, 0, 3000, imperial_output=True),
            (("G97", {"S": 1200}),),
        )


if __name__ == "__main__":
    unittest.main()
