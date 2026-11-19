"""Load config.yaml and expose it as a simple object."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Config:
    raw: dict[str, Any]

    @property
    def as_of(self) -> pd.Timestamp:
        return pd.Timestamp(self.raw["as_of_date"])

    @property
    def money(self) -> str:
        return str(self.raw.get("currency_symbol", "$"))

    @property
    def data_file(self) -> Path:
        return PROJECT_ROOT / self.raw["data_file"]

    def window(self, name: str) -> int:
        return int(self.raw["windows"][name])

    @property
    def scoring(self) -> dict[str, Any]:
        return self.raw["scoring"]

    @property
    def wear_subsystems(self) -> set[str]:
        return set(self.raw.get("wear_subsystems", []))

    @property
    def contract_rules(self) -> dict[str, Any]:
        return self.raw["contract_eligibility"]

    @property
    def custom_rules(self) -> list[dict[str, Any]]:
        return self.raw.get("custom_rules", [])

    @property
    def llm(self) -> dict[str, Any]:
        return self.raw.get("llm", {"provider": "none"})

    @property
    def sqlite_path(self) -> Path:
        return PROJECT_ROOT / self.raw["storage"]["sqlite_path"]


def rules_file() -> Path | None:
    """Editable rule settings written by the dashboard. Set LEAD_ENGINE_RULES_FILE="" to disable (tests do)."""
    env = os.environ.get("LEAD_ENGINE_RULES_FILE")
    if env is not None:
        return Path(env) if env else None
    return PROJECT_ROOT / "rules_custom.yaml"


def _deep_merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def load_rules_file() -> dict[str, Any]:
    p = rules_file()
    if p and p.exists():
        with open(p, encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    return {}


def save_rules_file(data: dict[str, Any]) -> None:
    p = rules_file()
    if not p:
        raise RuntimeError("rules file is disabled")
    with open(p, "w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, sort_keys=False, allow_unicode=True)


def load_config(path: str | Path | None = None, **overrides: Any) -> Config:
    explicit = path is not None
    path = Path(path) if path else PROJECT_ROOT / "config.yaml"
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    if not explicit:  # dashboard edits: parameters override config.yaml; custom rules are appended
        saved = load_rules_file()
        _deep_merge(raw, saved.get("parameters", {}))
        raw["custom_rules"] = [r for r in saved.get("custom_rules", []) if r.get("enabled", True)]
        raw["rule_notes"] = saved.get("rule_notes", {})
    raw.update({k: v for k, v in overrides.items() if v is not None})
    return Config(raw)
