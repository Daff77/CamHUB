"""
CamHub Notification Center
Centralized alert consolidation, deduplication, cooldown throttling, and incident acknowledgment.
Monitors camera offline transitions, degraded FPS, frozen streams, supervisor restarts,
motion detections, and disk storage warnings.
Supports optional, non-blocking, credential-redacted Telegram bot notifications.
"""

import os
import sys
import copy
import time
import json
import uuid
import queue
import logging
import threading
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from core.credential_redaction import redact_text

logger = logging.getLogger("CamHub.Notifications")

# Base project directory
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTIFICATIONS_DIR = os.path.join(BASE_DIR, "notifications")

DEFAULT_COOLDOWNS = {
    "camera_offline": 300.0,    # 5 minutes
    "low_fps": 180.0,           # 3 minutes
    "stream_frozen": 180.0,     # 3 minutes
    "decoder_restart": 60.0,    # 1 minute
    "motion_detected": 120.0,   # 2 minutes
    "storage_warning": 1800.0   # 30 minutes
}

DEFAULT_CATEGORIES_CONFIG = {
    "camera_offline": {"enabled": True, "telegram": True, "minSeverity": "critical"},
    "stream_frozen": {"enabled": True, "telegram": True, "minSeverity": "critical"},
    "decoder_restart": {"enabled": True, "telegram": True, "minSeverity": "warning"},
    "low_fps": {"enabled": True, "telegram": False, "minSeverity": "warning"},
    "storage_warning": {"enabled": True, "telegram": True, "minSeverity": "warning"},
    "motion_detected": {"enabled": True, "telegram": False, "minSeverity": "info"}
}

DEFAULT_NOTIF_CONFIG = {
    "enabled": True,
    "maxStoredCount": 300,
    "retentionDays": 14,
    "cooldownsSeconds": DEFAULT_COOLDOWNS,
    "categories": DEFAULT_CATEGORIES_CONFIG,
    "telegram": {
        "enabled": False,
        "botToken": "",
        "chatId": "",
        "timeoutSeconds": 3.0,
        "maxRetries": 2
    }
}

SEVERITY_LEVELS = {
    "info": 1,
    "warning": 2,
    "critical": 3
}


def sanitize_text(text: str) -> str:
    """Strip passwords, RTSP credentials, and API tokens from notification messages."""
    return redact_text(text, cli_mask="***", query_mask="***")


def mask_token(token: str) -> str:
    """Mask token string showing only first 4 and last 3 characters."""
    if not token or len(token) < 10:
        return "***"
    return f"{token[:4]}...{token[-3:]}"


