import json

import pytest

from domain.scoring.lookup import load_scoring_assets


@pytest.mark.parametrize("text,error", [
    (None, FileNotFoundError),
    ("{", ValueError),
    (json.dumps({"other": {"zimo": 1}, "labels": {}}), ValueError),
    (json.dumps({"zimo": 1, "ting": 2}), ValueError),
])
def test_unusable_tables_are_refused_instead_of_replaced(tmp_path, text, error):
    path = tmp_path / "table.json"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    with pytest.raises(error):
        load_scoring_assets("taiwan_base", str(path))


def test_unknown_profile_is_refused():
    with pytest.raises(FileNotFoundError):
        load_scoring_assets("mj888")
