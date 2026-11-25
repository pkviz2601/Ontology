"""Where the data comes from, and how we know it changed.

Everything the engine knows begins as one workbook. Until now that workbook was a constant: a
relative path in config.yaml, read once, cached for the life of the process. That is fine for a
batch job and wrong for a dashboard, because nothing on screen could ever change unless the
process restarted.

This module makes the source a value instead of a constant:

* `Source` names one readable workbook and can produce a cheap `signature()` - the fingerprint a
  cache key needs. Two reads with the same signature are guaranteed to see the same bytes; a
  different signature means the file was written to and every derived cache is stale.
* `sheets()` is the single place the workbook is parsed, so a different backing store (an upload,
  a scenario copy, later a database or an API) only has to produce the same `dict[str, DataFrame]`.
* `save_upload()` and `scenario_copy()` write a new workbook into a working directory and hand
  back a `Source` pointing at it, so "use this file instead" is one value change, not a code path.

Nothing here caches. Caching belongs to the caller that knows its own lifetime (Streamlit does it
with the signature as part of the key).
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

# Sheets load_dataset needs by name. Checked up front so a wrong workbook fails with a sentence a
# person can act on, instead of a bare KeyError from somewhere in the middle of ingest.
REQUIRED_SHEETS = (
    "Dealers", "Customers", "Offers", "Business Rules", "Contact Consent", "Assets",
    "Coverage Contracts", "Telematics Events", "Repair Orders", "Inspections",
    "Quotations", "Engagement History",
)

SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class SourceError(RuntimeError):
    """The named source cannot be used as a DealerPulse workbook."""


@dataclass(frozen=True)
class Source:
    """One readable workbook, plus how it should be described to a person."""

    path: Path
    label: str
    kind: str = "workbook"      # workbook | upload | scenario

    @property
    def exists(self) -> bool:
        return self.path.is_file()

    def signature(self) -> str:
        """Cheap fingerprint of the bytes behind this source.

        Modification time in nanoseconds and size, not a content hash: a stat() is microseconds
        and hashing a workbook is milliseconds, and this is read on every page render.

        It detects a change, it does not prove sameness. Two writes of the same size inside the
        same filesystem timestamp tick collide, which a person saving in Excel will never
        manage but a program rewriting the same path can. Scenario and upload copies are
        therefore written per session rather than to one shared name.
        """
        try:
            st = self.path.stat()
        except OSError:
            return "missing"
        return f"{st.st_mtime_ns}-{st.st_size}"

    def modified(self) -> pd.Timestamp | None:
        try:
            return pd.Timestamp(self.path.stat().st_mtime, unit="s", tz="UTC").tz_convert(None)
        except OSError:
            return None


def from_path(path: str | Path, kind: str = "workbook", label: str | None = None) -> Source:
    p = Path(path)
    return Source(p, label or p.name, kind)


def sheets(src: Source | str | Path) -> dict[str, pd.DataFrame]:
    """Parse the workbook into one DataFrame per sheet. The only place the file format is known."""
    s = src if isinstance(src, Source) else from_path(src)
    if not s.exists:
        raise SourceError(f"No workbook at {s.path}")
    try:
        raw = pd.read_excel(s.path, sheet_name=None)
    except Exception as exc:  # corrupt file, wrong format, locked by Excel on Windows
        raise SourceError(f"{s.label} could not be read as a workbook: {exc}") from exc
    missing = [name for name in REQUIRED_SHEETS if name not in raw]
    if missing:
        raise SourceError(f"{s.label} is missing {len(missing)} required sheet(s): {', '.join(missing)}")
    return raw


def check(src: Source) -> str | None:
    """Return a human-readable problem with this source, or None if it is usable."""
    try:
        sheets(src)
    except SourceError as exc:
        return str(exc)
    return None


def _safe(name: str, fallback: str) -> str:
    stem = SAFE_NAME.sub("_", Path(name).name).strip("._") or fallback
    return stem if stem.lower().endswith((".xlsx", ".xlsm")) else f"{stem}.xlsx"


def save_upload(data: bytes, name: str, into: Path) -> Source:
    """Write an uploaded workbook into `into` and return a Source for it.

    The upload is written to disk rather than kept in memory on purpose: every later read, the
    signature, a scenario copy and the Data page all then use the one path-based code path.
    """
    into.mkdir(parents=True, exist_ok=True)
    target = into / _safe(name, "uploaded")
    target.write_bytes(data)
    return Source(target, f"{target.name} (uploaded)", "upload")


def scenario_copy(src: Source, into: Path, name: str) -> Source:
    """A private, writable copy of a workbook, so editing a demo never touches the shipped data."""
    if not src.exists:
        raise SourceError(f"No workbook at {src.path}")
    into.mkdir(parents=True, exist_ok=True)
    target = into / _safe(name, "scenario")
    shutil.copyfile(src.path, target)
    return Source(target, f"{name} (scenario)", "scenario")
