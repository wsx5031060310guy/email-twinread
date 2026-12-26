# email-twinread v1 Specification (2026-12-11)

## One-line summary

Pass the same email address (or a list of addresses) to the validators actually used on the frontend and backend, and list which ones accept it, which ones reject it, the reasons for rejection, and what it gets rewritten to when accepted (normalization).

Users: teams whose frontend and backend use different validators (for example, zod or yup against pydantic or Django), teams migrating or upgrading validators, and coding agents writing code for them. The most common incidents are "the frontend lets it through, and the backend rejects it after submission" and "after switching validators, existing members' addresses suddenly become invalid".

## Scope

**In scope:**
- Command `email-twinread ADDRESS [ADDRESS ...]`, with options:
  - `--file PATH`: one address per line; `-` means stdin. Strip only trailing `\r\n`, not other whitespace (leading and trailing whitespace is itself a case to test); skip empty lines. Can be used together with positional arguments (positional arguments come first).
  - `--libs LIST`: comma-separated; run only the specified validators. A typical use case is comparing only the two used by your own project, such as `--libs zod,pydantic`.
  - `--csv PATH` with `--column NAME`, and optionally `--no-header`, `--delimiter CHAR` and `--rows PATH`: check one column of a CSV file (see "CSV column").
  - `--json`
  - `--install-js`: install the Node libraries into the cache directory (see below).
- Eight validators with fixed names and order (referred to below as "standard order"): `email-validator`, `pydantic`, `django`, `validator`, `zod`, `yup`, `joi`, `html5`.
- Output must include the version of each validator used in that run, because version changes can change validation decisions.

**Out of scope (v1):**
- DNS, MX, and SMTP checks (syntax only). email-validator always uses `check_deliverability=False`.
- Disposable email lists and custom options for each validator (defaults only).
- Other validators such as Angular, class-validator, Laravel, and Rails.
- MCP server and automatic address correction.

## Package

- PyPI name `email-twinread`; import name `email_twinread`; command `email-twinread` (`pyproject.toml` is already written; do not change dependencies or versions).
- `src/` layout, Python `>=3.12` (Django 6 requires 3.12 or higher). Runtime dependencies are only `email-validator`, `pydantic`, and `django`; everything else uses only the standard library.
- Managed with uv: `uv run pytest` must work out of the box. `uv.lock` is already generated; update it only if dependencies change. Expected test values were measured using the versions pinned in `[tool.uv] constraint-dependencies`.
- The version number is written only in `pyproject.toml` (`0.1.0`). `__version__` is read via `importlib.metadata.version("email-twinread")`.
- Files:
  - `src/email_twinread/libs.py`: adapters for the eight validators, availability and version detection, and `--install-js`.
  - `src/email_twinread/js_runner.js`: Node-side script (shipped as package data; already configured in `pyproject.toml`).
  - `src/email_twinread/compare.py`: grouping, notes, pattern statistics, and report data structures.
  - `src/email_twinread/csv_input.py`: reading a CSV column, grouping its rows, and writing the `--rows` file.
  - `src/email_twinread/cli.py`: argparse, text and JSON output, and exit codes.
  - `src/email_twinread/__init__.py`
- Pre-existing files (do not modify):
  - `tests/expected.json`: results measured on 2026-12-11 for 30 addresses across all eight validators (accept or reject, normalized result, error message). Results are identical on Python 3.12 and 3.13.
  - `tests/package.json`, `tests/package-lock.json`: pin the Node libraries for testing to validator 13.15.35, zod 4.6.7, yup 1.7.1, and joi 18.3.2. Install with `npm ci --prefix tests --ignore-scripts`.
  - `.github/workflows/test.yml`, `.github/workflows/publish.yml`, `LICENSE`, `.gitignore`.

## Validators

Each validator produces a **result** for each address:

| Result | Fields |
|---|---|
| Accept | `ok: true`; `normalized`: value returned by the validator, present only when **different** from the input, otherwise `null` |
| Reject | `ok: false`; `error`: first line of the message, at most 200 characters. Addresses are not secrets and may be printed verbatim |

