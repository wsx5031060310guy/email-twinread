"""Bounded property tests of the CLI's own input and output contracts."""

import json
import io
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from hypothesis import example, given, settings, strategies as st

from email_twinread import cli


ADDRESS = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",)), max_size=300
)
FILE_LINE = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\r\n"),
    min_size=1,
    max_size=100,
)
LIBS = ("email-validator", "html5")
ENTRY_KEYS = {"input", "status", "accepted", "rejected", "errors", "normalized", "notes"}


def invoke(*args, json_mode=True):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main([*(["--json"] if json_mode else []), "--libs", ",".join(LIBS), *args])
    return code, out.getvalue(), err.getvalue()


@settings(max_examples=45, deadline=None)
@example("\x00\x1b\tuser@example.com\n")
@example("使用者@例子.測試")
@example("x" * 4096 + "@example.com")
@example("null")
@example("NaN")
@example("   ")
@given(ADDRESS)
def test_arbitrary_unicode_has_complete_json_and_documented_exit_code(address):
    code, out, err = invoke("--", address)
    report = json.loads(out)
    assert code in {0, 1, 2, 3}
    assert code in {0, 1}  # Both selected validators are built-in or Python dependencies.
    assert err == ""
    assert set(report) == {"tool", "version", "libraries", "inputs", "patterns", "summary"}
    assert report["tool"] == "email-twinread"
    assert [lib["name"] for lib in report["libraries"]] == list(LIBS)
    assert all(set(lib) == {"name", "status", "version", "reason"} for lib in report["libraries"])
    assert len(report["inputs"]) == 1
    entry = report["inputs"][0]
    assert set(entry) == ENTRY_KEYS
    assert entry["input"] == address
    assert entry["status"] in {"same", "differ"}
    assert set(entry["accepted"] + entry["rejected"]) == set(LIBS)
    assert set(entry["errors"]) == set(entry["rejected"])
    assert set(entry["normalized"]) <= set(entry["accepted"])
    assert report["summary"] == {
        "inputs": 1, "differ": int(entry["status"] == "differ"),
        "exit_code": int(entry["status"] == "differ"),
    }
    assert code == int(entry["status"] == "differ")
    text_code, text_out, text_err = invoke("--", address, json_mode=False)
    assert text_code == code and text_err == ""
    assert f"{report['summary']['differ']} of 1 inputs checked differently." in text_out


@settings(max_examples=40, deadline=None)
@example(["first@example.com", "second@example.com"], ["\r"], True)
@example(["first@example.com", "第二@example.com", "third@example.com"], ["\r\n", "\r"], False)
@example(["\ufeffuser@example.com", "second@example.com"], ["\n"], False)
@given(
    st.lists(FILE_LINE, min_size=1, max_size=4),
    st.lists(st.sampled_from(("\n", "\r\n", "\r")), min_size=1, max_size=3),
    st.booleans(),
)
def test_utf8_file_lines_match_individual_arguments(lines, separators, trailing):
    text = "".join(line + separators[i % len(separators)] for i, line in enumerate(lines[:-1]))
    text += lines[-1] + (separators[(len(lines) - 1) % len(separators)] if trailing else "")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "addresses.txt"
        path.write_bytes(text.encode("utf-8"))
        file_code, file_out, file_err = invoke("--file", str(path))
    args_code, args_out, args_err = invoke("--", *lines)
    assert file_err == args_err == ""
    assert file_code == args_code
    assert json.loads(file_out) == json.loads(args_out)


@settings(max_examples=25, deadline=None)
@given(st.binary(min_size=1, max_size=32).filter(lambda data: not _is_utf8(data)))
def test_invalid_utf8_file_is_usage_error(data):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "invalid.txt"
        path.write_bytes(data)
        code, out, err = invoke("--file", str(path))
    assert code == 3
    assert out == ""
    assert "cannot read --file" in err


def _is_utf8(data):
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True
