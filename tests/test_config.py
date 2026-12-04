"""tesserae_settings: defaults, overrides, validation and the example file."""

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import tesserae_settings as tc  # noqa: E402


def test_missing_file_gives_defaults_and_secrets_fallback(tmp_path):
    secrets = types.SimpleNamespace(TESSERAE_URL="http://10.0.0.2:8765", TESSERAE_NAME="Desk")
    cfg, problems = tc.load(str(tmp_path / "nope.py"), fallback=secrets)
    assert problems == []
    assert cfg["SERVER_URL"] == "http://10.0.0.2:8765" and cfg["NAME"] == "Desk"
    assert cfg["LIGHTS"] == "pulse" and cfg["LINGER_S"] == 5
    assert cfg["BUTTONS"]["b"] == "refresh"


def test_file_overrides_win_and_partial_button_maps_merge(tmp_path):
    f = tmp_path / "tesserae_config.py"
    f.write_text(
        'SERVER_URL = "http://10.0.0.9:8765"\n'
        'LIGHTS = "steady"\nLIGHT_LEVEL = 2\nLINGER_S = 15\n'
        'BUTTONS = {"up": None, "a": "page:Calendar"}\n'
    )
    secrets = types.SimpleNamespace(TESSERAE_URL="http://10.0.0.2:8765")
    cfg, problems = tc.load(str(f), fallback=secrets)
    assert problems == []
    assert cfg["SERVER_URL"] == "http://10.0.0.9:8765"
    assert cfg["LIGHTS"] == "steady" and cfg["LIGHT_LEVEL"] == 1.0 and cfg["LINGER_S"] == 15
    assert cfg["BUTTONS"] == {"a": "page:Calendar", "b": "refresh", "c": "right",
                              "up": None, "down": "right"}
    # Defaults aren't mutated by an override.
    assert tc.DEFAULTS["BUTTONS"]["up"] == "left"


def test_bad_values_are_reported_and_ignored(tmp_path):
    f = tmp_path / "tesserae_config.py"
    f.write_text('LIGHTS = "disco"\nBUTTONS = {"z": "left"}\nLINGRE_S = 4\nLINGER_S = "soon"\n')
    cfg, problems = tc.load(str(f))
    assert cfg["LIGHTS"] == "pulse" and cfg["LINGER_S"] == 5
    joined = " ".join(problems)
    assert "LIGHTS" in joined and "unknown button z" in joined and "LINGRE_S" in joined


def test_a_syntax_error_never_stops_the_badge(tmp_path):
    f = tmp_path / "tesserae_config.py"
    f.write_text('SERVER_URL = "http://10.0.0.9:8765\n')
    cfg, problems = tc.load(str(f))
    assert cfg == tc.validate({})[0]
    assert problems and problems[0].startswith("tesserae_config.py:")


def test_the_shipped_example_loads_clean():
    cfg, problems = tc.load(str(ROOT / "config" / "tesserae_config.py"))
    assert problems == []
    assert cfg["SERVER_URL"] == "http://192.168.1.20:8765"
