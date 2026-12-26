"""Command line: argparse, text and JSON output, exit codes."""

import argparse
import io
import json
import os
import re
import sys

from . import __version__
from .compare import build_report, display
from .csv_input import CsvError, count, group_rows, parse_delimiter, read_column, write_rows
from .libs import LIBS, install_js, run

EXIT_SAME, EXIT_DIFFER, EXIT_TOO_FEW, EXIT_USAGE = 0, 1, 2, 3
CSV_TEXT_LINES = 80  # the longest --csv text report
CSV_REASONS = 3  # reasons shown per group in that report


class UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, f"{self.prog}: error: {message}\n")


def _parser():
    p = _Parser(
        prog="email-twinread",
        description="Check email addresses with several validators and list which accept and which reject them.",
        epilog="Pass ADDRESS, --file PATH, or --install-js; for a CSV file, --csv PATH with --column NAME. Exit code 0 includes addresses rejected by every validator. With fewer than 2 validators, no comparison is made (exit code 2).",
    )
    p.add_argument("addresses", nargs="*", metavar="ADDRESS", help="email addresses to compare (or use --file)")
    p.add_argument("--file", metavar="PATH", help="one address per line; - reads stdin")
    p.add_argument("--csv", metavar="PATH", help="check one column of a CSV file; - reads stdin; needs --column")
    p.add_argument("--column", metavar="NAME", help="the --csv column's exact name, or its number with --no-header")
    p.add_argument("--no-header", action="store_true", help="the --csv file has no header line")
    p.add_argument("--delimiter", metavar="CHAR", help="the --csv field separator: one character, or tab (default: comma)")
    p.add_argument("--rows", metavar="PATH", help="write the --csv rows that any validator rejects to a new CSV file")
    p.add_argument("--libs", metavar="LIST", help="comma-separated validators to run (at least two; empty is an error): " + ",".join(LIBS))
    p.add_argument("--json", action="store_true", help="print the report as JSON (summary.exit_code records the result)")
    p.add_argument("--install-js", action="store_true", help="install Node validators (requires npm) into the cache folder; failure exits 3")
    p.add_argument("--version", action="version", version=f"email-twinread {__version__}", help="show email-twinread version and exit")
    return p


def _split_lines(text):
    # CRs that run up to an LF are data, not line endings (e.g. "address\r\r\n"
    # keeps one CR, "address\r\r\r\n" keeps two); only the final CRLF/LF is removed.
    return [line for line in re.split(r"\r\n|\n|\r(?!\r*\n)", text) if line]


def read_file(path):
    try:
        if path == "-":
            buf = getattr(sys.stdin, "buffer", None)
            if buf is not None:
                text = io.TextIOWrapper(buf, encoding="utf-8", newline="").read()
            else:
                text = sys.stdin.read()
        else:
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise UsageError(f"cannot read --file {path}: {e}") from e
    return _split_lines(text)


def read_csv(args):
    """Return the --csv column, or None without --csv."""
    if args.csv is None:
        if args.column is not None or args.no_header or args.delimiter is not None or args.rows is not None:
            raise UsageError("--column, --no-header, --delimiter and --rows need --csv")
        return None
    if args.addresses or args.file is not None:
        raise UsageError("--csv cannot be combined with ADDRESS arguments or --file")
    if args.column is None:
        raise UsageError("--csv needs --column")
    if args.rows is not None and os.path.lexists(args.rows):  # write_rows checks again when it creates the file
        raise UsageError(f"--rows {args.rows}: the file already exists and is not overwritten")
    try:
        delimiter = parse_delimiter(args.delimiter)
        if args.csv == "-":
            buf = getattr(sys.stdin, "buffer", None)
            data = buf.read() if buf is not None else sys.stdin.read().encode("utf-8")
        else:
            with open(args.csv, "rb") as f:
                data = f.read()
        text = data.decode("utf-8-sig")
        return read_column(text, args.column, header=not args.no_header, delimiter=delimiter)
    except UnicodeDecodeError as e:
        raise UsageError(f"cannot read --csv {args.csv}: not UTF-8: {e}") from e
    except OSError as e:
        raise UsageError(f"cannot read --csv {args.csv}: {e}") from e
    except CsvError as e:
        raise UsageError(f"--csv {args.csv}: {e}") from e


