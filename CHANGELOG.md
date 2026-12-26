# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed

- Do not attach the `dot_placement` note for dots inside a quoted local part (`"a..b"@example.com`) or in a display name (`J..R <user@example.com>`).
- Attach the `dot_placement` note when whitespace or line breaks that browsers strip hide the misplaced dot (` .user@example.com`).
- Do not count outer whitespace or a display name toward the 64-character limit of the `long_local` note, and count UTF-8 bytes instead of characters.
- Do not attach the `quoted_local` note for a quoted display name (`"John Doe" <john@example.com>`).
- Attach the domain notes (such as `reserved_domain`) when outer whitespace or a display name surrounds the address (` dev@MyApp.TEST `).
- Do not attach the `one_letter_tld` note when the last label is a digit (`user@1.2.3.4`).
- Attach the `ip_domain` note when a space, tab or form feed follows the address (`user@127.0.0.1 `).
- Do not count outer whitespace that only pydantic strips (such as a vertical tab or no-break space) as part of the address in the length and top-level domain notes.
- Attach the `display_name` note, not `quoted_local`, when a quoted display name contains angle brackets (`"x@y.com <x@y.com>" <user@example.com>`).
- Attach the `reserved_domain`, `punycode` and `hyphen_label` notes when the domain is written with fullwidth characters (`dev@myapp.ｔｅｓｔ`).
- Decide the `one_letter_tld` note on the top-level domain that IDNA maps to (`user@example.ﬁ` is `.fi`).
- Do not treat the text of a comment as part of the address (`user(..)@example.com`, `user@example.com(a@b)`).
- Attach the `display_name` note when the quoted local part contains angle brackets (`Name <"a>b"@example.com>`).
- Attach the `reserved_domain` and `one_letter_tld` notes when a dot follows the top-level domain (`dev@myapp.test。`).
- Attach the `ip_domain` note when a line break splits the IP address (`user@127.0.0.\n1`).
- Say in the `line_break` note that validator.js accepts a line break in a quoted local part (`"a\nb"@example.com`).
- Attach the `invisible` note, not `non_ascii`, for soft hyphens and text direction marks (`us\u00ader@example.com`), which no internationalized address needs.

### Added

- `--csv PATH` with `--column NAME` checks one column of a CSV file and reports totals, groups and row numbers instead of every address. `--no-header` and `--delimiter CHAR` describe the file, and `--rows PATH` writes every row that some validator rejects to a new CSV file.
- `empty` note for an empty address, which yup accepts.
- `line_break` note for a line break inside the address, which browsers remove (`us\ner@example.com`).
- `long_address` note for addresses longer than 254 characters.
- `hyphen_label` note for domain labels that start or end with a hyphen (`user@example-.com`).
- `numeric_tld` note for all-numeric top-level domains (`user@example.123`).
- `fullwidth_at` note for the fullwidth at sign (`user@a＠example.com`).
- `comment` note for an RFC 5322 comment (`user(note)@example.com`).
- `trailing_dot` note for a dot at the end of the domain (`a@example.com.`, `a@example.com。`).

## [0.2.1] - 2026-12-12

### Fixed

- Count supplied addresses in `summary.inputs` even when fewer than two validators are available.
- Raise the minimum pydantic version to 2.5 for Python 3.12 compatibility.
- Include test files and fixtures in the source distribution so its tests can run after extraction.

### Added

- Document development setup and test commands in the README.

## [0.2.0] - 2026-12-12

Changes since 0.1.1:

- Add `summary.exit_code` to JSON reports so scripts can read the CLI result directly.
- Preserve carriage returns that are part of an address and correctly split CR-only input files; this can change results for affected `--file` inputs.
- Move the fewer-than-two-validators diagnostic from stderr to stdout in text mode; exit code 2 is unchanged.
- Escape Unicode line separators in text output so one input stays on one visible line.
- Clarify CLI help and error messages for empty or unknown `--libs` selections and failed JavaScript library installation.
