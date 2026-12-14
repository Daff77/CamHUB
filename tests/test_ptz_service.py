"""
Unit tests for CamHub PTZ Service & Controller
Tests multi-direction pan/tilt/zoom, step pulses, preset management, and auxiliary controls.
"""

import os
import json
import time
import shutil
import unittest
import tempfile
from unittest.mock import patch, MagicMock

from core.ptz_service import (
    CamHubPTZService,
    VALID_DIRECTIONS,
    VALID_AUX_COMMANDS,
    DEFAULT_PRESETS
)


class TestCamHubPTZService(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.presets_file = os.path.join(self.test_dir, "ptz_presets.json")
        
        self.mock_config = {
            "cameras": [
                {
                    "id": "v380-1",
                    "name": "Camera 1 · Indoor",
                    "port": 8080,
                    "type": "v380"
                },
                {
                    "id": "v380-2",
                    "name": "Camera 2 · Garage",
                    "port": 8081,
                    "type": "v380"
                },
                {
                    "id": "okam-3",
                    "name": "Camera 3 · O-Kam Pro",
                    "port": 8082,
                    "type": "okam"
                }
            ]
        }
        
        self.service = CamHubPTZService(
            config_loader=lambda: self.mock_config,
            presets_file=self.presets_file
        )

    def test_okam_ptz_uses_native_endpoint_and_profile(self):
        camera = self.mock_config["cameras"][2]
        camera.update(onvifHost="192.0.2.2", onvifPort="10080", onvifProfileToken="PROFILE_000")
        with patch.object(self.service, "_is_port_listening", return_value=True), \
                patch("core.ptz_service.urlopen") as urlopen:
            response = urlopen.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b""
            self.assertTrue(self.service.move("okam-3", "left")[0])
            self.assertTrue(self.service.stop("okam-3")[0])

        move, stop = [call.args[0] for call in urlopen.call_args_list]
        for request in (move, stop):
            self.assertEqual(request.full_url, "http://192.0.2.2:10080/onvif/ptz_services")
            self.assertIn(b"<tptz:ProfileToken>PROFILE_000</tptz:ProfileToken>", request.data)
        self.assertIn(b"<tptz:ContinuousMove>", move.data)
        self.assertIn(b"<tptz:Stop>", stop.data)

    def tearDown(self):
        # Stop any active timers
        with self.service.lock:
            for t in self.service.stop_timers.values():
                t.cancel()
            self.service.stop_timers.clear()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_initial_presets_loaded(self):
        """Verify default presets are loaded when no presets file exists."""
        presets = self.service.get_presets("v380-1")
        self.assertIsInstance(presets, list)
        self.assertEqual(len(presets), 5)
        self.assertEqual(presets[0]["name"], "Preset 1 · Center / Home")
        self.assertTrue(presets[0]["configured"])

    def test_preset_set_and_persistence(self):
        """Verify setting a preset updates memory and saves to file atomically."""
        ok, msg = self.service.preset_set("v380-1", 4, name="Area Khusus")
        self.assertTrue(ok)
        self.assertIn("Saved preset 4", msg)
        
        # Check in-memory
        presets = self.service.get_presets("v380-1")
        p4 = next(p for p in presets if p["id"] == 4)
        self.assertTrue(p4["configured"])
        self.assertEqual(p4["name"], "Area Khusus")
        
        # Check on-disk persistence
        self.assertTrue(os.path.exists(self.presets_file))
        with open(self.presets_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("v380-1", data)
        p4_disk = next(p for p in data["v380-1"] if p["id"] == 4)
        self.assertEqual(p4_disk["name"], "Area Khusus")

    def test_preset_clear(self):
        """Verify clearing a preset resets configured flag."""
        # Set first
        self.service.preset_set("v380-1", 2, name="Pintu Samping")
        # Now clear
        ok, msg = self.service.preset_clear("v380-1", 2)
        self.assertTrue(ok)
        
        presets = self.service.get_presets("v380-1")
        p2 = next(p for p in presets if p["id"] == 2)
        self.assertFalse(p2["configured"])

    def test_direction_validation(self):
        """Verify valid directions pass and invalid directions fail cleanly."""
        for d in VALID_DIRECTIONS:
            # We mock _is_port_listening to return True and mock http call
            with patch.object(self.service, "_is_port_listening", return_value=True), \
                 patch.object(self.service, "_send_http_command", return_value=(True, "OK")), \
                 patch.object(self.service, "_send_onvif_soap", return_value=(True, "OK")):
                ok, msg = self.service.move("v380-1", d)
                self.assertTrue(ok, f"Direction {d} failed: {msg}")

        # Invalid direction
        ok, msg = self.service.move("v380-1", "backflip")
        self.assertFalse(ok)
        self.assertIn("Invalid direction", msg)

    def test_speed_clamping(self):
        """Verify speed is clamped within [0.1, 1.0]."""
        with patch.object(self.service, "_is_port_listening", return_value=True), \
             patch.object(self.service, "_send_http_command", return_value=(True, "OK")):
            self.service.move("v380-1", "up", speed=2.5)
            self.assertEqual(self.service.motion_state["v380-1"]["speed"], 1.0)
            
            self.service.move("v380-1", "up", speed=-0.8)
            self.assertEqual(self.service.motion_state["v380-1"]["speed"], 0.1)

    def test_step_mode_auto_stop(self):
        """Verify step mode schedules an auto-stop timer."""
        with patch.object(self.service, "_is_port_listening", return_value=True), \
             patch.object(self.service, "_send_http_command", return_value=(True, "OK")):
            ok, msg = self.service.move("v380-1", "left", mode="step", duration_ms=100)
            self.assertTrue(ok)
            self.assertIn("v380-1", self.service.stop_timers)
            
            # Wait for auto-stop to trigger (100ms)
            time.sleep(0.2)
            self.assertFalse(self.service.motion_state.get("v380-1", {}).get("is_moving", False))

    def test_auxiliary_commands(self):
        """Verify auxiliary commands dispatch correctly and invalid commands reject."""
        for aux in VALID_AUX_COMMANDS:
            with patch.object(self.service, "_is_port_listening", return_value=True), \
                 patch.object(self.service, "_send_http_command", return_value=(True, "OK")) as mock_http:
                ok, msg = self.service.auxiliary("v380-1", aux)
                self.assertTrue(ok)
                mock_http.assert_called_once()

        # Invalid command
        ok, msg = self.service.auxiliary("v380-1", "disco_mode")
        self.assertFalse(ok)
        self.assertIn("Invalid auxiliary command", msg)

    def test_offline_camera_handling(self):
        """Verify operations on an offline camera fail gracefully with descriptive error."""
        with patch.object(self.service, "_is_port_listening", return_value=False):
            ok, msg = self.service.move("v380-2", "up")
            self.assertFalse(ok)
            self.assertIn("offline", msg.lower())

    def test_get_status_structure(self):
        """Verify get_status returns complete telemetry and capabilities payload."""
        with patch.object(self.service, "_is_port_listening", return_value=True):
            status = self.service.get_status("v380-1")
            self.assertEqual(status["cameraId"], "v380-1")
            self.assertTrue(status["supported"])
            self.assertTrue(status["online"])
            self.assertIn("capabilities", status)
            self.assertTrue(status["capabilities"]["panTilt"])
            self.assertTrue(status["capabilities"]["presets"])
            self.assertEqual(status["capabilities"]["maxPresets"], 10)
            self.assertIn("presets", status)
            self.assertEqual(len(status["presets"]), 5)


class TestPhase9PTZFixes(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="camhub_ptz_p9_")
        self.presets_file = os.path.join(self.test_dir, "ptz_presets.json")
        self.cfg = {
            "cameras": [
                {"id": "v380-1", "name": "Indoor", "port": 8080, "type": "v380"},
                {"id": "okam_1", "name": "Fixed 1", "port": 8082, "type": "okam", "aliases": ["okam-3"]},
                {
                    "id": "okam_2",
                    "name": "PTZ 2",
                    "port": 8082,
                    "type": "okam",
                    "ptzSupported": True,
                    "aliases": ["okam-2"],
                    "onvifHost": "192.0.2.10",
                    "onvifPort": 10080,
                    "onvifUsername": "admin",
                    "onvifPassword": "TestPtzPassword",
                    "onvifProfileToken": "PROFILE_000",
                },
                {"id": "okam_3", "name": "Fixed 3", "port": 8082, "type": "okam"},
            ]
        }
        self.svc = CamHubPTZService(config_loader=lambda: self.cfg, presets_file=self.presets_file)

    def tearDown(self):
        with self.svc.lock:
            for t in self.svc.stop_timers.values():
                t.cancel()
            self.svc.stop_timers.clear()
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_fixed_lenses_unsupported_and_okam2_direct_onvif_wsse(self):
        with patch.object(self.svc, "_is_port_listening", return_value=False), \
             patch.object(self.svc, "_probe_tcp", return_value=False):
            self.assertFalse(self.svc.get_status("okam_1")["supported"])
            self.assertFalse(self.svc.get_status("okam_3")["supported"])
            self.assertEqual(self.svc.get_status("okam_1")["capabilities"]["maxPresets"], 0)
            ok_move, msg_move = self.svc.move("okam_1", "left")
            self.assertFalse(ok_move)

        st2 = self.svc.get_status("okam_2")
        self.assertTrue(st2["supported"])
        self.assertEqual(st2["capabilities"]["maxPresets"], 10)

        # Direct ONVIF works when port 8082 is down & emits WS-Security UsernameToken digest
        with patch.object(self.svc, "_is_port_listening", return_value=False), \
             patch("core.ptz_service.urlopen") as urlopen_mock:
            resp = urlopen_mock.return_value.__enter__.return_value
            resp.status = 200
            resp.read.return_value = b"<s:Envelope/>"
            ok, _ = self.svc.move("okam-2", "right", speed=0.6)
            self.assertTrue(ok)
            req = urlopen_mock.call_args.args[0]
            self.assertIn(b"wsse:UsernameToken", req.data)
            self.assertIn(b"wsse:Password Type=", req.data)
            self.assertIn(b"wsse:Nonce", req.data)
            self.assertIn(b"wsu:Created", req.data)
            # Stored canonically under okam_2 even though alias okam-2 was passed
            self.assertIn("okam_2", self.svc.motion_state)
            self.assertNotIn("okam-2", self.svc.motion_state)

    def test_soap_fault_fails_goto_and_blocks_set_preset_commit(self):
        fault_xml = b'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body><s:Fault><s:Reason><s:Text>No space</s:Text></s:Reason></s:Fault></s:Body></s:Envelope>'
        with patch.object(self.svc, "_is_port_listening", return_value=True), \
             patch("core.ptz_service.urlopen") as urlopen_mock:
            resp = urlopen_mock.return_value.__enter__.return_value
            resp.status = 200
            resp.read.return_value = fault_xml

            ok_set, msg_set = self.svc.preset_set("v380-1", 4, name="Should Not Commit")
            self.assertFalse(ok_set)
            self.assertIn("SOAP fault", msg_set)
            p4 = next(p for p in self.svc.get_presets("v380-1") if p["id"] == 4)
            self.assertFalse(p4["configured"])

            ok_goto, msg_goto = self.svc.preset_goto("v380-1", 1)
            self.assertFalse(ok_goto)
            self.assertIn("SOAP fault", msg_goto)

    def test_get_status_not_blocked_by_slow_network_io(self):
        import threading

        entered_io = threading.Event()
        release_io = threading.Event()

        def slow_http(port, path, timeout=1.5):
            entered_io.set()
            release_io.wait(timeout=2.0)
            return True, "OK"

        with patch.object(self.svc, "_is_port_listening", return_value=True), \
             patch.object(self.svc, "_send_http_command", side_effect=slow_http):
            t = threading.Thread(target=self.svc.move, args=("v380-1", "left"))
            t.start()
            self.assertTrue(entered_io.wait(timeout=1.5))

            t0 = time.monotonic()
            status = self.svc.get_status("v380-1")
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 0.5)
            self.assertEqual(status["cameraId"], "v380-1")

            release_io.set()
            t.join(timeout=2.0)

    def test_digest_retry_omits_wsse_preset_token_persists_alias_merge_and_stale_timer(self):
        from urllib.error import HTTPError
        from io import BytesIO

        # 1. Alias merge keeps alias-only slots while canonical slots win collisions
        with open(self.presets_file, "w", encoding="utf-8") as f:
            json.dump({
                "okam-3": [
                    {"id": 1, "name": "Alias Slot 1", "configured": True, "token": "T1"},
                    {"id": 2, "name": "Alias Only 2", "configured": True, "token": "T2"},
                ],
                "okam_1": [
                    {"id": 1, "name": "Canonical Slot 1", "configured": True, "token": "C1"},
                ],
            }, f)
        svc_merged = CamHubPTZService(config_loader=lambda: self.cfg, presets_file=self.presets_file)
        p_okam1 = {p["id"]: p for p in svc_merged.get_presets("okam_1")}
        self.assertEqual(p_okam1[1]["name"], "Canonical Slot 1")
        self.assertEqual(p_okam1[2]["name"], "Alias Only 2")

        # 2. HTTP Digest retry strips WS-Security header & SetPreset persists returned PresetToken
        set_resp_xml = (
            b'<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope" xmlns:tptz="http://www.onvif.org/ver20/ptz/wsdl">'
            b'<s:Body><tptz:SetPresetResponse><tptz:PresetToken>CAM_TOK_9</tptz:PresetToken></tptz:SetPresetResponse></s:Body>'
            b'</s:Envelope>'
        )
        err_401 = HTTPError(
            "http://192.168.1.51:80/onvif/ptz_services",
            401,
            "Unauthorized",
            {"WWW-Authenticate": 'Digest realm="onvif", nonce="abc"'},
            BytesIO(b""),
        )
        with patch.object(self.svc, "_is_port_listening", return_value=False), \
             patch("core.ptz_service.urlopen", side_effect=err_401), \
             patch("core.ptz_service.build_opener") as opener_mock:
            resp2 = opener_mock.return_value.open.return_value.__enter__.return_value
            resp2.status = 200
            resp2.read.return_value = set_resp_xml
            ok_set, _ = self.svc.preset_set("okam_2", 4, name="Gate")
            self.assertTrue(ok_set)
            req2 = opener_mock.return_value.open.call_args.args[0]
            self.assertNotIn(b"wsse:UsernameToken", req2.data)
            p4 = next(p for p in self.svc.get_presets("okam_2") if p["id"] == 4)
            self.assertEqual(p4["token"], "CAM_TOK_9")

        # 3. Stale auto-stop timer generation cannot stop a newer move
        with patch.object(self.svc, "_is_port_listening", return_value=False), \
             patch("core.ptz_service.urlopen") as urlopen_mock:
            resp = urlopen_mock.return_value.__enter__.return_value
            resp.status = 200
            resp.read.return_value = b"<s:Envelope/>"
            ok_mv, _ = self.svc.move("okam_2", "left", speed=0.5)
            self.assertTrue(ok_mv)
            stale_gen = self.svc._op_generations["okam_2"] - 1
            self.svc._auto_stop_callback("okam_2", expected_gen=stale_gen)
            self.assertTrue(self.svc.get_status("okam_2")["isMoving"])


if __name__ == "__main__":
    unittest.main()

