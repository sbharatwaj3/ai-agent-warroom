import pytest


@pytest.fixture(autouse=True)
def _no_test_touches_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("CRUCIBLE_DB", str(tmp_path / "home" / "crucible.db"))
    monkeypatch.setenv("CRUCIBLE_RUNS", str(tmp_path / "crucible_runs"))
