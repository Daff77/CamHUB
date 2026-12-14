"""
CamHub Local Recording & Playback Manager
Manages local video segment recording using FFmpeg with zero-transcode pass-through (-c:v copy),
canonical metadata indexing, unified retention policy delegation, disk space protection,
and verified safe file deletion.
"""

import os
import sys
import time
import glob
import uuid
import shutil
import threading
import subprocess
from collections import deque
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple

from core.media_index import (
    sanitize_path,
    get_index_lock,
    read_json_index,
    atomic_write_json_index,
    to_rel_posix_path,
    resolve_camera_identity,
    normalize_recording_entry,
    safe_remove_media_file,
)
from core.camera_config import resolve_camera, get_rtsp_argument
from core.credential_redaction import redact_text
from core.storage_manager import CamHubStorageManager

# CamHUB project root directory (parent of core/)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_RECORDINGS_DIR = os.path.join(BASE_DIR, "recordings")

DEFAULT_RECORDING_CONFIG = {
    "enabled": True,
    "storagePath": "recordings",
    "segmentDurationSeconds": 60,
    "retentionDays": 7,
    "maxStorageGb": 20.0,
    "minDiskFreeGb": 5.0,
    "preferredSource": "rtsp",
    "autoRecordCameras": [],
}


def get_disk_space_stats(path: str) -> dict:
    """Retrieve total, used, and free disk space in GB."""
    try:
        os.makedirs(path, exist_ok=True)
        total, used, free = shutil.disk_usage(path)
        return {
            "totalGb": round(total / (1024**3), 2),
            "usedGb": round(used / (1024**3), 2),
            "freeGb": round(free / (1024**3), 2),
            "totalBytes": total,
            "usedBytes": used,
            "freeBytes": free,
        }
    except Exception as e:
        return {
            "totalGb": 0.0,
            "usedGb": 0.0,
            "freeGb": 0.0,
            "totalBytes": 0,
            "usedBytes": 0,
            "freeBytes": 0,
            "error": str(e),
        }


def _safe_mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


