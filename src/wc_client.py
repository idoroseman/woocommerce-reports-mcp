import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from time import sleep

from requests.exceptions import ConnectionError, ReadTimeout
from woocommerce import API

MAX_WORKERS = 5  # concurrent page fetches — keep polite to the WooCommerce server
PER_PAGE = 100  # WooCommerce max per_page value
REQUEST_TIMEOUT = int(os.environ.get("WC_HTTP_TIMEOUT_SECONDS", "60"))
RETRY_ATTEMPTS = int(os.environ.get("WC_HTTP_RETRY_ATTEMPTS", "2"))
RETRY_BACKOFF_SECONDS = float(os.environ.get("WC_HTTP_RETRY_BACKOFF_SECONDS", "1.5"))

class WooCommerceClient:
    def __init__(self, url: str, consumer_key: str, consumer_secret: str):
        self.api = API(
            url=url,
            consumer_key=consumer_key,
            consumer_secret=consumer_secret,
            version="wc/v3",
            timeout=REQUEST_TIMEOUT,
        )

    def _get(self, endpoint: str, params: dict, page: int) -> list[dict]:
        for attempt in range(RETRY_ATTEMPTS + 1):
            try:
                response = self.api.get(endpoint, params={**params, "per_page": PER_PAGE, "page": page})
                response.raise_for_status()
                return response
            except (ConnectionError, ReadTimeout):
                if attempt >= RETRY_ATTEMPTS:
                    raise
                delay = RETRY_BACKOFF_SECONDS * (attempt + 1)
                print(
                    f"[woocommerce-reports-mcp] retrying {endpoint} page {page} after transient network timeout "
                    f"({attempt + 1}/{RETRY_ATTEMPTS}) in {delay:.1f}s",
                    file=sys.stderr,
                )
                sleep(delay)

    def _fetch_page(self, endpoint: str, params: dict, page: int) -> list[dict]:
        r = self._get(endpoint, params, page)
        return r.json()

    def fetch_all(self, endpoint: str, params: dict | None = None) -> list[dict]:
        """Fetch every page concurrently and return the combined list."""
        params = params or {}

        # Page 1 tells us the total page count via X-WP-TotalPages.
        r = self._get(endpoint, params, 1)
        first = r.json()
        if not first:
            return []

        total_pages = int(r.headers.get("X-WP-TotalPages", 1))

        if total_pages == 1:
            return first

        # Fetch remaining pages in parallel, preserving order.
        pages: dict[int, list[dict]] = {1: first}
        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {
                pool.submit(self._fetch_page, endpoint, params, p): p
                for p in range(2, total_pages + 1)
            }
            for future in as_completed(futures):
                pages[futures[future]] = future.result()

        return [item for p in sorted(pages) for item in pages[p]]

    def get_orders(self, **filters) -> list[dict]:
        return self.fetch_all("orders", filters)

    def get_customers(self, **filters) -> list[dict]:
        return self.fetch_all("customers", filters)

    def get_products(self, **filters) -> list[dict]:
        return self.fetch_all("products", filters)

    def get_coupons(self, **filters) -> list[dict]:
        return self.fetch_all("coupons", filters)
