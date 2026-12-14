"""
Unit Tests for CamHUB O-Kam Multi-Camera Support
Tests multi-camera configuration, independent workers, separate buffers,
API endpoints (/api/cameras, /api/cameras/{id}/...), and backward compatibility.
"""

import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from core.okam_adapter import (
    CameraStreamWorker,
    HttpHandler,
    MAX_FRAME_BYTES,
    MultiCameraManager,
    ThreadedServer,
    create_manager_from_config,
    extract_jpeg_dimensions,
    resolve_adapter_config_path,
    sanitize_rtsp_url,
)


class TestOkamMultiCamera(unittest.TestCase):

    def setUp(self):
        self.manager = MultiCameraManager()
        self.manager.register_camera(
            camera_id="okam_1",
            name="Camera 3 · O-Kam Lens 1 (Main)",
            rtsp_url="rtsp://admin:SecretPass1@192.168.100.6:10554/tcp/av0_0",
            resolution="1920x1080",
            aliases=["okam-3", "okam-1"]
        )
        self.manager.register_camera(
            camera_id="okam_2",
            name="Camera 4 · O-Kam Lens 2 (Wide)",
            rtsp_url="rtsp://admin:SecretPass2@192.168.100.6:10555/tcp/av0_0",
            resolution="1920x1080",
            aliases=["okam-2"]
        )
        self.manager.register_camera(
            camera_id="okam_3",
            name="Camera 5 · O-Kam Lens 3 (Sub)",
            rtsp_url="rtsp://admin:SecretPass3@192.168.100.6:10554/tcp/av0_1",
            resolution="448x256",
            aliases=["okam-sub"]
        )

    def test_sanitize_rtsp_url(self):
        raw = "rtsp://admin:TestSecretPass99.@192.168.100.6:10554/tcp/av0_0"
        clean = sanitize_rtsp_url(raw)
        self.assertNotIn("TestSecretPass99.", clean)
        self.assertIn("rtsp://admin:***@192.168.100.6:10554/tcp/av0_0", clean)

    def test_manager_registration_and_aliases(self):
        w1 = self.manager.get_worker("okam_1")
        self.assertIsNotNone(w1)
        self.assertEqual(w1.camera_id, "okam_1")

        # Alias lookup
        w_alias = self.manager.get_worker("okam-3")
        self.assertEqual(w1, w_alias)

        w2 = self.manager.get_worker("okam_2")
        self.assertIsNotNone(w2)
        self.assertEqual(w2.camera_id, "okam_2")

        w3 = self.manager.get_worker("okam_3")
        self.assertIsNotNone(w3)
        self.assertEqual(w3.camera_id, "okam_3")

        # Non-existent
        self.assertIsNone(self.manager.get_worker("nonexistent_cam"))

    def test_independent_frame_buffers(self):
        w1 = self.manager.get_worker("okam_1")
        w2 = self.manager.get_worker("okam_2")
        w3 = self.manager.get_worker("okam_3")

        frame1 = b"\xff\xd8\xff\xe0...jpeg_frame_1...\xff\xd9"
        frame2 = b"\xff\xd8\xff\xe0...jpeg_frame_2...\xff\xd9"
        frame3 = b"\xff\xd8\xff\xe0...jpeg_frame_3...\xff\xd9"

        with w1.lock:
            w1.latest_frame = frame1
            w1.latest_frame_time = time.time()
            w1.total_frames = 10
            w1.status = "connected"

        with w2.lock:
            w2.latest_frame = frame2
            w2.latest_frame_time = time.time()
            w2.total_frames = 20
            w2.status = "connected"

        with w3.lock:
            w3.latest_frame = frame3
            w3.latest_frame_time = time.time()
            w3.total_frames = 30
            w3.status = "reconnecting"

        # Verify completely independent memory buffers
        self.assertEqual(w1.latest_frame, frame1)
        self.assertEqual(w2.latest_frame, frame2)
        self.assertEqual(w3.latest_frame, frame3)
        self.assertNotEqual(w1.latest_frame, w2.latest_frame)

        # Verify independent telemetry
        m1 = w1.get_metrics()
        m2 = w2.get_metrics()
        m3 = w3.get_metrics()

        self.assertEqual(m1["status"], "connected")
        self.assertEqual(m1["totalSourceFrames"], 10)
        self.assertEqual(m2["status"], "connected")
        self.assertEqual(m2["totalSourceFrames"], 20)
        self.assertEqual(m3["status"], "reconnecting")
        self.assertEqual(m3["totalSourceFrames"], 30)

    def test_independent_subscribers(self):
        w1 = self.manager.get_worker("okam_1")
        w2 = self.manager.get_worker("okam_2")

        rec_w1 = []
        rec_w2 = []

        def cb1(data): rec_w1.append(data)
        def cb2(data): rec_w2.append(data)

        w1.add_subscriber(cb1)
        w2.add_subscriber(cb2)

        # Dispatch simulated frame on w1 only
        with w1.lock:
            subs = list(w1.subscribers)
        for sub in subs:
            sub(b"frame_for_w1")

        self.assertEqual(len(rec_w1), 1)
        self.assertEqual(rec_w1[0], b"frame_for_w1")
        self.assertEqual(len(rec_w2), 0, "Worker 2 must not receive worker 1 frames")

        w1.remove_subscriber(cb1)
        w2.remove_subscriber(cb2)

    def test_duplicate_rtsp_url_prevention(self):
        # Attempting to register a 4th camera with an identical RTSP URL to okam_1
        # must reuse the existing worker rather than spawning a duplicate decoder process
        w_dup = self.manager.register_camera(
            camera_id="okam_dup",
            name="Duplicate Camera",
            rtsp_url="rtsp://admin:SecretPass1@192.168.100.6:10554/tcp/av0_0",
            resolution="1920x1080"
        )
        w1 = self.manager.get_worker("okam_1")
        self.assertIs(w_dup, w1)
        self.assertEqual(len(self.manager.workers), 3)
        self.assertIs(self.manager.get_worker("okam_dup"), w1)

    def test_create_manager_from_services_config(self):
        mgr = create_manager_from_config()
        self.assertEqual(len(mgr.workers), 3)
        self.assertIn("okam_1", mgr.workers)
        self.assertIn("okam_2", mgr.workers)
        self.assertIn("okam_3", mgr.workers)
        urls = {w.rtsp_url for w in mgr.workers.values()}
        self.assertEqual(len(urls), 3, "All 3 O-Kam cameras must have distinct RTSP URLs")

    def test_one_offline_two_active_isolation(self):
        w1 = self.manager.get_worker("okam_1")
        w2 = self.manager.get_worker("okam_2")
        w3 = self.manager.get_worker("okam_3")

        now = time.time()
        with w1.lock:
            w1.status = "connected"
            w1.latest_frame_time = now
            w1.frame_times.extend([now - 0.2, now - 0.1, now])
        with w2.lock:
            w2.status = "connected"
            w2.latest_frame_time = now
            w2.frame_times.extend([now - 0.2, now - 0.1, now])
        with w3.lock:
            w3.status = "offline"
            w3.frame_times.clear()

        summary = {c["id"]: c for c in self.manager.get_all_cameras_info()}
        self.assertEqual(summary["okam_1"]["status"], "connected")
        self.assertEqual(summary["okam_2"]["status"], "connected")
        self.assertEqual(summary["okam_3"]["status"], "offline")
        self.assertGreater(summary["okam_1"]["fps"], 0.0)
        self.assertGreater(summary["okam_2"]["fps"], 0.0)
        self.assertEqual(summary["okam_3"]["fps"], 0.0)


