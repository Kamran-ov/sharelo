#!/usr/bin/env python3
"""One coverage figure from the parts of the backend tests (ticket 089).

    coverage_total.py <folder>      with coverage-1/.coverage and coverage-2/.coverage in it

NEEDS is the workflow's record of the jobs. There is no threshold and this never fails the run,
but it never says a wrong figure either: without the data of every part it writes
`coverage: not combined (<reason>)` to the summary, and a warning on the run.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # test_prod_settings reads every file under scripts/
sys.path.insert(0, str(Path(__file__).parent))
from ci_paths import BACKEND_JOBS  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def missing(folder: Path, results: dict[str, str]) -> str:
    """Why there is no total, or "" when the data of every part is there."""
    for number, job in enumerate(BACKEND_JOBS, 1):
        if (folder / f"coverage-{number}" / ".coverage").is_file():
            continue
        if results.get(job) == "skipped":
            return f"{job} did not run, it had passed on the same code"
        return f"no data from {job}, which ended in {results.get(job, 'an unknown state')}"
    return ""


def combined(folder: Path) -> str:
    files = [str(folder / f"coverage-{n}" / ".coverage") for n in range(1, len(BACKEND_JOBS) + 1)]
    # `coverage combine` only warns about a file it cannot read, and the total would be too small.
    from coverage import CoverageData

    for file in files:
        data = CoverageData(basename=file)
        data.read()
        # Lines of files in another folder would count as not covered: 0 %, without a word.
        if not any(Path(name).is_relative_to(BACKEND) for name in data.measured_files()):
            raise RuntimeError(f"{Path(file).parent.name} holds no file of {BACKEND}")
    with tempfile.TemporaryDirectory() as scratch:
        data = f"--data-file={scratch}/total"
        for args in (["combine", "--keep", data, *files], ["report", data, "--format=total"]):
            done = subprocess.run(
                [sys.executable, "-m", "coverage", *args],
                cwd=BACKEND,
                capture_output=True,
                text=True,
                timeout=90,
            )
            if done.returncode != 0:
                said = (done.stdout + done.stderr).strip().splitlines() or ["no output"]
                raise RuntimeError(said[-1])
    return done.stdout.strip()


def total(folder: Path, results: dict[str, str]) -> str:
    reason = missing(folder, results)
    if not reason:
        try:
            return f"coverage: {combined(folder)} % of the backend"
        except Exception as error:  # whatever it is, it belongs in the summary
            reason = f"{type(error).__name__}: {error}".splitlines()[0]
    return f"coverage: not combined ({reason})"


def main(argv: list[str]) -> int:
    results = {job: value["result"] for job, value in json.loads(os.environ["NEEDS"]).items()}
    none_ran = all(results.get(job) == "skipped" for job in BACKEND_JOBS)
    if none_ran:
        why = "no backend part ran: not needed, or it had passed on the same code"
        line = f"coverage: not combined ({why})"
    else:
        line = total(Path(argv[0]), results)
    print(line)
    if "not combined" in line and not none_ran:  # nothing went wrong when none was to run
        print(f"::warning::{line}")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as file:
            file.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
