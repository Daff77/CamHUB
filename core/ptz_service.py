"""
CamHub PTZ (Pan-Tilt-Zoom) Service & Controller
Provides multi-protocol PTZ management conforming to ONVIF Profile S/T PTZ specifications
(with WS-Security UsernameToken digest & HTTP Digest auth support) and native V380 REST protocols.
"""

import os
import sys
import copy
import json
import time
import base64
import hashlib
import socket
import logging
import threading
from typing import Optional
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_escape
from urllib.request import (
    Request,
    urlopen,
    HTTPPasswordMgrWithDefaultRealm,
    HTTPDigestAuthHandler,
    build_opener,
)
from urllib.parse import urlsplit
from xml.etree import ElementTree
from urllib.error import URLError, HTTPError

try:
    from core.camera_config import resolve_camera
except ImportError:
    from .camera_config import resolve_camera

logger = logging.getLogger("camhub.ptz")

MAX_PRESETS = 10

# Default presets structure
DEFAULT_PRESETS = {
    "v380-1": [
        {"id": 1, "name": "Preset 1 · Center / Home", "configured": True, "token": "Preset_1", "pan": 0.0, "tilt": 0.0, "zoom": 1.0},
        {"id": 2, "name": "Preset 2 · Pintu Masuk", "configured": True, "token": "Preset_2", "pan": -0.6, "tilt": 0.1, "zoom": 1.0},
        {"id": 3, "name": "Preset 3 · Lorong Utama", "configured": True, "token": "Preset_3", "pan": 0.5, "tilt": -0.2, "zoom": 1.2},
        {"id": 4, "name": "Preset 4 · Meja Kerja", "configured": False, "token": "Preset_4", "pan": 0.0, "tilt": -0.5, "zoom": 1.0},
        {"id": 5, "name": "Preset 5 · Area Parkir", "configured": False, "token": "Preset_5", "pan": 0.8, "tilt": 0.3, "zoom": 1.5}
    ],
    "okam_1": [
        {"id": 1, "name": "Preset 1 · Area Depan", "configured": True, "token": "Preset_1", "pan": 0.0, "tilt": 0.0, "zoom": 1.0},
        {"id": 2, "name": "Preset 2 · Pagar Luar", "configured": True, "token": "Preset_2", "pan": -0.5, "tilt": 0.0, "zoom": 1.2},
        {"id": 3, "name": "Preset 3 · Halaman", "configured": False, "token": "Preset_3", "pan": 0.5, "tilt": -0.1, "zoom": 1.0},
        {"id": 4, "name": "Preset 4 · Gerbang", "configured": False, "token": "Preset_4", "pan": -0.8, "tilt": 0.2, "zoom": 1.4},
        {"id": 5, "name": "Preset 5 · Sudut Jalan", "configured": False, "token": "Preset_5", "pan": 0.9, "tilt": 0.1, "zoom": 1.6}
    ],
    "okam_2": [
        {"id": 1, "name": "Preset 1 · Area Teras", "configured": True, "token": "Preset_1", "pan": 0.0, "tilt": 0.0, "zoom": 1.0},
        {"id": 2, "name": "Preset 2 · Pintu Utama", "configured": True, "token": "Preset_2", "pan": -0.5, "tilt": 0.0, "zoom": 1.2},
        {"id": 3, "name": "Preset 3 · Halaman", "configured": False, "token": "Preset_3", "pan": 0.5, "tilt": -0.1, "zoom": 1.0},
        {"id": 4, "name": "Preset 4 · Gerbang", "configured": False, "token": "Preset_4", "pan": -0.8, "tilt": 0.2, "zoom": 1.4},
        {"id": 5, "name": "Preset 5 · Parkir", "configured": False, "token": "Preset_5", "pan": 0.9, "tilt": 0.1, "zoom": 1.6}
    ]
}

VALID_DIRECTIONS = {
    "up", "down", "left", "right",
    "upleft", "upright", "downleft", "downright",
    "stop"
}

VALID_AUX_COMMANDS = {
    "light_on", "light_off", "light_auto",
    "image_color", "image_bw", "image_auto", "image_flip"
}


def _default_preset_slots():
    return [
        {"id": i, "name": f"Preset {i}", "configured": False, "token": f"Preset_{i}"}
        for i in range(1, 6)
    ]


