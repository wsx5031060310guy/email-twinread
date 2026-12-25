# email-twinread

Give one email address (or a whole list) to the validators your frontend and backend actually use, and see which accept it, which reject it and why, and what the accepted ones rewrite it to.

The usual incident is "the form said OK, then the server said invalid", or "we switched validators and some existing members suddenly have invalid addresses". email-twinread runs the same input through eight validators with their default settings and lines up the verdicts:

| Name | What runs |
|---|---|
| `email-validator` | `validate_email(s, check_deliverability=False)` |
| `pydantic` | `TypeAdapter(EmailStr).validate_python(s)` (what a FastAPI `EmailStr` field does) |
| `django` | `django.core.validators.validate_email(s)` |
| `validator` | validator.js `isEmail(s)` |
| `zod` | `z.email()` (zod 4) or `z.string().email()` (zod 3), `safeParse(s)` |
| `yup` | `yup.string().email().validateSync(s)` |
| `joi` | `Joi.string().email().validate(s)` |
| `html5` | the browser's `<input type="email">` rule (see below) |

## Examples

These outputs assume Node.js and npm are installed and `email-twinread --install-js` has been run once (or all four JavaScript libraries are installed in the current folder). With a fresh Python-only install outside such a folder, only four validators run: the first example says `accepted by 1 of 4`, and `skipped:` lists the JavaScript validators.

Two dots in a row: only yup and the browser let it through.

```console
$ email-twinread a..b@example.com
email-twinread 0.2.1
checked by: email-validator 2.4.0, pydantic 2.14.4, django 6.1.4, validator 13.15.35, zod 4.6.7, yup 1.7.1, joi 18.3.2, html5 (HTML Living Standard)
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
```

A `.test` address used as a test account: the frontend validators accept it, the Python backend rejects it.

```console
$ email-twinread dev@myapp.test
email-twinread 0.2.1
checked by: email-validator 2.4.0, pydantic 2.14.4, django 6.1.4, validator 13.15.35, zod 4.6.7, yup 1.7.1, joi 18.3.2, html5 (HTML Living Standard)
skipped: none

DIFF  dev@myapp.test  accepted by 5 of 8
  accepted: django, validator, zod, yup, html5
  rejected:
     email-validator: The part after the @-sign is a special-use or reserved name that cannot be used with email.
     pydantic: value is not a valid email address: The part after the @-sign is a special-use or reserved name that cannot be used with email.
     joi: "value" must be a valid email
  note: reserved domain (.test, .local, .localhost, .invalid, .onion, .arpa): some validators reject it because it cannot receive mail on the internet

1 of 1 inputs checked differently.
```

A zero-width space pasted in by accident (`user\u200b@example.com`). Invisible characters are shown as `\uXXXX` inside quotes. The `printf` writes the three UTF-8 bytes of U+200B, so the command works in bash 3.2, bash 5 and zsh:

```console
$ email-twinread "$(printf 'user\342\200\213@example.com')"
email-twinread 0.2.1
checked by: email-validator 2.4.0, pydantic 2.14.4, django 6.1.4, validator 13.15.35, zod 4.6.7, yup 1.7.1, joi 18.3.2, html5 (HTML Living Standard)
skipped: none

DIFF  "user\u200b@example.com"  accepted by 2 of 8
  accepted: validator, joi
  rejected:
     email-validator: The email address contains unsafe characters: ZERO WIDTH SPACE.
     pydantic: value is not a valid email address: The email address contains unsafe characters: ZERO WIDTH SPACE.
     django: Enter a valid email address.
     zod: Invalid email address
     yup: this must be a valid email
     html5: does not match the HTML email pattern
  note: invisible character (zero-width space or similar), usually pasted in by accident

1 of 1 inputs checked differently.
```

A list, read from stdin. With more than one input, and at least one checked differently, the text report lists the patterns just before its last line: which group of validators accepted how many addresses, so you can see where the differences cluster.

Create the sample file with its leading and trailing spaces preserved:

```sh
printf '%s\n' \
  'alice@example.com' \
  'bob..smith@example.com' \
  ' carol@example.com' \
  'dave@localhost' \
  'erin@example.c' \
  'frank.@example.com' \
  'grace@printer.local' \
  'heidi@example.com ' \
  'ivan@[10.0.0.1]' \
  'judy@example' > members.txt
```

