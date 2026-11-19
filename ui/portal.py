"""Portal chrome for the app: brand, top header with navigation and status chips, and footer.

Rename the product in one place: BRAND below (the HTML report reads it too).
"""
from __future__ import annotations

import html

import streamlit as st

BRAND = {
    "name": "DealerPulse",
    "tagline": "Aftersales Lead Intelligence",
    "byline": "Ontology + Agentic AI · Capstone 1",
    "version": "1.0",
    "accent": "#c53948",
}

LOGO_SVG = (
    '<svg width="44" height="44" viewBox="0 0 44 44" xmlns="http://www.w3.org/2000/svg" aria-label="logo">'
    '<rect width="44" height="44" rx="11" fill="{a}"/>'
    '<path d="M6 24h8l4-11 6 21 5-14 3 4h6" fill="none" stroke="#fff" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
).format(a=BRAND["accent"])

CSS = """
<style>
[data-testid="stDecoration"],footer,[data-testid="stAppDeployButton"],.stAppDeployButton{display:none!important}
/* keep Streamlit's three-dot menu (Settings > theme) visible, floating over the portal header */
header[data-testid="stHeader"]{position:fixed!important;top:0!important;left:0!important;right:0!important;width:100vw!important;height:72px!important;background:transparent!important;z-index:1000002!important;pointer-events:none;display:flex!important;justify-content:flex-end;align-items:center;padding:0 .75rem}
header[data-testid="stHeader"] *{color:#f3f1ee!important}
header[data-testid="stHeader"] [data-testid="stToolbar"]{pointer-events:auto;display:flex!important;visibility:visible!important;position:static!important;width:auto!important}
header[data-testid="stHeader"] [data-testid="stToolbar"] button{background:transparent!important}
[data-testid="stSidebarCollapseButton"],[data-testid="stSidebarCollapsedControl"]{display:none}
.block-container{padding-top:104px!important}
/* full-width site header, fixed to the very top of the window (above the sidebar) */
.st-key-portal-header{position:fixed;top:0;left:0;right:0;width:100vw;height:72px;z-index:1000001;padding:0 4rem 0 2rem;margin:0;display:flex;align-items:center;
  background:linear-gradient(90deg,#272523 0%,#34312e 55%,#4a2c31 100%);border-bottom:3px solid %ACCENT%;box-shadow:0 4px 14px rgba(0,0,0,.14)}
[data-testid="stSidebar"]{top:72px!important;height:calc(100vh - 72px)!important;padding-top:0}
[data-testid="stSidebar"] [data-testid="stSidebarHeader"]{display:none}
[data-testid="stSidebarContent"]{padding-top:8px}
.st-key-portal-header>div{width:100%}
.st-key-portal-header *{color:#f3f1ee}
.brand{display:flex;align-items:center;gap:14px;padding:10px 0}.brand svg{flex:0 0 44px}
.brand .nm{font-size:25px;font-weight:700;letter-spacing:-.3px;line-height:1.15}
.brand .tg{font-size:12px;color:#cfcac4!important;line-height:1.3;margin-top:1px;white-space:nowrap}
.st-key-portal-header a[data-testid="stPageLink-NavLink"]{position:relative;height:69px;align-self:stretch;border-radius:0;padding:0 18px;text-decoration:none;
  display:flex;align-items:center;gap:8px;transition:background .15s}
.st-key-portal-header a[data-testid="stPageLink-NavLink"] *{color:#cfcac4!important;transition:color .15s}
.st-key-portal-header a[data-testid="stPageLink-NavLink"]:hover{background:rgba(255,255,255,.07)}
.st-key-portal-header a[data-testid="stPageLink-NavLink"]:hover *{color:#fff!important}
.st-key-portal-header a[data-testid="stPageLink-NavLink"][aria-current="page"]{background:linear-gradient(180deg,rgba(255,255,255,0) 0%,rgba(255,255,255,.09) 100%)}
.st-key-portal-header a[data-testid="stPageLink-NavLink"][aria-current="page"] *{color:#fff!important}
.st-key-portal-header a[data-testid="stPageLink-NavLink"][aria-current="page"]::after{content:"";position:absolute;left:12px;right:12px;bottom:0;height:3px;background:#fff;border-radius:3px 3px 0 0}
.st-key-portal-header a p{font-size:15px;font-weight:600;margin:0;white-space:nowrap;letter-spacing:.1px}
.st-key-portal-header a span[data-testid="stIconMaterial"]{font-size:21px}
.chips{display:flex;gap:10px;justify-content:flex-end;align-items:center;flex-wrap:nowrap}
.chip{font-size:12px;border:1px solid rgba(255,255,255,.3);border-radius:999px;padding:4px 11px;white-space:nowrap;color:#f3f1ee}
.chip .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:#5cc48a}.chip .dot.off{background:#e8a94a}
.avatar{display:flex;align-items:center;gap:10px;line-height:1.2}.avatar b{font-size:14px}.avatar small{display:block;font-size:11px;color:#cfcac4}
.avatar i{font-style:normal;width:36px;height:36px;border-radius:50%;background:%ACCENT%;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:14px}
.portal-footer{margin-top:48px;padding-top:14px;border-top:1px solid rgba(127,127,127,.25);font-size:12px;color:#81807f;display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px}
</style>
""".replace("%ACCENT%", BRAND["accent"])


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def _initials(name: str) -> str:
    parts = [p for p in name.replace(".", " ").split() if p]
    return ("".join(p[0] for p in parts[:2]) or "U").upper()


def render_header(pages: list, ctx: dict) -> None:
    """Brand on the left, page links in the middle, scope/AI status and the signed-in person on the right."""
    llm, r = ctx["llm"], ctx["r"]
    with st.container(key="portal-header"):
        c1, c2, c3 = st.columns([2.6, 6.6, 2.8], vertical_alignment="center")
        c1.markdown(f'<div class="brand">{LOGO_SVG}<div><div class="nm">{html.escape(BRAND["name"])}</div>'
                    f'<div class="tg">{html.escape(BRAND["tagline"])}</div></div></div>', unsafe_allow_html=True)
        with c2:
            with st.container(horizontal=True, gap="xxsmall", horizontal_alignment="center", wrap=False, vertical_alignment="center"):
                for pg in pages:
                    st.page_link(pg, label=pg.title, icon=pg.icon)
        scope = "All dealers" if not ctx["dealer_id"] else ctx["dealer_choice"].split(" ", 1)[0]
        ai_on = bool(llm.configured)
        c3.markdown(
            f'<div class="chips" title="Scope: {html.escape(scope)}">'
            f'<span class="chip"><span class="dot{"" if ai_on else " off"}"></span>AI {"on" if ai_on else "off"}</span>'
            f'<span class="avatar" title="{html.escape(ctx["role"])}"><i>{html.escape(_initials(ctx["user"]))}</i><span><b>{html.escape(ctx["user"])}</b><small>{html.escape(ctx["role"])}</small></span></span></div>',
            unsafe_allow_html=True)


def render_footer(ctx: dict) -> None:
    st.markdown(f'<div class="portal-footer"><span><b>{html.escape(BRAND["name"])}</b> · {html.escape(BRAND["tagline"])} · {html.escape(BRAND["byline"])}</span>'
                f'<span>All data is fictional training data · data as of {ctx["r"].cfg.as_of:%d %b %Y} · v{BRAND["version"]}</span></div>',
                unsafe_allow_html=True)
