"""Saga «руками» — для контраста с тем, что даст Temporal в Части VI.

Пример: book_flight → book_hotel → charge_card. Если шаг падает —
делаем компенсацию для всех уже выполненных шагов в обратном порядке.

Минусы такой реализации:
- состояние saga не durable — упал процесс, потеряли стек компенсаций;
- ретраев нет;
- никакого UI / истории / observability.

Запуск: ``python -m temporal_guide.part1_distributed_systems.examples.saga_choreography_vs_orchestration``
"""
from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Awaitable, Callable


@dataclass
class Booking:
    flight: str | None = None
    hotel: str | None = None
    charge: str | None = None


async def book_flight() -> str:
    return "FL-1"


async def cancel_flight(confirmation: str) -> None:
    print(f"compensate: cancel flight {confirmation}")


async def book_hotel() -> str:
    return "HT-9"


async def cancel_hotel(confirmation: str) -> None:
    print(f"compensate: cancel hotel {confirmation}")


async def charge_card(amount: int) -> str:
    if random.random() < 0.5:
        raise RuntimeError("card declined")
    return "CH-7"


async def naive_saga() -> Booking:
    booking = Booking()
    compensations: list[Callable[[], Awaitable[None]]] = []
    try:
        booking.flight = await book_flight()
        compensations.append(lambda: cancel_flight(booking.flight or ""))

        booking.hotel = await book_hotel()
        compensations.append(lambda: cancel_hotel(booking.hotel or ""))

        booking.charge = await charge_card(amount=1000)
        return booking
    except Exception as exc:
        print(f"saga failed: {exc}; rolling back")
        for comp in reversed(compensations):
            try:
                await comp()
            except Exception as comp_exc:
                # ← Здесь без Temporal у нас нет durable retry компенсации.
                print(f"compensation failed and forgotten: {comp_exc}")
        raise


if __name__ == "__main__":
    random.seed(42)
    try:
        result = asyncio.run(naive_saga())
        print("booked:", result)
    except Exception as exc:
        print("not booked:", exc)
