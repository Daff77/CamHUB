"""
Zero-dependency .env loader and recursive ${ENV_VAR} / ${ENV_VAR:-default} configuration expander.
Shared by server.py and standalone adapters (e.g. core/okam_adapter.py).
"""

import json
import os
import re
from typing import Any, Dict, Optional

_ENV_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def load_dotenv_file(dotenv_path: Optional[str] = None, override: bool = False) -> Dict[str, str]:
    """
    Parse a local .env file into os.environ without external dependencies.
    Existing environment variables take precedence unless override=True.
    """
    if dotenv_path is None:
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dotenv_path = os.path.join(root_dir, ".env")

    loaded: Dict[str, str] = {}
    if not dotenv_path or not os.path.isfile(dotenv_path):
        return loaded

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
                key, _, val = line.partition("=")
                key = key.strip()
                if not key or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", key):
                    continue
                val = val.strip()
                if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
                    val = val[1:-1]
                elif " #" in val:
                    val = val.split(" #", 1)[0].rstrip()

                loaded[key] = val
                if override or key not in os.environ:
                    os.environ[key] = val
    except OSError:
        pass

    return loaded


def expand_env_vars(obj: Any, environ: Optional[Dict[str, str]] = None) -> Any:
    """
    Recursively expand ${VAR} and ${VAR:-default} placeholders in dicts, lists, and strings.
    If VAR is unset and has no default, preserves the original placeholder unless empty_if_missing is desired.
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


def load_json_config_with_env(config_path: str, base_dir: Optional[str] = None) -> Dict[str, Any]:
    """Load local .env (if present) and parse a JSON config file with recursive ${ENV_VAR} expansion."""
    if base_dir:
        dotenv_candidate = os.path.join(base_dir, ".env")
    else:
        dotenv_candidate = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(config_path))), ".env")
    load_dotenv_file(dotenv_candidate, override=False)

    if os.path.isfile(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
            if isinstance(raw, dict):
                return expand_env_vars(raw)
    return {"cameras": []}
