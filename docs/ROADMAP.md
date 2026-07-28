# Project Roadmap: Food-Delivery Demand Forecasting & Rider Dispatch

A Just-Eat-style system built on a real city's geography: predict hourly order volume per zone, translate that into rider staffing needs, and run a discrete-event simulation of orders flowing through real restaurants, real roads, and a rider fleet under range/capacity/fairness constraints. Built as a real product — API, not just a notebook.

**Decisions locked in:**
- City: **Pisa** — small enough for a clean OpenStreetMap extract (walkable-scale, a few hundred restaurants), real enough to be interesting.
- Restaurant/road data: **OpenStreetMap** (Overpass API for restaurant locations, `OSMnx` for the real road network and routing) — free, no API key, good enough coverage. Google Places is a documented upgrade path if you later want richer restaurant metadata (ratings, cuisine), at the cost of a billed API key.
- Order arrivals: stay **synthetic but calibrated** — no public dataset of real food-delivery order volumes exists (proprietary; Uber Movement, the closest proxy, was shut down). Kaggle delivery datasets and NYC TLC taxi data are usable as calibration references for delivery-time distributions and demand-curve shape.
- Dispatch/reassignment policy comparison is a **core phase**, not a stretch goal — it's the most interesting design question in the project.
- Deployment: live, via Docker on Render/Fly.io.

**Build order (baseline-first):** don't build the full real-map + simulation + fairness system all at once. Get a deliberately simplified version running end-to-end first (`src/baseline.py`), then upgrade one variable at a time:

1. Baseline: small map area, single vehicle type, straight-line distance, plain loop (no simpy), pure greedy dispatch, print stats only.
2. Swap straight-line distance for real `osmnx` routing.
3. Swap the plain loop for `simpy`, with independent prep-time and travel-time clocks.
4. Add the other two vehicle types + range constraints.
5. Add fairness-weighted scoring to dispatch.
6. Add and compare alternate dispatch policies (look-ahead, batch, queue-at-rider).
7. Feed the resulting order log into the forecasting model.
8. Add the Erlang-C staffing layer.
9. Wrap it in FastAPI.
10. Add the Streamlit dashboard.
11. Dockerize, deploy.

Each step is independently testable — that's the point.

---

## Architecture at a glance

```
[OSM: Pisa road network + real restaurant locations]
        |
        v
[Synthetic order-arrival generator] -- places orders at real restaurants, real customer points
        |
        v
[Discrete-event simulation (SimPy)]
   - restaurant prep-time clock (independent, stochastic, per restaurant)
   - rider travel-time clock (independent, stochastic, real route × vehicle speed × traffic factor)
   - rider state machine: idle -> en route to restaurant -> waiting -> en route to customer -> idle
        |
        v
[Dispatch policy] --> assigns/reassigns orders to riders, fairness-weighted
        |
        v
[Order log] --> [Feature Engineering] --> [Forecasting Model] --> [Staffing Estimator]
        |
        v
[FastAPI service] --> [Dashboard] --> [Docker] --> [Deployed on Render/Fly.io]
```

---

## Phase 0 — Real-World Map & Restaurant Data

**Goal:** replace an abstract "zone grid" with Pisa's actual geography.

Steps:
1. Pull Pisa's drivable/cyclable street network with `OSMnx` (`ox.graph_from_place("Pisa, Italy", network_type="all")`). This gives you a graph you can run shortest-path routing on directly — no external routing server needed.
2. Query the Overpass API for `amenity=restaurant|cafe|fast_food` within Pisa's boundary — real names, real coordinates.
3. Pull residential building footprints (also via Overpass/OSMnx) to sample realistic customer locations from, instead of uniform-random points that might land in a river or industrial zone.
4. Define 5-10 zones as a coarse grid or administrative-boundary overlay on top of the real map, purely for aggregation/reporting (forecasting and staffing still operate at zone level; dispatch operates at exact-coordinate level).
5. Assign each rider a home/base location (depot) — pick a few realistic points (could just be a couple of real intersections) rather than one central depot, since real fleets don't all start from one spot.

**Deliverable:** a Pisa map object plus `restaurants.csv` (id, name, lat, lon, zone) and a customer-location sampler function.

---

## Phase 1 — Synthetic Order-Arrival Generator

