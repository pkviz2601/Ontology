"""Run the full pipeline on the workbook and write the results.

Usage:  python run_pipeline.py [--as-of 2026-11-03] [--fast-lane AST013 --subsystem Hydraulics]
Writes: outputs/leads.csv, outputs/machine_decisions.csv, outputs/dq_log.csv,
        outputs/lead_explanations.md and the SQLite store.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from lead_engine.config import PROJECT_ROOT, load_config
from lead_engine.engine import fast_lane, run
from lead_engine.store import Store


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", dest="as_of_date")
    ap.add_argument("--fast-lane", help="asset ID to inject a simulated Critical alert for")
    ap.add_argument("--subsystem", default="Hydraulics", help="subsystem of the simulated alert")
    args = ap.parse_args()

    cfg = load_config(as_of_date=args.as_of_date)
    r = run(cfg)
    if args.fast_lane:
        fast_lane(r, args.fast_lane, args.subsystem, f"{args.subsystem} critical fault")

    out = PROJECT_ROOT / "outputs"
    out.mkdir(exist_ok=True)
    leads, machines = r.lead_table(), r.machine_table()
    leads.to_csv(out / "leads.csv", index=False)
    machines.to_csv(out / "machine_decisions.csv", index=False)
    pd.DataFrame(r.ds.dq_log).to_csv(out / "dq_log.csv", index=False)
    (out / "lead_explanations.md").write_text(
        "\n\n---\n\n".join(d.explanation for d in r.leads), encoding="utf-8")
    Store(cfg.sqlite_path).save_decisions(r.decisions, str(cfg.as_of.date()), full_run=True)

    print(f"As-of date: {cfg.as_of.date()}   Ontology: {r.ontology.stats()['nodes']} nodes")
    print(f"Machines: {len(machines)}   Leads: {len(leads)}   Data-quality findings: {len(r.ds.dq_log)}\n")
    print(machines["outcome"].value_counts().to_string(), "\n")
    print(leads[["rank", "asset_id", "subsystem", "dealer", "offer", "score", "band"]].to_string(index=False))
    print(f"\nFiles written to {out}")


if __name__ == "__main__":
    main()
