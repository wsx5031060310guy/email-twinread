"""Every case in expected.json, every validator: ok, normalized and error must all match."""

import json
import io
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from email_twinread import libs

TESTS = Path(__file__).parent
EXPECTED = json.loads((TESTS / "expected.json").read_text(encoding="utf-8"))
CASES = EXPECTED["cases"]


@pytest.fixture(scope="module")
def checked():
    addresses = [c["input"] for c in CASES]
    libraries, results = libs.run(addresses, js_paths=[TESTS])
    return {lib["name"]: lib for lib in libraries}, results


def _skip_or_fail(reason):
    # On CI every library is installed, so a skip means the search path is broken.
    if os.environ.get("CI"):
        pytest.fail(f"validator unavailable on CI: {reason}")
    pytest.skip(reason)


@pytest.mark.parametrize("lib", libs.LIBS)
def test_versions_match_measurement(checked, lib):
    info = checked[0][lib]
    if info["status"] != "ok":
        _skip_or_fail(f"{lib}: {info['reason']}")
    if lib == "html5":
        assert info["version"] == "HTML Living Standard"
    else:
        assert info["version"] == EXPECTED["versions"][lib]


@pytest.mark.parametrize("lib", libs.LIBS)
@pytest.mark.parametrize("index", range(len(CASES)), ids=[repr(c["input"])[:40] for c in CASES])
def test_case(checked, lib, index):
    info, results = checked
    if info[lib]["status"] != "ok":
        _skip_or_fail(f"{lib}: {info[lib]['reason']}")
    want = CASES[index]["results"][lib]
    got = results[index][lib]
    assert got["ok"] == want["ok"]
    assert got.get("normalized") == want.get("normalized")
    assert got.get("error") == want.get("error")


def test_missing_js_library_is_skipped_with_reason(tmp_path):
    libraries, results = libs.run(["user@example.com"], libs=["zod", "html5"], js_paths=[tmp_path])
    zod = libraries[0]
    if zod["reason"] == "node not found":
        _skip_or_fail("node not found")
    assert zod == {"name": "zod", "status": "skipped", "version": None, "reason": libs.NOT_INSTALLED}
    assert results == [{"html5": {"ok": True, "normalized": None}}]


def test_node_not_found(monkeypatch):
    monkeypatch.setenv("PATH", "")
    libraries, results = libs.run(["user@example.com"], libs=["validator", "joi"], js_paths=[TESTS])
    assert [(lib["name"], lib["status"], lib["reason"]) for lib in libraries] == [
        ("validator", "skipped", "node not found"),
        ("joi", "skipped", "node not found"),
    ]
    assert results == [{}]


def test_html5_sanitizes_before_matching():
    assert libs.check_html5("\tuser@exa\nmple.com\r\n ") == {"ok": True, "normalized": "user@example.com"}
    assert libs.check_html5("user@example.com") == {"ok": True, "normalized": None}
    assert libs.check_html5(" user@example.com") == {"ok": False, "error": "does not match the HTML email pattern"}


def test_html5_sanitizes_form_feed_at_edges():
    assert libs.check_html5("\fuser@example.com\f") == {"ok": True, "normalized": "user@example.com"}


def test_error_is_first_line_at_most_200_chars():
    assert libs.first_line("a\nb") == "a"
    assert libs.first_line("x" * 300) == "x" * 200
    assert libs.first_line("") == ""


def test_cache_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert libs.cache_dir() == tmp_path / "email-twinread" / "node"
    monkeypatch.delenv("XDG_CACHE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert libs.cache_dir() == tmp_path / ".cache" / "email-twinread" / "node"


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ("timeout", "npm install timed out after 120 seconds"),
        ("start", "npm install could not start: unavailable"),
        ("exit", "npm install exited with code 7"),
    ],
)
def test_install_js_failures_use_error_prefix(monkeypatch, tmp_path, failure, message):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(libs.shutil, "which", lambda name: "/fake/npm")

    def failing_npm(*args, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired("npm", 120)
        if failure == "start":
            raise OSError("unavailable")
        return SimpleNamespace(stdout="npm failed\n", returncode=7)

    monkeypatch.setattr(libs.subprocess, "run", failing_npm)
    log = io.StringIO()
    assert libs.install_js(log) is False
    assert log.getvalue().endswith(f"email-twinread: error: --install-js failed: {message}\n")
