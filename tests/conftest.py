import os
import pytest


@pytest.fixture(autouse=True)
def isolated_exports(tmp_path, monkeypatch):
    monkeypatch.setenv("WEB2MCP_EXPORTS", str(tmp_path / "exports"))
    yield
