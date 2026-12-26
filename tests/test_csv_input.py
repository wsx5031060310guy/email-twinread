"""--csv: rows and lines, grouping, the --rows file and usage errors."""

import csv
import io
import json
import time

import pytest

from email_twinread import cli

LIBS = ("--libs", "email-validator,pydantic,django,html5")
# csv text -> a..b@example.com is data row 2
MEMBERS = 'id,name,email\n1,"Chen, Mei",mei@example.com\n2,"Lin, An",a..b@example.com\n'


@pytest.fixture
def run(capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)

    def call(data, *argv, column="email", source="list.csv"):
        data = data if isinstance(data, bytes) else data.encode("utf-8")
        if source == "-":
            monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data), encoding="ascii"))
        else:
            (tmp_path / source).write_bytes(data)
        try:
            code = cli.main(["--csv", source, "--column", column, *LIBS, *argv])
        except SystemExit as e:
            code = e.code
        out, err = capsys.readouterr()
        return code, out, err

    return call


def examples(out):
    return [(e["row"], e["line"], e["address"]) for g in json.loads(out)["groups"] for e in g["examples"]]


def test_quoted_comma_in_name_reports_the_right_row(run):
    code, out, err = run(MEMBERS)
    assert (code, err) == (1, "")
    assert "column email: 2 rows, 0 blank, 2 distinct addresses\n  checked differently: 1 row\n" in out
    assert "\n  row 2 (line 3): a..b@example.com\n" in out
    assert "mei@example.com" not in out


@pytest.mark.parametrize(
    ("data", "argv", "column", "expected"),
    [
        ("﻿" + MEMBERS, [], "email", (2, 3)),
        ('﻿"email",id\na..b@example.com,1\n', [], "email", (1, 2)),
        (MEMBERS.replace("\n", "\r\n"), [], "email", (2, 3)),
        (MEMBERS.replace("\n", "\r"), [], "email", (2, 3)),
        (MEMBERS.replace("Chen, Mei", "Chen\nMei"), [], "email", (2, 4)),
        (MEMBERS.replace("Chen, Mei", "Chen\r\n\r\nMei").replace("\n2", "\r\n2"), [], "email", (2, 5)),
        (MEMBERS.replace("\n2", "\n\n2"), [], "email", (2, 4)),  # an empty line is not a row
        ("name\temail\nChen, Mei\ta..b@example.com\n", ["--delimiter", "tab"], "email", (1, 2)),
        ("name;email\nChen, Mei;a..b@example.com", ["--delimiter", ";"], "email", (1, 2)),
        ('"Chen, Mei",mei@example.com\nLin,a..b@example.com\n', ["--no-header"], "2", (2, 2)),
        ("﻿a..b@example.com\n", ["--no-header"], "1", (1, 1)),
    ],
)
def test_row_and_line_numbers(run, data, argv, column, expected):
    for source in ("list.csv", "-"):
        code, out, err = run(data, "--json", *argv, column=column, source=source)
        assert (code, err) == (1, "")
        assert examples(out) == [(*expected, "a..b@example.com")]


