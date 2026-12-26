"""Build the normalized Olist SQLite database from raw CSVs."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOCAL_RAW = PROJECT_ROOT / "data" / "raw"
SHARED_RAW = PROJECT_ROOT.parents[1] / "data" / "olist"
DEFAULT_DB = PROJECT_ROOT / "data" / "olist.db"
SCHEMA_PATH = PROJECT_ROOT / "sql" / "01_schema.sql"


def resolve_raw_dir() -> Path:
    if (LOCAL_RAW / "olist_orders_dataset.csv").exists():
        return LOCAL_RAW
    if (SHARED_RAW / "olist_orders_dataset.csv").exists():
        return SHARED_RAW
    raise FileNotFoundError(f"Olist CSVs not found in {LOCAL_RAW} or {SHARED_RAW}")


def build_database(raw_dir: Path | None = None, db_path: Path | None = None) -> Path:
    src = raw_dir or resolve_raw_dir()
    dest = db_path or DEFAULT_DB
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()

    conn = sqlite3.connect(dest)
    conn.executescript(SCHEMA_PATH.read_text())

    # Load lookup translation first
    trans_path = src / "product_category_name_translation.csv"
    trans = pd.read_csv(trans_path) if trans_path.exists() else pd.DataFrame(
        columns=["product_category_name", "product_category_name_english"]
    )

    customers = pd.read_csv(src / "olist_customers_dataset.csv")
    customers.to_sql("customers", conn, if_exists="append", index=False)

    orders = pd.read_csv(src / "olist_orders_dataset.csv")
    orders.to_sql("orders", conn, if_exists="append", index=False)

    sellers = pd.read_csv(src / "olist_sellers_dataset.csv")
    sellers.to_sql("sellers", conn, if_exists="append", index=False)

    products = pd.read_csv(src / "olist_products_dataset.csv").merge(
        trans, on="product_category_name", how="left"
    )
    products.to_sql("products", conn, if_exists="append", index=False)

    items = pd.read_csv(src / "olist_order_items_dataset.csv")
    items.to_sql("order_items", conn, if_exists="append", index=False)

    payments = pd.read_csv(src / "olist_order_payments_dataset.csv")
    payments.to_sql("order_payments", conn, if_exists="append", index=False)

    reviews = pd.read_csv(src / "olist_order_reviews_dataset.csv")
    reviews.to_sql("order_reviews", conn, if_exists="append", index=False)

    conn.commit()

    print(f"Built SQLite database at {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
    for tbl in ("customers", "orders", "sellers", "products", "order_items", "order_payments", "order_reviews"):
        cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        print(f"  {tbl:16s}: {cnt:>9,d} rows")
    conn.close()
    return dest


if __name__ == "__main__":
    build_database()
