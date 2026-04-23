from app_context import SITES, _get_site, mcp
from cache import RESOURCES


@mcp.tool()
def list_sites() -> list[str]:
    """Return the names of all configured WooCommerce sites."""
    return list(SITES.keys())


@mcp.tool()
def cache_status(site: str) -> dict:
    """Show last sync time, record count, and cache age for each resource on a site.

    Args:
        site: Site name as configured in sites.json.
    """
    _, cache = _get_site(site)
    return cache.status()


@mcp.tool()
def clear_cache(site: str, resource: str | None = None) -> dict:
    """Clear cached data for one site, optionally limited to a single resource.

    Intended for debugging stale or unexpected local cache contents.

    Args:
        site: Site name as configured in sites.json.
        resource: Optional resource to clear. Supported values: orders, customers,
            products, coupons. Omit to clear all cached resources for the site.
    """
    if resource is not None and resource not in RESOURCES:
        available = ", ".join(RESOURCES)
        raise ValueError(f"Unknown resource '{resource}'. Available resources: {available}")
    _, cache = _get_site(site)
    return cache.clear(resource)
