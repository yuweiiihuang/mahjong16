import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_web_and_headless_entry_points_do_not_load_console_ui():
    code = (
        "import sys, app.web, app.session\n"
        "app.session.SessionService\n"
        "print(sorted(m for m in sys.modules if m == 'ui' or m.startswith('ui.')))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "[]"
