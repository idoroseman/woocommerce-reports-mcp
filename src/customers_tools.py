from collections import Counter

from app_context import _get_cached, _slim, mcp


@mcp.tool()
def list_customers(
    site: str,
    role: str | None = None,
    search: str | None = None,
) -> list[dict]:
    """Fetch all customers from a WooCommerce site, optionally filtered.

    Results are served from a local cache and refreshed automatically.

    Args:
        site: Site name as configured in sites.json.
        role: Filter by user role (e.g. 'customer', 'subscriber').
        search: Search term to filter customers by name or email.
    """
    cache = _get_cached(site, "customers")
    filters: dict = {}
    if role:
        filters["role"] = role
    if search:
        filters["search"] = search
    return _slim(cache.query("customers", filters))


@mcp.tool()
def customers_summary(site: str) -> dict:
    """Return aggregate statistics for customers on a WooCommerce site.

    Reads from local cache and computes:
    total_customers, by_country, top_customers_by_order_count.

    Args:
        site: Site name as configured in sites.json.
    """
    cache = _get_cached(site, "customers")
    customers = cache.query("customers")

    by_country: Counter = Counter(
        c.get("billing", {}).get("country")
        for c in customers
        if c.get("billing", {}).get("country")
    )
    top = sorted(customers, key=lambda c: c.get("orders_count", 0), reverse=True)[:10]
    top_customers = [
        {
            "id": c.get("id"),
            "name": f"{c.get('first_name', '')} {c.get('last_name', '')}".strip(),
            "email": c.get("email"),
            "orders_count": c.get("orders_count", 0),
            "total_spent": c.get("total_spent", "0"),
        }
        for c in top
    ]

    return {
        "total_customers": len(customers),
        "by_country": dict(by_country.most_common(20)),
        "top_customers_by_order_count": top_customers,
    }
