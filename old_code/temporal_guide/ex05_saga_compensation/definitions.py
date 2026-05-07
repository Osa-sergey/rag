"""
Example 05 — Saga Pattern: компенсирующие транзакции.

Демонстрирует:
  - Saga pattern для распределённых транзакций
  - Стек компенсаций: при ошибке — откат в обратном порядке
  - Каждый шаг имеет пару: action + compensation

Сценарий: Trip Booking
  1. book_flight() + cancel_flight()
  2. book_hotel() + cancel_hotel()
  3. book_car() + cancel_car()
  4. charge_customer() — если упадёт, откатываем 3→2→1

Ключевая идея:
  В распределённых системах нет "ROLLBACK" как в ACID.
  Saga — паттерн, где каждый шаг имеет компенсацию.
  При ошибке компенсации выполняются в обратном порядке.
  Temporal гарантирует, что все компенсации будут выполнены (durable).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from temporalio import activity, workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError


# =========================================================================
# Data Models
# =========================================================================

@dataclass
class TripBookingInput:
    """Вход: параметры бронирования поездки."""
    trip_id: str
    customer_id: str
    destination: str
    flight_class: str = "economy"
    hotel_nights: int = 3
    need_car: bool = True
    # Для тестирования: можно задать, на каком шаге упасть
    fail_at_step: str | None = None


@dataclass
class BookingResult:
    """Общий результат бронирования."""
    trip_id: str
    success: bool
    bookings: dict = field(default_factory=dict)
    compensations: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class FlightBooking:
    confirmation_id: str
    airline: str
    status: str = "confirmed"


@dataclass
class HotelBooking:
    confirmation_id: str
    hotel_name: str
    nights: int
    status: str = "confirmed"


@dataclass
class CarRental:
    confirmation_id: str
    company: str
    status: str = "confirmed"


# =========================================================================
# Activities: actions + compensations
# =========================================================================

# --- Flight ---

@activity.defn
async def book_flight(trip_id: str, destination: str, flight_class: str) -> FlightBooking:
    """Бронирование авиабилета."""
    activity.logger.info(f"Booking {flight_class} flight to {destination}")
    return FlightBooking(
        confirmation_id=f"FL-{trip_id}-001",
        airline="MockAir",
    )


@activity.defn
async def cancel_flight(confirmation_id: str) -> str:
    """Компенсация: отмена авиабилета."""
    activity.logger.info(f"Cancelling flight {confirmation_id}")
    return f"Flight {confirmation_id} cancelled"


# --- Hotel ---

@activity.defn
async def book_hotel(trip_id: str, destination: str, nights: int) -> HotelBooking:
    """Бронирование отеля."""
    activity.logger.info(f"Booking hotel in {destination} for {nights} nights")
    return HotelBooking(
        confirmation_id=f"HT-{trip_id}-001",
        hotel_name="MockHotel Grand",
        nights=nights,
    )


@activity.defn
async def cancel_hotel(confirmation_id: str) -> str:
    """Компенсация: отмена бронирования отеля."""
    activity.logger.info(f"Cancelling hotel {confirmation_id}")
    return f"Hotel {confirmation_id} cancelled"


# --- Car ---

@activity.defn
async def book_car(trip_id: str, destination: str) -> CarRental:
    """Бронирование автомобиля."""
    activity.logger.info(f"Booking car rental in {destination}")
    return CarRental(
        confirmation_id=f"CR-{trip_id}-001",
        company="MockRentals",
    )


@activity.defn
async def cancel_car(confirmation_id: str) -> str:
    """Компенсация: отмена аренды."""
    activity.logger.info(f"Cancelling car rental {confirmation_id}")
    return f"Car rental {confirmation_id} cancelled"


# --- Payment ---

@activity.defn
async def charge_customer(customer_id: str, amount: float) -> dict:
    """Списание средств с клиента."""
    activity.logger.info(f"Charging customer {customer_id}: ${amount}")
    return {"transaction_id": f"PAY-{customer_id}-001", "amount": amount}


# =========================================================================
# Saga Workflow
# =========================================================================

@workflow.defn
class TripBookingSagaWorkflow:
    """
    Trip Booking Saga.

    Реализует паттерн Saga:
      - Каждый шаг добавляет компенсацию в стек
      - При ошибке — выполняются все компенсации в обратном порядке
      - Temporal гарантирует выполнение всех компенсаций

    Порядок:
      book_flight → book_hotel → book_car → charge_customer
      Ошибка на любом шаге → компенсации в обратном порядке
    """

    @workflow.run
    async def run(self, input: TripBookingInput) -> BookingResult:
        # Стек компенсаций: (activity_fn, args)
        compensations: list[tuple] = []
        bookings: dict = {}

        retry_policy = RetryPolicy(
            initial_interval=timedelta(seconds=1),
            maximum_attempts=3,
        )

        try:
            # Step 1: Book flight
            self._check_fail(input, "flight")
            flight = await workflow.execute_activity(
                book_flight,
                args=[input.trip_id, input.destination, input.flight_class],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )
            compensations.append((cancel_flight, [flight.confirmation_id]))
            bookings["flight"] = {
                "confirmation_id": flight.confirmation_id,
                "airline": flight.airline,
            }

            # Step 2: Book hotel
            self._check_fail(input, "hotel")
            hotel = await workflow.execute_activity(
                book_hotel,
                args=[input.trip_id, input.destination, input.hotel_nights],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )
            compensations.append((cancel_hotel, [hotel.confirmation_id]))
            bookings["hotel"] = {
                "confirmation_id": hotel.confirmation_id,
                "hotel_name": hotel.hotel_name,
                "nights": hotel.nights,
            }

            # Step 3: Book car (optional)
            if input.need_car:
                self._check_fail(input, "car")
                car = await workflow.execute_activity(
                    book_car,
                    args=[input.trip_id, input.destination],
                    start_to_close_timeout=timedelta(seconds=30),
                    retry_policy=retry_policy,
                )
                compensations.append((cancel_car, [car.confirmation_id]))
                bookings["car"] = {
                    "confirmation_id": car.confirmation_id,
                    "company": car.company,
                }

            # Step 4: Charge customer
            self._check_fail(input, "payment")
            payment = await workflow.execute_activity(
                charge_customer,
                args=[input.customer_id, 1500.0],
                start_to_close_timeout=timedelta(seconds=30),
                retry_policy=retry_policy,
            )
            bookings["payment"] = payment

            return BookingResult(
                trip_id=input.trip_id,
                success=True,
                bookings=bookings,
            )

        except Exception as e:
            # Saga compensation: откат в обратном порядке
            compensation_results = []
            for comp_fn, comp_args in reversed(compensations):
                try:
                    result = await workflow.execute_activity(
                        comp_fn,
                        args=comp_args,
                        start_to_close_timeout=timedelta(seconds=30),
                        retry_policy=RetryPolicy(maximum_attempts=5),
                    )
                    compensation_results.append(str(result))
                except Exception as comp_error:
                    compensation_results.append(f"FAILED: {comp_error}")

            return BookingResult(
                trip_id=input.trip_id,
                success=False,
                bookings=bookings,
                compensations=compensation_results,
                error=str(e),
            )

    @staticmethod
    def _check_fail(input: TripBookingInput, step: str) -> None:
        """Вспомогательный метод для тестирования: бросает ошибку на заданном шаге."""
        if input.fail_at_step == step:
            raise ApplicationError(f"Simulated failure at step: {step}")
