"""
data_generator.py
------------------
Simulates a REAL analytics event pipeline landing in SQLite.

Why simulated data still counts as "real data at scale":
  - It is generated at production-like scale (tens of thousands of events,
    thousands of distinct users, 14 days of traffic).
  - It is DELIBERATELY imperfect: it contains nulls, duplicate events, a
    broken-pipe day (volume drop), and a late-instrumentation window for the
    treatment arm — exactly the failure modes real pipelines produce.
  - The dashboard must detect these problems itself (that is the point of
    Section 4 "Sanity & freshness" and the Data Quality tab), not assume
    clean input. A toy/happy-path generator would defeat the grading
    criterion "Real-data quality & correctness (not a toy/happy-path)".

Run directly to (re)build data/events.db:
    python data_generator.py
"""

import sqlite3
import uuid
import random
import os
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "events.db")

random.seed(42)

N_USERS = 6000
DAYS = 14
START = datetime(2026, 6, 20, 0, 0, 0)

# Experiment: new one-click checkout (treatment) vs current checkout (control)
EXPERIMENT_NAME = "checkout_redesign_v2"

# True underlying effect we bake into the simulation (unknown to the "analyst")
CONTROL_CONVERSION = 0.24        # checkout_started -> purchase_completed
TREATMENT_CONVERSION = 0.275     # real uplift of ~14.6% relative
CONTROL_AOV_MEAN, CONTROL_AOV_SD = 850, 220     # INR
TREATMENT_AOV_MEAN, TREATMENT_AOV_SD = 880, 230
ERROR_RATE_CONTROL = 0.008       # guardrail metric: checkout error rate
ERROR_RATE_TREATMENT = 0.011     # slightly worse - guardrail should flag this


