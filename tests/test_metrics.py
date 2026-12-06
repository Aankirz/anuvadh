import unittest

from server.metrics import Meter, add_usage, cost_usd, performance


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class MeterTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.meter = Meter(16000, clock=self.clock)

    def test_phrase_saved_is_timed_from_the_last_word_on_screen(self):
        self.meter.interim()
        self.clock.now = 2.0
        self.meter.interim()
        self.clock.now = 3.5
        self.meter.phrase()
        self.assertEqual(self.meter.samples["phrase_saved"], [1.5])

    def test_translated_voice_is_timed_from_the_first_word_once_per_burst(self):
        self.meter.interim()
        self.clock.now = 3.0
        self.meter.audio_out(bytes(48000))
        self.clock.now = 4.0
        self.meter.audio_out(bytes(48000))
        self.assertEqual(self.meter.samples["voice_start"], [3.0])
        self.assertEqual(self.meter.spoken_seconds, 2.0)

    def test_words_during_translated_speech_do_not_start_a_new_timing(self):
        self.meter.interim()
        self.clock.now = 3.0
        self.meter.audio_out(bytes(4800))
        self.clock.now = 3.2
        self.meter.interim()
        self.clock.now = 3.3
        self.meter.audio_out(bytes(4800))
        self.clock.now = 6.0
        self.meter.interim()
        self.clock.now = 8.5
        self.meter.audio_out(bytes(4800))
        self.assertEqual(self.meter.samples["voice_start"], [3.0, 2.5])

    def test_audio_seconds_follow_the_sample_rate(self):
        self.meter.audio_in(bytes(32000))
        self.assertEqual(self.meter.report(translated=True)["voice_in_seconds"], 1.0)
        self.assertEqual(self.meter.report(translated=False)["voice_in_seconds"], 0.0)


class UsageTest(unittest.TestCase):
    def test_both_sides_add_up(self):
        session = {}
        add_usage(session, {"caption_seconds": 60.0, "voice_in_seconds": 60.0, "voice_out_seconds": 30.0, "phrase_saved": [1.5]})
        add_usage(session, {"caption_seconds": 30.0, "voice_in_seconds": 0.0, "voice_out_seconds": 0.0, "phrase_saved": [2.0]})
        self.assertEqual(session["usage"]["caption_seconds"], 90.0)
        self.assertEqual(session["usage"]["phrase_saved"], [1.5, 2.0])

    def test_a_translated_minute_costs_audio_in_twice_and_audio_out_once(self):
        cost = cost_usd({"caption_seconds": 60, "voice_in_seconds": 60, "voice_out_seconds": 60})
        self.assertAlmostEqual(cost, 60 * 25 / 1e6 * (3 + 3 + 12))

    def test_performance_reports_median_slowest_and_cost(self):
        calls = [
            {"duration_seconds": 120, "usage": {"caption_seconds": 120, "phrase_saved": [1.0, 2.0, 9.0], "voice_start": [3.0]}},
            {"duration_seconds": 60, "usage": None},
            {"duration_seconds": 0, "usage": {"caption_seconds": 600}},
        ]
        report = performance(calls)
        self.assertEqual(report["phrase_saved"], {"median": 2.0, "slowest": 9.0, "count": 3})
        self.assertEqual(report["cost"]["calls"], 2)
        self.assertAlmostEqual(report["cost"]["per_minute_usd"], round(120 * 25 / 1e6 * 3 / 2, 4))

    def test_no_measured_calls_gives_empty_values(self):
        report = performance([{"duration_seconds": 60}])
        self.assertIsNone(report["voice_start"])
        self.assertIsNone(report["cost"]["per_call_usd"])


if __name__ == "__main__":
    unittest.main()
