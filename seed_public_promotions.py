"""Load the verified public promotions snapshot bundled with the app."""
import json
from pathlib import Path

from providers.perekrestok_public_index import parse_public_index_snapshot


def load_seed_public_promotions(database) -> int:
    path = Path(__file__).parent / "data" / "perekrestok_public_promotions.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    products = parse_public_index_snapshot(payload)
    return database.save_public_catalog_products(products)