**Goal:** generate realistic order events on top of the real map — timestamp, restaurant, customer location, zone.

What to model (same statistical structure as before, now placed on real geography):
- Hour-of-day curve: lunch peak (12-14h), dinner peak (18-21h), weekend late-night bump
- Day-of-week multiplier, holiday flag, weather effect, slow upward trend, occasional promo spikes
- Poisson arrivals per restaurant (not just per zone) — busier/higher-rated restaurants get a higher base rate
- Each order gets a real restaurant (weighted by that restaurant's base popularity) and a real customer point (sampled near that restaurant, biased toward closer addresses — most delivery customers are within a few km of the restaurant)

**Deliverable:** an `orders.csv` / event stream with `order_id, timestamp, restaurant_id, customer_lat, customer_lon, zone`.

---

## Phase 2 — Discrete-Event Simulation of the Order Lifecycle

**Goal:** simulate what actually happens after an order is placed, with two independent delay sources.

Use `SimPy` (pure Python, purpose-built for exactly this). Model each order as:

`placed → assigned to a rider → rider travels to restaurant (real route via OSMnx graph × vehicle speed × time-of-day traffic multiplier) → waits if food isn't ready (separate prep-time clock, restaurant-specific, gets worse if that restaurant has multiple simultaneous orders queued) → picked up → travels to customer (another real route, another possible slowdown) → delivered → rider becomes free`

Model rider state as its own machine: `idle → en route to pickup → waiting at restaurant → en route to dropoff → idle`. This separation is what lets you later answer "is our bottleneck the kitchens or the riders?" — a real, useful diagnostic.

**Deliverable:** a running simulation that produces a full event log (every state transition with timestamps) for a simulated day.

---

## Phase 3 — Dispatch Policy (with Fairness)

**Goal:** decide, in real time, which rider gets each order — including avoiding a rider going idle repeatedly just because they're never the literal-nearest match.

**The core problem with pure nearest-rider assignment:** it's myopic and unfair. A rider slightly off-center will lose almost every "nearest" comparison forever, sit idle, and eventually quit (in real gig-economy platforms this is a known driver-churn cause).

**Fix — fairness-weighted scoring.** Instead of assigning by raw distance/time, compute an adjusted score per candidate rider:

```
score(rider, order) = travel_time(rider, order) × penalty_factor(rider)

penalty_factor(rider) = 1 + α × (rider.orders_last_hour - fleet_avg_orders_last_hour) / fleet_avg_orders_last_hour
```

Riders who've delivered more than average in the trailing window get an inflated effective distance (deprioritized); riders below average get a discount (prioritized), scaled by a tunable `α`. Track `orders_last_hour` as a rolling counter per rider, updated on every delivery completion. This same adjusted score works whether you're picking the single best rider greedily or using it as the cost coefficient in a batch optimization (Phase 3 policies below) — it's one mechanism, pluggable into either policy.

**On "minimum X orders guaranteed":** treat this as a soft target tracked via a KPI, not a hard per-hour constraint — during low-demand hours there may not be enough orders to give every rider a minimum, and forcing it would be infeasible. Instead: monitor `% of riders below target orders/hour` and `idle-time distribution across the fleet` as fairness KPIs, and let the `α` weighting pull the system toward equity without breaking when demand is thin.

**Policies to implement and compare** (build as swappable strategies — this comparison is the centerpiece result of the project):
1. **Greedy nearest** (fairness-weighted as above) — assign each new order to the best-scoring idle rider immediately.
2. **Look-ahead** — if a currently-busy rider is about to free up and would out-score all currently-idle riders, reserve them instead of dispatching a worse idle match.
3. **Periodic batch** — hold incoming orders for a short window (15-30s) and re-solve assignment for the whole batch at once via `PuLP`/`OR-Tools` (fairness-adjusted scores as the objective coefficients) — better global efficiency, small added latency.
4. **Queue-at-rider** — when all riders are busy, orders wait in a queue and get pulled by whichever rider frees up soonest/best-scoring, rather than sitting in an unassigned pool.

**Deliverable:** a comparison report — average delivery time, rider utilization equity (coefficient of variation of orders/rider), % orders inside an SLA window, total distance traveled — across all four policies on the same simulated order stream.

---

## Phase 4 — Demand Forecasting & Staffing

**Goal:** now that you have a realistic simulated order log (grounded in real geography), use it as your forecasting dataset.

1. **EDA first** — plot demand by hour/day-of-week/zone/restaurant; confirm injected patterns are visible.
2. **Baseline:** seasonal-naive (same hour last week).
3. **Feature engineering:** cyclical hour/day encoding, lag features (same-hour-yesterday, same-hour-last-week, rolling 24h/168h mean), weather/holiday/promo flags, zone as categorical.
4. **Model:** gradient boosting (LightGBM/XGBoost, or `sklearn`'s `HistGradientBoostingRegressor` as a dependency-light fallback).
5. **Time-based split** — never random, since lag features leak future info.
6. **Evaluate:** MAE/MAPE per zone, with particular attention to peak-hour error.
7. **Staffing:** convert forecasted demand to riders-needed via an Erlang-C (M/M/c queueing) calculation targeting a service level (e.g. 90% picked up within 10 minutes), rather than a naive orders-divided-by-capacity formula.

**Deliverable:** a trained forecasting model + evaluation report, and a staffing function that takes a forecast and a service-level target and returns riders-needed by zone/hour.

---

## Phase 5 — Productionization

**Goal:** turn the simulation + forecasting + dispatch modules into a real service.

1. **API (FastAPI):**
   - `POST /forecast` — zone + time range → predicted orders
   - `POST /staffing` — zone + time range → riders needed
   - `POST /assign` — current orders + available riders → assignment (policy selectable)
   - `POST /simulate` — run the discrete-event sim for a given day/policy and return the KPI summary
   - Pydantic validation, error handling, `/health` endpoint
2. **Dashboard (Streamlit):** real map of Pisa with restaurant/customer/rider positions, predicted demand curves, staffing recommendations, live-ish view of a simulated dispatch run, and the fairness/utilization KPIs from Phase 3.
3. **Testing (pytest):** feature pipeline, optimizer constraints (never violate range), fairness scoring behaves as expected (an idle rider's score improves over time).
4. **Containerize:** Dockerfile, `docker-compose` if API/dashboard are separate services.
5. **Deploy:** Render or Fly.io.
6. **CI (optional):** GitHub Actions running tests on push.

**Deliverable:** a live URL, plus a README with architecture diagram and run instructions.

---

## Tech stack

| Layer | Tool |
|---|---|
| Real geography / routing | `osmnx`, `networkx` |
| Restaurant/building data | `osmnx.features_from_place` (wraps Overpass) |
| Discrete-event simulation | `simpy` |
| Data gen / manipulation | pandas, numpy |
| Forecasting | LightGBM (fallback: `sklearn`'s `HistGradientBoostingRegressor`) |
| Staffing | scipy or hand-rolled Erlang-C |
| Dispatch optimization (batch policy) | `PuLP` |
| API | FastAPI + Pydantic + uvicorn |
| Dashboard | Streamlit + `pydeck` |
| DB (later phases) | SQLite locally → managed Postgres once deployed |
| Deployment | Docker → Render |
| Testing | pytest |
| CI | GitHub Actions |

## How to know each phase is "done"

- **Phase 0:** Pisa graph loads, restaurants plot at real, sensible locations on the map (not in the river).
- **Phase 1:** order arrivals visibly follow injected hour/day patterns and cluster realistically around restaurants.
- **Phase 2:** simulation produces a clean event log with no rider or order stuck in an impossible state; prep-time and travel-time delays are visibly independent in the log.
- **Phase 3:** fairness-weighted policy measurably reduces orders/rider variance vs. pure-greedy on the same order stream, without meaningfully worsening average delivery time; look-ahead/batch policies beat greedy on at least one KPI.
- **Phase 4:** gradient boosting beats seasonal-naive on held-out MAPE, especially at peak hours; staffing numbers respond sensibly to the service-level target.
- **Phase 5:** live URL, sane JSON responses, a stranger could run it from the README alone.

## Notes on scope

This is a multi-week project done properly, and the added realism (real map, real restaurants, full lifecycle simulation, fairness-aware dispatch) makes it noticeably more substantial than a plain zone-based version — that's a good trade, it's what makes the result actually interesting rather than a toy. Don't rush Phase 0/1's realism or Phase 3's fairness mechanism to get to forecasting/deployment faster — the dispatch-policy comparison is likely the strongest single result to show off.
