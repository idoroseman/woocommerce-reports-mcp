import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from app_context import mcp

# Import modules for side effects: each module registers @mcp.tool endpoints.
import coupons_tools
import customers_tools
import orders_tools
import products_tools
import utility_tools

_ = (utility_tools, orders_tools, customers_tools, products_tools, coupons_tools)


def main():
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
