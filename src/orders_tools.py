from collections import defaultdict

from app_context import _get_cached, _order_group_keys, _slim, mcp


@mcp.tool()
def list_orders(
    site: str,
    status: str | None = None,
    after: str | None = None,
    before: str | None = None,
    customer_id: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict]:
    """Fetch all orders from a WooCommerce site, optionally filtered.

    Results are served from a local cache and refreshed automatically
    every 15 minutes (configurable via WC_CACHE_TTL_MINUTES). Responses are
    paginated by default to keep MCP Inspector responsive.

    Args:
        site: Site name as configured in sites.json.
        status: Filter by order status (e.g. 'completed', 'processing', 'pending', 'refunded').
        after: Only orders created after this ISO 8601 date (e.g. '2024-01-01T00:00:00').
        before: Only orders created before this ISO 8601 date.
        customer_id: Only orders for this customer ID.
        limit: Maximum number of orders to return. Defaults to 100. Use 0 to return all.
        offset: Number of orders to skip before returning results.
    """
    cache = _get_cached(site, "orders")
    filters: dict = {}
    if status:
        filters["status"] = status
    if after:
        filters["after"] = after
    if before:
        filters["before"] = before
    if customer_id is not None:
        filters["customer"] = customer_id
    orders = cache.query("orders", filters)
    if offset:
        orders = orders[offset:]
    if limit > 0:
        orders = orders[:limit]
    return _slim(orders)


@mcp.tool()
def orders_summary(
    site: str,
    after: str | None = None,
    before: str | None = None,
    status: str | None = None,
    product_ids: list[int] | None = None,
    group_by: list[str] | None = None,
) -> dict:
    """Return aggregate statistics for orders on a WooCommerce site.

    Reads from local cache and groups results by the requested dimensions.

    Args:
        site: Site name as configured in sites.json.
        after: Only include orders created after this ISO 8601 date.
        before: Only include orders created before this ISO 8601 date.
        status: Filter by order status (e.g. 'completed', 'processing').
        product_ids: Only include orders containing at least one of these
            product IDs (matched against line item product_id/variation_id).
        group_by: List of dimensions to group results by. Each dimension
            produces a breakdown of count + revenue. Supported values:
            'status', 'payment_method', 'month', 'country', 'state',
            'city', 'zip_code', 'county', 'coupon', 'customer'.
            Defaults to ['status', 'payment_method', 'month'].
    """
    cache = _get_cached(site, "orders")
    filters: dict = {}
    if after:
        filters["after"] = after
    if before:
        filters["before"] = before
    if status:
        filters["status"] = status

    orders = cache.query("orders", filters)

    if product_ids:
        pid_set = set(product_ids)
        orders = [
            o for o in orders
            if any(
                li.get("product_id") in pid_set or li.get("variation_id") in pid_set
                for li in o.get("line_items", [])
            )
        ]

    total_revenue = sum(float(o.get("total", 0)) for o in orders)
    dimensions = group_by or ["status", "payment_method", "month"]
    groups: dict[str, dict] = {}
    for dimension in dimensions:
        buckets: dict[str, dict] = defaultdict(lambda: {"count": 0, "revenue": 0.0})
        for o in orders:
            rev = float(o.get("total", 0))
            for key in _order_group_keys(o, dimension):
                buckets[key]["count"] += 1
                buckets[key]["revenue"] += rev
        groups[dimension] = {
            k: {"count": v["count"], "revenue": round(v["revenue"], 2)}
            for k, v in sorted(buckets.items())
        }

    return {
        "total_orders": len(orders),
        "total_revenue": round(total_revenue, 2),
        "avg_order_value": round(total_revenue / len(orders), 2) if orders else 0,
        "groups": groups,
    }


@mcp.tool()
def product_sales_summary(
    site: str,
    product_ids: list[int] | None = None,
    search: str | None = None,
    after: str | None = None,
    before: str | None = None,
    status: str = "completed",
    group_by: list[str] | None = None,
) -> dict:
    """Summarize sales of specific products grouped by their variation attributes.

    Operates at the line-item level, reporting quantity sold and revenue per
    attribute combination. Perfect for questions like "how many ahi heads sold
    by hair color and size".

    Attribute names in group_by are matched case-insensitively against the
    line item's meta_data keys and display_key fields; the 'pa_' prefix and
    hyphens/underscores are ignored (e.g. 'hair color' matches 'pa_hair-color').
    Use the special value 'variation' to group by the full variation name.

    Args:
        site: Site name as configured in sites.json.
        product_ids: Only include line items for these product IDs.
        search: Filter line items whose name contains this string (case-insensitive).
        after: Only orders created after this ISO 8601 date.
        before: Only orders created before this ISO 8601 date.
        status: Order status to include. Defaults to 'completed'. Use 'any' for all statuses.
        group_by: Variation attribute names to group by, e.g. ['hair color', 'size'].
            Results are combined into a composite key when multiple are given.
            Omit to get totals only.
    """
    cache = _get_cached(site, "orders")
    filters: dict = {}
    if after:
        filters["after"] = after
    if before:
        filters["before"] = before
    if status and status != "any":
        filters["status"] = status

    orders = cache.query("orders", filters)
    pid_set = set(product_ids) if product_ids else None
    search_lower = search.lower() if search else None
    dimensions = [d.lower() for d in group_by] if group_by else []

    def _norm(key: str) -> str:
        return key.lower().removeprefix("pa_").replace("-", " ").replace("_", " ").strip()

    def _attr_value(meta: dict[str, str], dim: str) -> str:
        return next((v for k, v in meta.items() if _norm(k) == dim), "unknown")

    buckets: dict[str, dict] = defaultdict(lambda: {"quantity": 0, "revenue": 0.0, "order_ids": set()})
    total_qty = 0
    total_rev = 0.0

    for order in orders:
        oid = order.get("id")
        for item in order.get("line_items", []):
            if pid_set and item.get("product_id") not in pid_set and item.get("variation_id") not in pid_set:
                continue
            if search_lower and search_lower not in (item.get("name") or "").lower():
                continue

            qty = item.get("quantity", 0)
            rev = float(item.get("total", 0))
            total_qty += qty
            total_rev += rev

            if not dimensions:
                group_key = "all"
            else:
                meta: dict[str, str] = {}
                for m in item.get("meta_data", []):
                    val = str(m.get("display_value") or m.get("value") or "")
                    meta[_norm(str(m.get("key", "")))] = val
                    meta[_norm(str(m.get("display_key") or ""))] = val

                parts = []
                for dim in dimensions:
                    if dim == "variation":
                        parts.append(item.get("name") or "unknown")
                    else:
                        parts.append(_attr_value(meta, dim))
                group_key = " / ".join(parts)

            buckets[group_key]["quantity"] += qty
            buckets[group_key]["revenue"] += rev
            buckets[group_key]["order_ids"].add(oid)

    breakdown = {
        k: {
            "quantity": v["quantity"],
            "revenue": round(v["revenue"], 2),
            "order_count": len(v["order_ids"]),
        }
        for k, v in sorted(buckets.items(), key=lambda x: -x[1]["revenue"])
    }

    return {
        "total_quantity": total_qty,
        "total_revenue": round(total_rev, 2),
        "group_by": group_by or [],
        "breakdown": breakdown,
    }
