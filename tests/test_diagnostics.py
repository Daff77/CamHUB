"""
Unit tests for CamHUB Diagnostics & Export Report Service.
Tests software version detection, system telemetry, port checks,
strict credential sanitization, ZIP bundle generation, and offline camera resilience.
"""

import os
import sys
import shutil
import tempfile
import unittest
import zipfile
import json
from unittest.mock import MagicMock, patch

from core.diagnostics_service import (
    CamHubDiagnosticsService,
    sanitize_value,
    sanitize_string,
    test_tcp_port
)


class TestDiagnosticsService(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.config = {
            "cameras": [
                {
                    "id": "v380-1",
                    "name": "Camera 1 · Indoor",
                    "port": 8080,
                    "rtspPort": 8554,
                    "type": "v380",
                    "cmd": "dotnet run --username admin --password SecretPass123. --ip 192.168.1.100"
                },
                {
                    "id": "okam-3",
                    "name": "Camera 3 · O-Kam Pro",
                    "port": 8082,
                    "type": "okam",
                    "cmd": "python adapter.py --rtsp rtsp://admin:TestOkamSecret99.@192.168.100.6:10554/live"
                }
            ],
            "notifications": {
                "telegram": {
                    "enabled": True,
                    "botToken": "123456789:ABCdefGHIjklMNOpqrSTUvwxYZ_extraSecretToken1234",
                    "chatId": "987654321"
                }
            }
        }
        self.service = CamHubDiagnosticsService(
            lambda: self.config,
            base_dir=self.test_dir
        )

    def tearDown(self):
        if os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_sanitize_string(self):
        # 1. RTSP credentials (including '@' inside password)
        raw_url = "rtsp://admin:TestOkamSecret99.@192.168.100.6:10554/live"
        s_url = sanitize_string(raw_url)
        self.assertNotIn("TestOkamSecret99.", s_url)
        self.assertEqual(s_url, "rtsp://admin:***@192.168.100.6:10554/live")

        raw_at_url = "rtsp://admin:TestP@ss@Multi99@192.168.100.6:10554/live?botToken=999888777:SecretQueryTokenValue12345"
        s_at_url = sanitize_string(raw_at_url)
        self.assertNotIn("TestP@ss", s_at_url)
        self.assertNotIn("Multi99", s_at_url)
        self.assertNotIn("SecretQueryTokenValue12345", s_at_url)
        self.assertIn("rtsp://admin:***@192.168.100.6:10554/live", s_at_url)

        # 2. CLI password flag
        raw_cli = "dotnet run --password SecretPass123. --ip 192.168.1.100"
        s_cli = sanitize_string(raw_cli)
        self.assertNotIn("SecretPass123.", s_cli)
        self.assertIn("--password [REDACTED]", s_cli)

        # 3. Telegram bot token
        raw_tg = "token 123456789:ABCdefGHIjklMNOpqrSTUvwxYZ_extraSecretToken1234 in message"
        s_tg = sanitize_string(raw_tg)
        self.assertNotIn("ABCdefGHIjklMNOpqrSTUvwxYZ_extraSecretToken1234", s_tg)
        self.assertIn("[BOT_TOKEN_REDACTED]", s_tg)

        # 4. Cross-module sanitizer parity on multi-@ URLs and query secrets
        from core.health_monitor import sanitize_sensitive_data
        from core.notification_center import sanitize_text
        from core.okam_adapter import sanitize_rtsp_url
        for fn in (sanitize_sensitive_data, sanitize_text):
            res = fn(raw_at_url)
            self.assertNotIn("Multi99", res)
            self.assertNotIn("SecretQueryTokenValue12345", res)
            self.assertIn("rtsp://admin:***@192.168.100.6:10554/live", res)
        self.assertEqual(
            sanitize_rtsp_url("rtsp://admin:TestP@ss@Multi99@192.168.100.6:10554/live"),
            "rtsp://admin:***@192.168.100.6:10554/live",
        )

    def test_sanitize_value_dict_recursive(self):
        data = {
            "credentials": {
                "password": "MySuperSecretPassword",
                "api_token": "token_abc_123",
                "normal_field": "hello world"
            },
            "commands": [
                "dotnet run --password SecretPass123.",
                "rtsp://admin:PassWord999@10.0.0.1/stream"
            ],
            "cmd": ["dotnet", "run", "--password", "ArraySecret Pass!", "--ip", "10.0.0.2"],
        }
        sanitized = sanitize_value(data)

        # Ensure all passwords and tokens are redacted
        self.assertNotIn("MySuperSecretPassword", json.dumps(sanitized))
        self.assertNotIn("token_abc_123", json.dumps(sanitized))
        self.assertNotIn("SecretPass123.", json.dumps(sanitized))
        self.assertNotIn("PassWord999", json.dumps(sanitized))
        self.assertNotIn("ArraySecret Pass!", json.dumps(sanitized))

        self.assertEqual(sanitized["credentials"]["password"], "[REDACTED]")
        self.assertEqual(sanitized["credentials"]["api_token"], "[REDACTED]")
        self.assertEqual(sanitized["credentials"]["normal_field"], "hello world")
        self.assertEqual(sanitized["cmd"][3], "[REDACTED]")

    def test_software_versions(self):
        versions = self.service.get_software_versions()
        self.assertIn("app", versions)
        self.assertIn("python", versions)
        self.assertIn("ffmpeg", versions)
        self.assertIn("dotnet", versions)
        self.assertTrue(len(versions["python"]["version"]) > 0)

    def test_system_resources(self):
        res = self.service.get_system_resources()
        self.assertIn("os", res)
        self.assertIn("process", res)
        self.assertIn("disk", res)
        self.assertIn("safeEnvironment", res)
        self.assertGreater(res["os"]["cpuCount"], 0)
        self.assertEqual(res["process"]["pid"], os.getpid())

    def test_check_ports(self):
        ports = self.service.check_ports()
        self.assertIn("dashboard", ports)
        self.assertIn("cameras", ports)
        self.assertIn("v380-1", ports["cameras"])
        self.assertIn("okam-3", ports["cameras"])

    def test_bundle_creation_and_zero_credential_leak(self):
        bundle = self.service.create_diagnostic_bundle()
        self.assertTrue(bundle["success"])
        self.assertTrue(os.path.exists(bundle["filePath"]))
        self.assertGreater(bundle["sizeBytes"], 0)
        self.assertTrue(bundle["filename"].endswith(".zip"))

        # Inspect all contents in zip
        with zipfile.ZipFile(bundle["filePath"], "r") as zf:
            names = zf.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("diagnostics_summary.md", names)
            self.assertIn("system_info.json", names)
            self.assertIn("services_status.json", names)
            self.assertIn("ports_status.json", names)
            self.assertIn("sanitized_config.json", names)
            self.assertIn("recent_errors.json", names)

            # Check zero credentials in every single file
            for fname in names:
                content = zf.read(fname).decode("utf-8")
                self.assertNotIn("SecretPass123.", content, f"Leaked SecretPass123 in {fname}")
                self.assertNotIn("TestOkamSecret99.", content, f"Leaked TestOkamSecret99. in {fname}")
                self.assertNotIn("ABCdefGHIjklMNOpqrSTUvwxYZ_extraSecretToken1234", content, f"Leaked bot token in {fname}")

    def test_bundle_creation_resilience_when_camera_offline(self):
        # Mock health monitor and supervisor where cameras are offline/failed
        mock_health = MagicMock()
        mock_health.get_all_health.return_value = {
            "v380-1": {
                "status": "OFFLINE",
                "fps": 0.0,
                "failureReason": "TCP Connection refused on port 8080",
                "reconnectCount": 5
            }
        }
        mock_supervisor = MagicMock()
        mock_supervisor.get_status.return_value = {
            "services": {
                "v380-1": {
                    "state": "FAILED",
                    "stateMessage": "Circuit breaker tripped: 5 restarts in 300s",
                    "circuitBreakerTripped": True,
                    "restartCount": 5
                }
            }
        }

        service = CamHubDiagnosticsService(
            lambda: self.config,
            base_dir=self.test_dir,
            health_monitor=mock_health,
            supervisor_manager=mock_supervisor
        )

        # Must succeed without throwing any exceptions
        bundle = service.create_diagnostic_bundle()
        self.assertTrue(bundle["success"])
        self.assertEqual(bundle["manifest"]["overallStatus"], "DEGRADED")
        self.assertGreater(bundle["manifest"]["issueCount"], 0)

    def test_list_and_delete_bundles(self):
        # Create a bundle
        bundle = self.service.create_diagnostic_bundle()
        fname = bundle["filename"]

        bundles = self.service.list_bundles()
        self.assertGreaterEqual(len(bundles), 1)
        self.assertEqual(bundles[0]["filename"], fname)

        # Delete bundle
        ok, msg = self.service.delete_bundle(fname)
        self.assertTrue(ok)
        self.assertFalse(os.path.exists(bundle["filePath"]))

        # Delete invalid filename should fail safely
        bad_ok, _ = self.service.delete_bundle("../evil.zip")
        self.assertFalse(bad_ok)


class TestPhase10DiagnosticsFixes(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="camhub_diag_p10_")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_unacknowledged_alerts_canonical_ports_null_psutil_and_critical_parity(self):
        mock_nc = MagicMock()
        mock_nc.list_notifications.return_value = []
        mock_nc.get_stats.return_value = {"totalCount": 1, "unreadCount": 0}

        mock_sup = MagicMock()
        mock_sup.get_status.return_value = {
            "services": {
                "cam-1": {"id": "cam-1", "state": "FAILED", "circuitBreakerTripped": True, "reason": "down"},
                "cam-2": {"id": "cam-2", "state": "STOPPED", "circuitBreakerTripped": False, "reason": "off"},
            }
        }

        cfg = {
            "cameras": [
                {"id": "cam-1", "name": "Canon 1", "port": 59991, "aliases": ["cam-2"]},
                {"id": "cam-2", "name": "Canon 2", "port": 59992},
            ]
        }
        svc = CamHubDiagnosticsService(
            lambda: cfg,
            base_dir=self.test_dir,
            supervisor_manager=mock_sup,
            notification_center=mock_nc,
        )

        # Recent errors checks unacknowledged_only=True
        errs = svc.get_recent_errors()
        mock_nc.list_notifications.assert_called_with(unacknowledged_only=True, limit=50)
        self.assertEqual(len(errs["offlineCameras"]), 2)

        # Canonical IDs win over aliases
        with patch("core.diagnostics_service.test_tcp_port", return_value=(False, 1.0, "closed")):
            ports = svc.check_ports(dashboard_port=3456)
        self.assertEqual(ports["dashboard"]["port"], 3456)
        self.assertEqual(ports["cameras"]["cam-2"]["name"], "Canon 2")

        # When psutil import fails, memory fields are None instead of fabricated 16GB/8GB
        real_import = __import__
        def no_psutil(name, *args, **kwargs):
            if name == "psutil":
                raise ImportError("missing psutil")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=no_psutil):
            res = svc.get_system_resources()
        self.assertIsNone(res["memory"]["totalGb"])
        self.assertFalse(res["memory"]["available"])

        # Uniform CRITICAL status across summary/Markdown/manifest + unique bundle names
        with patch("core.diagnostics_service.test_tcp_port", return_value=(False, 1.0, "closed")):
            b1 = svc.create_diagnostic_bundle(dashboard_port=3456)
            b2 = svc.create_diagnostic_bundle(dashboard_port=3456)
        self.assertNotEqual(b1["filename"], b2["filename"])
        self.assertEqual(b1["manifest"]["overallStatus"], "CRITICAL")
        with zipfile.ZipFile(b1["filePath"], "r") as zf:
            md = zf.read("diagnostics_summary.md").decode("utf-8")
            ports_json = json.loads(zf.read("ports_status.json").decode("utf-8"))
        self.assertIn("**Overall System Status:** `CRITICAL`", md)
        self.assertEqual(ports_json["dashboard"]["port"], 3456)


if __name__ == "__main__":
    unittest.main()

