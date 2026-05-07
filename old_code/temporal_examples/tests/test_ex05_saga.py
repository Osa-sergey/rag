"""
Тесты для Example 05: Saga Pattern.

Демонстрирует:
  - Успешное бронирование (все шаги ok)
  - Ошибка → компенсации в обратном порядке
"""

import pytest

from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from temporal_examples.ex05_saga_compensation.definitions import (
    TripBookingSagaWorkflow,
    TripBookingInput,
    book_flight,
    cancel_flight,
    book_hotel,
    cancel_hotel,
    book_car,
    cancel_car,
    charge_customer,
)


TASK_QUEUE = "test-saga"
ALL_ACTIVITIES = [
    book_flight, cancel_flight,
    book_hotel, cancel_hotel,
    book_car, cancel_car,
    charge_customer,
]


class TestTripBookingSaga:
    """Тесты saga pattern."""

    @pytest.mark.asyncio
    async def test_successful_booking(self):
        """Все шаги успешны → полное бронирование."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[TripBookingSagaWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    TripBookingSagaWorkflow.run,
                    TripBookingInput(
                        trip_id="TRIP-001",
                        customer_id="CUST-001",
                        destination="Paris",
                    ),
                    id="test-saga-success",
                    task_queue=TASK_QUEUE,
                )

                assert result.success is True
                assert "flight" in result.bookings
                assert "hotel" in result.bookings
                assert "car" in result.bookings
                assert "payment" in result.bookings
                assert len(result.compensations) == 0

    @pytest.mark.asyncio
    async def test_failure_at_hotel_compensates_flight(self):
        """Ошибка на hotel → откат flight."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[TripBookingSagaWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    TripBookingSagaWorkflow.run,
                    TripBookingInput(
                        trip_id="TRIP-002",
                        customer_id="CUST-002",
                        destination="Tokyo",
                        fail_at_step="hotel",
                    ),
                    id="test-saga-fail-hotel",
                    task_queue=TASK_QUEUE,
                )

                assert result.success is False
                assert "hotel" in result.error
                # Flight was booked → should be compensated
                assert len(result.compensations) == 1
                assert "FL-TRIP-002" in result.compensations[0]

    @pytest.mark.asyncio
    async def test_failure_at_payment_compensates_all(self):
        """Ошибка на payment → откат car, hotel, flight (reverse order)."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[TripBookingSagaWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    TripBookingSagaWorkflow.run,
                    TripBookingInput(
                        trip_id="TRIP-003",
                        customer_id="CUST-003",
                        destination="London",
                        fail_at_step="payment",
                    ),
                    id="test-saga-fail-payment",
                    task_queue=TASK_QUEUE,
                )

                assert result.success is False
                assert "payment" in result.error
                # 3 compensations: car, hotel, flight (reverse order)
                assert len(result.compensations) == 3
                assert "CR-TRIP-003" in result.compensations[0]  # car first (reversed)
                assert "HT-TRIP-003" in result.compensations[1]  # then hotel
                assert "FL-TRIP-003" in result.compensations[2]  # then flight

    @pytest.mark.asyncio
    async def test_no_car_booking(self):
        """Бронирование без машины."""
        async with await WorkflowEnvironment.start_local() as env:
            async with Worker(
                env.client,
                task_queue=TASK_QUEUE,
                workflows=[TripBookingSagaWorkflow],
                activities=ALL_ACTIVITIES,
            ):
                result = await env.client.execute_workflow(
                    TripBookingSagaWorkflow.run,
                    TripBookingInput(
                        trip_id="TRIP-004",
                        customer_id="CUST-004",
                        destination="Berlin",
                        need_car=False,
                    ),
                    id="test-saga-no-car",
                    task_queue=TASK_QUEUE,
                )

                assert result.success is True
                assert "car" not in result.bookings
                assert "flight" in result.bookings
                assert "hotel" in result.bookings