class RecordingSession:
    """Manages an active FFmpeg recording process for a camera."""

    def __init__(
        self,
        camera_id: str,
        stream_url: str,
        storage_dir: str,
        mode: str = "continuous",
        segment_dur: int = 60,
        duration_limit: float = 0.0,
    ):
        self.camera_id = camera_id
        self.stream_url = stream_url
        self.storage_dir = storage_dir
        self.mode = mode
        self.segment_duration = max(1, int(segment_dur or 60))
        self.duration_limit = max(0.0, float(duration_limit or 0.0))  # 0 = continuous until stopped
        self.start_time = time.time()
        self.process = None
        self.pid = None
        self.running = False
        self.current_day = datetime.now().strftime("%Y-%m-%d")
        self.session_dir = os.path.join(self.storage_dir, self.camera_id, self.current_day)
        self.session_prefix: Optional[str] = None
        self.active_file_path: Optional[str] = None
        self._stderr_lines: deque = deque(maxlen=64)
        self._stderr_thread: Optional[threading.Thread] = None
        self._proc_lock = threading.Lock()
        self._cancel_event = threading.Event()

    def is_active(self) -> bool:
        with self._proc_lock:
            if not self.running:
                return False
            if self.process is not None and self.process.poll() is not None:
                return False
            return True

    def _drain_stderr(self, pipe):
        try:
            while True:
                line = pipe.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="ignore").strip()
                if text:
                    self._stderr_lines.append(redact_text(text))
        except Exception:
            pass
        finally:
            try:
                pipe.close()
            except Exception:
                pass

    def _close_pipes_and_reap(self, proc):
        if proc is None:
            return
        for stream_attr in ("stdin", "stdout"):
            st = getattr(proc, stream_attr, None)
            if st:
                try:
                    st.close()
                except Exception:
                    pass
        t = self._stderr_thread
        if t and t is not threading.current_thread() and t.is_alive():
            t.join(timeout=0.4)
        st_err = getattr(proc, "stderr", None)
        if st_err:
            try:
                st_err.close()
            except Exception:
                pass
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass

    def get_active_segment_paths(self, include_pending_or_stopping: bool = False) -> List[str]:
        """Return concrete segment file path(s) currently being written by this session (or while starting/stopping)."""
        with self._proc_lock:
            is_live = include_pending_or_stopping or self.running or (self.process is not None and self.process.poll() is None)
            active_file = self.active_file_path
            prefix = self.session_prefix
            sess_dir = self.session_dir

        if not is_live:
            return []

        protected: List[str] = []
        if active_file:
            protected.append(active_file)

        if prefix and os.path.isdir(sess_dir):
            pattern = os.path.join(sess_dir, f"{prefix}*.mp4")
            matches = [p for p in glob.glob(pattern) if os.path.isfile(p)]
            if matches:
                matches.sort(key=lambda p: (_safe_mtime(p), p))
                now = time.time()
                protected.append(matches[-1])
                for m_path in matches[:-1]:
                    try:
                        if (now - os.path.getmtime(m_path)) <= 5.0:
                            protected.append(m_path)
                    except OSError:
                        pass
            else:
                protected.append(sess_dir)
        elif not protected and os.path.isdir(sess_dir):
            matches = [p for p in glob.glob(os.path.join(sess_dir, "*.mp4")) if os.path.isfile(p)]
            if matches:
                matches.sort(key=lambda p: (_safe_mtime(p), p))
                protected.append(matches[-1])
            else:
                protected.append(sess_dir)

        return protected

    def start(self, cancel_event: Optional[threading.Event] = None) -> tuple[bool, str]:
        if cancel_event is not None:
            self._cancel_event = cancel_event
        if self._cancel_event.is_set():
            return False, f"Recording start cancelled for '{self.camera_id}'"

        self.current_day = datetime.now().strftime("%Y-%m-%d")
        self.session_dir = os.path.join(self.storage_dir, self.camera_id, self.current_day)
        try:
            os.makedirs(self.session_dir, exist_ok=True)
        except OSError as e:
            return False, f"Failed to create recording directory for '{self.camera_id}': {e}"

        prefix = "motion" if self.mode == "motion" else "rec"
        start_ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
        unique_tag = uuid.uuid4().hex[:4]
        self.session_prefix = f"{self.camera_id}_{prefix}_{start_ts}_{unique_tag}_seg"
        pattern = os.path.join(self.session_dir, f"{self.session_prefix}%03d.mp4")

        is_rtsp = self.stream_url.lower().startswith("rtsp://")

        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning"]
        if is_rtsp:
            cmd.extend(["-rtsp_transport", "tcp", "-timeout", "5000000"])
        else:
            cmd.extend(["-timeout", "5000000"])
        cmd.extend(["-i", self.stream_url])

        if self.duration_limit > 0:
            dur_arg = str(int(self.duration_limit)) if float(self.duration_limit).is_integer() else f"{self.duration_limit:g}"
            cmd.extend(["-t", dur_arg])

        if is_rtsp:
            cmd.extend(["-c:v", "copy"])
        else:
            cmd.extend([
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-tune",
                "zerolatency",
                "-pix_fmt",
                "yuv420p",
            ])

        cmd.extend([
            "-an",
            "-f",
            "segment",
            "-segment_time",
            str(self.segment_duration),
            "-reset_timestamps",
            "1",
            "-segment_format",
            "mp4",
            "-movflags",
            "+faststart",
            pattern,
        ])

        proc = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
            )
            with self._proc_lock:
                self.process = proc
                self.pid = proc.pid
                self.running = True
                if proc.stderr is not None:
                    self._stderr_thread = threading.Thread(
                        target=self._drain_stderr,
                        args=(proc.stderr,),
                        daemon=True,
                        name=f"RecStderr-{self.camera_id}",
                    )
                    self._stderr_thread.start()

            if self._cancel_event.wait(0.3):
                self.stop()
                return False, f"Recording start cancelled for '{self.camera_id}'"

            ret = proc.poll()
            if ret is not None:
                self._close_pipes_and_reap(proc)
                err_msg = redact_text(" | ".join(self._stderr_lines))
                with self._proc_lock:
                    self.running = False
                    self.process = None
                    self.pid = None
                return False, f"FFmpeg failed to start (exit code {ret}): {err_msg[:200]}"

            return True, f"Started recording for {self.camera_id} (PID {proc.pid})"
        except Exception as e:
            if proc is not None:
                self.stop()
            else:
                with self._proc_lock:
                    self.running = False
                    self.process = None
                    self.pid = None
            return False, redact_text(str(e))

    def stop(self):
        self._cancel_event.set()
        with self._proc_lock:
            self.running = False
            proc = self.process
        if proc is not None:
            try:
                if proc.stdin:
                    try:
                        proc.stdin.write(b"q\n")
                        proc.stdin.flush()
                        proc.wait(timeout=2.0)
                    except Exception:
                        pass

                if proc.poll() is None:
                    if sys.platform == "win32":
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            shell=False,
                            capture_output=True,
                            timeout=3.0,
                        )
                    else:
                        proc.terminate()
                        try:
                            proc.wait(timeout=1.0)
                        except Exception:
                            proc.kill()
            except Exception:
                pass
            finally:
                self._close_pipes_and_reap(proc)
        with self._proc_lock:
            self.process = None
            self.pid = None