@pytest.mark.parametrize(
    ("data", "column", "argv", "message"),
    [
        (MEMBERS, "mail", [], "no column named 'mail' (columns: 'id', 'name', 'email')"),
        (MEMBERS, "3", [], "column numbers need --no-header"),
        ("email,email\na@example.com,b@example.com\n", "email", [], "'email' is used more than once (columns 1, 2)"),
        (MEMBERS, "0", ["--no-header"], "must be a column number, counted from 1: '0'"),
        (MEMBERS, "email", ["--no-header"], "must be a column number, counted from 1: 'email'"),
        (MEMBERS, "4", ["--no-header"], "there is no column 4: the longest row has 3 columns"),
        (MEMBERS + "3,Wu\n", "email", [], "in 1 data row: row 3 (line 4) has 2 columns"),
        ("a,b\nc\n", "2", ["--no-header"], "row 2 (line 2) has 1 column"),
        (MEMBERS.encode() + b"3,\xff,x@example.com\n", "email", [], "not UTF-8"),
        (MEMBERS.encode("utf-16"), "email", [], "not UTF-8"),
        ("", "email", [], "the file is empty"),
        ("﻿\n\n", "email", [], "the file is empty"),
        ("id,email\n", "email", [], "no data rows"),
        ("id,email\n1,\n2,  \n", "email", [], "has no addresses: 2 data rows, all blank"),
        ('id,email\n1,"a@example.com\n', "email", [], "not valid CSV in the record that starts on line 2"),
        (MEMBERS, "email", ["--file", "list.csv"], "cannot be combined"),
        (MEMBERS, "email", ["user@example.com"], "cannot be combined"),
        (MEMBERS, "email", ["--delimiter", ";;"], "--delimiter must be one character"),
        (MEMBERS, "email", ["--delimiter", ""], "--delimiter must be one character"),
        (MEMBERS, "email", ["--rows", "no-such-folder/out.csv"], "cannot write --rows"),
    ],
)
def test_usage_errors(run, data, column, argv, message):
    code, out, err = run(data, *argv, column=column)
    assert (code, out) == (3, "")
    assert message in err


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--csv", "missing.csv", "--column", "email"], "cannot read --csv missing.csv"),
        (["--csv", "missing.csv"], "--csv needs --column"),
        (["user@example.com", "--column", "email"], "need --csv"),
        (["user@example.com", "--no-header"], "need --csv"),
        (["user@example.com", "--rows", "out.csv"], "need --csv"),
    ],
)
def test_option_errors(capsys, monkeypatch, tmp_path, argv, message):
    monkeypatch.chdir(tmp_path)
    assert cli.main(argv) == 3
    out, err = capsys.readouterr()
    assert out == "" and message in err


def test_repeated_address_is_checked_once_and_counted_per_row(run, monkeypatch):
    checked = []
    real_run = cli.run
    monkeypatch.setattr(cli, "run", lambda addresses, libs: checked.append(addresses) or real_run(addresses, libs))
    data = "email\n" + "a..b@example.com\n" * 200 + '" user@example.com"\nuser@example.com\n"  "\n'
    code, out, _ = run(data, "--json")
    report = json.loads(out)
    assert code == 1
    assert checked == [["a..b@example.com", " user@example.com", "user@example.com"]]  # spaces kept
    assert report["summary"] == {
        "rows": 203, "blank_rows": 1, "distinct_addresses": 3,
        "differ_rows": 201, "rejected_by_all_rows": 0, "accepted_by_all_rows": 1, "exit_code": 1,
    }
    dots, space = report["groups"]
    assert dots["accepted"] == ["html5"] and dots["rows"] == 200
    assert dots["row_numbers"] == list(range(1, 201))
    assert dots["reasons"][0]["code"] == "dot_placement" and dots["reasons"][0]["rows"] == 200
    assert dots["examples"] == [{"row": 1, "line": 2, "address": "a..b@example.com", "rows": 200}]
    assert space["accepted"] == ["pydantic", "html5"] and space["row_numbers"] == [201]
    assert "row 1 (line 2): a..b@example.com  (200 rows in total)" in run(data)[1]


def test_text_groups_and_exit_0(run):
    data = "email\n" + "".join(f"u..{i}@example.com\n" for i in range(7)) + "nobody\n"
    code, out, _ = run(data)
    assert code == 1
    assert out.count("  row ") == 6 and "  and 2 more distinct addresses\n" in out
    assert "SAME  1 row  rejected by all 4\n  reason (1 row): email-validator: " in out
    assert "  row 8 (line 9): nobody\n" in out
    code, out, _ = run("email\nuser@example.com\nnobody\n")
    assert code == 0
    assert "  checked differently: 0 rows\n  rejected by all 4: 1 row\n  accepted by all 4: 1 row\n" in out


def test_too_few_validators(run, tmp_path):
    code, out, err = run(MEMBERS, "--libs", "html5", "--rows", "out.csv")
    assert (code, err) == (2, "")
    assert out.endswith("1 validator(s) available; at least 2 are needed to compare.\n")
    assert not (tmp_path / "out.csv").exists()
    report = json.loads(run(MEMBERS, "--libs", "html5", "--json")[1])
    assert report["groups"] == []
    assert report["summary"]["rows"] == 2 and report["summary"]["differ_rows"] is None
    assert report["summary"]["exit_code"] == 2


