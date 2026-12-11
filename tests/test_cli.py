"""Exit codes, the two text examples from the spec, JSON shape and input handling."""

import io
import json
import os
from pathlib import Path

import pytest

from email_twinread import __version__, cli

TESTS = Path(__file__).parent

EXAMPLE_ONE = f"""\
email-twinread {__version__}
checked by: <ignored>
skipped: none

DIFF  a..b@example.com  accepted by 2 of 8
  accepted: yup, html5
  rejected:
     email-validator: An email address cannot have two periods in a row.
     pydantic: value is not a valid email address: An email address cannot have two periods in a row.
     django: Enter a valid email address.
     validator: isEmail returned false
     zod: Invalid email address
     joi: "value" must be a valid email
  note: dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it

1 of 1 inputs checked differently.
"""

EXAMPLE_FIVE = f"""\
email-twinread {__version__}
checked by: <ignored>
skipped: none

SAME  USER@EXAMPLE.COM  accepted by all 8
  normalized: USER@example.com (email-validator, pydantic)

DIFF  " user@example.com "  accepted by 2 of 8
  accepted: pydantic, html5
  normalized: user@example.com (pydantic, html5)
  rejected:
     email-validator: The email address contains invalid characters before the @-sign: SPACE.
     django: Enter a valid email address.
     validator: isEmail returned false
     zod: Invalid email address
     yup: this must be a valid email
     joi: "value" must be a valid email
  note: leading or trailing whitespace: some validators trim it before checking, others reject the address

DIFF  a..b@example.com  accepted by 2 of 8
  accepted: yup, html5
  rejected:
     email-validator: An email address cannot have two periods in a row.
     pydantic: value is not a valid email address: An email address cannot have two periods in a row.
     django: Enter a valid email address.
     validator: isEmail returned false
     zod: Invalid email address
     joi: "value" must be a valid email
  note: dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it

DIFF  .user@example.com  accepted by 2 of 8
  accepted: yup, html5
  rejected:
     email-validator: An email address cannot start with a period.
     pydantic: value is not a valid email address: An email address cannot start with a period.
     django: Enter a valid email address.
     validator: isEmail returned false
     zod: Invalid email address
     joi: "value" must be a valid email
  note: dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it

SAME  user@example..com  rejected by all 8

patterns among inputs checked differently:
  2  accepted only by yup, html5
  1  accepted only by pydantic, html5

3 of 5 inputs checked differently.
"""


@pytest.fixture(autouse=True)
def in_tests_dir(monkeypatch, tmp_path):
    # The Node libraries are found from the current folder first; tests/ has them.
    monkeypatch.chdir(TESTS)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def run(capsys, *argv, stdin=None, monkeypatch=None):
    if stdin is not None:
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin.encode("utf-8")), encoding="utf-8"))
    try:
        code = cli.main(list(argv))
    except SystemExit as e:
        code = e.code
    out, err = capsys.readouterr()
    return code, out, err


def require_all_libs(out):
    if "skipped: none" not in out:
        reason = next(line for line in out.splitlines() if line.startswith("skipped:"))
        if os.environ.get("CI"):
            pytest.fail(f"validators unavailable on CI: {reason}")
        pytest.skip(reason)


def mask_checked_by(text):
    return "\n".join("checked by: <ignored>" if line.startswith("checked by: ") else line for line in text.split("\n"))


def test_example_one_address(capsys):
    code, out, _ = run(capsys, "a..b@example.com")
    require_all_libs(out)
    assert code == 1
    assert mask_checked_by(out) == EXAMPLE_ONE


def test_example_five_addresses(capsys):
    code, out, _ = run(
        capsys, "USER@EXAMPLE.COM", " user@example.com ", "a..b@example.com", ".user@example.com", "user@example..com"
    )
    require_all_libs(out)
    assert code == 1
    assert mask_checked_by(out) == EXAMPLE_FIVE


def test_checked_by_line_lists_versions(capsys):
    _, out, _ = run(capsys, "user@example.com")
    require_all_libs(out)
    line = out.splitlines()[1]
    assert line.startswith("checked by: email-validator ")
    assert line.endswith(", joi 18.3.2, html5 (HTML Living Standard)")
    assert "zod 4.6.7" in line


def test_exit_0_when_all_same(capsys):
    code, out, _ = run(capsys, "user@example.com", "user@example..com")
    require_all_libs(out)
    assert code == 0
    assert "SAME  user@example.com  accepted by all 8" in out
    assert "patterns among" not in out
    assert out.endswith("\n0 of 2 inputs checked differently.\n")


