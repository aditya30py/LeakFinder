import getpass

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# ---------------- Settings (the rules we agreed) ----------------
SEED = 42
BRL_TO_INR = 18.5
MAX_DISCOUNT_PCT = 20           # policy limit, used later by the SQL rules
NORMAL_REFUND_RATE = 0.025
RATE_FAILED_PAYMENT = 0.010
RATE_EXCESS_DISCOUNT = 0.010
RATE_ABNORMAL_REFUND = 0.010
RATE_BILLING_MISMATCH = 0.015
RATE_DUPLICATE_MISSED = 0.005
N_BAD_SELLERS = 5
BAD_SELLER_WEIGHT = 8           # bad sellers get 8x more injected errors
AGENTS = [f"A{i:02d}" for i in range(1, 21)]
BAD_AGENTS = ["A17", "A18", "A19"]
REASONS = ["damaged_item", "wrong_item", "late_delivery",
           "customer_changed_mind", "quality_issue"]

rng = np.random.default_rng(SEED)


def money(x):
    return np.round(x, 2)


# ---------------- Connect and load orders ----------------
password = getpass.getpass("MySQL root password: ")
engine = create_engine(URL.create(
    "mysql+pymysql", username="root", password=password,
    host="localhost", port=3306, database="leakfinder"))

query = """
SELECT r.order_id, r.order_status, r.purchase_date,
       r.item_total, r.freight_total, r.payment_total, s.seller_id
FROM order_revenue r
JOIN (SELECT order_id, MIN(seller_id) AS seller_id
      FROM order_items GROUP BY order_id) s ON r.order_id = s.order_id
"""
with engine.connect() as conn:
    orders = pd.read_sql(text(query), conn)

for c in ["item_total", "freight_total", "payment_total"]:
    orders[c] = orders[c].astype(float)
orders["purchase_date"] = pd.to_datetime(orders["purchase_date"])
# Expected billable amount = items + freight
orders["expected"] = money(orders["item_total"] + orders["freight_total"])

billable = orders[orders["order_status"].isin(
    ["delivered", "shipped", "invoiced", "processing"])].copy()
delivered = billable[billable["order_status"] == "delivered"].copy()

# Bad sellers: a few big sellers will cause a lot of the leakage
top_sellers = delivered["seller_id"].value_counts().head(30).index.to_numpy()
bad_sellers = rng.choice(top_sellers, size=N_BAD_SELLERS, replace=False)
delivered["weight"] = np.where(
    delivered["seller_id"].isin(bad_sellers), BAD_SELLER_WEIGHT, 1.0)

# ---------------- Choose injected orders (no overlap) ----------------
remaining = delivered.copy()
picked = {}
for leak_type, rate in [
    ("failed_payment", RATE_FAILED_PAYMENT),
    ("excess_discount", RATE_EXCESS_DISCOUNT),
    ("abnormal_refund", RATE_ABNORMAL_REFUND),
    ("billing_mismatch", RATE_BILLING_MISMATCH),
    ("duplicate_or_missed", RATE_DUPLICATE_MISSED),
]:
    k = int(round(rate * len(delivered)))
    p = (remaining["weight"] / remaining["weight"].sum()).to_numpy()
    idx = rng.choice(remaining.index.to_numpy(), size=k, replace=False, p=p)
    picked[leak_type] = remaining.loc[idx].copy()
    remaining = remaining.drop(idx)

injected_ids = set()
for df in picked.values():
    injected_ids |= set(df["order_id"])
clean = billable[~billable["order_id"].isin(injected_ids)].copy()
m = len(clean)


# ---------------- Row builders ----------------
def invoice_rows(df, amount, days=1):
    return pd.DataFrame({
        "order_id": df["order_id"].to_numpy(),
        "invoiced_amount": np.asarray(amount),
        "invoice_date": (df["purchase_date"] + pd.Timedelta(days=days)).to_numpy(),
        "billing_status": "issued",
    })


def discount_rows(df, pct, amount, approved_by, status):
    return pd.DataFrame({
        "order_id": df["order_id"].to_numpy(),
        "discount_amount": np.asarray(amount),
        "discount_pct": np.asarray(pct),
        "approved_by": approved_by,
        "approval_status": status,
    })


