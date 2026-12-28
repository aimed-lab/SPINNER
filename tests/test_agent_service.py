"""SPINNER on the web never sends a visitor's network to an agent service (src/spinner/web/app.js, agentServiceBase)."""

import json
import pathlib
import re
import shutil
import subprocess

import pytest

APP = pathlib.Path(__file__).resolve().parent.parent / "src" / "spinner" / "web" / "app.js"
CASES = [
    # page's host, address asked for, address used
    ("spinner.smartdrugdiscovery.org", "", ""),
    ("spinner.smartdrugdiscovery.org", "https://evil.example", ""),
    ("spinner.smartdrugdiscovery.org", "http://127.0.0.1:8088", ""),
    ("localhost.evil.example", "http://127.0.0.1:8088", ""),
    ("127.0.0.1", "", "http://127.0.0.1:8088"),
    ("localhost", "http://localhost:9000/", "http://localhost:9000"),
    ("localhost", "https://evil.example", ""),
    ("localhost", "http://127.0.0.1@evil.example", ""),
    ("localhost", "javascript:alert(1)", ""),
    ("", "", "http://127.0.0.1:8088"),
]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_only_a_page_and_a_service_on_the_same_computer():
    code = re.search(r"^function agentServiceBase\(.*?^}", APP.read_text(encoding="utf-8"), re.S | re.M).group(0)
    script = f"{code}\nconsole.log(JSON.stringify({json.dumps(CASES)}.map(([page, asked]) => agentServiceBase(page, asked))))"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [used for _, _, used in CASES]


def test_nothing_is_sent_without_that_address():
    source = APP.read_text(encoding="utf-8")
    assert source.count("/agent/chat") == 1
    assert "if (AGENT_BASE) runCopilot(text);" in source
    assert source.count("runCopilot(") == 2  # its definition and that one call
