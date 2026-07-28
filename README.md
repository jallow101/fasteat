# fasteat

A Just-Eat-style demand forecasting + rider dispatch system, built on Pisa's
real geography (OpenStreetMap): predict hourly order volume, run a
discrete-event simulation of orders flowing through real restaurants and
real roads to a rider fleet, and compare fairness-aware dispatch policies.

Full plan: see `docs/ROADMAP.md`.

## Setup

Nothing is installed yet - `requirements.txt` lists packages but pip hasn't
been run. Do this in IntelliJ's terminal (View → Tool Windows → Terminal,
which should already be using `.venv`):

```
.venv\Scripts\pip install -r requirements.txt
```

Your `.venv` is on **Python 3.14**, which is quite new. `numpy`/`pandas`
are confirmed fine. If `pip install` fails specifically on `osmnx` (or its
dependency `shapely`/`pyproj`) with a build/compile error - not just a
"no matching distribution" version error - that means Windows wheels for
3.14 aren't published yet for one of those. Don't try to fix the compiler
error; instead recreate the venv on Python 3.12 (well-supported everywhere):

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

(If 3.12 isn't installed, grab it from python.org first.) Re-point
IntelliJ's interpreter at the new `.venv` afterward (Settings → Project →
Python Interpreter).

## Where to start

Don't jump straight into the full simulation. Build the baseline first:

`src/baseline.py` has the Step 0 checklist - a deliberately simplified,
single-vehicle-type, straight-line-distance version of the whole pipeline
that should run end-to-end in under a minute. Everything after that is a
one-variable-at-a-time upgrade (real routing, then simpy, then multiple
vehicle types, then fairness scoring, then alternate dispatch policies,
then forecasting, then staffing, then the API, then the dashboard, then
deployment).

## Project layout

```
src/
  geo/        real road network + restaurant/customer sampling (osmnx)
  generator/  synthetic order-arrival generation
  sim/        discrete-event simulation (simpy)
  dispatch/   fairness-weighted scoring + dispatch policies
  features/   feature engineering for forecasting
  models/     forecasting model training/evaluation
  staffing/   Erlang-C staffing estimator
  api/        FastAPI app
dashboard/    Streamlit app
data/
  osm/        cached road graph + restaurant extracts
  simulated/  generated order/event logs
artifacts/    trained model files
tests/
```

## Data storage

No database until the baseline works. Then: SQLite locally for order/
delivery records (see `.env.example`), swapped for managed Postgres only
once this is actually deployed.