def refund_rows(df, amount, agents, days):
    return pd.DataFrame({
        "order_id": df["order_id"].to_numpy(),
        "refund_amount": np.asarray(amount),
        "refund_date": (df["purchase_date"] + pd.to_timedelta(days, unit="D")).to_numpy(),
        "reason": rng.choice(REASONS, size=len(df)),
        "agent_id": np.asarray(agents),
    })


def attempt_rows(df, status, amount, hours=0):
    return pd.DataFrame({
        "order_id": df["order_id"].to_numpy(),
        "attempt_status": status,
        "amount": np.asarray(amount),
        "attempt_date": (df["purchase_date"] + pd.Timedelta(hours=hours)).to_numpy(),
    })


def label_rows(df, leak_type, amount):
    return pd.DataFrame({
        "order_id": df["order_id"].to_numpy(),
        "leak_type": leak_type,
        "injected_amount": money(np.asarray(amount, dtype=float)),
    })


invoices, discounts, refunds, attempts, labels = [], [], [], [], []

# ---------------- Clean records ----------------
# Normal discounts: 16% of orders get 2-10%; 1% get a big discount approved by a manager
r = rng.random(m)
has_disc = r < 0.16
big_disc = r < 0.01
pct = np.where(big_disc, rng.uniform(21, 35, m), rng.uniform(2, 10, m))
clean["discount_pct"] = np.where(has_disc, pct, 0.0).round(2)
clean["discount_amount"] = money(clean["item_total"] * clean["discount_pct"] / 100)
approved_by = np.where(big_disc, "manager", "system")

# Harmless noise: 3% of invoices differ by under 0.50 (below the 1 BRL tolerance)
noise = np.where(rng.random(m) < 0.03, rng.uniform(-0.5, 0.5, m), 0.0)
clean["invoiced_amount"] = money(clean["expected"] - clean["discount_amount"] + noise)

invoices.append(invoice_rows(clean, clean["invoiced_amount"]))
d = clean[has_disc]
discounts.append(discount_rows(
    d, d["discount_pct"], d["discount_amount"],
    approved_by[has_disc], "approved"))

# Normal refunds: ~2.5% of delivered orders (a bit higher in Nov/Dec)
month_factor = np.where(clean["purchase_date"].dt.month.isin([11, 12]), 1.5, 1.0)
is_delivered = clean["order_status"].eq("delivered").to_numpy()
refund_mask = is_delivered & (rng.random(m) < NORMAL_REFUND_RATE * month_factor)
rf = clean[refund_mask]
refunds.append(refund_rows(
    rf,
    money(rf["item_total"].to_numpy() * rng.uniform(0.3, 1.0, len(rf))),
    rng.choice(AGENTS, size=len(rf)),
    rng.integers(10, 41, len(rf))))

# ---------------- Injected leaks ----------------
# 1. Failed payment: order delivered but every payment attempt failed
fp = picked["failed_payment"]
invoices.append(invoice_rows(fp, fp["expected"]))
attempts.append(attempt_rows(fp, "failed", fp["payment_total"], hours=0))
attempts.append(attempt_rows(fp, "failed", fp["payment_total"], hours=24))
labels.append(label_rows(fp, "failed_payment", fp["expected"]))

# 2. Excess / unauthorized discount: 21-45%, half pending approval, half approved by an agent
ed = picked["excess_discount"]
k = len(ed)
ed_pct = rng.uniform(21, 45, k).round(2)
ed_amt = money(ed["item_total"].to_numpy() * ed_pct / 100)
unapproved = rng.random(k) < 0.5
invoices.append(invoice_rows(ed, ed["expected"].to_numpy() - ed_amt))
discounts.append(discount_rows(
    ed, ed_pct, ed_amt,
    np.where(unapproved, None, "agent"),
    np.where(unapproved, "pending", "approved")))
labels.append(label_rows(ed, "excess_discount", ed_amt))

