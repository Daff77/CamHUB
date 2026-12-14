"""
Unit tests for CamHub Auto-Recovery & Process Supervisor
Tests state machine transitions: STOPPED, STARTING, RUNNING, STOPPING, RESTARTING, FAILED
Tests crash detection, exponential backoff, circuit breaking, stable reset, and camera isolation.
"""

import os
import sys
import time
import unittest
from unittest.mock import MagicMock, patch

# Ensure root directory is in sys.path
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from core.auto_recovery import (
    SupervisorState,
    CameraSupervisor,
    AutoRecoveryManager,
    DEFAULT_SUPERVISOR_CONFIG
)

class TestAutoRecovery(unittest.TestCase):

    def setUp(self):
        self.config = dict(DEFAULT_SUPERVISOR_CONFIG)
        self.config.update({
            "maxRestartAttempts": 3,
            "windowSeconds": 60,
            "initialBackoffSeconds": 1.0,
            "maxBackoffSeconds": 8.0,
            "backoffMultiplier": 2.0,
            "unhealthyThresholdSeconds": 5.0,
            "stableDurationToResetAttempts": 10.0
        })
        self.sup = CameraSupervisor("cam-test-1", "Test Indoor", 59980, "dummy-cmd", self.config)

    def test_initial_state_is_stopped(self):
        self.assertEqual(self.sup.state, SupervisorState.STOPPED)
        d = self.sup.to_dict()
        self.assertEqual(d["state"], "STOPPED")
        self.assertFalse(d["circuitBreakerTripped"])

    def test_crash_detection_triggers_recovery(self):
        now = 1000.0
        mock_proc = MagicMock()
        mock_proc.poll.return_value = 1  # Process crashed with exit code 1
        mock_proc.pid = 9999

        self.sup.process = mock_proc
        self.sup.pid = 9999
        self.sup.state = SupervisorState.RUNNING

        with patch.object(self.sup, "_trigger_auto_recovery") as mock_rec:
            self.sup.check_health_and_supervise(None, now=now)
            mock_rec.assert_called_once()
            self.assertEqual(self.sup.last_exit_code, 1)

    def test_exponential_backoff_calculation(self):
        now = 1000.0
        with patch.object(self.sup, "_execute_auto_restart"):
            # Trigger 1
            self.sup._trigger_auto_recovery("Test failure 1", now)
            self.assertEqual(self.sup.recovery_attempts, 1)
            self.assertEqual(self.sup.current_backoff, 1.0)
            self.assertEqual(self.sup.next_restart_allowed_at, now + 1.0)

            # Trigger 2 (after backoff elapsed)
            now += 2.0
            self.sup._trigger_auto_recovery("Test failure 2", now)
            self.assertEqual(self.sup.recovery_attempts, 2)
            self.assertEqual(self.sup.current_backoff, 2.0)
            self.assertEqual(self.sup.next_restart_allowed_at, now + 2.0)

            # Trigger 3 (after backoff elapsed)
            now += 3.0
            self.sup._trigger_auto_recovery("Test failure 3", now)
            self.assertEqual(self.sup.recovery_attempts, 3)
            self.assertEqual(self.sup.current_backoff, 4.0)

    def test_circuit_breaker_trips_to_failed(self):
        """After maxRestartAttempts (3) within window, state must transition to FAILED and stop restarts."""
        now = 1000.0
        # Attempt 1
        self.sup.restart_history.append(now)
        # Attempt 2
        self.sup.restart_history.append(now + 2)
        # Attempt 3
        self.sup.restart_history.append(now + 5)

        # 4th failure occurs within 60s window
        now += 8.0
        with patch("core.auto_recovery.kill_port_owner"):
            self.sup._trigger_auto_recovery("Repeated failure", now)

        self.assertEqual(self.sup.state, SupervisorState.FAILED)
        self.assertTrue(self.sup.to_dict()["circuitBreakerTripped"])
        self.assertIn("Circuit breaker tripped", self.sup.last_failure_reason)

    def test_manual_reset_circuit_breaker(self):
        self.sup.state = SupervisorState.FAILED
        self.sup.recovery_attempts = 3
        self.sup.restart_history = [100.0, 102.0, 104.0]

        ok, msg = self.sup.reset_circuit_breaker()
        self.assertTrue(ok)
        self.assertEqual(self.sup.state, SupervisorState.STOPPED)
        self.assertEqual(self.sup.recovery_attempts, 0)
        self.assertEqual(len(self.sup.restart_history), 0)

    def test_stable_healthy_resets_backoff_and_attempts(self):
        now = 1000.0
        self.sup.state = SupervisorState.RUNNING
        self.sup.recovery_attempts = 2
        self.sup.current_backoff = 4.0

        # Health report HEALTHY
        h_info = {"status": "HEALTHY", "reason": "OK"}
        self.sup.check_health_and_supervise(h_info, now=now)
        self.assertEqual(self.sup.healthy_since, now)

        # After stableDurationToResetAttempts (10.0s):
        now += 11.0
        self.sup.check_health_and_supervise(h_info, now=now)
        self.assertEqual(self.sup.recovery_attempts, 0)
        self.assertEqual(self.sup.current_backoff, 1.0)

    def test_camera_isolation(self):
        """Camera A crashing does not trigger or affect Camera B."""
        def dummy_cfg():
            return {
                "cameras": [
                    {"id": "cam-a", "name": "Cam A", "port": 8080, "cmd": "cmd-a"},
                    {"id": "cam-b", "name": "Cam B", "port": 8081, "cmd": "cmd-b"}
                ]
            }

        mgr = AutoRecoveryManager(dummy_cfg)
        mgr._sync_supervisors()

        sup_a = mgr.supervisors["cam-a"]
        sup_b = mgr.supervisors["cam-b"]

        sup_a.state = SupervisorState.RUNNING
        sup_b.state = SupervisorState.RUNNING

        # Simulate crash on Cam A only
        mock_a = MagicMock()
        mock_a.poll.return_value = 137
        sup_a.process = mock_a

        mock_b = MagicMock()
        mock_b.poll.return_value = None  # Cam B still healthy
        sup_b.process = mock_b

        with patch.object(sup_a, "_trigger_auto_recovery") as mock_rec_a, \
             patch.object(sup_b, "_trigger_auto_recovery") as mock_rec_b:
            sup_a.check_health_and_supervise(None, now=1000.0)
            sup_b.check_health_and_supervise(None, now=1000.0)

            mock_rec_a.assert_called_once()
            mock_rec_b.assert_not_called()
            self.assertEqual(sup_b.state, SupervisorState.RUNNING)