```console
$ cat members.txt
alice@example.com
bob..smith@example.com
 carol@example.com
dave@localhost
erin@example.c
frank.@example.com
grace@printer.local
heidi@example.com 
ivan@[10.0.0.1]
judy@example
$ email-twinread --file - < members.txt | tail -n 9
patterns among inputs checked differently:
  3  accepted only by yup, html5
  2  accepted only by pydantic, html5
  1  accepted only by django, yup, html5
  1  accepted only by email-validator, pydantic, yup, html5
  1  rejected only by email-validator, pydantic, joi
  1  accepted only by django

9 of 10 inputs checked differently.
```

(Two lines of `members.txt` have a leading or trailing space; they are kept as they are, because that is exactly what is being tested.)

## Check a CSV column

`--csv` needs a version newer than 0.2.1. Give the member list as it is and name the column that holds the addresses; commas and line breaks inside quoted fields are handled. For this made-up `members.csv`:

```
id,name,email
1,"Chen, Mei",mei@example.com
2,"Lin, An",a..b@example.com
3,"Wu, Jo"," jo@example.com"
4,"Ho, Kai",
5,"Diaz, Ana",ana@example.org
6,"Lin, An",a..b@example.com
7,"Roy, Sam",sam.example.org
8,"Kim, Lee",lee.@example.com
9,"Test, QA",qa@myapp.test
```

a real run gives (exit code 1):

```console
$ email-twinread --csv members.csv --column email
email-twinread 0.2.1
checked by: email-validator 2.4.0, pydantic 2.14.4, django 6.1.4, validator 13.15.35, zod 4.6.7, yup 1.7.1, joi 18.3.2, html5 (HTML Living Standard)
skipped: none

column email: 9 rows, 1 blank, 7 distinct addresses
  checked differently: 5 rows
  rejected by all 8: 1 row
  accepted by all 8: 2 rows

DIFF  3 rows  accepted by 2 of 8
  accepted: yup, html5
  rejected: email-validator, pydantic, django, validator, zod, joi
  reason (3 rows): dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it
  row 2 (line 3): a..b@example.com  (2 rows in total)
  row 8 (line 9): lee.@example.com

DIFF  1 row  accepted by 2 of 8
  accepted: pydantic, html5
  rejected: email-validator, django, validator, zod, yup, joi
  reason (1 row): leading or trailing whitespace: some validators trim it before checking, others reject the address
  row 3 (line 4): " jo@example.com"

DIFF  1 row  accepted by 5 of 8
  accepted: django, validator, zod, yup, html5
  rejected: email-validator, pydantic, joi
  reason (1 row): reserved domain (.test, .local, .localhost, .invalid, .onion, .arpa): some validators reject it because it cannot receive mail on the internet
  row 9 (line 10): qa@myapp.test

SAME  1 row  rejected by all 8
  reason (1 row): email-validator: An email address must have an @-sign.
  row 7 (line 8): sam.example.org
```

**The output contains addresses from your list.** So do the `--json` report and the `--rows` file. Mask them before you paste any of it into an issue, a chat or another public place.

- The totals come first. Then the rows that at least one validator rejects are grouped by which validators accept them: groups that are checked differently first, larger ones before smaller ones, and the rows rejected by all last. Rows accepted by all are only counted.
- `row` counts data rows from 1, without the header. `line` is the line of the file on which that row starts; the two drift apart when a quoted field contains a line break. Empty lines are not rows.
- Each distinct address is checked once and counted for every row it is on. Addresses are checked exactly as written: `" jo@example.com"` and `"jo@example.com"` are two different addresses. Cells that are empty or hold only whitespace are counted as blank and not checked.
- Each group shows up to 3 reasons and 5 different addresses, each with the first row it is on. An address can have more than one reason. The whole text report is at most 80 lines; if groups are left out, it says how many.
- The file must be UTF-8, with or without a byte order mark. A row that ends before the column, an unknown or repeated column name, a column without addresses, or broken quoting is an error (exit code 3) that says which row, line or name is wrong. Rows with more fields than the header are accepted, so check the examples for values that are not addresses: an unquoted comma in a name shifts the row.

