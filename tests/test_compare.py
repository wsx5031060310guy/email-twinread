"""Grouping, notes, patterns and address display, on synthetic data."""

import time

import pytest

from email_twinread.compare import build_report, compare_input, display, note_codes, patterns

OK = {"ok": True, "normalized": None}


def rej(msg="no"):
    return {"ok": False, "error": msg}


def test_grouping_differ_and_same():
    e = compare_input("x", {"zod": rej("bad"), "html5": OK, "email-validator": {"ok": True, "normalized": "y"}})
    assert e["status"] == "differ"
    assert e["accepted"] == ["email-validator", "html5"]  # standard order, not dict order
    assert e["rejected"] == ["zod"]
    assert e["errors"] == {"zod": "bad"}
    assert e["normalized"] == {"email-validator": "y"}

    all_ok = compare_input("x", {"zod": OK, "html5": {"ok": True, "normalized": "z"}})
    assert all_ok["status"] == "same" and all_ok["notes"] == []
    assert all_ok["normalized"] == {"html5": "z"}

    all_rej = compare_input("a..b@x.com", {"zod": rej("a"), "joi": rej("b")})
    assert all_rej["status"] == "same"
    assert all_rej["errors"] == {"zod": "a", "joi": "b"}
    assert all_rej["notes"] == []  # notes only for differ


def test_notes_only_when_differ():
    e = compare_input("a..b@example.com", {"yup": OK, "zod": rej()})
    assert [n["code"] for n in e["notes"]] == ["dot_placement"]
    assert e["notes"][0]["text"].startswith("dot at the start or end")


@pytest.mark.parametrize(
    "code, hit, miss",
    [
        ("whitespace", " user@example.com", "user@example.com"),
        ("display_name", "User <user@example.com>", "user@example.com>"),
        ("invisible", "user​@example.com", "user@example.com"),
        ("invisible", "﻿user@example.com", "user@example.com"),
        ("non_ascii", "josé@example.com", "user⁠@example.com"),
        ("quoted_local", '"john doe"@example.com', 'john"@example.com'),
        ("domain_literal", "user@[192.168.0.1]", "user@192.168.0.1]"),
        ("ip_domain", "user@123.123.123.123", "user@1234.1.1.1"),
        ("dot_placement", ".user@example.com", "u.ser@example.com"),
        ("dot_placement", "user.@example.com", "user@example..com"),
        ("dot_placement", "a..b@example.com", "a.b@example.com"),
        ("no_dot_domain", "user@localhost", "user@[127.0.0.1]"),
        ("reserved_domain", "dev@myapp.TEST", "dev@test"),
        ("reserved_domain", "admin@printer.local", "admin@local.example.com"),
        ("punycode", "user@XN--fsqu00a.xn--4rr99v", "user@axn--example.com"),
        ("long_local", "a" * 65 + "@example.com", "a" * 64 + "@example.com"),
        ("fullwidth_at", "user＠x@example.com", "usér@example.com"),
        ("long_address", "user@" + "b." * 123 + "com" + "c", "user@" + "b." * 123 + "com"),
        ("hyphen_label", "user@example-.com", "user@ex-am--ple.com"),
        ("one_letter_tld", "user@example.c", "user@example.co"),
    ],
)
def test_each_note(code, hit, miss):
    assert code in note_codes(hit)
    assert code not in note_codes(miss)


def test_notes_in_table_order_and_last_at_sign():
    assert note_codes(' "a"@b@x.test') == ["whitespace", "reserved_domain"]
    # local part is everything before the LAST @
    assert note_codes('"a@b"@[1.2.3.4]') == ["quoted_local", "domain_literal"]
    assert note_codes("a@b.c") == ["one_letter_tld"]


