CREATE TABLE customers (
    id           SERIAL PRIMARY KEY,
    name         TEXT NOT NULL,
    phone        TEXT NOT NULL UNIQUE,
    language     TEXT NOT NULL DEFAULT 'en',
    do_not_call  BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE technicians (
    id    SERIAL PRIMARY KEY,
    name  TEXT NOT NULL
);

CREATE TABLE slots (
    id          TEXT PRIMARY KEY,          -- '09-11'
    start_time  TIME NOT NULL,
    end_time    TIME NOT NULL
);

CREATE TABLE visits (
    id              SERIAL PRIMARY KEY,
    customer_id     INT NOT NULL REFERENCES customers(id),
    appliance       TEXT NOT NULL,
    problem         TEXT,
    landmark        TEXT,
    status          TEXT NOT NULL DEFAULT 'booked'
        CHECK (status IN ('booked','confirmed','cancelled','rescheduled','needs_human')),
    requested_date  DATE,
    source          TEXT NOT NULL DEFAULT 'booking'
        CHECK (source IN ('booking','waiting_list'))
);

CREATE TABLE waiting_list (
    id              SERIAL PRIMARY KEY,
    customer_id     INT NOT NULL REFERENCES customers(id),
    appliance       TEXT NOT NULL,
    preferred_slot  TEXT REFERENCES slots(id),   -- NULL means any slot
    added_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    status          TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting','placed'))
);

CREATE TABLE call_responses (
    id           SERIAL PRIMARY KEY,
    visit_id     INT NOT NULL REFERENCES visits(id),
    attempt      INT NOT NULL,
    key_pressed  TEXT,
    outcome      TEXT NOT NULL
        CHECK (outcome IN ('confirmed','cancelled','reschedule','wrong_key','no_answer')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE schedule (
    id             SERIAL PRIMARY KEY,
    visit_id       INT NOT NULL REFERENCES visits(id),
    technician_id  INT NOT NULL REFERENCES technicians(id),
    visit_date     DATE NOT NULL,
    slot_id        TEXT NOT NULL REFERENCES slots(id),
    status         TEXT NOT NULL
        CHECK (status IN ('booked','confirmed','held','tentative','released')),
    reason         TEXT
);

-- The same technician slot can never be booked twice.
CREATE UNIQUE INDEX one_booking_per_technician_slot
    ON schedule (technician_id, visit_date, slot_id)
    WHERE status <> 'released';

-- One visit can hold only one slot.
CREATE UNIQUE INDEX one_active_slot_per_visit
    ON schedule (visit_id)
    WHERE status <> 'released';
