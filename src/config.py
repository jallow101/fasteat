"""Central place for project paths and constants. No business logic here."""
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
OSM_DIR = DATA_DIR / "osm"
SIMULATED_DIR = DATA_DIR / "simulated"
ARTIFACTS_DIR = ROOT_DIR / "artifacts"

CITY_NAME = "Pisa, Italy"
CITY_CENTER = (43.7230, 10.3966)  # Piazza dei Miracoli, approx. - adjust if you want a different anchor
