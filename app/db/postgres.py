"""PostgreSQL operations for visits, bookings, and the waiting list."""

from datetime import date
from typing import get_args

import psycopg
from psycopg import sql
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from app.config import postgres_options
from app.schemas import BookingResult, CallOutcome, Placement, ScheduleRow, ScheduleStatus, Slot, Visit, WaitingCustomer


_SLOT_INDEX = "one_booking_per_technician_slot"
_VISIT_FIELDS = {"appliance", "problem", "landmark", "status", "requested_date"}


def connect() -> psycopg.Connection:
    return psycopg.connect(**postgres_options())


def get_visit(visit_id: int) -> Visit:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute(
            """
            SELECT v.*, c.name AS customer_name, c.phone, c.language, c.do_not_call
            FROM visits v JOIN customers c ON c.id = v.customer_id
            WHERE v.id = %s
            """,
            (visit_id,),
        ).fetchone()
    if row is None:
        raise KeyError(visit_id)
    return Visit.model_validate(row)


def list_visits() -> list[Visit]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(
            """
            SELECT v.*, c.name AS customer_name, c.phone, c.language, c.do_not_call
            FROM visits v JOIN customers c ON c.id = v.customer_id ORDER BY v.id
            """
        ).fetchall()
    return [Visit.model_validate(row) for row in rows]


def save_call_response(
    visit_id: int, attempt: int, key_pressed: str | None, outcome: CallOutcome
) -> None:
    with connect() as connection:
        connection.execute(
            "INSERT INTO call_responses (visit_id, attempt, key_pressed, outcome) VALUES (%s, %s, %s, %s)",
            (visit_id, attempt, key_pressed, outcome),
        )


def _open_places(connection: psycopg.Connection, visit_date: date) -> list[tuple[str, int]]:
    return connection.execute(
        """
        SELECT s.id, t.id
        FROM slots s CROSS JOIN technicians t
        WHERE NOT EXISTS (
            SELECT 1 FROM schedule b
            WHERE b.technician_id = t.id AND b.slot_id = s.id
              AND b.visit_date = %s AND b.status <> 'released'
        )
        ORDER BY s.start_time, s.id, t.id
        """,
        (visit_date,),
    ).fetchall()


def free_slots(visit_date: date) -> list[str]:
    with connect() as connection:
        return list(dict.fromkeys(slot_id for slot_id, _ in _open_places(connection, visit_date)))


def move_visit(visit_id: int, slot_id: str, reason: str) -> BookingResult:
    if slot_id not in get_args(Slot):
        return BookingResult(ok=False, reason="invalid slot")

    with connect() as connection:
        booking = connection.execute(
            "SELECT id, technician_id FROM schedule WHERE visit_id = %s AND status <> 'released' FOR UPDATE",
            (visit_id,),
        ).fetchone()
        if booking is None:
            return BookingResult(ok=False, reason="no active booking")

        booking_id, current_technician = booking
        technicians = connection.execute(
            "SELECT id FROM technicians ORDER BY (id = %s) DESC, id", (current_technician,)
        ).fetchall()
        for (technician_id,) in technicians:
            try:
                # The savepoint preserves the original booking if this technician is busy.
                with connection.transaction():
                    connection.execute(
                        """
                        UPDATE schedule SET technician_id = %s, slot_id = %s,
                                            status = 'confirmed', reason = %s
                        WHERE id = %s
                        """,
                        (technician_id, slot_id, reason, booking_id),
                    )
            except UniqueViolation as error:
                if error.diag.constraint_name != _SLOT_INDEX:
                    raise
                continue
            return BookingResult(ok=True, slot_id=slot_id)
    return BookingResult(ok=False, reason="slot full")


def set_schedule_status(visit_id: int, status: ScheduleStatus, reason: str) -> None:
    with connect() as connection:
        connection.execute(
            "UPDATE schedule SET status = %s, reason = %s WHERE visit_id = %s AND status <> 'released'",
            (status, reason, visit_id),
        )


def update_visit(visit_id: int, **fields) -> None:
    if not fields:
        return
    unsupported = fields.keys() - _VISIT_FIELDS
    if unsupported:
        raise ValueError(f"Unsupported visit fields: {', '.join(sorted(unsupported))}")

    assignments = sql.SQL(", ").join(
        sql.SQL("{} = %s").format(sql.Identifier(field)) for field in fields
    )
    with connect() as connection:
        connection.execute(
            sql.SQL("UPDATE visits SET {} WHERE id = %s").format(assignments),
            (*fields.values(), visit_id),
        )


