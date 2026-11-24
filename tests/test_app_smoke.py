"""The dashboard actually renders.

Every other test exercises the engine. These run Streamlit itself, through its own harness, so a
broken import, a renamed context key or a widget that raises is caught here rather than in front
of an audience. Each page is rendered against a real context built by `ui.runtime`, which is why
that context is a function and not the top half of `app.py`.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parent.parent / "app.py"
PAGES = ["about_page", "lead_engine_page", "human_loop_page", "live_demo_page", "evaluation_page"]


def _render_page(module_name: str) -> None:
    """A one-page Streamlit script: build the real context, render that page, nothing else.

    AppTest re-executes this function's source without its closure, so the page to render has to
    arrive as an argument rather than be captured from the enclosing scope.
    """
    import importlib

    import streamlit as st

    from ui import portal, runtime
    st.set_page_config(layout="wide")
    portal.inject_css()
    ctx = runtime.build_context()
    importlib.import_module(f"ui.{module_name}").render(ctx)


def _page(module_name: str) -> AppTest:
    return AppTest.from_function(_render_page, kwargs={"module_name": module_name}, default_timeout=300)


@pytest.mark.parametrize("module_name", PAGES)
def test_every_page_renders(module_name: str):
    at = _page(module_name).run()
    assert not at.exception, f"{module_name}: {at.exception}"


def test_entrypoint_renders():
    at = AppTest.from_file(str(APP), default_timeout=300).run()
    assert not at.exception, at.exception


def test_sidebar_offers_the_live_data_controls():
    at = AppTest.from_file(str(APP), default_timeout=300).run()
    labels = [w.label for w in at.sidebar.toggle] + [w.label for w in at.sidebar.button]
    assert "Watch file" in labels, labels
    assert "Reload now" in labels, labels


def test_reload_leaves_the_app_renderable():
    at = AppTest.from_file(str(APP), default_timeout=300).run()
    next(b for b in at.sidebar.button if b.label == "Reload now").click().run()
    assert not at.exception, at.exception


def test_live_demo_lists_every_scenario():
    from lead_engine.scenarios import SCENARIOS

    at = _page("live_demo_page").run()
    assert not at.exception, at.exception
    keys = {b.key for b in at.button if b.key}
    for scenario in SCENARIOS:
        assert f"sc-{scenario.key}" in keys, f"{scenario.key} has no Apply button"
