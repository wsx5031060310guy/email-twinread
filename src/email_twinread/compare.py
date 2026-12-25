"""Grouping, notes, pattern counts and the report data structure."""

import re
import unicodedata

from .libs import LIBS, html5_sanitize

INVISIBLE = {
    "\u200b", "\u200c", "\u200d", "\u2060", "\ufeff",  # zero-width characters
    "\u00ad",  # soft hyphen
    "\u200e", "\u200f", *map(chr, range(0x202A, 0x202F)), *map(chr, range(0x2066, 0x206A)),  # text direction marks
}
RESERVED_TLDS = {"arpa", "invalid", "local", "localhost", "onion", "test"}

NOTES = {
    "empty": "empty string: some validators leave this case to a separate required check, others reject it",
    "whitespace": "leading or trailing whitespace: some validators trim it before checking, others reject the address",
    "line_break": "line break inside the address: browsers remove it before checking, validator.js accepts it in a quoted local part, others reject the address",
    "display_name": 'display-name form "Name <address>": some validators extract the address, others reject the whole string',
    "invisible": "invisible character (zero-width space or similar), usually pasted in by accident",
    "non_ascii": "non-ASCII characters: internationalized addresses need SMTPUTF8 or IDNA support, and validators differ on both",
    "fullwidth_at": "fullwidth at sign (＠, U+FF20): looks like @ but does not separate the local part from the domain",
    "quoted_local": "quoted local part: allowed by the RFCs, rarely accepted by validators",
    "comment": "comment in parentheses, like user(note)@example.com: allowed by RFC 5322, rarely accepted by validators",
    "domain_literal": "IP address literal instead of a domain name",
    "ip_domain": "IP address without brackets: not a valid domain name, but simple patterns accept it",
    "dot_placement": "dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it",
    "trailing_dot": "dot at the end of the domain: allowed in DNS names, not in email addresses, but some validators accept it, mostly in its non-ASCII forms (like 。)",
    "no_dot_domain": "domain without a dot (like localhost): fine on an intranet, rejected by most server-side validators",
    "reserved_domain": "reserved domain (.test, .local, .localhost, .invalid, .onion, .arpa): some validators reject it because it cannot receive mail on the internet",
    "punycode": "punycode (IDNA) domain: some validators decode it, others reject the xn-- form",
    "hyphen_label": "domain label starting or ending with a hyphen: not allowed in host names, but some patterns accept it",
    "long_local": "local part longer than 64 characters (counted as UTF-8 bytes), the RFC 5321 limit",
    "long_address": "address longer than 254 characters (counted as UTF-8 bytes), the RFC 5321 limit",
    "one_letter_tld": "one-letter top-level domain: none exist, but pattern-based validators accept it",
    "numeric_tld": "all-numeric top-level domain (like example.123): none exist, but pattern-based validators accept it",
}

# A quoted display name may itself contain "<", ">" and "@", as in "x@y.com <x@y.com>" <x@y.com>.
# So may a quoted local part, as in Name <"a>b"@y.com>.
_DISPLAY_NAME = re.compile(
    r'^(?:\s*".*"\s*|[^<>]*)<((?:"(?:[^"\\]|\\.)*"[^<>]*|[^<>]+)@[^<>]+)>\s*$', re.DOTALL
)
_LINE_BREAK = re.compile(r"[\r\n]")
_QUOTED_STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.DOTALL)
_IP_DOMAIN = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$", re.ASCII)
# IDNA (UTS #46) treats the ideographic and fullwidth full stops as label separators.
_IDNA_DOTS = str.maketrans({"。": ".", "．": ".", "｡": "."})


def _strip_comments(s):
    """Remove RFC 5322 comments (they nest); parentheses in quoted strings or without a partner stay."""
    kept, depth, quoted = [], 0, False
    for token in re.findall(r"\\.|.", s, re.DOTALL):  # a backslash escapes the next character
        if token == '"' and not depth:
            quoted = not quoted
        if token == "(" and not quoted:
            depth += 1
        elif token == ")" and depth:
            depth -= 1
        elif not depth:
            kept.append(token)
    return s if depth else "".join(kept)


def _bare_address(s):
    """The address itself (comments already removed), without a display name, line breaks or outer whitespace."""
    if match := _DISPLAY_NAME.search(s):
        s = match[1]
    # Browsers drop line breaks and outer whitespace first, so " .user@..." is checked as ".user@...".
    # pydantic also strips whitespace that browsers keep (vertical tab, no-break space...).
    return html5_sanitize(s).strip()


def _octets(s):
    return len(s.encode("utf-8", "replace"))  # "replace": undecodable arguments hold lone surrogates


def _misplaced_dot(local):
    """Whether the local part has a leading, trailing or doubled dot outside quoted strings."""
    local = _QUOTED_STRING.sub("q", local)
    return local.startswith(".") or local.endswith(".") or ".." in local


