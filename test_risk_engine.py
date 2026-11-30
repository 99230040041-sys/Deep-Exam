"""
Unit tests for DynamicRiskEngine
"""

import unittest
import math
import time
from risk_engine import DynamicRiskEngine


class TestDynamicRiskEngine(unittest.TestCase):

    def setUp(self):
        self.engine = DynamicRiskEngine("sess_test_001")

    def test_empty_buffer(self):
        result = self.engine.compute_score()
        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["confidence_level"], "Low")
        self.assertEqual(result["contributing_factors"], [])
        self.assertEqual(result["modality_breakdown"], {"visual": 0.0, "audio": 0.0, "system": 0.0})

    def test_single_event_scoring(self):
        t0 = 1000.0
        # Phone detected (Visual = 0.45, Event = 0.50 -> Raw = 0.225 -> Scaled = 22.5)
        self.engine.add_event({
            "timestamp": t0,
            "type": "phone_detected",
            "modality": "visual",
            "severity": 1.0,
            "metadata": {"confidence": 0.95}
        }, current_time=t0)

        result = self.engine.compute_score(current_time=t0)
        self.assertAlmostEqual(result["score"], 22.5, delta=0.5)
        self.assertEqual(result["confidence_level"], "Low")
        self.assertEqual(len(result["contributing_factors"]), 1)
        self.assertEqual(result["contributing_factors"][0]["factor"], "phone_detected")
        self.assertAlmostEqual(result["modality_breakdown"]["visual"], 22.5, delta=0.5)

    def test_time_decay(self):
        t0 = 1000.0
        # Half-life for lambda=0.2 is ln(2)/0.2 ≈ 3.4657 seconds
        half_life = math.log(2) / 0.2

        self.engine.add_event({
            "timestamp": t0,
            "type": "phone_detected",
            "modality": "visual",
            "severity": 1.0
        }, current_time=t0)

        res_now = self.engine.compute_score(current_time=t0)
        res_decayed = self.engine.compute_score(current_time=t0 + half_life)

        self.assertAlmostEqual(res_decayed["score"], res_now["score"] * 0.5, delta=0.5)

    def test_sliding_window_pruning(self):
        t0 = 1000.0
        # Event at t=1000
        self.engine.add_event({"timestamp": t0, "type": "gaze_deviation"}, current_time=t0)
        self.assertEqual(len(self.engine.get_events()), 1)

        # Query at t=1011 (11 seconds later, window is 10s) -> should prune
        result = self.engine.compute_score(current_time=t0 + 11.0)
        self.assertEqual(result["score"], 0.0)
        self.assertEqual(len(self.engine.get_events()), 0)

    def test_two_modality_correlation_bonus_simultaneous(self):
        t0 = 1000.0
        # Visual: phone_detected (0.45 * 0.50 = 0.225 -> 22.5)
        # Audio: talking_detected (0.30 * 0.40 = 0.120 -> 12.0)
        # Raw sum = 34.5
        # 2 modalities within 2s -> 1.3x multiplier -> 34.5 * 1.3 = 44.85 -> 44.9
        self.engine.add_event({"timestamp": t0, "type": "phone_detected", "modality": "visual"}, current_time=t0)
        self.engine.add_event({"timestamp": t0, "type": "talking_detected", "modality": "audio"}, current_time=t0)

        result = self.engine.compute_score(current_time=t0)
        self.assertAlmostEqual(result["score"], 44.9, delta=0.5)
        self.assertEqual(result["confidence_level"], "Medium")
        self.assertIn("Multimodal correlation bonus 1.3x applied", result["justification"])

    def test_three_modality_correlation_bonus_simultaneous(self):
        t0 = 1000.0
        # Visual: phone_detected (0.225)
        # Audio: talking_detected (0.120)
        # System: tab_switch (0.25 * 0.30 = 0.075)
        # Raw sum = 0.420 -> 42.0
        # 3 modalities within 2s -> 1.6x multiplier -> 42.0 * 1.6 = 67.2
        self.engine.add_event({"timestamp": t0, "type": "phone_detected"}, current_time=t0)
        self.engine.add_event({"timestamp": t0, "type": "talking_detected"}, current_time=t0)
        self.engine.add_event({"timestamp": t0, "type": "tab_switch"}, current_time=t0)

        result = self.engine.compute_score(current_time=t0)
        self.assertAlmostEqual(result["score"], 67.2, delta=0.5)
        self.assertEqual(result["confidence_level"], "High")
        self.assertIn("Multimodal correlation bonus 1.6x applied", result["justification"])

    def test_staggered_events_with_decay_and_correlation(self):
        t0 = 1000.0
        # Event 1 at t0=1000: phone_detected (Visual) -> age at t0+0.5 is 0.5s -> 22.5 * exp(-0.1) = 20.358
        # Event 2 at t0+0.5=1000.5: talking_detected (Audio) -> age at t0+0.5 is 0.0s -> 12.0
        # Sum = 32.358 -> Multiplier 1.3x = 42.065 -> 42.1
        self.engine.add_event({"timestamp": t0, "type": "phone_detected", "modality": "visual"}, current_time=t0)
        self.engine.add_event({"timestamp": t0 + 0.5, "type": "talking_detected", "modality": "audio"}, current_time=t0 + 0.5)

        result = self.engine.compute_score(current_time=t0 + 0.5)
        self.assertAlmostEqual(result["score"], 42.1, delta=0.5)
        self.assertEqual(result["confidence_level"], "Medium")

    def test_critical_score_and_capping(self):
        t0 = 1000.0
        # Add multiple severe events
        for _ in range(5):
            self.engine.add_event({"timestamp": t0, "type": "phone_detected"}, current_time=t0)
            self.engine.add_event({"timestamp": t0, "type": "multiple_faces"}, current_time=t0)
            self.engine.add_event({"timestamp": t0, "type": "talking_detected"}, current_time=t0)
            self.engine.add_event({"timestamp": t0, "type": "fullscreen_exit"}, current_time=t0)

        result = self.engine.compute_score(current_time=t0)
        self.assertEqual(result["score"], 100.0)
        self.assertEqual(result["confidence_level"], "Critical")

    def test_reset(self):
        self.engine.add_event({"type": "phone_detected"})
        self.assertEqual(len(self.engine.get_events()), 1)
        self.engine.reset()
        self.assertEqual(len(self.engine.get_events()), 0)
        self.assertEqual(self.engine.compute_score()["score"], 0.0)

    def test_update_config(self):
        self.engine.update_config({
            "window_size_seconds": 20.0,
            "event_weights": {"phone_detected": 0.90}
        })
        self.assertEqual(self.engine.config["window_size_seconds"], 20.0)
        self.assertEqual(self.engine.config["event_weights"]["phone_detected"], 0.90)


if __name__ == "__main__":
    unittest.main()
