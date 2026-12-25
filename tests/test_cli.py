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


def test_help_explains_optional_inputs_and_version(capsys):
    code, out, err = run(capsys, "--help")
    assert code == 0 and err == ""
    assert "[ADDRESS ...]" in out
    assert "email addresses to compare (or use --file)" in out
    assert "at least two" in out
    assert "requires npm" in out
    assert "--version" in out
    assert "show email-twinread version and exit" in out
    assert "Pass ADDRESS, --file PATH, or --install-js" in out
    assert "summary.exit_code" in out
    assert "fewer than 2 validators" in out


def test_version_prints_package_version(capsys):
    code, out, err = run(capsys, "--version")
    assert code == 0 and err == ""
    assert __version__ == "0.2.1"
    assert out == f"email-twinread {__version__}\n"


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
    assert err == ""
    assert out.endswith("1 validator(s) available; at least 2 are needed to compare.\n")
    assert "DIFF" not in out and "SAME" not in out


def test_json_summary_records_actual_exit_code(capsys):
    for address, expected in (("user@example.com", 0), ("a..b@example.com", 1)):
        code, out, err = run(capsys, "--json", "--libs", "email-validator,html5", address)
        assert err == ""
        assert code == expected
        assert json.loads(out)["summary"] == {"inputs": 1, "differ": expected, "exit_code": expected}

    code, out, err = run(capsys, "--json", "--libs", "html5", "a..b@example.com")
    assert code == 2 and err == ""
    report = json.loads(out)
    assert report["summary"] == {"inputs": 1, "differ": 0, "exit_code": 2}
    assert report["inputs"] == []


def test_json_summary_counts_inputs_without_a_comparison(capsys):
    addresses = ("a@b.co", " second@example.com ", "NaN")
    code, out, err = run(capsys, "--json", "--libs", "zod", *addresses)
    report = json.loads(out)
    assert code == 2 and err == ""
    assert report["libraries"][0]["status"] == "ok"
    assert report["inputs"] == []
    assert report["summary"] == {"inputs": 3, "differ": 0, "exit_code": 2}


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("", "--libs is empty"),
        (" ,  ", "--libs is empty"),
        ("zod,NoPe", "unknown validator in --libs: NoPe (known: "),
        ("null", "unknown validator in --libs: null (known: "),
    ],
)
def test_libs_errors_name_bad_value_and_known_validators(capsys, value, message):
    code, out, err = run(capsys, "--libs", value, "user@example.com")
    assert code == 3 and out == ""
    assert err.startswith(f"email-twinread: error: {message}")
    if "known:" in message:
        assert err.endswith("email-validator, pydantic, django, validator, zod, yup, joi, html5)\n")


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
    unavailable = [lib for lib in report["libraries"] if lib["status"] != "ok"]
    if unavailable:
        reason = ", ".join(f"{lib['name']}: {lib['reason']}" for lib in unavailable)
        if os.environ.get("CI"):
            pytest.fail(f"validators unavailable on CI: {reason}")
        pytest.skip(f"validators unavailable: {reason}")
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
    assert report["summary"] == {"inputs": 3, "differ": 2, "exit_code": 1}


@pytest.mark.parametrize(
    "address, accepted, codes",
    [
        ("a..b@example.com", ["html5"], ["dot_placement"]),
        (".user+tag@example.com", ["html5"], ["dot_placement"]),
        ("user+tag.@example.com", ["html5"], ["dot_placement"]),
        ("user+tag@example.com", ["email-validator", "pydantic", "django", "html5"], []),
        (" .user@example.com", ["html5"], ["whitespace", "dot_placement"]),
        ('"a..b"@example.com', ["django"], ["quoted_local"]),
        ("J..R <user+tag@example.com>", ["pydantic"], ["display_name"]),
    ],
)
def test_dots_and_plus_tags_with_real_validators(capsys, address, accepted, codes):
    code, out, err = run(capsys, "--json", "--libs", "email-validator,pydantic,django,html5", address)
    entry = json.loads(out)["inputs"][0]
    assert err == ""
    assert entry["accepted"] == accepted
    assert [note["code"] for note in entry["notes"]] == codes
    assert code == (1 if entry["rejected"] else 0)


_LONG_DOMAIN = ".".join(["b" * 61] * 3)
_PY = ["email-validator", "pydantic", "django"]


