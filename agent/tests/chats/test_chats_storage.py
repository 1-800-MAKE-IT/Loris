"""The file that holds every chat.

Contract under test (``chat_storage.py``, ``chat_record.py``):
- a record comes back as it was saved, and an unknown chat is ``None``;
- a folder's chats are listed with the last changed first, and no other folder's;
- a chat that is open cannot be opened by another process, and can once that one has ended;
- two processes may create the file at the same moment.

The other processes are real, because a file lock treats one process differently.
"""

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.base import empty_checkpoint

from base_harness.errors import ConfigurationError
from loris.chats import ChatRecord, new_chat_record, open_chat_storage

HOLD_THE_LOCK = """
import os, sys
from filelock import FileLock
with FileLock(sys.argv[1]):
    print("held", flush=True)
    sys.stdin.read()
    os._exit(1)
"""
OPEN_THE_STORAGE = """
import asyncio, pathlib, sys
from loris.chats import open_chat_storage
async def main():
    async with open_chat_storage(pathlib.Path(sys.argv[1])):
        pass
asyncio.run(main())
"""


def record(workspace: str, title: str) -> ChatRecord:
    new = new_chat_record(workspace=workspace, provider_name="p", model_identifier="m")
    return new.model_copy(update={"title": title})


async def test_records_are_listed_by_folder_and_last_change(tmp_path: Path) -> None:
    first, second, other = record("a", "first"), record("a", "second"), record("b", "other")

    async with open_chat_storage(tmp_path) as storage:
        for saved in (first, second, other, first):
            await storage.save(saved)
            await asyncio.sleep(0.01)

    async with open_chat_storage(tmp_path) as storage:
        listed = await storage.chats_of("a")
        assert [chat.title for chat in listed] == ["first", "second"]
        assert listed[0].changed_at > first.changed_at
        found = await storage.find(other.chat_identifier)
        assert found == other.model_copy(update={"changed_at": found and found.changed_at})
        assert await storage.find("unknown") is None


async def test_a_chat_is_open_in_one_process_only(tmp_path: Path) -> None:
    async with open_chat_storage(tmp_path) as storage:
        lock_file = str(tmp_path / "locks" / "chat-1.lock")
        with subprocess.Popen(
            [sys.executable, "-c", HOLD_THE_LOCK, lock_file],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as other:
            assert other.stdout is not None
            assert other.stdout.readline().strip() == b"held"
            with (
                pytest.raises(ConfigurationError, match="open in another terminal"),
                storage.lock("chat-1"),
            ):
                pass
            with storage.lock("chat-2"):
                pass
            assert other.stdin is not None
            other.stdin.close()  # It ends without releasing the lock.

        with storage.lock("chat-1"):
            pass


async def test_two_processes_may_create_the_file_together(tmp_path: Path) -> None:
    arguments = [sys.executable, "-c", OPEN_THE_STORAGE, str(tmp_path / "home")]

    processes = [await asyncio.create_subprocess_exec(*arguments) for _ in range(4)]

    assert [await process.wait() for process in processes] == [0, 0, 0, 0]


async def test_a_deleted_chat_leaves_nothing_behind(tmp_path: Path) -> None:
    kept, deleted = record("a", "kept"), record("a", "deleted")

    async with open_chat_storage(tmp_path) as storage:
        for saved in (kept, deleted):
            await storage.save(saved)
            config = {"configurable": {"thread_id": saved.chat_identifier, "checkpoint_ns": ""}}
            await storage.checkpointer.aput(config, empty_checkpoint(), {}, {})  # type: ignore[arg-type]

        with storage.lock(deleted.chat_identifier), pytest.raises(ConfigurationError):
            await storage.delete(deleted.chat_identifier)

        await storage.delete(deleted.chat_identifier)

        with pytest.raises(ConfigurationError, match="deleted this chat"):
            await storage.rename(deleted.chat_identifier, "back")  # Nor does it come back.

        assert [chat.title for chat in await storage.chats_of("a")] == ["kept"]
        stored = [item async for item in storage.checkpointer.alist(None)]
        threads = [item.config["configurable"]["thread_id"] for item in stored]
        assert threads == [kept.chat_identifier]
