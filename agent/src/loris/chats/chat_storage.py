"""The one file that holds every chat, and the lock that keeps a chat to one terminal.

Contract
--------
- ``open_chat_storage(folder: Path)``: an async context manager that yields a ``ChatStorage``
  over ``<folder>/chats.sqlite``, creating both. LangGraph's checkpoint saver and its store share
  the file.
- ``ChatStorage``:
  - ``checkpointer``: for ``build_chat_graph``;
  - ``save(record)``: adds or replaces a record, with the current time as ``changed_at``. The
    store's own time has whole seconds only;
  - ``find(chat_identifier) -> ChatRecord | None``;
  - ``chats_of(workspace) -> tuple[ChatRecord, ...]``: those of one folder, last changed first, at
    most ``MAXIMUM_LISTED_CHATS``;
  - ``rename(chat_identifier, title)``: for a chat that no terminal has open.
    ``ConfigurationError`` when it was deleted meanwhile;
  - ``delete(chat_identifier)``: removes the record and the whole conversation, for good;
  - ``lock(chat_identifier)``: a context manager. ``ConfigurationError`` at once when another
    process has the chat open. The operating system frees the lock of a process that dies.

Two processes that create the tables at the same moment make SQLite fail, so a lock guards that.

The file is trusted, as LangGraph can rebuild Python objects from it: it lives in the user's own
folder and only this program writes it. This module does NOT read conversations.
"""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

from filelock import FileLock, Timeout
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.store.base import BaseStore
from langgraph.store.sqlite.aio import AsyncSqliteStore

from base_harness.config import validate_settings
from base_harness.errors import ConfigurationError
from loris.chats.chat_record import ChatRecord, title_from

MAXIMUM_LISTED_CHATS: Final = 100

_NAMESPACE: Final = ("chats",)


class ChatStorage:
    """Every chat of this user."""

    def __init__(
        self, *, checkpointer: BaseCheckpointSaver[str], store: BaseStore, lock_folder: Path
    ) -> None:
        self.checkpointer = checkpointer
        self._store = store
        self._lock_folder = lock_folder

    # ---- Records ----

    async def save(self, record: ChatRecord) -> None:
        """Add or replace ``record``, as changed now."""
        saved = record.model_copy(update={"changed_at": datetime.now(UTC)})

        await self._store.aput(_NAMESPACE, saved.chat_identifier, saved.model_dump(mode="json"))

    async def rename(self, chat_identifier: str, title: str) -> None:
        """Give a chat that no terminal has open another title."""
        with self.lock(chat_identifier):
            record = await self.find(chat_identifier)

            if record is None:
                raise ConfigurationError("Another terminal deleted this chat.")

            await self.save(record.model_copy(update={"title": title_from(title)}))

    async def delete(self, chat_identifier: str) -> None:
        """Remove a chat that no terminal has open."""
        with self.lock(chat_identifier):
            await self.checkpointer.adelete_thread(chat_identifier)
            await self._store.adelete(_NAMESPACE, chat_identifier)

    async def find(self, chat_identifier: str) -> ChatRecord | None:
        """Return the record of a chat, if there is one."""
        item = await self._store.aget(_NAMESPACE, chat_identifier)

        return None if item is None else validate_settings(item.value, ChatRecord)

    async def chats_of(self, workspace: str) -> tuple[ChatRecord, ...]:
        """Return the chats of the folder ``workspace``, last changed first."""
        items = await self._store.asearch(
            _NAMESPACE, filter={"workspace": workspace}, limit=MAXIMUM_LISTED_CHATS
        )
        records = [validate_settings(item.value, ChatRecord) for item in items]

        return tuple(sorted(records, key=lambda record: record.changed_at, reverse=True))

    # ---- One terminal per chat ----

    @contextmanager
    def lock(self, chat_identifier: str) -> Iterator[None]:
        """Hold the chat while the block runs."""
        try:
            with FileLock(self._lock_folder / f"{chat_identifier}.lock", timeout=0):
                yield
        except Timeout as error:
            raise ConfigurationError(
                "This chat is open in another terminal.",
                hint="Close it there, or start a new chat here.",
            ) from error


@asynccontextmanager
async def open_chat_storage(folder: Path) -> AsyncIterator[ChatStorage]:
    """Open the chats kept in ``folder``."""
    lock_folder = folder / "locks"
    lock_folder.mkdir(parents=True, exist_ok=True)
    path = str(folder / "chats.sqlite")

    async with (
        AsyncSqliteSaver.from_conn_string(path) as checkpointer,
        AsyncSqliteStore.from_conn_string(path) as store,
    ):
        with FileLock(lock_folder / "setup.lock"):
            await checkpointer.setup()
            await store.setup()

        yield ChatStorage(checkpointer=checkpointer, store=store, lock_folder=lock_folder)
