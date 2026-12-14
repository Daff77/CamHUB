"""
Unit tests for CamHub Smart Health Monitor
Tests state transitions: HEALTHY, DEGRADED, OFFLINE, RECOVERING, UNKNOWN
Tests frozen frame detection, low FPS, reconnect bursts, recovery stabilization,
and sensitive data sanitization.
"""

import os
import sys
import time
import unittest

# Ensure root directory is in sys.path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.health_monitor import (
    CameraHealthState,
    CameraHealthTracker,
    CameraHealthMonitor,
    sanitize_sensitive_data,
    DEFAULT_THRESHOLDS
)

class TestSmartHealthMonitor(unittest.TestCase):

    def setUp(self):
        self.thresholds = dict(DEFAULT_THRESHOLDS)
        self.thresholds.update({
            "minFpsHealthy": 5.0,
            "minFpsDegraded": 0.5,
            "frameFreshnessTimeoutSec": 4.0,
            "frozenFrameThresholdSec": 6.0,
            "maxReconnectsDegraded": 2,
            "recoveryStabilitySeconds": 4.0,
            "consecutiveFailuresForOffline": 2
        })
        self.tracker = CameraHealthTracker("cam-test", "Test Camera", 8080, self.thresholds)

    def test_initial_state_is_unknown(self):
        self.assertEqual(self.tracker.state, CameraHealthState.UNKNOWN)
        d = self.tracker.to_dict()
        self.assertEqual(d["status"], "UNKNOWN")

    def test_transition_to_healthy_on_good_metrics(self):
        now = 1000.0
        metrics = {
            "sourceFps": 12.0,
            "totalSourceFrames": 100,
            "latency": {"decodeLatencyMs": 25.0},
            "stages": {"sourceFps": 12.0, "cameraDeclaredFps": 15.0},
            "health": {"queueDepth": 0, "reconnectCount": 0, "decodingErrors": 0}
        }
        self.tracker.evaluate(metrics, b"fake-frame-1", port_open=True, now=now)
        self.assertEqual(self.tracker.state, CameraHealthState.HEALTHY)
        self.assertTrue(self.tracker.latest_checks["fpsAdequate"])
        self.assertTrue(self.tracker.latest_checks["feedAlive"])
        self.assertFalse(self.tracker.latest_checks["streamFrozen"])

    def test_transition_to_degraded_on_low_fps(self):
        now = 1000.0
        # Start healthy
        self.tracker.evaluate({
            "sourceFps": 12.0,
            "totalSourceFrames": 100,
            "stages": {"sourceFps": 12.0}
        }, b"fake-frame-1", port_open=True, now=now)
        self.assertEqual(self.tracker.state, CameraHealthState.HEALTHY)

        # Drop to low FPS (2.0 fps < minFpsHealthy 5.0)
        now += 3.0
        self.tracker.evaluate({
            "sourceFps": 2.0,
            "totalSourceFrames": 106,
            "stages": {"sourceFps": 2.0}
        }, b"fake-frame-2", port_open=True, now=now)

        self.assertEqual(self.tracker.state, CameraHealthState.DEGRADED)
        self.assertIn("Reduced framerate", self.tracker.reason)
        self.assertIsNotNone(self.tracker.incident_started_at)

    def test_transition_to_degraded_on_reconnect_burst(self):
        now = 1000.0
        # Start healthy
        self.tracker.evaluate({
            "sourceFps": 12.0,
            "totalSourceFrames": 100,
            "health": {"reconnectCount": 0}
        }, b"frame-a", port_open=True, now=now)

        # 3 reconnects burst (maxReconnectsDegraded = 2)
        now += 3.0
        self.tracker.evaluate({
            "sourceFps": 12.0,
            "totalSourceFrames": 136,
            "health": {"reconnectCount": 3}
        }, b"frame-b", port_open=True, now=now)

        self.assertEqual(self.tracker.state, CameraHealthState.DEGRADED)
        self.assertIn("reconnects detected", self.tracker.reason)

    def test_frozen_frame_detection(self):
        now = 1000.0
        frame_bytes = b"identical-frozen-frame-content-1234567890" * 10
        # Frame 1
        self.tracker.evaluate({
            "sourceFps": 0.0,
            "totalSourceFrames": 50
        }, frame_bytes, port_open=True, now=now)

        # Frame 2 at +3s (same hash, totalSourceFrames still 50)
        now += 3.0
        self.tracker.evaluate({
            "sourceFps": 0.0,
            "totalSourceFrames": 50
        }, frame_bytes, port_open=True, now=now)

        # Frame 3 at +7s (> frozenFrameThresholdSec 6.0)
        now += 4.0
        self.tracker.evaluate({
            "sourceFps": 0.0,
            "totalSourceFrames": 50
        }, frame_bytes, port_open=True, now=now)

        self.assertEqual(self.tracker.state, CameraHealthState.DEGRADED)
        self.assertTrue(self.tracker.latest_checks["streamFrozen"])
        self.assertIn("Video frozen", self.tracker.reason)

    def test_no_false_positive_on_static_scene_when_frames_advance(self):
        """When scene is static at night but camera continues advancing frame counter, do NOT flag frozen."""
        now = 1000.0
        static_frame_bytes = b"black-room-static-frame-1234567890" * 10
        # Initialize
        self.tracker.evaluate({
            "sourceFps": 10.0,
            "totalSourceFrames": 100
        }, static_frame_bytes, port_open=True, now=now)

        # Even 10s later with exact same byte payload, frames are steadily advancing (100 -> 200)
        now += 10.0
        self.tracker.evaluate({
            "sourceFps": 10.0,
            "totalSourceFrames": 200
        }, static_frame_bytes, port_open=True, now=now)

        self.assertFalse(self.tracker.latest_checks["streamFrozen"])
        self.assertEqual(self.tracker.state, CameraHealthState.HEALTHY)

    def test_offline_on_port_closed_with_debounce(self):
        now = 1000.0
        # Start healthy
        self.tracker.evaluate({"sourceFps": 12.0, "totalSourceFrames": 100}, b"f", port_open=True, now=now)

        # First port closed check (debounces to DEGRADED on failure 1)
        now += 3.0
        self.tracker.evaluate(None, None, port_open=False, now=now)
        self.assertEqual(self.tracker.state, CameraHealthState.DEGRADED)

        # Second consecutive failure -> OFFLINE
        now += 3.0
        self.tracker.evaluate(None, None, port_open=False, now=now)
        self.assertEqual(self.tracker.state, CameraHealthState.OFFLINE)
        self.assertIn("offline or not running", self.tracker.reason)

    def test_recovery_lifecycle_and_stabilization(self):
        now = 1000.0
        # Put camera in OFFLINE state
        self.tracker.evaluate(None, None, port_open=False, now=now)
        self.tracker.evaluate(None, None, port_open=False, now=now + 1)
        self.assertEqual(self.tracker.state, CameraHealthState.OFFLINE)

        # Stream comes back online with good metrics -> Enters RECOVERING
        now += 5.0
        self.tracker.evaluate({
            "sourceFps": 12.0,
            "totalSourceFrames": 10,
            "stages": {"sourceFps": 12.0}
        }, b"frame-1", port_open=True, now=now)

        self.assertEqual(self.tracker.state, CameraHealthState.RECOVERING)
        self.assertIn("Verifying stability", self.tracker.reason)

        # 2 seconds later (within 4s stability window): still RECOVERING
        now += 2.0
        self.tracker.evaluate({
            "sourceFps": 12.0,
            "totalSourceFrames": 34,
            "stages": {"sourceFps": 12.0}
        }, b"frame-2", port_open=True, now=now)
        self.assertEqual(self.tracker.state, CameraHealthState.RECOVERING)

        # 5 seconds later (> 4.0s stability window): transitions to HEALTHY!
        now += 3.0
        self.tracker.evaluate({
            "sourceFps": 12.0,
            "totalSourceFrames": 70,
            "stages": {"sourceFps": 12.0}
        }, b"frame-3", port_open=True, now=now)
        self.assertEqual(self.tracker.state, CameraHealthState.HEALTHY)
        self.assertIn("Stream healthy and stable", self.tracker.reason)
        self.assertIsNone(self.tracker.incident_started_at)

    def test_zombie_server_detection(self):
        """Port is open, but frame counter stalled for longer than 3x freshness timeout."""
        now = 1000.0
        # Initialize
        self.tracker.evaluate({"sourceFps": 12.0, "totalSourceFrames": 100}, b"f", port_open=True, now=now)

        # Frame counter completely stopped for 15s (freshness timeout is 4.0s)
        now += 15.0
        self.tracker.evaluate({"sourceFps": 0.0, "totalSourceFrames": 100}, b"f", port_open=True, now=now)

        self.assertEqual(self.tracker.state, CameraHealthState.OFFLINE)
        self.assertIn("Stream stalled", self.tracker.reason)

    def test_sanitize_sensitive_data(self):
        url = "rtsp://admin:SecretPass123@192.168.100.6:10554/tcp/av0_0"
        sanitized = sanitize_sensitive_data(url)
        self.assertNotIn("SecretPass123", sanitized)
        self.assertIn("rtsp://admin:***@192.168.100.6:10554/tcp/av0_0", sanitized)

        cmd = "dotnet run -- --username hendra --password MySecretPassword --ip 192.168.100.24"
        sanitized_cmd = sanitize_sensitive_data(cmd)
        self.assertNotIn("MySecretPassword", sanitized_cmd)
        self.assertIn("--password ***", sanitized_cmd)

    def test_fleet_health_summary_aggregation(self):
        def dummy_cfg():
            return {
                "cameras": [
                    {"id": "cam-1", "name": "Cam 1", "port": 8080},
                    {"id": "cam-2", "name": "Cam 2", "port": 8081}
                ]
            }

        monitor = CameraHealthMonitor(dummy_cfg)
        monitor._sync_cameras()
        summary = monitor.get_all_health()

        self.assertEqual(summary["summary"]["total"], 2)
        self.assertEqual(summary["summary"]["unknown"], 2)
        self.assertIn("cam-1", summary["cameras"])
        self.assertIn("cam-2", summary["cameras"])