@pytest.mark.parametrize(
    "address, accepted, codes",
    [
        ("a" * 64 + "@example.com", [*_PY, "validator", "zod", "yup", "joi", "html5"], []),
        ("a" * 65 + "@example.com", [*_PY, "zod", "yup", "html5"], ["long_local"]),
        (" " + "a" * 64 + "@example.com", ["pydantic", "html5"], ["whitespace"]),
        ("L" * 70 + " <user@example.com>", ["pydantic"], ["display_name"]),
        # 254 and 255 characters in total
        ("a" * 64 + "@" + _LONG_DOMAIN + ".com", [*_PY, "validator", "zod", "yup", "joi", "html5"], []),
        ("a" * 64 + "@" + _LONG_DOMAIN + ".info", ["django", "zod", "yup", "html5"], ["long_address"]),
        ("user@-example.com", [], []),  # rejected by all: same, so no notes
        ("user@example-.com", ["zod"], ["hyphen_label"]),
        ("user＠example.com", [], []),
        ("user@a＠example.com", ["django"], ["non_ascii", "fullwidth_at"]),
    ],
)
def test_length_hyphen_and_fullwidth_at_with_real_validators(capsys, address, accepted, codes):
    code, out, err = run(capsys, "--json", address)
    report = json.loads(out)
    skipped = [lib["name"] for lib in report["libraries"] if lib["status"] != "ok"]
    if skipped:
        (pytest.fail if os.environ.get("CI") else pytest.skip)(f"validators unavailable: {skipped}")
    entry = report["inputs"][0]
    assert err == ""
    assert entry["accepted"] == accepted
    assert [note["code"] for note in entry["notes"]] == codes
    assert code == (1 if entry["accepted"] and entry["rejected"] else 0)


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


def test_crlf_file_preserves_carriage_return_in_address(capsys, tmp_path):
    path = tmp_path / "list.txt"
    path.write_bytes(b"user@example.com\r\r\n")
    code, out, err = run(capsys, "--json", "--libs", "email-validator,html5", "--file", str(path))
    report = json.loads(out)
    assert err == ""
    assert code == 1
    assert report["inputs"][0]["input"] == "user@example.com\r"
    assert report["inputs"][0]["accepted"] == ["html5"]
    assert report["inputs"][0]["rejected"] == ["email-validator"]
    assert report["inputs"][0]["normalized"] == {"html5": "user@example.com"}


def test_cr_only_file_reads_each_address(capsys, tmp_path):
    path = tmp_path / "list.txt"
    path.write_bytes(b"first@example.com\rsecond@example.com\r")
    code, out, err = run(capsys, "--json", "--libs", "email-validator,html5", "--file", str(path))
    report = json.loads(out)
    assert code == 0 and err == ""
    assert [entry["input"] for entry in report["inputs"]] == ["first@example.com", "second@example.com"]
    assert [entry["accepted"] for entry in report["inputs"]] == [["email-validator", "html5"]] * 2
    assert report["summary"] == {"inputs": 2, "differ": 0, "exit_code": 0}


def test_cr_run_before_crlf_is_kept_as_data(capsys, tmp_path):
    path = tmp_path / "list.txt"
    path.write_bytes(b"user@example.com\r\r\r\nsecond@example.com\r")
    code, out, err = run(capsys, "--json", "--libs", "email-validator,html5", "--file", str(path))
    report = json.loads(out)
    assert err == ""
    assert [entry["input"] for entry in report["inputs"]] == ["user@example.com\r\r", "second@example.com"]
    assert report["summary"]["inputs"] == 2


def test_install_js_failure_leaves_stdout_empty(capsys, monkeypatch):
    monkeypatch.setenv("PATH", "")
    code, out, err = run(capsys, "--install-js", "user@example.com")
    assert code == 3
    assert out == ""
    assert "npm install --prefix" in err
    assert "validator@13.15.35 zod@4.6.7 yup@1.7.1 joi@18.3.2" in err
    assert err.endswith("email-twinread: error: --install-js failed: npm not found\n")


def test_empty_argument_is_checked_but_empty_file_lines_are_skipped(capsys, monkeypatch):
    code, out, err = run(
        capsys, "--json", "--libs", "email-validator,html5", "", "--file", "-",
        stdin="\n\r\n \t \n", monkeypatch=monkeypatch,
    )
    report = json.loads(out)
    assert code == 0 and err == ""
    assert [entry["input"] for entry in report["inputs"]] == ["", " \t "]
    assert [entry["accepted"] for entry in report["inputs"]] == [[], []]
    assert report["summary"] == {"inputs": 2, "differ": 0, "exit_code": 0}


def test_empty_file_without_argument_is_usage_error(capsys, tmp_path):
    path = tmp_path / "empty.txt"
    path.write_text("\n\r\n", encoding="utf-8")
    code, out, err = run(capsys, "--json", "--file", str(path))
    assert code == 3 and out == ""
    assert "no addresses given" in err


def test_invalid_utf8_file_is_usage_error(capsys, tmp_path):
    path = tmp_path / "invalid.txt"
    path.write_bytes(b"user@example.com\n\xff")
    code, out, err = run(capsys, "--json", "--file", str(path))
    assert code == 3 and out == ""
    assert "cannot read --file" in err