@pytest.mark.parametrize(
    "address, hit",
    [
        # dots inside a quoted string are ordinary characters (RFC 5322)
        ('"a..b"@example.com', False),
        ('".a+tag."@example.com', False),
        (r'"a\"..b"@example.com', False),
        # dots around quoted strings are still misplaced
        ('"a".."b"@example.com', True),
        ('."a"@example.com', True),
        ('"a..b@example.com', True),  # unclosed quote
        # whitespace that the browser strips does not hide a misplaced dot
        (" .user@example.com", True),
        ("\t.user+tag@example.com ", True),
        ("user.\n@example.com", True),
        ("a.\r\n.b@example.com", True),
        (" user@example.com ", False),
        # only the address counts, not the display name
        ("J..R <user@example.com>", False),
        (".J <user+tag@example.com>", False),
        ('"J..R" <user@example.com>', False),
        ("User <a..b@example.com>", True),
        ("User <.user@example.com> ", True),
        ("User <user.@example.com>", True),
        # plus tags: "+" separates nothing as far as dots are concerned
        ("user+tag@example.com", False),
        ("+tag@example.com", False),
        ("a.+b@example.com", False),
        ("a+.b@example.com", False),
        ("a+b..c@example.com", True),
        (".a+tag@example.com", True),
        ("a+tag.@example.com", True),
        # dots in the domain are not part of the local part
        ("user+tag@.example.com", False),
        ("user@example.com.", False),
    ],
)
def test_dot_placement_boundaries(address, hit):
    assert ("dot_placement" in note_codes(address)) is hit


@pytest.mark.parametrize(
    "address, hit",
    [
        ("a" * 64 + "@example.com", False),
        ("a" * 65 + "@example.com", True),
        # whitespace and display names are not part of the local part
        (" " + "a" * 64 + "@example.com", False),
        (" " + "a" * 65 + "@example.com", True),
        ("Long Name " * 7 + "<user@example.com>", False),
        ("User <" + "a" * 64 + "@example.com>", False),
        ("User <" + "a" * 65 + "@example.com>", True),
        # RFC 5321 limits octets, not characters
        ("é" * 32 + "@example.com", False),
        ("é" * 33 + "@example.com", True),
    ],
)
def test_long_local_boundaries(address, hit):
    assert ("long_local" in note_codes(address)) is hit


def _address_of_length(n):
    address = "user@" + "b" * 60 + "." + "c" * 60 + "." + "d" * 60 + "."
    return address + "e" * (n - len(address) - 4) + ".com"


@pytest.mark.parametrize(
    "address, hit",
    [
        (_address_of_length(254), False),
        (_address_of_length(255), True),
        (" " + _address_of_length(254) + " ", False),
        (" " + _address_of_length(255), True),
        ("User <" + _address_of_length(254) + ">", False),
        ("User <" + _address_of_length(255) + "> ", True),
        # 254 characters, 255 octets
        ("é" + _address_of_length(254)[1:], True),
    ],
)
def test_long_address_boundaries(address, hit):
    assert ("long_address" in note_codes(address)) is hit
    assert "long_local" not in note_codes(address)


@pytest.mark.parametrize(
    "address, hit",
    [
        ("user@-example.com", True),
        ("user@example-.com", True),
        ("user@sub.-example.com", True),
        ("user@example.com-", True),
        ("user@-localhost", True),
        ("user@-example。com", True),
        ("user@example-。com", True),
        ("user@example.com- ", True),
        ("User <user@example.com->", True),
        ("user@my-example.com", False),
        ("user@xn--fsqu00a.com", False),
        ("-user-@example.com", False),
        ("-User- <user@example.com>", False),
        ("user@[-1.2.3.4-]", False),
        ("user@", False),
    ],
)
def test_hyphen_label_boundaries(address, hit):
    assert ("hyphen_label" in note_codes(address)) is hit


def test_lone_surrogates_do_not_break_length_checks():
    # undecodable command-line bytes arrive as lone surrogates
    assert note_codes("\udcff@example.com") == ["non_ascii"]


def test_fullwidth_at_is_not_the_separator():
    # checked without an ASCII "@" too, and never treated as one
    assert note_codes("user＠example.com") == ["non_ascii", "fullwidth_at"]
    assert note_codes("user＠-example.com") == ["non_ascii", "fullwidth_at"]
    assert note_codes("user@a＠example.com") == ["non_ascii", "fullwidth_at"]
    assert note_codes("a@b@example.com") == []
    # in a display name it is ordinary text
    assert note_codes("J＠R <user@example.com>") == ["display_name", "non_ascii"]


def test_unclosed_quote_still_marks_quoted_local():
    assert note_codes('"john@example.com') == ["quoted_local"]


def test_unclosed_domain_literal_still_marks_domain_literal():
    assert note_codes("user@[192.0.2.10") == ["domain_literal"]


