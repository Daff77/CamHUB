"""
Shared Camera Configuration Lookup and Command Parsing Helpers
Provides canonical-ID-first camera resolution, platform-appropriate command splitting,
and safe '--rtsp' URL argument extraction across server, adapters, PTZ, and recording.
"""

import os
import shlex
from typing import Any, Dict, Iterable, List, Optional, Union


def _iter_cameras(config_or_cameras: Union[Dict[str, Any], Iterable[Dict[str, Any]], None]) -> List[Dict[str, Any]]:
    if not config_or_cameras:
        return []
    if isinstance(config_or_cameras, dict):
        cams = config_or_cameras.get("cameras") or []
        return [c for c in cams if isinstance(c, dict)]
    return [c for c in config_or_cameras if isinstance(c, dict)]


def resolve_camera(
    config_or_cameras: Union[Dict[str, Any], Iterable[Dict[str, Any]], None],
    camera_id: Optional[str],
) -> Optional[Dict[str, Any]]:
    """
    Resolve a camera dictionary by canonical ID first, falling back to aliases.
    Exact configured IDs always take precedence over aliases.
    """
    if not camera_id or not isinstance(camera_id, str):
        return None
    cams = _iter_cameras(config_or_cameras)
    for cam in cams:
        if cam.get("id") == camera_id:
            return cam
    for cam in cams:
        aliases = cam.get("aliases") or []
        if camera_id in aliases:
            return cam
    return None


def _split_windows_cmdline(cmdline: str) -> List[str]:
    import ctypes
    from ctypes import wintypes

    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32

    shell32.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell32.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    argc = ctypes.c_int(0)
    argv_ptr = shell32.CommandLineToArgvW(cmdline, ctypes.byref(argc))
    if not argv_ptr:
        return []
    try:
        return [argv_ptr[i] for i in range(argc.value)]
    finally:
        kernel32.LocalFree(argv_ptr)


def parse_camera_command(cmd: Union[str, List[Any], Tuple[Any, ...], None] if False else Any) -> List[str]:
    """
    Parse a camera command into an argument vector.
    - Structured sequences preserve each element as a single literal argument.
    - Scalar command strings use Windows CommandLineToArgvW on Windows and shlex elsewhere.
    """
    if not cmd:
        return []
    if isinstance(cmd, (list, tuple)):
        return [str(arg) for arg in cmd if arg is not None]
    if not isinstance(cmd, str):
        return []
    stripped = cmd.strip()
    if not stripped:
        return []
    if os.name == "nt":
        try:
            return _split_windows_cmdline(stripped)
        except Exception:
            pass
    try:
        return shlex.split(stripped, posix=(os.name != "nt"))
    except ValueError:
        return stripped.split()


def get_rtsp_argument(cmd: Any) -> Optional[str]:
    """
    Extract the URL passed to '--rtsp <url>' or '--rtsp=<url>' from a command string or argv list.
    Handles quoted values and trailing CLI flags cleanly.
    """
    args = parse_camera_command(cmd)
    for idx, token in enumerate(args):
        if token == "--rtsp" and idx + 1 < len(args):
            val = args[idx + 1].strip()
            return val or None
        if token.startswith("--rtsp="):
            val = token[len("--rtsp="):].strip()
            return val or None
    return None