def set_do_not_call(customer_id: int) -> None:
    with connect() as connection:
        connection.execute("UPDATE customers SET do_not_call = TRUE WHERE id = %s", (customer_id,))


def fill_waitlist(visit_date: date) -> list[Placement]:
    placements = []
    with connect() as connection:
        # Concurrent fills for the same day must take places in the same FIFO pass.
        connection.execute(
            "SELECT pg_advisory_xact_lock(hashtext('voice_ai.fill_waitlist'), %s)", (visit_date.toordinal(),)
        )
        open_places = _open_places(connection, visit_date)
        if not open_places:
            return []

        waiting = connection.execute(
            """
            SELECT w.id, w.customer_id, c.name, w.appliance, w.preferred_slot
            FROM waiting_list w JOIN customers c ON c.id = w.customer_id
            WHERE w.status = 'waiting' AND (w.preferred_slot IS NULL OR w.preferred_slot = ANY(%s))
            ORDER BY w.added_at, w.id
            FOR UPDATE OF w SKIP LOCKED
            """,
            (list({slot_id for slot_id, _ in open_places}),),
        ).fetchall()

        for waiting_id, customer_id, customer_name, appliance, preferred_slot in waiting:
            for place in open_places.copy():
                slot_id, technician_id = place
                if preferred_slot is not None and preferred_slot != slot_id:
                    continue
                open_places.remove(place)

                try:
                    # If another booking took the place, this also rolls back the new visit.
                    with connection.transaction():
                        visit_id = connection.execute(
                            """
                            INSERT INTO visits (customer_id, appliance, source)
                            VALUES (%s, %s, 'waiting_list') RETURNING id
                            """,
                            (customer_id, appliance),
                        ).fetchone()[0]
                        connection.execute(
                            """
                            INSERT INTO schedule (visit_id, technician_id, visit_date, slot_id, status, reason)
                            VALUES (%s, %s, %s, %s, 'tentative', %s)
                            """,
                            (visit_id, technician_id, visit_date, slot_id,
                             f"Filled from waiting list: {customer_name}, waiting longest for {slot_id}."),
                        )
                        connection.execute("UPDATE waiting_list SET status = 'placed' WHERE id = %s", (waiting_id,))
                except UniqueViolation as error:
                    if error.diag.constraint_name != _SLOT_INDEX:
                        raise
                    continue

                placements.append(Placement(
                    customer_id=customer_id, customer_name=customer_name, visit_id=visit_id, slot_id=slot_id,
                ))
                break
    return placements


def get_schedule(visit_date: date) -> list[ScheduleRow]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(
            """
            SELECT s.visit_id, s.technician_id, t.name AS technician, s.slot_id,
                   c.name AS customer, v.appliance, s.status, s.reason
            FROM schedule s
            JOIN technicians t ON t.id = s.technician_id
            JOIN visits v ON v.id = s.visit_id
            JOIN customers c ON c.id = v.customer_id
            WHERE s.visit_date = %s AND s.status <> 'released'
            ORDER BY t.name, s.slot_id
            """,
            (visit_date,),
        ).fetchall()
    return [ScheduleRow.model_validate(row) for row in rows]


def get_waiting_list() -> list[WaitingCustomer]:
    with connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
        rows = cursor.execute(
            """
            SELECT w.customer_id, c.name AS customer_name, w.appliance, w.preferred_slot
            FROM waiting_list w JOIN customers c ON c.id = w.customer_id
            WHERE w.status = 'waiting'
            ORDER BY w.added_at, w.id
            """
        ).fetchall()
    return [WaitingCustomer.model_validate(row) for row in rows]


def count_uncalled_visits(visit_date: date) -> int:
    with connect() as connection:
        return connection.execute(
            """
            SELECT count(*) FROM schedule s JOIN visits v ON v.id = s.visit_id
            WHERE s.visit_date = %s AND s.status = 'booked' AND v.status = 'booked' AND v.source = 'booking'
              AND NOT EXISTS (SELECT 1 FROM call_responses r WHERE r.visit_id = v.id)
            """,
            (visit_date,),
        ).fetchone()[0]
