import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from order_enrichment import enrich_customer_with_county, enrich_order_with_county
from wc_client import WooCommerceClient

# Fields fetched from WooCommerce during sync (comprehensive — all tools read from cache).
_SYNC_FIELDS = {
    "orders": (
        "id,status,date_created,date_modified,total,currency,customer_id,"
        "billing,shipping,payment_method_title,line_items,coupon_lines,number"
    ),
    "customers": (
        "id,email,first_name,last_name,role,date_created,date_modified,"
        "orders_count,total_spent,billing"
    ),
    "products": (
        "id,name,slug,status,type,price,regular_price,sale_price,"
        "stock_status,stock_quantity,manage_stock,date_modified,categories,tags,attributes"
    ),
    "coupons": (
        "id,code,discount_type,amount,date_created,date_expires,usage_count,usage_limit"
    ),
}

RESOURCES = tuple(_SYNC_FIELDS)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY,
    data            TEXT    NOT NULL,
    status          TEXT,
    date_created    TEXT,
    date_modified   TEXT,
    total           REAL,
    customer_id     INTEGER,
    billing_country TEXT,
    billing_postcode TEXT
);
CREATE TABLE IF NOT EXISTS customers (
    id            INTEGER PRIMARY KEY,
    data          TEXT NOT NULL,
    email         TEXT,
    role          TEXT,
    date_modified TEXT
);
CREATE TABLE IF NOT EXISTS products (
    id            INTEGER PRIMARY KEY,
    data          TEXT NOT NULL,
    name          TEXT,
    status        TEXT,
    type          TEXT,
    stock_status  TEXT,
    date_modified TEXT
);
CREATE TABLE IF NOT EXISTS coupons (
    id            INTEGER PRIMARY KEY,
    data          TEXT NOT NULL,
    code          TEXT,
    discount_type TEXT,
    date_created  TEXT
);
CREATE TABLE IF NOT EXISTS sync_meta (
    resource      TEXT PRIMARY KEY,
    last_synced   TEXT,
    total_records INTEGER
);
CREATE INDEX IF NOT EXISTS idx_orders_status       ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_date_created ON orders(date_created);
CREATE INDEX IF NOT EXISTS idx_orders_customer_id  ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_products_status     ON products(status);
CREATE INDEX IF NOT EXISTS idx_products_type       ON products(type);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


