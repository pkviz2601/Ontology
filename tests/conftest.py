import os
import sys
from pathlib import Path

os.environ["LEAD_ENGINE_RULES_FILE"] = ""  # tests always use config.yaml defaults, never dashboard edits

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lead_engine.config import load_config  # noqa: E402
from lead_engine.engine import run  # noqa: E402


@pytest.fixture(scope="session")
def engine_run():
    return run(load_config())
