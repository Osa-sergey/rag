"""Идемпотентность: разница между «в лоб» и «через ключ».

Запуск: ``python -m temporal_guide.part1_distributed_systems.examples.idempotency_demo``
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


@dataclass
class FakePaymentGateway:
    """Изображает внешний платёжный шлюз с идемпотентным ключом."""

    seen_keys: dict[str, str] = field(default_factory=dict)
    autoincrement: int = 0

    async def charge_naive(self, amount: int) -> str:
        """Не идемпотентно: каждый вызов создаёт новый charge."""
        self.autoincrement += 1
        return f"charge-{self.autoincrement}"

    async def charge_idempotent(self, amount: int, idempotency_key: str) -> str:
        """Идемпотентно: повторный запрос с тем же ключом вернёт тот же charge."""
        if idempotency_key in self.seen_keys:
            return self.seen_keys[idempotency_key]
        self.autoincrement += 1
        charge_id = f"charge-{self.autoincrement}"
        self.seen_keys[idempotency_key] = charge_id
        return charge_id


async def main() -> None:
    gw = FakePaymentGateway()

    # Имитация retry со стороны клиента: один заказ → три HTTP-вызова.
    naive_results = [await gw.charge_naive(amount=1000) for _ in range(3)]
    print(f"naive (BAD):       {naive_results}  ← три charge на один заказ!")

    idem_results = [
        await gw.charge_idempotent(amount=1000, idempotency_key="order-42")
        for _ in range(3)
    ]
    print(f"idempotent (GOOD): {idem_results}  ← один реальный charge")


if __name__ == "__main__":
    asyncio.run(main())
