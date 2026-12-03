"""End-to-end test of the Streamlit app: five views render and the manual-entry flow saves a labelled row."""
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest

from test_dashboard import write_raw

APP = __import__("pathlib").Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py"
VIEWS = ["1 Data health", "2 Growth by subject", "3 Work explorer", "4 Forecast archive", "5 Manual entry"]


@pytest.fixture
def root(tmp_path, monkeypatch):
    base = write_raw(tmp_path / "data" / "raw", days=22)
    monkeypatch.setenv("BILIMTREND_ROOT", str(tmp_path))
    return tmp_path, base


def test_all_five_views_render_without_error(root):
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert not at.exception
    for v in VIEWS:
        at.sidebar.radio[0].set_value(v).run()
        assert not at.exception, v


def test_manual_entry_flow_saves_with_source_manual(root):
    tmp, base = root
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    at.sidebar.radio[0].set_value("5 Manual entry").run()
    key = next(iter(base))
    at.text_input[0].set_value(key)
    at.text_input[1].set_value("Test title")
    at.text_input[2].set_value("42")
    at.button[0].click().run()
    assert not at.exception and not at.error
    saved = (tmp / "data" / "manual" / "entries.csv").read_text(encoding="utf-8")
    assert "manual" in saved and key in saved and ",42," in saved


def test_manual_entry_bad_count_shows_error_and_saves_nothing(root):
    tmp, base = root
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    at.sidebar.radio[0].set_value("5 Manual entry").run()
    at.text_input[0].set_value(next(iter(base)))
    at.text_input[1].set_value("Test title")
    at.text_input[2].set_value("-3")
    at.button[0].click().run()
    assert at.error and not (tmp / "data" / "manual" / "entries.csv").exists()