def parse_libs(value):
    if value is None:
        return None
    names = [n.strip() for n in value.split(",") if n.strip()]
    if not names:
        raise UsageError("--libs is empty")
    unknown = [n for n in names if n not in LIBS]
    if unknown:
        raise UsageError(f"unknown validator in --libs: {', '.join(unknown)} (known: {', '.join(LIBS)})")
    return names


def _lib_label(lib):
    if lib["name"] == "html5":
        return f"html5 ({lib['version']})"
    return f"{lib['name']} {lib['version']}"


def _normalized_lines(entry):
    groups = {}
    for name, value in entry["normalized"].items():  # already in standard order
        groups.setdefault(value, []).append(name)
    return [f"  normalized: {display(v)} ({', '.join(names)})" for v, names in groups.items()]


def header_lines(report):
    libs = report["libraries"]
    ok = [lib for lib in libs if lib["status"] == "ok"]
    skipped = [lib for lib in libs if lib["status"] != "ok"]
    return [
        f"email-twinread {report['version']}",
        "checked by: " + (", ".join(_lib_label(lib) for lib in ok) or "none"),
        "skipped: " + (", ".join(f"{lib['name']} ({lib['reason']})" for lib in skipped) or "none"),
    ]


def render_text(report):
    lines = header_lines(report)
    n = sum(lib["status"] == "ok" for lib in report["libraries"])
    for e in report["inputs"]:
        lines.append("")
        addr = display(e["input"])
        if e["status"] == "same":
            verdict = "accepted" if e["accepted"] else "rejected"
            lines.append(f"SAME  {addr}  {verdict} by all {n}")
            lines += _normalized_lines(e)
            continue
        lines.append(f"DIFF  {addr}  accepted by {len(e['accepted'])} of {n}")
        lines.append("  accepted: " + ", ".join(e["accepted"]))
        lines += _normalized_lines(e)
        lines.append("  rejected:")
        lines += [f"     {name}: {e['errors'][name]}" for name in e["rejected"]]
        lines += [f"  note: {note['text']}" for note in e["notes"]]

    summary = report["summary"]
    if summary["inputs"] >= 2 and report["patterns"]:
        lines += ["", "patterns among inputs checked differently:"]
        width = max(len(str(p["count"])) for p in report["patterns"])
        for p in report["patterns"]:
            if len(p["accepted"]) <= len(p["rejected"]):
                label = "accepted only by " + ", ".join(p["accepted"])
            else:
                label = "rejected only by " + ", ".join(p["rejected"])
            lines.append(f"  {p['count']:>{width}}  {label}")
    lines += ["", f"{summary['differ']} of {summary['inputs']} inputs checked differently."]
    return "\n".join(lines) + "\n"


def _csv_group_lines(group, available):
    status = "DIFF" if group["status"] == "differ" else "SAME"
    verdict = f"accepted by {len(group['accepted'])} of {available}" if group["accepted"] else f"rejected by all {available}"
    lines = ["", f"{status}  {count(group['rows'], 'row')}  {verdict}"]
    if group["accepted"]:
        lines.append("  accepted: " + ", ".join(group["accepted"]))
        lines.append("  rejected: " + ", ".join(group["rejected"]))
    for reason in group["reasons"][:CSV_REASONS]:
        lines.append(f"  reason ({count(reason['rows'], 'row')}): {reason['text']}")
    if len(group["reasons"]) > CSV_REASONS:
        lines.append(f"  and {count(len(group['reasons']) - CSV_REASONS, 'more reason')}")
    for e in group["examples"]:
        repeated = f"  ({e['rows']} rows in total)" if e["rows"] > 1 else ""
        lines.append(f"  row {e['row']} (line {e['line']}): {display(e['address'])}{repeated}")
    if group["distinct_addresses"] > len(group["examples"]):
        lines.append(f"  and {count(group['distinct_addresses'] - len(group['examples']), 'more distinct address')}")
    return lines


