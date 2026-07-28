"""
Baseline (Step 0) entry point - the walking skeleton.

Upgraded once already: dispatch now uses real road-network distance
(src.geo.routing.route_distance_km) instead of haversine straight-line
distance. Everything else is still deliberately simple:
  - single vehicle type (bike)
  - flat speed_kmh applied to real route distance, not a road-type-based
    speed profile
  - flat prep time, not a stochastic per-restaurant clock
  - plain loop, not a simpy simulation

Next upgrades, one variable at a time - see docs/ROADMAP.md:
  - swap the plain loop for a simpy simulation with independent
    prep-time and travel-time clocks
  - multiple vehicle types + range constraints
  - fairness-weighted scoring
  - alternate dispatch policies

Run from the project root:
    python -m src.baseline
"""

from functools import partial

from src.config import CITY_CENTER
from src.geo.graph import load_or_build_graph, load_or_fetch_restaurants, sample_rider_depots
from src.geo.routing import route_distance_km
from src.generator.orders import generate_orders
from src.dispatch.greedy import make_riders, run_dispatch

DIST_M = 1200
NUM_RIDERS = 50
RATE_PER_HOUR = 100
DURATION_HOURS = 4
SPEED_KMH = 15.0
PREP_TIME_MIN = 10.0
SEED = 42


def print_summary(orders, riders):
    delivered = [o for o in orders if "delivered_at" in o]

    print(f"\nOrders generated: {len(orders)}")
    if orders:
        print(f"Orders delivered: {len(delivered)} ({100 * len(delivered) / len(orders):.1f}%)")

    if delivered:
        avg_duration = sum(o["delivery_duration_min"] for o in delivered) / len(delivered)
        print(f"Average delivery time: {avg_duration:.1f} min")

    print("\nOrders per rider:")
    for rider in sorted(riders, key=lambda r: r["rider_id"]):
        print(f"  rider {rider['rider_id']}: {rider['orders_completed']}")


def main():
    print(f"Loading graph + restaurants around {CITY_CENTER} (dist={DIST_M}m)...")
    graph = load_or_build_graph(CITY_CENTER, dist_m=DIST_M)
    restaurants = load_or_fetch_restaurants(CITY_CENTER, dist_m=DIST_M)
    print(f"  graph: {len(graph.nodes)} nodes, edges: {len(graph.edges)}")
    print(f"  restaurants: {len(restaurants)}")

    restaurants_by_id = {r["restaurant_id"]: r for r in restaurants}

    start_points = sample_rider_depots(graph, NUM_RIDERS, seed=SEED)
    riders = make_riders(start_points)

    orders = generate_orders(
        restaurants,
        rate_per_hour=RATE_PER_HOUR,
        duration_hours=DURATION_HOURS,
        seed=SEED,
    )
    print(f"Generated {len(orders)} orders over {DURATION_HOURS}h at {RATE_PER_HOUR}/h")

    distance_fn = partial(route_distance_km, graph)
    orders = run_dispatch(
        orders,
        riders,
        restaurants_by_id,
        distance_fn,
        speed_kmh=SPEED_KMH,
        prep_time_min=PREP_TIME_MIN,
    )

    print_summary(orders, riders)


if __name__ == "__main__":
    main()
