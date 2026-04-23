from functools import lru_cache

import zipcodes


@lru_cache(maxsize=4096)
def zip_lookup(postcode: str) -> dict:
    """Return location fields for a US zip code."""
    try:
        results = zipcodes.matching(postcode.strip())
        return results[0] if results else {}
    except Exception:
        return {}


def postcode_county(*postcodes: str | None) -> str | None:
    """Resolve the first county found from a list of postcodes."""
    for postcode in postcodes:
        if not postcode:
            continue
        county = zip_lookup(postcode).get("county")
        if county:
            return county
    return None


def enrich_order_with_county(order: dict) -> dict:
    """Return an order copy enriched with billing, shipping, and top-level county fields."""
    enriched = dict(order)

    billing = dict(enriched.get("billing") or {})
    shipping = dict(enriched.get("shipping") or {})

    billing_postcode = billing.get("postcode")
    shipping_postcode = shipping.get("postcode")

    billing_county = postcode_county(billing_postcode)
    shipping_county = postcode_county(shipping_postcode, billing_postcode)
    order_county = shipping_county or billing_county

    if billing:
        if billing_county:
            billing["county"] = billing_county
        enriched["billing"] = billing

    if shipping:
        if shipping_county:
            shipping["county"] = shipping_county
        enriched["shipping"] = shipping

    return enriched


def enrich_customer_with_county(customer: dict) -> dict:
    """Return a customer copy enriched with billing and top-level county fields."""
    enriched = dict(customer)

    billing = dict(enriched.get("billing") or {})
    billing_county = postcode_county(billing.get("postcode"))

    if billing:
        if billing_county:
            billing["county"] = billing_county
        enriched["billing"] = billing


    return enriched