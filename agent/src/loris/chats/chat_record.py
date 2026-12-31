"""What the list of chats knows about each one.

Contract
--------
- ``ChatRecord``: ``{chat_identifier, title, workspace, provider_name, model_identifier,
  changed_at, parent_chat_identifier}``, frozen and strict. ``title`` is empty until the first
  message. ``parent_chat_identifier`` is the chat it was branched from, or ``None``.
- ``new_chat_record(...)``: a record with a new identifier and the current time.
- ``branch_of(record)``: a record for a new chat that begins as a copy of that one.
- ``title_from(text) -> str``: the first message on one line, at most 60 characters.

The conversation itself is in LangGraph's checkpoints, under the same identifier.

This module does NOT read or write the store (``chat_storage.py`` does).
"""

from datetime import UTC, datetime

from base_harness.config import HarnessDataModel
from base_harness.types import new_thread_id

_MAXIMUM_TITLE_CHARACTERS = 60


class ChatRecord(HarnessDataModel):
    """One chat, as the list of chats shows it."""

    chat_identifier: str
    title: str
    workspace: str
    provider_name: str
    model_identifier: str
    changed_at: datetime
    parent_chat_identifier: str | None


def new_chat_record(
    *,
    workspace: str,
    provider_name: str,
    model_identifier: str,
) -> ChatRecord:
    """Return the record of a chat that starts now."""
    return ChatRecord(
        chat_identifier=new_thread_id(),
        title="",
        workspace=workspace,
        provider_name=provider_name,
        model_identifier=model_identifier,
        changed_at=datetime.now(UTC),
        parent_chat_identifier=None,
    )


def branch_of(record: ChatRecord) -> ChatRecord:
    """Return the record of a chat that is branched from ``record``."""
    changes = {
        "chat_identifier": new_thread_id(),
        "parent_chat_identifier": record.chat_identifier,
    }

    return record.model_copy(update=changes)


def title_from(text: str) -> str:
    """Return ``text`` as a title."""
    line = " ".join(text.split())

    if len(line) <= _MAXIMUM_TITLE_CHARACTERS:
        return line

    return line[: _MAXIMUM_TITLE_CHARACTERS - 3] + "..."
