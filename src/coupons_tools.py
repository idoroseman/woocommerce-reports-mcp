from collections import Counter

from app_context import _get_cached, _slim, mcp


@mcp.tool()
def list_coupons(
    site: str,
    search: str | None = None,
    after: str | None = None,
    before: str | None = None,
) -> list[dict]:
    """Fetch all coupons from a WooCommerce site, optionally filtered.

    Results are served from a local cache and refreshed automatically.

    Args:
        site: Site name as configured in sites.json.
        search: Search term to filter coupons by code.
        after: Only coupons created after this ISO 8601 date.
        before: Only coupons created before this ISO 8601 date.
    """
    cache = _get_cached(site, "coupons")
    filters: dict = {}
    if search:
        filters["search"] = search
    if after:
        filters["after"] = after
    if before:
        filters["before"] = before
    return _slim(cache.query("coupons", filters))


@mcp.tool()
def coupons_summary(site: str) -> dict:
    """Return aggregate statistics for coupons on a WooCommerce site.

    Reads from local cache and computes:
    total_coupons, by_discount_type, total_usage_count, top_used_coupons.

    Args:
        site: Site name as configured in sites.json.
    """
    cache = _get_cached(site, "coupons")
    coupons = cache.query("coupons")

    by_type: Counter = Counter(c.get("discount_type") for c in coupons)
    total_usage = sum(c.get("usage_count", 0) for c in coupons)

    top = sorted(coupons, key=lambda c: c.get("usage_count", 0), reverse=True)[:10]
    top_coupons = [
        {
            "code": c.get("code"),
            "discount_type": c.get("discount_type"),
            "amount": c.get("amount"),
            "usage_count": c.get("usage_count", 0),
            "usage_limit": c.get("usage_limit"),
            "expiry_date": c.get("date_expires"),
        }
        for c in top
    ]

    return {
        "total_coupons": len(coupons),
        "by_discount_type": dict(by_type),
        "total_usage_count": total_usage,
        "top_used_coupons": top_coupons,
    }
