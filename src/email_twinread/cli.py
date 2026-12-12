"""Command line: argparse, text and JSON output, exit codes."""

import argparse
import io
import json
import re
import sys

from . import __version__
from .compare import build_report, display
from .libs import LIBS, install_js, run

EXIT_SAME, EXIT_DIFFER, EXIT_TOO_FEW, EXIT_USAGE = 0, 1, 2, 3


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
        epilog="Pass ADDRESS, --file PATH, or --install-js. Exit code 0 includes addresses rejected by every validator. With fewer than 2 validators, no comparison is made (exit code 2).",
    )
    p.add_argument("addresses", nargs="*", metavar="ADDRESS", help="email addresses to compare (or use --file)")
    p.add_argument("--file", metavar="PATH", help="one address per line; - reads stdin")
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


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        libs = parse_libs(args.libs)
        addresses = list(args.addresses)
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
