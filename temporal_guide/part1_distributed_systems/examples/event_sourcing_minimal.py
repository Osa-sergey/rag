"""Event sourcing на 50 строк: счёт хранится как лог событий.

Текущее состояние = fold(события, начальное_состояние, применить).
Temporal Workflow History устроена ровно так же — только события «системные».

Запуск: ``python -m temporal_guide.part1_distributed_systems.examples.event_sourcing_minimal``
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Literal


@dataclass(frozen=True)
class AccountEvent:
    type: Literal["opened", "deposited", "withdrawn"]
    amount: int = 0


@dataclass(frozen=True)
class AccountState:
    opened: bool
    balance: int


def apply(state: AccountState, event: AccountEvent) -> AccountState:
    if event.type == "opened":
        return AccountState(opened=True, balance=0)
    if event.type == "deposited":
        return AccountState(opened=state.opened, balance=state.balance + event.amount)
    if event.type == "withdrawn":
        return AccountState(opened=state.opened, balance=state.balance - event.amount)
    raise ValueError(event.type)


def fold(events: Iterable[AccountEvent]) -> AccountState:
    state = AccountState(opened=False, balance=0)
    for event in events:
        state = apply(state, event)
    return state


if __name__ == "__main__":
    history = [
        AccountEvent("opened"),
        AccountEvent("deposited", 100),
        AccountEvent("deposited", 50),
        AccountEvent("withdrawn", 75),
    ]

    # Replay с нуля → текущее состояние.
    print("final state:", fold(history))

    # Восстановление до момента N (audit / debug).
    for i in range(len(history) + 1):
        print(f"after event {i}: {fold(history[:i])}")
