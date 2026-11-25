"""Load config.yaml and expose it as a simple object."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from .source import Source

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
        # An absolute path in data_file wins: `Path("/a") / "/b"` is "/b". That is how an uploaded
        # workbook or a scenario copy takes over without any other code changing.
        return PROJECT_ROOT / self.raw["data_file"]

    @property
    def source(self) -> Source:
        """The workbook this configuration reads, as a value that can report its own freshness."""
        return Source(self.data_file,
                      str(self.raw.get("data_source_label") or self.data_file.name),
                      str(self.raw.get("data_source_kind", "workbook")))

    @property
    def work_dir(self) -> Path:
        """Where the app may write: uploads, scenario copies and the database all live together."""
        return self.sqlite_path.parent

    @property
    def require_authenticated(self) -> bool:
        return bool(self.raw.get("storage", {}).get("require_authenticated", False))

    def data_signature(self) -> str:
        """Everything a run depends on besides the as-of date, as one short string.

        A cache keyed on this re-runs the engine exactly when the workbook, the edited rules or
        config.yaml change, and not otherwise. It is three stat() calls, so it is safe on every
        page render. config.yaml belongs here because `load_config` re-reads it every time: edit
        a scoring weight or a rule window and the run on screen must stop being the old one.
        """
        parts = [self.source.signature()]
        for path in (rules_file(), PROJECT_ROOT / "config.yaml"):
            try:
                st = path.stat() if path and path.exists() else None
            except OSError:
                st = None
            parts.append(f"{st.st_mtime_ns}-{st.st_size}" if st else "none")
        return "|".join(parts)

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


# Top-level keys the dashboard's rules editor is allowed to override. Everything it offers is a
# tuning number; nothing it offers decides where data comes from or where it is written.
TUNABLE = ("windows", "scoring", "contract_eligibility", "wear_subsystems", "currency_symbol")


def tunable_only(parameters: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Split saved parameters into what may be applied and what must be refused.

    rules_custom.yaml is written by a screen, which means it is written by whoever can reach that
    screen - and it is then deep-merged into the whole configuration. Without this, a line saying
    `data_file: ...` or `storage: {sqlite_path: ...}` in that file would silently repoint the
    engine at another workbook or another database. A rules editor may tune rules, not relocate
    the system.
    """
    allowed = {k: v for k, v in parameters.items() if k in TUNABLE}
    return allowed, sorted(set(parameters) - set(allowed))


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
        allowed, refused = tunable_only(saved.get("parameters", {}) or {})
        _deep_merge(raw, allowed)
        raw["custom_rules"] = [r for r in saved.get("custom_rules", []) if r.get("enabled", True)]
        raw["rule_notes"] = saved.get("rule_notes", {})
        raw["refused_overrides"] = refused  # surfaced on the rules editor rather than ignored silently
    raw.update({k: v for k, v in overrides.items() if v is not None})
    return Config(raw)