class TestOkamHttpApi(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.manager = MultiCameraManager()
        cls.manager.register_camera(
            camera_id="okam_1",
            name="Camera 3 · O-Kam Lens 1 (Main)",
            rtsp_url="rtsp://admin:SecretPass1@192.168.100.6:10554/tcp/av0_0",
            resolution="1920x1080",
            aliases=["okam-3", "okam-1"]
        )
        cls.manager.register_camera(
            camera_id="okam_2",
            name="Camera 4 · O-Kam Lens 2 (Wide)",
            rtsp_url="rtsp://admin:SecretPass2@192.168.100.6:10555/tcp/av0_0",
            resolution="1920x1080",
            aliases=["okam-2"]
        )
        cls.manager.register_camera(
            camera_id="okam_3",
            name="Camera 5 · O-Kam Lens 3 (Sub)",
            rtsp_url="rtsp://admin:SecretPass3@192.168.100.6:10554/tcp/av0_1",
            resolution="448x256",
            aliases=["okam-sub"]
        )

        # Populate test frames
        w1 = cls.manager.get_worker("okam_1")
        w1.latest_frame = b"\xff\xd8\xff\xe0_FAKE_CAM1_JPEG_\xff\xd9"
        w1.latest_frame_time = time.time()
        w1.status = "connected"

        w2 = cls.manager.get_worker("okam_2")
        w2.latest_frame = b"\xff\xd8\xff\xe0_FAKE_CAM2_JPEG_\xff\xd9"
        w2.latest_frame_time = time.time()
        w2.status = "connected"

        w3 = cls.manager.get_worker("okam_3")
        w3.latest_frame = b"\xff\xd8\xff\xe0_FAKE_CAM3_JPEG_\xff\xd9"
        w3.latest_frame_time = time.time()
        w3.status = "reconnecting"

        # Start HTTP server on ephemeral test port
        cls.port = 18082
        HttpHandler.manager = cls.manager
        HttpHandler.broker = w1
        cls.server = ThreadedServer(("127.0.0.1", cls.port), HttpHandler, manager=cls.manager)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        time.sleep(0.3)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_get_api_cameras(self):
        url = f"http://127.0.0.1:{self.port}/api/cameras"
        req = Request(url)
        with urlopen(req, timeout=2.0) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode("utf-8"))

        self.assertIn("cameras", data)
        cams = data["cameras"]
        self.assertEqual(len(cams), 3)

        ids = [c["id"] for c in cams]
        self.assertIn("okam_1", ids)
        self.assertIn("okam_2", ids)
        self.assertIn("okam_3", ids)

        # Zero password leaks check
        for c in cams:
            self.assertNotIn("SecretPass", c["rtspUrl"])
            self.assertIn("***", c["rtspUrl"])
            self.assertIn("streamPath", c)
            self.assertIn("snapshotPath", c)
            self.assertIn("metricsPath", c)

    def test_get_camera_metrics_independent(self):
        # Camera 1 metrics
        url1 = f"http://127.0.0.1:{self.port}/api/cameras/okam_1/metrics"
        with urlopen(Request(url1), timeout=2.0) as resp:
            data1 = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data1["cameraId"], "okam_1")
        self.assertEqual(data1["status"], "connected")

        # Camera 3 (alias okam-3) metrics
        url_alias = f"http://127.0.0.1:{self.port}/api/cameras/okam-3/metrics"
        with urlopen(Request(url_alias), timeout=2.0) as resp:
            data_alias = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data_alias["cameraId"], "okam_1")

        # Camera 2 metrics
        url2 = f"http://127.0.0.1:{self.port}/api/cameras/okam_2/metrics"
        with urlopen(Request(url2), timeout=2.0) as resp:
            data2 = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data2["cameraId"], "okam_2")

        # Camera 3 (Sub) metrics
        url3 = f"http://127.0.0.1:{self.port}/api/cameras/okam_3/metrics"
        with urlopen(Request(url3), timeout=2.0) as resp:
            data3 = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data3["cameraId"], "okam_3")
        self.assertEqual(data3["status"], "reconnecting")

    def test_get_camera_snapshots_distinct(self):
        url1 = f"http://127.0.0.1:{self.port}/api/cameras/okam_1/snapshot"
        with urlopen(Request(url1), timeout=2.0) as resp:
            snap1 = resp.read()

        url2 = f"http://127.0.0.1:{self.port}/api/cameras/okam_2/snapshot"
        with urlopen(Request(url2), timeout=2.0) as resp:
            snap2 = resp.read()

        self.assertIn(b"_FAKE_CAM1_JPEG_", snap1)
        self.assertIn(b"_FAKE_CAM2_JPEG_", snap2)
        self.assertNotEqual(snap1, snap2, "Each camera must serve its own unique frame buffer")

    def test_legacy_backward_compatibility(self):
        # /api/metrics
        url_m = f"http://127.0.0.1:{self.port}/api/metrics"
        with urlopen(Request(url_m), timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["cameraId"], "okam_1")

        # /snapshot
        url_s = f"http://127.0.0.1:{self.port}/snapshot"
        with urlopen(Request(url_s), timeout=2.0) as resp:
            snap = resp.read()
        self.assertIn(b"_FAKE_CAM1_JPEG_", snap)

    def test_mjpeg_stream_endpoint_per_camera(self):
        for cid, marker in [
            ("okam_1", b"_FAKE_CAM1_JPEG_"),
            ("okam_2", b"_FAKE_CAM2_JPEG_"),
            ("okam_3", b"_FAKE_CAM3_JPEG_"),
        ]:
            url = f"http://127.0.0.1:{self.port}/api/cameras/{cid}/stream.mjpg"
            with urlopen(Request(url), timeout=2.0) as resp:
                self.assertEqual(resp.status, 200)
                chunk = resp.read(128)
                self.assertIn(b"--frame", chunk)
                self.assertIn(marker, chunk)


