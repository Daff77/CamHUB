"""
CamHub Smart Health Monitor
Monitors camera stream health, detects zombie servers, frozen frames, degraded FPS,
and maintains robust state transitions (HEALTHY, DEGRADED, OFFLINE, RECOVERING, UNKNOWN).
"""

import os
import sys
import time
import json
import math
import socket
import hashlib
import threading
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor, wait as wait_futures
from enum import Enum
import re

class CameraHealthState(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    RECOVERING = "RECOVERING"
    UNKNOWN = "UNKNOWN"

DEFAULT_THRESHOLDS = {
    "pollIntervalSeconds": 3.0,
    "httpTimeoutSeconds": 1.5,
    "minFpsHealthy": 5.0,
    "minFpsDegraded": 0.5,
    "frameFreshnessTimeoutSec": 4.5,
    "frozenFrameThresholdSec": 8.0,
    "maxReconnectsDegraded": 2,
    "recoveryStabilitySeconds": 6.0,
    "consecutiveFailuresForOffline": 2
}

from core.credential_redaction import redact_text

def sanitize_sensitive_data(text: str) -> str:
    """Mask credentials, tokens, and passwords from text, CLI flags, and URLs."""
    return redact_text(text, cli_mask="***", query_mask="***")

def is_port_listening(port: int, host: str = "127.0.0.1", timeout: float = 0.4) -> bool:
    """Non-blocking TCP socket check."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            return s.connect_ex((host, port)) == 0
    except:
        return False

class CameraHealthTracker:
    """Tracks state and history for a single camera stream."""

    def __init__(self, camera_id: str, name: str, port: int, thresholds: dict = None):
        self.camera_id = camera_id
        self.name = name
        self.port = port
        self.thresholds = dict(DEFAULT_THRESHOLDS)
        if thresholds:
            self.thresholds.update(thresholds)

        now = time.time()
        self.state = CameraHealthState.UNKNOWN
        self.previous_state = CameraHealthState.UNKNOWN
        self.state_entered_at = now
        self.last_checked = now
        self.last_healthy_at = 0.0
        self.incident_started_at = None
        self.recovery_started_at = None
        self.reason = "Initializing health monitoring"

        # Signal trackers
        self.consecutive_failures = 0
        self.consecutive_successes = 0
        self.offline_alerted = False
        self.last_total_frames = -1
        self.last_worker_generation = None
        self.last_frame_advance_time = now
        self.last_snapshot_hash = None
        self.snapshot_hash_streak_time = now
        self.last_reconnect_count = 0
        self.last_decode_errors = 0

        # Latest raw metrics
        self.latest_metrics = {
            "fps": 0.0,
            "targetFps": 15.0,
            "latencyMs": 0.0,
            "totalFrames": 0,
            "frameAgeSeconds": 0.0,
            "queueDepth": 0,
            "reconnectCount": 0,
            "decodeErrors": 0,
            "cpuUsagePercent": 0.0,
            "memoryUsageMb": 0.0,
            "activeFfmpegCount": 0
        }

        self.latest_checks = {
            "portListening": False,
            "metricsResponding": False,
            "feedAlive": False,
            "streamFrozen": False,
            "fpsAdequate": False
        }

    def _transition_to(self, new_state: CameraHealthState, reason: str, now: float):
        if self.state != new_state:
            self.previous_state = self.state
            self.state = new_state
            self.state_entered_at = now

            if new_state == CameraHealthState.HEALTHY:
                self.incident_started_at = None
                self.recovery_started_at = None
                self.last_healthy_at = now
            elif new_state in (CameraHealthState.DEGRADED, CameraHealthState.OFFLINE):
                if self.incident_started_at is None:
                    self.incident_started_at = now
                self.recovery_started_at = None
            elif new_state == CameraHealthState.RECOVERING:
                if self.recovery_started_at is None:
                    self.recovery_started_at = now

        self.reason = reason

    @staticmethod
    def _parse_finite_float(val, default=None):
        if val is None or isinstance(val, bool):
            return default
        try:
            num = float(val)
            return num if math.isfinite(num) else default
        except (ValueError, TypeError):
            return default

    @staticmethod
    def _parse_nonneg_int(val, default=None):
        if val is None or isinstance(val, bool):
            return default
        if isinstance(val, float) and not math.isfinite(val):
            return default
        try:
            num = int(val)
            return num if num >= 0 else default
        except (ValueError, TypeError, OverflowError):
            return default

    @classmethod
    def extract_source_fps(cls, metrics_data: dict, default=None):
        if not isinstance(metrics_data, dict):
            return default
        stages = metrics_data.get("stages")
        if isinstance(stages, dict) and "sourceFps" in stages:
            nested = cls._parse_finite_float(stages.get("sourceFps"))
            if nested is not None and nested >= 0.0:
                return nested
        if "sourceFps" in metrics_data:
            top = cls._parse_finite_float(metrics_data.get("sourceFps"))
            if top is not None and top >= 0.0:
                return top
        return default

    def evaluate(self, metrics_data: dict, snapshot_bytes: bytes, port_open: bool, now: float = None):
        if now is None:
            now = time.time()

        self.last_checked = now
        min_fps_healthy = self.thresholds.get("minFpsHealthy", 5.0)
        min_fps_degraded = self.thresholds.get("minFpsDegraded", 0.5)
        freshness_timeout = self.thresholds.get("frameFreshnessTimeoutSec", 4.5)
        frozen_timeout = self.thresholds.get("frozenFrameThresholdSec", 8.0)
        max_reconnects = self.thresholds.get("maxReconnectsDegraded", 2)
        recovery_stability = self.thresholds.get("recoveryStabilitySeconds", 6.0)
        offline_debounce = self.thresholds.get("consecutiveFailuresForOffline", 2)

        self.latest_checks["portListening"] = port_open

        # 1. Critical failure: Port is closed / Process is unreachable
        if not port_open:
            self.consecutive_failures += 1
            self.consecutive_successes = 0
            self.latest_checks["metricsResponding"] = False
            self.latest_checks["feedAlive"] = False
            self.latest_checks["fpsAdequate"] = False
            self.latest_checks["streamFrozen"] = False

            if self.consecutive_failures >= offline_debounce or self.state == CameraHealthState.OFFLINE:
                self._transition_to(
                    CameraHealthState.OFFLINE,
                    f"Port {self.port} closed. Decoder service is offline or not running.",
                    now
                )
            else:
                self._transition_to(
                    CameraHealthState.DEGRADED,
                    f"Port {self.port} connection refused. Waiting for confirmation...",
                    now
                )
            return

        # 2. Port is open, validate and normalize metrics response
        if not isinstance(metrics_data, dict):
            self.consecutive_failures += 1
            self.consecutive_successes = 0
            self.latest_checks["metricsResponding"] = False
            self.latest_checks["feedAlive"] = False
            self.latest_checks["fpsAdequate"] = False
            self.latest_checks["streamFrozen"] = False

            # Port is open, but HTTP metrics endpoint is not responding / malformed = Zombie / Hung process
            self._transition_to(
                CameraHealthState.DEGRADED,
                f"Port {self.port} is open, but HTTP endpoint timed out. Adapter is hanging or deadlocked.",
                now
            )
            return

        stages = metrics_data.get("stages") if isinstance(metrics_data.get("stages"), dict) else {}
        latency_info = metrics_data.get("latency") if isinstance(metrics_data.get("latency"), dict) else {}
        health_info = metrics_data.get("health") if isinstance(metrics_data.get("health"), dict) else {}

        parsed_fps = self.extract_source_fps(metrics_data)
        if parsed_fps is None and not stages and "totalSourceFrames" not in metrics_data:
            # Completely unrecognized / malformed metrics payload
            self.consecutive_failures += 1
            self.consecutive_successes = 0
            self.latest_checks["metricsResponding"] = False
            self.latest_checks["feedAlive"] = False
            self.latest_checks["fpsAdequate"] = False
            self.latest_checks["streamFrozen"] = False
            self._transition_to(
                CameraHealthState.DEGRADED,
                f"Port {self.port} returned malformed metrics telemetry.",
                now
            )
            return

        self.latest_checks["metricsResponding"] = True
        self.consecutive_failures = 0

        src_fps = parsed_fps if parsed_fps is not None else 0.0
        target_fps = self._parse_finite_float(stages.get("cameraDeclaredFps"), 15.0)
        lat_ms = self._parse_finite_float(
            latency_info.get("decodeLatencyMs"),
            self._parse_finite_float(metrics_data.get("xcodeLatencyMs"), 0.0),
        )
        raw_total = metrics_data.get("totalSourceFrames") if "totalSourceFrames" in metrics_data else None
        parsed_total = self._parse_nonneg_int(raw_total)
        has_total_frames = parsed_total is not None
        total_frames = parsed_total if has_total_frames else 0
        q_depth = self._parse_nonneg_int(health_info.get("queueDepth"), 0)
        reconnects = self._parse_nonneg_int(health_info.get("reconnectCount"), 0)
        dec_errors = self._parse_nonneg_int(health_info.get("decodingErrors"), 0)
        worker_gen = metrics_data.get("workerGeneration")

        # Track frame advance (Zombie Video & Restart Detection)
        if has_total_frames:
            gen_changed = (
                worker_gen is not None
                and self.last_worker_generation is not None
                and worker_gen != self.last_worker_generation
            )
            if gen_changed:
                self.last_frame_advance_time = now
            elif self.last_total_frames == -1:
                if total_frames > 0:
                    self.last_frame_advance_time = now
            elif total_frames > self.last_total_frames:
                self.last_frame_advance_time = now
            elif 0 < total_frames < self.last_total_frames:
                # Positive frame counter restarted from a lower value (decoder restarted)
                self.last_frame_advance_time = now

            self.last_total_frames = total_frames
            if worker_gen is not None:
                self.last_worker_generation = worker_gen
        else:
            if src_fps > 0.0:
                self.last_frame_advance_time = now

        frame_age = max(0.0, now - self.last_frame_advance_time)

        # Track frame frozen / identical snapshot hash
        is_frozen = False
        if snapshot_bytes and len(snapshot_bytes) > 100:
            snap_hash = hashlib.md5(snapshot_bytes).hexdigest()
            if snap_hash == self.last_snapshot_hash:
                streak = now - self.snapshot_hash_streak_time
                # Only flag frozen if frame advance is ALSO stalled to avoid static scene false positives!
                if streak >= frozen_timeout and frame_age >= (frozen_timeout * 0.75):
                    is_frozen = True
            else:
                self.last_snapshot_hash = snap_hash
                self.snapshot_hash_streak_time = now
        elif frame_age >= frozen_timeout and total_frames > 0:
            is_frozen = True

        self.latest_checks["streamFrozen"] = is_frozen
        feed_alive = frame_age < freshness_timeout and (total_frames > 0 or src_fps > 0.0)
        self.latest_checks["feedAlive"] = feed_alive
        fps_adequate = src_fps >= min_fps_healthy
        self.latest_checks["fpsAdequate"] = fps_adequate

        # Reconnect burst check
        reconnect_delta = max(0, reconnects - self.last_reconnect_count)
        self.last_reconnect_count = reconnects
        self.last_decode_errors = dec_errors

        # Store latest metrics
        self.latest_metrics = {
            "fps": round(src_fps, 1),
            "targetFps": round(target_fps, 1),
            "latencyMs": round(lat_ms, 1),
            "resolution": metrics_data.get("resolution"),
            "workerStatus": metrics_data.get("status"),
            "totalFrames": total_frames,
            "frameAgeSeconds": round(frame_age, 1),
            "queueDepth": q_depth,
            "reconnectCount": reconnects,
            "decodeErrors": dec_errors,
            "cpuUsagePercent": self._parse_finite_float(health_info.get("cpuUsagePercent"), 0.0),
            "memoryUsageMb": self._parse_finite_float(health_info.get("memoryUsageMb"), 0.0),
            "activeFfmpegCount": self._parse_nonneg_int(health_info.get("activeFfmpegCount"), 0)
        }

        # 3. State Decision Logic
        # Condition A: Stream is completely stalled or sending zero frames beyond 3x freshness window
        if has_total_frames and total_frames == 0 and src_fps == 0.0 and frame_age >= (freshness_timeout * 3):
            self.consecutive_successes = 0
            self._transition_to(
                CameraHealthState.OFFLINE,
                "Decoder is running, but the camera source is sending no frames.",
                now
            )
            return

        if (total_frames > 0 or not has_total_frames) and src_fps == 0.0 and frame_age > (freshness_timeout * 3):
            self.consecutive_successes = 0
            self._transition_to(
                CameraHealthState.OFFLINE,
                f"Stream stalled. Port {self.port} listening, but no frames received for {round(frame_age, 1)}s.",
                now
            )
            return

        if total_frames > 0 and frame_age > (freshness_timeout * 3):
            self.consecutive_successes = 0
            self._transition_to(
                CameraHealthState.OFFLINE,
                f"Stream stalled. Port {self.port} listening, but no frames received for {round(frame_age, 1)}s.",
                now
            )
            return

        # Condition B: Frozen frame detected
        if is_frozen:
            self.consecutive_successes = 0
            self._transition_to(
                CameraHealthState.DEGRADED,
                f"Video frozen. Snapshot and frame counter static for {round(now - self.snapshot_hash_streak_time, 1)}s.",
                now
            )
            return

        # Condition C: Frequent reconnects
        if reconnect_delta >= max_reconnects:
            self.consecutive_successes = 0
            self._transition_to(
                CameraHealthState.DEGRADED,
                f"Unstable LAN transport. {reconnect_delta} reconnects detected recently.",
                now
            )
            return

        # Condition D: Low / Degraded FPS
        if src_fps < min_fps_healthy:
            self.consecutive_successes = 0
            if src_fps < min_fps_degraded:
                self._transition_to(
                    CameraHealthState.DEGRADED,
                    f"Critically low framerate ({src_fps} fps). Expected >= {min_fps_healthy} fps.",
                    now
                )
            else:
                self._transition_to(
                    CameraHealthState.DEGRADED,
                    f"Reduced framerate ({src_fps} fps). Target is {target_fps} fps.",
                    now
                )
            return

        # Condition E: Excessive Latency / Queue
        if lat_ms > 2500.0 or q_depth >= 15:
            self.consecutive_successes = 0
            self._transition_to(
                CameraHealthState.DEGRADED,
                f"High pipeline backlog. Latency {round(lat_ms)}ms, queue depth {q_depth} frames.",
                now
            )
            return

        # Condition F: Healthy metrics observed
        self.consecutive_successes += 1

        if self.state in (CameraHealthState.OFFLINE, CameraHealthState.DEGRADED):
            # Begin recovery period
            self._transition_to(
                CameraHealthState.RECOVERING,
                f"Stream resumed at {src_fps} fps. Verifying stability ({recovery_stability}s window)...",
                now
            )
        elif self.state == CameraHealthState.RECOVERING:
            dur = now - (self.recovery_started_at or now)
            if dur >= recovery_stability:
                self._transition_to(
                    CameraHealthState.HEALTHY,
                    f"Stream healthy and stable at {src_fps} fps, latency {round(lat_ms)}ms.",
                    now
                )
            else:
                self.reason = f"Stream recovering at {src_fps} fps ({round(dur, 1)}s / {recovery_stability}s)..."
        elif self.state in (CameraHealthState.HEALTHY, CameraHealthState.UNKNOWN):
            self._transition_to(
                CameraHealthState.HEALTHY,
                f"Stream healthy at {src_fps} fps, latency {round(lat_ms)}ms, queue {q_depth}.",
                now
            )

    def to_dict(self) -> dict:
        now = time.time()
        incident_dur = round(now - self.incident_started_at, 1) if self.incident_started_at else 0.0
        state_dur = round(now - self.state_entered_at, 1)

        return {
            "id": self.camera_id,
            "name": self.name,
            "port": self.port,
            "status": self.state.value,
            "previousStatus": self.previous_state.value,
            "reason": self.reason,
            "lastChecked": int(self.last_checked * 1000),
            "lastHealthy": int(self.last_healthy_at * 1000) if self.last_healthy_at > 0 else None,
            "stateDurationSeconds": state_dur,
            "incidentDurationSeconds": incident_dur,
            "metrics": dict(self.latest_metrics),
            "checks": dict(self.latest_checks)
        }


class CameraHealthMonitor:
    """Non-blocking background manager for all camera health checks."""

    def __init__(self, config_provider, global_thresholds: dict = None, on_offline=None):
        self.config_provider = config_provider
        self.on_offline = on_offline
        self.global_thresholds = dict(DEFAULT_THRESHOLDS)
        if global_thresholds:
            self.global_thresholds.update(global_thresholds)

        self.trackers = {}
        self.aliases = {}
        self.lock = threading.Lock()
        self.running = False
        self.worker_thread = None
        self._monitor_generation = 0
        self._in_flight = {}
        self.executor = ThreadPoolExecutor(max_workers=6, thread_name_prefix="HealthCheckWorker")

    def start(self):
        with self.lock:
            if self.running:
                return
            self._monitor_generation += 1
            if self.executor is None:
                self.executor = ThreadPoolExecutor(max_workers=6, thread_name_prefix="HealthCheckWorker")
            self.running = True
            self.worker_thread = threading.Thread(target=self._run_loop, daemon=True, name="HealthMonitorLoop")
            self.worker_thread.start()
            print("[HEALTH] Smart Health Monitor started.", flush=True)

    def stop(self):
        with self.lock:
            self.running = False
            self._monitor_generation += 1
            self._in_flight.clear()
            exec_ref = self.executor
            self.executor = None
        if exec_ref:
            exec_ref.shutdown(wait=False)

    def _sync_cameras(self):
        cfg = self.config_provider()
        thresholds_cfg = cfg.get("healthMonitor", {})
        cameras = cfg.get("cameras", [])

        with self.lock:
            active_ids = set()
            self.aliases.clear()
            for cam in cameras:
                cid = cam.get("id")
                port = cam.get("port")
                name = cam.get("name", cid)
                active_ids.add(cid)
                for al in cam.get("aliases", []):
                    self.aliases[al] = cid

                # Merge global and per-camera thresholds
                merged_thresh = dict(self.global_thresholds)
                merged_thresh.update(thresholds_cfg)
                if "healthThresholds" in cam:
                    merged_thresh.update(cam["healthThresholds"])

                metrics_path = cam.get("metricsPath") or (f"/api/cameras/{cid}/metrics" if cam.get("type") == "okam" else "/api/metrics")
                snapshot_path = cam.get("snapshotPath") or (f"/api/cameras/{cid}/snapshot" if cam.get("type") == "okam" else "/snapshot")

                if cid not in self.trackers:
                    self.trackers[cid] = CameraHealthTracker(cid, name, port, merged_thresh)
                else:
                    self.trackers[cid].port = port
                    self.trackers[cid].name = name
                    self.trackers[cid].thresholds = merged_thresh

                self.trackers[cid].metrics_path = metrics_path
                self.trackers[cid].snapshot_path = snapshot_path

            # Remove deleted cameras
            to_remove = [cid for cid in self.trackers if cid not in active_ids]
            for cid in to_remove:
                del self.trackers[cid]

    def _check_single_camera(self, tracker: CameraHealthTracker, check_gen: int = None):
        port = tracker.port
        timeout = tracker.thresholds.get("httpTimeoutSeconds", 1.5)

        # 1. Port Check
        port_open = is_port_listening(port, timeout=0.4)
        if not port_open:
            self._evaluate_camera(tracker, None, None, False, check_gen=check_gen)
            return

        # 2. HTTP Metrics fetch (non-blocking with timeout)
        metrics_data = None
        metrics_path = getattr(tracker, "metrics_path", "/api/metrics")
        metrics_url = f"http://127.0.0.1:{port}{metrics_path}"
        try:
            req = Request(metrics_url, headers={"User-Agent": "CamHub-HealthMonitor/1.0"})
            with urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    body = resp.read()
                    parsed = json.loads(body.decode("utf-8"))
                    if isinstance(parsed, dict):
                        metrics_data = parsed
        except Exception:
            metrics_data = None

        # 3. Snapshot fetch (sample for frozen frame detection when fps < 3.0)
        snapshot_bytes = None
        if isinstance(metrics_data, dict):
            fps = CameraHealthTracker.extract_source_fps(metrics_data)
            if fps is not None and fps < 3.0:
                try:
                    snap_path = getattr(tracker, "snapshot_path", "/snapshot")
                    snap_url = f"http://127.0.0.1:{port}{snap_path}"
                    s_req = Request(snap_url, headers={"User-Agent": "CamHub-HealthMonitor/1.0"})
                    with urlopen(s_req, timeout=1.0) as s_resp:
                        if s_resp.status == 200:
                            snapshot_bytes = s_resp.read()
                except Exception:
                    snapshot_bytes = None

        self._evaluate_camera(tracker, metrics_data, snapshot_bytes, True, check_gen=check_gen)

    def _evaluate_camera(self, tracker, metrics_data, snapshot_bytes, port_open, check_gen: int = None):
        callback = None
        cam_id = None
        cam_name = None
        reason = None
        with self.lock:
            if check_gen is not None:
                if not self.running or check_gen != self._monitor_generation:
                    return
                if self.trackers.get(tracker.camera_id) is not tracker:
                    return
            tracker.evaluate(metrics_data, snapshot_bytes, port_open)
            if tracker.latest_checks["feedAlive"]:
                tracker.offline_alerted = False
                return

            reason = tracker.reason if tracker.state == CameraHealthState.OFFLINE else None
            if self.on_offline is None or not reason or tracker.offline_alerted:
                return
            tracker.offline_alerted = True
            callback = self.on_offline
            cam_id = tracker.camera_id
            cam_name = tracker.name
        if callback is not None:
            callback(cam_id, cam_name, reason)

    def _run_loop(self):
        while self.running:
            try:
                self._sync_cameras()
                with self.lock:
                    if not self.running or self.executor is None:
                        break
                    gen = self._monitor_generation
                    exec_ref = self.executor
                    trackers_list = list(self.trackers.values())
                    # Drop completed futures and submit at most one outstanding check per camera
                    for cid in list(self._in_flight.keys()):
                        if self._in_flight[cid].done() or cid not in self.trackers:
                            self._in_flight.pop(cid, None)
                    for t in trackers_list:
                        if t.camera_id not in self._in_flight:
                            self._in_flight[t.camera_id] = exec_ref.submit(self._check_single_camera, t, gen)
                    active_futures = list(self._in_flight.values())

                interval = self.global_thresholds.get("pollIntervalSeconds", 3.0)
                if active_futures:
                    done, _ = wait_futures(active_futures, timeout=min(3.0, float(interval)))
                    for f in done:
                        try:
                            f.result()
                        except Exception:
                            pass

                time.sleep(interval)
            except Exception:
                time.sleep(2.0)

    def get_camera_health(self, camera_id: str) -> dict:
        with self.lock:
            resolved = self.aliases.get(camera_id, camera_id)
            tracker = self.trackers.get(resolved)
            if tracker:
                return tracker.to_dict()
        return None

    def get_all_health(self) -> dict:
        now = time.time()
        with self.lock:
            trackers_list = [t.to_dict() for t in self.trackers.values()]

        summary = {
            "total": len(trackers_list),
            "healthy": sum(1 for t in trackers_list if t["status"] == CameraHealthState.HEALTHY.value),
            "degraded": sum(1 for t in trackers_list if t["status"] == CameraHealthState.DEGRADED.value),
            "offline": sum(1 for t in trackers_list if t["status"] == CameraHealthState.OFFLINE.value),
            "recovering": sum(1 for t in trackers_list if t["status"] == CameraHealthState.RECOVERING.value),
            "unknown": sum(1 for t in trackers_list if t["status"] == CameraHealthState.UNKNOWN.value)
        }

        # Overall fleet status
        if summary["offline"] > 0:
            fleet_status = CameraHealthState.DEGRADED.value if summary["healthy"] > 0 else CameraHealthState.OFFLINE.value
        elif summary["degraded"] > 0:
            fleet_status = CameraHealthState.DEGRADED.value
        elif summary["recovering"] > 0:
            fleet_status = CameraHealthState.RECOVERING.value
        elif summary["healthy"] == summary["total"] and summary["total"] > 0:
            fleet_status = CameraHealthState.HEALTHY.value
        else:
            fleet_status = CameraHealthState.UNKNOWN.value

        cameras_map = {t["id"]: t for t in trackers_list}

        return {
            "status": fleet_status,
            "timestamp": int(now * 1000),
            "summary": summary,
            "cameras": cameras_map
        }

