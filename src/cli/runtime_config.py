"""Runtime config loading helpers for CLI commands."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from dotenv import load_dotenv


def project_root() -> Path:
    """Return project root for CLI runtime."""
    return Path(__file__).parent.parent.parent


def load_project_dotenv() -> None:
    """Load .env from project root once for CLI/Web runtime helpers."""
    load_dotenv(project_root() / ".env", override=False)


def resolve_runtime_config_path(config_path: Optional[str] = None) -> Path:
    """Resolve runtime config path from override/env/default."""
    if config_path:
        return Path(config_path).expanduser().resolve()

    env_path = os.getenv("INTEL_WEEKLY_CONFIG")
    if env_path:
        return Path(env_path).expanduser().resolve()

    return (project_root() / "configs" / "report_builder.yaml").resolve()


def resolve_sources_config_path(config_path: Optional[str] = None) -> Path:
    """Resolve sources config path from override/env/default."""
    if config_path:
        return Path(config_path).expanduser().resolve()
    env_path = os.getenv("INTEL_WEEKLY_SOURCES_CONFIG")
    if env_path:
        return Path(env_path).expanduser().resolve()
    return (project_root() / "configs" / "sources.yaml").resolve()


def _resolve_env_var_token(token: str) -> str:
    """Resolve ${VAR} and ${VAR:-default} tokens."""
    if ":-" in token:
        key, default_value = token.split(":-", 1)
        return os.getenv(key, default_value)
    return os.getenv(token, "")


def _substitute_env_vars(value: Any) -> Any:
    """Recursively substitute environment variables in loaded YAML values."""
    if isinstance(value, dict):
        return {key: _substitute_env_vars(val) for key, val in value.items()}
    if isinstance(value, list):
        return [_substitute_env_vars(item) for item in value]
    if isinstance(value, str):
        pattern = re.compile(r"\$\{([^}]+)\}")
        return pattern.sub(lambda match: _resolve_env_var_token(match.group(1)), value)
    return value


def load_yaml_file(path: Path) -> Dict[str, Any]:
    """Load a yaml file and substitute ${ENV} placeholders."""
    load_project_dotenv()

    if not path.exists():
        return {}

    with open(path, "r", encoding="utf-8") as file:
        parsed = yaml.safe_load(file) or {}

    return _substitute_env_vars(parsed)


def load_runtime_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """Load runtime app/report config."""
    return load_yaml_file(resolve_runtime_config_path(config_path))


def load_sources_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """Load source reader config."""
    return load_yaml_file(resolve_sources_config_path(config_path))


def get_cli_runtime_config(ctx) -> Dict[str, Any]:
    """Read runtime config using context path from main callback."""
    path = None
    if getattr(ctx, "obj", None):
        path = ctx.obj.get("config_path")
    return load_runtime_config(path)


def get_cli_sources_config(ctx) -> Dict[str, Any]:
    """Read sources config from default path."""
    _ = ctx
    return load_sources_config()


def find_enabled_source_config(
    sources_config: Dict[str, Any],
    source_type: str,
) -> Dict[str, Any]:
    """Find the first enabled source config by type."""
    for source in sources_config.get("sources", []):
        if source.get("type") == source_type and source.get("enabled", True):
            return source
    return {}
