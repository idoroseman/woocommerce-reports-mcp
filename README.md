# woocommerce-reports-mcp

MCP server connecting Claude Desktop to WooCommerce sites for auditing and reporting. Supports multiple sites and fetches all paginated data locally before aggregating.

## Setup

### 1. Install dependencies

```bash
uv sync
```

### 2. Configure your sites

```bash
cp sites.example.json sites.json
```

Edit `sites.json` with your WooCommerce credentials. Generate API keys at **WooCommerce → Settings → Advanced → REST API → Add key** (Read permission is sufficient).

```json
[
  {
    "name": "my-shop",
    "url": "https://myshop.com",
    "consumer_key": "ck_...",
    "consumer_secret": "cs_..."
  }
]
```

`sites.json` is gitignored — never commit it.

### 3. Connect to Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "woocommerce": {
      "command": "uv",
      "args": ["--directory", "/path/to/woocommerce-reports-mcp", "run", "main.py"]
    }
  }
}
```

Restart Claude Desktop. The WooCommerce tools will appear in the tools list.

## Testing with MCP Inspector

```bash
uv run mcp dev main.py
```

Opens the MCP Inspector in your browser (`http://localhost:5173`). All tools are listed on the left — click any tool, fill in the arguments, and hit **Run**.

## Available tools

| Tool | Description |
|------|-------------|
| `list_sites` | List all configured site names |
| `cache_status` | Show cache freshness and record counts per resource |
| `clear_cache` | Clear cached data for a site, optionally for a single resource |
| `list_orders` | Fetch all orders with optional filters (status, date range, customer) |
| `list_customers` | Fetch all customers with optional filters (role, search) |
| `list_products` | Fetch all products with optional filters (status, type, category, search) |
| `list_coupons` | Fetch all coupons with optional filters (search, date range) |
| `orders_summary` | Aggregate order stats grouped by any combination of: `status`, `payment_method`, `month`, `billing_country`, `coupon`, `customer` |
| `product_sales_summary` | Line-item level sales report grouped by variation attributes (e.g. hair color, size) |
| `customers_summary` | Customer stats: total, by country, top customers by order count |
| `products_summary` | Product stats: by type/status, low stock, out of stock |
| `coupons_summary` | Coupon stats: by discount type, usage counts, top used |

## Example queries for Claude

- "Show me an orders summary for my-shop for the last 30 days"
- "How many ahi heads were sold, broken down by hair color and size?"
- "Which customers spent the most on second-shop this year?"
- "List all out-of-stock products on my-shop"
- "What's the revenue breakdown by country for completed orders?"