def _quoted_local(local):
    """Whether the local part starts with a quote; an "@" outside the quotes means it is not one local part."""
    return local.startswith('"') and "@" not in _QUOTED_STRING.sub("q", local)


def note_codes(s):
    """Return the note codes that apply to the address, in table order."""
    plain = _strip_comments(s)
    address = _bare_address(plain)
    checks = [
        ("empty", not s),
        ("whitespace", s != s.strip()),
        ("line_break", bool(_LINE_BREAK.search(s.strip()))),
        ("display_name", bool(_DISPLAY_NAME.search(plain))),
        ("invisible", any(c in INVISIBLE for c in s)),
        ("non_ascii", any(ord(c) > 0x7F and c not in INVISIBLE for c in s)),
        ("fullwidth_at", "＠" in address),
    ]
    if "@" in plain:
        local, _, domain = address.rpartition("@")
        domain = domain.translate(_IDNA_DOTS)
        literal = domain.startswith("[")
        raw_last = domain.rpartition(".")[2]
        numeric = not literal and raw_last.isascii() and raw_last.isdigit()
        # IDNA also maps compatibility characters (fullwidth letters, ligatures) to plain ones.
        labels = [unicodedata.normalize("NFKC", label).lower() for label in domain.split(".")]
        # Without the dot at the end, if any; "example." and "example.123." are no domain names either way.
        host = domain.rstrip(".")
        dotted = "." in host
        last = labels[host.count(".")]
        # Browsers strip trailing spaces and remove line breaks; a trailing line break still means no match.
        raw_domain = plain.rstrip(" \t\f").rpartition("@")[2].translate(_IDNA_DOTS)
        if not raw_domain.endswith(("\r", "\n")):
            raw_domain = _LINE_BREAK.sub("", raw_domain)
        checks += [
            ("quoted_local", _quoted_local(local)),
            ("comment", plain != s),
            ("domain_literal", literal),
            ("ip_domain", bool(_IP_DOMAIN.fullmatch(raw_domain))),
            ("dot_placement", _misplaced_dot(local)),
            ("trailing_dot", domain != host and dotted and not literal and not (last.isascii() and last.isdigit())),
            ("no_dot_domain", "." not in domain and not literal),
            ("reserved_domain", dotted and last in RESERVED_TLDS),
            ("punycode", any(label.startswith("xn--") for label in labels)),
            ("hyphen_label", not literal and any(label.startswith("-") or label.endswith("-") for label in labels)),
            ("long_local", _octets(local) > 64),
            ("long_address", _octets(address) > 254),
            ("one_letter_tld", dotted and len(last) == 1 and last not in "0123456789"),
            ("numeric_tld", "." in domain and numeric and not _IP_DOMAIN.fullmatch(domain)),
        ]
    return [code for code, hit in checks if hit]


def display(s):
    """How an address (or normalized value) is written in the text output."""
    if s == s.strip() and not any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in s):
        return s
    out = []
    for c in s:
        if c in '"\\':
            out.append("\\" + c)
        elif unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp"):
            out.append(f"\\u{ord(c):04x}" if ord(c) <= 0xFFFF else f"\\U{ord(c):08x}")
        else:
            out.append(c)
    return '"' + "".join(out) + '"'


def compare_input(s, results):
    """Build the report entry for one address. `results` maps available validator -> result."""
    names = [n for n in LIBS if n in results]
    accepted = [n for n in names if results[n]["ok"]]
    rejected = [n for n in names if not results[n]["ok"]]
    status = "differ" if accepted and rejected else "same"
    return {
        "input": s,
        "status": status,
        "accepted": accepted,
        "rejected": rejected,
        "errors": {n: results[n]["error"] for n in rejected},
        "normalized": {
            n: results[n]["normalized"]
            for n in accepted
            if results[n].get("normalized") is not None and results[n]["normalized"] != s
        },
        "notes": [{"code": c, "text": NOTES[c]} for c in note_codes(s)] if status == "differ" else [],
    }


def patterns(entries, max_examples=3):
    """Group differing entries by which validators accepted them."""
    groups = {}
    for e in entries:
        if e["status"] != "differ":
            continue
        key = tuple(e["accepted"])
        if key not in groups:
            groups[key] = {"accepted": e["accepted"], "rejected": e["rejected"], "count": 0, "examples": []}
        g = groups[key]
        g["count"] += 1
        if len(g["examples"]) < max_examples:
            g["examples"].append(e["input"])
    # dicts keep insertion order (first appearance); sorted() is stable.
    return sorted(groups.values(), key=lambda g: -g["count"])


def build_report(version, libraries, addresses, results):
    entries = [compare_input(s, r) for s, r in zip(addresses, results)]
    return {
        "tool": "email-twinread",
        "version": version,
        "libraries": libraries,
        "inputs": entries,
        "patterns": patterns(entries),
        "summary": {"inputs": len(entries), "differ": sum(e["status"] == "differ" for e in entries)},
    }
