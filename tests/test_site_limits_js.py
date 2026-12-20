"""Runs the site-limits tests (tests/site-limits.test.mjs) under pytest.

The SDD site limits and the bot rule run in Vercel Routing Middleware
(middleware.js, lib/site-limits.mjs), which is JavaScript; its tests use Node's
built-in test runner and need nothing installed. Skipped where Node 20+ is not
on PATH.
"""

import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(__file__)
ROOT = os.path.join(HERE, "..")


def _node():
    node = shutil.which("node")
    if not node:
        return None
    try:
        out = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10).stdout
        major = int(out.strip().lstrip("v").split(".")[0])
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return node if major >= 20 else None


@pytest.mark.skipif(_node() is None, reason="Node 20+ not available")
def test_site_limits_js():
    result = subprocess.run(
        [_node(), "--test", os.path.join("tests", "site-limits.test.mjs")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
