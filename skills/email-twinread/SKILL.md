---
name: email-twinread
description: Check an email address (or a list) with the validators a project actually uses - email-validator, pydantic, Django, validator.js, zod, yup, joi and the browser's input type=email rule - and see which accept it, which reject it, why, and what they normalize it to. Use when building signup, login or invite forms, when frontend and backend use different email validators, before switching or upgrading a validator, when importing an old member list, or when someone reports "a valid address was rejected" or "the form accepted it but the server returned an error".
---

# email-twinread

Runs the same email address through up to eight validators with their default settings and lines up the verdicts. Syntax only: no DNS, MX or SMTP checks.

## When to use

- Building or changing a signup, login or invite form.
- The frontend and backend validate email with different libraries (for example zod or yup in the browser, pydantic or Django on the server).
- Before switching email validators, or upgrading zod, pydantic, Django, validator.js, yup or joi.
- Importing an existing member or customer list into a system with a stricter validator.
- A bug report says "a valid address was rejected", or "the form accepted it, then the server said invalid".

## How to run

```bash
uvx email-twinread '<address>'
```

- To include the JavaScript validators (validator, zod, yup, joi), either run the command from a project folder that already has those libraries installed (that copy is used first, so you test the versions the project ships), or run `uvx email-twinread --install-js` once to install pinned versions into a cache folder. Node.js must be on PATH. Missing ones are listed under `skipped:` with the reason.
- Compare only what the project really uses: `--libs zod,pydantic` (names: `email-validator`, `pydantic`, `django`, `validator`, `zod`, `yup`, `joi`, `html5`).
- A list: `--file members.txt` (one address per line) or `--file -` for stdin. Leading and trailing spaces in lines are kept on purpose.
- A CSV file: `--csv members.csv --column email` (newer than 0.2.1) sums up the column and names the rows that are checked differently; add `--rows problems.csv` to write all of them to a new file. The output contains addresses from the list: mask them before posting it anywhere public.
- `--json` for machine-readable output with every error message and normalized value. Read `libraries[].status` for skipped validators and `inputs[].accepted`, `inputs[].rejected`, `inputs[].errors`, `inputs[].normalized` and `inputs[].notes` for each address. There is no top-level `skipped` field.

Quote addresses in the shell. To pass an invisible character, write its UTF-8 bytes in octal, which works in bash and zsh: `"$(printf 'user\342\200\213@example.com')"` (U+200B, zero-width space).

## How to read the result

- First lines: tool version, `checked by:` with each validator's version (results can change between versions), and `skipped:`.
- `SAME <address> accepted by all N` / `rejected by all N`: every available validator agrees.
- `DIFF <address> accepted by K of N`, then:
  - `accepted:` the validators that accept it;
  - `normalized:` the value an accepting validator returns when it differs from the input (pydantic and the browser trim spaces; email-validator and pydantic lowercase the domain and decode punycode);
  - `rejected:` each rejecting validator with its error message;
  - `note:` the likely cause (empty string, whitespace, line break inside the address, display name, invisible character, non-ASCII, fullwidth at sign, quoted local part, comment in parentheses, IP literal, dot placement, dot at the end of the domain, domain without a dot, reserved domain, punycode, domain label with a leading or trailing hyphen, local part over 64 characters, address over 254 characters, one-letter TLD, all-numeric TLD).
- With two or more inputs, `patterns among inputs checked differently:` counts the differing addresses by which validators accepted them, most common first. Use it to see where a list's problems cluster (for example "12 accepted only by yup, html5").
- Last line: `K of M inputs checked differently.`

Exit codes: `0` all inputs got the same verdict everywhere, `1` at least one input differs, `2` fewer than two validators available (install Node libraries or widen `--libs`), `3` usage error (no addresses, unreadable `--file`, unknown `--libs` name, unreadable `--csv` file or column, existing `--rows` file, or `--install-js` failed).

## How to fix differences

- Use one rule on both sides. If that is not possible, treat the backend as the authority and show the backend's error message to the user instead of a generic failure.
- Trim leading and trailing whitespace on both the frontend and the backend before validating.
- Decide explicitly whether internationalized addresses (non-ASCII local part or domain) are accepted, and make every layer agree.
- Decide whether two addresses are the same account using the normalized value, not the raw input.
- For test accounts use domains like `example.com`, not `.test`: email-validator and pydantic reject `.test`, `.local` and other reserved names.
- When upgrading a validator, run the existing address list through the old and new versions (`--file`) before deploying, and keep the `checked by:` line with the result.
