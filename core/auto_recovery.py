"""
CamHub Auto-Recovery & Process Supervisor
Provides safe, controlled process supervision on Windows for camera decoders and adapters.
Prevents orphan FFmpeg/.NET processes, implements exponential backoff, circuit breaking,
and state machine (STARTING, RUNNING, STOPPING, RESTARTING, FAILED).
"""

import os
import sys
import time
import json
import socket
import threading
import subprocess
from enum import Enum
from urllib.request import Request, urlopen

try:
    from core.health_monitor import sanitize_sensitive_data, is_port_listening
    from core.camera_config import parse_camera_command
    from core.credential_redaction import redact_text, sanitize_command_args
except ImportError:
    from .health_monitor import sanitize_sensitive_data, is_port_listening
    from .camera_config import parse_camera_command
    from .credential_redaction import redact_text, sanitize_command_args

# CamHUB project root directory (parent of core/)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SupervisorState(str, Enum):
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    RESTARTING = "RESTARTING"
    FAILED = "FAILED"


DEFAULT_SUPERVISOR_CONFIG = {
    "enabled": True,
    "maxRestartAttempts": 5,
    "windowSeconds": 300,
    "initialBackoffSeconds": 2.0,
    "maxBackoffSeconds": 30.0,
    "backoffMultiplier": 2.0,
    "unhealthyThresholdSeconds": 25.0,
    "stableDurationToResetAttempts": 30.0,
}


def kill_process_tree(pid: int, timeout: float = 4.0):
    """Forcefully and cleanly terminate a Windows process tree (parent and all children like ffmpeg)."""
    try:
        pid_int = int(pid)
    except (ValueError, TypeError):
        return
    if pid_int <= 0:
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid_int)],
            shell=False,
            capture_output=True,
            timeout=timeout,
        )
    except Exception:
        pass


def kill_port_owner(port: int, timeout: float = 4.0):
    """Terminate any process holding a specific TCP port on Windows without shell=True."""
    try:
        port_int = int(port)
        if port_int <= 0 or port_int > 65535:
            return
        ps_expr = f"(Get-NetTCPConnection -LocalPort {port_int} -ErrorAction SilentlyContinue).OwningProcess"
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_expr],
            shell=False,
            text=True,
            timeout=timeout,
        ).strip()
        pids = set(out.split())
        for pid_str in pids:
            if pid_str.isdigit():
                pid = int(pid_str)
                if pid > 0:
                    kill_process_tree(pid, timeout=timeout)
    except Exception:
        pass


def _reap_process(proc):
    """Terminate and wait on a Popen object cleanly without leaking zombie handles."""
    if proc is None:
        return
    try:
        kill_process_tree(proc.pid)
    except Exception:
        pass
    try:
        proc.terminate()
    except Exception:
        pass
    try:
        proc.wait(timeout=1.5)
    except Exception:
        pass


