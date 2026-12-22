"""Módulo de configuração centralizada do LotoIA."""

from lotoia.config.app_settings import Settings, get_settings, settings
from lotoia.config.structural_policy_config import (
    CONFIG_VERSION,
    CRITICAL_DIGITS,
    DEFAULT_PREFIX_SHARE_LIMIT,
    HISTORICAL_WINDOW,
    MAX_PREFIX_SUFFIX_SHARE,
    STRUCTURAL_POLICY,
)

__all__ = [
    "CONFIG_VERSION",
    "CRITICAL_DIGITS",
    "DEFAULT_PREFIX_SHARE_LIMIT",
    "HISTORICAL_WINDOW",
    "MAX_PREFIX_SUFFIX_SHARE",
    "STRUCTURAL_POLICY",
    "Settings",
    "get_settings",
    "settings",
]
