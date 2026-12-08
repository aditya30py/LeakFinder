# LeakFinder: Revenue Leakage Analysis

Finds revenue that an e-commerce business earned but never collected, such as billing errors, failed payments, duplicate or missed invoices, excess discounts and refund abuse. It combines SQL detection rules with an Isolation Forest anomaly model and presents the results in a Power BI dashboard.

**Stack:** MySQL · Python (pandas, scikit-learn) · Power BI

![LeakFinder dashboard](reports/screenshots/dashboard_page1.png)

---

## Key results

| Metric | Value |
|---|---|
| Orders analysed | ~98,700 |
| Revenue | Rs 29.1 crore (BRL 15.7M) |
| **Detected leakage** | **Rs 84.0 lakh (2.89% of revenue)** |
| Estimated recoverable | Rs 59.7 lakh |
| SQL rules: precision / recall | 1.00 / 0.91 |
| Rules + Isolation Forest: precision / recall | 0.69 / **0.999** |
| Hidden refund-abuse orders found by ML (missed by rules) | **482 of 482** |

Leakage by type:

| Leak type | Leakage | Share |
|---|---|---|
| Billing mismatch | Rs 30.8 L | 36.7% |
| Failed payment | Rs 29.5 L | 35.1% |
| Duplicate / missed billing | Rs 8.6 L | 10.2% |
| Excess discount | Rs 7.7 L | 9.2% |
| Abnormal refund | Rs 7.4 L | 8.8% |

Billing mismatches and failed payments make up **72%** of all leakage. The full findings and recommendations are in the [one-page summary (PDF)](reports/recommendations.pdf).

---

## The problem

Revenue leakage is money a company should have received but didn't. It usually comes from small process failures spread across thousands of orders, so no single order looks alarming. Finance teams rarely see it in standard reports. This project builds a pipeline that finds it, measures it in rupees and shows where to act first.

## Approach

```
Olist CSVs ──► MySQL (8 tables, quality checks)
                 │
                 ├──► Synthetic billing / payment / discount / refund tables
                 │     with 6 injected leak types (seed 42)
                 │
                 ├──► 5 SQL detection rules ──► leakage_summary
                 │
                 └──► Python: 16 features ──► Isolation Forest ──► risk score
                                                        │
                                    evaluation (precision / recall)
                                                        │
                                               Power BI dashboard
```

1. **Data load and quality checks (SQL).** The Olist Brazilian e-commerce dataset is loaded into 8 MySQL tables. Quality checks are logged in [`data_quality_log.md`](data_quality_log.md), and an `order_revenue` view gives the expected revenue for each order.
2. **Synthetic finance data (Python).** Olist has no billing or payment-collection data, so [`src/generate_synthetic.py`](src/generate_synthetic.py) creates billing, payment, discount and refund tables and injects 6 leak types into **5,306 orders** (about 5%). Because the true answer is known, detection can be measured with real precision and recall.
3. **Rule-based detection (SQL).** Five rules in [`sql/06_leakage_rules.sql`](sql/06_leakage_rules.sql) flag billing mismatches (tolerance 1 BRL), failed payments on delivered orders, duplicate or missing invoices, discounts above 20%, and abnormal refunds. They caught **4,821 of the 4,824** rule-type leaks.
4. **Anomaly detection (Python).** The sixth leak type, `hidden_refund_abuse`, was designed to be invisible to the rules: three support agents refunding 85-100% of item value on orders that look normal one by one. [`notebooks/02_anomaly_detection.ipynb`](notebooks/02_anomaly_detection.ipynb) builds 16 order-level features and fits an Isolation Forest (200 trees, contamination 0.055). The result is combined with the rule flags into a 0-100 **risk score** (bands: High ≥ 70, Medium ≥ 40).
5. **Evaluation.** [`notebooks/03_evaluation.ipynb`](notebooks/03_evaluation.ipynb) compares rules, model and combined approach against the injected ground truth.
6. **Dashboard (Power BI).** KPIs, leakage by type, monthly trend, top sellers and categories, a table of the riskiest orders, and slicers.

