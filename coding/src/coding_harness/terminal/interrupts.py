"""Ctrl+C stops the work, not the program.

Contract
--------
- ``Interrupted``: the user stopped the work.
- ``async run_interruptible(work) -> T``: awaits ``work`` as a task of its own. Ctrl+C cancels
  that task, and once it has cleaned up, ``Interrupted`` is raised here. Pressing it again only
  cancels again.

Python's own handler would end the program at the second Ctrl+C, so it is replaced while the work
runs, and put back afterwards. Must be called from the main thread, like every signal handler.

A cancellation from anywhere else goes on as usual. This module does NOT read the keyboard: at a
prompt, Ctrl+C is a key (``user_input.py``).
"""

import asyncio
import signal
from collections.abc import Coroutine
from types import FrameType
from typing import Any


class Interrupted(Exception):  # noqa: N818  # it is an event, not an error
    """The user stopped the work with Ctrl+C."""


async def run_interruptible[T](work: Coroutine[Any, Any, T]) -> T:
    """Await ``work``; see the contract."""
    loop = asyncio.get_running_loop()
    task = loop.create_task(work)
    was_interrupted = False

    def interrupt(_signal_number: int, _frame: FrameType | None) -> None:
        nonlocal was_interrupted
        was_interrupted = True
        loop.call_soon_threadsafe(task.cancel)

    previous_handler = signal.signal(signal.SIGINT, interrupt)

    try:
        return await task
    except asyncio.CancelledError:
        if was_interrupted:
            raise Interrupted from None

        raise
    finally:
        signal.signal(signal.SIGINT, previous_handler)
