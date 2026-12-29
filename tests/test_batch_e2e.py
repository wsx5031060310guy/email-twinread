"""End-to-end batch contracts across all eight validators and both input paths."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
LIBS = ("email-validator", "pydantic", "django", "validator", "zod", "yup", "joi", "html5")
LIB_OPTION = "email-validator,pydantic,django,validator,zod,yup,joi,html5"
ACCEPTED = {"valid": LIBS, "differ": ("yup", "html5"), "invalid": ()}
STATUS = {"valid": "same", "differ": "differ", "invalid": "same"}


def addresses_for(kind, count):
    # Reserved example.com is synthetic; the CLI disables DNS deliverability checks.
    if kind == "valid":
        return [f"member{i}@example.com" for i in range(count)]
    if kind == "differ":
        return [f"member..{i}@example.com" for i in range(count)]
    return [f"member{i}.example.com" for i in range(count)]


@pytest.fixture
def invoke(tmp_path):
    def call(addresses, source, format="json", libs=LIB_OPTION):
        payload = "\n".join(addresses) + "\n"
        if source == "file":
            path = tmp_path / "batch.txt"
            path.write_text(payload, encoding="utf-8")
            source_args = ["--file", str(path)]
            stdin = None
        else:
            source_args = ["--file", "-"]
            stdin = payload
        env = dict(os.environ, XDG_CACHE_HOME=str(tmp_path / "cache"))
        return subprocess.run(
            [sys.executable, "-m", "email_twinread.cli", *source_args,
             "--libs", libs, *(["--json"] if format == "json" else [])],
            cwd=ROOT / "tests", env=env, input=stdin, text=True,
            capture_output=True, timeout=30, check=False,
        )

    return call


def assert_json_report(proc, addresses, kind):
    expected_code = int(kind == "differ")
    assert (proc.returncode, proc.stderr) == (expected_code, "")
    report = json.loads(proc.stdout)
    assert set(report) == {"tool", "version", "libraries", "inputs", "patterns", "summary"}
    assert report["tool"] == "email-twinread"
    assert [lib["name"] for lib in report["libraries"]] == list(LIBS)
    assert all(lib["status"] == "ok" and lib["version"] and lib["reason"] is None
               for lib in report["libraries"])
    assert report["summary"] == {
        "inputs": len(addresses), "differ": len(addresses) * expected_code, "exit_code": expected_code,
    }
    assert len(report["inputs"]) == len(addresses)
    for address, entry in zip(addresses, report["inputs"], strict=True):
        assert set(entry) == {"input", "status", "accepted", "rejected", "errors", "normalized", "notes"}
        assert entry["input"] == address
        assert entry["status"] == STATUS[kind]
        assert entry["accepted"] == list(ACCEPTED[kind])
        assert entry["rejected"] == [name for name in LIBS if name not in ACCEPTED[kind]]
        assert set(entry["errors"]) == set(entry["rejected"])
        assert all(entry["errors"].values())
        assert entry["normalized"] == {}
        assert [note["code"] for note in entry["notes"]] == (["dot_placement"] if kind == "differ" else [])
    if kind == "differ":
        assert len(report["patterns"]) == 1
        assert report["patterns"][0]["count"] == len(addresses)
        assert report["patterns"][0]["accepted"] == list(ACCEPTED[kind])
    else:
        assert report["patterns"] == []


def assert_text_report(proc, addresses, kind):
    expected_code = int(kind == "differ")
    assert (proc.returncode, proc.stderr) == (expected_code, "")
    lines = proc.stdout.splitlines()
    assert lines[0].startswith("email-twinread ")
    assert lines[1].startswith("checked by: ")
    assert [field.split(" ", 1)[0] for field in lines[1].removeprefix("checked by: ").split(", ")] == list(LIBS)
    assert lines[2] == "skipped: none"
    verdict = {"valid": "accepted by all 8", "differ": "accepted by 2 of 8", "invalid": "rejected by all 8"}[kind]
    prefix = "DIFF" if kind == "differ" else "SAME"
    assert [line for line in lines if line.startswith(("SAME  ", "DIFF  "))] == [
        f"{prefix}  {address}  {verdict}" for address in addresses
    ]
    assert ("patterns among inputs checked differently:" in lines) == (kind == "differ")
    if kind == "differ":
        assert lines.count("  accepted: yup, html5") == len(addresses)
        assert lines.count("  rejected:") == len(addresses)
        for name in LIBS:
            if name not in ACCEPTED[kind]:
                assert sum(line.startswith(f"     {name}: ") for line in lines) == len(addresses)
        assert sum(line.startswith("  note: dot at the start or end") for line in lines) == len(addresses)
        assert f"  {len(addresses)}  accepted only by yup, html5" in lines
    assert lines[-1] == f"{len(addresses) * expected_code} of {len(addresses)} inputs checked differently."


@pytest.mark.parametrize("kind", ["valid", "differ", "invalid"])
@pytest.mark.parametrize("source", ["file", "stdin"])
@pytest.mark.parametrize("format", ["json", "text"])
def test_batch_matrix(invoke, kind, source, format):
    addresses = addresses_for(kind, 60)
    result = invoke(addresses, source, format)
    if format == "json":
        assert_json_report(result, addresses, kind)
    else:
        assert_text_report(result, addresses, kind)


@pytest.mark.parametrize("format", ["json", "text"])
def test_large_mixed_batch_is_complete_and_byte_deterministic(invoke, format):
    addresses = [address for i in range(120) for address in (
        f"member{i}@example.com", f"member..{i}@example.com", f"member{i}.example.com"
    )]
    file_first = invoke(addresses, "file", format)
    file_second = invoke(addresses, "file", format)
    stdin = invoke(addresses, "stdin", format)
    assert (file_first.returncode, file_first.stdout, file_first.stderr) == (
        file_second.returncode, file_second.stdout, file_second.stderr
    ) == (stdin.returncode, stdin.stdout, stdin.stderr)
    assert file_first.returncode == 1 and file_first.stderr == ""
    if format == "json":
        report = json.loads(file_first.stdout)
        assert report["summary"] == {"inputs": 360, "differ": 120, "exit_code": 1}
        assert [entry["input"] for entry in report["inputs"]] == addresses
        assert [entry["status"] for entry in report["inputs"]] == ["same", "differ", "same"] * 120
        assert report["patterns"][0]["count"] == 120
    else:
        markers = [line for line in file_first.stdout.splitlines() if line.startswith(("SAME  ", "DIFF  "))]
        assert markers == [
            f"SAME  member{i}@example.com  accepted by all 8" if offset == 0 else
            f"DIFF  member..{i}@example.com  accepted by 2 of 8" if offset == 1 else
            f"SAME  member{i}.example.com  rejected by all 8"
            for i in range(120) for offset in range(3)
        ]
        assert file_first.stdout.endswith("120 of 360 inputs checked differently.\n")


@pytest.mark.parametrize("source", ["file", "stdin"])
@pytest.mark.parametrize("format", ["json", "text"])
def test_too_few_validators_in_batch_exits_two(invoke, source, format):
    result = invoke(addresses_for("differ", 3), source, format, libs="html5")
    assert result.returncode == 2 and result.stderr == ""
    if format == "json":
        report = json.loads(result.stdout)
        assert report["summary"] == {"inputs": 3, "differ": 0, "exit_code": 2}
        assert report["inputs"] == []
    else:
        assert result.stdout.endswith("1 validator(s) available; at least 2 are needed to compare.\n")


@pytest.mark.parametrize("source", ["file", "stdin"])
def test_empty_batch_exits_three_without_report(invoke, source):
    result = invoke(["", ""], source)
    assert result.returncode == 3 and result.stdout == ""
    assert "no addresses given" in result.stderr


@pytest.mark.parametrize("source", ["file", "stdin"])
def test_readme_stdin_batch_example_matches_actual_output(invoke, source):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    sample = re.search(r"Create the sample file.*?```sh\n(.*?)\n```", readme, re.S)
    example = re.search(r"\$ email-twinread --file - < members\.txt \| tail -n 9\n(.*?)\n```", readme, re.S)
    assert sample and example
    addresses = re.findall(r"(?m)^  '([^']*)'", sample.group(1))
    assert len(addresses) == 10 and addresses[2].startswith(" ") and addresses[7].endswith(" ")
    result = invoke(addresses, source, "text")
    assert result.returncode == 1 and result.stderr == ""
    assert result.stdout.splitlines()[-9:] == example.group(1).splitlines()
