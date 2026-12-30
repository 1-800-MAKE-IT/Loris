"""Shared by the benchmark tests: a small benchmark, a fake Docker and a fake model.

Contract
--------
- ``benchmark`` -> ``Path``: a ``v2`` folder with the tasks ``one`` and ``two``. Each is solved when
  ``answer.txt`` holds ``fixed`` and ``new.bin`` exists; the reference patch does both.
- ``docker_home`` -> ``Path``: the folder of ``fake_docker.py``, with the image of the tasks: a
  repository with ``answer.txt`` in ``/app``.
- ``docker`` -> ``Docker`` over that fake.
- ``make_run`` -> ``Callable[..., SuiteRun]``, called as ``(server, label="first", **changes)``: a
  run of both tasks. ``changes`` replace evaluation settings, and ``caps`` those of a turn.
- ``fix`` -> ``str``: a script that solves a task, half of it in a commit of its own.
- ``docker_log`` -> ``Callable[[], list[list[str]]]``: the commands Docker got.

Programs run for real in the machine's own bash; nothing is isolated, and no real Docker is used.
"""

import json
import subprocess
import sys
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from base_harness.testing import FakeModelServer, WireSurface
from coding_harness.application import load_configuration
from harness_evals.docker import Docker
from harness_evals.evaluation_settings import (
    BENCHMARK_CODING_SETTINGS,
    load_evaluation_settings,
)
from harness_evals.run_records import RunRecord
from harness_evals.suite_run import SuiteRun

TASK_FILE = """
[environment]
docker_image = "registry/image:tag"
cpus = 1
memory_mb = 4096
"""
TEST_SCRIPT = """
cd /app
echo "answer: $(cat answer.txt)"
echo "ran the tests" > /logs/verifier/run-script-stdout.txt
if [ "$(cat answer.txt)" = fixed ] && [ -f new.bin ]; then score=1; else score=0; fi
echo $score > /logs/verifier/reward.txt
"""
FIX = (
    "echo fixed > answer.txt; git config user.email x; git config user.name x; "
    "git commit -qam fix; printf '\\0\\377\\n' > new.bin"
)

type RunMaker = Callable[..., SuiteRun]


def git(folder: Path, *arguments: str) -> bytes:
    options = ["-c", "user.name=x", "-c", "user.email=x@x", "-c", "core.autocrlf=false"]
    command = ["git", "-C", str(folder), *options, *arguments]
    return subprocess.run(command, check=True, capture_output=True).stdout


@pytest.fixture
def docker_home(tmp_path: Path) -> Path:
    home = tmp_path / "docker"
    repository = home / "images" / "registry_image_tag" / "app"
    repository.mkdir(parents=True)
    (repository / "answer.txt").write_bytes(b"broken\n")
    git(repository, "init", "--quiet")
    git(repository, "config", "core.autocrlf", "false")
    git(repository, "add", "-A")
    git(repository, "commit", "--quiet", "-m", "start")
    return home


@pytest.fixture
def docker(docker_home: Path) -> Docker:
    fake = Path(__file__).parent / "fake_docker.py"
    return Docker((sys.executable, str(fake), str(docker_home)))


@pytest.fixture
def docker_log(docker_home: Path) -> Callable[[], list[list[str]]]:
    def read() -> list[list[str]]:
        lines = (docker_home / "log.txt").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    return read


@pytest.fixture
def benchmark(tmp_path: Path, docker_home: Path) -> Path:
    repository = docker_home / "images" / "registry_image_tag" / "app"
    (repository / "answer.txt").write_bytes(b"fixed\n")
    (repository / "new.bin").write_bytes(b"\x00\xff\n")
    git(repository, "add", "-A")
    patch = git(repository, "diff", "--cached", "--binary")
    git(repository, "reset", "--quiet", "--hard")

    folder = tmp_path / "v2"
    files = {
        "instruction.md": b"Fix the answer.\n",
        "task.toml": TASK_FILE.encode(),
        "tests/test.sh": TEST_SCRIPT.encode(),
        "solution/gold_patch.diff": patch,
    }
    sums = []
    for name in ("one", "two"):
        for path, content in files.items():
            file = folder / "tasks" / name / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
            sums.append(f"{sha256(content).hexdigest()}  tasks/{name}/{path}\n")
    (folder / "SHA256SUMS").write_text("".join(sums), encoding="utf-8", newline="\n")
    return folder


@pytest.fixture
def make_run(tmp_path: Path, benchmark: Path, docker: Docker) -> RunMaker:
    def make(server: FakeModelServer, label: str = "first", **changes: Any) -> SuiteRun:
        provider_settings, settings = load_configuration("anthropic", BENCHMARK_CODING_SETTINGS)
        address = server.base_url_for(WireSurface.ANTHROPIC)
        suites = {"development": ("one", "two")}
        budget = settings.turn_budget.model_copy(update=changes.pop("caps", {}))
        return SuiteRun(
            benchmark_folder=benchmark,
            docker=docker,
            evaluation=load_evaluation_settings().model_copy(update={"suites": suites, **changes}),
            provider_settings=provider_settings.model_copy(update={"base_url": address}),
            record=RunRecord(
                label=label,
                suite="development",
                harness_commit="a" * 40,
                provider="anthropic",
                settings=settings.model_copy(update={"turn_budget": budget}),
            ),
            folder=tmp_path / "runs" / label,
            keeps_images=False,
            report=lambda _: None,
        )

    return make


@pytest.fixture
def fix() -> str:
    return FIX
