"""A crash outside Python leaves its place in a file, and the next start logs it."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parents[1] / "src")
START = (f"import sys; sys.path.insert(0, {SRC!r}); "
         "from afterglow import applog; applog.setup(); applog.catch_crashes(); ")


@pytest.mark.skipif(sys.platform == "win32", reason="not used on Windows")
def test_a_crash_is_in_the_log_after_the_next_start(tmp_path):
    env = {**os.environ, "AFTERGLOW_HOME": str(tmp_path)}

    def run(code):
        return subprocess.run([sys.executable, "-c", START + code], env=env,
                              capture_output=True, text=True, timeout=60)

    crashed = run("print(applog.path(), flush=True); "
                  "import os, signal; os.kill(os.getpid(), signal.SIGSEGV)")
    assert crashed.returncode != 0 and crashed.stdout, crashed.stderr
    log = crashed.stdout.strip()
    assert "ended in a crash" not in open(log, encoding="utf-8").read()
    assert run("").returncode == 0
    text = open(log, encoding="utf-8").read()
    assert "ended in a crash" in text and "Segmentation fault" in text
    assert run("").returncode == 0                      # told once
    assert open(log, encoding="utf-8").read().count("ended in a crash") == 1
