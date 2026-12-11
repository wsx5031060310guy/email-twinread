"""Grouping, notes, patterns and address display, on synthetic data."""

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
    ],
)
def test_display(raw, shown):
    assert display(raw) == shown
