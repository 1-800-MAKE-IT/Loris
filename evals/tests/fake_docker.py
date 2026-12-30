"""A ``docker`` command for tests: a container is a folder, and its programs run on this machine.

Contract
--------
``python fake_docker.py <home> <docker arguments>``. ``<home>/images/<name>/`` is the content of
every new container of that image; ``<home>/containers/<number>/`` is a container, and
stays there after ``rm``, for a test to look at. Every command
is added to ``<home>/log.txt``, one JSON list a line.

It knows ``info``, ``pull``, ``image rm``, ``run``, ``exec``, ``cp`` and ``rm``, as
``harness_evals.docker`` uses them. The folders ``/app``, ``/testbed``, ``/tests``, ``/logs`` and
``/tmp`` in arguments and copied scripts become folders of the container, so the real shell code
of the package runs, in the machine's own bash.

A command whose JSON matches the regular expression in ``<home>/broken.txt`` fails instead.

It does NOT isolate anything.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from coding_harness.workspace.local_workspace import _find_bash

HOME = Path(sys.argv[1])
CONTAINER_FOLDERS = re.compile(r"(?<![\w.])/(app|testbed|tests|logs|tmp)\b")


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
    arguments = [on_this_machine(argument, container) for argument in arguments]

    if arguments[:2] == ["bash", "-c"]:
        # Windows changes the backslashes of a script that is given as an argument.
        script = container / "script.sh"
        script.write_text(arguments[2], encoding="utf-8", newline="\n")
        arguments = ["bash", script.as_posix(), *arguments[4:]]

    if arguments[0] in ("bash", "mkdir"):
        arguments = [_find_bash(), "-c", 'exec "$@"', "run", *arguments]

    return subprocess.run(arguments, cwd=container, check=False).returncode


def copy(source: str, target: str) -> None:
    """Copy a folder's content into a container."""
    name, _, folder = target.partition(":")
    container = HOME / "containers" / name
    copied = Path(on_this_machine(folder, container))
    shutil.copytree(source, copied, dirs_exist_ok=True)

    for script in copied.glob("*.sh"):
        text = on_this_machine(script.read_text(encoding="utf-8"), container)
        script.write_text(text, encoding="utf-8", newline="\n")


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

    if command == "run":
        start(arguments)
    elif command == "exec":
        return execute(arguments[1], arguments[2:])
    elif command == "cp":
        copy(*arguments)

    return 0


if __name__ == "__main__":
    sys.exit(main())
