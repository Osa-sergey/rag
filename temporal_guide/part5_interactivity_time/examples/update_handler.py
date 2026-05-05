"""@workflow.update: атомарный read-modify-write.

Запуск: ``python -m pytest temporal_guide/part5_interactivity_time/examples/update_handler.py -v``
"""
from __future__ import annotations

from dataclasses import dataclass

import pytest
from temporalio import workflow
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker


@dataclass
class Item:
    sku: str
    price: int


@dataclass
class CartTotal:
    item_count: int
    amount: int


@workflow.defn
class CartWorkflow:
    def __init__(self) -> None:
        self.items: list[Item] = []
        self._closed = False

    @workflow.update
    async def add_item(self, item: Item) -> CartTotal:
        self.items.append(item)
        return CartTotal(item_count=len(self.items), amount=sum(i.price for i in self.items))

    @workflow.update.validator(add_item)
    def _validate_add(self, item: Item) -> None:
        if item.price < 0:
            raise ValueError("price must be non-negative")

    @workflow.signal
    def checkout(self) -> None:
        self._closed = True

    @workflow.query
    def total(self) -> int:
        return sum(i.price for i in self.items)

    @workflow.run
    async def run(self) -> int:
        await workflow.wait_condition(lambda: self._closed)
        return sum(i.price for i in self.items)


@pytest.mark.asyncio
async def test_update_returns_total_atomically() -> None:
    async with await WorkflowEnvironment.start_local() as env:
        async with Worker(
            env.client,
            task_queue="cart-tq",
            workflows=[CartWorkflow],
        ):
            handle = await env.client.start_workflow(
                CartWorkflow.run,
                id="cart-1", task_queue="cart-tq",
            )

            t1 = await handle.execute_update(CartWorkflow.add_item, Item("a", 100))
            assert t1.item_count == 1 and t1.amount == 100

            t2 = await handle.execute_update(CartWorkflow.add_item, Item("b", 250))
            assert t2.item_count == 2 and t2.amount == 350

            await handle.signal(CartWorkflow.checkout)
            assert await handle.result() == 350