def test_ip_domain_requires_ascii_digits():
    assert note_codes("user@１２３.１２３.１２３.１２３") == ["non_ascii"]


def test_ip_domain_rejects_trailing_newline():
    assert note_codes("user@123.123.123.123\n") == ["whitespace"]


def test_empty_tld_is_not_one_letter_tld():
    assert note_codes("user@example.") == []


def test_case_changed_normalization_is_reported_against_raw_input():
    entry = compare_input("USER@EXAMPLE.COM", {"html5": {"ok": True, "normalized": "user@example.com"}})
    assert entry["normalized"] == {"html5": "user@example.com"}


@pytest.mark.parametrize("dot", ["。", "．", "｡"])
def test_fullwidth_dots_separate_domain_labels(dot):
    # IDNA (UTS #46) maps these to "."; email-validator, pydantic and joi accept user@example。com
    assert note_codes(f"user@example{dot}com") == ["non_ascii"]
    assert note_codes(f"dev@myapp{dot}test") == ["non_ascii", "reserved_domain"]
    assert note_codes(f"user@example{dot}xn--p1ai") == ["non_ascii", "punycode"]
    assert note_codes(f"user@example{dot}c") == ["non_ascii", "one_letter_tld"]


def test_no_at_sign_checks_only_first_four():
    assert note_codes(".user..") == []
    assert note_codes(" josé​") == ["whitespace", "invisible", "non_ascii"]


def _entry(s, accepted, rejected):
    return {"input": s, "status": "differ" if accepted and rejected else "same", "accepted": accepted, "rejected": rejected}


def test_patterns_group_sort_and_examples():
    entries = [
        _entry("s1", ["a", "b"], []),
        _entry("p1", ["a"], ["b"]),
        _entry("q1", ["b"], ["a"]),
        _entry("q2", ["b"], ["a"]),
        _entry("r1", ["c"], ["a"]),
        _entry("p2", ["a"], ["b"]),
        _entry("q3", ["b"], ["a"]),
        _entry("q4", ["b"], ["a"]),
        _entry("r2", ["c"], ["a"]),
    ]
    got = patterns(entries)
    assert [(p["accepted"], p["count"]) for p in got] == [(["b"], 4), (["a"], 2), (["c"], 2)]
    assert got[0]["examples"] == ["q1", "q2", "q3"]  # at most 3, input order
    assert got[0]["rejected"] == ["a"]
    assert patterns([_entry("s", ["a"], [])]) == []


def test_patterns_respects_custom_example_limit():
    entries = [_entry("first", ["a"], ["b"]), _entry("second", ["a"], ["b"])]
    assert patterns(entries, max_examples=1) == [
        {"accepted": ["a"], "rejected": ["b"], "count": 2, "examples": ["first"]}
    ]


def test_build_report_summary():
    r = build_report("9", [], ["a", "b"], [{"zod": OK, "joi": rej()}, {"zod": OK, "joi": OK}])
    assert r["tool"] == "email-twinread" and r["version"] == "9"
    assert r["summary"] == {"inputs": 2, "differ": 1}
    assert len(r["patterns"]) == 1 and r["patterns"][0]["examples"] == ["a"]


@pytest.mark.parametrize(
    "raw, shown",
    [
        ("user@example.com", "user@example.com"),
        ('"john doe"@example.com', '"john doe"@example.com'),  # no need to quote: unchanged
        (" user@example.com ", '" user@example.com "'),
        ("user​@example.com", '"user\\u200b@example.com"'),
        ('"a\\b"@x.com\t', '"\\"a\\\\b\\"@x.com\\u0009"'),
        ("aé@x.com", "aé@x.com"),
        ("user\u2028@example.com", '"user\\u2028@example.com"'),
        ("user\u2029@example.com", '"user\\u2029@example.com"'),
        ("user\U000e0001@example.com", '"user\\U000e0001@example.com"'),
    ],
)
def test_display(raw, shown):
    assert display(raw) == shown


