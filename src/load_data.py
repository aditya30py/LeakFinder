import getpass
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

RAW = Path("data/raw")

# table -> (csv file, date columns, columns to keep as text)
TABLES = {
    "customers": ("olist_customers_dataset.csv", [], ["customer_zip_code_prefix"]),
    "sellers": ("olist_sellers_dataset.csv", [], ["seller_zip_code_prefix"]),
    "products": ("olist_products_dataset.csv", [], []),
    "product_category_translation": ("product_category_name_translation.csv", [], []),
    "orders": (
        "olist_orders_dataset.csv",
        [
            "order_purchase_timestamp",
            "order_approved_at",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ],
        [],
    ),
    "order_items": ("olist_order_items_dataset.csv", ["shipping_limit_date"], []),
    "order_payments": ("olist_order_payments_dataset.csv", [], []),
    "order_reviews": (
        "olist_order_reviews_dataset.csv",
        ["review_creation_date", "review_answer_timestamp"],
        [],
    ),
}

password = getpass.getpass("MySQL root password: ")
url = URL.create(
    "mysql+pymysql",
    username="root",
    password=password,
    host="localhost",
    port=3306,
    database="leakfinder",
)
engine = create_engine(url)

for table, (csv_name, date_cols, text_cols) in TABLES.items():
    df = pd.read_csv(
        RAW / csv_name,
        parse_dates=date_cols,
        dtype={c: str for c in text_cols},
    )
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {table}"))  # safe to re-run
    df.to_sql(table, engine, if_exists="append", index=False, chunksize=5000)
    print(f"{table}: loaded {len(df):,} rows")

print("Done.")