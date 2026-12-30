"""Ticket 089: the coverage of both parts is one figure, or a sentence that says why not
(scripts/coverage_total.py)."""

import json
import os
import subprocess
import sys

import pytest

from sharelo.pytest_docs_audit import ROOT

SCRIPT = ROOT / "scripts" / "coverage_total.py"
JOBS = ("backend-1", "backend-2")


def measure(folder, number: int, lines: dict[str, list[int]]) -> None:
    from coverage import CoverageData

    part = folder / f"coverage-{number}"
    part.mkdir()
    data = CoverageData(basename=str(part / ".coverage"))
    data.add_lines({str(ROOT / "backend" / name): numbers for name, numbers in lines.items()})
    data.write()


@pytest.fixture
def total(tmp_path):
    folder, summary = tmp_path / "parts", tmp_path / "summary.md"
    folder.mkdir()

    def go(**results: str) -> tuple[str, str]:
        needs = {job: {"result": results.get(job.replace("-", "_"), "success")} for job in JOBS}
        done = subprocess.run(
            [sys.executable, str(SCRIPT), str(folder)],
            env={**os.environ, "NEEDS": json.dumps(needs), "GITHUB_STEP_SUMMARY": str(summary)},
            capture_output=True,
            text=True,
        )
        assert done.returncode == 0, done.stderr  # it never decides whether the run passed
        return summary.read_text() if summary.exists() else "", done.stdout

    go.folder = folder
    return go


# Two small files of ours, with their real first statements.
ONE, TWO = {"manage.py": [1, 2]}, {"sharelo/net.py": [1, 2, 3, 4, 5, 6]}


def test_both_parts_give_one_total(total):
    measure(total.folder, 1, ONE)
    measure(total.folder, 2, TWO)
    summary, said = total()
    figure = summary.removeprefix("coverage: ").removesuffix(" % of the backend\n")
    assert 0 < int(figure) <= 100
    assert "::warning::" not in said


def test_coverage_of_one_part_is_not_a_total(total):
    measure(total.folder, 1, ONE)
    summary, said = total(backend_2="failure")
    assert summary == ("coverage: not combined (no data from backend-2, which ended in failure)\n")
    assert f"::warning::{summary}" in said
    # Its upload failed although the job passed: still no figure.
    assert "no data from backend-2, which ended in success" in total()[0]


def test_a_part_that_passed_before_is_named(total):
    measure(total.folder, 2, TWO)
    summary, _ = total(backend_1="skipped")
    assert summary == (
        "coverage: not combined (backend-1 did not run, it had passed on the same code)\n"
    )


def test_a_failed_combine_says_why(total):
    measure(total.folder, 1, ONE)
    broken = total.folder / "coverage-2"
    broken.mkdir()
    (broken / ".coverage").write_text("not a database")
    summary, said = total()
    assert summary.startswith("coverage: not combined (")
    assert len(summary) > len("coverage: not combined ()\n")
    assert "::warning::" in said


def test_data_of_another_folder_is_not_a_figure(total):
    """It would say 0 %."""
    measure(total.folder, 1, ONE)
    measure(total.folder, 2, {"/elsewhere/backend/manage.py": [1, 2]})
    summary, said = total()
    assert summary.startswith("coverage: not combined (RuntimeError: coverage-2 holds no file of")
    assert "::warning::" in said


def test_when_no_part_ran_it_says_so_without_a_warning(total):
    line = (
        "coverage: not combined (no backend part ran: not needed, "
        "or it had passed on the same code)\n"
    )
    assert total(backend_1="skipped", backend_2="skipped") == (line, line)
