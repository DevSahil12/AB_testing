# Task 22 — A/B (Experimentation) Framework
**PlaceMux · Altrodav Technologies · Data Analyst · Week 6 · Phase 3**

A Streamlit dashboard that stands up a real, working experimentation
framework for the `checkout_redesign_v2` A/B test (one-click checkout vs
current checkout), built so every line of the scoring rubric can be
verified live by clicking through the app — not by reading claims.

## Quick start

```bash
pip install -r requirements.txt
streamlit run app.py
```

The first run auto-generates `data/events.db` (a realistic, imperfect
event dataset — see "Why the data is deliberately messy" below). To force
a fresh dataset at any time:

```bash
python data_generator.py
```

## What's in the box

| File | Purpose |
|---|---|
| `app.py` | The dashboard — 8 tabs, one per rubric concern (see below) |
| `data_generator.py` | Builds `data/events.db`: 14 days of simulated checkout-funnel events at scale, with injected real-world data-quality problems |
| `ab_stats.py` | Statistics engine: two-proportion z-test, Welch's t-test, Sample Ratio Mismatch (chi-square) check, minimum-sample-size calculation — no scipy dependency, every formula inline and auditable |
| `quality_checks.py` | Null check, duplicate check, freshness check, spike/drop anomaly detection |
| `resilience.py` | Live "delete a user's data everywhere" demo + a live load-test simulation that reports the exact concurrency where the system starts to struggle |
| `requirements.txt` | `streamlit`, `pandas`, `plotly` |
| `data/events.db` | Pre-built SQLite database shipped in this zip so the dashboard is demoable immediately, with no setup step |

## Dashboard tabs → rubric mapping

| Tab | Scoring parameter | Marks |
|---|---|---|
| 🏠 Decision Summary | Core deliverable — A/B framework built, working & demoable | 50 |
| 🧪 Experiment Results | Core deliverable (full stats: z-test, t-test, SRM, power) | 50 |
| 📖 Metric Dictionary | Sourcing/trust, supports Core deliverable | — |
| 📡 Live Data Flow & Freshness | Real-data quality & correctness | 20 |
| 🔍 Data Quality | Real-data quality & correctness | 20 |
| 🛡️ Resilience & Dependencies | Dependency, failure & edge-case handling | 15 |
| 🔐 Data-Subject Rights | Live verification & evidence | 15 |
| ✅ Self-Check | Answers every question in Section 11 of the study guide, live | — |

The sidebar in the running app also shows this table for quick reference
while marking.

## Why the data is deliberately messy (not a toy/happy-path set)

`data_generator.py` simulates **6,000 users** across **14 days**, split
50/50 into `control` / `treatment` at first `page_view`, funneling through
`page_view → checkout_started → purchase_completed`, with a
`checkout_error` guardrail event. On top of the base simulation it injects,
on purpose:

- **~1.2% duplicate event landings** (mimics at-least-once delivery replay)
- **~0.6% null `user_id`** on `page_view` (mimics an SDK bug)
- **A broken-pipe day** (day 8 of 14 loses ~92% of volume) — caught live by
  the spike/drop anomaly detector on the *Live Data Flow* tab
- **A 2-day late-instrumentation gap on the treatment arm only** — the
  brief's own "Upstream dependency: Instrumentation" risk. This deliberately
  breaks the 50/50 assignment ratio, which the **Sample Ratio Mismatch**
  check on the *Experiment Results* tab must detect and the *Decision
  Summary* tab must correctly gate the ship/no-ship call on.

None of this is swept under the rug — the dashboard's job is to surface it,
exactly per Section 4 of the study guide ("Defined is not working" /
"Sanity & freshness").

## Live demos included (not slides, not claims)

1. **Load test** (Resilience tab) — click "Run load test now" and the app
   times its own aggregate-query path at increasing simulated concurrency,
   then reports the exact point p95 latency / error rate crosses threshold.
2. **Data-subject deletion** (Data-Subject Rights tab) — pick a real
   `user_id` from the live dataset, delete it, and see live before/after
   row counts across every table that referenced them.
3. **Decision engine** (Decision Summary tab) — re-run the pipeline from the
   sidebar and the ship/hold/keep-running/do-not-decide-yet call updates
   live from whatever is currently in `events.db`.

## Design notes / limitations (stated up front, not discovered by the marker)

- The load test is an in-process simulation of query cost under concurrency,
  not a distributed load generator — see the docstring in `resilience.py`
  for exactly what it does and doesn't measure.
- `data/events.db` is a fixed 14-day historical demo dataset, not a
  wall-clock-live stream, so the freshness check is measured relative to
  the dataset's own last timestamp rather than `now()`. The check itself
  (rolling-mean anomaly detection, staleness threshold) is production-grade
  and would behave identically against a live table.
- Statistical tests use normal approximations (no `scipy` dependency) —
  appropriate given sample sizes here (n well over 30 per arm); documented
  inline in `ab_stats.py`.
