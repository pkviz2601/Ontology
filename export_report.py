"""Write one self-contained HTML report of the whole project (shareable in Teams / email / SharePoint).

    python export_report.py                       -> outputs/DealerPulse_Report.html
    python export_report.py --out my_report.html
"""
from __future__ import annotations

import argparse
from pathlib import Path

from lead_engine.config import PROJECT_ROOT, load_config
from lead_engine.engine import run
from lead_engine.llm import LLM
from lead_engine.store import Store
from ui.report_export import build_report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(PROJECT_ROOT / "outputs" / "DealerPulse_Report.html"))
    out = Path(ap.parse_args().out)
    cfg = load_config()
    r = run(cfg)
    store = Store(cfg.sqlite_path)
    store.save_decisions(r.decisions, str(cfg.as_of.date()), full_run=True)
    html = build_report(r, store, LLM(cfg))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size / 1024 / 1024:.1f} MB)")


if __name__ == "__main__":
    main()
