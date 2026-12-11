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

Two dots in a row: only yup and the browser let it through.

```console
$ email-twinread a..b@example.com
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

A `.test` address used as a test account: the frontend validators accept it, the Python backend rejects it.

```console
$ email-twinread dev@myapp.test
email-twinread 0.1.0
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
email-twinread 0.1.0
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

A list, read from stdin. With more than one input, the report ends with the patterns: which group of validators accepted how many addresses, so you can see where the differences cluster.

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

## Install

```console
$ uvx email-twinread 'user@example.com'
```

or `pip install email-twinread`. Python 3.12 or newer. The Python validators (email-validator, pydantic, Django) are installed as dependencies. The JavaScript validators need Node.js and the libraries themselves, either:

- run email-twinread from your project folder: the libraries installed there are found first, so you check the versions you actually ship, or
- run `email-twinread --install-js` once to install pinned versions into a cache folder.

If Node or a library is missing, that validator is listed under `skipped:` with the reason and the others still run.

## Options

```
email-twinread ADDRESS [ADDRESS ...] [--file PATH] [--libs LIST] [--json] [--install-js]
```

- `--file PATH`: one address per line, `-` for stdin. Only the line ending is removed; leading and trailing spaces are kept. Empty lines are skipped. Can be combined with ADDRESS arguments (those come first). To check one column of a CSV, cut it out first, for example `csvcut -c email members.csv | tail -n +2 | email-twinread --file -`.
- `--libs LIST`: comma-separated validators to run, for example `--libs zod,pydantic` to compare just the two your project uses.
- `--json`: print the report as JSON (raw input values, every error message, normalized values, notes, patterns).
- `--install-js`: install the Node validators into the cache folder (see below).

### Exit codes

| Code | Meaning |
|---|---|
| 0 | at least 2 validators available, every address got the same verdict from all of them |
| 1 | at least 2 validators available, some address was accepted by some and rejected by others |
| 2 | fewer than 2 validators available, nothing to compare |
| 3 | usage error: no addresses, unreadable `--file`, unknown name in `--libs`, or `--install-js` failed |

### Reading the output

- `DIFF` lines show how many validators accepted the address, then `accepted:`, `normalized:` (the value an accepting validator handed back, when it differs from the input), the `rejected:` validators with their error messages, and `note:` lines that name the likely cause.
- `SAME ... accepted by all N` and `SAME ... rejected by all N` need no action; error messages for all-rejected addresses are only in `--json`.
- Normalization does not count as a difference, but it matters: email-validator and pydantic lowercase the domain and decode punycode, pydantic and browsers trim spaces. Compare accounts on one normalized form.

## --install-js

Installs `validator@13.15.35 zod@4.6.7 yup@1.7.1 joi@18.3.2` with

```
npm install --prefix <cache> --ignore-scripts --no-audit --no-fund ...
```

into `$XDG_CACHE_HOME/email-twinread/node` (or `~/.cache/email-twinread/node`). The command and npm's output go to stderr, so `--install-js --json ADDRESS` still prints clean JSON on stdout. Libraries in the current folder always win over the cache.

## How `html5` is implemented

There is no browser involved. email-twinread implements the HTML Living Standard rule for `<input type="email">`: first the value sanitization algorithm (remove every LF and CR, then strip leading and trailing ASCII whitespace), then a full match against the "valid email address" regular expression from the standard. The sanitized value is what the browser actually submits, so it is reported as the normalized value. On 2026-12-11 this rule agreed with `validity.valid` in Chrome on all 18 addresses tried, including the trimming of leading and trailing spaces.

## Not supported, and why

- DNS, MX or SMTP checks: this compares syntax only, so results are repeatable and offline (`check_deliverability=False`).
- Disposable-address lists and validator options: only default settings are compared, because that is what most forms use.
- Other validators (Angular, class-validator, Laravel, Rails, ...): not in this version.
- Reading a CSV column directly: use `cut` or `csvcut` and `--file -`.
- Fixing addresses automatically: the tool reports; deciding what is valid is your call.

## Versions change results

Validators change their rules between releases. The `checked by:` line (and `libraries` in JSON) records the version of every validator used in that run; keep it with any result you save, and rerun after upgrading zod, pydantic, Django or the others.

## License

MIT
