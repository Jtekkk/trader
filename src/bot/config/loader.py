"""Config loading + startup resolution (spec §10).

``load_config`` turns YAML into a validated ``BotConfig`` (fails hard on unknown
or missing keys). ``load_and_resolve`` additionally loads the required secrets
from the environment and runs the environment↔credential cross-check, so a
single call is the complete "can this process start?" gate.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import yaml
from pydantic import ValidationError

from bot.config.schema import BotConfig
from bot.ops.secrets import Secrets, load_secrets


class ConfigError(Exception):
    """Raised when a config file is structurally invalid or fails validation."""


def load_config(path: str | Path) -> BotConfig:
    """Parse and validate a YAML config file into a ``BotConfig``.

    Raises ``ConfigError`` on missing file, non-mapping YAML, or any schema
    violation (unknown key, missing key, out-of-range value).
    """
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text())
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {p}: {exc}") from exc
    if not isinstance(raw, Mapping):
        raise ConfigError(f"config root must be a mapping, got {type(raw).__name__}")
    try:
        return BotConfig.model_validate(dict(raw))
    except ValidationError as exc:
        raise ConfigError(f"config validation failed for {p}:\n{exc}") from exc


def load_and_resolve(
    path: str | Path,
    env: Mapping[str, str] | None = None,
) -> tuple[BotConfig, Secrets]:
    """Load config and resolve secrets; the full startup gate.

    Raises ``ConfigError`` (bad config) or ``SecretsError`` (missing secret or
    env↔credential mismatch). Either one means: do not start.
    """
    cfg = load_config(path)
    secrets = load_secrets(cfg, env if env is not None else os.environ)
    return cfg, secrets
