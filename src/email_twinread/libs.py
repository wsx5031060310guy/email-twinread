"""Adapters for the eight validators, availability and version detection, --install-js."""

import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

LIBS = ["email-validator", "pydantic", "django", "validator", "zod", "yup", "joi", "html5"]
PY_LIBS = ["email-validator", "pydantic", "django"]
JS_LIBS = ["validator", "zod", "yup", "joi"]

JS_PINS = ["validator@13.15.35", "zod@4.6.7", "yup@1.7.1", "joi@18.3.2"]
NODE_TIMEOUT = 60
NPM_TIMEOUT = 120
NOT_INSTALLED = "not installed (run email-twinread --install-js, or run from a project that has it)"

HTML5_VERSION = "HTML Living Standard"
HTML5_ERROR = "does not match the HTML email pattern"
HTML5_PATTERN = re.compile(
    r"[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*"
)

RUNNER = Path(__file__).with_name("js_runner.js")


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "email-twinread" / "node"


def first_line(msg):
    msg = str(msg)
    lines = msg.splitlines()
    return (lines[0] if lines else "")[:200]


def _accept(s, value):
    return {"ok": True, "normalized": None if value == s else value}


def _reject(msg):
    return {"ok": False, "error": first_line(msg)}


# --- Python validators -------------------------------------------------------


def _load_email_validator():
    import email_validator

    def check(s):
        try:
            r = email_validator.validate_email(s, check_deliverability=False)
        except email_validator.EmailNotValidError as e:
            return _reject(str(e))
        return _accept(s, r.normalized)

    return check


def _load_pydantic():
    from pydantic import EmailStr, TypeAdapter, ValidationError

    adapter = TypeAdapter(EmailStr)

    def check(s):
        try:
            value = adapter.validate_python(s)
        except ValidationError as e:
            return _reject(e.errors()[0]["msg"])
        return _accept(s, value)

    return check


def _load_django():
    from django.conf import settings

    if not settings.configured:
        settings.configure(USE_I18N=False)
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    def check(s):
        try:
            validate_email(s)
        except ValidationError as e:
            return _reject(e.messages[0])
        return {"ok": True, "normalized": None}

    return check


def html5_sanitize(s):
    return s.replace("\n", "").replace("\r", "").strip("\t\n\f\r ")


def check_html5(s):
    value = html5_sanitize(s)
    if HTML5_PATTERN.fullmatch(value):
        return _accept(s, value)
    return _reject(HTML5_ERROR)


_PY_LOADERS = {
    "email-validator": _load_email_validator,
    "pydantic": _load_pydantic,
    "django": _load_django,
}
_py_checkers = {}


def _python_checker(name):
    if name not in _py_checkers:
        _py_checkers[name] = _PY_LOADERS[name]()
    return _py_checkers[name]


# --- Node validators ---------------------------------------------------------


def _run_node(addresses, names, paths):
    """Return (libraries, results) for the JS validators in `names`."""
    node = shutil.which("node")
    if node is None:
        return {n: _skipped(n, "node not found") for n in names}, None
    request = {"addresses": list(addresses), "libs": list(names), "paths": [str(p) for p in paths]}
    try:
        proc = subprocess.run(
            [node, str(RUNNER)],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=dict(os.environ),
            timeout=NODE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return {n: _skipped(n, "node timed out") for n in names}, None
    except OSError as e:
        return {n: _skipped(n, f"node failed to start: {first_line(e)}") for n in names}, None
    try:
        if proc.returncode != 0:
            raise ValueError(first_line(proc.stderr.strip()) or f"exit code {proc.returncode}")
        data = json.loads(proc.stdout)
    except ValueError as e:
        return {n: _skipped(n, f"node failed: {first_line(e)}") for n in names}, None

    libraries = {}
    for n in names:
        info = data["libraries"].get(n, {})
        if "error" in info:
            reason = NOT_INSTALLED if info["error"] == "not installed" else first_line(info["error"])
            libraries[n] = _skipped(n, reason)
        else:
            libraries[n] = {"name": n, "status": "ok", "version": info.get("version"), "reason": None}
    results = []
    for row in data["results"]:
        out = {}
        for n, r in row.items():
            out[n] = {"ok": True, "normalized": r.get("normalized")} if r["ok"] else _reject(r.get("error", ""))
        results.append(out)
    return libraries, results


def _skipped(name, reason):
    return {"name": name, "status": "skipped", "version": None, "reason": reason}


# --- public API ----------------------------------------------------------------


def run(addresses, libs=None, js_paths=None):
    """Check every address with every selected validator.

    Returns (libraries, results): `libraries` is a list of
    {"name", "status", "version", "reason"} in standard order; `results` has one
    dict per address mapping each available validator name to
    {"ok": True, "normalized": ...} or {"ok": False, "error": ...}.
    """
    selected = [n for n in LIBS if libs is None or n in libs]
    if js_paths is None:
        js_paths = [os.getcwd(), cache_dir()]
    info = {}
    checkers = {}
    for n in selected:
        if n in _PY_LOADERS:
            try:
                checkers[n] = _python_checker(n)
                info[n] = {"name": n, "status": "ok", "version": importlib.metadata.version(n), "reason": None}
            except Exception as e:  # noqa: BLE001 - any import problem means skipped
                info[n] = _skipped(n, f"import failed: {first_line(e)}")
        elif n == "html5":
            checkers[n] = check_html5
            info[n] = {"name": n, "status": "ok", "version": HTML5_VERSION, "reason": None}

    js_names = [n for n in selected if n in JS_LIBS]
    js_results = None
    if js_names:
        js_info, js_results = _run_node(addresses, js_names, js_paths)
        info.update(js_info)

    results = []
    for i, s in enumerate(addresses):
        row = {}
        for n in selected:
            if info[n]["status"] != "ok":
                continue
            if n in checkers:
                row[n] = checkers[n](s)
            else:
                row[n] = js_results[i][n]
        results.append(row)
    return [info[n] for n in selected], results


def install_js(log=None):
    """Install the pinned Node libraries into the cache folder. Returns True on success."""
    log = log or sys.stderr
    target = cache_dir()
    cmd = ["npm", "install", "--prefix", str(target), "--ignore-scripts", "--no-audit", "--no-fund", *JS_PINS]
    print(" ".join(cmd), file=log, flush=True)
    npm = shutil.which("npm")
    if npm is None:
        print("email-twinread: error: --install-js failed: npm not found", file=log)
        return False
    try:
        target.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [npm, *cmd[1:]],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=NPM_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        print(f"email-twinread: error: --install-js failed: npm install timed out after {NPM_TIMEOUT} seconds", file=log)
        return False
    except OSError as e:
        print(f"email-twinread: error: --install-js failed: npm install could not start: {e}", file=log)
        return False
    if proc.stdout:
        log.write(proc.stdout)
    if proc.returncode != 0:
        print(f"email-twinread: error: --install-js failed: npm install exited with code {proc.returncode}", file=log)
        return False
    return True