def render_csv_text(report):
    column, summary = report["csv"], report["summary"]
    available = sum(lib["status"] == "ok" for lib in report["libraries"])
    title = f"column {column['column_number']}" if column["column"] is None else f"column {display(column['column'])}"
    lines = header_lines(report) + [
        "",
        f"{title}: {count(summary['rows'], 'row')}, {summary['blank_rows']} blank, {count(summary['distinct_addresses'], 'distinct address')}",
        f"  checked differently: {count(summary['differ_rows'], 'row')}",
        f"  rejected by all {available}: {count(summary['rejected_by_all_rows'], 'row')}",
        f"  accepted by all {available}: {count(summary['accepted_by_all_rows'], 'row')}",
    ]
    groups = report["groups"]
    for i, group in enumerate(groups):
        block = _csv_group_lines(group, available)
        if len(lines) + len(block) > CSV_TEXT_LINES - 2:  # keep room for the line below
            hidden = groups[i:]
            lines += ["", f"{count(len(hidden), 'more group')} ({count(sum(g['rows'] for g in hidden), 'row')}) not shown; use --json or --rows to get every row."]
            break
        lines += block
    return "\n".join(lines) + "\n"


def run_csv(args, column, libs):
    libraries, results = run(list(column.addresses), libs)
    available = sum(lib["status"] == "ok" for lib in libraries)
    compared = available >= 2
    entries = build_report(__version__, libraries, column.addresses, results)["inputs"] if compared else []
    groups = group_rows(column, entries)
    differ = sum(g["rows"] for g in groups if g["status"] == "differ")
    rejected = sum(g["rows"] for g in groups if g["status"] == "same")
    exit_code = EXIT_TOO_FEW if not compared else EXIT_DIFFER if differ else EXIT_SAME
    report = {
        "tool": "email-twinread",
        "version": __version__,
        "libraries": libraries,
        "csv": {"column": column.name, "column_number": column.number},
        "groups": groups,
        "summary": {
            "rows": column.rows,
            "blank_rows": column.blank_rows,
            "distinct_addresses": len(column.addresses),
            # null without a comparison: 0 would look like a result
            "differ_rows": differ if compared else None,
            "rejected_by_all_rows": rejected if compared else None,
            "accepted_by_all_rows": column.rows - column.blank_rows - differ - rejected if compared else None,
            "exit_code": exit_code,
        },
    }
    if compared and args.rows is not None:
        # Before printing, so that a failure leaves stdout empty.
        try:
            write_rows(args.rows, column, entries)
        except OSError as e:
            print(f"email-twinread: error: cannot write --rows {args.rows}: {e}", file=sys.stderr)
            return EXIT_USAGE
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif compared:
        sys.stdout.write(render_csv_text(report))
    else:
        print("\n".join(header_lines(report)))
        print(f"{available} validator(s) available; at least 2 are needed to compare.")
    return exit_code


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        libs = parse_libs(args.libs)
        column = read_csv(args)
        addresses = list(args.addresses) if column is None else list(column.addresses)
        if args.file is not None:
            addresses += read_file(args.file)
        if not addresses and not args.install_js:
            raise UsageError("no addresses given (pass ADDRESS arguments or --file)")
    except UsageError as e:
        print(f"email-twinread: error: {e}", file=sys.stderr)
        return EXIT_USAGE

    if args.install_js:
        if not install_js(sys.stderr):
            return EXIT_USAGE
        if not addresses:
            return EXIT_SAME

    if column is not None:
        return run_csv(args, column, libs)

    libraries, results = run(addresses, libs)
    available = sum(lib["status"] == "ok" for lib in libraries)
    if available < 2:
        report = build_report(__version__, libraries, [], [])
        report["summary"]["inputs"] = len(addresses)
        report["summary"]["exit_code"] = EXIT_TOO_FEW
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print("\n".join(header_lines(report)))
            print(f"{available} validator(s) available; at least 2 are needed to compare.")
        return EXIT_TOO_FEW

    report = build_report(__version__, libraries, addresses, results)
    exit_code = EXIT_DIFFER if report["summary"]["differ"] else EXIT_SAME
    report["summary"]["exit_code"] = exit_code
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        sys.stdout.write(render_text(report))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