To get every row, not just the examples, write them to a new CSV file:

```sh
email-twinread --csv members.csv --column email --rows problems.csv
```

Its columns are `row`, `line`, `address`, `accepted`, `rejected` and `reason`, with one line for each row that at least one validator rejects; `accepted` is empty if all reject it. The file is UTF-8. An existing file is never overwritten (exit code 3), and no file is written when fewer than two validators are available. To keep a spreadsheet from running a cell as a formula, a `'` is put in front of a cell that starts with `=`, `+`, `-`, `@` (or their fullwidth forms, also after leading whitespace), a tab, a line break, or `'` itself. Remove that one `'` to get the original value back.

Without a header line, give the column's number; `tab` is the separator of a TSV file, and `-` reads stdin:

```sh
email-twinread --csv members.tsv --no-header --column 3 --delimiter tab
cat members.csv | email-twinread --csv - --column email
```

With `--json`, the CSV report has its own shape: `libraries` as usual, `csv` (`column`, `null` with `--no-header`, and `column_number`), `groups` (`status`, `accepted`, `rejected`, `rows`, `distinct_addresses`, `reasons`, `examples`, and `row_numbers` with every row) and `summary` (`rows`, `blank_rows`, `distinct_addresses`, `differ_rows`, `rejected_by_all_rows`, `accepted_by_all_rows`, `exit_code`). When fewer than two validators are available, `groups` is empty and the last three row counts are `null`.

## Install

```console
$ uvx email-twinread 'user@example.com'
```

or `pip install email-twinread`. Python 3.12 or newer. The Python validators (email-validator, pydantic, Django) are installed as dependencies. The JavaScript validators need Node.js and the libraries themselves, either:

- run email-twinread from your project folder: the libraries installed there are found first, so you check the versions you actually ship, or
- run `email-twinread --install-js` once to install pinned versions into a cache folder.

If Node or a library is missing, or Node does not finish within 60 seconds, each affected validator is listed under `skipped:` with the reason and the others still run. Installing the JavaScript libraries with `--install-js` requires npm.

## Options

```text
usage: email-twinread [-h] [--file PATH] [--csv PATH] [--column NAME]
                      [--no-header] [--delimiter CHAR] [--rows PATH]
                      [--libs LIST] [--json] [--install-js] [--version]
                      [ADDRESS ...]
```

Every option is optional, and only `--help` has a short form (`-h`). By default the addresses come from the command line, all eight validators are selected, and the report is text.

