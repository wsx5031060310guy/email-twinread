"""Read one column of a CSV file, sum up its rows by verdict, and write the --rows file."""

import csv
import io
import os
import re
from dataclasses import dataclass, field

EXAMPLES = 5  # rows named in a message, and example addresses per group
FIELD_LIMIT = 2**31 - 1  # the largest csv.field_size_limit that also fits a C long on Windows
ROWS_HEADER = ["row", "line", "address", "accepted", "rejected", "reason"]


class CsvError(ValueError):
    """The column cannot be read; the message says why."""


@dataclass
class Column:
    name: str | None  # None with --no-header
    number: int  # counted from 1
    rows: int = 0  # data rows, blank ones included
    blank_rows: int = 0
    # distinct address -> [(data row, file line it starts on), ...], in order of appearance
    addresses: dict[str, list[tuple[int, int]]] = field(default_factory=dict)


def parse_delimiter(value):
    if value is None:
        return ","
    if value == "tab":
        return "\t"
    if len(value) != 1 or value in '"\r\n':
        raise CsvError(f"--delimiter must be one character other than a quote or a line break, or the word tab: {value!r}")
    return value


def _records(text, delimiter):
    """Return [(line, fields)]: the file line each record starts on. Empty lines are not records."""
    # newline="" keeps line breaks inside quoted fields exactly as they are in the file.
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    old_limit = csv.field_size_limit(FIELD_LIMIT)
    records, line = [], 1
    try:
        for fields in reader:
            if fields:
                records.append((line, fields))
            line = reader.line_num + 1
    except csv.Error as e:
        raise CsvError(f"not valid CSV in the record that starts on line {line}: {e}") from e
    finally:
        csv.field_size_limit(old_limit)
    return records


def _find_column(names, name):
    found = [i for i, title in enumerate(names, 1) if title == name]
    if len(found) == 1:
        return found[0]
    if found:
        raise CsvError(f"column name {name!r} is used more than once (columns {', '.join(map(str, found))}); rename the one to check")
    message = f"no column named {name!r} (columns: {', '.join(map(repr, names))})"
    if re.fullmatch(r"[0-9]+", name):
        message += "; column numbers need --no-header"
    raise CsvError(message)


def read_column(text, column, *, header=True, delimiter=","):
    """Collect the distinct addresses of one column, exactly as written, with the rows each is found on."""
    records = _records(text, delimiter)
    if not records:
        raise CsvError("the file is empty")
    if header:
        result = Column(column, _find_column(records.pop(0)[1], column))
        if not records:
            raise CsvError("no data rows, only a header line")
    else:
        if not re.fullmatch(r"0*[1-9][0-9]{0,8}", column):
            raise CsvError(f"with --no-header, --column must be a column number, counted from 1: {column!r}")
        result = Column(None, int(column))
        widest = max(len(fields) for _, fields in records)
        if widest < result.number:
            raise CsvError(f"there is no column {result.number}: the longest row has {count(widest, 'column')}")

    short = []
    for row, (line, fields) in enumerate(records, 1):
        result.rows += 1
        if len(fields) < result.number:
            short.append(f"row {row} (line {line}) has {count(len(fields), 'column')}")
        elif not fields[result.number - 1].strip():
            result.blank_rows += 1
        else:
            result.addresses.setdefault(fields[result.number - 1], []).append((row, line))
    if short:
        more = f", and {len(short) - EXAMPLES} more" if len(short) > EXAMPLES else ""
        raise CsvError(f"too few columns to have column {result.number} in {count(len(short), 'data row')}: {', '.join(short[:EXAMPLES])}{more}")
    if not result.addresses:
        raise CsvError(f"column {column!r} has no addresses: {count(result.rows, 'data row')}, all blank")
    return result


def count(number, noun):
    plural = "es" if noun.endswith("s") else "s"
    return f"{number} {noun}{'' if number == 1 else plural}"


def reasons(entry):
    """[(note code or None, text)]: the notes, or without any the first rejecting validator's message."""
    if entry["notes"]:
        return [(note["code"], note["text"]) for note in entry["notes"]]
    name = entry["rejected"][0]
    return [(None, f"{name}: {entry['errors'][name]}")]


def group_rows(column, entries):
    """Group the rows that some validator rejects by which validators accept them.

    Groups checked differently come first, larger ones before smaller ones; ties keep file order.
    """
    groups = {}
    for entry in entries:
        if not entry["rejected"]:
            continue
        group = groups.setdefault(tuple(entry["accepted"]), {
            "status": entry["status"],
            "accepted": entry["accepted"],
            "rejected": entry["rejected"],
            "rows": 0,
            "distinct_addresses": 0,
            "reasons": {},
            "examples": [],
            "row_numbers": [],
        })
        found = column.addresses[entry["input"]]
        group["rows"] += len(found)
        group["distinct_addresses"] += 1
        group["row_numbers"] += [row for row, _ in found]
        for code, text in reasons(entry):
            reason = group["reasons"].setdefault(text, {"code": code, "text": text, "rows": 0})
            reason["rows"] += len(found)
        if len(group["examples"]) < EXAMPLES:
            row, line = found[0]
            group["examples"].append({"row": row, "line": line, "address": entry["input"], "rows": len(found)})
    for group in groups.values():
        group["reasons"] = sorted(group["reasons"].values(), key=lambda r: -r["rows"])
        group["row_numbers"].sort()
    return sorted(groups.values(), key=lambda g: (g["status"] != "differ", -g["rows"]))


def spreadsheet_safe(value):
    """Prefix "'" where a spreadsheet could run the cell as a formula.

    A value that already starts with "'" gets one too, so removing one leading "'" always restores the original.
    """
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(tuple("=+-@＝＋－＠'")):
        return "'" + value
    return value


def write_rows(path, column, entries):
    """Write every row that some validator rejects to a new CSV file; never overwrites one."""
    rows = []
    for entry in entries:
        if entry["rejected"]:
            cells = [
                entry["input"],
                ", ".join(entry["accepted"]),
                ", ".join(entry["rejected"]),
                "; ".join(text for _, text in reasons(entry)),
            ]
            cells = [spreadsheet_safe(cell) for cell in cells]
            rows += [[row, line, *cells] for row, line in column.addresses[entry["input"]]]
    rows.sort(key=lambda r: r[0])
    f = open(path, "x", encoding="utf-8", newline="")
    try:
        with f:
            # Everything is quoted: a spreadsheet that splits on semicolons must not cut an address in two.
            writer = csv.writer(f, quoting=csv.QUOTE_ALL)
            writer.writerow(ROWS_HEADER)
            writer.writerows(rows)
    except OSError:
        os.unlink(path)  # created just above, so this only removes our own unfinished file
        raise
