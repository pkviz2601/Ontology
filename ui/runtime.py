"""Everything the pages share: the cached engine run, the store, the LLM, who is acting, and the
sidebar that controls all of it.

This lives apart from `app.py` so that the context can be built outside the entrypoint script -
the page tests render one page at a time against a real context, which is only possible if the
context is a function rather than the top half of a script.

How the screen stays live
-------------------------
The engine is a pure function of (workbook, config, simulated evidence). The cached run is
therefore keyed on a fingerprint of exactly those inputs: `cfg.data_signature()`, the workbook's
modification time and size plus the same for the edited-rules file. Save the workbook in Excel
and the key changes, so the next render re-reads it and every number moves. Nothing polls and
nothing is invalidated by hand.

Simulated alerts are held per session rather than in the shared cache, so one person's demo
injection never changes what another person sees.
"""
from __future__ import annotations

import uuid
from dataclasses import replace
from pathlib import Path

import pandas as pd
import streamlit as st

from lead_engine import source as src
from lead_engine.config import load_config
from lead_engine.engine import evaluate_machine, run
from lead_engine.llm import LLM
from lead_engine.principal import ROLES, Principal
from lead_engine.store import Store

SESSION_KEY = "session_token"       # this browser session's private name for the files it writes
SOURCE_KEY = "data_file_override"   # path of an uploaded / scenario workbook, for this session
INJECTED_KEY = "injected_signals"   # {asset_id: [Signal, ...]} added by the Live Demo page
WATCH_KEY = "watch_seconds"         # auto-refresh interval in seconds, 0 = off
STAMP_KEY = "seen_data_stamp"       # the fingerprint this session last rendered


# ------------------------------------------------------------------ configuration and caching
def session_token() -> str:
    """A private name for this browser session, used for the files it writes.

    Uploads and scenario copies used to be written to one shared name per file name or scenario
    key, in a directory shared by the whole process. Two people demonstrating at once silently
    handed each other their workbooks - and with them another dealer's customer data.
    """
    token = st.session_state.get(SESSION_KEY)
    if not token:
        token = uuid.uuid4().hex[:8]
        st.session_state[SESSION_KEY] = token
    return token


def session_dir(cfg, kind: str) -> Path:
    """Where this session may write a workbook of the given kind."""
    return cfg.work_dir / kind / session_token()


def current_config(as_of: str):
    """Config for this session: the shipped workbook unless this session chose another one."""
    override = st.session_state.get(SOURCE_KEY)
    if override and not Path(override).is_file():
        # The chosen workbook is gone - cleaned up, or on a machine that has since restarted.
        # Forget it here rather than raise, because the control that would clear it lives in a
        # sidebar that is rendered after the run and so would never appear.
        st.session_state.pop(SOURCE_KEY, None)
        override = None
    return load_config(as_of_date=as_of, **({"data_file": override} if override else {}))


# max_entries is deliberate. Each entry holds a whole EngineRun and a Store with its own SQLite
# connections, and the key changes on every workbook save; unbounded, they would all stay
# resident for the life of the server process.
@st.cache_resource(max_entries=4, show_spinner="Reading the workbook and running the rules...")
def get_base_run(as_of: str, data_file: str, stamp: str):
    """One engine run per (as-of date, workbook, workbook contents). `stamp` is the invalidator.

    The Store is given the same identity as its cache key. Every run writes the whole decisions
    table, so without a scope the four live cache entries - two as-of dates, a scenario workbook,
    two sessions - each deleted the others' rows, and whichever one you were looking at could
    approve nothing: its leads were no longer in the table the store checked against.
    """
    cfg = current_config(as_of)
    r = run(cfg)
    store = Store(cfg.sqlite_path, as_of=as_of, require_authenticated=cfg.require_authenticated,
                  scope=f"{as_of}|{stamp}")
    store.save_decisions(r.decisions, as_of, full_run=True)
    return r, store


@st.cache_resource(max_entries=4)
def get_llm(as_of: str, stamp: str):
    return LLM(current_config(as_of))


