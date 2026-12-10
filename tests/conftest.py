"""Shared test helpers."""

import os
from pathlib import Path
import sys

import pytest
import requests

# Ensure PySpark workers can resolve project modules and use the current python environment
_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
if _REPO_ROOT not in os.environ.get("PYTHONPATH", ""):
    os.environ["PYTHONPATH"] = _REPO_ROOT + os.pathsep + os.environ.get("PYTHONPATH", "")
os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
os.environ.setdefault("PYSPARK_DRIVER_PYTHON", sys.executable)


class FakeResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


@pytest.fixture
def fake_get(monkeypatch):
    """Serve a local page instead of the network, recording the URLs asked for."""

    def install(html):
        calls = []

        def fake(url, timeout=None):
            calls.append(url)
            return FakeResponse(html)

        monkeypatch.setattr(requests, "get", fake)
        return calls

    return install
