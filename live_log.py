"""
Shared live-log channel between userbot (producer) and logs_bot (consumer).

Design:
  • userbot._ads_worker calls emit_nowait() after every ad send — fire-and-forget.
  • logs_bot runs a consumer coroutine that drains the queue and broadcasts
    lines to all subscriber Telegram user IDs.
  • Subscribers are stored in memory (_subscribers set) and persisted to the
    DB (settings key "logs_bot_subscribers") so they survive restarts.

Queue item format:
  ("line",    text)  — batched with nearby lines into one Telegram message.
  ("instant", text)  — sent immediately as a standalone message (cycle
                        start / end summaries).
"""
import asyncio

# Created by init() — must be called before any emit.
_queue: asyncio.Queue | None = None

# In-memory set of subscriber Telegram user IDs.
_subscribers: set[int] = set()


def init() -> None:
    """Initialise the shared queue.  Call once at process startup."""
    global _queue
    _queue = asyncio.Queue(maxsize=50_000)


def emit_line(text: str) -> None:
    """Enqueue a per-send log line (will be batched).  Non-blocking."""
    if _queue is not None and _subscribers:
        try:
            _queue.put_nowait(("line", text))
        except asyncio.QueueFull:
            pass


def emit_instant(text: str) -> None:
    """Enqueue a cycle-level message (sent immediately as its own message)."""
    if _queue is not None and _subscribers:
        try:
            _queue.put_nowait(("instant", text))
        except asyncio.QueueFull:
            pass


def add_subscriber(user_id: int) -> None:
    _subscribers.add(user_id)


def remove_subscriber(user_id: int) -> None:
    _subscribers.discard(user_id)


def get_subscribers() -> frozenset[int]:
    return frozenset(_subscribers)


def load_subscribers(ids: list[int]) -> None:
    """Bulk-load subscriber IDs at startup (from DB)."""
    _subscribers.update(ids)