class RecordingManager:
    """Fleet-wide recording, playback, unified retention delegation, and canonical metadata index manager."""

    def __init__(self, config_provider, base_dir: str = None, storage_manager: Optional[CamHubStorageManager] = None):
        self.config_provider = config_provider
        self.base_dir = os.path.abspath(base_dir or BASE_DIR)
        self.active_sessions: Dict[str, RecordingSession] = {}
        self._pending_starts: Dict[str, RecordingSession] = {}
        self._stopping_sessions: Dict[int, RecordingSession] = {}
        self._stop_epoch = 0
        self.index: Dict[str, Dict[str, Any]] = {}
        self.running = False
        self.worker_thread = None
        self._stop_event = threading.Event()
        self._index_mtime: float = 0.0

        self.config = self._get_recording_config()
        rel_storage = self.config.get("storagePath", "recordings")
        self.storage_dir = os.path.abspath(os.path.join(self.base_dir, rel_storage))
        os.makedirs(self.storage_dir, exist_ok=True)
        self.index_file = os.path.join(self.storage_dir, "recordings_index.json")
        self.lock = get_index_lock(self.index_file)

        if storage_manager is not None:
            self.storage_manager = storage_manager
            self.storage_manager.attach_managers(recording_manager=self)
        else:
            self.storage_manager = CamHubStorageManager(
                self.config_provider,
                base_dir=self.base_dir,
                recording_manager=self,
            )

        self.load_index()
        self.scan_and_sync_filesystem()

    @staticmethod
    def _parse_pos_int(val, default: int, minimum: int = 1) -> int:
        if val is None or isinstance(val, bool):
            return default
        try:
            parsed = int(val)
            return max(minimum, parsed)
        except (ValueError, TypeError):
            return default

    @staticmethod
    def _parse_nonneg_float(val, default: float) -> float:
        if val is None or isinstance(val, bool):
            return default
        try:
            parsed = float(val)
            if parsed != parsed or parsed == float("inf") or parsed == float("-inf"):
                return default
            return max(0.0, parsed)
        except (ValueError, TypeError):
            return default

    def _get_recording_config(self) -> Dict[str, Any]:
        raw = self.config_provider() or {}
        rec = raw.get("recording") if isinstance(raw.get("recording"), dict) else {}
        merged = dict(DEFAULT_RECORDING_CONFIG)
        merged.update(rec)
        merged["enabled"] = bool(merged.get("enabled", True))
        merged["segmentDurationSeconds"] = self._parse_pos_int(merged.get("segmentDurationSeconds"), 60, minimum=1)
        merged["retentionDays"] = self._parse_pos_int(merged.get("retentionDays"), 7, minimum=1)
        merged["maxStorageGb"] = self._parse_nonneg_float(merged.get("maxStorageGb"), 20.0)
        merged["minDiskFreeGb"] = self._parse_nonneg_float(merged.get("minDiskFreeGb"), 5.0)
        merged["preferredSource"] = str(merged.get("preferredSource") or "rtsp").lower()
        auto_cams = merged.get("autoRecordCameras")
        merged["autoRecordCameras"] = list(auto_cams) if isinstance(auto_cams, list) else []
        self.config = merged
        return merged

    def _resolve_cam_id(self, cid: str) -> str:
        cfg = self.config_provider() or {}
        cam = resolve_camera(cfg.get("cameras", []), cid)
        return cam.get("id", cid) if cam and cam.get("id") else cid

    def _configured_camera_ids(self) -> List[str]:
        cfg = self.config_provider() or {}
        return [c.get("id") for c in cfg.get("cameras", []) if c.get("id")]

    def start(self):
        with self.lock:
            if self.running:
                return
            self.running = True
            self._stop_event.clear()
            self.worker_thread = threading.Thread(target=self._background_worker, daemon=True, name="RecordingWorker")
            self.worker_thread.start()
            print(f"[RECORDING] Recording Manager active. Storage: {self.storage_dir}", flush=True)

        self._check_auto_record()

    def stop(self):
        with self.lock:
            self.running = False
            self._stop_epoch += 1
            self._stop_event.set()
            wt = self.worker_thread
            self.worker_thread = None

            pending = list(self._pending_starts.values())
            for sess in pending:
                sess._cancel_event.set()

            sessions = list(self.active_sessions.values())
            self.active_sessions.clear()
            for s in sessions:
                self._stopping_sessions[id(s)] = s

        for s in sessions:
            try:
                s.stop()
            finally:
                with self.lock:
                    self._stopping_sessions.pop(id(s), None)

        if wt and wt is not threading.current_thread() and wt.is_alive():
            wt.join(timeout=2.5)
        self.save_index()

    def _check_auto_record(self):
        cfg = self.config_provider() or {}
        rec_cfg = self._get_recording_config()
        auto_cams = rec_cfg.get("autoRecordCameras", [])
        for cam in cfg.get("cameras", []):
            cid = cam.get("id")
            if cid in auto_cams and cid not in self.active_sessions:
                self.start_recording(cid, mode="continuous")

    def _get_disk_index_mtime(self) -> float:
        try:
            return os.path.getmtime(self.index_file) if os.path.exists(self.index_file) else 0.0
        except OSError:
            return 0.0

    def _normalize_in_memory_locked(self) -> bool:
        known_cids = self._configured_camera_ids()
        normalized: Dict[str, Dict[str, Any]] = {}
        changed_any = False
        for seg_id, raw_item in list(self.index.items()):
            entry, changed = normalize_recording_entry(
                seg_id,
                raw_item,
                base_dir=self.base_dir,
                storage_dir=self.storage_dir,
                configured_camera_ids=known_cids,
            )
            if entry is not None:
                normalized[entry["id"]] = entry
                if changed or entry["id"] != seg_id:
                    changed_any = True
            else:
                changed_any = True
        self.index = normalized
        return changed_any

    def _sync_from_disk_if_changed_locked(self) -> None:
        disk_mtime = self._get_disk_index_mtime()
        if disk_mtime > 0 and disk_mtime != self._index_mtime:
            self.load_index()
        else:
            self._normalize_in_memory_locked()

    def load_index(self):
        with self.lock:
            if os.path.exists(self.index_file):
                raw = read_json_index(self.index_file)
                self.index = raw
                migrated = self._normalize_in_memory_locked()
                self._index_mtime = self._get_disk_index_mtime()
                if migrated:
                    self.save_index()
            else:
                self.index = {}
                self._index_mtime = 0.0

    def save_index(self):
        with self.lock:
            self._normalize_in_memory_locked()
            try:
                atomic_write_json_index(self.index_file, self.index)
                self._index_mtime = self._get_disk_index_mtime()
            except Exception as e:
                print(f"[RECORDING] Error saving index: {e}", file=sys.stderr)

    def get_raw_or_synced_index(self) -> Dict[str, Dict[str, Any]]:
        """Used by CamHubStorageManager during reconciliation to respect external disk changes or memory updates."""
        with self.lock:
            disk_mtime = self._get_disk_index_mtime()
            if disk_mtime > 0 and disk_mtime != self._index_mtime:
                return read_json_index(self.index_file)
            return {k: dict(v) for k, v in self.index.items()}

    def get_synchronized_index_copy(self) -> Dict[str, Dict[str, Any]]:
        with self.lock:
            self._sync_from_disk_if_changed_locked()
            return {k: dict(v) for k, v in self.index.items()}

    def replace_synchronized_index(self, new_index: Dict[str, Dict[str, Any]]) -> None:
        with self.lock:
            self.index = {k: dict(v) for k, v in new_index.items()}
            self._normalize_in_memory_locked()
            atomic_write_json_index(self.index_file, self.index)
            self._index_mtime = self._get_disk_index_mtime()

    def get_active_camera_ids(self) -> List[str]:
        with self.lock:
            return [cid for cid, s in self.active_sessions.items() if s.is_active()]

    def get_active_recording_paths(self) -> List[str]:
        """Return concrete file paths of segments currently being recorded (including pending/stopping sessions)."""
        paths: List[str] = []
        with self.lock:
            active = list(self.active_sessions.values())
            pending_or_stopping = list(self._pending_starts.values()) + list(self._stopping_sessions.values())
        for s in active:
            paths.extend(s.get_active_segment_paths(include_pending_or_stopping=False))
        for s in pending_or_stopping:
            paths.extend(s.get_active_segment_paths(include_pending_or_stopping=True))
        return paths

    def _find_session_for_file_locked(self, norm_path: str) -> Tuple[Optional[RecordingSession], bool]:
        norm_cmp = os.path.normcase(os.path.realpath(norm_path))
        candidates = (
            [(s, False) for s in self.active_sessions.values()]
            + [(s, True) for s in self._pending_starts.values()]
            + [(s, True) for s in self._stopping_sessions.values()]
        )
        for s, force_live in candidates:
            if not force_live and not s.is_active():
                continue
            active_segs = {
                os.path.normcase(os.path.realpath(os.path.abspath(p)))
                for p in s.get_active_segment_paths(include_pending_or_stopping=force_live)
                if os.path.isfile(p)
            }
            if norm_cmp in active_segs:
                return s, True
            cam_dir = os.path.normcase(os.path.realpath(os.path.abspath(os.path.join(s.storage_dir, s.camera_id))))
            try:
                if os.path.normcase(os.path.commonpath([cam_dir, norm_cmp])) == cam_dir:
                    return s, False
            except ValueError:
                continue
        return None, False

    def scan_and_sync_filesystem(self):
        """Discovers recording files on disk, repairs camera identities, and cleans stale ghost entries."""
        with self.lock:
            self._sync_from_disk_if_changed_locked()
            known_cids = self._configured_camera_ids()

            mp4_files = sorted(glob.iglob(os.path.join(self.storage_dir, "**", "*.mp4"), recursive=True))
            existing_paths = {item.get("filePath"): seg_id for seg_id, item in self.index.items() if item.get("filePath")}

            for filepath in mp4_files:
                if not os.path.isfile(filepath):
                    continue
                norm_path = os.path.normpath(filepath)
                try:
                    rel_path = to_rel_posix_path(self.base_dir, norm_path, fallback_root=self.storage_dir)
                except ValueError:
                    continue
                if not rel_path:
                    continue

                filename = os.path.basename(norm_path)
                session, is_active_seg = self._find_session_for_file_locked(norm_path)
                session_cid = session.camera_id if session else None

                cam_id, authoritative_dir_cid, date_str = resolve_camera_identity(
                    rel_path,
                    base_dir=self.base_dir,
                    storage_dir=self.storage_dir,
                    session_camera_id=session_cid,
                    configured_camera_ids=known_cids,
                )

                try:
                    stat = os.stat(norm_path)
                    size = stat.st_size
                    mtime = stat.st_mtime
                    ctime = stat.st_ctime
                except OSError:
                    continue

                if not date_str:
                    date_str = datetime.fromtimestamp(ctime).strftime("%Y-%m-%d")

                if rel_path not in existing_paths:
                    seg_id = os.path.splitext(filename)[0]
                    if seg_id in self.index and self.index[seg_id].get("filePath") != rel_path:
                        seg_id = f"{cam_id}_{seg_id}"

                    mode = (
                        session.mode
                        if session
                        else ("motion" if "motion" in filename.lower() else "continuous")
                    )
                    status = (
                        "recording"
                        if is_active_seg
                        else ("completed" if size > 1024 else "corrupt")
                    )
                    self.index[seg_id] = {
                        "id": seg_id,
                        "cameraId": cam_id,
                        "date": date_str,
                        "fileName": filename,
                        "filePath": rel_path,
                        "fileSizeBytes": size,
                        "startTime": int(ctime * 1000),
                        "endTime": int(max(ctime, mtime) * 1000),
                        "durationSeconds": round(max(0.0, mtime - ctime), 1),
                        "status": status,
                        "mode": mode,
                        "format": "mp4",
                    }
                    existing_paths[rel_path] = seg_id
                else:
                    seg_id = existing_paths[rel_path]
                    entry = self.index[seg_id]
                    if authoritative_dir_cid and entry.get("cameraId") != authoritative_dir_cid:
                        entry["cameraId"] = authoritative_dir_cid
                    if not entry.get("date") and date_str:
                        entry["date"] = date_str
                    if entry.get("fileSizeBytes") != size:
                        entry["fileSizeBytes"] = size
                        entry["endTime"] = int(max(entry.get("startTime", 0) / 1000.0, mtime) * 1000)
                        entry["durationSeconds"] = round(max(0.0, mtime - (entry["startTime"] / 1000.0)), 1)
                    if is_active_seg:
                        entry["status"] = "recording"
                    elif entry.get("status") == "recording" or size > 1024:
                        entry["status"] = "completed" if size > 1024 else "corrupt"

            # Remove entries whose physical files were deleted from disk
            to_remove = []
            for seg_id, item in self.index.items():
                rel_p = item.get("filePath", "")
                if not rel_p:
                    to_remove.append(seg_id)
                    continue
                full_path = rel_p if os.path.isabs(rel_p) else os.path.join(self.base_dir, rel_p)
                if not os.path.isfile(full_path):
                    to_remove.append(seg_id)
            for seg_id in to_remove:
                del self.index[seg_id]

            self.save_index()

    def get_stream_url_for_camera(self, cid: str) -> str:
        """Determines best RTSP or MJPEG URL for recording without disturbing live view."""
        cfg = self.config_provider() or {}
        rec_cfg = self._get_recording_config()
        cam = resolve_camera(cfg.get("cameras", []), cid)
        if not cam:
            return ""

        canonical_cid = cam.get("id", cid)
        pref = rec_cfg.get("preferredSource", "rtsp")

        if pref == "rtsp":
            rtsp_port = cam.get("rtspPort")
            if rtsp_port:
                return f"rtsp://127.0.0.1:{rtsp_port}/live/ch0"

            if cam.get("rtspUrl"):
                return cam["rtspUrl"]

            if cam.get("type") == "okam":
                rtsp_arg = get_rtsp_argument(cam.get("cmd"))
                if rtsp_arg:
                    return rtsp_arg
            elif cam.get("fastRtsCmd"):
                rtsp_arg = get_rtsp_argument(cam.get("fastRtsCmd"))
                if rtsp_arg:
                    return rtsp_arg

        port = cam.get("port", 8080)
        stream_path = cam.get("streamPath") or (
            f"/api/cameras/{canonical_cid}/stream.mjpg" if cam.get("type") == "okam" else "/stream.mjpg"
        )
        return f"http://127.0.0.1:{port}{stream_path}"

    def start_recording(self, cid: str, mode: str = "manual", duration: float = 0) -> tuple[bool, str]:
        rec_cfg = self._get_recording_config()
        stats = get_disk_space_stats(self.storage_dir)
        min_free = rec_cfg.get("minDiskFreeGb", 5.0)
        if stats.get("freeGb", 0) < min_free:
            return (
                False,
                f"Disk space critically low ({stats.get('freeGb')} GB free < {min_free} GB threshold). Recording halted.",
            )

        cfg = self.config_provider() or {}
        cam = resolve_camera(cfg.get("cameras", []), cid)
        if cam and cam.get("id"):
            cid = cam["id"]

        stream_url = self.get_stream_url_for_camera(cid)
        if not stream_url:
            return False, f"No stream URL found for camera '{cid}'"

        seg_dur = rec_cfg.get("segmentDurationSeconds", 60)
        cancel_ev = threading.Event()

        with self.lock:
            if cid in self.active_sessions:
                s = self.active_sessions[cid]
                if s.is_active():
                    return True, f"Recording already active for '{cid}' (PID {s.pid})"
                del self.active_sessions[cid]
            if cid in self._pending_starts or any(s.camera_id == cid for s in self._stopping_sessions.values()):
                return False, f"Recording transition already in progress for '{cid}'"
            stop_epoch = self._stop_epoch
            session = RecordingSession(
                camera_id=cid,
                stream_url=stream_url,
                storage_dir=self.storage_dir,
                mode=mode,
                segment_dur=seg_dur,
                duration_limit=duration,
            )
            session._cancel_event = cancel_ev
            self._pending_starts[cid] = session

        ok = False
        msg = ""
        try:
            ok, msg = session.start(cancel_event=cancel_ev)
        except Exception as e:
            ok = False
            msg = f"Recording start error for '{cid}': {e}"
        finally:
            aborted = False
            with self.lock:
                still_pending = self._pending_starts.get(cid) is session
                if still_pending:
                    self._pending_starts.pop(cid, None)
                aborted = (not still_pending) or cancel_ev.is_set() or (stop_epoch != self._stop_epoch)
                if ok and not aborted:
                    self.active_sessions[cid] = session
                elif ok and aborted:
                    self._stopping_sessions[id(session)] = session

        if ok and not aborted:
            return True, msg

        if ok and aborted:
            try:
                session.stop()
            finally:
                with self.lock:
                    self._stopping_sessions.pop(id(session), None)
            return False, f"Recording start cancelled for '{cid}'"

        return False, msg

    def stop_recording(self, cid: str) -> tuple[bool, str]:
        canonical_cid = self._resolve_cam_id(cid)
        with self.lock:
            pending = self._pending_starts.get(canonical_cid)
            if pending is None and canonical_cid != cid:
                pending = self._pending_starts.get(cid)
            if pending is not None:
                pending._cancel_event.set()
                return True, f"Cancelled pending recording start for camera '{canonical_cid}'"

            session = self.active_sessions.pop(canonical_cid, None)
            if session is None and canonical_cid != cid:
                session = self.active_sessions.pop(cid, None)
            if not session:
                return False, f"No active recording for camera '{canonical_cid}'"
            self._stopping_sessions[id(session)] = session

        try:
            session.stop()
        finally:
            with self.lock:
                self._stopping_sessions.pop(id(session), None)
        self.scan_and_sync_filesystem()
        return True, f"Stopped recording for camera '{canonical_cid}'"

    def trigger_motion_recording(self, cid: str, duration: float = 30) -> tuple[bool, str]:
        """Trigger an isolated motion clip recording."""
        return self.start_recording(cid, mode="motion", duration=duration)

    def enforce_retention_policy(self) -> Dict[str, Any]:
        """
        Delegates to CamHubStorageManager.evaluate_retention(dry_run=False) so that all retention
        enforcement flows through a single unified policy engine with active recording & playback protection.
        """
        return self.storage_manager.evaluate_retention(dry_run=False)

    def delete_recording(self, segment_id: str) -> tuple[bool, str]:
        """
        Safely delete a recording segment:
          1. Rejects deletion if protected by active recording or active playback/download lock.
          2. Deletes physical file first via verified safe helper.
          3. Removes metadata ONLY after physical file deletion succeeds or file is confirmed absent.
        """
        with self.lock:
            self._sync_from_disk_if_changed_locked()
            item = self.index.get(segment_id)
            if not item:
                return False, f"Recording '{segment_id}' not found"

            rel_path = item.get("filePath") or item.get("path") or ""
            if not rel_path:
                return False, f"Recording '{segment_id}' has an invalid empty file path"

            full_path = rel_path if os.path.isabs(rel_path) else os.path.join(self.base_dir, rel_path)
            if self.storage_manager.is_file_protected(full_path, rel_path, item):
                return False, f"Recording '{segment_id}' is protected by an active recording or playback lock"

            can_unindex, _, err = safe_remove_media_file(self.base_dir, self.storage_dir, rel_path)
            if not can_unindex:
                return False, f"Failed to delete recording file for '{segment_id}': {err}"

            del self.index[segment_id]
            self.save_index()
            return True, f"Deleted recording '{segment_id}'"

    def list_recordings(self, camera_id: str = None, date_str: str = None, limit: int = 100) -> list:
        self.scan_and_sync_filesystem()
        resolved_cam = self._resolve_cam_id(camera_id) if camera_id else None
        with self.lock:
            items = [dict(item) for item in self.index.values()]

        if resolved_cam:
            items = [item for item in items if item.get("cameraId") == resolved_cam]

        if date_str:
            items = [
                item
                for item in items
                if item.get("date") == date_str or date_str in item.get("filePath", "")
            ]

        items.sort(key=lambda x: x.get("startTime", 0), reverse=True)
        return items[:limit]

    def get_recording_item(self, segment_id: str) -> Optional[dict]:
        with self.lock:
            self._sync_from_disk_if_changed_locked()
            item = self.index.get(segment_id)
            return dict(item) if item else None

    def get_storage_status(self) -> dict:
        rec_cfg = self._get_recording_config()
        disk_stats = get_disk_space_stats(self.storage_dir)
        with self.lock:
            self._sync_from_disk_if_changed_locked()
            items = [dict(i) for i in self.index.values()]
            active_cams = [cid for cid, s in self.active_sessions.items() if s.is_active()]

        total_rec_bytes = sum(int(i.get("fileSizeBytes", 0) or 0) for i in items)
        total_rec_gb = round(total_rec_bytes / (1024**3), 2)
        min_free = rec_cfg.get("minDiskFreeGb", 5.0)
        disk_warning = disk_stats.get("freeGb", 0) < min_free

        return {
            "activeRecordingCameras": active_cams,
            "totalRecordingsCount": len(items),
            "recordingsStorageGb": total_rec_gb,
            "recordingsStorageBytes": total_rec_bytes,
            "disk": disk_stats,
            "diskWarning": disk_warning,
            "minDiskFreeGb": min_free,
            "retentionDays": rec_cfg.get("retentionDays", 7),
            "maxStorageGb": rec_cfg.get("maxStorageGb", 20.0),
        }

    def _background_worker(self):
        """Periodic maintenance: sync filesystem, enforce unified retention, check disk space."""
        while self.running and not self._stop_event.is_set():
            try:
                finished_sessions = []
                with self.lock:
                    finished = [cid for cid, s in self.active_sessions.items() if not s.is_active()]
                    for cid in finished:
                        sess = self.active_sessions.pop(cid)
                        self._stopping_sessions[id(sess)] = sess
                        finished_sessions.append(sess)

                for sess in finished_sessions:
                    try:
                        sess.stop()
                    finally:
                        with self.lock:
                            self._stopping_sessions.pop(id(sess), None)

                self.scan_and_sync_filesystem()
                self.enforce_retention_policy()

                rec_cfg = self._get_recording_config()
                stats = get_disk_space_stats(self.storage_dir)
                min_free = rec_cfg.get("minDiskFreeGb", 5.0)
                if stats.get("freeGb", 0) < min_free:
                    with self.lock:
                        sessions = list(self.active_sessions.values())
                        self.active_sessions.clear()
                        for s in sessions:
                            self._stopping_sessions[id(s)] = s
                    if sessions:
                        print(
                            f"[RECORDING] Safeguard triggered: Free space {stats.get('freeGb')}GB < {min_free}GB. Halting active recordings.",
                            file=sys.stderr,
                            flush=True,
                        )
                        for s in sessions:
                            try:
                                s.stop()
                            finally:
                                with self.lock:
                                    self._stopping_sessions.pop(id(s), None)

                self._stop_event.wait(15.0)
            except Exception:
                self._stop_event.wait(5.0)