# 3. Abnormal refund: refund is 105-160% of the item value, pushed by a few bad agents
ar = picked["abnormal_refund"]
agent_w = np.array([8.0 if a in BAD_AGENTS else 1.0 for a in AGENTS])
ar_amt = money(ar["item_total"].to_numpy() * rng.uniform(1.05, 1.6, len(ar)))
ar_agents = rng.choice(AGENTS, size=len(ar), p=agent_w / agent_w.sum())
invoices.append(invoice_rows(ar, ar["expected"]))
refunds.append(refund_rows(ar, ar_amt, ar_agents, rng.integers(10, 41, len(ar))))
labels.append(label_rows(ar, "abnormal_refund", ar_amt - ar["item_total"].to_numpy()))

# 4. Billing mismatch: half have no invoice, half are invoiced at 50-90% of item value
bm = picked["billing_mismatch"]
no_invoice = rng.random(len(bm)) < 0.5
bm_none, bm_under = bm[no_invoice], bm[~no_invoice]
under_amt = money(bm_under["item_total"].to_numpy() * rng.uniform(0.5, 0.9, len(bm_under)))
invoices.append(invoice_rows(bm_under, under_amt))
labels.append(label_rows(bm_none, "billing_mismatch", bm_none["expected"]))
labels.append(label_rows(bm_under, "billing_mismatch",
                         bm_under["expected"].to_numpy() - under_amt))

# 5. Duplicate or missed charge: half are billed twice, half never had freight billed
dm = picked["duplicate_or_missed"]
is_dup = rng.random(len(dm)) < 0.5
dup, miss = dm[is_dup], dm[~is_dup]
invoices.append(invoice_rows(dup, dup["expected"]))
invoices.append(invoice_rows(dup, dup["expected"], days=2))
invoices.append(invoice_rows(miss, miss["item_total"]))
labels.append(label_rows(dup, "duplicate_or_missed", dup["expected"]))
labels.append(label_rows(miss, "duplicate_or_missed", miss["freight_total"]))

# ---------------- Payment attempts for everyone else ----------------
paid = billable[~billable["order_id"].isin(set(fp["order_id"]))]
attempts.append(attempt_rows(paid, "success", paid["payment_total"]))
retry = paid[rng.random(len(paid)) < 0.03]       # harmless: failed once, then recovered
attempts.append(attempt_rows(retry, "failed", retry["payment_total"], hours=-1))

# 6. Hidden pattern (NOT covered by any SQL rule): refund abuse by bad agents.
#    Refunds stay under the item value, so the policy rules cannot see them.
already_refunded = set(pd.concat(refunds)["order_id"])
pool = clean[clean["order_status"].eq("delivered")
             & ~clean["order_id"].isin(already_refunded)]
k_h = int(round(0.005 * len(delivered)))
w_h = np.where(pool["seller_id"].isin(bad_sellers), BAD_SELLER_WEIGHT, 1.0)
hid = pool.loc[rng.choice(pool.index.to_numpy(), size=k_h,
                          replace=False, p=w_h / w_h.sum())]
hid_amt = money(hid["item_total"].to_numpy() * rng.uniform(0.85, 1.0, len(hid)))
hid_agents = rng.choice(BAD_AGENTS, size=len(hid))
refunds.append(refund_rows(hid, hid_amt, hid_agents, rng.integers(5, 21, len(hid))))
labels.append(label_rows(hid, "hidden_refund_abuse", hid_amt))

# ---------------- Write to MySQL ----------------
tables = {
    "billing_records": pd.concat(invoices, ignore_index=True),
    "discount_approvals": pd.concat(discounts, ignore_index=True),
    "refunds": pd.concat(refunds, ignore_index=True),
    "payment_attempts": pd.concat(attempts, ignore_index=True),
    "leak_labels": pd.concat(labels, ignore_index=True),
}

with engine.begin() as conn:
    for name in tables:
        conn.execute(text(f"TRUNCATE TABLE {name}"))

for name, df in tables.items():
    df.to_sql(name, engine, if_exists="append", index=False, chunksize=5000)
    print(f"{name}: {len(df):,} rows")

summary = (tables["leak_labels"].groupby("leak_type")["injected_amount"]
           .agg(orders="count", total_brl="sum"))
summary["total_inr"] = summary["total_brl"] * BRL_TO_INR
print()
print(summary.round(2))
print(f"\nBad sellers (hidden answer): {list(bad_sellers)}")
print("Done.")