@pytest.mark.parametrize(
    "address, codes",
    [
        ('"john doe"@example.com', ["quoted_local"]),
        ('"a@b"@Example.COM', ["quoted_local"]),
        ('"a>b"@example.com', ["quoted_local"]),
        (r'"a\"@b"@example.com', ["quoted_local"]),
        ('""@example.com', ["quoted_local"]),
        ('"john doe"@localhost', ["quoted_local", "no_dot_domain"]),
        # outer whitespace and a display name do not hide the quoted local part
        (' "john doe"@example.com ', ["whitespace", "quoted_local"]),
        ('John <"john doe"@example.com>', ["display_name", "quoted_local"]),
        # a quoted display name is not a quoted local part
        ('"John Doe" <john@example.com>', ["display_name"]),
        ('"Doe, John" <john@Example.COM> ', ["whitespace", "display_name"]),
        # a quote later in the local part does not start a quoted string
        ('a"b"@example.com', []),
    ],
)
def test_quoted_local_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        ("user@ExAmPlE.CoM", []),
        ("dev@MyApp.TeSt", ["reserved_domain"]),
        ("user@Xn--FSQU00A.com", ["punycode"]),
        # outer whitespace and a display name do not hide the domain
        (" dev@MyApp.TeSt ", ["whitespace", "reserved_domain"]),
        ("dev@MyApp.TEST\r\n", ["whitespace", "reserved_domain"]),
        ("Dev <dev@MyApp.TeSt>", ["display_name", "reserved_domain"]),
        ("User <user@Example.C>", ["display_name", "one_letter_tld"]),
        ("user@Example.C ", ["whitespace", "one_letter_tld"]),
    ],
)
def test_mixed_case_domain_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        ("user@LocalHost", ["no_dot_domain"]),
        (" user@localhost ", ["whitespace", "no_dot_domain"]),
        ("user@123", ["no_dot_domain"]),
        ("user@example.123", ["numeric_tld"]),
        ("user@123.456", ["numeric_tld"]),
        ("user@example。123", ["non_ascii", "numeric_tld"]),
        (" user@example.123 ", ["whitespace", "numeric_tld"]),
        ("User <user@example.123>", ["display_name", "numeric_tld"]),
        # a digit is not a letter
        ("user@example.1", ["numeric_tld"]),
        ("user@1.2.3.4.5", ["numeric_tld"]),
        # an IP address has its own note
        ("user@1.2.3.4", ["ip_domain"]),
        ("user@123.123.123.123", ["ip_domain"]),
        # not numeric, or not a top-level domain
        ("user@example.123a", []),
        ("user@123.com", []),
        ("user@example.123.", []),
        ("user@example.１２３", ["non_ascii"]),
        ("user@[1.2.3.4]", ["domain_literal"]),
    ],
)
def test_no_dot_and_numeric_tld_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        ("user@127.0.0.1 ", ["whitespace", "ip_domain"]),
        (" user@127.0.0.1", ["whitespace", "ip_domain"]),
        ("user@127.0.0.1\t", ["whitespace", "ip_domain"]),
        ("user@127.0.0.1\f ", ["whitespace", "ip_domain"]),
        (" user@[127.0.0.1] ", ["whitespace", "domain_literal"]),
        ("\x0buser@localhost\x1f", ["whitespace", "no_dot_domain"]),
        ("user@example.127 ", ["whitespace", "numeric_tld"]),
    ],
)
def test_outer_whitespace_does_not_hide_ip_or_single_label_domain(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize("c", ["\x0b", "\x1c", "\x1d", "\x1e", "\x1f", "\x85", "\xa0", " ", "　"])
def test_outer_whitespace_browsers_keep_is_not_part_of_the_address(c):
    # pydantic strips these too, although browsers do not
    outer = ["whitespace"] + (["non_ascii"] if ord(c) > 0x7F else [])
    assert note_codes(c + "a" * 64 + "@example.com") == outer
    assert note_codes(c + "a" * 65 + "@example.com") == [*outer, "long_local"]
    assert note_codes(_address_of_length(254) + c) == outer
    assert note_codes(_address_of_length(255) + c) == [*outer, "long_address"]
    assert note_codes("user@example.c" + c) == [*outer, "one_letter_tld"]
    assert note_codes("dev@myapp.test" + c) == [*outer, "reserved_domain"]


@pytest.mark.parametrize("c", ["\x00", "\x01", "\x7f"])
def test_outer_control_characters_nobody_strips_stay_in_the_address(c):
    assert note_codes(c + "a" * 64 + "@example.com") == ["long_local"]
    assert note_codes("user@127.0.0.1" + c) == []


@pytest.mark.parametrize(
    "address, codes",
    [
        # browsers remove line breaks anywhere, so html5 accepts these
        ("us\ner@example.com", ["line_break"]),
        ("user@exam\rple.com", ["line_break"]),
        ("user\r\n@example.com", ["line_break"]),
        ("user@x\nn--fsqu00a.com", ["line_break", "punycode"]),
        ("\tus\ner@example.com ", ["whitespace", "line_break"]),
        ("us\ner", ["line_break"]),  # checked without "@" too
        # at the ends a line break is outer whitespace
        ("\nuser@example.com\r\n", ["whitespace"]),
        ("user@example.com\n\t", ["whitespace"]),
        # other control characters inside the address are not line breaks
        ("us\ter@example.com", []),
        ("us\x0ber@example.com", []),
    ],
)
def test_line_break_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        # "@", "<" and ">" in a quoted display name are ordinary text
        ('"x@y.com <x@y.com>" <user@example.com>', ["display_name"]),
        ('"a<b" <dev@myapp.test>', ["display_name", "reserved_domain"]),
        ('"a>b"<user@example.com>', ["display_name"]),
        (' "J <a@b>" <user@xn--fsqu00a.com>\t', ["whitespace", "display_name", "punycode"]),
        ('"<..@b>" <' + "a" * 64 + "@example.com>", ["display_name"]),
        ('"<a@b>" <' + "a" * 65 + "@example.com>", ["display_name", "long_local"]),
        # not a display name: the quoted string is the local part
        ('"a<b@c>"@example.com', ["quoted_local"]),
        ('"<a@b>"@example.com', ["quoted_local"]),
        # unquoted angle brackets
        ("J <a@b> <user@example.com>", []),
    ],
)
def test_at_signs_and_angle_brackets_in_quoted_display_name(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        # IDNA (UTS #46) maps compatibility characters to plain ones before the lookup
        ("dev@myapp.ｔｅｓｔ", ["non_ascii", "reserved_domain"]),
        ("dev@myapp.ＬＯＣＡＬ", ["non_ascii", "reserved_domain"]),
        ("user@ｘｎ--bcher-kva.de", ["non_ascii", "punycode"]),
        ("user@XN－－bcher-kva.de", ["non_ascii", "punycode"]),
        ("user@example－.com", ["non_ascii", "hyphen_label"]),
        # one character that maps to several letters, and the other way round
        ("user@example.ﬁ", ["non_ascii"]),
        ("user@example.℡", ["non_ascii"]),
        ("user@example.ü", ["non_ascii", "one_letter_tld"]),
        ("user@example.ü", ["non_ascii", "one_letter_tld"]),
        ("user@example.１", ["non_ascii"]),
        # ordinary internationalized domains
        ("user@bücher.de", ["non_ascii"]),
        ("user@例子.測試", ["non_ascii"]),
        ("user@ｅｘａｍｐｌｅ.com", ["non_ascii"]),
        ("ｘｎ--user@example.com", ["non_ascii"]),  # local part
    ],
)
def test_internationalized_domain_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        ("user(note)@example.com", ["comment"]),
        ("(note)user@example.com", ["comment"]),
        ("user@example.com (note)", ["comment"]),
        ("user@(note)example.com", ["comment"]),
        ("user(a(b)c)@example.com", ["comment"]),
        (r"user(a\)b)@example.com", ["comment"]),
        # the text of a comment is not part of the address
        ("user(..)@example.com", ["comment"]),
        ("user(a@b)@example.com", ["comment"]),
        ("user@example.com(a@b)", ["comment"]),
        ("user(" + "n" * 260 + ")@example.com", ["comment"]),
        ("us(note)er.@example.com", ["comment", "dot_placement"]),
        ("dev@myapp.test(note)", ["comment", "reserved_domain"]),
        ("user@127.0.0.1(note)", ["comment", "ip_domain"]),
        ("user@localhost(a.b)", ["comment", "no_dot_domain"]),
        ("Name (note) <user@example.com>", ["display_name", "comment"]),
        ("Name <user@example.com> (a <b>)", ["display_name", "comment"]),
        # parentheses inside quotes, or without a partner, are not comments
        ('"a(b)"@example.com', ["quoted_local"]),
        (r'"a\"(b)"@example.com', ["quoted_local"]),
        ('"Name (note)" <user@example.com>', ["display_name"]),
        ("user(note@example.com", []),
        ("user)note(@example.com", []),
        ("(user@example.com)", []),
    ],
)
def test_comment_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        ("Name <a@example.com>", ["display_name"]),
        ("<a@example.com>", ["display_name"]),
        # angle brackets inside a quoted local part do not end the address
        ('Name <"a>b"@example.com>', ["display_name", "quoted_local"]),
        ('Name <"a<b"@example.com>', ["display_name", "quoted_local"]),
        ('"Doe, J" <"a<b>"@myapp.test>', ["display_name", "quoted_local", "reserved_domain"]),
        ('Name <"a@example.com>', ["display_name", "quoted_local"]),  # unclosed quote
        # not one address in angle brackets
        ("Name <a@example.com", []),
        ("Name <a@example.com> x", []),
        ("Name <<a@example.com>>", []),
        ("A <a@example.com>, B <b@example.com>", []),
    ],
)
def test_display_name_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        ("a@example.com.", ["trailing_dot"]),
        ("a@example.com..", ["trailing_dot"]),
        ("a@example.com。", ["non_ascii", "trailing_dot"]),
        (" a@example.com. ", ["whitespace", "trailing_dot"]),
        ("Name <a@example.com.>", ["display_name", "trailing_dot"]),
        ("a@example.com.(note)", ["comment", "trailing_dot"]),
        # the dot does not hide the top-level domain
        ("dev@myapp.test.", ["trailing_dot", "reserved_domain"]),
        ("a@example.c.", ["trailing_dot", "one_letter_tld"]),
        # not a dotted name even without the dot
        ("a@localhost.", []),
        ("a@test.", []),
        ("a@example.123.", []),
        ("a@127.0.0.1.", []),
        ("a@[127.0.0.1].", ["domain_literal"]),
        ("a@.", []),
        # a dot elsewhere
        ("a@example..com", []),
        ("a.@example.com", ["dot_placement"]),
    ],
)
def test_trailing_dot_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "address, codes",
    [
        # browsers remove the line break, so html5 checks (and accepts) user@127.0.0.1
        ("user@127.0.0.\n1", ["line_break", "ip_domain"]),
        ("user@127.0\r.0.1", ["line_break", "ip_domain"]),
        ("user@\r\n127.0.0.1", ["line_break", "ip_domain"]),
        ("user@127.\n0.\r\n0.1 ", ["whitespace", "line_break", "ip_domain"]),
    ],
)
def test_line_break_does_not_hide_ip_domain(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize("domain", ["example.com", "127.0.0.1", "127.0.\n0.1"])
def test_many_trailing_line_breaks_are_checked_in_linear_time(domain):
    address = f"user@{domain}" + "\r\n" * 50_000
    start = time.perf_counter()
    codes = note_codes(address)
    elapsed = time.perf_counter() - start
    assert codes == ["whitespace"] + (["line_break"] if "\n" in domain else [])
    assert elapsed < 2  # milliseconds when linear, over 10 seconds when quadratic


@pytest.mark.parametrize(
    "address, codes",
    [
        ("", ["empty"]),
        # only the whole string counts, not an empty part
        (" ", ["whitespace"]),
        ("@", ["no_dot_domain"]),
        ("@example.com", []),
        ("user@", ["no_dot_domain"]),
        ('""@example.com', ["quoted_local"]),
    ],
)
def test_empty_boundaries(address, codes):
    assert note_codes(address) == codes


@pytest.mark.parametrize(
    "c",
    ["\u00ad", "\u200e", "\u200f", "\u202a", "\u202b", "\u202c", "\u202d", "\u202e"]
    + ["\u2066", "\u2067", "\u2068", "\u2069"],
)
def test_soft_hyphen_and_direction_marks_are_invisible(c):
    assert note_codes(f"us{c}er@example.com") == ["invisible"]
    assert note_codes(f"jos\u00e9{c}@example.com") == ["invisible", "non_ascii"]
    assert note_codes(f'"a@{c}b"@example.com') == ["invisible", "quoted_local"]