## Evaluation

| Method | Precision | Recall |
|---|---|---|
| SQL rules | 1.00 | 0.91 |
| Isolation Forest only | 0.55 | 0.56 |
| **Rules + Isolation Forest** | **0.69** | **0.999** |

- Rules are precise but blind to patterns that only show up across many orders.
- The model catches what the rules miss (all 482 refund-abuse orders) but produces false alarms. Only about 1 in 6 of the 2,910 orders flagged by the model alone is a real leak.
- In practice: send rule hits straight to finance, and review model-only alerts in order of risk score.

![Confusion matrix](reports/screenshots/confusion_matrix.png)
![Refund agents and risk score](reports/screenshots/agents_and_risk.png)

## Recommendations

1. Reconcile orders against invoices every day, and hold shipment until payment is captured. Together these target 72% of leakage.
2. Enforce controls in the system itself: one invoice per order, a hard 20% discount cap, and a second approval for large refunds.
3. Track each support agent's refund ratio every week and audit outliers.
4. Run LeakFinder weekly as a review queue, and track leakage as a % of revenue with a target below 1%.

---

## Repository structure

```
LeakFinder/
├── sql/
│   ├── 01_schema.sql               # tables for Olist data
│   ├── 02_data_quality_checks.sql
│   ├── 03_order_revenue_view.sql
│   ├── 04_synthetic_tables.sql     # billing, payment, discount, refund, leak_labels
│   ├── 05_synthetic_checks.sql
│   ├── 06_leakage_rules.sql        # 5 detection rules -> leakage_summary
│   └── 07_rule_check.sql           # rules vs ground truth
├── src/
│   ├── load_data.py                # Olist CSVs -> MySQL
│   └── generate_synthetic.py       # synthetic finance data + injected leaks
├── notebooks/
│   ├── 02_anomaly_detection.ipynb  # features, Isolation Forest, risk score
│   └── 03_evaluation.ipynb         # metrics + Power BI exports
├── data/processed/                 # CSVs used by Power BI
├── dashboard/leakfinder.pbix
├── reports/
│   ├── dashboard_1.pdf
│   ├── recommendations.pdf         # one-page findings
│   └── screenshots/
├── data_quality_log.md
└── requirements.txt
```

## How to run

1. **Get the data.** Download the [Olist Brazilian E-Commerce dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) from Kaggle and put the CSVs in `data/raw/`. They are not included in this repo.
2. **Set up Python.**
   ```bash
   python -m venv venv
   venv\Scripts\activate        # Windows
   pip install -r requirements.txt
   ```
3. **Create the database.** In MySQL, create a database called `leakfinder` and run `sql/01_schema.sql`. Then load the data:
   ```bash
   python src/load_data.py
   ```
   Run `sql/02` and `sql/03` for quality checks and the revenue view.
4. **Generate the synthetic finance data.** Run `sql/04_synthetic_tables.sql`, then:
   ```bash
   python src/generate_synthetic.py
   ```
5. **Run detection.** Run `sql/06_leakage_rules.sql` and then `sql/07_rule_check.sql`. In MySQL Workbench, raise the read timeout to 600s first.
6. **Run the notebooks** in order: `02_anomaly_detection` and then `03_evaluation`. These write the CSVs in `data/processed/`.
7. **Open the dashboard:** `dashboard/leakfinder.pbix` in Power BI Desktop.

## Assumptions and limitations

- Currency: 1 BRL = Rs 18.5, fixed for the whole project.
- The finance tables and leak labels are **synthetic**. The order data is real. The results show that the method works; they are not a measurement of Olist's actual leakage.
- Rule recall is high partly because the rules and the injected leaks follow the same definitions. The refund-abuse pattern was added on purpose to test what rules cannot see.
- The Rs 59.7 lakh recoverable figure uses assumed recovery rates (60-90% by leak type) and covers the period in the dataset.

## Author

**Aditya**, final-year B.Tech Computer Science student working toward a career in data science.
GitHub: [aditya30py](https://github.com/aditya30py)