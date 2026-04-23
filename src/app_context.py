import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from cache import SiteCache
from wc_client import WooCommerceClient

mcp = FastMCP("woocommerce")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_sites() -> dict[str, WooCommerceClient]:
    config_path = Path(os.environ.get("WC_SITES_FILE", PROJECT_ROOT / "sites.json"))
    if not config_path.exists():
        print(
            f"[woocommerce-reports-mcp] WARNING: {config_path} not found. "
            "Copy sites.example.json to sites.json and fill in your credentials.",
            file=sys.stderr,
        )
        return {}
    with open(config_path) as f:
        entries = json.load(f)
    return {
        e["name"]: WooCommerceClient(e["url"], e["consumer_key"], e["consumer_secret"])
        for e in entries
    }


SITES: dict[str, WooCommerceClient] = _load_sites()

CACHE_DIR = Path(os.environ.get("WC_CACHE_DIR", PROJECT_ROOT / ".cache"))
CACHES: dict[str, SiteCache] = {name: SiteCache(name, CACHE_DIR) for name in SITES}

CACHE_TTL = int(os.environ.get("WC_CACHE_TTL_MINUTES", "15"))


def _get_site(site: str) -> tuple[WooCommerceClient, SiteCache]:
    if site not in SITES:
        available = ", ".join(SITES) or "(none configured)"
        raise ValueError(f"Unknown site '{site}'. Available sites: {available}")
    return SITES[site], CACHES[site]


def _get_cached(site: str, resource: str) -> SiteCache:
    """Return the cache, triggering an incremental (or full) sync if stale."""
    client, cache = _get_site(site)
    last = cache.last_synced(resource)
    if last is None:
        stale = True
    else:
        age_minutes = (datetime.now(timezone.utc) - last).total_seconds() / 60
        stale = age_minutes > CACHE_TTL
    if stale:
        cache.sync(resource, client)
    return cache


_STRIP_KEYS = frozenset({
    "meta_data", "_links", "_embedded",
    "yoast_head", "yoast_head_json",
    "description", "short_description", "purchase_note",
})


def _summarize_line_items(items: list[dict], prefix: str) -> dict:
    product_ids = []
    variation_ids = []
    names = []
    quantity_total = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if name:
            names.append(name)
        product_id = item.get("product_id")
        if product_id is not None:
            product_ids.append(product_id)
        variation_id = item.get("variation_id")
        if variation_id:
            variation_ids.append(variation_id)
        quantity_total += int(item.get("quantity") or 0)

    return {
        f"{prefix}_count": len(items),
        f"{prefix}_names": names,
        f"{prefix}_product_ids": product_ids,
        f"{prefix}_variation_ids": variation_ids,
        f"{prefix}_quantity_total": quantity_total,
    }


def _summarize_coupon_lines(items: list[dict], prefix: str) -> dict:
    codes = []
    for item in items:
        if not isinstance(item, dict):
            continue
        code = item.get("code")
        if code:
            codes.append(code)

    return {
        f"{prefix}_count": len(items),
        f"{prefix}_codes": codes,
    }


def _flatten_dict(obj: dict, prefix: str = "") -> dict:
    """Flatten nested dictionaries into a single level using underscore-separated keys."""
    flat: dict = {}
    for key, value in obj.items():
        if key in _STRIP_KEYS:
            continue
        flat_key = f"{prefix}_{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(_flatten_dict(value, flat_key))
        elif isinstance(value, list):
            if key == "line_items":
                flat.update(_summarize_line_items(value, flat_key))
            elif key == "coupon_lines":
                flat.update(_summarize_coupon_lines(value, flat_key))
            else:
                flat[flat_key] = _slim(value)
        else:
            flat[flat_key] = value
    return flat


def _slim(obj: object) -> object:
    """Strip heavy fields and flatten nested dictionaries for Claude-facing raw outputs."""
    if isinstance(obj, list):
        return [_slim(item) for item in obj]
    if isinstance(obj, dict):
        return _flatten_dict(obj)
    return obj


def _order_group_keys(order: dict, dimension: str) -> list[str]:
    """Return the group key(s) for an order under the given dimension."""
    if dimension == "status":
        return [order.get("status") or "unknown"]
    if dimension == "payment_method":
        return [order.get("payment_method_title") or "unknown"]
    if dimension == "month":
        date = order.get("date_created", "")
        return [date[:7] if date else "unknown"]
    if dimension in ("billing_country", "country"):
        return [order.get("billing", {}).get("country") or "unknown"]
    if dimension == "state":
        return [order.get("billing", {}).get("state") or "unknown"]
    if dimension == "zip_code":
        return [order.get("billing", {}).get("postcode") or "unknown"]
    if dimension == "city":
        return [order.get("billing", {}).get("city") or "unknown"]
    if dimension == "county":
        return [order.get("billing", {}).get("county") or "unknown"]
    if dimension == "coupon":
        codes = [line.get("code") for line in order.get("coupon_lines", []) if line.get("code")]
        return codes or ["none"]
    if dimension == "customer":
        email = order.get("billing", {}).get("email")
        return [email or f"guest#{order.get('id')}"]
    raise ValueError(
        f"Unknown group_by dimension '{dimension}'. "
        "Supported: status, payment_method, month, country, state, "
        "city, zip_code, county, coupon, customer."
    )
