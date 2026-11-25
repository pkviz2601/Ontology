"""Step 1-2: load the workbook, type and normalize every sheet, and log data-quality findings.

Raw sheets are never edited. The output is a Dataset of clean DataFrames plus a DQ log.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .config import Config
from .source import sheets as read_sheets

SEVERITY_RANK = {"Info": 0, "Low": 1, "Medium": 2, "High": 3, "Critical": 4}
SEVERITY_NAME = {v: k for k, v in SEVERITY_RANK.items()}
SUBSYSTEM_MAP = {"General": "General Service", "General Service": "General Service", "Usage": None}
REASON_MAP = {"Customer budget": "BUDGET", "Budget": "BUDGET", "No response": "NO_RESPONSE",
              "Deferred by customer": "DEFERRED"}
NON_ACTIONABLE = {"Continue normal maintenance", "Continue routine operation", "No action"}


def snake(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = (df.columns.str.strip().str.lower()
                  .str.replace(r"[^a-z0-9]+", "_", regex=True).str.strip("_"))
    return df


def as_dates(df: pd.DataFrame, *cols: str) -> pd.DataFrame:
    """Make sure the named columns really hold timestamps.

    read_excel infers dates from the cell format, so the shipped workbook arrives typed. A CSV,
    an API payload or a sheet whose column was retyped as text does not, and every `.dt` and
    every date comparison downstream would then raise. Unparseable values become NaT, which the
    data-quality log and the rules already treat as missing.
    """
    for c in cols:
        if c in df.columns and not pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = pd.to_datetime(df[c], errors="coerce")
    return df


def canon_subsystem(value) -> str | None:
    if pd.isna(value):
        return None
    return SUBSYSTEM_MAP.get(value, value)


def is_baseline(record_id: str) -> bool:
    """IDs with an H after the prefix (ROH, INH, TEH) are routine history (inferred from the data)."""
    return str(record_id)[:3] in {"ROH", "INH", "TEH"}


@dataclass
class Dataset:
    dealers: pd.DataFrame
    customers: pd.DataFrame
    consent: pd.DataFrame
    assets: pd.DataFrame
    warranty: pd.DataFrame
    contracts: pd.DataFrame
    telematics: pd.DataFrame
    meter_readings: pd.DataFrame
    repair_orders: pd.DataFrame
    inspections: pd.DataFrame
    quotes: pd.DataFrame
    engagements: pd.DataFrame
    offers: pd.DataFrame
    rules: pd.DataFrame
    as_of: pd.Timestamp
    dq_log: list[dict] = field(default_factory=list)

    def log(self, severity: str, entity: str, record: str, issue: str) -> None:
        self.dq_log.append({"severity": severity, "entity": entity, "record_id": record, "issue": issue})


def load_dataset(cfg: Config, raw: dict[str, pd.DataFrame] | None = None) -> Dataset:
    """Clean and connect one workbook.

    `raw` lets a caller hand in already-parsed sheets (an upload held in memory, a scenario built
    in a test) without this module having to know where they came from.
    """
    raw = read_sheets(cfg.source) if raw is None else raw
    as_of = cfg.as_of

    dealers = snake(raw["Dealers"])
    customers = snake(raw["Customers"]).rename(columns={"assigned_dealer_id": "dealer_id"})
    offers = snake(raw["Offers"])
    rules = snake(raw["Business Rules"])

    consent = snake(raw["Contact Consent"])
    for col in ("email_permitted", "phone_permitted"):
        consent[col] = consent[col].astype(str).str.strip().str.lower().eq("yes")
    # Strip before normalising: a stray space or hyphen in the source must not turn a
    # Do Not Contact customer into an unrecognised value that the consent gate lets through.
    consent["restriction"] = (consent["contact_restriction"].astype(str).str.strip().str.upper()
                              .str.replace(r"[\s\-]+", "_", regex=True))

    assets = as_dates(snake(raw["Assets"]).rename(columns={"assigned_dealer_id": "dealer_id"}),
                      "install_date", "last_service_date", "next_service_due_date")
    assets["age_years"] = ((as_of - assets["install_date"]).dt.days / 365.25).round(2)

    cov = as_dates(snake(raw["Coverage Contracts"]), "base_warranty_end", "contract_start", "contract_end")
    warranty = cov[["asset_id", "base_warranty_end"]].copy()
    warranty["warranty_active"] = warranty["base_warranty_end"] >= as_of
    contracts = cov[cov["contract_id"].notna()].drop(columns=["base_warranty_end"]).copy()
    contracts["status_calc"] = (contracts["contract_end"] >= as_of).map({True: "Active", False: "Expired"})

    tel = as_dates(snake(raw["Telematics Events"]).rename(columns={"event_timestamp": "event_date"}),
                   "event_date")
    meter = tel[tel["event_code"] == "HOURS"][["event_id", "asset_id", "event_date", "measured_value"]]
    meter = meter.rename(columns={"event_date": "reading_date", "measured_value": "hours"})
    tel = tel[tel["event_code"] != "HOURS"].copy()
    # An unrecognised severity label - wrong case, a typo, a trailing space - used to map to NaN
    # and then raise inside int(), so one bad cell killed the whole run. Unknown now means "no
    # severity", and run_dq_checks reports it as the data problem it is.
    tel["severity_rank"] = (tel["severity"].astype(str).str.strip().str.title()
                            .map(SEVERITY_RANK).fillna(0).astype(int))
    tel["subsystem"] = tel["subsystem"].map(canon_subsystem)

    ro = as_dates(snake(raw["Repair Orders"]), "open_date", "close_date")
    ro["subsystem"] = ro["subsystem"].map(canon_subsystem)
    ro["work_state"] = ro["status"].map({"Completed": "DONE", "In Progress": "OPEN", "Closed": "CLOSED"})
    ro.loc[(ro["status"] == "Closed") & ro["decline_reason"].notna(), "work_state"] = "DECLINED"
    ro["decline_code"] = ro["decline_reason"].map(REASON_MAP)
    ro["is_baseline"] = ro["repair_order_id"].map(is_baseline)

    insp = as_dates(snake(raw["Inspections"]), "inspection_date")
    insp["subsystem"] = insp["subsystem"].map(canon_subsystem)
    insp["is_baseline"] = insp["inspection_id"].map(is_baseline)
    insp["actionable"] = ~insp["technician_recommendation"].isin(NON_ACTIONABLE)

    quotes = as_dates(snake(raw["Quotations"]).rename(columns={"decline_loss_reason": "loss_reason"}),
                      "created_date", "valid_until", "last_follow_up_date")
    # Quotes were the one evidence sheet whose subsystem was left as written. Telematics,
    # repair orders and inspections are all canonicalised, so a quote filed under "General"
    # formed an orphan cluster of its own and never met the evidence it belonged with - BR05,
    # BR06 and BR07 all match on subsystem. The shipped workbook happens not to use that label
    # in this sheet, which is exactly why nothing caught it.
    quotes["subsystem"] = quotes["subsystem"].map(canon_subsystem)
    quotes["loss_code"] = quotes["loss_reason"].map(REASON_MAP)
    quotes["days_since_followup"] = (as_of - quotes["last_follow_up_date"]).dt.days
    quotes["is_valid"] = quotes["valid_until"] >= as_of

    eng = as_dates(snake(raw["Engagement History"]), "engagement_date")

    # machine hours: best of master and latest meter reading
    last_meter = meter.sort_values("reading_date").groupby("asset_id")["hours"].last()
    assets["hours_best"] = assets.apply(
        lambda r: max(r["operating_hours"], last_meter.get(r["asset_id"], 0)), axis=1)

    ds = Dataset(dealers, customers, consent, assets, warranty, contracts, tel, meter, ro, insp,
                 quotes, eng, offers, rules, as_of)
    run_dq_checks(ds)
    return ds


def run_dq_checks(ds: Dataset) -> None:
    """Flag (never fix) data-quality issues; the rules engine decides what they mean."""
    a = ds.assets.set_index("asset_id")
    cust_dealer = ds.customers.set_index("customer_id")["dealer_id"]

    for asset_id, r in a.iterrows():
        if cust_dealer.get(r["customer_id"]) != r["dealer_id"]:
            ds.log("ERROR", "asset", asset_id, "Asset dealer differs from customer dealer (BR02)")
        if r["ownership_status"] != "Owned" or r["operational_status"] != "Operating":
            ds.log("WARN", "asset", asset_id,
                   f"Status {r['operational_status']}/{r['ownership_status']} (BR01)")

    for name, df in [("telematics", ds.telematics), ("repair_order", ds.repair_orders),
                     ("inspection", ds.inspections), ("quote", ds.quotes), ("engagement", ds.engagements)]:
        for rid in df.loc[~df["asset_id"].isin(a.index), df.columns[0]]:
            ds.log("ERROR", name, rid, "Asset not in asset master")

    unknown = ds.telematics[~ds.telematics["severity"].astype(str).str.strip().str.title()
                            .isin(SEVERITY_RANK)]
    for rid in unknown["event_id"]:
        ds.log("ERROR", "telematics", rid, "Severity label not recognised; scored as no severity")

    for _, c in ds.contracts.iterrows():
        if c["status_calc"] != c["contract_status"]:
            ds.log("WARN", "contract", c["contract_id"],
                   f"Source status {c['contract_status']} != calculated {c['status_calc']}")
        if c["contract_start"] < a.loc[c["asset_id"], "install_date"]:
            ds.log("WARN", "contract", c["contract_id"], "Contract starts before machine install date")

    done = ds.repair_orders[ds.repair_orders["work_state"] == "DONE"].groupby("asset_id")["close_date"].max()
    for asset_id, close in done.items():
        if close > a.loc[asset_id, "last_service_date"]:
            ds.log("INFO", "asset", asset_id,
                   f"Last Service Date older than completed repair order ({close:%Y-%m-%d})")

    dup_key = ["asset_id", "event_date", "event_code"]
    for _, g in ds.telematics[ds.telematics.duplicated(dup_key, keep=False)].groupby(dup_key):
        ds.log("INFO", "telematics", ",".join(g["event_id"]), "Identical same-day events (count once)")
