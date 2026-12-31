"""A ``docker`` command for tests: a container is a folder, and its programs run on this machine.

Contract
--------
``python fake_docker.py <home> <docker arguments>``. ``<home>/images/<name>/`` is the content of
every new container of that image; ``<home>/containers/<number>/`` is a container, and
stays there after ``rm``, for a test to look at. Every command
is added to ``<home>/log.txt``, one JSON list a line.

It knows ``info``, ``pull``, ``build``, ``image rm``, ``run``, ``exec`` and ``rm``, as
``harness_evals`` uses them. The folders ``/testbed`` and ``/tmp`` in arguments, and in a script
that ends the tests, become folders of the container, so the real shell code of the package runs,
in the machine's own bash. The judge is a stand-in: "all passed" in the log is a pass.

When ``<home>/vanish.txt`` exists, no program runs in any container. A command whose JSON matches
the regular expression in ``<home>/broken.txt`` fails instead.

It does NOT isolate anything.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from loris.workspace.local_workspace import _find_bash

HOME = Path(sys.argv[1])
CONTAINER_FOLDERS = re.compile(r"(?<![\w.])/(testbed|tmp)\b")


def on_this_machine(text: str, container: Path) -> str:
    """Return ``text`` with the container's folders replaced by real ones."""
    return CONTAINER_FOLDERS.sub(lambda match: f"{container.as_posix()}/{match[1]}", text)


def start(arguments: list[str]) -> None:
    """Create a container and print its name."""
    image = arguments[-2].replace(":", "_").replace("/", "_")
    folder = HOME / "containers" / str(len(list((HOME / "containers").iterdir())) + 1)
    shutil.copytree(HOME / "images" / image, folder)
    (folder / "tmp").mkdir()
    print(folder.name)


def execute(name: str, arguments: list[str]) -> int:
    """Run a program in a container."""
    container = HOME / "containers" / name

    if (HOME / "vanish.txt").is_file():
        return 1

    arguments = [on_this_machine(argument, container) for argument in arguments]

    if arguments[:2] == ["bash", "-c"]:
        # Windows changes the backslashes of a script that is given as an argument.
        script = container / "script.sh"
        script.write_text(arguments[2], encoding="utf-8", newline="\n")
        arguments = ["bash", script.as_posix(), *arguments[4:]]

    if arguments[0] in ("bash", "mkdir"):
        arguments = [_find_bash(), "-c", 'exec "$@"', "run", *arguments]

    given = sys.stdin.buffer.read()
    if b"End Test Output" in given:
        given = on_this_machine(given.decode("utf-8"), container).encode("utf-8")

    return subprocess.run(arguments, cwd=container, input=given, check=False).returncode


def judge() -> None:
    """Print a report for the log on the standard input, as the official code does."""
    log = json.load(sys.stdin)["log"]
    is_passed = "all passed" in log and ">>>>> Test Exit Code: 0" in log
    print(json.dumps({"resolved": is_passed, "infra_failure": "no space left" in log}))


def main() -> int:
    """Do what the arguments say."""
    command, *arguments = sys.argv[2:]
    (HOME / "containers").mkdir(exist_ok=True)

    with (HOME / "log.txt").open("a", encoding="utf-8") as log:
        log.write(json.dumps([command, *arguments]) + "\n")

    broken = HOME / "broken.txt"
    if broken.is_file() and re.search(broken.read_text(), json.dumps([command, *arguments])):
        print("the daemon does not answer", file=sys.stderr)
        return 1

    if [command, *arguments][:2] == ["image", "inspect"]:
        return 1  # Nothing is here before it is pulled or built.

    if command == "run" and "--detach" in arguments:
        start(arguments)
    elif command == "run":
        judge()
    elif command == "exec":
        return execute(arguments[1], arguments[2:])

    return 0


if __name__ == "__main__":
    sys.exit(main())