class TestOfflineAlert(unittest.TestCase):
    def test_no_frames_alerts_once_after_grace_period_and_rearms_on_recovery(self):
        from unittest.mock import Mock, patch

        alerts = Mock()
        monitor = CameraHealthMonitor(lambda: {}, on_offline=alerts)
        tracker = CameraHealthTracker("audit-cam", "Audit Camera", 8081)
        started = tracker.last_frame_advance_time
        no_frames = {"sourceFps": 0, "totalSourceFrames": 0}

        def sample(offset, metrics):
            with patch("core.health_monitor.time.time", return_value=started + offset):
                monitor._evaluate_camera(tracker, metrics, None, True)

        sample(1, no_frames)
        alerts.assert_not_called()
        sample(20, no_frames)
        sample(21, no_frames)
        alerts.assert_called_once_with(
            "audit-cam", "Audit Camera", "Decoder is running, but the camera source is sending no frames."
        )
        sample(22, {"sourceFps": 10, "totalSourceFrames": 10})
        sample(42, no_frames)
        self.assertEqual(alerts.call_count, 2)


class TestPhase4HealthRegressions(unittest.TestCase):
    def test_repeated_stale_snapshots_trigger_single_offline_alert(self):
        from unittest.mock import Mock, patch

        alerts = Mock()
        monitor = CameraHealthMonitor(lambda: {}, on_offline=alerts)
        tracker = CameraHealthTracker("stale-cam", "Stale Cam", 8081, thresholds={"frameFreshnessTimeoutSec": 6.0})
        started = tracker.last_frame_advance_time

        with patch("core.health_monitor.time.time", return_value=started + 1):
            monitor._evaluate_camera(tracker, {"sourceFps": 15, "totalSourceFrames": 100}, b"x" * 200, True)
        with patch("core.health_monitor.time.time", return_value=started + 20):
            monitor._evaluate_camera(tracker, {"sourceFps": 15, "totalSourceFrames": 100}, b"x" * 200, True)
        with patch("core.health_monitor.time.time", return_value=started + 25):
            monitor._evaluate_camera(tracker, {"sourceFps": 15, "totalSourceFrames": 100}, b"x" * 200, True)

        alerts.assert_called_once()
        self.assertEqual(tracker.state, CameraHealthState.OFFLINE)

    def test_zero_frame_tracker_transitions_to_offline_after_grace(self):
        from unittest.mock import patch

        tracker = CameraHealthTracker("zero-cam", "Zero Cam", 8081, thresholds={"frameFreshnessTimeoutSec": 6.0})
        started = tracker.last_frame_advance_time

        with patch("core.health_monitor.time.time", return_value=started + 10):
            tracker.evaluate({"sourceFps": 0, "totalSourceFrames": 0}, None, True)
        self.assertEqual(tracker.state, CameraHealthState.DEGRADED)

        with patch("core.health_monitor.time.time", return_value=started + 18):
            tracker.evaluate({"sourceFps": 0, "totalSourceFrames": 0}, None, True)
        self.assertEqual(tracker.state, CameraHealthState.OFFLINE)
        self.assertEqual(tracker.reason, "Decoder is running, but the camera source is sending no frames.")

    def test_positive_counter_reset_and_worker_generation_reset(self):
        from unittest.mock import patch

        tracker = CameraHealthTracker("reset-cam", "Reset Cam", 8081, thresholds={"frameFreshnessTimeoutSec": 6.0})
        started = tracker.last_frame_advance_time

        with patch("core.health_monitor.time.time", return_value=started + 1):
            tracker.evaluate({"sourceFps": 10, "totalSourceFrames": 500, "workerGeneration": 1}, None, True)
        self.assertEqual(tracker.state, CameraHealthState.HEALTHY)

        # Positive counter reset (worker restarted from lower count) advances freshness
        with patch("core.health_monitor.time.time", return_value=started + 8):
            tracker.evaluate({"sourceFps": 10, "totalSourceFrames": 5, "workerGeneration": 2}, None, True)
        self.assertEqual(tracker.state, CameraHealthState.HEALTHY)
        self.assertEqual(tracker.last_total_frames, 5)

        # Explicit workerGeneration change resets baseline cleanly even when frames start at 0
        with patch("core.health_monitor.time.time", return_value=started + 10):
            tracker.evaluate({"sourceFps": 0, "totalSourceFrames": 0, "workerGeneration": 3}, None, True)
        self.assertEqual(tracker.last_total_frames, 0)
        self.assertEqual(tracker.last_worker_generation, 3)

    def test_legacy_telemetry_zero_after_outage_and_stages_source_fps_priority(self):
        from unittest.mock import patch

        tracker = CameraHealthTracker("legacy-cam", "Legacy Cam", 8081, thresholds={"frameFreshnessTimeoutSec": 6.0})
        started = tracker.last_frame_advance_time

        with patch("core.health_monitor.time.time", return_value=started + 1):
            tracker.evaluate(
                {"sourceFps": 25, "stages": {"sourceFps": 0}, "totalSourceFrames": 100},
                None,
                True,
            )
        self.assertEqual(tracker.latest_metrics["fps"], 0.0)

        # Outage clears streamFrozen cleanly
        with patch("core.health_monitor.time.time", return_value=started + 8):
            tracker.evaluate(None, None, True)
        self.assertEqual(tracker.state, CameraHealthState.DEGRADED)
        self.assertFalse(tracker.latest_checks["streamFrozen"])

        # Legacy telemetry (no totalSourceFrames) sending sourceFps=0 enters OFFLINE after >3x timeout
        legacy = CameraHealthTracker("legacy-2", "Legacy 2", 8081, thresholds={"frameFreshnessTimeoutSec": 6.0})
        t0 = legacy.last_frame_advance_time
        with patch("core.health_monitor.time.time", return_value=t0 + 1):
            legacy.evaluate({"sourceFps": 12.0}, None, True)
        self.assertEqual(legacy.state, CameraHealthState.HEALTHY)
        with patch("core.health_monitor.time.time", return_value=t0 + 2):
            legacy.evaluate(None, None, False)
        with patch("core.health_monitor.time.time", return_value=t0 + 20):
            legacy.evaluate({"sourceFps": 0.0}, None, True)
        self.assertEqual(legacy.state, CameraHealthState.OFFLINE)
        self.assertFalse(legacy.latest_checks["feedAlive"])

    def test_malformed_metrics_clears_stream_frozen(self):
        from unittest.mock import patch

        tracker = CameraHealthTracker("bad-cam", "Bad Cam", 8081, thresholds={"frameFreshnessTimeoutSec": 6.0})
        started = tracker.last_frame_advance_time

        with patch("core.health_monitor.time.time", return_value=started + 1):
            tracker.evaluate({"sourceFps": 15, "totalSourceFrames": 10}, None, True)
        with patch("core.health_monitor.time.time", return_value=started + 10):
            tracker.evaluate({"sourceFps": 15, "totalSourceFrames": 10}, None, True)
        self.assertTrue(tracker.latest_checks["streamFrozen"])

        with patch("core.health_monitor.time.time", return_value=started + 11):
            tracker.evaluate(["not-a-dict"], None, True)
        self.assertFalse(tracker.latest_checks["streamFrozen"])

    def test_slow_poll_does_not_overlap_or_block_other_cameras(self):
        import threading

        started_slow = threading.Event()
        release_slow = threading.Event()
        slow_calls = []
        fast_calls = []

        monitor = CameraHealthMonitor(
            lambda: {
                "cameras": [
                    {"id": "slow-cam", "name": "Slow Cam", "enabled": True, "port": 8081},
                    {"id": "fast-cam", "name": "Fast Cam", "enabled": True, "port": 8082},
                ]
            },
            global_thresholds={"pollIntervalSeconds": 0.05},
        )

        orig_eval = monitor._evaluate_camera

        def fake_check_single(tracker, check_gen):
            cid = tracker.camera_id
            if cid == "slow-cam":
                slow_calls.append(time.monotonic())
                started_slow.set()
                release_slow.wait(timeout=2.0)
                return
            fast_calls.append(time.monotonic())
            orig_eval(tracker, {"sourceFps": 20, "totalSourceFrames": len(fast_calls)}, b"x" * 200, True, check_gen)

        monitor._check_single_camera = fake_check_single
        monitor.start()
        try:
            self.assertTrue(started_slow.wait(timeout=2.0))
            deadline = time.monotonic() + 2.0
            while len(fast_calls) < 2 and time.monotonic() < deadline:
                time.sleep(0.03)
            self.assertGreaterEqual(len(fast_calls), 2)
            self.assertEqual(len(slow_calls), 1)
        finally:
            release_slow.set()
            monitor.stop()


if __name__ == "__main__":
    unittest.main()
