"""Hello, Temporal — единственная activity."""
from __future__ import annotations

from temporalio import activity


@activity.defn
async def say_hello(name: str) -> str:
    return f"Hello, {name}!"