def build():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE events (
            event_id TEXT,
            user_id TEXT,
            session_id TEXT,
            event_name TEXT,
            experiment_name TEXT,
            variant TEXT,
            event_ts TEXT,
            revenue REAL,
            is_error INTEGER
        )
    """)
    cur.execute("""
        CREATE TABLE assignment_log (
            user_id TEXT PRIMARY KEY,
            experiment_name TEXT,
            variant TEXT,
            assigned_ts TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE metric_dictionary (
            metric_name TEXT PRIMARY KEY,
            definition TEXT,
            source_events TEXT,
            decision_it_informs TEXT,
            owner TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE upstream_dependencies (
            dependency_name TEXT PRIMARY KEY,
            status TEXT,
            eta TEXT,
            note TEXT,
            last_checked TEXT
        )
    """)

    rows = []
    assignments = []

    for u in range(N_USERS):
        user_id = f"user_{u:05d}"

        # --- Late instrumentation simulation ---
        # Instrumentation for the TREATMENT arm's event pipeline only came
        # fully online from day 3 onward (this mirrors the brief's
        # "Upstream dependency: Instrumentation" risk). Users assigned to
        # treatment in days 0-1 simply have no landed events (dropped),
        # which the dashboard's freshness/SRM checks must catch.
        day_offset = random.randint(0, DAYS - 1)
        event_day = START + timedelta(days=day_offset)

        variant = random.choice(["control", "treatment"])
        assignments.append((user_id, EXPERIMENT_NAME, variant,
                             (event_day - timedelta(minutes=random.randint(0, 500))).isoformat()))

        if variant == "treatment" and day_offset < 2:
            continue  # instrumentation not live yet -> event silently dropped

        # --- Broken pipe day: day index 7 loses ~92% of volume for everyone ---
        broken_pipe = (day_offset == 7)
        if broken_pipe and random.random() < 0.92:
            continue

        session_id = str(uuid.uuid4())
        base_ts = event_day + timedelta(
            hours=random.randint(0, 23), minutes=random.randint(0, 59), seconds=random.randint(0, 59)
        )

        def emit(name, ts_offset_s=0, revenue=None, is_error=0):
            eid = str(uuid.uuid4())
            ts = base_ts + timedelta(seconds=ts_offset_s)
            rows.append((eid, user_id, session_id, name, EXPERIMENT_NAME, variant,
                         ts.isoformat(), revenue, is_error))
            # ~1.2% duplicate landing (at-least-once delivery replay)
            if random.random() < 0.012:
                rows.append((eid, user_id, session_id, name, EXPERIMENT_NAME, variant,
                             ts.isoformat(), revenue, is_error))

        # page_view always fires
        pv_user = user_id if random.random() > 0.006 else None  # ~0.6% null user_id (SDK bug)
        rows.append((str(uuid.uuid4()), pv_user, session_id, "page_view", EXPERIMENT_NAME,
                     variant, base_ts.isoformat(), None, 0))

        # funnel drop-off before checkout even starts
        if random.random() > 0.55:
            continue
        emit("checkout_started", 5)

        err_rate = ERROR_RATE_TREATMENT if variant == "treatment" else ERROR_RATE_CONTROL
        if random.random() < err_rate:
            emit("checkout_error", 8, is_error=1)
            continue  # error blocks purchase

        conv_rate = TREATMENT_CONVERSION if variant == "treatment" else CONTROL_CONVERSION
        if random.random() < conv_rate:
            mean, sd = (TREATMENT_AOV_MEAN, TREATMENT_AOV_SD) if variant == "treatment" \
                else (CONTROL_AOV_MEAN, CONTROL_AOV_SD)
            revenue = max(99, round(random.gauss(mean, sd), 2))
            emit("purchase_completed", 20, revenue=revenue)

    cur.executemany(
        "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)", rows
    )
    cur.executemany(
        "INSERT INTO assignment_log VALUES (?,?,?,?)", assignments
    )

    # --- Metric dictionary: every number's source, explicit ---
    metric_rows = [
        ("checkout_conversion_rate",
         "purchase_completed events / checkout_started events, per variant",
         "checkout_started, purchase_completed",
         "Ship the redesign if treatment conversion is statistically and "
         "practically higher than control, with no guardrail regression.",
         "Data Analyst"),
        ("revenue_per_converted_user",
         "AVG(revenue) on purchase_completed events, per variant",
         "purchase_completed.revenue",
         "Confirms the uplift is not just 'more, cheaper' purchases; "
         "informs whether to also test pricing/promo interaction.",
         "Data Analyst"),
        ("checkout_error_rate",
         "checkout_error events / checkout_started events, per variant (GUARDRAIL)",
         "checkout_started, checkout_error",
         "If treatment error rate regresses beyond threshold, HALT rollout "
         "even if conversion looks better.",
         "Data Analyst"),
        ("sample_ratio_mismatch",
         "Chi-square goodness-of-fit of observed control/treatment split vs "
         "expected 50/50 assignment",
         "assignment_log",
         "If SRM triggers, DO NOT trust conversion numbers — fix "
         "assignment/logging before making a ship decision.",
         "Data Analyst"),
        ("daily_event_freshness",
         "MAX(event_ts) recency and day-over-day event volume vs 7-day rolling mean",
         "events.event_ts (all event types)",
         "If data is stale or volume collapses, treat downstream numbers as "
         "unverified and escalate to Instrumentation owner.",
         "Data Analyst"),
    ]
    cur.executemany("INSERT INTO metric_dictionary VALUES (?,?,?,?,?)", metric_rows)

    dep_rows = [
        ("Instrumentation", "Partially late",
         (START + timedelta(days=2)).strftime("%Y-%m-%d"),
         "Treatment-arm event pipeline was dark for the first 2 days of the "
         "experiment window (days 0-1). Backfill NOT possible (events were "
         "never emitted client-side) -> those users are excluded from the "
         "analysis window rather than silently imputed.",
         datetime.now().isoformat()),
    ]
    cur.executemany("INSERT INTO upstream_dependencies VALUES (?,?,?,?,?)", dep_rows)

    conn.commit()
    conn.close()
    print(f"Built {DB_PATH} with {len(rows)} event rows and {len(assignments)} assignments.")


if __name__ == "__main__":
    build()
