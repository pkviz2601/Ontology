"""Demo scenarios: real edits to a real workbook, on a sandboxed copy.

A convincing demo does not need a special code path. It needs the same engine, reading the same
kind of workbook, with one cell different. So a scenario here is literally a list of cell edits;
applying one copies the shipped workbook into the working directory, writes the cells with
openpyxl and hands back a `Source`. The dashboard then points at that copy and re-runs. The
shipped data is never touched, and nothing about the result is staged: if the rules did not
actually change their mind, the screen does not change either.

Every scenario below states the outcome it expects. `verify()` runs them all and reports where
the engine disagrees, which is how we keep this file honest when a rule changes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .config import Config, load_config
from .source import Source, SourceError, scenario_copy

SHEET_KEY = {               # sheet -> the column that identifies a row
    "Repair Orders": "Repair Order ID",
    "Quotations": "Quote ID",
    "Contact Consent": "Customer ID",
    "Coverage Contracts": "Asset ID",
    "Telematics Events": "Event ID",
    "Assets": "Asset ID",
    "Inspections": "Inspection ID",
}


def shipped_source():
    """The workbook config.yaml names, whatever workbook the caller is currently reading."""
    from .config import load_config
    return load_config().source


@dataclass(frozen=True)
class Edit:
    """One cell: which sheet, which row (by its ID column), which column, and the new value."""

    sheet: str
    row_id: str
    column: str
    value: object

    def describe(self) -> str:
        return f"{self.sheet} · {self.row_id} · {self.column} → {self.value}"


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    asset_id: str
    story: str                  # what a person should understand is happening
    rule: str                   # the rule that changes its mind
    expect: str                 # the outcome the engine should reach
    edits: tuple[Edit, ...] = field(default_factory=tuple)

    @property
    def summary(self) -> str:
        return "; ".join(e.describe() for e in self.edits)


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        key="warranty_expired",
        title="The warranty runs out",
        asset_id="AST005",
        rule="BR13",
        expect="LEAD",
        story="Evergreen Municipal's excavator has a Critical hydraulic-pressure alert and a matching "
              "inspection finding. The engine will not sell against it, because the machine is still "
              "under base warranty: that is a warranty job, not a quote. Move the warranty end date "
              "into the past and the same evidence becomes the highest-priority urgent lead on the board.",
        edits=(Edit("Coverage Contracts", "AST005", "Base Warranty End", "2026-01-15"),),
    ),
    Scenario(
        key="repair_closed",
        title="The open repair is finished",
        asset_id="AST020",
        rule="BR05",
        expect="LEAD",
        story="Juniper Logistics' machine has two High engine-temperature alerts, and the engine refuses "
              "to raise a lead: there is already an In Progress repair on Cooling, so the evidence belongs "
              "on that job, not on a new quote. Close the repair and the same alerts become a lead.",
        edits=(Edit("Repair Orders", "RO020", "Status", "Completed"),),
    ),
    Scenario(
        key="quote_chased",
        title="Somebody chased the quote yesterday",
        asset_id="AST010",
        rule="BR06",
        expect="BEING_WORKED",
        story="There is an open tyre quote for Juniper Logistics that nobody has followed up for 25 days, "
              "so the engine raises it for review. Record a recent follow-up and it drops off the board: "
              "the quote is being worked, and chasing the customer twice is how a dealer annoys them.",
        edits=(Edit("Quotations", "Q010", "Last Follow-up Date", "2026-10-25"),),
    ),
    Scenario(
        key="decline_fresh",
        title="The budget decline is recent",
        asset_id="AST001",
        rule="BR07",
        expect="DEFERRED",
        story="The best lead on the board is a re-engagement: Apex Aggregates declined a quote on budget "
              "47 days ago and three new alerts have arrived since. Move that decline to last week and the "
              "engine defers instead - going back inside 30 days of a budget no is not a lead, it is pressure.",
        edits=(Edit("Quotations", "Q001", "Last Follow-up Date", "2026-11-01"),),
    ),
    Scenario(
        key="consent_unreadable",
        title="Consent that nobody recognises",
        asset_id="AST009",
        rule="BR03",
        expect="REVIEW",
        story="Ironwood Contractors is Do Not Contact and everything on their machines is suppressed. "
              "Change the restriction to something the system has never seen and watch it fail closed: "
              "an unreadable consent value becomes a review task, never permission to make the call.",
        edits=(Edit("Contact Consent", "CUS009", "Contact Restriction", "Opt Out"),),
    ),
)

BY_KEY = {s.key: s for s in SCENARIOS}


def apply(scenario: Scenario, cfg: Config, into: Path | None = None) -> Source:
    """Write a scenario's edits into a private copy of the workbook and return that copy."""
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - openpyxl is a hard requirement of ingest
        raise SourceError("openpyxl is required to build a scenario workbook") from exc

    # The SHIPPED workbook, not whatever this session is currently pointed at. Copying
    # cfg.source stacked scenarios on top of each other: after two Applies the second
    # scenario's workbook still carried the first one's edit, and the "what changed" table
    # - which always diffs against the shipped run - attributed both edits to the second.
    target = scenario_copy(shipped_source(), into or (cfg.work_dir / "scenarios"),
                           f"scenario_{scenario.key}")
    wb = load_workbook(target.path)
    try:
        for edit in scenario.edits:
            _write_cell(wb, edit)
        wb.save(target.path)
    finally:
        wb.close()
    return Source(target.path, f"{scenario.title} (scenario)", "scenario")


def _write_cell(wb, edit: Edit) -> None:
    if edit.sheet not in wb.sheetnames:
        raise SourceError(f"The workbook has no sheet called {edit.sheet!r}")
    ws = wb[edit.sheet]
    headers = [c.value for c in ws[1]]
    key_col = SHEET_KEY.get(edit.sheet)
    if key_col not in headers or edit.column not in headers:
        raise SourceError(f"{edit.sheet} has no column {edit.column!r} or {key_col!r}")
    key_at, col_at = headers.index(key_col) + 1, headers.index(edit.column) + 1
    for row in range(2, ws.max_row + 1):
        if str(ws.cell(row=row, column=key_at).value).strip() == edit.row_id:
            cell = ws.cell(row=row, column=col_at)
            value = edit.value
            # Keep the column's type. Writing "2026-01-15" into a date column turns the whole
            # column into text, and every date comparison downstream then raises.
            if isinstance(value, str) and isinstance(cell.value, (datetime, date)):
                value = datetime.fromisoformat(value)
            cell.value = value
            return
    raise SourceError(f"{edit.sheet} has no row {edit.row_id!r}")


def verify(cfg: Config | None = None, into: Path | None = None) -> list[dict]:
    """Run every scenario and report whether the engine still reaches the outcome it promises."""
    from .engine import run

    cfg = cfg or load_config()
    base = run(cfg)
    rows = []
    for sc in SCENARIOS:
        before = base.results[sc.asset_id].outcome
        src = apply(sc, cfg, into)
        after_run = run(load_config(as_of_date=str(cfg.as_of.date()), data_file=str(src.path)))
        after = after_run.results[sc.asset_id].outcome
        rows.append({"scenario": sc.key, "asset_id": sc.asset_id, "rule": sc.rule,
                     "before": before, "after": after, "expected": sc.expect,
                     "ok": after == sc.expect and after != before,
                     "leads_before": len(base.leads), "leads_after": len(after_run.leads)})
    return rows
