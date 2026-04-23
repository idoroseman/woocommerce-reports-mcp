from collections import Counter

from app_context import _get_cached, _slim, mcp


@mcp.tool()
def list_products(
    site: str,
    status: str | None = None,
    product_type: str | None = None,
    category: str | None = None,
    search: str | None = None,
) -> list[dict]:
    """Fetch all products from a WooCommerce site, optionally filtered.

    Results are served from a local cache and refreshed automatically.

    Args:
        site: Site name as configured in sites.json.
        status: Filter by product status (e.g. 'publish', 'draft', 'private').
        product_type: Filter by type (e.g. 'simple', 'variable', 'grouped').
        category: Filter by category slug or name.
        search: Search term to filter products by name.
    """
    cache = _get_cached(site, "products")
    filters: dict = {}
    if status:
        filters["status"] = status
    if product_type:
        filters["type"] = product_type
    if category:
        filters["category"] = category
    if search:
        filters["search"] = search
    return _slim(cache.query("products", filters))


@mcp.tool()
def products_summary(site: str) -> dict:
    """Return aggregate statistics for products on a WooCommerce site.

    Reads from local cache and computes:
    total_products, by_status, by_type, low_stock_count, out_of_stock_count.

    Args:
        site: Site name as configured in sites.json.
    """
    cache = _get_cached(site, "products")
    products = cache.query("products")

    by_status: Counter = Counter(p.get("status") for p in products)
    by_type: Counter = Counter(p.get("type") for p in products)

    low_stock = [
        p for p in products
        if p.get("manage_stock")
        and p.get("stock_status") == "instock"
        and isinstance(p.get("stock_quantity"), int)
        and p["stock_quantity"] <= 5
    ]
    out_of_stock = [p for p in products if p.get("stock_status") == "outofstock"]

    return {
        "total_products": len(products),
        "by_status": dict(by_status),
        "by_type": dict(by_type),
        "low_stock_count": len(low_stock),
        "out_of_stock_count": len(out_of_stock),
        "low_stock_products": [
            {"id": p["id"], "name": p["name"], "stock_quantity": p.get("stock_quantity")}
            for p in low_stock
        ],
    }