class TestOkamLifecycleAndEdgeCases(unittest.TestCase):
    def test_stop_during_spawn_reaps_process_and_blocks_stale_publish(self):
        worker = CameraStreamWorker("okam_1", "Cam 1", "rtsp://127.0.0.1:554/live")
        spawn_entered = threading.Event()
        release_spawn = threading.Event()

        fake_proc = MagicMock()
        fake_proc.poll.return_value = None
        fake_proc.stdout = io.BytesIO(b"")
        fake_proc.stderr = io.BytesIO(b"")

        def fake_popen(*args, **kwargs):
            spawn_entered.set()
            release_spawn.wait(timeout=2.0)
            return fake_proc

        with patch("core.okam_adapter.subprocess.Popen", side_effect=fake_popen):
            self.assertTrue(worker.start())
            self.assertTrue(spawn_entered.wait(timeout=1.5))

            stop_done = threading.Event()

            def do_stop():
                worker.stop()
                stop_done.set()

            t = threading.Thread(target=do_stop, daemon=True)
            t.start()
            time.sleep(0.05)
            release_spawn.set()
            self.assertTrue(stop_done.wait(timeout=3.0))

        fake_proc.terminate.assert_called()
        self.assertEqual(worker.status, "stopped")
        self.assertIsNone(worker.process)
        self.assertIsNone(worker.get_fresh_frame())

    def test_restart_during_blocked_read_and_concurrent_metrics(self):
        worker = CameraStreamWorker("okam_1", "Cam 1", "rtsp://127.0.0.1:554/live")
        read_entered = threading.Event()
        unblock_read = threading.Event()
        second_spawn = threading.Event()
        spawn_count = [0]

        class BlockingStdout:
            def __init__(self, idx):
                self.idx = idx

            def read(self, n):
                if self.idx == 1:
                    read_entered.set()
                    unblock_read.wait(timeout=2.0)
                return b""

            def close(self):
                unblock_read.set()

        def make_proc(*args, **kwargs):
            spawn_count[0] += 1
            idx = spawn_count[0]
            if idx >= 2:
                second_spawn.set()
            p = MagicMock()
            p.poll.side_effect = lambda: None if idx == 1 and not unblock_read.is_set() else 0
            p.stdout = BlockingStdout(idx)
            p.stderr = io.BytesIO(b"")
            p.terminate.side_effect = unblock_read.set
            p.kill.side_effect = unblock_read.set
            return p

        with patch("core.okam_adapter.subprocess.Popen", side_effect=make_proc):
            worker.start()
            self.assertTrue(read_entered.wait(timeout=1.5))

            errors = []
            stop_metrics = threading.Event()

            def spam_metrics():
                while not stop_metrics.is_set():
                    try:
                        m = worker.get_metrics()
                        self.assertIn("activeFfmpegCount", m["health"])
                    except Exception as e:
                        errors.append(e)

            mt = threading.Thread(target=spam_metrics, daemon=True)
            mt.start()
            self.assertTrue(worker.restart())
            self.assertTrue(second_spawn.wait(timeout=2.0))
            stop_metrics.set()
            mt.join(timeout=1.0)
            worker.stop()

        self.assertEqual(errors, [])
        self.assertGreaterEqual(spawn_count[0], 2)

    def test_malformed_and_split_multipart_boundaries_and_recovery(self):
        worker = CameraStreamWorker("okam_1", "Cam 1", "rtsp://127.0.0.1:554/live")
        valid_jpeg = b"\xff\xd8\xff\xe0" + (b"\x00" * 32) + b"\xff\xd9"
        # Split "--frame\r\n" across two chunks, plus garbage without closing delimiter
        junk = b"X" * (MAX_FRAME_BYTES + 200)
        part1 = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + valid_jpeg + b"\r\n--fra"
        part2 = b"me\r\nContent-Type: image/jpeg\r\n\r\n" + valid_jpeg + b"\r\n--frame\r\n"
        chunks = [junk, part1, part2, b""]

        class ScriptedStdout:
            def __init__(self, items):
                self.items = list(items)

            def read(self, n):
                if self.items:
                    return self.items.pop(0)
                worker.running = False
                return b""

            def close(self):
                pass

        proc = MagicMock()
        proc.poll.return_value = None
        proc.stdout = ScriptedStdout(chunks)
        proc.stderr = io.BytesIO(b"")

        with patch("core.okam_adapter.subprocess.Popen", return_value=proc):
            worker.start()
            deadline = time.time() + 2.0
            while time.time() < deadline and worker.total_frames < 1:
                time.sleep(0.02)
            # While running before disconnect, frame is fresh; on exit/disconnect it clears
            if worker.total_frames >= 1 and worker.status == "connected":
                self.assertEqual(worker.get_fresh_frame(), valid_jpeg)
            worker.stop()

        self.assertGreaterEqual(worker.total_frames, 1)
        self.assertIsNone(worker.get_fresh_frame())

    def test_stale_snapshot_returns_503_and_nan_client_fps_rejected(self):
        mgr = MultiCameraManager()
        w = mgr.register_camera("okam_1", "O-Kam 1", "rtsp://127.0.0.1:554/live")
        with w.lock:
            w.status = "connected"
            w.latest_frame = b"\xff\xd8\xff\xe0_STALE_\xff\xd9"
            w.latest_frame_time = time.time() - 30.0  # older than 5s freshness

        srv = ThreadedServer(("127.0.0.1", 0), HttpHandler, manager=mgr)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"http://127.0.0.1:{port}/api/cameras/okam_1/snapshot", timeout=2.0)
            self.assertEqual(ctx.exception.code, 503)

            # Recovery with fresh frame succeeds
            with w.lock:
                w.latest_frame = b"\xff\xd8\xff\xe0_FRESH_\xff\xd9"
                w.latest_frame_time = time.time()
            with urlopen(f"http://127.0.0.1:{port}/api/cameras/okam_1/snapshot", timeout=2.0) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn(b"_FRESH_", resp.read())

            # Invalid clientFps=NaN / Infinity must keep valid finite JSON
            for bad_fps in ("NaN", "Infinity", "-5"):
                with urlopen(f"http://127.0.0.1:{port}/api/cameras/okam_1/metrics?clientFps={bad_fps}", timeout=2.0) as resp:
                    raw = resp.read().decode("utf-8")
                    data = json.loads(raw)
                    self.assertEqual(data["stages"]["browserRenderFps"], 0.0)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_prefixed_lens_ids_explicit_alias_quoted_rtsp_and_cwd_config(self):
        tmp_dir = tempfile.mkdtemp(prefix="camhub_okam_cfg_")
        old_cwd = os.getcwd()
        try:
            cfg_path = os.path.join(tmp_dir, "cfg.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "cameras": [
                            {
                                "id": "okam_parent",
                                "name": "O-Kam",
                                "type": "okam",
                                "lenses": [
                                    {"id": "okam_1", "name": "Main", "rtspUrl": "rtsp://127.0.0.1:554/a", "aliases": ["okam-main"]},
                                    {"id": "2", "name": "PTZ", "rtspUrl": "rtsp://127.0.0.1:555/b", "aliases": ["okam-3"]},
                                ],
                            },
                            {
                                "id": "okam_legacy",
                                "type": "okam",
                                "cmd": 'python adapter.py --rtsp "rtsp://admin:TestPass@127.0.0.1:556/c" --port 8082',
                            },
                        ]
                    },
                    f,
                )
            mgr = create_manager_from_config(cfg_path)
            self.assertIn("okam_1", mgr.workers)
            self.assertNotIn("okam_okam_1", mgr.workers)
            self.assertIn("okam_2", mgr.workers)
            # Explicit alias okam-3 on okam_2 must NOT be overwritten by okam_1 fallback
            self.assertIs(mgr.get_worker("okam-3"), mgr.get_worker("okam_2"))
            self.assertEqual(mgr.get_worker("okam_legacy").rtsp_url, "rtsp://admin:TestPass@127.0.0.1:556/c")

            # Config discovery from a different CWD finds project-root config/services_config.json
            os.chdir(tmp_dir)
            resolved = resolve_adapter_config_path("config/services_config.json")
            self.assertIsNotNone(resolved)
            self.assertTrue(os.path.isfile(resolved))
        finally:
            os.chdir(old_cwd)
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