class CamHubPTZService:
    def __init__(self, config_loader=None, presets_file=None):
        self.config_loader = config_loader
        self.lock = threading.Lock()
        self._cam_locks = {}  # {canonical_id: threading.Lock}
        self.stop_timers = {}  # {canonical_id: threading.Timer}
        self._op_generations = {}  # {canonical_id: int}

        if presets_file:
            self.presets_file = presets_file
        else:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            self.presets_file = os.path.join(base_dir, "config", "ptz_presets.json")

        self.presets = self._load_presets()

        # Real-time PTZ runtime state keyed by canonical camera ID
        self.motion_state = {}
        self.stats = {
            "total_commands": 0,
            "last_command_time": 0,
            "last_error": None
        }

    def _get_cam_lock(self, canonical_id: str) -> threading.Lock:
        with self.lock:
            lk = self._cam_locks.get(canonical_id)
            if lk is None:
                lk = threading.Lock()
                self._cam_locks[canonical_id] = lk
            return lk

    def _load_presets(self):
        """Loads PTZ presets from disk or returns default configuration, canonicalizing alias keys."""
        if os.path.exists(self.presets_file):
            try:
                with open(self.presets_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        return self._canonicalize_preset_map(data)
            except Exception as e:
                logger.warning(f"Failed to load presets file: {e}")
        return copy.deepcopy(DEFAULT_PRESETS)

    def _canonicalize_preset_map(self, data: dict) -> dict:
        if not self.config_loader:
            return data
        cfg = self.config_loader() or {}
        cams = cfg.get("cameras", [])
        if not cams:
            return data

        alias_entries: dict = {}
        canonical_entries: dict = {}
        for key, val in data.items():
            if not isinstance(val, list):
                continue
            cam = resolve_camera(cams, key)
            cid = cam.get("id", key) if cam else key
            if key == cid:
                canonical_entries[cid] = val
            else:
                alias_entries.setdefault(cid, []).append(val)

        out = {}
        all_cids = set(alias_entries.keys()) | set(canonical_entries.keys())
        for cid in all_cids:
            merged_by_id = {}
            for slot_list in alias_entries.get(cid, []):
                for slot in slot_list:
                    if isinstance(slot, dict) and slot.get("id") is not None:
                        merged_by_id[int(slot["id"])] = copy.deepcopy(slot)
            for slot in canonical_entries.get(cid, []):
                if isinstance(slot, dict) and slot.get("id") is not None:
                    merged_by_id[int(slot["id"])] = copy.deepcopy(slot)
            out[cid] = [merged_by_id[sid] for sid in sorted(merged_by_id.keys())]
        return out

    def _save_presets(self):
        """Saves current PTZ presets to disk atomically using unique temp file."""
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.presets_file)), exist_ok=True)
            tmp_path = f"{self.presets_file}.tmp.{os.getpid()}.{threading.get_ident()}"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self.presets, f, indent=2, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.presets_file)
            return True
        except Exception as e:
            logger.error(f"Failed to save presets: {e}")
            return False

    def _get_camera_config(self, camera_id):
        """Finds camera entry from server config honoring exact id over aliases."""
        if not self.config_loader:
            return None
        cfg = self.config_loader() or {}
        return resolve_camera(cfg.get("cameras", []), camera_id)

    def _canonical_camera_id(self, camera_id, cam=None) -> str:
        if cam is None:
            cam = self._get_camera_config(camera_id)
        if cam and cam.get("id"):
            return cam["id"]
        return camera_id

    def _is_ptz_capable(self, cam: dict, canonical_id: str) -> bool:
        if not cam:
            return "v380" in str(canonical_id)
        if "ptzSupported" in cam and cam["ptzSupported"] is not None:
            return bool(cam["ptzSupported"])
        cam_type = str(cam.get("type", "unknown")).lower()
        if cam.get("onvifHost"):
            return True
        if cam_type == "okam":
            return False
        return cam_type == "v380" or "v380" in str(canonical_id)

    def _is_port_listening(self, port):
        """Quick check if a TCP port is open locally."""
        if not port:
            return False
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                return s.connect_ex(("127.0.0.1", int(port))) == 0
        except Exception:
            return False

    def _probe_tcp(self, host: str, port: int) -> bool:
        if not host or not port:
            return False
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.35)
                return s.connect_ex((str(host), int(port))) == 0
        except Exception:
            return False

    def _is_transport_available(self, cam: dict) -> bool:
        """Check if PTZ transport is available (direct ONVIF host or local decoder port)."""
        if cam.get("onvifHost"):
            return True
        port = cam.get("port")
        return bool(port and self._is_port_listening(port))

    def _send_http_command(self, port, path, timeout=1.5):
        """Dispatches an HTTP POST command to the local camera decoder service."""
        url = f"http://127.0.0.1:{port}{path}"
        try:
            req = Request(url, data=b"", method="POST")
            req.add_header("User-Agent", "CamHub-PTZ/2.0")
            req.add_header("Content-Length", "0")
            with urlopen(req, timeout=timeout) as resp:
                return resp.status in (200, 204), f"HTTP {resp.status}"
        except HTTPError as e:
            return False, f"HTTP Error {e.code}: {e.reason}"
        except URLError as e:
            return False, f"Connection Error: {e.reason}"
        except Exception as e:
            return False, str(e)

    @staticmethod
    def _build_ws_security_header(username: str, password: str) -> str:
        nonce_bytes = os.urandom(16)
        nonce_b64 = base64.b64encode(nonce_bytes).decode("ascii")
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        digest_raw = hashlib.sha1(nonce_bytes + created.encode("utf-8") + password.encode("utf-8")).digest()
        digest_b64 = base64.b64encode(digest_raw).decode("ascii")
        safe_user = xml_escape(str(username))
        return f"""<s:Header>
    <wsse:Security s:mustUnderstand="1"
                   xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
                   xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">
      <wsse:UsernameToken>
        <wsse:Username>{safe_user}</wsse:Username>
        <wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest_b64}</wsse:Password>
        <wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{nonce_b64}</wsse:Nonce>
        <wsu:Created>{created}</wsu:Created>
      </wsse:UsernameToken>
    </wsse:Security>
  </s:Header>"""

    @staticmethod
    def _check_soap_fault(resp_bytes: bytes) -> Optional[str]:
        if not resp_bytes:
            return None
        stripped = resp_bytes.lstrip()
        if not stripped.startswith(b"<"):
            return None
        try:
            root = ElementTree.fromstring(resp_bytes)
        except ElementTree.ParseError:
            return None
        fault = (
            root.find(".//{http://www.w3.org/2003/05/soap-envelope}Fault")
            or root.find(".//{http://schemas.xmlsoap.org/soap/envelope/}Fault")
        )
        if fault is not None:
            reason_el = (
                fault.find(".//{http://www.w3.org/2003/05/soap-envelope}Text")
                or fault.find(".//faultstring")
            )
            detail = reason_el.text.strip() if reason_el is not None and reason_el.text else ""
            return f"ONVIF camera returned a SOAP fault{': ' + detail if detail else ''}"
        return None

    @staticmethod
    def _build_soap_envelope(body_xml: str, ws_header: str = "") -> bytes:
        return f"""<?xml version="1.0" encoding="utf-8"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
            xmlns:tt="http://www.onvif.org/ver10/schema"
            xmlns:tptz="http://www.onvif.org/ver10/ptz/wsdl">
  {ws_header}
  <s:Body>
    {body_xml}
  </s:Body>
</s:Envelope>""".encode("utf-8")

    @staticmethod
    def _extract_preset_token(resp_text: str) -> Optional[str]:
        if not resp_text or "<" not in resp_text:
            return None
        try:
            root = ElementTree.fromstring(resp_text.encode("utf-8", errors="ignore"))
        except ElementTree.ParseError:
            return None
        for el in root.iter():
            tag = el.tag.split("}", 1)[-1] if "}" in el.tag else el.tag
            if tag == "PresetToken" and el.text and el.text.strip():
                return el.text.strip()
        return None

    def _send_onvif_soap(self, port, action, body_xml, timeout=2.0, *, camera=None):
        """Dispatches an ONVIF SOAP 1.2 command with optional WS-Security / HTTP Digest auth."""
        url = f"http://127.0.0.1:{port}/onvif/ptz_service"
        username = ""
        password = ""
        if camera and camera.get("onvifHost"):
            host = camera["onvifHost"]
            path = camera.get("onvifPtzPath") or "/onvif/ptz_services"
            try:
                device_port = int(camera.get("onvifPort") or 80)
                target = urlsplit(f"http://{host}:{device_port}{path}")
                if target.hostname != host or target.port != device_port or not path.startswith("/") or target.query or target.fragment:
                    return False, "Invalid ONVIF PTZ address"
            except (ValueError, TypeError):
                return False, "Invalid ONVIF PTZ address"
            url = target.geturl()
            profile = xml_escape(str(camera.get("onvifProfileToken") or "PROFILE_000"))
            body_xml = body_xml.replace(
                "<tptz:ProfileToken>Profile_1</tptz:ProfileToken>",
                f"<tptz:ProfileToken>{profile}</tptz:ProfileToken>",
            )
            action = f"http://www.onvif.org/ver20/ptz/wsdl/{action}"
            username = str(camera.get("onvifUsername") or "").strip()
            password = str(camera.get("onvifPassword") or "")

        ws_header = self._build_ws_security_header(username, password) if username and password else ""
        envelope = self._build_soap_envelope(body_xml, ws_header=ws_header)

        headers = {
            "Content-Type": f'application/soap+xml; charset=utf-8; action="{action}"',
            "User-Agent": "CamHub-ONVIF-PTZ/2.0",
            "Content-Length": str(len(envelope)),
        }

        try:
            req = Request(url, data=envelope, headers=headers, method="POST")
            with urlopen(req, timeout=timeout) as resp:
                resp_bytes = resp.read()
                fault_msg = self._check_soap_fault(resp_bytes)
                if fault_msg:
                    return False, fault_msg
                return resp.status in (200, 204), resp_bytes.decode("utf-8", errors="ignore")
        except HTTPError as e:
            if e.code == 401 and username and password:
                www_auth = (e.headers.get("WWW-Authenticate") or "") if e.headers else ""
                if "digest" in www_auth.lower():
                    try:
                        # Rebuild SOAP envelope without WS-Security so only HTTP Digest is sent
                        digest_envelope = self._build_soap_envelope(body_xml, ws_header="")
                        digest_headers = dict(headers)
                        digest_headers["Content-Length"] = str(len(digest_envelope))
                        mgr = HTTPPasswordMgrWithDefaultRealm()
                        mgr.add_password(None, url, username, password)
                        opener = build_opener(HTTPDigestAuthHandler(mgr))
                        req2 = Request(url, data=digest_envelope, headers=digest_headers, method="POST")
                        with opener.open(req2, timeout=timeout) as resp2:
                            resp_bytes = resp2.read()
                            fault_msg = self._check_soap_fault(resp_bytes)
                            if fault_msg:
                                return False, fault_msg
                            return resp2.status in (200, 204), resp_bytes.decode("utf-8", errors="ignore")
                    except HTTPError as e2:
                        return False, f"ONVIF HTTP Error {e2.code}: {e2.reason}"
                    except Exception as e2:
                        return False, str(e2)
            err_body = b""
            try:
                err_body = e.read()
            except Exception:
                pass
            fault_msg = self._check_soap_fault(err_body)
            if fault_msg:
                return False, fault_msg
            return False, f"HTTP Error {e.code}: {e.reason}"
        except Exception as e:
            return False, str(e)

    def _send_camera_onvif(self, camera, action, body):
        port = camera.get("port")
        if camera.get("onvifHost"):
            return self._send_onvif_soap(port, action, body, camera=camera)
        return self._send_onvif_soap(port, action, body)

    def move(self, camera_id, direction, speed=0.5, duration_ms=None, mode="continuous"):
        """
        Executes a directional PTZ movement command without holding the global service lock across I/O.
        Supports 8 directions: up, down, left, right, upleft, upright, downleft, downright, and stop.
        """
        direction = (direction or "").strip().lower()
        if direction not in VALID_DIRECTIONS:
            return False, f"Invalid direction '{direction}'. Must be one of: {sorted(list(VALID_DIRECTIONS))}"

        if direction == "stop":
            return self.stop(camera_id)

        cam = self._get_camera_config(camera_id)
        if not cam:
            return False, f"Camera '{camera_id}' not found in configuration"

        canonical_id = self._canonical_camera_id(camera_id, cam)
        if not self._is_ptz_capable(cam, canonical_id):
            return False, f"Camera '{canonical_id}' does not support motorized PTZ"

        port = cam.get("port")
        if not self._is_transport_available(cam):
            return False, f"Camera '{canonical_id}' decoder is offline (port {port} not listening)"

        # Normalize speed in [0.1, 1.0]
        try:
            spd = float(speed)
            spd = max(0.1, min(1.0, spd))
        except (ValueError, TypeError):
            spd = 0.5

        dx, dy = 0.0, 0.0
        if "left" in direction:
            dx -= spd
        if "right" in direction:
            dx += spd
        if "up" in direction:
            dy += spd
        if "down" in direction:
            dy -= spd

        cam_lock = self._get_cam_lock(canonical_id)
        with cam_lock:
            with self.lock:
                old_timer = self.stop_timers.pop(canonical_id, None)
                if old_timer:
                    try:
                        old_timer.cancel()
                    except Exception:
                        pass
                op_gen = self._op_generations.get(canonical_id, 0) + 1
                self._op_generations[canonical_id] = op_gen
                self.stats["total_commands"] += 1
                self.stats["last_command_time"] = time.time()

            success = False
            msg = ""

            if direction in ("up", "down", "left", "right") and not cam.get("onvifHost"):
                ok, msg = self._send_http_command(port, f"/api/ptz/{direction}")
                success = ok
            else:
                onvif_body = f"""<tptz:ContinuousMove>
      <tptz:ProfileToken>Profile_1</tptz:ProfileToken>
      <tptz:Velocity>
        <tt:PanTilt x="{dx:.2f}" y="{dy:.2f}" space="http://www.onvif.org/ver10/tptz/PanTiltSpaces/VelocityGenericSpace"/>
      </tptz:Velocity>
      <tptz:Timeout>PT10S</tptz:Timeout>
    </tptz:ContinuousMove>"""
                ok, resp = self._send_camera_onvif(cam, "ContinuousMove", onvif_body)
                if ok:
                    success = True
                    msg = "ONVIF ContinuousMove executed"
                elif cam.get("onvifHost"):
                    msg = resp
                else:
                    primary_dir = "up" if "up" in direction else ("down" if "down" in direction else ("left" if "left" in direction else "right"))
                    ok, msg = self._send_http_command(port, f"/api/ptz/{primary_dir}")
                    success = ok

            with self.lock:
                if success and self._op_generations.get(canonical_id) == op_gen:
                    self.motion_state[canonical_id] = {
                        "is_moving": True,
                        "direction": direction,
                        "speed": spd,
                        "start_time": time.time()
                    }
                    timeout_sec = None
                    if duration_ms is not None:
                        try:
                            ms = int(duration_ms)
                            timeout_sec = max(0.1, min(5.0, ms / 1000.0))
                        except (ValueError, TypeError):
                            pass
                    elif mode == "step":
                        timeout_sec = 0.4

                    if timeout_sec:
                        timer = threading.Timer(timeout_sec, self._auto_stop_callback, args=[canonical_id, op_gen])
                        timer.daemon = True
                        self.stop_timers[canonical_id] = timer
                        timer.start()
                elif not success:
                    self.stats["last_error"] = msg

            return success, msg

    def _auto_stop_callback(self, camera_id, expected_gen=None):
        """Callback invoked by threading.Timer to halt motion in step mode."""
        try:
            self.stop(camera_id, expected_op_gen=expected_gen)
        except Exception as e:
            logger.error(f"Error in auto-stop for {camera_id}: {e}")

    def stop(self, camera_id, expected_op_gen: Optional[int] = None):
        """Halts all active PTZ pan, tilt, and zoom motors."""
        cam = self._get_camera_config(camera_id)
        if not cam:
            return False, f"Camera '{camera_id}' not found"

        canonical_id = self._canonical_camera_id(camera_id, cam)
        port = cam.get("port")
        cam_lock = self._get_cam_lock(canonical_id)

        if expected_op_gen is not None:
            with cam_lock:
                with self.lock:
                    if self._op_generations.get(canonical_id) != expected_op_gen:
                        return False, "Stale auto-stop superseded by newer PTZ operation"
                    old_timer = self.stop_timers.pop(canonical_id, None)
                    if old_timer:
                        try:
                            old_timer.cancel()
                        except Exception:
                            pass
                    self._op_generations[canonical_id] = self._op_generations.get(canonical_id, 0) + 1
                    self.motion_state[canonical_id] = {
                        "is_moving": False,
                        "direction": None,
                        "speed": 0.0,
                        "stop_time": time.time()
                    }
                    self.stats["total_commands"] += 1
                    self.stats["last_command_time"] = time.time()
                if cam.get("onvifHost") or (port and self._is_port_listening(port)):
                    ok, msg = (False, "") if cam.get("onvifHost") else self._send_http_command(port, "/api/ptz/stop")
                    if not ok:
                        onvif_stop = """<tptz:Stop>
      <tptz:ProfileToken>Profile_1</tptz:ProfileToken>
      <tptz:PanTilt>true</tptz:PanTilt>
      <tptz:Zoom>true</tptz:Zoom>
    </tptz:Stop>"""
                        ok, msg = self._send_camera_onvif(cam, "Stop", onvif_stop)
                    return ok, msg
            return True, "PTZ motion state cleared"

        with self.lock:
            old_timer = self.stop_timers.pop(canonical_id, None)
            if old_timer:
                try:
                    old_timer.cancel()
                except Exception:
                    pass
            self._op_generations[canonical_id] = self._op_generations.get(canonical_id, 0) + 1
            self.motion_state[canonical_id] = {
                "is_moving": False,
                "direction": None,
                "speed": 0.0,
                "stop_time": time.time()
            }
            self.stats["total_commands"] += 1
            self.stats["last_command_time"] = time.time()

        with cam_lock:
            if cam.get("onvifHost") or (port and self._is_port_listening(port)):
                ok, msg = (False, "") if cam.get("onvifHost") else self._send_http_command(port, "/api/ptz/stop")
                if not ok:
                    onvif_stop = """<tptz:Stop>
      <tptz:ProfileToken>Profile_1</tptz:ProfileToken>
      <tptz:PanTilt>true</tptz:PanTilt>
      <tptz:Zoom>true</tptz:Zoom>
    </tptz:Stop>"""
                    ok, msg = self._send_camera_onvif(cam, "Stop", onvif_stop)
                return ok, msg

        return True, "PTZ motion state cleared"

    def zoom(self, camera_id, action, speed=0.5):
        """Controls optical or digital zoom in/out."""
        action = (action or "").strip().lower()
        if action not in ("in", "out", "reset"):
            return False, f"Invalid zoom action '{action}'. Must be 'in', 'out', or 'reset'."

        cam = self._get_camera_config(camera_id)
        if not cam:
            return False, f"Camera '{camera_id}' not found"

        canonical_id = self._canonical_camera_id(camera_id, cam)
        if not self._is_ptz_capable(cam, canonical_id):
            return False, f"Camera '{canonical_id}' does not support PTZ zoom"

        if not self._is_transport_available(cam):
            return False, f"Camera '{canonical_id}' decoder is offline"

        try:
            spd = max(0.1, min(1.0, float(speed)))
        except (ValueError, TypeError):
            spd = 0.5
        z_val = spd if action == "in" else (-spd if action == "out" else 0.0)

        zoom_soap = f"""<tptz:ContinuousMove>
      <tptz:ProfileToken>Profile_1</tptz:ProfileToken>
      <tptz:Velocity>
        <tt:Zoom x="{z_val:.2f}" space="http://www.onvif.org/ver10/tptz/ZoomSpaces/VelocityGenericSpace"/>
      </tptz:Velocity>
      <tptz:Timeout>PT1S</tptz:Timeout>
    </tptz:ContinuousMove>"""
        with self._get_cam_lock(canonical_id):
            ok, msg = self._send_camera_onvif(cam, "ContinuousMove", zoom_soap)
        return ok, msg or f"Zoom {action} initiated"

    def auxiliary(self, camera_id, command):
        """Dispatches auxiliary commands (infrared lights, color mode, image flip)."""
        cmd = (command or "").strip().lower()
        if cmd not in VALID_AUX_COMMANDS:
            return False, f"Invalid auxiliary command '{cmd}'. Must be one of: {sorted(list(VALID_AUX_COMMANDS))}"

        cam = self._get_camera_config(camera_id)
        if not cam:
            return False, f"Camera '{camera_id}' not found"

        canonical_id = self._canonical_camera_id(camera_id, cam)
        port = cam.get("port")
        if not port or not self._is_port_listening(port):
            return False, f"Camera '{canonical_id}' decoder is offline"

        mapping = {
            "light_on": "/api/light/on",
            "light_off": "/api/light/off",
            "light_auto": "/api/light/auto",
            "image_color": "/api/image/color",
            "image_bw": "/api/image/bw",
            "image_auto": "/api/image/auto",
            "image_flip": "/api/image/flip"
        }

        endpoint = mapping.get(cmd)
        if endpoint:
            with self._get_cam_lock(canonical_id):
                ok, msg = self._send_http_command(port, endpoint)
            return ok, msg

        return False, "Unsupported command"

    def get_presets(self, camera_id):
        """Returns detached preset snapshots for a camera using its canonical ID."""
        canonical_id = self._canonical_camera_id(camera_id)
        with self.lock:
            cam_presets = self.presets.get(canonical_id)
            if not cam_presets and canonical_id != camera_id:
                cam_presets = self.presets.get(camera_id)
            if not cam_presets:
                cam_presets = _default_preset_slots()
            return copy.deepcopy(cam_presets)

    def preset_goto(self, camera_id, preset_id):
        """Directs the camera to a configured preset position and honors device fault/failure."""
        try:
            pid = int(preset_id)
        except (ValueError, TypeError):
            return False, f"Invalid preset ID '{preset_id}'"
        if pid < 1 or pid > MAX_PRESETS:
            return False, f"Preset ID must be between 1 and {MAX_PRESETS} (got {pid})"

        cam = self._get_camera_config(camera_id)
        if not cam:
            return False, f"Camera '{camera_id}' not found"

        canonical_id = self._canonical_camera_id(camera_id, cam)
        if not self._is_ptz_capable(cam, canonical_id):
            return False, f"Camera '{canonical_id}' does not support motorized PTZ presets"

        if not self._is_transport_available(cam):
            return False, f"Camera '{canonical_id}' decoder is offline"

        presets = self.get_presets(canonical_id)
        target = next((p for p in presets if p.get("id") == pid), None)
        if not target or not target.get("configured"):
            return False, f"Preset {pid} is not configured yet"

        token = target.get("token") or f"Preset_{pid}"
        safe_token = xml_escape(str(token), {'"': "&quot;", "'": "&apos;"})

        goto_soap = f"""<tptz:GotoPreset>
      <tptz:ProfileToken>Profile_1</tptz:ProfileToken>
      <tptz:PresetToken>{safe_token}</tptz:PresetToken>
    </tptz:GotoPreset>"""

        with self._get_cam_lock(canonical_id):
            ok, msg = self._send_camera_onvif(cam, "GotoPreset", goto_soap)
        if not ok:
            return False, msg or f"Failed to navigate to preset {pid}"
        return True, f"Navigating to {target.get('name', f'Preset {pid}')}"

    def preset_set(self, camera_id, preset_id, name=None):
        """Saves current position into a preset slot; commits locally only after device accepts when online."""
        try:
            pid = int(preset_id)
        except (ValueError, TypeError):
            return False, f"Invalid preset ID '{preset_id}'"
        if pid < 1 or pid > MAX_PRESETS:
            return False, f"Preset ID must be between 1 and {MAX_PRESETS} (got {pid})"

        cam = self._get_camera_config(camera_id)
        canonical_id = self._canonical_camera_id(camera_id, cam)
        if cam and not self._is_ptz_capable(cam, canonical_id):
            return False, f"Camera '{canonical_id}' does not support motorized PTZ presets"

        clean_label = str(name).strip()[:64] if name and str(name).strip() else f"Preset {pid}"

        # When online, send ONVIF SetPreset FIRST and abort local mutation if camera rejects it
        returned_token = None
        if cam:
            has_direct_onvif = bool(cam.get("onvifHost"))
            port = cam.get("port")
            is_online = has_direct_onvif or bool(port and self._is_port_listening(port))
            if is_online:
                safe_name = xml_escape(clean_label, {'"': "&quot;", "'": "&apos;"})
                set_soap = f"""<tptz:SetPreset>
      <tptz:ProfileToken>Profile_1</tptz:ProfileToken>
      <tptz:PresetName>{safe_name}</tptz:PresetName>
      <tptz:PresetToken>Preset_{pid}</tptz:PresetToken>
    </tptz:SetPreset>"""
                with self._get_cam_lock(canonical_id):
                    ok, msg = self._send_camera_onvif(cam, "SetPreset", set_soap)
                if not ok:
                    return False, msg or f"Failed to save preset {pid} on camera"
                returned_token = self._extract_preset_token(msg)

        with self.lock:
            if canonical_id not in self.presets:
                self.presets[canonical_id] = _default_preset_slots()

            target = next((p for p in self.presets[canonical_id] if p.get("id") == pid), None)
            if not target:
                target = {"id": pid, "token": returned_token or f"Preset_{pid}"}
                self.presets[canonical_id].append(target)
            elif returned_token:
                target["token"] = returned_token

            target["configured"] = True
            target["name"] = clean_label
            target["timestamp"] = time.strftime("%Y-%m-%d %H:%M:%S")
            self._save_presets()

        return True, f"Saved preset {pid} ({clean_label})"

    def preset_clear(self, camera_id, preset_id):
        """Clears a configured preset slot."""
        try:
            pid = int(preset_id)
        except (ValueError, TypeError):
            return False, f"Invalid preset ID '{preset_id}'"
        if pid < 1 or pid > MAX_PRESETS:
            return False, f"Preset ID must be between 1 and {MAX_PRESETS} (got {pid})"

        canonical_id = self._canonical_camera_id(camera_id)
        with self.lock:
            if canonical_id in self.presets:
                target = next((p for p in self.presets[canonical_id] if p.get("id") == pid), None)
                if target:
                    target["configured"] = False
                    target["name"] = f"Preset {pid}"
                    target.pop("timestamp", None)
                    self._save_presets()
                    return True, f"Cleared preset {pid}"
        return False, f"Preset {pid} not found"

    def get_status(self, camera_id):
        """Returns comprehensive PTZ status, capabilities, and detached presets for the given camera."""
        cam = self._get_camera_config(camera_id)
        canonical_id = self._canonical_camera_id(camera_id, cam)
        port = cam.get("port") if cam else None
        cam_type = cam.get("type", "unknown") if cam else "unknown"
        has_onvif = bool(cam and cam.get("onvifHost"))

        is_v380 = cam_type == "v380" or "v380" in str(canonical_id)
        is_ptz_capable = self._is_ptz_capable(cam, canonical_id)

        port_open = self._is_port_listening(port) if port else False
        onvif_open = False
        if has_onvif and not port_open:
            try:
                onvif_port = int(cam.get("onvifPort") or 80)
                onvif_open = self._probe_tcp(cam["onvifHost"], onvif_port)
            except (ValueError, TypeError):
                onvif_open = False
        online = bool(port_open or onvif_open)

        with self.lock:
            motion = copy.deepcopy(self.motion_state.get(canonical_id, {
                "is_moving": False,
                "direction": None,
                "speed": 0.0
            }))
            stats_copy = dict(self.stats)
            cam_presets = copy.deepcopy(self.presets.get(canonical_id) or _default_preset_slots())

        return {
            "cameraId": canonical_id,
            "supported": is_ptz_capable,
            "online": online,
            "port": port,
            "ptzType": (
                "none" if not is_ptz_capable
                else ("motorized_onvif" if (is_v380 or has_onvif) else "hybrid_digital")
            ),
            "isMoving": motion.get("is_moving", False),
            "currentDirection": motion.get("direction"),
            "speed": motion.get("speed", 0.5),
            "capabilities": {
                "panTilt": is_ptz_capable,
                "continuousMove": bool(is_ptz_capable and (online or has_onvif)),
                "relativeStepMove": bool(is_ptz_capable and (online or has_onvif)),
                "presets": is_ptz_capable,
                "maxPresets": MAX_PRESETS if is_ptz_capable else 0,
                "zoom": is_ptz_capable,
                "auxiliaryLights": is_v380,
                "auxiliaryImageFlip": is_v380
            },
            "presets": cam_presets if is_ptz_capable else [],
            "auxiliary": {
                "lightModes": ["auto", "on", "off"] if is_v380 else [],
                "imageModes": ["auto", "color", "bw", "flip"] if is_v380 else []
            },
            "stats": stats_copy
        }