def test_rows_file(run, tmp_path):
    data = 'email,note\nuser@example.com,\na..b@example.com,"x\ny"\nnobody,\na..b@example.com,\n'
    code, out, err = run(data, "--rows", "out.csv")
    assert (code, err) == (1, "")
    with open(tmp_path / "out.csv", encoding="utf-8", newline="") as f:
        header, *rows = csv.reader(f)
    assert header == ["row", "line", "address", "accepted", "rejected", "reason"]
    assert [r[:4] for r in rows] == [
        ["2", "3", "a..b@example.com", "html5"],
        ["3", "5", "nobody", ""],
        ["4", "6", "a..b@example.com", "html5"],
    ]
    assert rows[0][4] == "email-validator, pydantic, django"
    assert rows[0][5].startswith("dot at the start or end of the local part")
    assert rows[1][5].startswith("email-validator: ")

    before = (tmp_path / "out.csv").read_bytes()
    code, out, err = run(MEMBERS, "--rows", "out.csv")
    assert (code, out) == (3, "") and "already exists" in err
    assert (tmp_path / "out.csv").read_bytes() == before


def test_failed_rows_write_leaves_no_file_and_no_report(run, tmp_path, monkeypatch):
    def full(*args, **kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr("email_twinread.csv_input.csv.writer", full)
    code, out, err = run(MEMBERS, "--rows", "out.csv")
    assert (code, out) == (3, "") and "No space left on device" in err
    assert not (tmp_path / "out.csv").exists()


@pytest.mark.parametrize(
    "address", ["=1+1..@example.com", "+1..x@example.com", "-1..x@example.com", "@example.com", "\t=1@example.com", " =1@example.com", "'x..y@example.com"]
)
def test_rows_file_cells_are_not_formulas(run, tmp_path, address):
    run(f'email\n"{address}"\n', "--rows", "out.csv")
    with open(tmp_path / "out.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[1][2] == "'" + address


def test_formula_like_address_is_quoted_in_rows_file(run, tmp_path):
    from email_twinread.csv_input import spreadsheet_safe

    assert spreadsheet_safe("=1+1@example.com") == "'=1+1@example.com"
    # zod, which needs Node, rejects it as it is; the space makes the Python validators disagree too
    run('email\n"=1+1@example.com "\n', "--rows", "out.csv")
    assert '"\'=1+1@example.com "' in (tmp_path / "out.csv").read_text(encoding="utf-8")


def test_ten_thousand_rows(run):
    odd = ["a..{}@example.com", " u{}@example.com", "u{}@localhost", "nobody{}", "u{}@example.c", "u{}@[10.0.0.1]",
           "u{}@example.123", "x <u{}@example.com>", '""q {}""@example.com', "u{}@bücher.example"]
    lines = [f'"Chen, {i}","{(odd[i // 100 % 10] if i % 100 == 0 else "u{}@example.com").format(i)}"' for i in range(1, 10001)]
    start = time.monotonic()
    code, out, _ = run("name,email\n" + "\n".join(lines) + "\n", "--libs", ",".join(cli.LIBS))
    assert time.monotonic() - start < 60
    assert code == 1
    assert len(out.splitlines()) <= 80
    assert "column email: 10000 rows, 0 blank, 10000 distinct addresses\n" in out


def test_text_report_stays_within_80_lines_with_many_groups():
    def group(i):
        return {
            "status": "differ", "accepted": ["zod"], "rejected": ["joi"], "rows": 9, "distinct_addresses": 9,
            "reasons": [{"code": None, "text": f"r{n}", "rows": 1} for n in range(9)],
            "examples": [{"row": n, "line": n, "address": f"u{i}", "rows": 1} for n in range(5)],
            "row_numbers": [],
        }

    text = cli.render_csv_text({
        "version": "0", "libraries": [], "csv": {"column": "email", "column_number": 1},
        "groups": [group(i) for i in range(20)],
        "summary": {"rows": 180, "blank_rows": 0, "distinct_addresses": 180, "differ_rows": 180,
                    "rejected_by_all_rows": 0, "accepted_by_all_rows": 0},
    })
    shown = text.count("DIFF  9 rows")
    assert len(text.splitlines()) <= 80 and shown >= 4
    assert f"{20 - shown} more groups ({(20 - shown) * 9} rows) not shown" in text