First check whether each validator is available: if available, attach `version`; if unavailable, mark it `skipped` and attach `reason`. The three Python libraries are required dependencies and are only skipped if importing them fails.

| Name | How to validate | `normalized` on accept | `error` on reject | Version |
|---|---|---|---|---|
| `email-validator` | `email_validator.validate_email(s, check_deliverability=False)`; `EmailNotValidError` counts as reject | `.normalized` of the return value | `str(e)` | `importlib.metadata.version("email-validator")` |
| `pydantic` | `TypeAdapter(EmailStr).validate_python(s)` (this is what FastAPI's `EmailStr` field uses); `ValidationError` counts as reject. Construct `TypeAdapter` only once | return value | `e.errors()[0]["msg"]` | `importlib.metadata.version("pydantic")` |
| `django` | `django.core.validators.validate_email(s)`; `ValidationError` counts as reject. Before calling: if `django.conf.settings.configured` is false, run `settings.configure(USE_I18N=False)` (without disabling translation, reading the error message raises `AppRegistryNotReady`) | always `null` | `e.messages[0]` | `importlib.metadata.version("django")` |
| `validator` | Node: `require("validator").isEmail(s)`, default options | always `null` | fixed `isEmail returned false` | library's `package.json` |
| `zod` | Node: if `z.email` exists use `z.email()`, otherwise `z.string().email()` (zod 3); `safeParse(s)` | only when `data` differs from input | `error.issues[0].message` | same as above |
| `yup` | Node: `yup.string().email().validateSync(s)`; throwing an exception counts as reject | only when return value differs from input | `e.message` | same as above |
| `joi` | Node: `Joi.string().email().validate(s)`; having `error` counts as reject | only when `value` differs from input | `error.message` | same as above |
| `html5` | Python implementation of HTML spec `<input type="email">`: first run the spec's value sanitization (remove all `\n` and `\r`, then strip leading and trailing ASCII whitespace: TAB, LF, FF, CR, SPACE), then full-string match with the spec's regex (see below) | only when the sanitized value differs from input (this is the value browsers actually submit) | fixed `does not match the HTML email pattern` | fixed `HTML Living Standard` |

Regular expression for `html5` (HTML Living Standard, valid email address), matched with `re.fullmatch`:

```
[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*
```

Tested 18 addresses in Chrome 158 on 12-11: `<input type="email">`'s `validity.valid` matched this rule on every one, including stripping leading and trailing whitespace first.

### Node side

- Spawn a `node js_runner.js` subprocess (do not use a shell), inheriting the current environment variables. Pass JSON on stdin: list of addresses, JS validators to run, and search paths. Read JSON from stdout: each validator's version and path (or reason it was not found), and the result for each address.
- Finding libraries: `require.resolve(name, {paths: [process.cwd(), <cache-dir>]})`. **The current directory takes priority**, because the version installed in the user's project is the one they actually run. To find the version, walk upward from the resolved file for the first `package.json` whose `name` equals the library name. Tests must be able to point the search path to `tests/`.
- If `node` is not found: all four JS validators are skipped, with reason `node not found`. If a library is not found: reason `not installed (run email-twinread --install-js, or run from a project that has it)`.
- Subprocess timeout is 60 seconds; on timeout, all four are skipped with reason `node timed out`.

### `--install-js`

- Cache directory: `$XDG_CACHE_HOME/email-twinread/node`, or `~/.cache/email-twinread/node` if unset.
- Print the command to be executed first, then run it (without a shell): `npm install --prefix <cache-dir> --ignore-scripts --no-audit --no-fund validator@13.15.35 zod@4.6.7 yup@1.7.1 joi@18.3.2`.
- Both the printed command and npm's output go to stderr; stdout is reserved for the report so `--json` can be parsed directly.
- On success, exit with code 0 if no addresses were given; if addresses were given, proceed to compare them. If `npm` is not found, times out (120 seconds), or installation fails, exit with code 3.

## Comparison

Compare each address independently, considering only available validators (skipped ones do not count).

1. **Grouping**: one group for accept, one group for reject. If both groups have members, the status is `differ`; if only one group has members, the status is `same` (all accept or all reject). Compare only accept vs. reject; normalization results do not affect grouping.
2. **Notes**: attached only when `differ`, based solely on the literal address string. Check every row in the table below, and list all matching ones in table order. Comments (text in parentheses, which may nest, outside quoted strings; an unclosed one is not a comment) are removed before any check except `whitespace`, `line_break`, `invisible` and `non_ascii`. The "local part" is the text of the bare address before the last `@`, and the "domain" is the text after it (`ip_domain` alone uses the domain of the string without comments, without trailing spaces, tabs and form feeds, and without line breaks other than those at its end); in the domain, replace `。` (U+3002), `．` (U+FF0E), and `｡` (U+FF61) with `.` first (IDNA UTS #46 treats these three characters as label separators, and email-validator, pydantic, and joi all accept `user@example。com`); if the address contains no `@` outside comments, check only the first seven rows. For `trailing_dot`, `reserved_domain`, `punycode`, `hyphen_label` and `one_letter_tld`, each label is also normalized with NFKC and lowercased, as IDNA maps fullwidth letters and ligatures (`ｔｅｓｔ` is `test`, `ﬁ` is `fi`). The "bare address" is the address after the `html5` value sanitization and removal of any other leading and trailing whitespace (`str.strip()`, which pydantic applies too), reduced to the part inside `<...>` for the display-name form.

| Code | Condition | Description text |
|---|---|---|
| `empty` | `s == ""` | empty string: some validators leave this case to a separate required check, others reject it |
| `whitespace` | `s != s.strip()` | leading or trailing whitespace: some validators trim it before checking, others reject the address |
| `line_break` | contains `\n` or `\r` after `s.strip()` | line break inside the address: browsers remove it before checking, validator.js accepts it in a quoted local part, others reject the address |
| `display_name` | matches `^(?:\s*".*"\s*\|[^<>]*)<((?:"(?:[^"\\]\|\\.)*"[^<>]*\|[^<>]+)@[^<>]+)>\s*$`, where `.` also matches line breaks (a quoted display name or local part may contain `<`, `>` and `@`) | display-name form "Name <address>": some validators extract the address, others reject the whole string |
| `invisible` | contains any of U+200B, U+200C, U+200D, U+2060, U+FEFF, U+00AD (soft hyphen), or the text direction marks U+200E, U+200F, U+202A to U+202E and U+2066 to U+2069 | invisible character (zero-width space or similar), usually pasted in by accident |
| `non_ascii` | contains a character other than those in the `invisible` row with code point greater than U+007F | non-ASCII characters: internationalized addresses need SMTPUTF8 or IDNA support, and validators differ on both |
| `fullwidth_at` | bare address contains `＠` (U+FF20) | fullwidth at sign (＠, U+FF20): looks like @ but does not separate the local part from the domain |
| `quoted_local` | local part starts with `"` and has no `@` outside quoted strings; a quoted display name (`"John Doe" <john@example.com>`) does not count | quoted local part: allowed by the RFCs, rarely accepted by validators |
| `comment` | contains a comment, and an `@` outside comments | comment in parentheses, like user(note)@example.com: allowed by RFC 5322, rarely accepted by validators |
| `domain_literal` | domain starts with `[` | IP address literal instead of a domain name |
| `ip_domain` | domain matches `^\d{1,3}(\.\d{1,3}){3}$` | IP address without brackets: not a valid domain name, but simple patterns accept it |
| `dot_placement` | local part starts or ends with `.`, or contains `..`; checked after the `html5` value sanitization, ignoring dots inside quoted strings (`"a..b"@example.com`), and, for the display-name form, only on the address inside `<...>` | dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it |
| `trailing_dot` | domain ends with `.`, and without the dots at its end it still contains `.` and its last label is not all ASCII digits; not checked when the domain starts with `[` | dot at the end of the domain: allowed in DNS names, not in email addresses, but some validators accept it, mostly in its non-ASCII forms (like 。) |
| `no_dot_domain` | domain does not contain `.` and does not start with `[` | domain without a dot (like localhost): fine on an intranet, rejected by most server-side validators |
| `reserved_domain` | domain, without dots at its end, contains `.`, and its last label lowercased is one of `arpa`, `invalid`, `local`, `localhost`, `onion`, `test` | reserved domain (.test, .local, .localhost, .invalid, .onion, .arpa): some validators reject it because it cannot receive mail on the internet |
| `punycode` | any label of the domain (split on `.`), lowercased, starts with `xn--` | punycode (IDNA) domain: some validators decode it, others reject the xn-- form |
| `hyphen_label` | any label of the bare address's domain (split on `.`) starts or ends with `-`; not checked when the domain starts with `[` | domain label starting or ending with a hyphen: not allowed in host names, but some patterns accept it |
| `long_local` | local part of the bare address is longer than 64 bytes in UTF-8 | local part longer than 64 characters (counted as UTF-8 bytes), the RFC 5321 limit |
| `long_address` | bare address is longer than 254 bytes in UTF-8 | address longer than 254 characters (counted as UTF-8 bytes), the RFC 5321 limit |
| `one_letter_tld` | domain, without dots at its end, contains `.` and its last label is a single character other than an ASCII digit | one-letter top-level domain: none exist, but pattern-based validators accept it |
| `numeric_tld` | domain contains `.` and does not start with `[`, its last label is all ASCII digits, and the domain is not an `ip_domain` address | all-numeric top-level domain (like example.123): none exist, but pattern-based validators accept it |

3. **Pattern statistics**: group all `differ` addresses by "which validators accepted them" and count how many addresses are in each group. Sorting: larger counts first; ties broken by first appearance in the input. Attach at most 3 example addresses per group (in input order). The purpose is to see at a glance where disagreements cluster when running an entire list.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | At least 2 validators are available, and every address is `same` |
| 1 | At least 2 validators are available, and at least one address is `differ` |
| 2 | Fewer than 2 validators are available; comparison is not possible |
| 3 | Argument error: no addresses given (and no `--install-js`), `--file` cannot be read, `--libs` contains an unrecognized name, a `--csv` or `--rows` error (see "CSV column"), or `--install-js` fails. argparse errors must also return 3, not 2 |

## Output

### Address formatting

In text output, addresses are printed as-is; however, if an address has leading or trailing whitespace, or contains characters in Unicode categories `Cc` or `Cf` (control characters, zero-width spaces, and other invisible characters), wrap it in double quotes instead: escape `Cc` and `Cf` characters as `\uXXXX` (lowercase 4-digit hex), and prepend `\` to `"` and `\`. For example, `" user@example.com "`, `"user​@example.com"`. Normalized values follow the same rule. JSON output always uses raw values.

### Text (default)

`email-twinread a..b@example.com` (when all validators are available):

```
email-twinread 0.1.0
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

`email-twinread USER@EXAMPLE.COM ' user@example.com ' a..b@example.com .user@example.com user@example..com`: separate each address with a blank line; the first is printed as:

```
SAME  USER@EXAMPLE.COM  accepted by all 8
  normalized: USER@example.com (email-validator, pydantic)
```

The DIFF header and accepted lines for the second one are:

```
DIFF  " user@example.com "  accepted by 2 of 8
  accepted: pydantic, html5
  normalized: user@example.com (pydantic, html5)
```

The last one is printed as `SAME  user@example..com  rejected by all 8`, with no error messages underneath (they are in JSON). Ending:

```
patterns among inputs checked differently:
  2  accepted only by yup, html5
  1  accepted only by pydantic, html5

3 of 5 inputs checked differently.
```

- `checked by:` writes each validator as `<name> <version>`, with `html5` written as `html5 (HTML Living Standard)`. The `skipped:` line uses `<name> (<reason>)`, comma-separated; if none, print `none`.
- Order for DIFF: header → `accepted:` (standard order) → `normalized:` (if any) → `rejected:` followed by one line per validator `     <name>: <error>` (standard order) → one line per note `  note: <description text>`.
- `normalized:` uses one line per distinct value: `  normalized: <value> (<validators, standard order>)`; when there are multiple values, order them by the position of each value's first validator in standard order. List only validators that accepted and returned a value different from the input. Also include this on SAME when all accept.
- SAME: when all accept, `SAME  <address>  accepted by all N`; when all reject, `SAME  <address>  rejected by all N`, where N is the number of available validators.
- Pattern statistics: print only when there are at least 2 inputs and at least one `differ`. One line per group: if the number of accepting validators ≤ the number of rejecting validators, write `accepted only by <accepting validators>`, otherwise write `rejected only by <rejecting validators>`; right-align counts to the width of the largest count.
- Final line: `K of M inputs checked differently.`.

### CSV column (`--csv`)

Option names follow `date-twinread`.

- `--csv PATH` (`-` is stdin) requires `--column`, and cannot be combined with positional addresses or `--file`. `--column`, `--no-header`, `--delimiter` and `--rows` without `--csv` are usage errors.
- `--column NAME` must equal exactly one header field. With `--no-header` it is a column number from 1. `--delimiter` is one character (not a quote or line break) or `tab`; default comma.
- Parsing uses the standard `csv` module in strict mode on UTF-8 text; a byte order mark at the start is dropped. LF, CRLF and CR all end a record.
- **Row** numbers count data records from 1; the header and empty lines are not counted. **Line** numbers are the file line on which the record starts, header included.
- Values are passed to the validators exactly as written. A value that is empty after `str.strip()` is blank: counted, not checked. Each distinct value is checked once; every count is in rows unless it says distinct addresses.
- Exit code 3, with empty stdout: file unreadable, not UTF-8, empty, or without data rows; broken quoting; column not found (the message lists the header fields) or its name repeated; column number 0, not a number, or beyond the longest row; any record that ends before the column (the message gives the row and line of the first 5); every value blank; `--rows` file already exists or cannot be written. Otherwise the codes above apply: 1 if any row is `differ`, else 0.
- **Groups**: the rows whose address at least one validator rejects, grouped by the accepting validators. `differ` groups first, then more rows first, ties in file order. The reasons of an address are its notes; without notes, `<name>: <error>` of the first rejecting validator. Reasons are sorted by row count. Examples are the first 5 distinct addresses, each with its first row and line.
- **Text**: the three header lines, then the totals (rows, blank rows, distinct addresses, rows checked differently, rejected by all, accepted by all), then one block per group with at most 3 reasons and 5 examples. At most 80 lines in total: groups that do not fit are replaced by one line with their number and row count.
- **JSON**: `tool`, `version`, `libraries` as below, `csv` (`column`, `column_number`), `groups` (`status`, `accepted`, `rejected`, `rows`, `distinct_addresses`, `reasons` with `code`, `text`, `rows`, `examples` with `row`, `line`, `address`, `rows`, and all `row_numbers`), `summary` (`rows`, `blank_rows`, `distinct_addresses`, `differ_rows`, `rejected_by_all_rows`, `accepted_by_all_rows`, `exit_code`). `code` is `null` for an error message. With exit code 2, `groups` is empty and the three verdict counts are `null`. The JSON of positional addresses and `--file` does not change.
- **`--rows PATH`**: one record per row in the groups, in file order: `row`, `line`, `address`, `accepted`, `rejected`, `reason` (all reasons, joined with `; `). UTF-8, every field quoted. The file is created exclusively (never overwritten) before the report is printed, removed again if writing fails, and not created with exit code 2. A cell gets a leading `'` if it starts with a tab, CR or LF, or if its first character after leading whitespace is `=`, `+`, `-`, `@`, one of their fullwidth forms, or `'` (so that removing one `'` always restores the value).

### JSON (`--json`)

```json
{
  "tool": "email-twinread", "version": "0.1.0",
  "libraries": [{"name": "email-validator", "status": "ok", "version": "2.4.0", "reason": null}],
  "inputs": [{
    "input": "a..b@example.com", "status": "differ",
    "accepted": ["yup", "html5"],
    "rejected": ["email-validator", "pydantic", "django", "validator", "zod", "joi"],
    "errors": {"email-validator": "An email address cannot have two periods in a row."},
    "normalized": {},
    "notes": [{"code": "dot_placement", "text": "..."}]
  }],
  "patterns": [{"accepted": ["yup", "html5"], "rejected": ["email-validator", "..."], "count": 1, "examples": ["a..b@example.com"]}],
  "summary": {"inputs": 1, "differ": 1}
}
```

- `libraries` is in standard order, with `status` set to `ok` or `skipped`. `accepted` and `rejected` are in standard order.
- `errors`: one entry per rejecting validator (including when `same` with all rejecting). `normalized`: only validators that accepted and returned a value different from the input. `notes`: empty array when `same`.
- `patterns` follows the sorting above, and is an empty array when there is no `differ`.

## Tests

- `tests/test_libs.py`: run every validator on every case in `expected.json`, checking that `ok`, `normalized`, and `error` all match exactly. Resolve Node libraries from `tests/`; if `node` or a library is not found, skip with a reason; **when the `CI` environment variable is set, fail instead of skipping** (every library is installed on CI, so a skip means the search path is broken).
- `tests/test_compare.py`: use synthetic data to test grouping, every note type (one matching and one non-matching example each), pattern statistics grouping, sorting, and example cap, and address formatting (leading/trailing whitespace, zero-width space, quotes, and backslashes).
- `tests/test_cli.py`: exit codes 0, 1, 2, 3; verbatim comparison against the two text examples above (except the `checked by:` line); JSON structure; `--file -` reading from stdin (lines with leading/trailing whitespace must be preserved as-is); invalid `--libs` name and nonexistent `--file` both return 3; `--libs zod,pydantic` runs only those two; stdout is empty when `--install-js` fails.
- `tests/test_csv_input.py`: row and line numbers for each CSV form, usage errors, counting, the `--rows` file, and the size and time limits for 10,000 rows.
- CI and publish workflows are already set up (see above); all tests must pass in that environment with no skips.

## Agent skill

`skills/email-twinread/SKILL.md` (in English), with `name` and `description` in frontmatter. Contents:
- When to use: building signup, login, or invitation forms; frontend and backend use different email validators; switching validators or upgrading zod, pydantic, or Django; importing legacy member lists; investigating reports of "a valid address was rejected" or "passed frontend, failed on backend".
- How to run: `uvx email-twinread '<address>'`; to compare JS validators, run `uvx email-twinread --install-js` once beforehand, or run inside a project directory that already has those libraries installed. Use `--libs` to compare only the two your project actually uses. Use `--file` for a list, `--csv` with `--column` for a CSV file.
- How to read the results, pattern statistics, and exit codes.
- Fix principles: use the same rules on frontend and backend, or treat the backend as authoritative and show backend error messages to the user; strip leading and trailing whitespace on both sides before validating; make an explicit decision on whether to accept internationalized addresses; use the normalized value to decide whether two addresses represent the same account; use domains like `example.com` for test accounts rather than `.test` (email-validator and pydantic reject it).

## README

In English. Open with a one-sentence summary, then demonstrate with real execution output three examples—`a..b@example.com`, `dev@myapp.test`, and `"user​@example.com"` (zero-width space)—plus pattern statistics from a `--file` list (**paste actual output from running the tool; do not write it by hand**); then cover installation, options, exit codes, `--install-js`, how `html5` is implemented (spec sanitization plus regular expression, verified to match Chrome on 12-11), what is not supported and why, and that versions affect results.