def test_unicode_case_and_malformed_addresses_keep_raw_json(capsys):
    inputs = ["USER@EXAMPLE。COM", "user＠example.com", "bad@@example.com", "null", "NaN", "a" * 256 + "@example.com"]
    code, out, err = run(capsys, "--json", "--libs", "email-validator,html5", *inputs)
    report = json.loads(out)
    assert code == 1 and err == ""
    assert [entry["input"] for entry in report["inputs"]] == inputs
    assert [entry["accepted"] for entry in report["inputs"]] == [
        ["email-validator"], [], [], [], [], ["html5"]
    ]
    assert report["inputs"][0]["normalized"] == {"email-validator": "USER@example.com"}
    assert report["inputs"][1]["errors"]["email-validator"].startswith(
        'The email address has the "full-width" at-sign'
    )
    assert report["inputs"][2]["errors"]["html5"] == "does not match the HTML email pattern"
    assert "too long" in report["inputs"][5]["errors"]["email-validator"]
    assert report["summary"] == {"inputs": 6, "differ": 2, "exit_code": 1}


def test_text_output_escapes_unicode_line_separator(capsys):
    code, out, err = run(capsys, "--libs", "email-validator,html5", "user\u2028@example.com")
    assert code == 0 and err == ""
    assert 'SAME  "user\\u2028@example.com"  rejected by all 2' in out
    assert "user\u2028@example.com" not in out


def test_verdict_is_independent_of_timezone(capsys, monkeypatch):
    reports = []
    for zone in ("UTC", "Pacific/Auckland"):
        monkeypatch.setenv("TZ", zone)
        code, out, err = run(capsys, "--json", "--libs", "email-validator,html5", "USER@EXAMPLE。COM")
        assert code == 1 and err == ""
        reports.append(json.loads(out))
    assert reports[0] == reports[1]
    assert reports[0]["inputs"][0]["normalized"] == {"email-validator": "USER@example.com"}


def test_quoted_mixed_case_and_numeric_tld_addresses_are_explained(capsys):
    # input -> (accepted by, normalized, note codes) with the Python validators
    expected = {
        '"john doe"@example.com': ([], {}, []),
        '"john"@Example.COM': (["django"], {}, ["quoted_local"]),
        '"John Doe" <john@Example.COM>': (["pydantic"], {"pydantic": "john@example.com"}, ["display_name"]),
        "User@ExAmPlE.CoM": (
            ["email-validator", "pydantic", "django", "html5"],
            {"email-validator": "User@example.com", "pydantic": "User@example.com"},
            [],
        ),
        " dev@MyApp.TeSt ": (["html5"], {"html5": "dev@MyApp.TeSt"}, ["whitespace", "reserved_domain"]),
        "user@LocalHost": (["html5"], {}, ["no_dot_domain"]),
        "user@localhost": (["django", "html5"], {}, ["no_dot_domain"]),
        "user@example.123": (["html5"], {}, ["numeric_tld"]),
        "user@example.1": (["html5"], {}, ["numeric_tld"]),
        "user@1.2.3.4": (["html5"], {}, ["ip_domain"]),
    }
    code, out, err = run(capsys, "--json", "--libs", "email-validator,pydantic,django,html5", *expected)
    assert code == 1 and err == ""
    assert {
        e["input"]: (e["accepted"], e["normalized"], [n["code"] for n in e["notes"]])
        for e in json.loads(out)["inputs"]
    } == expected


def test_single_label_ip_and_outer_whitespace_addresses_are_explained(capsys):
    # input -> (accepted by, note codes) with the Python validators
    expected = {
        "user@localhost": (["django", "html5"], ["no_dot_domain"]),
        "user@localhost\t": (["html5"], ["whitespace", "no_dot_domain"]),
        "user@[127.0.0.1]": (["django"], ["domain_literal"]),
        "user@[127.0.0.1] ": ([], []),  # rejected by all: same, so no notes
        "user@127.0.0.1 ": (["html5"], ["whitespace", "ip_domain"]),
        "user@example.com\x00": ([], []),
        "\x0b" + "a" * 64 + "@example.com": (["pydantic"], ["whitespace"]),
        "user@example.c\x1f": (["pydantic"], ["whitespace", "one_letter_tld"]),
    }
    code, out, err = run(capsys, "--json", "--libs", "email-validator,pydantic,django,html5", *expected)
    assert code == 1 and err == ""
    assert {
        e["input"]: (e["accepted"], [n["code"] for n in e["notes"]]) for e in json.loads(out)["inputs"]
    } == expected