- `ADDRESS`: optional when `--file` or `--csv` supplies addresses or `--install-js` runs alone. Otherwise, give at least one address. Put `--` before an address that starts with a hyphen, for example `email-twinread -- -a@example.com`; without it the address is parsed as an option (here: unknown option, exit code 3).
- `--file PATH`: UTF-8 text with one address per line, `-` for stdin. Line endings can be LF, CRLF or CR. Only the line ending is removed; leading and trailing spaces are kept. Empty lines are skipped. Can be combined with ADDRESS arguments (those come first).
- `--csv PATH`: check one column of a CSV file, `-` for stdin. Needs `--column`; cannot be combined with ADDRESS arguments or `--file`. See [Check a CSV column](#check-a-csv-column).
- `--column NAME`: the column's name in the header line, matched exactly. With `--no-header`, its number, counted from 1.
- `--no-header`: the first line of the CSV file is data.
- `--delimiter CHAR`: the CSV field separator: one character, or the word `tab`. The default is a comma.
- `--rows PATH`: write every row of the CSV file that at least one validator rejects to a new CSV file.
- `--libs LIST`: comma-separated validators to run (default: all eight), for example `--libs zod,pydantic` to compare just the two your project uses. The names are the ones in the table at the top, in lowercase; the report always uses that table's order. Select at least two names; selecting only one exits with code 2 because there is nothing to compare. An empty list or an unknown name is a usage error (exit code 3); for an unknown name, the message lists the known names.
- `--json`: print the report as JSON instead of text (raw input values, normalized values, notes, patterns, and the error messages of every rejecting validator, also for addresses rejected by all). As in the text output, only the first line of an error message is kept, up to 200 characters. `summary.exit_code` records the command's exit code (0, 1, or 2); with exit code 3 no report is printed. `summary.inputs` counts supplied addresses even when fewer than two validators are available; in that case, the `inputs` array is empty because no comparison was made. With `--csv` the report has a different shape, described in [Check a CSV column](#check-a-csv-column).
- `--install-js`: install the Node validators into the cache folder (see below); requires npm. If addresses are given too, they are compared after the installation, and the exit code is that of the comparison.
- `--version`: print `email-twinread 0.2.1` and exit with code 0.
- `-h`, `--help`: show the help message and exit with code 0.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | at least 2 validators available, every address got the same verdict from all of them; also a successful standalone `--install-js`, `--help` and `--version` |
| 1 | at least 2 validators available, some address was accepted by some and rejected by others |
| 2 | fewer than 2 validators available, including when `--libs` selects only one or the selected ones are skipped, so there is nothing to compare |
| 3 | usage error: no addresses (including a `--file` with only empty lines), `--file` unreadable or not UTF-8, empty `--libs` or an unknown name in it, unknown option, or option without its value; a `--csv` file or column that cannot be read, or a `--rows` file that already exists or cannot be written; also `--install-js` failed (including missing npm) |

Exit code 0 means the validators agree, including when an address is `rejected by all`; it does not mean the address is valid.
When fewer than two validators are available, text output says how many were available and that at least 2 are needed to compare; this message goes to stdout. In `--json` mode, stdout contains only the report, and stderr stays empty unless `--install-js` is also given.
With exit code 3, the error message goes to stderr and stdout stays empty.

### Reading the output

- `DIFF` lines show how many validators accepted the address, then `accepted:`, `normalized:` (the value an accepting validator handed back, when it differs from the input), the `rejected:` validators with their error messages, and `note:` lines that name the likely cause.
- `SAME ... accepted by all N` and `SAME ... rejected by all N` mean the validators agree. An accepted address can still be followed by `normalized:` lines; error messages for all-rejected addresses are only in `--json`.
- Normalization does not count as a difference, but it matters: email-validator and pydantic lowercase the domain and decode punycode, pydantic and browsers trim spaces. Compare accounts on one normalized form.

## --install-js

Installs `validator@13.15.35 zod@4.6.7 yup@1.7.1 joi@18.3.2` with

```
npm install --prefix <cache> --ignore-scripts --no-audit --no-fund ...
```

into `$XDG_CACHE_HOME/email-twinread/node` (or `~/.cache/email-twinread/node`). `--install-js` requires npm. When run alone, success exits with code 0 and produces no stdout. The command and npm's output go to stderr, so `--install-js --json ADDRESS` still prints clean JSON on stdout. Libraries in the current folder always win over the cache.
If installation fails or takes longer than 120 seconds, the error line uses `email-twinread: error: --install-js failed: ...` on stderr and the command exits with code 3.

## How `html5` is implemented

There is no browser involved. email-twinread implements the HTML Living Standard rule for `<input type="email">`: first the value sanitization algorithm (remove every LF and CR, then strip leading and trailing ASCII whitespace), then a full match against the "valid email address" regular expression from the standard. The sanitized value is what the browser actually submits, so it is reported as the normalized value. On 2026-12-11 this rule agreed with `validity.valid` in Chrome on all 18 addresses tried, including the trimming of leading and trailing spaces.

## Not supported, and why

- DNS, MX or SMTP checks: this compares syntax only, so results are repeatable and offline (`check_deliverability=False`).
- Disposable-address lists and validator options: only default settings are compared, because that is what most forms use.
- Other validators (Angular, class-validator, Laravel, Rails, ...): not in this version.
- Fixing addresses automatically: the tool reports; deciding what is valid is your call.

## Versions change results

Validators change their rules between releases. The `checked by:` line (and `libraries` in JSON) records the version of every validator used in that run; keep it with any result you save, and rerun after upgrading zod, pydantic, Django or the others.

## License

MIT

## Development

Use Python 3.12 or newer and pip 25.1 or newer. From the repository root, install the development dependency group declared in `pyproject.toml`:

```sh
python -m pip install -e . --group dev
```

To run the tests with all JavaScript validators, install their pinned test dependencies with Node.js and npm:

```sh
npm ci --prefix tests --ignore-scripts
python -m pytest -q
```