class SiteCache:
    def __init__(self, site_name: str, cache_dir: Path):
        cache_dir.mkdir(parents=True, exist_ok=True)
        db_path = cache_dir / f"{site_name}.db"
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def last_synced(self, resource: str) -> datetime | None:
        row = self._conn.execute(
            "SELECT last_synced FROM sync_meta WHERE resource = ?", (resource,)
        ).fetchone()
        return _parse_iso(row[0]) if row and row[0] else None

    def sync(self, resource: str, client: WooCommerceClient) -> dict:
        """Incremental sync (full on first run). Returns {synced, total, last_synced}."""
        last = self.last_synced(resource)
        sync_start = _now_iso()
        params: dict = {"_fields": _SYNC_FIELDS[resource]}

        if last is not None:
            if resource == "coupons":
                params["modified_after"] = last.isoformat()
            else:
                params["modified_after"] = last.isoformat()

        print(
            f"[woocommerce-reports-mcp] syncing {resource} "
            f"({'full' if last is None else f'incremental from {last.date()}'})",
            file=sys.stderr,
        )

        items = client.fetch_all(resource, params)

        with self._conn:
            for item in items:
                self._upsert(resource, item)
            self._conn.execute(
                "INSERT OR REPLACE INTO sync_meta(resource, last_synced, total_records) "
                "VALUES (?, ?, ?)",
                (resource, sync_start, self._count(resource)),
            )

        total = self._count(resource)
        print(
            f"[woocommerce-reports-mcp] {resource}: synced {len(items)} records, {total} total",
            file=sys.stderr,
        )
        return {"synced": len(items), "total": total, "last_synced": sync_start}

    def query(self, resource: str, filters: dict | None = None) -> list[dict]:
        """Return records from SQLite, applying filters where possible via SQL."""
        filters = filters or {}
        sql, args = self._build_query(resource, filters)
        rows = self._conn.execute(sql, args).fetchall()
        records = [json.loads(r[0]) for r in rows]
        if resource == "customers":
            records = [enrich_customer_with_county(record) for record in records]
        return self._python_filter(resource, records, filters)

    def status(self) -> dict:
        rows = self._conn.execute(
            "SELECT resource, last_synced, total_records FROM sync_meta"
        ).fetchall()
        now = datetime.now(timezone.utc)
        result = {}
        for resource, last_synced, total in rows:
            age_minutes = None
            if last_synced:
                delta = now - _parse_iso(last_synced)
                age_minutes = round(delta.total_seconds() / 60, 1)
            result[resource] = {
                "last_synced": last_synced,
                "total_records": total,
                "age_minutes": age_minutes,
            }
        return result

    def clear(self, resource: str | None = None) -> dict:
        """Clear cached records and sync metadata for one resource or all resources."""
        resources = self._normalize_resources(resource)
        cleared: dict[str, int] = {}
        with self._conn:
            for name in resources:
                deleted = self._conn.execute(f"DELETE FROM {name}").rowcount
                self._conn.execute("DELETE FROM sync_meta WHERE resource = ?", (name,))
                cleared[name] = deleted
        return {
            "cleared_resources": list(resources),
            "deleted_records": cleared,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _count(self, resource: str) -> int:
        return self._conn.execute(f"SELECT COUNT(*) FROM {resource}").fetchone()[0]

    def _normalize_resources(self, resource: str | None) -> tuple[str, ...]:
        if resource is None:
            return RESOURCES
        if resource not in RESOURCES:
            available = ", ".join(RESOURCES)
            raise ValueError(f"Unknown resource '{resource}'. Available resources: {available}")
        return (resource,)

    def _upsert(self, resource: str, item: dict):
        iid = item["id"]
        if resource == "orders":
            item = enrich_order_with_county(item)
        elif resource == "customers":
            item = enrich_customer_with_county(item)
        data = json.dumps(item)
        if resource == "orders":
            billing = item.get("billing") or {}
            self._conn.execute(
                "INSERT OR REPLACE INTO orders"
                "(id, data, status, date_created, date_modified, total, customer_id, billing_country, billing_postcode)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    iid, data,
                    item.get("status"),
                    item.get("date_created"),
                    item.get("date_modified"),
                    float(item.get("total") or 0),
                    item.get("customer_id"),
                    billing.get("country"),
                    billing.get("postcode"),
                ),
            )
        elif resource == "customers":
            self._conn.execute(
                "INSERT OR REPLACE INTO customers(id, data, email, role, date_modified)"
                " VALUES (?,?,?,?,?)",
                (iid, data, item.get("email"), item.get("role"), item.get("date_modified")),
            )
        elif resource == "products":
            self._conn.execute(
                "INSERT OR REPLACE INTO products(id, data, name, status, type, stock_status, date_modified)"
                " VALUES (?,?,?,?,?,?,?)",
                (
                    iid, data,
                    item.get("name"),
                    item.get("status"),
                    item.get("type"),
                    item.get("stock_status"),
                    item.get("date_modified"),
                ),
            )
        elif resource == "coupons":
            self._conn.execute(
                "INSERT OR REPLACE INTO coupons(id, data, code, discount_type, date_created)"
                " VALUES (?,?,?,?,?)",
                (iid, data, item.get("code"), item.get("discount_type"), item.get("date_created")),
            )

    def _build_query(self, resource: str, filters: dict) -> tuple[str, list]:
        """Build a SQL SELECT with whatever filters can be pushed to SQLite."""
        wheres, args = [], []

        if resource == "orders":
            if filters.get("status"):
                wheres.append("status = ?")
                args.append(filters["status"])
            if filters.get("after"):
                wheres.append("date_created >= ?")
                args.append(filters["after"])
            if filters.get("before"):
                wheres.append("date_created <= ?")
                args.append(filters["before"])
            if filters.get("customer") is not None:
                wheres.append("customer_id = ?")
                args.append(filters["customer"])

        elif resource == "products":
            if filters.get("status"):
                wheres.append("status = ?")
                args.append(filters["status"])
            if filters.get("type"):
                wheres.append("type = ?")
                args.append(filters["type"])

        elif resource == "coupons":
            if filters.get("after"):
                wheres.append("date_created >= ?")
                args.append(filters["after"])
            if filters.get("before"):
                wheres.append("date_created <= ?")
                args.append(filters["before"])

        where_clause = ("WHERE " + " AND ".join(wheres)) if wheres else ""
        return f"SELECT data FROM {resource} {where_clause}", args

    def _python_filter(self, resource: str, records: list[dict], filters: dict) -> list[dict]:
        """Apply filters that can't be pushed to SQL."""
        if resource == "customers":
            if filters.get("role"):
                records = [r for r in records if r.get("role") == filters["role"]]
            if filters.get("search"):
                term = filters["search"].lower()
                records = [
                    r for r in records
                    if term in (r.get("email") or "").lower()
                    or term in (r.get("first_name") or "").lower()
                    or term in (r.get("last_name") or "").lower()
                ]
        elif resource == "products":
            if filters.get("search"):
                term = filters["search"].lower()
                records = [r for r in records if term in (r.get("name") or "").lower()]
            if filters.get("category"):
                cat = filters["category"].lower()
                records = [
                    r for r in records
                    if any(
                        cat in (c.get("slug") or "").lower() or cat in (c.get("name") or "").lower()
                        for c in (r.get("categories") or [])
                    )
                ]
        elif resource == "coupons":
            if filters.get("search"):
                term = filters["search"].lower()
                records = [r for r in records if term in (r.get("code") or "").lower()]
        return records
