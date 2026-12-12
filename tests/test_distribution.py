"""The source distribution carries everything needed to run the test suite."""

import subprocess
import sys
import tarfile
from importlib.metadata import requires
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet


ROOT = Path(__file__).resolve().parents[1]


def test_pydantic_requirement_starts_at_supported_version():
    requirement = next(item for item in requires("email-twinread") if Requirement(item).name == "pydantic")
    assert Requirement(requirement).specifier == SpecifierSet(">=2.5")


def test_sdist_contains_test_inputs(tmp_path):
    subprocess.run(
        [sys.executable, "-m", "build", "--sdist", "--outdir", str(tmp_path), str(ROOT)],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    archive, = tmp_path.glob("email_twinread-*.tar.gz")
    with tarfile.open(archive) as source:
        names = {name.split("/", 1)[1] for name in source.getnames() if "/" in name}
    assert {
        "tests/test_cli.py",
        "tests/test_compare.py",
        "tests/test_fuzz.py",
        "tests/test_libs.py",
        "tests/test_distribution.py",
        "tests/expected.json",
        "tests/package.json",
        "tests/package-lock.json",
    } <= names
