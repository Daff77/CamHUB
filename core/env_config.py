"""
Zero-dependency .env loader, cached JSON config reader, and recursive ${ENV_VAR} / ${ENV_VAR:-default} expander.
Shared by server.py, AuthManager, and standalone adapters (e.g. core/okam_adapter.py).
"""

import json
import os
import re
import threading
from typing import Any, Dict, Optional, Tuple

_ENV_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")
_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_CACHE_LOCK = threading.Lock()
_DOTENV_CACHE: Dict[str, Tuple[Optional[Tuple[int, int, int]], Dict[str, str]]] = {}
_JSON_CACHE: Dict[str, Tuple[Optional[Tuple[int, int, int]], Dict[str, Any]]] = {}


def _file_stamp(path: str) -> Optional[Tuple[int, int, int]]:
    try:
        st = os.stat(path)
        return (int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))), int(st.st_size), int(getattr(st, "st_ino", 0)))
    except OSError:
        return None


def _parse_dotenv_value(raw_val: str) -> str:
    val = raw_val.strip()
    if not val:
        return ""
    quote = val[0]
    if quote in ('"', "'"):
        chars = []
        escaped = False
        idx = 1
        while idx < len(val):
            ch = val[idx]
            if quote == '"' and escaped:
                if ch in ('"', "\\"):
                    chars.append(ch)
                else:
                    chars.append("\\")
                    chars.append(ch)
                escaped = False
                idx += 1
                continue
            if quote == '"' and ch == "\\":
                escaped = True
                idx += 1
                continue
            if ch == quote:
                trailing = val[idx + 1:].strip()
                if not trailing or trailing.startswith("#"):
                    return "".join(chars)
                break
            chars.append(ch)
            idx += 1
        if escaped:
            chars.append("\\")
        # Fallback if unclosed or unexpected trailing non-comment characters
        if len(val) >= 2 and val[-1] == quote:
            return val[1:-1]
    return val


def _parse_dotenv_raw(dotenv_path: str) -> Dict[str, str]:
    parsed: Dict[str, str] = {}
    if not dotenv_path or not os.path.isfile(dotenv_path):
        return parsed
    try:
        with open(dotenv_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                key, _, raw_val = line.partition("=")
                key = key.strip()
                if not key or not _ENV_KEY_RE.match(key):
                    continue
                parsed[key] = _parse_dotenv_value(raw_val)
    except OSError:
        pass
    return parsed


def _default_dotenv_path() -> str:
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root_dir, ".env")


def parse_dotenv_cached(dotenv_path: Optional[str] = None) -> Dict[str, str]:
    """
    Parse a local .env file into a dictionary using an mtime/size/inode cache.
    Does not mutate os.environ.
    """
    target = os.path.abspath(dotenv_path or _default_dotenv_path())
    stamp = _file_stamp(target)
    if stamp is None:
        with _CACHE_LOCK:
            _DOTENV_CACHE.pop(target, None)
        return {}

    with _CACHE_LOCK:
        cached = _DOTENV_CACHE.get(target)
        if cached is not None and cached[0] == stamp:
            return dict(cached[1])

    parsed = _parse_dotenv_raw(target)
    with _CACHE_LOCK:
        _DOTENV_CACHE[target] = (stamp, dict(parsed))
    return dict(parsed)


def load_dotenv_file(dotenv_path: Optional[str] = None, override: bool = False) -> Dict[str, str]:
    """
    Parse a local .env file into os.environ without external dependencies.
    Existing environment variables take precedence unless override=True.
    """
    target = os.path.abspath(dotenv_path or _default_dotenv_path())
    loaded = parse_dotenv_cached(target)
    for key, val in loaded.items():
        if override or key not in os.environ:
            os.environ[key] = val
    return loaded


def get_effective_environ(
    base_dir: Optional[str] = None,
    dotenv_path: Optional[str] = None,
) -> Dict[str, str]:
    """
    Build a fresh merged environment dict from cached .env values plus process os.environ.
    Explicit process environment variables always take precedence over .env entries.
    """
    if dotenv_path:
        env_file = os.path.abspath(dotenv_path)
    elif base_dir:
        env_file = os.path.join(os.path.abspath(base_dir), ".env")
    else:
        env_file = _default_dotenv_path()

    merged = parse_dotenv_cached(env_file)
    merged.update(os.environ)
    return merged


def expand_env_vars(obj: Any, environ: Optional[Dict[str, str]] = None) -> Any:
    """
    Recursively expand ${VAR} and ${VAR:-default} placeholders in dicts, lists, and strings.
    Returns independent dict/list copies on every invocation.
    """
    env_map = os.environ if environ is None else environ
    if isinstance(obj, dict):
        return {k: expand_env_vars(v, env_map) for k, v in obj.items()}
    if isinstance(obj, list):
        return [expand_env_vars(item, env_map) for item in obj]
    if isinstance(obj, str) and "${" in obj:
        def _replacer(match: re.Match) -> str:
            var_name = match.group(1)
            default_val = match.group(2)
            val = env_map.get(var_name)
            if val is not None and val != "":
                return val
            if default_val is not None:
                return default_val
            return match.group(0)

        return _ENV_PLACEHOLDER_RE.sub(_replacer, obj)
    return obj


def _load_raw_json_cached(config_path: str) -> Optional[Dict[str, Any]]:
    target = os.path.abspath(config_path)
    stamp = _file_stamp(target)
    if stamp is None:
        with _CACHE_LOCK:
            _JSON_CACHE.pop(target, None)
        return None

    with _CACHE_LOCK:
        cached = _JSON_CACHE.get(target)
        if cached is not None and cached[0] == stamp:
            return cached[1]

    if not os.path.isfile(target):
        return None

    with open(target, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        return None

    with _CACHE_LOCK:
        _JSON_CACHE[target] = (stamp, raw)
    return raw


def load_json_config_with_env(config_path: str, base_dir: Optional[str] = None) -> Dict[str, Any]:
    """
    Load a JSON config file using cached raw JSON and cached .env parsing,
    then expand ${ENV_VAR} placeholders against a fresh merged environment snapshot.
    When base_dir is omitted, looks beside config_path for '.env'.
    """
    abs_config = os.path.abspath(config_path)
    if base_dir:
        dotenv_candidate = os.path.join(os.path.abspath(base_dir), ".env")
    else:
        dotenv_candidate = os.path.join(os.path.dirname(abs_config), ".env")

    merged_env = get_effective_environ(dotenv_path=dotenv_candidate)
    raw = _load_raw_json_cached(abs_config)
    if isinstance(raw, dict):
        return expand_env_vars(raw, environ=merged_env)
    return {"cameras": []}
