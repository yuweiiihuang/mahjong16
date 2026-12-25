from pathlib import Path

import mahjong16_engine

SOURCES = Path(__file__).resolve().parents[2] / "engine" / "src"


def test_installed_engine_was_built_from_this_checkout():
    """Hand records fingerprint the code by this text, so it must cover every Rust source."""
    texts = {path.name: path.read_text(encoding="utf-8") for path in SOURCES.glob("*.rs")}
    for name, text in texts.items():
        assert text in mahjong16_engine.SOURCE, f"{name} differs; run uv sync --locked"
    assert len(mahjong16_engine.SOURCE) == sum(map(len, texts.values()))