class TestPhase5SupervisorFixes(unittest.TestCase):
    def test_auto_restarts_increment_history_once_and_trip_breaker(self):
        cfg = dict(DEFAULT_SUPERVISOR_CONFIG)
        cfg.update({
            "maxRestartAttempts": 2,
            "windowSeconds": 120,
            "initialBackoffSeconds": 1.0,
            "maxBackoffSeconds": 4.0,
            "backoffMultiplier": 2.0,
        })
        sup = CameraSupervisor("cam-1", "Cam 1", 59981, ["echo", "ok"], cfg)
        with patch.object(sup, "_execute_auto_restart"), patch("core.auto_recovery.kill_port_owner"):
            sup._trigger_auto_recovery("crash 1", 1000.0)
            self.assertEqual(len(sup.restart_history), 1)
            self.assertEqual(sup.state, SupervisorState.RESTARTING)

            sup._trigger_auto_recovery("crash 2", 1002.0)
            self.assertEqual(len(sup.restart_history), 2)

            # Next eligible failure exceeds maxRestartAttempts=2 -> trips breaker
            sup._trigger_auto_recovery("crash 3", 1006.0)
            self.assertEqual(sup.state, SupervisorState.FAILED)
            self.assertFalse(sup.to_dict()["running"])

    def test_pending_crash_retried_after_backoff_without_health_data(self):
        cfg = dict(DEFAULT_SUPERVISOR_CONFIG)
        cfg.update({"initialBackoffSeconds": 5.0, "maxRestartAttempts": 5})
        sup = CameraSupervisor("cam-1", "Cam 1", 59982, ["echo", "ok"], cfg)
        sup.state = SupervisorState.RUNNING
        sup.next_restart_allowed_at = 1005.0

        dead_proc = MagicMock()
        dead_proc.poll.return_value = 9
        dead_proc.pid = 4321
        sup.process = dead_proc

        with patch.object(sup, "_execute_auto_restart") as exec_mock:
            # Crash detected during backoff window -> deferred without health_data
            sup.check_health_and_supervise(None, now=1000.0)
            exec_mock.assert_not_called()
            self.assertIsNotNone(sup._pending_recovery_reason)

            # Once backoff elapses, still-dead camera with health_data=None retries automatically
            sup.check_health_and_supervise(None, now=1006.0)
            self.assertEqual(len(sup.restart_history), 1)
            self.assertIsNone(sup._pending_recovery_reason)

    def test_stop_cancels_delayed_restart_and_prevents_spawn(self):
        import threading

        sup = CameraSupervisor("cam-1", "Cam 1", 59983, ["echo", "ok"], DEFAULT_SUPERVISOR_CONFIG)
        sup.state = SupervisorState.RUNNING
        with patch("core.auto_recovery.is_port_listening", return_value=False), \
             patch("core.auto_recovery.kill_port_owner"), \
             patch("core.auto_recovery.subprocess.Popen") as popen_mock:
            sup.start = MagicMock(return_value=(True, "ok"))
            op_gen, cancel_ev = sup._new_op_locked()
            t = threading.Thread(target=sup._execute_auto_restart, args=("test", op_gen, cancel_ev))
            t.start()
            sup.stop("manual_stop")
            t.join(timeout=1.5)
            sup.start.assert_not_called()
            popen_mock.assert_not_called()

    def test_shared_port_starts_once_and_lens_breaker_does_not_kill_siblings(self):
        cfg_data = {
            "cameras": [
                {"id": "okam_1", "name": "O-Kam 1", "port": 8082, "type": "okam", "cmd": ["python", "-u", "core/okam_adapter.py", "--port", "8082"]},
                {"id": "okam_2", "name": "O-Kam 2", "port": 8082, "type": "okam", "cmd": ["python", "-u", "core/okam_adapter.py", "--port", "8082"]},
                {"id": "okam_3", "name": "O-Kam 3", "port": 8082, "type": "okam", "cmd": ["python", "-u", "core/okam_adapter.py", "--port", "8082"]},
            ],
            "autoRecovery": {"maxRestartAttempts": 1},
        }
        mgr = AutoRecoveryManager(lambda: cfg_data)
        mgr._sync_supervisors()

        fake_proc = MagicMock()
        fake_proc.pid = 7777
        fake_proc.poll.return_value = None
        listening_calls = [0]

        def fake_listening(port, timeout=0.25):
            listening_calls[0] += 1
            return 8082 in mgr._shared_processes

        with patch("core.auto_recovery.subprocess.Popen", return_value=fake_proc) as popen_mock, \
             patch("core.auto_recovery.is_port_listening", side_effect=fake_listening), \
             patch("core.auto_recovery.kill_port_owner") as kill_port_mock, \
             patch("core.auto_recovery.kill_process_tree") as kill_tree_mock, \
             patch.object(CameraSupervisor, "_adapter_worker_action", return_value=True) as worker_act:
            res = mgr.start_all()
            self.assertEqual(popen_mock.call_count, 1)
            self.assertTrue(all(v["success"] for v in res.values()))

            # Trip okam_2 breaker: must stop okam_2 worker only, NOT kill port 8082 or shared process!
            sup2 = mgr.supervisors["okam_2"]
            sup2.restart_history = [1000.0]
            sup2._trigger_auto_recovery("lens stall", 1005.0)
            self.assertEqual(sup2.state, SupervisorState.FAILED)
            self.assertFalse(sup2.to_dict()["running"])
            kill_port_mock.assert_not_called()
            kill_tree_mock.assert_not_called()
            worker_act.assert_any_call("stop")

        # Worker HTTP API failure must fail start cleanly
        with patch("core.auto_recovery.is_port_listening", return_value=True), \
             patch.object(CameraSupervisor, "_adapter_worker_action", return_value=False):
            ok, msg = mgr.supervisors["okam_1"].start("manual_start")
            self.assertFalse(ok)
            self.assertEqual(mgr.supervisors["okam_1"].state, SupervisorState.STOPPED)

    def test_structured_array_command_uses_shell_false_and_sync_updates_name(self):
        cfg_data = {
            "cameras": [
                {
                    "id": "v380-1",
                    "name": "Initial Name",
                    "port": 59984,
                    "type": "v380",
                    "cmd": ["dotnet", "run", "--password", "two words & secret", "--ip", "1.2.3.4"],
                }
            ]
        }
        mgr = AutoRecoveryManager(lambda: cfg_data)
        mgr._sync_supervisors()
        sup = mgr.supervisors["v380-1"]
        cfg_data["cameras"][0]["name"] = "Updated Name"
        mgr._sync_supervisors()
        self.assertEqual(sup.name, "Updated Name")

        mock_proc = MagicMock()
        mock_proc.pid = 8888
        mock_proc.poll.return_value = None
        with patch("core.auto_recovery.is_port_listening", return_value=False), \
             patch("core.auto_recovery.subprocess.Popen", return_value=mock_proc) as popen_mock:
            ok, _ = sup.start("manual_start")
            self.assertTrue(ok)
            popen_mock.assert_called_once()
            args, kwargs = popen_mock.call_args
            self.assertFalse(kwargs["shell"])
            self.assertEqual(args[0], ["dotnet", "run", "--password", "two words & secret", "--ip", "1.2.3.4"])


if __name__ == "__main__":
    unittest.main()

