"""Configuration: pydantic schema (fails hard, §10) + loader with secret resolution."""

from bot.config.loader import ConfigError, load_and_resolve, load_config
from bot.config.schema import BotConfig

__all__ = ["BotConfig", "ConfigError", "load_config", "load_and_resolve"]
