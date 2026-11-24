"""DealerPulse - multi-page Streamlit app over the aftersales lead engine.

Run:  streamlit run app.py
Keys: .env (see .env.example) or .streamlit/secrets.toml with the same names.

Pages:  About Project -> Lead Engine -> Human in the Loop -> Live Demo -> Evaluation and Cost

This file is only the entrypoint: page configuration, secrets, navigation. The shared state -
the cached engine run, the store, the LLM, the acting identity and the sidebar that controls
them - lives in `ui/runtime.py`, so a page can be rendered against a real context outside this
script (which is what the page tests do).
"""
from __future__ import annotations

import os

import streamlit as st

st.set_page_config(page_title="DealerPulse · Aftersales Lead Intelligence", page_icon="📈", layout="wide")

# Streamlit secrets -> environment (only if not already set); keys are never displayed
try:
    for _k in ("AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_DEPLOYMENT", "AZURE_OPENAI_API_VERSION"):
        if _k in st.secrets and not os.environ.get(_k):
            os.environ[_k] = str(st.secrets[_k])
except Exception:  # no secrets file
    pass

from ui import (about_page, evaluation_page, human_loop_page, lead_engine_page,  # noqa: E402
                live_demo_page, portal, runtime)

portal.inject_css()
ctx = runtime.build_context()

pages = [
    st.Page(lambda: about_page.render(ctx), title="About Project", icon=":material/info:",
            url_path="about", default=True),
    st.Page(lambda: lead_engine_page.render(ctx), title="Lead Engine", icon=":material/leaderboard:",
            url_path="lead-engine"),
    st.Page(lambda: human_loop_page.render(ctx), title="Human in the Loop", icon=":material/how_to_reg:",
            url_path="human-in-the-loop"),
    st.Page(lambda: live_demo_page.render(ctx), title="Live Demo", icon=":material/play_circle:",
            url_path="live-demo"),
    st.Page(lambda: evaluation_page.render(ctx), title="Evaluation and Cost", icon=":material/query_stats:",
            url_path="evaluation"),
]
nav = st.navigation(pages, position="hidden")
portal.render_header(pages, ctx)
nav.run()
portal.render_footer(ctx)

runtime.watch_for_changes(ctx["as_of"], ctx["stamp"])