def test_exit_2_when_fewer_than_two_validators(capsys):
    code, out, err = run(capsys, "--libs", "html5", "a..b@example.com")
    assert code == 2
    assert "fewer than 2 validators" in err
    assert "DIFF" not in out and "SAME" not in out


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--libs", "zod,nope", "user@example.com"],
        ["--libs", "", "user@example.com"],
        ["--file", "does-not-exist.txt"],
        ["--no-such-option", "user@example.com"],
    ],
)
def test_exit_3_usage_errors(capsys, argv):
    code, out, err = run(capsys, *argv)
    assert code == 3
    assert out == ""
    assert err


def test_libs_runs_only_the_selected(capsys):
    code, out, _ = run(capsys, "--json", "--libs", "zod,pydantic", "dev@myapp.test")
    report = json.loads(out)
    assert [lib["name"] for lib in report["libraries"]] == ["pydantic", "zod"]
    if report["libraries"][1]["status"] != "ok":
        if os.environ.get("CI"):
            pytest.fail(report["libraries"][1]["reason"])
        pytest.skip(report["libraries"][1]["reason"])
    entry = report["inputs"][0]
    assert entry["accepted"] == ["zod"]
    assert entry["rejected"] == ["pydantic"]
    assert entry["errors"] == {
        "pydantic": "value is not a valid email address: The part after the @-sign is a special-use or reserved name that cannot be used with email."
    }
    assert [n["code"] for n in entry["notes"]] == ["reserved_domain"]
    assert code == 1


def test_json_structure(capsys):
    code, out, _ = run(capsys, "--json", "a..b@example.com", " user@example.com ", "user@example..com")
    report = json.loads(out)
    assert [lib["status"] for lib in report["libraries"]] == ["ok"] * 8 or pytest.fail(report["libraries"])
    assert code == 1
    assert report["tool"] == "email-twinread"
    assert report["version"] == __version__
    assert report["libraries"][0] == {"name": "email-validator", "status": "ok", "version": "2.4.0", "reason": None}
    assert report["libraries"][7] == {"name": "html5", "status": "ok", "version": "HTML Living Standard", "reason": None}
    first, second, third = report["inputs"]
    assert first == {
        "input": "a..b@example.com",
        "status": "differ",
        "accepted": ["yup", "html5"],
        "rejected": ["email-validator", "pydantic", "django", "validator", "zod", "joi"],
        "errors": {
            "email-validator": "An email address cannot have two periods in a row.",
            "pydantic": "value is not a valid email address: An email address cannot have two periods in a row.",
            "django": "Enter a valid email address.",
            "validator": "isEmail returned false",
            "zod": "Invalid email address",
            "joi": '"value" must be a valid email',
        },
        "normalized": {},
        "notes": [
            {
                "code": "dot_placement",
                "text": "dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it",
            }
        ],
    }
    assert second["input"] == " user@example.com "  # JSON keeps the raw value
    assert second["normalized"] == {"pydantic": "user@example.com", "html5": "user@example.com"}
    assert third["status"] == "same" and third["notes"] == [] and len(third["errors"]) == 8
    assert report["patterns"] == [
        {"accepted": ["yup", "html5"], "rejected": first["rejected"], "count": 1, "examples": ["a..b@example.com"]},
        {
            "accepted": ["pydantic", "html5"],
            "rejected": ["email-validator", "django", "validator", "zod", "yup", "joi"],
            "count": 1,
            "examples": [" user@example.com "],
        },
    ]
    assert report["summary"] == {"inputs": 3, "differ": 2}


def test_file_from_stdin_keeps_whitespace(capsys, monkeypatch):
    stdin = " user@example.com \r\n\r\n\tuser@example.com\nUSER@EXAMPLE.COM"
    code, out, _ = run(
        capsys, "--json", "--libs", "email-validator,html5", "first@example.com", "--file", "-",
        stdin=stdin, monkeypatch=monkeypatch,
    )
    report = json.loads(out)
    assert [e["input"] for e in report["inputs"]] == [
        "first@example.com",
        " user@example.com ",
        "\tuser@example.com",
        "USER@EXAMPLE.COM",
    ]
    assert report["inputs"][1]["status"] == "differ"
    assert report["inputs"][2]["normalized"] == {"html5": "user@example.com"}
    assert code == 1


def test_file_path(capsys, tmp_path):
    f = tmp_path / "list.txt"
    f.write_bytes("a..b@example.com\r\n\nuser@example.com\n".encode())
    code, out, _ = run(capsys, "--libs", "email-validator,html5", "--file", str(f))
    assert code == 1
    assert "DIFF  a..b@example.com  accepted by 1 of 2" in out
    assert "SAME  user@example.com  accepted by all 2" in out
    assert out.endswith("1 of 2 inputs checked differently.\n")


def test_install_js_failure_leaves_stdout_empty(capsys, monkeypatch):
    monkeypatch.setenv("PATH", "")
    code, out, err = run(capsys, "--install-js", "user@example.com")
    assert code == 3
    assert out == ""
    assert "npm install --prefix" in err
    assert "validator@13.15.35 zod@4.6.7 yup@1.7.1 joi@18.3.2" in err