def session_run(base):
    """The cached run plus this session's simulated alerts, without touching the shared object."""
    injected = st.session_state.get(INJECTED_KEY) or {}
    if not injected:
        return base
    results = dict(base.results)
    for asset_id, signals in injected.items():
        if asset_id in base.results:
            results[asset_id] = evaluate_machine(asset_id, base.ontology, base.cfg, extra_signals=signals)
    return replace(base, results=results, injected={k: list(v) for k, v in injected.items()})


def reload_engine() -> None:
    """Drop every cache so the next render re-reads the workbook and re-evaluates every machine."""
    get_base_run.clear()
    get_llm.clear()
    st.cache_data.clear()


def current_principal(role: str, dealer_id: str | None) -> Principal:
    """Who is acting.

    Behind Streamlit's own authentication the identity is real and `authenticated` is True. With
    no login configured this is an openly-marked demo identity, and `storage.require_authenticated`
    in config.yaml is what stops a real deployment from quietly accepting it.

    The role and the dealer are an authorisation decision, not a preference: BR03 turns on the
    role, and the dealer decides what a principal may approve at all. Under real sign-in they
    come from the identity provider's claims. The sidebar's two boxes are the demo's way of
    standing in for an identity provider, and they are honoured ONLY when there is no sign-in -
    otherwise a signed-in person could promote themselves to account manager from a dropdown and
    the resulting approval would be stamped `authenticated`.
    """
    try:
        who = st.user
        if getattr(who, "is_logged_in", False):
            name = getattr(who, "email", None) or getattr(who, "name", None) or "signed-in user"
            claimed_role = _claim(who, "role") or ""
            claimed_dealer = _claim(who, "dealer") or _claim(who, "dealer_id")
            return Principal(str(name), claimed_role, claimed_dealer, True, "dashboard")
    except Exception:  # st.user is unavailable when no authentication is configured
        pass
    return Principal.demo(st.session_state.get("demo_user", "Ravi"), role, dealer_id, "dashboard")


def _claim(user, name: str):
    """One claim from the signed-in identity, however the provider spells it back."""
    value = getattr(user, name, None)
    if value is None and hasattr(user, "get"):
        try:
            value = user.get(name)
        except Exception:
            value = None
    return str(value).strip() if value not in (None, "") else None


# ------------------------------------------------------------------ sidebar
def _live_data_panel(cfg, reload) -> None:
    modified = cfg.source.modified()
    st.caption(f"**{cfg.source.label}**  \n"
               + (f"last written {modified:%d %b %Y %H:%M}" if modified is not None else "file not found"))

    c1, c2 = st.columns(2)
    if c1.button("Reload now", width="stretch", icon=":material/refresh:",
                 help="Re-read the workbook and re-run every rule."):
        reload()
        st.rerun()
    watch = c2.toggle("Watch file", value=bool(st.session_state.get(WATCH_KEY)),
                      help="Check the workbook every few seconds and refresh the page when it changes.")
    st.session_state[WATCH_KEY] = 3 if watch else 0

    up = st.file_uploader("Use a different workbook", type=["xlsx", "xlsm"],
                          help="Must contain the same 12 sheets. Saved in this session's own folder "
                               "next to the database; neither the shipped workbook nor anyone else's "
                               "session is touched.")
    if up is not None and st.button("Load this workbook", width="stretch", icon=":material/upload_file:"):
        try:
            new = src.save_upload(up.getvalue(), up.name, session_dir(cfg, "uploads"))
            problem = src.check(new)
        except (OSError, src.SourceError) as exc:
            st.error(str(exc))
        else:
            if problem:
                st.error(problem)
            else:
                st.session_state[SOURCE_KEY] = str(new.path)
                reload()
                st.rerun()

    if st.session_state.get(SOURCE_KEY) and st.button("Back to the shipped workbook", width="stretch",
                                                      icon=":material/undo:"):
        st.session_state.pop(SOURCE_KEY, None)
        reload()
        st.rerun()


def _report_panel(r, store, llm, user, role) -> None:
    st.caption("One self-contained file with every page, built from the data you see now. Attach it in Teams "
               "or email; it opens in any browser, offline.")
    if st.button("Build / refresh report", key="build-report", width="stretch", icon=":material/refresh:"):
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
        st.success(f"Built {built:%d %b %Y %H:%M} · {len(st.session_state['report_html']) / 1e6:.1f} MB",
                   icon=":material/check_circle:")
        st.download_button("Download HTML", st.session_state["report_html"].encode("utf-8"),
                           f"DealerPulse_Report_{built:%Y%m%d_%H%M}.html", "text/html",
                           key="dl-report", width="stretch", icon=":material/download:")
        st.caption("Changed rules, approvals or the dealer filter? Build again before downloading.")