@pytest.mark.parametrize(
    "address, accepted, codes",
    [
        # outer whitespace and control characters
        ("\tuser@example.com\t", ["pydantic", "html5"], ["whitespace"]),
        ("user@example.com\n", ["html5"], ["whitespace"]),
        ("us\ner@example.com", ["html5"], ["line_break"]),
        ("user@exam\r\nple.com", ["html5"], ["line_break"]),
        ("us\ter@example.com", [], []),  # rejected by all: same, so no notes
        # several "@": outside quotes nobody accepts them
        ("a@b@c.com", [], []),
        ("user@example.com@", [], []),
        ('"a"@b@c.com', [], []),
        ("User <a@b@c.com>", [], []),
        ('"a@b"@c.com', ["django", "validator"], ["quoted_local"]),
        ('"x@y.com <x@y.com>" <user@example.com>', ["pydantic"], ["display_name"]),
        # internationalized domains
        ("user@bücher.de", [*_PY, "validator", "joi"], ["non_ascii"]),
        ("user@xn--bcher-kva.de", [*_PY, "validator", "zod", "yup", "joi", "html5"], []),
        ("user@ｘｎ--bcher-kva.de", [*_PY, "joi"], ["non_ascii", "punycode"]),
        ("dev@myapp.ｔｅｓｔ", ["django"], ["non_ascii", "reserved_domain"]),
        ("user@example.ﬁ", ["email-validator", "pydantic", "joi"], ["non_ascii"]),
        # comments, display names and a dot at the end of the domain
        ("user(note)@example.com", [], []),
        ("Name <a@example.com>", ["pydantic"], ["display_name"]),
        ("Name <a@example.com.>", [], []),
        ("a@example.com.", [], []),
        ("a@example.com。", ["django", "validator"], ["non_ascii", "trailing_dot"]),
        ("dev@myapp.test。", ["django", "validator"], ["non_ascii", "trailing_dot", "reserved_domain"]),
        # nothing before or after the "@", or nothing at all
        ("", ["yup"], ["empty"]),
        ("@", [], []),
        ("@example.com", [], []),
        ("user@", [], []),
        ("jos\u00e9@", [], []),
        # non-ASCII local parts (RFC 6531), alone and with a second "@"
        ("\u7528\u6236@example.com", [*_PY[:2], "validator", "joi"], ["non_ascii"]),
        ("jos\u00e9@@example.com", [], []),
        ("jos\u00e9@b@example.com", [], []),
        ('"\u7528@\u6236"@example.com', ["validator"], ["non_ascii", "quoted_local"]),
        ("us\u00ader@example.com", ["validator", "joi"], ["invisible"]),
        ("\u202auser@example.com", ["validator", "joi"], ["invisible"]),
    ],
)
def test_control_characters_at_signs_and_idn_with_real_validators(capsys, address, accepted, codes):
    code, out, err = run(capsys, "--json", "--", address)
    report = json.loads(out)
    skipped = [lib["name"] for lib in report["libraries"] if lib["status"] != "ok"]
    if skipped:
        (pytest.fail if os.environ.get("CI") else pytest.skip)(f"validators unavailable: {skipped}")
    entry = report["inputs"][0]
    differ = bool(entry["accepted"] and entry["rejected"])
    assert err == ""
    assert entry["accepted"] == accepted
    assert entry["status"] == ("differ" if differ else "same")
    assert [note["code"] for note in entry["notes"]] == codes
    assert code == int(differ)


@pytest.mark.parametrize("line_break", ["\n", "\r", "\r\n"])
def test_line_break_in_ip_domain_is_explained(capsys, line_break):
    code, out, err = run(
        capsys, "--json", "--libs", "email-validator,pydantic,django,html5", f"user@127.0.0.{line_break}1"
    )
    entry = json.loads(out)["inputs"][0]
    assert code == 1 and err == ""
    assert entry["accepted"] == ["html5"]
    assert entry["normalized"] == {"html5": "user@127.0.0.1"}
    assert [note["code"] for note in entry["notes"]] == ["line_break", "ip_domain"]


@pytest.mark.parametrize("line_break", ["\n", "\r", "\r\n"])
def test_line_break_note_covers_quoted_local_part(capsys, line_break):
    code, out, err = run(capsys, "--json", f'"a{line_break}b"@example.com')
    report = json.loads(out)
    skipped = [lib["name"] for lib in report["libraries"] if lib["status"] != "ok"]
    if skipped:
        (pytest.fail if os.environ.get("CI") else pytest.skip)(f"validators unavailable: {skipped}")
    entry = report["inputs"][0]
    assert code == 1 and err == ""
    assert entry["accepted"] == ["validator"]  # and not html5, although browsers remove the line break
    notes = {note["code"]: note["text"] for note in entry["notes"]}
    assert list(notes) == ["line_break", "quoted_local"]
    assert "validator.js accepts it in a quoted local part" in notes["line_break"]