class CameraSupervisor:
    """Manages the process lifecycle, restarts, and backoff for a single camera."""

    def __init__(
        self,
        camera_id: str,
        name: str,
        port: int,
        cmd,
        config: dict = None,
        cam_type: str = "v380",
        shared_port: bool = False,
        shared_coordinator=None,
    ):
        self.camera_id = camera_id
        self.name = name
        self.port = port
        self.cmd = cmd
        self.cam_type = cam_type
        self.shared_port = shared_port
        self._shared_coordinator = shared_coordinator
        self.config = dict(DEFAULT_SUPERVISOR_CONFIG)
        if config:
            self.config.update(config)

        self.state = SupervisorState.STOPPED
        self.process = None
        self.pid = None
        self.lock = threading.Lock()

        # Supervision & cancellation metrics
        self.restart_history = []  # list of float timestamps
        self.last_restart_time = 0.0
        self.last_exit_code = None
        self.last_failure_reason = ""
        self.state_entered_at = time.time()
        self.healthy_since = None
        self.unhealthy_since = None
        self.recovery_attempts = 0
        self.current_backoff = self.config.get("initialBackoffSeconds", 2.0)
        self.next_restart_allowed_at = 0.0
        self._op_generation = 0
        self._cancel_event = threading.Event()
        self._pending_recovery_reason = None

    def _set_state(self, new_state: SupervisorState, reason: str = ""):
        if self.state != new_state:
            self.state = new_state
            self.state_entered_at = time.time()
        if reason:
            self.last_failure_reason = reason

    def _new_op_locked(self) -> tuple[int, threading.Event]:
        self._op_generation += 1
        self._cancel_event.set()
        ev = threading.Event()
        self._cancel_event = ev
        return self._op_generation, ev

    def _invalidate_op_locked(self):
        self._op_generation += 1
        self._cancel_event.set()
        self._cancel_event = threading.Event()
        self._pending_recovery_reason = None

    def _adapter_worker_action(self, action: str) -> bool:
        """Send start/stop/restart action to a specific worker inside the multi-camera adapter."""
        try:
            url = f"http://127.0.0.1:{self.port}/api/cameras/{self.camera_id}/{action}"
            req = Request(url, method="POST", headers={"User-Agent": "CamHub-Supervisor/1.0"})
            with urlopen(req, timeout=2.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _cleanup_non_shared_hardware(self, proc, port: int, kill_port: bool = True):
        if proc is not None:
            _reap_process(proc)
        if kill_port:
            kill_port_owner(port)

    def start(self, reason: str = "manual_start", expected_op_gen: int = None) -> tuple[bool, str]:
        with self.lock:
            if expected_op_gen is not None and self._op_generation != expected_op_gen:
                return False, f"Start aborted for '{self.camera_id}' (superseded)"

            if self.state == SupervisorState.RUNNING:
                if self.process is not None and self.process.poll() is None:
                    return True, f"Camera '{self.camera_id}' is already running (PID {self.pid})"
            elif self.state == SupervisorState.STARTING and expected_op_gen is None:
                return False, f"Start already in progress for '{self.camera_id}'"

            # Manual user actions reset a tripped circuit breaker;
            # automated recovery is blocked when in FAILED state.
            is_manual = str(reason).startswith("manual_") or reason == "user_reset"
            if self.state == SupervisorState.FAILED:
                if not is_manual:
                    return False, f"Camera '{self.camera_id}' in FAILED state. Reset circuit breaker before restarting."
                self.recovery_attempts = 0
                self.restart_history.clear()
                self.current_backoff = self.config.get("initialBackoffSeconds", 2.0)
                self.next_restart_allowed_at = 0.0

            op_gen, cancel_ev = self._new_op_locked()
            self._pending_recovery_reason = None
            self.healthy_since = None
            self.unhealthy_since = None
            self._set_state(SupervisorState.STARTING, reason)
            cmd = self.cmd
            port = self.port
            shared = self.shared_port
            cid = self.camera_id

        if shared:
            if self._shared_coordinator is not None:
                ok, msg, adapter_pid = self._shared_coordinator.ensure_adapter_and_worker(
                    self, cmd, port, op_gen, cancel_ev
                )
            else:
                ok, msg, adapter_pid = self._start_standalone_shared(cmd, port, op_gen, cancel_ev)

            with self.lock:
                if self._op_generation != op_gen or cancel_ev.is_set():
                    return False, f"Start of '{cid}' cancelled before completion"
                if ok:
                    self.pid = adapter_pid
                    self._set_state(SupervisorState.RUNNING, msg)
                else:
                    self._set_state(SupervisorState.STOPPED, msg)
                return ok, msg

        try:
            argv = parse_camera_command(cmd)
        except Exception as e:
            with self.lock:
                if self._op_generation == op_gen:
                    self._set_state(SupervisorState.FAILED, str(e))
            return False, f"Invalid command for '{cid}': {e}"

        if not argv:
            msg = f"Empty command configured for camera '{cid}'"
            with self.lock:
                if self._op_generation == op_gen:
                    self._set_state(SupervisorState.FAILED, msg)
            return False, msg

        if is_port_listening(port, timeout=0.3):
            kill_port_owner(port)
            if cancel_ev.wait(0.4):
                return False, f"Start of '{cid}' cancelled"

        with self.lock:
            if self._op_generation != op_gen or cancel_ev.is_set():
                return False, f"Start of '{cid}' cancelled"

        try:
            clean_cmd = redact_text(sanitize_sensitive_data(" ".join(sanitize_command_args(argv))))
            print(f"[SUPERVISOR] Starting '{cid}' on port {port} ({clean_cmd[:70]}...)", flush=True)
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            proc = subprocess.Popen(
                argv,
                shell=False,
                cwd=BASE_DIR,
                stdin=subprocess.DEVNULL,
                creationflags=creationflags,
            )
        except Exception as e:
            with self.lock:
                if self._op_generation == op_gen:
                    self._set_state(SupervisorState.FAILED, str(e))
            return False, f"Failed to start camera '{cid}': {e}"

        with self.lock:
            if self._op_generation != op_gen or cancel_ev.is_set() or self.state == SupervisorState.STOPPED:
                if self._op_generation == op_gen:
                    self.process = None
                    self.pid = None
                cancelled = True
            else:
                self.process = proc
                self.pid = proc.pid
                self._set_state(SupervisorState.RUNNING, "Started successfully")
                cancelled = False

        if cancelled:
            _reap_process(proc)
            return False, f"Start of '{cid}' cancelled during spawn"

        return True, f"Started camera '{cid}' (PID {proc.pid})"

    def _start_standalone_shared(self, cmd, port: int, op_gen: int, cancel_ev: threading.Event):
        """Start/attach to shared adapter port when running without AutoRecoveryManager."""
        if not is_port_listening(port, timeout=0.3):
            try:
                argv = parse_camera_command(cmd)
            except Exception as e:
                return False, f"Invalid adapter command: {e}", None
            if not argv:
                return False, f"Empty adapter command for '{self.camera_id}'", None
            try:
                creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                proc = subprocess.Popen(
                    argv,
                    shell=False,
                    cwd=BASE_DIR,
                    stdin=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
            except Exception as e:
                return False, f"Failed to start adapter for '{self.camera_id}': {e}", None

            with self.lock:
                if self._op_generation != op_gen or cancel_ev.is_set() or self.state == SupervisorState.STOPPED:
                    if self._op_generation == op_gen:
                        self.process = None
                    cancelled = True
                else:
                    self.process = proc
                    cancelled = False
            if cancelled:
                _reap_process(proc)
                return False, f"Start of '{self.camera_id}' cancelled", None

            ready = False
            for _ in range(15):
                if cancel_ev.is_set():
                    break
                if proc.poll() is not None:
                    with self.lock:
                        if self._op_generation == op_gen and self.process is proc:
                            self.process = None
                    return False, f"Shared adapter exited prematurely (code {proc.returncode})", None
                if is_port_listening(port, timeout=0.2):
                    ready = True
                    break
                if cancel_ev.wait(0.15):
                    break

            if not ready:
                _reap_process(proc)
                with self.lock:
                    if self._op_generation == op_gen and self.process is proc:
                        self.process = None
                if cancel_ev.is_set():
                    return False, f"Start of '{self.camera_id}' cancelled", None
                return False, f"Shared adapter on port {port} missed readiness deadline", None

        if not self._adapter_worker_action("start"):
            return False, f"Adapter worker '{self.camera_id}' failed to start on port {port}", None
        pid = self.process.pid if self.process else None
        return True, f"Started camera '{self.camera_id}' worker on adapter (port {port})", pid

    def stop(self, reason: str = "manual_stop", force_kill_port: bool = False) -> tuple[bool, str]:
        with self.lock:
            self._invalidate_op_locked()
            self.healthy_since = None
            self.unhealthy_since = None
            self._set_state(SupervisorState.STOPPING, reason)
            proc = self.process
            self.process = None
            self.pid = None
            shared = self.shared_port
            port = self.port
            cid = self.camera_id

        if shared and not force_kill_port and reason not in ("manual_stop_all", "server_shutdown"):
            worker_ok = True
            if is_port_listening(port, timeout=0.3):
                worker_ok = self._adapter_worker_action("stop")
            with self.lock:
                self._set_state(SupervisorState.STOPPED, reason)
            if not worker_ok:
                return False, f"Failed to stop camera '{cid}' worker on port {port}"
            return True, f"Stopped camera '{cid}' worker on port {port}"

        self._cleanup_non_shared_hardware(proc, port, kill_port=(not shared))
        if shared and self._shared_coordinator is not None:
            self._shared_coordinator.stop_shared_adapter(port, reason)
        elif shared:
            kill_port_owner(port)

        with self.lock:
            self._set_state(SupervisorState.STOPPED, reason)
        return True, f"Stopped camera '{cid}'"

    def restart(self, reason: str = "manual_restart") -> tuple[bool, str]:
        now = time.time()
        with self.lock:
            op_gen, cancel_ev = self._new_op_locked()
            self._pending_recovery_reason = None
            self.healthy_since = None
            self.unhealthy_since = None
            self._set_state(SupervisorState.RESTARTING, reason)
            self.restart_history.append(now)
            self.last_restart_time = now
            shared = self.shared_port
            port = self.port
            cid = self.camera_id
            proc = self.process

        if shared and is_port_listening(port, timeout=0.3):
            ok = self._adapter_worker_action("restart")
            with self.lock:
                if self._op_generation != op_gen or cancel_ev.is_set():
                    return False, f"Restart of '{cid}' cancelled"
                if ok:
                    self._set_state(SupervisorState.RUNNING, "Restarted camera worker")
                    return True, f"Restarted camera '{cid}' worker on port {port}"
                self._set_state(SupervisorState.STOPPED, "Adapter worker restart failed")
                return False, f"Failed to restart camera '{cid}' worker on port {port}"

        if not shared:
            with self.lock:
                self.process = None
                self.pid = None
            self._cleanup_non_shared_hardware(proc, port, kill_port=True)

        if cancel_ev.wait(0.8):
            return False, f"Restart of '{cid}' cancelled"
        return self.start(reason=reason, expected_op_gen=op_gen)

    def reset_circuit_breaker(self) -> tuple[bool, str]:
        with self.lock:
            self._invalidate_op_locked()
            self.recovery_attempts = 0
            self.restart_history.clear()
            self.current_backoff = self.config.get("initialBackoffSeconds", 2.0)
            self.next_restart_allowed_at = 0.0
            self.healthy_since = None
            self.unhealthy_since = None
            self._set_state(SupervisorState.STOPPED, "Circuit breaker reset by user")
            return True, f"Reset circuit breaker for camera '{self.camera_id}'"

    def check_health_and_supervise(self, health_data: dict, now: float = None):
        """Called by background supervision loop to detect crashes, zombie streams, and manage auto-recovery."""
        if now is None:
            now = time.time()

        if not self.config.get("enabled", True):
            return

        trigger_reason = None
        shared_to_check = None

        with self.lock:
            if self.state not in (SupervisorState.RUNNING, SupervisorState.STARTING):
                return

            # 1. Process Exit Detection
            if self.process is not None:
                ret = self.process.poll()
                if ret is not None:
                    self.last_exit_code = ret
                    self.process = None
                    self.pid = None
                    self._pending_recovery_reason = f"Process crashed with exit code {ret}"
                    trigger_reason = self._pending_recovery_reason
            elif self.shared_port and self._shared_coordinator is not None:
                shared_to_check = self.port

        if trigger_reason is None and shared_to_check is not None:
            crashed, exit_code = self._shared_coordinator.check_shared_process_crashed(shared_to_check)
            if crashed:
                with self.lock:
                    if self.state in (SupervisorState.RUNNING, SupervisorState.STARTING):
                        self.last_exit_code = exit_code
                        self.pid = None
                        self._pending_recovery_reason = f"Shared adapter exited with code {exit_code}"
                        trigger_reason = self._pending_recovery_reason

        if trigger_reason is not None:
            self._trigger_auto_recovery(trigger_reason, now)
            return

        with self.lock:
            if self.state not in (SupervisorState.RUNNING, SupervisorState.STARTING):
                return

            # Retry previously deferred process-exit incident once backoff elapses even if health_data is None
            if self._pending_recovery_reason is not None:
                if now >= self.next_restart_allowed_at:
                    trigger_reason = self._pending_recovery_reason
                else:
                    return
            elif health_data:
                h_status = health_data.get("status")
                h_reason = health_data.get("reason", "")
                checks = health_data.get("checks", {})

                if h_status == "HEALTHY":
                    if self.healthy_since is None:
                        self.healthy_since = now
                    self.unhealthy_since = None

                    stable_window = self.config.get("stableDurationToResetAttempts", 30.0)
                    if (now - self.healthy_since) >= stable_window:
                        self.recovery_attempts = 0
                        self.current_backoff = self.config.get("initialBackoffSeconds", 2.0)
                        win = self.config.get("windowSeconds", 300)
                        self.restart_history = [t for t in self.restart_history if now - t < win]
                elif h_status in ("OFFLINE", "DEGRADED"):
                    self.healthy_since = None
                    if self.unhealthy_since is None:
                        self.unhealthy_since = now

                    unhealthy_dur = now - self.unhealthy_since
                    thresh = self.config.get("unhealthyThresholdSeconds", 25.0)
                    is_critical = (h_status == "OFFLINE") or checks.get("streamFrozen") or not checks.get("portListening")
                    if is_critical and unhealthy_dur >= thresh:
                        trigger_reason = f"Stream unhealthy for {round(unhealthy_dur, 1)}s: {h_reason}"

        if trigger_reason is not None:
            self._trigger_auto_recovery(trigger_reason, now)

    def _trigger_auto_recovery(self, reason: str, now: float):
        """Evaluate circuit breaker, backoff, and reserve at most one auto-restart."""
        trip_cleanup = False
        trip_shared = False
        proc_to_kill = None
        port_to_clean = self.port
        cid = self.camera_id
        op_gen = None
        cancel_ev = None

        with self.lock:
            win = self.config.get("windowSeconds", 300)
            max_attempts = self.config.get("maxRestartAttempts", 5)

            self.restart_history = [t for t in self.restart_history if now - t < win]

            if len(self.restart_history) >= max_attempts:
                msg = f"Circuit breaker tripped: {len(self.restart_history)} restarts in {win}s. Waiting for manual intervention."
                print(f"[SUPERVISOR] Camera '{cid}' -> FAILED: {msg}", flush=True)
                self._invalidate_op_locked()
                self.healthy_since = None
                self.unhealthy_since = None
                self._set_state(SupervisorState.FAILED, msg)
                proc_to_kill = self.process
                self.process = None
                self.pid = None
                trip_cleanup = True
                trip_shared = self.shared_port
            elif now < self.next_restart_allowed_at:
                # Defer recovery while in backoff waiting period
                self._pending_recovery_reason = reason
                return
            else:
                self._pending_recovery_reason = None
                self.healthy_since = None
                self.unhealthy_since = None
                self.recovery_attempts += 1
                self.restart_history.append(now)
                self.last_restart_time = now
                backoff = min(
                    self.config.get("maxBackoffSeconds", 30.0),
                    self.config.get("initialBackoffSeconds", 2.0)
                    * (self.config.get("backoffMultiplier", 2.0) ** (self.recovery_attempts - 1)),
                )
                self.current_backoff = backoff
                self.next_restart_allowed_at = now + backoff
                self._set_state(SupervisorState.RESTARTING, reason)
                op_gen, cancel_ev = self._new_op_locked()
                print(
                    f"[SUPERVISOR] Auto-recovering '{cid}' (attempt {self.recovery_attempts}/{max_attempts}, backoff {backoff}s). Reason: {reason}",
                    flush=True,
                )

        if trip_cleanup:
            if trip_shared:
                if is_port_listening(port_to_clean, timeout=0.3):
                    self._adapter_worker_action("stop")
            else:
                self._cleanup_non_shared_hardware(proc_to_kill, port_to_clean, kill_port=True)
            return

        threading.Thread(
            target=self._execute_auto_restart,
            args=(reason, op_gen, cancel_ev),
            daemon=True,
        ).start()

    def _execute_auto_restart(
        self,
        reason: str,
        op_gen: int = None,
        cancel_event: threading.Event = None,
    ):
        with self.lock:
            if op_gen is not None and self._op_generation != op_gen:
                return
            if cancel_event is None:
                cancel_event = self._cancel_event
            shared = self.shared_port
            port = self.port
            cid = self.camera_id
            proc = self.process
            if not shared:
                self.process = None
                self.pid = None

        if shared and is_port_listening(port, timeout=0.3):
            ok = self._adapter_worker_action("restart")
            with self.lock:
                if (op_gen is not None and self._op_generation != op_gen) or cancel_event.is_set():
                    return
                if ok:
                    self._set_state(SupervisorState.RUNNING, f"auto_recovery_worker: {reason}")
                else:
                    self._set_state(SupervisorState.STOPPED, f"auto_recovery_worker_failed: {reason}")
                return

        if not shared:
            self._cleanup_non_shared_hardware(proc, port, kill_port=True)

        if cancel_event.wait(1.0):
            return
        self.start(reason=f"auto_recovery: {reason}", expected_op_gen=op_gen)

    def to_dict(self) -> dict:
        now = time.time()
        with self.lock:
            win = self.config.get("windowSeconds", 300)
            recent_count = sum(1 for t in self.restart_history if now - t < win)
            state = self.state
            state_dur = round(now - self.state_entered_at, 1)
            proc = self.process
            pid = self.pid
            shared = self.shared_port
            port = self.port
            last_exit_code = self.last_exit_code
            last_restart_time = self.last_restart_time
            max_attempts = self.config.get("maxRestartAttempts", 5)
            current_backoff = self.current_backoff
            next_allowed = self.next_restart_allowed_at
            reason = self.last_failure_reason
            cid = self.camera_id
            name = self.name

        is_running = False
        if state in (SupervisorState.FAILED, SupervisorState.STOPPED):
            is_running = False
        elif proc is not None:
            is_running = proc.poll() is None
        elif shared or state == SupervisorState.RUNNING:
            is_running = is_port_listening(port, timeout=0.2)

        return {
            "id": cid,
            "name": name,
            "port": port,
            "state": state.value,
            "running": is_running,
            "pid": pid,
            "lastExitCode": last_exit_code,
            "lastRestartTime": int(last_restart_time * 1000) if last_restart_time > 0 else None,
            "stateDurationSeconds": state_dur,
            "recentRestartCount": recent_count,
            "maxRestartAttempts": max_attempts,
            "circuitBreakerTripped": state == SupervisorState.FAILED,
            "currentBackoffSeconds": round(current_backoff, 1),
            "nextAllowedRestartIn": max(0.0, round(next_allowed - now, 1)),
            "reason": reason,
        }


class AutoRecoveryManager:
    """Fleet-wide process supervisor & auto-recovery manager."""

    def __init__(self, config_provider, health_monitor=None):
        self.config_provider = config_provider
        self.health_monitor = health_monitor
        self.supervisors = {}
        self.aliases = {}
        self.lock = threading.RLock()
        self.running = False
        self.worker_thread = None
        self._stop_event = threading.Event()
        self._shared_processes = {}  # port -> {"proc": Popen, "pid": int}
        self._port_launch_locks = {}  # port -> threading.Lock

    def _get_port_lock(self, port: int) -> threading.Lock:
        with self.lock:
            lk = self._port_launch_locks.get(port)
            if lk is None:
                lk = threading.Lock()
                self._port_launch_locks[port] = lk
            return lk

    def ensure_adapter_and_worker(
        self,
        sup: CameraSupervisor,
        cmd,
        port: int,
        op_gen: int,
        cancel_ev: threading.Event,
    ) -> tuple[bool, str, int]:
        """Serialize shared adapter startup per port outside global locks, then start worker."""
        port_lock = self._get_port_lock(port)
        with port_lock:
            with sup.lock:
                if sup._op_generation != op_gen or cancel_ev.is_set():
                    return False, f"Start of '{sup.camera_id}' cancelled", None

            with self.lock:
                shared_entry = self._shared_processes.get(port)
                shared_proc = shared_entry.get("proc") if shared_entry else None

            adapter_alive = shared_proc is not None and shared_proc.poll() is None and is_port_listening(port, timeout=0.25)
            port_up = is_port_listening(port, timeout=0.25)

            if not adapter_alive and not port_up:
                try:
                    argv = parse_camera_command(cmd)
                except Exception as e:
                    return False, f"Invalid shared adapter command: {e}", None
                if not argv:
                    return False, f"Empty shared adapter command for '{sup.camera_id}'", None

                clean_cmd = redact_text(sanitize_sensitive_data(" ".join(sanitize_command_args(argv))))
                print(f"[SUPERVISOR] Starting shared adapter on port {port} ({clean_cmd[:70]}...)", flush=True)
                try:
                    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    proc = subprocess.Popen(
                        argv,
                        shell=False,
                        cwd=BASE_DIR,
                        stdin=subprocess.DEVNULL,
                        creationflags=creationflags,
                    )
                except Exception as e:
                    return False, f"Failed to launch shared adapter on port {port}: {e}", None

                with self.lock:
                    self._shared_processes[port] = {"proc": proc, "pid": proc.pid}

                ready = False
                cancelled = False
                exited_code = None
                for _ in range(18):
                    with sup.lock:
                        if sup._op_generation != op_gen or cancel_ev.is_set():
                            cancelled = True
                            break
                    ret = proc.poll()
                    if ret is not None:
                        exited_code = ret
                        break
                    if is_port_listening(port, timeout=0.2):
                        ready = True
                        break
                    if cancel_ev.wait(0.15):
                        cancelled = True
                        break

                if not ready:
                    _reap_process(proc)
                    with self.lock:
                        cur = self._shared_processes.get(port)
                        if cur and cur.get("proc") is proc:
                            self._shared_processes.pop(port, None)
                    if cancelled:
                        return False, f"Start of '{sup.camera_id}' cancelled", None
                    if exited_code is not None:
                        return False, f"Shared adapter on port {port} exited prematurely (code {exited_code})", None
                    return False, f"Shared adapter on port {port} missed readiness deadline", None
            elif shared_proc is not None and shared_proc.poll() is not None and not port_up:
                with self.lock:
                    cur = self._shared_processes.get(port)
                    if cur and cur.get("proc") is shared_proc:
                        self._shared_processes.pop(port, None)

        # Outside port_lock? Actually starting individual workers via HTTP can run safely here
        if not sup._adapter_worker_action("start"):
            return False, f"Adapter worker '{sup.camera_id}' start failed on port {port}", None

        with self.lock:
            entry = self._shared_processes.get(port)
            adapter_pid = entry.get("pid") if entry else None
        return True, f"Started camera '{sup.camera_id}' worker on adapter (port {port})", adapter_pid

    def check_shared_process_crashed(self, port: int) -> tuple[bool, int]:
        with self.lock:
            entry = self._shared_processes.get(port)
            proc = entry.get("proc") if entry else None
        if proc is None:
            return False, None
        ret = proc.poll()
        if ret is not None:
            with self.lock:
                cur = self._shared_processes.get(port)
                if cur and cur.get("proc") is proc:
                    self._shared_processes.pop(port, None)
            return True, ret
        return False, None

    def stop_shared_adapter(self, port: int, reason: str = "shutdown"):
        port_lock = self._get_port_lock(port)
        with port_lock:
            with self.lock:
                entry = self._shared_processes.pop(port, None)
            proc = entry.get("proc") if entry else None
            _reap_process(proc)
            kill_port_owner(port)

    def _resolve_sup(self, cid: str):
        with self.lock:
            resolved = self.aliases.get(cid, cid)
            return self.supervisors.get(resolved)

    def start(self):
        with self.lock:
            if self.running:
                return
            self.running = True
            self._stop_event.clear()
        self._sync_supervisors()
        with self.lock:
            self.worker_thread = threading.Thread(target=self._run_loop, daemon=True, name="AutoRecoveryLoop")
            self.worker_thread.start()
        print("[SUPERVISOR] Auto-Recovery Manager started.", flush=True)

    def stop(self):
        with self.lock:
            self.running = False
            self._stop_event.set()
            wt = self.worker_thread
            self.worker_thread = None
        if wt and wt is not threading.current_thread() and wt.is_alive():
            wt.join(timeout=2.5)

    def shutdown_all(self):
        """Cleanly terminate all managed child processes when CamHUB server shuts down."""
        print("[SUPERVISOR] Cleaning up all managed camera process trees...", flush=True)
        self.stop()
        with self.lock:
            sups = list(self.supervisors.values())
            shared_ports = {s.port for s in sups if s.shared_port and s.port} | set(self._shared_processes.keys())
        for s in sups:
            if not s.shared_port:
                try:
                    s.stop(reason="server_shutdown", force_kill_port=True)
                except Exception:
                    pass
            else:
                with s.lock:
                    s._invalidate_op_locked()
                    s.process = None
                    s.pid = None
                    s._set_state(SupervisorState.STOPPED, "server_shutdown")
        for port in shared_ports:
            try:
                self.stop_shared_adapter(port, "server_shutdown")
            except Exception:
                pass
        print("[SUPERVISOR] All child processes cleanly terminated.", flush=True)

    def _sync_supervisors(self):
        cfg = self.config_provider()
        global_rec_cfg = cfg.get("autoRecovery", {})
        cameras = cfg.get("cameras", [])

        port_counts = {}
        for cam in cameras:
            p = cam.get("port")
            if p:
                port_counts[p] = port_counts.get(p, 0) + 1

        removed_sups = []
        with self.lock:
            active_ids = set()
            self.aliases.clear()
            for cam in cameras:
                cid = cam.get("id")
                if not cid:
                    continue
                port = cam.get("port")
                name = cam.get("name", cid)
                cmd = cam.get("cmd", "")
                cam_type = cam.get("type", "v380")
                shared_port = (port_counts.get(port, 0) > 1) or (cam_type == "okam")
                active_ids.add(cid)

                for al in cam.get("aliases", []):
                    self.aliases[al] = cid

                merged_cfg = dict(DEFAULT_SUPERVISOR_CONFIG)
                merged_cfg.update(global_rec_cfg)
                if "autoRecovery" in cam:
                    merged_cfg.update(cam["autoRecovery"])

                if cid not in self.supervisors:
                    self.supervisors[cid] = CameraSupervisor(
                        cid,
                        name,
                        port,
                        cmd,
                        merged_cfg,
                        cam_type=cam_type,
                        shared_port=shared_port,
                        shared_coordinator=self,
                    )
                else:
                    sup = self.supervisors[cid]
                    with sup.lock:
                        sup.name = name
                        sup.port = port
                        sup.cmd = cmd
                        sup.config = merged_cfg
                        sup.cam_type = cam_type
                        sup.shared_port = shared_port
                        sup._shared_coordinator = self

            to_remove = [cid for cid in self.supervisors if cid not in active_ids]
            for cid in to_remove:
                removed_sups.append(self.supervisors.pop(cid))

        for sup in removed_sups:
            try:
                sup.stop("camera_removed")
            except Exception:
                pass

    def _run_loop(self):
        while self.running and not self._stop_event.is_set():
            try:
                self._sync_supervisors()
                with self.lock:
                    sups = list(self.supervisors.values())

                now = time.time()
                for sup in sups:
                    if not self.running or self._stop_event.is_set():
                        break
                    h_info = None
                    if self.health_monitor:
                        h_info = self.health_monitor.get_camera_health(sup.camera_id)
                    sup.check_health_and_supervise(h_info, now=now)

                self._stop_event.wait(1.5)
            except Exception:
                self._stop_event.wait(2.0)

    def get_status(self) -> dict:
        with self.lock:
            sup_objs = list(self.supervisors.values())
            aliases_copy = dict(self.aliases)

        sups = [s.to_dict() for s in sup_objs]
        services_map = {s["id"]: s for s in sups}
        for al, target_id in aliases_copy.items():
            if target_id in services_map and al not in services_map:
                services_map[al] = services_map[target_id]

        all_running = all(s["running"] for s in sups) and len(sups) > 0
        any_running = any(s["running"] for s in sups)
        any_failed = any(s["circuitBreakerTripped"] for s in sups)

        return {
            "services": services_map,
            "allRunning": all_running,
            "anyRunning": any_running,
            "anyFailed": any_failed,
            "totalCameras": len(sups),
        }

    def start_camera(self, cid: str) -> tuple[bool, str]:
        sup = self._resolve_sup(cid)
        if not sup:
            return False, f"Camera '{cid}' not found"
        return sup.start("manual_start")

    def stop_camera(self, cid: str) -> tuple[bool, str]:
        sup = self._resolve_sup(cid)
        if not sup:
            return False, f"Camera '{cid}' not found"
        return sup.stop("manual_stop")

    def restart_camera(self, cid: str) -> tuple[bool, str]:
        sup = self._resolve_sup(cid)
        if not sup:
            return False, f"Camera '{cid}' not found"
        return sup.restart("manual_restart")

    def reset_camera(self, cid: str) -> tuple[bool, str]:
        sup = self._resolve_sup(cid)
        if not sup:
            return False, f"Camera '{cid}' not found"
        return sup.reset_circuit_breaker()

    def start_all(self) -> dict:
        with self.lock:
            sups = list(self.supervisors.values())
        results = {}
        for s in sups:
            ok, msg = s.start("manual_start_all")
            results[s.camera_id] = {"success": ok, "message": msg}
            time.sleep(0.15 if s.shared_port else 0.35)
        return results

    def stop_all(self) -> dict:
        with self.lock:
            sups = list(self.supervisors.values())
            shared_ports = {s.port for s in sups if s.shared_port and s.port} | set(self._shared_processes.keys())
        results = {}
        for s in sups:
            if not s.shared_port:
                ok, msg = s.stop("manual_stop_all", force_kill_port=True)
                results[s.camera_id] = {"success": ok, "message": msg}
            else:
                with s.lock:
                    s._invalidate_op_locked()
                    s.process = None
                    s.pid = None
                    s._set_state(SupervisorState.STOPPED, "manual_stop_all")
                results[s.camera_id] = {"success": True, "message": f"Stopped camera '{s.camera_id}'"}
        for port in shared_ports:
            self.stop_shared_adapter(port, "manual_stop_all")
        return results

    def restart_all(self) -> dict:
        self.stop_all()
        time.sleep(0.8)
        return self.start_all()
