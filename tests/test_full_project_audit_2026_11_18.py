"""
Comprehensive Regression & Security Suite for Full Project Audit (2026-11-18).
Covers:
  1. Zero hardcoded camera credentials in tracked source, docs, and test files.
  2. ${ENV_VAR} expansion in load_config().
  3. Untrusted X-Forwarded-For / X-Forwarded-Host spoofing prevention vs trusted loopback proxy.
  4. HTTP security hardening headers (nosniff, SAMEORIGIN, strict-origin-when-cross-origin).
  5. Query-string secret & Telegram bot token sanitization across health & diagnostics modules.
  6. Safe subprocess execution (shell=False) in AutoRecoveryManager process/port helpers.
  7. ONVIF PTZ XML injection escaping, invalid zoom speed resilience, preset bounds, and runtime isolation.
  8. Diagnostics nested health/storage schema parsing, recentLogs thread-safety, and live bound port check.
  9. Events API numeric input validation (400), bulk clear (?all=true), and disabled-AI guard (503).
 10. Persistent camera config overrides (camera_overrides.json) without clobbering internal streamPath.
 11. Enriched /api/health telemetry schema & RecordingManager.get_active_camera_ids().

All tests run in isolated temporary directories without touching real recordings, configs, or cameras.
"""

import io
import json
import os
import re
import shutil
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import MagicMock, patch
from urllib.request import HTTPErrorProcessor, Request, build_opener

from PIL import Image

from core.auto_recovery import kill_port_owner, kill_process_tree
from core.auth_manager import AuthManager
from core.diagnostics_service import CamHubDiagnosticsService, sanitize_string
from core.health_monitor import sanitize_sensitive_data
from core.ptz_service import CamHubPTZService
from server import BASE_DIR, CamHubRuntime, create_camhub_handler, load_config


class _NoRaiseProcessor(HTTPErrorProcessor):
    def http_response(self, request, response):
        return response

    https_response = http_response


def _http_call(url: str, method: str = "GET", headers: dict = None, json_body: dict = None):
    hdrs = dict(headers or {})
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = Request(url, data=data, headers=hdrs, method=method)
    opener = build_opener(_NoRaiseProcessor)
    with opener.open(req, timeout=5.0) as resp:
        raw = resp.read()
        resp_headers = {k.lower(): v for k, v in resp.info().items()}
        return resp.status, resp_headers, raw


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (64, 36), color=(30, 90, 160))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