def build_context() -> dict:
    """Render the sidebar and return the context every page is given."""
    as_of = st.sidebar.date_input(
        "As-of date", pd.Timestamp("2026-11-03"),
        help="Every rule window is measured from this date. Move it and the whole board is "
             "recalculated as it would have looked then.").isoformat()

    cfg = current_config(as_of)
    stamp = cfg.data_signature()
    try:
        base, store = get_base_run(as_of, str(cfg.data_file), stamp)
    except src.SourceError as exc:
        # An unreadable chosen workbook must not lock the session out of the app. The run happens
        # before the sidebar exists, so the "Back to the shipped workbook" button would never be
        # drawn: fall back here, say so, and carry on with the workbook that is always there.
        if not st.session_state.pop(SOURCE_KEY, None):
            raise
        st.sidebar.error(f"{exc} Falling back to the shipped workbook.", icon=":material/error:")
        cfg = current_config(as_of)
        stamp = cfg.data_signature()
        base, store = get_base_run(as_of, str(cfg.data_file), stamp)
    r = session_run(base)
    llm = get_llm(as_of, stamp)
    llm.usage_sink = store.log_usage  # every GPT-4o call is recorded for the cost page

    dealer_names = {d.dealer_id: d.dealer_name for d in r.decisions}
    dealer_choice = st.sidebar.selectbox("Dealer", ["All"] + [f"{k} {v}" for k, v in sorted(dealer_names.items())])
    dealer_id = None if dealer_choice == "All" else dealer_choice.split()[0]
    user = st.sidebar.text_input("Your name", "Ravi", key="demo_user")
    role = st.sidebar.selectbox("Your role", list(ROLES[:2]),
                                help="Account Manager is the role BR03 requires for an "
                                     "Account-Manager-Only customer. Behind real sign-in this box "
                                     "is ignored: the role comes from the identity provider.")
    principal = current_principal(role, dealer_id)
    if principal.authenticated and principal.role != role:
        st.sidebar.info(f"Signed in as **{principal.describe()}**. The role and dealer above are "
                        "the demo's stand-in for an identity provider and are not used here.",
                        icon=":material/verified_user:")

    st.sidebar.divider()
    with st.sidebar.expander("Live data", icon=":material/sync:"):
        _live_data_panel(cfg, reload_engine)
    with st.sidebar.expander("AI (Azure OpenAI GPT-4o)", icon=":material/smart_toy:"):
        (st.success if llm.configured else st.warning)(llm.status)
        if st.button("Test connection", width="stretch"):
            ok, msg = llm.test_connection()
            (st.success if ok else st.error)(msg)
    with st.sidebar.expander("Share: HTML report", icon=":material/share:"):
        _report_panel(r, store, llm, user, role)

    return dict(r=r, store=store, llm=llm, dealer_id=dealer_id, dealer_choice=dealer_choice,
                user=user, role=role, principal=principal, reload=reload_engine, as_of=as_of,
                stamp=stamp, source=cfg.source, injected_key=INJECTED_KEY, watch_key=WATCH_KEY)


def watch_for_changes(as_of: str, stamp: str) -> None:
    """Poll the workbook on a timer and refresh the page when its fingerprint changes.

    Called last so it never delays the first paint. The fragment stats two files and only forces
    a rerun when something actually changed; the rerun then misses the cache on its own, because
    the fingerprint is part of the cache key.
    """
    interval = st.session_state.get(WATCH_KEY)
    if not interval:
        st.session_state[STAMP_KEY] = stamp
        return

    @st.fragment(run_every=interval)
    def _watch() -> None:
        now = current_config(as_of).data_signature()
        if st.session_state.get(STAMP_KEY) and st.session_state[STAMP_KEY] != now:
            st.session_state[STAMP_KEY] = now
            st.toast("The workbook changed - refreshing", icon=":material/sync:")
            st.rerun()
        st.session_state[STAMP_KEY] = now

    _watch()
