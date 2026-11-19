"""Aftersales Lead Engine - multi-page Streamlit app with Azure OpenAI GPT-4o.

Run:  streamlit run app.py
Keys: .env (see .env.example) or .streamlit/secrets.toml with the same names.

Pages:  About Project  ->  Lead Engine  ->  Human in the Loop  ->  Evaluation and Cost
"""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st

st.set_page_config(page_title="DealerPulse · Aftersales Lead Intelligence", page_icon="📈", layout="wide")

# Streamlit secrets -> environment (only if not already set); keys are never displayed
try:
    for _k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_API_VERSION"):
        if _k in st.secrets and not os.environ.get(_k):
            os.environ[_k] = str(st.secrets[_k])
except Exception:  # no secrets file
    pass

from lead_engine.config import load_config  # noqa: E402
from lead_engine.engine import fast_lane, run  # noqa: E402
from lead_engine.llm import LLM  # noqa: E402
from lead_engine.store import Store  # noqa: E402
from ui import about_page, evaluation_page, human_loop_page, lead_engine_page, portal  # noqa: E402


@st.cache_resource
def get_run(as_of: str):
    cfg = load_config(as_of_date=as_of)
    r = run(cfg)
    store = Store(cfg.sqlite_path)
    store.save_decisions(r.decisions, as_of)
    return r, store


@st.cache_resource
def get_llm(as_of: str):
    return LLM(load_config(as_of_date=as_of))


# ------------------------------------------------------------------ sidebar (shared by all pages)
portal.inject_css()
st.sidebar.subheader("Filters and settings")
as_of = st.sidebar.date_input("As-of date", pd.Timestamp("2026-11-03")).isoformat()
r, store = get_run(as_of)
llm = get_llm(as_of)
llm.usage_sink = store.log_usage  # every GPT-4o call is recorded (tokens, latency) for the cost page

dealer_names = {d.dealer_id: d.dealer_name for d in r.decisions}
dealer_choice = st.sidebar.selectbox("Dealer", ["All"] + [f"{k} {v}" for k, v in sorted(dealer_names.items())])
dealer_id = None if dealer_choice == "All" else dealer_choice.split()[0]
user = st.sidebar.text_input("Your name", "Ravi")
role = st.sidebar.selectbox("Your role", ["Service Sales Lead", "Account Manager"])

st.sidebar.divider()
st.sidebar.markdown("**AI (Azure OpenAI GPT-4o)**")
(st.sidebar.success if llm.configured else st.sidebar.warning)(llm.status)
if st.sidebar.button("Test connection"):
    ok, msg = llm.test_connection()
    (st.sidebar.success if ok else st.sidebar.error)(msg)

with st.sidebar.expander("Fast lane demo: inject a Critical alert"):
    fl_asset = st.selectbox("Machine", r.ontology.machine_ids(), index=12)
    fl_sub = st.selectbox("Subsystem", ["Hydraulics", "Cooling", "Engine", "Electrical", "Powertrain"])
    if st.button("Inject and re-evaluate"):
        res = fast_lane(r, fl_asset, fl_sub, f"{fl_sub} critical fault")
        store.save_decisions(res.decisions, as_of)
        st.success(f"{fl_asset} re-evaluated: {res.outcome}")

def reload_engine() -> None:
    """Called after rules are edited: drop the cached run so the next render re-evaluates all machines."""
    get_run.clear()
    get_llm.clear()


with st.sidebar.expander("Share: HTML report"):
    st.caption("One self-contained file with every page, built from the data you see now. Attach it in Teams or email; it opens in any browser, offline.")
    if st.button("Build / refresh report", key="build-report", icon=":material/refresh:"):
        import importlib
        import sys
        from datetime import datetime

        # always build with the latest code and the current rules, approvals and usage
        for name in ("ui.portal", "ui.report_content", "ui.report_export", "ui.report_extras"):
            if name in sys.modules:
                importlib.reload(sys.modules[name])
        from ui.report_export import build_report
        with st.spinner("Building report..."):
            st.session_state["report_html"] = build_report(r, store, llm, user, role)
            st.session_state["report_built"] = datetime.now()
    if "report_html" in st.session_state:
        built = st.session_state["report_built"]
        st.success(f"Built {built:%d %b %Y %H:%M} · {len(st.session_state['report_html']) / 1e6:.1f} MB", icon=":material/check_circle:")
        st.download_button("Download HTML", st.session_state["report_html"].encode("utf-8"),
                           f"DealerPulse_Report_{built:%Y%m%d_%H%M}.html", "text/html", key="dl-report", icon=":material/download:")
        st.caption("Changed rules, approvals or the dealer filter? Click Build / refresh again before downloading.")

ctx = dict(r=r, store=store, llm=llm, dealer_id=dealer_id, dealer_choice=dealer_choice, user=user, role=role,
           reload=reload_engine)

# ------------------------------------------------------------------ pages
pages = [
    st.Page(lambda: about_page.render(ctx), title="About Project", icon=":material/info:", url_path="about", default=True),
    st.Page(lambda: lead_engine_page.render(ctx), title="Lead Engine", icon=":material/leaderboard:", url_path="lead-engine"),
    st.Page(lambda: human_loop_page.render(ctx), title="Human in the Loop", icon=":material/how_to_reg:", url_path="human-in-the-loop"),
    st.Page(lambda: evaluation_page.render(ctx), title="Evaluation and Cost", icon=":material/query_stats:", url_path="evaluation"),
]
nav = st.navigation(pages, position="hidden")
portal.render_header(pages, ctx)
nav.run()
portal.render_footer(ctx)