class TestFullProjectAuditFixes(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="camhub_full_audit_")
        self.web_dir = os.path.join(self.tmp_dir, "web")
        os.makedirs(self.web_dir, exist_ok=True)
        with open(os.path.join(self.web_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<!doctype html><html><body>CamHUB Test</body></html>")

        self.config_dir = os.path.join(self.tmp_dir, "config")
        os.makedirs(self.config_dir, exist_ok=True)
        self.base_config = {
            "cameras": [
                {
                    "id": "v380-1",
                    "name": "Camera 1, Indoor",
                    "type": "v380",
                    "ip": "192.168.100.24",
                    "port": 18080,
                    "streamPath": "/stream.mjpg",
                    "snapshotPath": "/snapshot",
                },
                {
                    "id": "okam_1",
                    "name": "O-Kam 1",
                    "type": "okam",
                    "ip": "192.168.100.6",
                    "port": 18082,
                    "streamPath": "/api/cameras/okam_1/stream.mjpg",
                    "snapshotPath": "/api/cameras/okam_1/snapshot",
                    "aliases": ["okam-3"],
                },
            ],
            "aiDetection": {"enabled": False},
        }

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _start_isolated_server(self):
        cfg_copy = json.loads(json.dumps(self.base_config))
        rt = CamHubRuntime(
            base_dir=self.tmp_dir,
            static_dir=self.web_dir,
            config_provider=lambda: json.loads(json.dumps(cfg_copy)),
            enable_ai_on_init=False,
        )
        rt.auth_manager.set_user("admin", "AdminStrongPass!99", role="admin")
        rt.auth_manager.set_user("viewer", "ViewerStrongPass!99", role="viewer")
        _, _, admin_sess = rt.auth_manager.authenticate_credentials("admin", "AdminStrongPass!99", client_key="t-admin")
        _, _, viewer_sess = rt.auth_manager.authenticate_credentials("viewer", "ViewerStrongPass!99", client_key="t-viewer")
        admin_tok = admin_sess["token"]
        viewer_tok = viewer_sess["token"]

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), create_camhub_handler(rt))
        httpd.daemon_threads = True
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        port = httpd.server_address[1]
        return rt, httpd, f"http://127.0.0.1:{port}", admin_tok, viewer_tok

    # 1. Credential Hygiene Scan
    def test_zero_hardcoded_real_credentials_in_tracked_files(self):
        scan_dirs = ["core", "web", "docs", "tests"]
        scan_files = [os.path.join(BASE_DIR, "server.py"), os.path.join(BASE_DIR, "README.md")]
        for d in scan_dirs:
            full_d = os.path.join(BASE_DIR, d)
            if not os.path.isdir(full_d):
                continue
            for root, _, files in os.walk(full_d):
                for fn in files:
                    if fn.endswith((".py", ".js", ".html", ".css", ".md")):
                        scan_files.append(os.path.join(root, fn))

        # Ensure no unmasked non-placeholder RTSP credentials exist in production source/docs,
        # and only clearly synthetic fixture strings exist in unit tests.
        rtsp_cred_re = re.compile(r"rtsp://[A-Za-z0-9_.-]+:([^@\s\"'`]+)@")
        allowed_prod_placeholders = {
            "***",
            "YOUR_PASSWORD",
            "YOUR_RTSP_PASSWORD",
            "<PASSWORD>",
            "PASSWORD",
        }
        for path in scan_files:
            rel = os.path.relpath(path, BASE_DIR).replace("\\", "/")
            is_test_file = rel.startswith("tests/")
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            for match in rtsp_cred_re.finditer(content):
                pwd = match.group(1)
                if is_test_file:
                    is_safe = (
                        pwd in allowed_prod_placeholders
                        or pwd.startswith(("${", "<", "SecretPass", "Test", "PassWord", "DynamicEnv", "pass", "secret"))
                    )
                else:
                    is_safe = pwd in allowed_prod_placeholders or pwd.startswith(("${", "<"))
                self.assertTrue(
                    is_safe,
                    f"Unexpected hardcoded RTSP password pattern found in {rel}",
                )

    # 2. ${ENV_VAR} and ${ENV_VAR:-default} + .env Config Expansion
    def test_env_var_expansion_in_load_config(self):
        env_file = os.path.join(self.tmp_dir, ".env")
        with open(env_file, "w", encoding="utf-8") as ef:
            ef.write("CAMHUB_UNITTEST_DOTENV_USER=envuser1\n")

        cfg_file = os.path.join(self.config_dir, "services_config.json")
        with open(cfg_file, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "cameras": [
                        {
                            "id": "okam_1",
                            "ip": "${CAMHUB_UNITTEST_UNSET_IP:-192.168.100.6}",
                            "rtspUrl": "rtsp://${CAMHUB_UNITTEST_DOTENV_USER:-fallback}:${CAMHUB_UNITTEST_RTSP_PW}@192.168.1.50:554/live",
                        }
                    ]
                },
                f,
            )
        with patch.dict(os.environ, {"CAMHUB_UNITTEST_RTSP_PW": "DynamicEnvSecret42"}, clear=False):
            os.environ.pop("CAMHUB_UNITTEST_UNSET_IP", None)
            os.environ.pop("CAMHUB_UNITTEST_DOTENV_USER", None)
            try:
                with patch("server.BASE_DIR", self.tmp_dir), patch("server.CONFIG_FILE", cfg_file):
                    loaded = load_config()
            finally:
                os.environ.pop("CAMHUB_UNITTEST_DOTENV_USER", None)
        self.assertEqual(loaded["cameras"][0]["ip"], "192.168.100.6")
        self.assertEqual(
            loaded["cameras"][0]["rtspUrl"],
            "rtsp://envuser1:DynamicEnvSecret42@192.168.1.50:554/live",
        )

    # 3. Trusted Proxy Validation (X-Forwarded-For / X-Forwarded-Host)
    def test_untrusted_peer_cannot_spoof_forwarded_headers(self):
        am = AuthManager(
            base_dir=self.tmp_dir,
            config_provider=lambda: {"security": {"trustedProxyIps": ["10.99.0.1"]}},
        )
        self.assertTrue(am.is_trusted_proxy_peer("127.0.0.1"))
        self.assertTrue(am.is_trusted_proxy_peer("::1"))
        self.assertTrue(am.is_trusted_proxy_peer("10.99.0.1"))
        self.assertFalse(am.is_trusted_proxy_peer("192.168.1.200"))

        spoof_headers = {
            "Host": "192.168.1.10:3000",
            "X-Forwarded-Host": "evil.attacker.example",
            "X-Forwarded-Proto": "https",
        }
        # Untrusted LAN peer trying to whitelist evil.attacker.example via X-Forwarded-Host -> BLOCKED
        self.assertFalse(
            am.is_origin_allowed("https://evil.attacker.example", spoof_headers, client_ip="192.168.1.200")
        )
        # Trusted loopback reverse proxy forwarding public tunnel domain -> ALLOWED
        self.assertTrue(
            am.is_origin_allowed("https://evil.attacker.example", spoof_headers, client_ip="127.0.0.1")
        )

    # 4. Security Hardening Headers
    def test_security_headers_present_on_static_and_api_responses(self):
        rt, httpd, base_url, admin_tok, _ = self._start_isolated_server()
        try:
            for path in ("/", "/api/auth/session"):
                status, headers, _ = _http_call(
                    f"{base_url}{path}",
                    headers={"Authorization": f"Bearer {admin_tok}"},
                )
                self.assertEqual(status, 200)
                self.assertEqual(headers.get("x-content-type-options"), "nosniff")
                self.assertEqual(headers.get("x-frame-options"), "SAMEORIGIN")
                self.assertEqual(headers.get("referrer-policy"), "strict-origin-when-cross-origin")
        finally:
            httpd.shutdown()
            httpd.server_close()
            rt.stop_background_services(shutdown_children=False)

    # 5. Query-String & Bot Token Sanitization
    def test_query_string_and_bot_token_sanitization(self):
        sample = (
            "POST /api/notifications/test-telegram?botToken=123456789:ABCDEFghijklMNOPqrstUVWXyz123456"
            "&password=SuperSecret99&bootstrapToken=boot_secret_xyz"
        )
        for fn in (sanitize_sensitive_data, sanitize_string):
            out = fn(sample)
            self.assertNotIn("SuperSecret99", out)
            self.assertNotIn("boot_secret_xyz", out)
            self.assertNotIn("ABCDEFghijklMNOPqrstUVWXyz123456", out)

    # 6. Auto-Recovery Safe Subprocess Calls (shell=False)
    def test_auto_recovery_process_helpers_never_use_shell_true(self):
        with patch("core.auto_recovery.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stdout="")
            kill_process_tree(424242)
            for call in mock_run.call_args_list:
                self.assertFalse(call.kwargs.get("shell", False))
                self.assertIsInstance(call.args[0], list)

        with patch("core.auto_recovery.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(
                returncode=0,
                stdout="  TCP    127.0.0.1:18080    0.0.0.0:0    LISTENING    515151\r\n",
            )
            with patch("core.auto_recovery.os.getpid", return_value=1111):
                kill_port_owner(18080)
            for call in mock_run.call_args_list:
                self.assertFalse(call.kwargs.get("shell", False))
                self.assertIsInstance(call.args[0], list)

    # 7. PTZ XML Escaping, Zoom Input Resilience & Runtime Preset Isolation
    def test_ptz_xml_escaping_zoom_validation_and_runtime_isolation(self):
        presets_path = os.path.join(self.tmp_dir, "config", "ptz_presets.json")
        ptz = CamHubPTZService(
            lambda: {
                "cameras": [
                    {
                        "id": "v380-1",
                        "name": "Cam 1",
                        "type": "v380",
                        "ip": "127.0.0.1",
                        "port": 18080,
                    }
                ]
            },
            presets_file=presets_path,
        )
        captured_xml = []

        def fake_soap(port, soap_action, body_xml):
            captured_xml.append(body_xml)
            return True, "SOAP OK"

        with patch.object(ptz, "_is_port_listening", return_value=True):
            with patch.object(ptz, "_send_onvif_soap", side_effect=fake_soap):
                ok, _ = ptz.preset_set("v380-1", 1, name='Lobby</tptz:PresetName><Injected a="1">&')
                self.assertTrue(ok)
                self.assertEqual(len(captured_xml), 1)
                self.assertNotIn("</tptz:PresetName><Injected", captured_xml[0])
                self.assertIn("&lt;/tptz:PresetName&gt;&lt;Injected", captured_xml[0])

                # Invalid non-numeric zoom speed should be clamped safely, never raise ValueError
                ok_zoom, _ = ptz.zoom("v380-1", "in", speed="invalid_speed")
                self.assertTrue(ok_zoom)

                # Out-of-bounds preset ID rejected
                ok_bad, _ = ptz.preset_set("v380-1", 99, name="Invalid")
                self.assertFalse(ok_bad)

        # Verify CamHubRuntime isolates presets_file inside base_dir
        rt = CamHubRuntime(
            base_dir=self.tmp_dir,
            static_dir=self.web_dir,
            config_provider=lambda: self.base_config,
            enable_ai_on_init=False,
        )
        try:
            self.assertTrue(
                os.path.abspath(rt.ptz_service.presets_file).startswith(os.path.abspath(self.tmp_dir))
            )
        finally:
            rt.stop_background_services(shutdown_children=False)

    # 8. Diagnostics Nested Schema & Live Bound Port Check
    def test_diagnostics_nested_health_storage_schema_and_live_port(self):
        health_mock = MagicMock()
        health_mock.get_all_health.return_value = {
            "cameras": {
                "v380-1": {
                    "name": "Camera 1",
                    "status": "OFFLINE",
                    "reason": "Port 18080 closed",
                    "checks": {"portListening": False, "streamFrozen": False},
                    "metrics": {"fps": 0.0, "latencyMs": 0},
                },
                "okam_1": {
                    "name": "O-Kam 1",
                    "status": "DEGRADED",
                    "reason": "Frame stale",
                    "checks": {"portListening": True, "streamFrozen": True},
                    "metrics": {"fps": 1.2, "latencyMs": 240},
                },
            }
        }
        sup_mock = MagicMock()
        sup_mock.get_status.return_value = {
            "services": {
                "v380-1": {
                    "id": "v380-1",
                    "name": "Camera 1",
                    "state": "FAILED",
                    "running": False,
                    "circuitBreakerTripped": True,
                    "recentRestartCount": 5,
                    "reason": "Max restarts exceeded",
                }
            }
        }
        store_mock = MagicMock()
        store_mock.get_storage_overview.return_value = {
            "disk": {"totalGb": 500.0, "usedGb": 460.0, "freeGb": 40.0, "usedPercent": 92.0},
            "recordings": {"totalMb": 12.0, "fileCount": 2},
            "events": {"totalMb": 1.0, "fileCount": 3},
            "alerts": {"level": "CRITICAL", "message": "Disk above 90%"},
        }

        diag = CamHubDiagnosticsService(
            lambda: self.base_config,
            base_dir=self.tmp_dir,
            health_monitor=health_mock,
            supervisor_manager=sup_mock,
            storage_manager=store_mock,
        )
        errs = diag.get_recent_errors()
        self.assertEqual(len(errs["offlineCameras"]), 1)
        self.assertEqual(errs["offlineCameras"][0]["message"], "Max restarts exceeded")
        self.assertEqual(len(errs["circuitBreakers"]), 1)
        self.assertEqual(errs["circuitBreakers"][0]["restarts"], 5)
        self.assertEqual(len(errs["healthFailures"]), 2)
        frozen_entry = next(h for h in errs["healthFailures"] if h["cameraId"] == "okam_1")
        self.assertTrue(frozen_entry["isFrozen"])
        self.assertEqual(frozen_entry["reason"], "Frame stale")
        self.assertEqual(len(errs["storageWarnings"]), 1)

        md = diag.generate_markdown_summary(
            software=diag.get_software_versions(),
            resources=diag.get_system_resources(),
            ports=diag.check_ports(),
            telemetry=diag.get_services_telemetry(),
            errors=errs,
        )
        self.assertIn("CRITICAL", md)
        self.assertIn("Port 18080 closed", md)
        self.assertIn("1.2", md)

        # Also test live HTTP /api/diagnostics/summary bound port detection
        rt, httpd, base_url, admin_tok, _ = self._start_isolated_server()
        try:
            status, _, raw = _http_call(
                f"{base_url}/api/diagnostics/summary",
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            self.assertEqual(status, 200)
            payload = json.loads(raw.decode("utf-8"))
            self.assertEqual(payload["ports"]["dashboard"]["status"], "OPEN")
            self.assertIsInstance(payload.get("recentLogs"), list)
            self.assertGreaterEqual(len(payload["recentLogs"]), 1)
            self.assertIn("uptimeSeconds", payload)
            self.assertIn("aiProvider", payload)
        finally:
            httpd.shutdown()
            httpd.server_close()
            rt.stop_background_services(shutdown_children=False)

    # 9. Events API Validation, Bulk Clear & AI Disabled Guard
    def test_events_validation_bulk_clear_and_disabled_ai_guard(self):
        rt, httpd, base_url, admin_tok, _ = self._start_isolated_server()
        try:
            auth_hdr = {"Authorization": f"Bearer {admin_tok}"}

            # Invalid minScore -> 400 Bad Request
            st_bad, _, _ = _http_call(f"{base_url}/api/events?minScore=not_a_float", headers=auth_hdr)
            self.assertEqual(st_bad, 400)

            # AI disabled -> POST /api/ai/detect returns 503 Service Unavailable (not 500)
            st_ai, _, _ = _http_call(f"{base_url}/api/ai/detect?id=v380-1", method="POST", headers=auth_hdr)
            self.assertEqual(st_ai, 503)

            # Seed 2 synthetic events and bulk-clear via DELETE /api/events?all=true
            jpg = _make_jpeg_bytes()
            for cid, cname in (("v380-1", "Camera 1"), ("okam_1", "O-Kam 1")):
                rt.motion_service._record_event(
                    {
                        "cameraId": cid,
                        "cameraName": cname,
                        "score": 45.0,
                        "timestamp": 1760000000000,
                        "isoTime": "2026-11-18T00:00:00",
                        "durationSeconds": 4.0,
                        "boundingBox": {"x": 0.1, "y": 0.1, "width": 0.3, "height": 0.3},
                    },
                    jpg,
                )
            self.assertEqual(len(rt.motion_service.list_events()), 2)

            st_del, _, raw_del = _http_call(f"{base_url}/api/events?all=true", method="DELETE", headers=auth_hdr)
            self.assertEqual(st_del, 200)
            del_data = json.loads(raw_del.decode("utf-8"))
            self.assertEqual(del_data["clearedCount"], 2)
            self.assertEqual(len(rt.motion_service.list_events()), 0)
        finally:
            httpd.shutdown()
            httpd.server_close()
            rt.stop_background_services(shutdown_children=False)

    # 9b. NotificationCenter Disk Persistence Across Reloads
    def test_notification_center_disk_reload_persistence(self):
        from core.notification_center import NotificationCenter

        nc1 = NotificationCenter(lambda: self.base_config, base_dir=self.tmp_dir)
        nc1.simulate_event(category="camera_offline", camera_id="v380-1", camera_name="Camera 1", severity="critical")
        self.assertEqual(len(nc1.list_notifications()), 1)
        nc1.stop()

        nc2 = NotificationCenter(lambda: self.base_config, base_dir=self.tmp_dir)
        try:
            reloaded = nc2.list_notifications()
            self.assertEqual(len(reloaded), 1)
            self.assertEqual(reloaded[0]["cameraId"], "v380-1")
        finally:
            nc2.stop()

    # 10. Persistent Camera Config Overrides & Enriched Health Telemetry
    def test_camera_config_persistence_and_enriched_health(self):
        rt, httpd, base_url, admin_tok, viewer_tok = self._start_isolated_server()
        try:
            admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
            viewer_hdr = {"Authorization": f"Bearer {viewer_tok}"}

            # Viewer cannot modify camera config
            st_v, _, _ = _http_call(
                f"{base_url}/api/cameras/config",
                method="POST",
                headers=viewer_hdr,
                json_body={"cameraId": "v380-1", "name": "Hacked"},
            )
            self.assertEqual(st_v, 403)

            # Admin updates camera name, IP, and UI streamUrl
            st_a, _, raw_a = _http_call(
                f"{base_url}/api/cameras/config",
                method="POST",
                headers=admin_hdr,
                json_body={
                    "cameraId": "v380-1",
                    "name": "Lobby Entrance HD",
                    "ip": "192.168.100.77",
                    "streamUrl": "/proxy/stream/v380-1",
                },
            )
            self.assertEqual(st_a, 200)
            resp_a = json.loads(raw_a.decode("utf-8"))
            self.assertEqual(resp_a["name"], "Lobby Entrance HD")
            self.assertEqual(resp_a["uiStreamUrl"], "/proxy/stream/v380-1")
            # Internal decoder streamPath must remain /stream.mjpg
            self.assertEqual(resp_a["streamPath"], "/stream.mjpg")

            # Verify /api/health enriched schema
            st_h, _, raw_h = _http_call(f"{base_url}/api/health", headers=viewer_hdr)
            self.assertEqual(st_h, 200)
            h_data = json.loads(raw_h.decode("utf-8"))
            self.assertIn("uptimeSeconds", h_data)
            self.assertIn("system", h_data)
            self.assertIn("activeRecordingCameras", h_data)
            self.assertIsInstance(h_data["activeRecordingCameras"], list)
        finally:
            httpd.shutdown()
            httpd.server_close()
            rt.stop_background_services(shutdown_children=False)

        # Reload a brand-new CamHubRuntime on same base_dir -> override persists!
        rt2 = CamHubRuntime(
            base_dir=self.tmp_dir,
            static_dir=self.web_dir,
            config_provider=lambda: json.loads(json.dumps(self.base_config)),
            enable_ai_on_init=False,
        )
        try:
            merged_cams = rt2.config_provider()["cameras"]
            cam1 = next(c for c in merged_cams if c["id"] == "v380-1")
            self.assertEqual(cam1["name"], "Lobby Entrance HD")
            self.assertEqual(cam1["ip"], "192.168.100.77")
            self.assertEqual(cam1["streamPath"], "/stream.mjpg")
        finally:
            rt2.stop_background_services(shutdown_children=False)

    def test_phase11_http_proxies_validation_ptz_speed_and_delete_guards(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer

        captured_upstream = []

        class MockUpstream(BaseHTTPRequestHandler):
            def do_GET(self):
                captured_upstream.append(self.path)
                if self.path == "/custom/snap":
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"stale")
                elif self.path.startswith("/custom/metrics"):
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"sourceFps":12}')
                elif self.path == "/custom/stream":
                    self.send_response(503)
                    self.end_headers()
                    self.wfile.write(b"busy")
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *args):
                pass

        up_srv = HTTPServer(("127.0.0.1", 0), MockUpstream)
        up_port = up_srv.server_address[1]
        up_thread = threading.Thread(target=up_srv.serve_forever, daemon=True)
        up_thread.start()

        cfg = {
            "cameras": [
                {
                    "id": "okam_1",
                    "name": "Fixed 1",
                    "port": up_port,
                    "type": "okam",
                    "ptzSupported": False,
                    "snapshotPath": "/custom/snap",
                    "metricsPath": "/custom/metrics",
                    "streamPath": "/custom/stream",
                },
                {
                    "id": "okam_2",
                    "name": "PTZ 2",
                    "port": up_port,
                    "type": "okam",
                    "ptzSupported": True,
                    "onvifHost": "192.0.2.9",
                },
            ]
        }
        rt = CamHubRuntime(
            base_dir=self.tmp_dir,
            static_dir=self.web_dir,
            config_provider=lambda: cfg,
            enable_ai_on_init=False,
        )
        rt.auth_manager.set_user("admin1", "AdminPass!1234", role="admin")
        _, _, admin_sess = rt.auth_manager.authenticate_credentials("admin1", "AdminPass!1234", client_key="t-p11")
        admin_tok = admin_sess["token"]

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), create_camhub_handler(rt))
        httpd.daemon_threads = True
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base_url = f"http://127.0.0.1:{httpd.server_address[1]}"

        try:
            hdr = {"Authorization": f"Bearer {admin_tok}"}

            # /api/cameras includes ptzSupported accurately
            st_cams, _, raw_cams = _http_call(f"{base_url}/api/cameras", headers=hdr)
            self.assertEqual(st_cams, 200)
            cams = json.loads(raw_cams.decode("utf-8"))["cameras"]
            by_id = {c["id"]: c for c in cams}
            self.assertFalse(by_id["okam_1"]["ptzSupported"])
            self.assertTrue(by_id["okam_2"]["ptzSupported"])

            # Proxy routes honor explicit paths and quote clientFps + propagate 503
            st_snap, _, _ = _http_call(f"{base_url}/proxy/snapshot/okam_1", headers=hdr)
            self.assertEqual(st_snap, 503)
            st_stream, _, _ = _http_call(f"{base_url}/proxy/stream/okam_1", headers=hdr)
            self.assertEqual(st_stream, 503)
            st_met, _, _ = _http_call(f"{base_url}/proxy/metrics/okam_1?clientFps=12%26evil%3D1", headers=hdr)
            self.assertEqual(st_met, 200)
            self.assertIn("/custom/snap", captured_upstream)
            self.assertIn("/custom/stream", captured_upstream)
            self.assertTrue(any(p.startswith("/custom/metrics?clientFps=") and "&evil=" not in p for p in captured_upstream))

            # PTZ speed=0 preserved (not coerced to 0.5) & preset message 1-10
            recorded_speeds = []
            def fake_move(cid, direction, speed=0.5, duration_ms=None, mode="continuous"):
                recorded_speeds.append(speed)
                return True, "OK"
            with patch.object(rt.ptz_service, "move", side_effect=fake_move):
                st_ptz, _, _ = _http_call(
                    f"{base_url}/api/ptz/move?id=okam_2",
                    method="POST",
                    headers=hdr,
                    json_body={"direction": "left", "speed": 0},
                )
                self.assertEqual(st_ptz, 200)
            self.assertEqual(recorded_speeds, [0])

            st_pre_miss, _, raw_pre_miss = _http_call(
                f"{base_url}/api/ptz/preset?id=okam_2&action=goto",
                method="POST",
                headers=hdr,
                json_body={},
            )
            self.assertEqual(st_pre_miss, 400)
            self.assertIn("1-10", json.loads(raw_pre_miss.decode("utf-8"))["error"])

            # Recording duration validation rejects negative/NaN/string with 400 & accepts floats
            st_bad_dur, _, _ = _http_call(
                f"{base_url}/api/recordings/trigger-motion?id=okam_1",
                method="POST",
                headers=hdr,
                json_body={"duration": "abc"},
            )
            self.assertEqual(st_bad_dur, 400)
            with patch.object(rt.recording_manager, "trigger_motion_recording", return_value=(True, "ok")) as rec_trig:
                st_flt_dur, _, _ = _http_call(
                    f"{base_url}/api/recordings/trigger-motion?id=okam_1",
                    method="POST",
                    headers=hdr,
                    json_body={"duration": 14.6},
                )
                self.assertEqual(st_flt_dur, 200)
                rec_trig.assert_called_once_with("okam_1", duration=14.6)

            with patch.object(rt.recording_manager, "start_recording", return_value=(True, "ok")) as rec_start:
                st_frac_man, _, _ = _http_call(
                    f"{base_url}/api/recordings/start?id=okam_1",
                    method="POST",
                    headers=hdr,
                    json_body={"duration": 0.25},
                )
                self.assertEqual(st_frac_man, 200)
                rec_start.assert_called_once_with("okam_1", mode="manual", duration=0.25)

            # DELETE /api/notifications requires ?id= or explicit ?all=true
            rt.notification_center.notify("camera_offline", "okam_1", "O-Kam 1", "critical", "Down", "Offline")
            st_del_no_args, _, _ = _http_call(f"{base_url}/api/notifications", method="DELETE", headers=hdr)
            self.assertEqual(st_del_no_args, 400)
            self.assertEqual(rt.notification_center.get_stats()["totalCount"], 1)
            st_del_all, _, _ = _http_call(f"{base_url}/api/notifications?all=true", method="DELETE", headers=hdr)
            self.assertEqual(st_del_all, 200)
            self.assertEqual(rt.notification_center.get_stats()["totalCount"], 0)
        finally:
            httpd.shutdown()
            httpd.server_close()
            up_srv.shutdown()
            up_srv.server_close()
            rt.stop_background_services(shutdown_children=False)


if __name__ == "__main__":
    unittest.main()