class NotificationCenter:
    """
    Fleet-wide Notification supervisor for CamHUB.
    Consolidates camera events, throttles spam via cooldown grouping,
    persists alerts, and dispatches external alerts safely.
    """

    def __init__(self, config_provider, base_dir: str = None):
        self.config_provider = config_provider
        self.base_dir = base_dir or BASE_DIR
        self.storage_dir = os.path.join(self.base_dir, "notifications")
        os.makedirs(self.storage_dir, exist_ok=True)
        self.storage_file = os.path.join(self.storage_dir, "notifications.json")

        self.lock = threading.RLock()
        self.notifications: List[Dict[str, Any]] = []
        self.cooldown_tracker: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._load_notifications()

        # Telegram async dispatch queue & worker
        self.telegram_queue = queue.Queue(maxsize=50)
        self.running = True
        self._accepting_telegram = True
        self._in_flight_telegram = False
        self.last_stop_undelivered = 0
        self._stop_event = threading.Event()
        self.telegram_thread = threading.Thread(
            target=self._telegram_worker,
            name="CamHub-TelegramDispatcher",
            daemon=True
        )
        self.telegram_thread.start()

    def get_config(self) -> Dict[str, Any]:
        """Deep-merge configured notification options with defaults."""
        full_cfg = self.config_provider() or {}
        user_cfg = full_cfg.get("notifications") if isinstance(full_cfg.get("notifications"), dict) else {}

        cfg = copy.deepcopy(DEFAULT_NOTIF_CONFIG)
        for k in ("enabled", "maxStoredCount", "retentionDays"):
            if k in user_cfg and user_cfg[k] is not None:
                cfg[k] = user_cfg[k]

        # Deep-merge cooldownsSeconds (supporting legacy 'cooldowns' key too)
        cd = dict(DEFAULT_COOLDOWNS)
        if isinstance(user_cfg.get("cooldowns"), dict):
            cd.update({k: v for k, v in user_cfg["cooldowns"].items() if v is not None})
        if isinstance(user_cfg.get("cooldownsSeconds"), dict):
            cd.update({k: v for k, v in user_cfg["cooldownsSeconds"].items() if v is not None})
        cfg["cooldownsSeconds"] = cd

        # Deep-merge per-category config (preserving defaults for unspecified keys)
        cats = copy.deepcopy(DEFAULT_CATEGORIES_CONFIG)
        user_cats = user_cfg.get("categories") if isinstance(user_cfg.get("categories"), dict) else {}
        for cat_name, cat_val in user_cats.items():
            if isinstance(cat_val, dict):
                base_cat = dict(cats.get(cat_name, {"enabled": True, "telegram": True, "minSeverity": "info"}))
                base_cat.update({k: v for k, v in cat_val.items() if v is not None})
                if "minSeverity" not in cat_val and "severity" in cat_val:
                    base_cat["minSeverity"] = cat_val["severity"]
                cats[cat_name] = base_cat
        cfg["categories"] = cats

        # Deep-merge telegram config
        tg = dict(DEFAULT_NOTIF_CONFIG["telegram"])
        if isinstance(user_cfg.get("telegram"), dict):
            tg.update({k: v for k, v in user_cfg["telegram"].items() if v is not None})
        cfg["telegram"] = tg

        return cfg

    def _prune_expired_locked(self, cfg: Optional[Dict[str, Any]] = None) -> bool:
        """Enforce retentionDays based on lastOccurred (falling back to timestamp). Lock must be held."""
        if cfg is None:
            cfg = self.get_config()
        try:
            retention_days = float(cfg.get("retentionDays", 14) or 14)
        except (ValueError, TypeError):
            retention_days = 14.0
        if retention_days <= 0:
            return False

        cutoff_ms = (time.time() - retention_days * 86400.0) * 1000.0
        before = len(self.notifications)
        self.notifications = [
            n for n in self.notifications
            if isinstance(n, dict) and float(n.get("lastOccurred") or n.get("timestamp") or 0) >= cutoff_ms
        ]
        max_stored = int(cfg.get("maxStoredCount", 300) or 300)
        if max_stored > 0 and len(self.notifications) > max_stored:
            self.notifications = self.notifications[:max_stored]
        return len(self.notifications) != before

    def _rebuild_cooldown_tracker_locked(self) -> None:
        """Rebuild cooldown state from surviving notifications after load/prune."""
        self.cooldown_tracker.clear()
        for n in self.notifications:
            if not isinstance(n, dict):
                continue
            cat = n.get("category")
            cid = n.get("cameraId")
            nid = n.get("id")
            if not (cat and cid and nid):
                continue
            last_ms = float(n.get("lastOccurred") or n.get("timestamp") or 0)
            last_sec = last_ms / 1000.0
            key = (cat, cid)
            existing = self.cooldown_tracker.get(key)
            if existing is None or last_sec > existing["last_sec"]:
                self.cooldown_tracker[key] = {
                    "notif_id": nid,
                    "last_sec": last_sec,
                    "count": int(n.get("count", 1) or 1),
                }

    def _load_notifications(self):
        """Load stored notifications from disk, enforce retentionDays, and restore cooldown state."""
        with self.lock:
            if os.path.exists(self.storage_file):
                try:
                    with open(self.storage_file, "r", encoding="utf-8") as f:
                        content = f.read().strip()
                    if content:
                        parsed = json.loads(content)
                        self.notifications = parsed if isinstance(parsed, list) else []
                    else:
                        self.notifications = []
                except Exception as e:
                    logger.error(f"[NOTIF] Error reading notifications index: {e}")
                    self.notifications = []
            else:
                self.notifications = []

            pruned = self._prune_expired_locked()
            self._rebuild_cooldown_tracker_locked()
            if pruned and os.path.exists(self.storage_file):
                self._save_notifications()

    def _save_notifications(self):
        """True atomic persistence: write temp + fsync + os.replace without truncating old file on failure."""
        with self.lock:
            tmp_file = f"{self.storage_file}.tmp.{os.getpid()}.{threading.get_ident()}"
            try:
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(self.notifications, f, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                last_err = None
                for _ in range(5):
                    try:
                        os.replace(tmp_file, self.storage_file)
                        last_err = None
                        break
                    except OSError as e:
                        last_err = e
                        time.sleep(0.03)
                if last_err is not None:
                    raise last_err
            except Exception as e:
                logger.error(f"[NOTIF] Error saving notifications atomically: {e}")
            finally:
                if os.path.exists(tmp_file):
                    try:
                        os.remove(tmp_file)
                    except OSError:
                        pass

    def notify(
        self,
        category: str,
        camera_id: str,
        camera_name: str,
        severity: str,
        title: str,
        message: str,
        action_url: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Record a new notification or group/increment occurrence if within cooldown period.
        Returns the notification dict (or None if category is disabled).
        """
        cfg = self.get_config()
        if not cfg.get("enabled", True):
            return None

        cat_cfg = cfg.get("categories", {}).get(category, {})
        if not cat_cfg.get("enabled", True):
            return None

        min_sev = cat_cfg.get("minSeverity", "info")
        if SEVERITY_LEVELS.get(severity, 1) < SEVERITY_LEVELS.get(min_sev, 1):
            return None

        clean_title = sanitize_text(title)
        clean_msg = sanitize_text(message)
        now_sec = time.time()
        now_ts = int(now_sec * 1000)

        cooldowns = cfg.get("cooldownsSeconds", DEFAULT_COOLDOWNS)
        cd_limit = float(cooldowns.get(category, DEFAULT_COOLDOWNS.get(category, 120.0)))
        key = (category, camera_id)

        with self.lock:
            self._prune_expired_locked(cfg)
            tracker = self.cooldown_tracker.get(key)
            if tracker and (now_sec - tracker["last_sec"]) < cd_limit:
                notif_id = tracker["notif_id"]
                existing = next((n for n in self.notifications if n.get("id") == notif_id), None)
                if existing:
                    existing["count"] = existing.get("count", 1) + 1
                    existing["lastOccurred"] = now_ts
                    existing["message"] = clean_msg
                    existing["acknowledged"] = False
                    tracker["last_sec"] = now_sec
                    tracker["count"] += 1
                    self._save_notifications()
                    return dict(existing)

            notif_id = f"notif_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
            notif_record = {
                "id": notif_id,
                "timestamp": now_ts,
                "isoTime": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "category": category,
                "severity": severity,
                "cameraId": camera_id,
                "cameraName": camera_name,
                "title": clean_title,
                "message": clean_msg,
                "actionUrl": action_url,
                "acknowledged": False,
                "acknowledgedAt": None,
                "count": 1,
                "lastOccurred": now_ts
            }

            self.notifications.insert(0, notif_record)
            max_stored = int(cfg.get("maxStoredCount", 300) or 300)
            if len(self.notifications) > max_stored:
                self.notifications = self.notifications[:max_stored]

            self.cooldown_tracker[key] = {
                "notif_id": notif_id,
                "last_sec": now_sec,
                "count": 1
            }
            self._save_notifications()

        tg_cfg = cfg.get("telegram", {})
        if tg_cfg.get("enabled", False) and cat_cfg.get("telegram", True):
            self._dispatch_telegram(notif_record, tg_cfg)

        return dict(notif_record)

    def _dispatch_telegram(self, notif: Dict[str, Any], tg_cfg: Dict[str, Any]):
        """Safely enqueue plain-text notification to Telegram dispatch queue."""
        if not self._accepting_telegram or not self.running:
            return
        bot_token = str(tg_cfg.get("botToken", "")).strip()
        chat_id = str(tg_cfg.get("chatId", "")).strip()

        if not bot_token or not chat_id:
            return

        icon_map = {
            "critical": "🚨",
            "warning": "⚠️",
            "info": "ℹ️"
        }
        icon = icon_map.get(notif["severity"], "🔔")

        # Send plain text (no parse_mode) so special chars like '_', '*', '[' never cause HTTP 400
        msg_lines = [
            f"{icon} CamHUB Alert: {notif['title']}",
            f"Severity: {notif['severity'].upper()}",
            f"Camera: {notif['cameraName']} ({notif['cameraId']})",
            f"Time: {notif['isoTime']}",
            f"Detail: {notif['message']}"
        ]
        if notif.get("count", 1) > 1:
            msg_lines.append(f"Repeats: {notif['count']} times")

        text = "\n".join(msg_lines)
        try:
            self.telegram_queue.put_nowait({
                "botToken": bot_token,
                "chatId": chat_id,
                "text": text,
                "notificationId": notif["id"],
                "timeout": tg_cfg.get("timeoutSeconds", 3.0),
                "retries": tg_cfg.get("maxRetries", 2)
            })
        except queue.Full:
            logger.warning("[NOTIF] Telegram dispatch queue full, dropped alert.")

    def _deliver_telegram_task(self, task: Dict[str, Any]):
        bot_token = task["botToken"]
        chat_id = task["chatId"]
        text = task["text"]
        timeout = float(task.get("timeout", 3.0) or 3.0)
        max_retries = int(task.get("retries", 2) or 0)

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = json.dumps({
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True
        }).encode("utf-8")

        req = Request(url, data=payload, headers={
            "Content-Type": "application/json",
            "User-Agent": "CamHUB-Notifier/1.0"
        })

        for attempt in range(max_retries + 1):
            try:
                with urlopen(req, timeout=timeout) as resp:
                    if resp.status == 200:
                        print(f"[NOTIF] Telegram accepted alert {task['notificationId']}.", flush=True)
                        return
            except (HTTPError, URLError, Exception) as e:
                if attempt < max_retries and not self._stop_event.is_set():
                    self._stop_event.wait(1.5 * (attempt + 1))
                else:
                    logger.warning(f"[NOTIF] Failed to send Telegram alert after {attempt + 1} attempts: {type(e).__name__}")
                    return

    def _telegram_worker(self):
        """Asynchronous worker for executing Telegram webhook delivery."""
        while True:
            try:
                task = self.telegram_queue.get(timeout=0.3)
            except queue.Empty:
                if not self.running:
                    break
                continue

            if task is None:
                # Drain sentinel: exit worker once reached
                break

            try:
                self._in_flight_telegram = True
                self._deliver_telegram_task(task)
            finally:
                self._in_flight_telegram = False
                try:
                    self.telegram_queue.task_done()
                except ValueError:
                    pass

    def list_notifications(
        self,
        severity: Optional[str] = None,
        camera_id: Optional[str] = None,
        category: Optional[str] = None,
        unacknowledged_only: bool = False,
        limit: int = 100,
        since_ms: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Filter and retrieve stored notifications."""
        with self.lock:
            items = [dict(i) for i in self.notifications]

        if severity:
            items = [i for i in items if i.get("severity") == severity]
        if camera_id:
            items = [i for i in items if i.get("cameraId") == camera_id]
        if category:
            items = [i for i in items if i.get("category") == category]
        if unacknowledged_only:
            items = [i for i in items if not i.get("acknowledged", False)]
        if since_ms:
            items = [i for i in items if i.get("timestamp", 0) >= since_ms]

        return items[:limit]

    def acknowledge(self, notification_id: Optional[str] = None, all_unread: bool = False) -> int:
        """Acknowledge one or all unread notifications."""
        now_ts = int(time.time() * 1000)
        ack_count = 0
        with self.lock:
            for n in self.notifications:
                if all_unread or (notification_id and n.get("id") == notification_id):
                    if not n.get("acknowledged", False):
                        n["acknowledged"] = True
                        n["acknowledgedAt"] = now_ts
                        ack_count += 1
            if ack_count > 0:
                self._save_notifications()
        return ack_count

    def clear(self, notification_id: Optional[str] = None, all_notifications: bool = False) -> int:
        """Delete one or all notifications from memory and disk."""
        deleted = 0
        with self.lock:
            if all_notifications:
                deleted = len(self.notifications)
                self.notifications.clear()
                self.cooldown_tracker.clear()
            elif notification_id:
                initial = len(self.notifications)
                self.notifications = [n for n in self.notifications if n.get("id") != notification_id]
                deleted = initial - len(self.notifications)
                if deleted > 0:
                    self._rebuild_cooldown_tracker_locked()

            if deleted > 0:
                self._save_notifications()
        return deleted

    def get_stats(self) -> Dict[str, Any]:
        """Return notification summary metrics."""
        with self.lock:
            items = list(self.notifications)

        unread = sum(1 for n in items if not n.get("acknowledged", False))
        by_sev = {"critical": 0, "warning": 0, "info": 0}
        by_cat = {}

        for n in items:
            s = n.get("severity", "info")
            if s in by_sev:
                by_sev[s] += 1
            c = n.get("category", "unknown")
            by_cat[c] = by_cat.get(c, 0) + 1

        cfg = self.get_config()
        tg_cfg = cfg.get("telegram", {})
        bot_tok = tg_cfg.get("botToken", "")

        return {
            "totalCount": len(items),
            "unreadCount": unread,
            "bySeverity": by_sev,
            "byCategory": by_cat,
            "telegramConfigured": bool(bot_tok and tg_cfg.get("chatId")),
            "telegramEnabled": tg_cfg.get("enabled", False),
            "botTokenMasked": mask_token(bot_tok) if bot_tok else ""
        }

    def simulate_event(
        self,
        category: str = "camera_offline",
        camera_id: str = "sim-1",
        camera_name: str = "Simulated Camera",
        severity: str = "warning",
        title: Optional[str] = None,
        message: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Generate a simulated notification for end-to-end testing."""
        default_titles = {
            "camera_offline": f"Camera '{camera_name}' is offline",
            "low_fps": f"Low frame rate on '{camera_name}'",
            "stream_frozen": f"Stream frozen on '{camera_name}'",
            "decoder_restart": f"Decoder restarted for '{camera_name}'",
            "motion_detected": f"Motion detected on '{camera_name}'",
            "storage_warning": "Storage threshold exceeded (83.9%)"
        }
        default_msgs = {
            "camera_offline": "Port closed. Decoder process is not responding.",
            "low_fps": "Stream FPS dropped to 0.4 FPS (target 15.0 FPS).",
            "stream_frozen": "Frame hash identical for > 8.0s. Feed frozen.",
            "decoder_restart": "Supervisor auto-recovery triggered restart (attempt 1/5).",
            "motion_detected": "Sustained activity confirmed (score: 42.5%, objects: 1 person).",
            "storage_warning": "Host disk usage at 83.9% (76.4 GB free). Warning threshold 80%."
        }

        t = title or default_titles.get(category, f"Simulated {category}")
        m = message or default_msgs.get(category, "Simulated test event for validation.")
        action_url = f"#cam-{camera_id}" if category != "storage_warning" else "#playback"

        cat_min = self.get_config().get("categories", {}).get(category, {}).get("minSeverity", "info")
        if SEVERITY_LEVELS.get(severity, 1) < SEVERITY_LEVELS.get(cat_min, 1):
            severity = cat_min

        return self.notify(
            category=category,
            camera_id=camera_id,
            camera_name=camera_name,
            severity=severity,
            title=t,
            message=m,
            action_url=action_url
        )

    def test_telegram_connection(self, bot_token: str, chat_id: str) -> Tuple[bool, str]:
        """Safely test Telegram bot credentials as plain text without leaking token in logs."""
        clean_token = str(bot_token or "").strip()
        clean_chat = str(chat_id or "").strip()

        if not clean_token or not clean_chat:
            return False, "Bot token and Chat ID are both required"

        url = f"https://api.telegram.org/bot{clean_token}/sendMessage"
        payload = json.dumps({
            "chat_id": clean_chat,
            "text": "🔔 CamHUB Notification Test\nYour Telegram bot is successfully connected to CamHUB!"
        }).encode("utf-8")

        req = Request(url, data=payload, headers={
            "Content-Type": "application/json",
            "User-Agent": "CamHUB-Notifier/1.0"
        })

        try:
            with urlopen(req, timeout=4.0) as resp:
                if resp.status == 200:
                    return True, "Telegram test message sent successfully!"
                return False, f"Telegram returned HTTP {resp.status}"
        except HTTPError as he:
            try:
                err_data = json.loads(he.read().decode())
                return False, f"Telegram error: {err_data.get('description', he.reason)}"
            except Exception:
                return False, f"Telegram HTTP error: {he.code} {he.reason}"
        except Exception as e:
            return False, f"Connection failed: {sanitize_text(str(e))}"

    def _count_pending_telegram(self) -> int:
        pending = 0
        try:
            with self.telegram_queue.mutex:
                pending = sum(1 for item in self.telegram_queue.queue if item is not None)
        except Exception:
            pending = self.telegram_queue.qsize()
        if self._in_flight_telegram:
            pending += 1
        return pending

    def stop(self, drain_timeout: float = 3.0) -> Dict[str, Any]:
        """Close Telegram intake, drain pending deliveries up to a finite budget, and persist."""
        self._accepting_telegram = False
        self._stop_event.set()
        self.running = False
        try:
            self.telegram_queue.put_nowait(None)
        except queue.Full:
            pass
        t = self.telegram_thread
        if t and t is not threading.current_thread() and t.is_alive():
            t.join(timeout=max(0.2, float(drain_timeout)))
        undelivered = self._count_pending_telegram()
        self.last_stop_undelivered = undelivered
        if undelivered > 0:
            logger.warning(
                f"[NOTIF] Telegram drain deadline reached with {undelivered} pending delivery(s) remaining."
            )
        self._save_notifications()
        return {"drained": undelivered == 0, "pending": undelivered}
