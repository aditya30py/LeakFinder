USE leakfinder;

-- =====================================================
-- 1. Helper tables (computed once, so every rule is fast)
-- =====================================================
DROP VIEW IF EXISTS order_dim;
DROP TABLE IF EXISTS order_dim;

CREATE TABLE order_dim AS
SELECT
    r.order_id,
    r.order_status,
    r.purchase_date,
    DATE_FORMAT(r.purchase_date, '%Y-%m') AS order_month,
    r.customer_state,
    r.item_total,
    r.freight_total,
    r.item_total + r.freight_total AS expected_amount,
    s.seller_id,
    COALESCE(t.product_category_name_english, p.product_category_name, 'unknown') AS product_category
FROM order_revenue r
JOIN (
    SELECT order_id, MIN(seller_id) AS seller_id, MIN(product_id) AS product_id
    FROM order_items
    GROUP BY order_id
) s ON r.order_id = s.order_id
LEFT JOIN products p ON s.product_id = p.product_id
LEFT JOIN product_category_translation t ON p.product_category_name = t.product_category_name;

ALTER TABLE order_dim ADD PRIMARY KEY (order_id);

DROP TABLE IF EXISTS bill_summary;

CREATE TABLE bill_summary AS
SELECT order_id,
       COUNT(*)             AS n_inv,
       SUM(invoiced_amount) AS billed,
       MAX(invoiced_amount) AS max_inv
FROM billing_records
GROUP BY order_id;

ALTER TABLE bill_summary ADD PRIMARY KEY (order_id);

-- =====================================================
-- 2. Raw detections: one INSERT per rule
-- Policy: max discount 20%, billing tolerance 1 BRL
-- =====================================================
DROP TABLE IF EXISTS leak_raw;

CREATE TABLE leak_raw (
    order_id     CHAR(32) NOT NULL,
    leak_type    VARCHAR(30) NOT NULL,
    leak_amount  DECIMAL(12,2),
    INDEX idx_raw_order (order_id)
);

-- Rule 1: failed payment (shipped or delivered, but no successful payment attempt)
INSERT INTO leak_raw
SELECT d.order_id, 'failed_payment', d.expected_amount
FROM order_dim d
WHERE d.order_status IN ('delivered', 'shipped')
  AND NOT EXISTS (
      SELECT 1 FROM payment_attempts a
      WHERE a.order_id = d.order_id AND a.attempt_status = 'success');

-- Rule 2: excess or unauthorized discount
INSERT INTO leak_raw
SELECT x.order_id, 'excess_discount', x.discount_amount
FROM discount_approvals x
WHERE x.approval_status <> 'approved'
   OR (x.discount_pct > 20 AND x.approved_by <> 'manager');

-- Rule 3: abnormal refund (refund bigger than the item value)
INSERT INTO leak_raw
SELECT r.order_id, 'abnormal_refund', r.refund_amount - d.item_total
FROM refunds r
JOIN order_dim d ON r.order_id = d.order_id
WHERE r.refund_amount > d.item_total;

-- Rule 4a: billing mismatch, delivered but never invoiced
INSERT INTO leak_raw
SELECT d.order_id, 'billing_mismatch', d.expected_amount
FROM order_dim d
LEFT JOIN bill_summary b ON b.order_id = d.order_id
WHERE d.order_status = 'delivered' AND b.order_id IS NULL;

-- Rule 4b: billing mismatch, invoice does not even cover the item value
INSERT INTO leak_raw
SELECT d.order_id, 'billing_mismatch',
       d.expected_amount - COALESCE(x.discount_amount, 0) - b.billed
FROM order_dim d
JOIN bill_summary b ON b.order_id = d.order_id
LEFT JOIN discount_approvals x ON x.order_id = d.order_id
WHERE b.n_inv = 1
  AND b.billed < d.item_total - COALESCE(x.discount_amount, 0) - 1;

-- Rule 5a: duplicate charge (more than one invoice for the same order)
INSERT INTO leak_raw
SELECT d.order_id, 'duplicate_or_missed', b.max_inv * (b.n_inv - 1)
FROM order_dim d
JOIN bill_summary b ON b.order_id = d.order_id
WHERE b.n_inv > 1;

-- Rule 5b: missed charge (freight never billed)
INSERT INTO leak_raw
SELECT d.order_id, 'duplicate_or_missed', d.freight_total
FROM order_dim d
JOIN bill_summary b ON b.order_id = d.order_id
LEFT JOIN discount_approvals x ON x.order_id = d.order_id
WHERE b.n_inv = 1
  AND d.freight_total > 1
  AND ABS(b.billed - (d.item_total - COALESCE(x.discount_amount, 0))) <= 1;

-- =====================================================
-- 3. Final results table (1 BRL = 18.5 INR)
-- =====================================================
DROP TABLE IF EXISTS leakage_summary;

CREATE TABLE leakage_summary (
    order_id          CHAR(32) NOT NULL,
    leak_type         VARCHAR(30) NOT NULL,
    leak_amount_brl   DECIMAL(12,2),
    leak_amount_inr   DECIMAL(12,2),
    detected_by       VARCHAR(20),
    seller_id         CHAR(32),
    product_category  VARCHAR(100),
    order_month       CHAR(7),
    customer_state    CHAR(2),
    INDEX idx_leak_order (order_id),
    INDEX idx_leak_type (leak_type)
);

INSERT INTO leakage_summary
    (order_id, leak_type, leak_amount_brl, leak_amount_inr, detected_by,
     seller_id, product_category, order_month, customer_state)
SELECT u.order_id, u.leak_type, u.leak_amount, ROUND(u.leak_amount * 18.5, 2), 'rule',
       d.seller_id, d.product_category, d.order_month, d.customer_state
FROM leak_raw u
JOIN order_dim d ON u.order_id = d.order_id;

DROP TABLE IF EXISTS leak_raw;

-- One row per order for headline totals (avoids double counting: keep the biggest leak)
CREATE OR REPLACE VIEW leakage_by_order AS
SELECT order_id, leak_type, leak_amount_brl, leak_amount_inr,
       seller_id, product_category, order_month, customer_state
FROM (
    SELECT s.*,
           ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY leak_amount_brl DESC) AS rn
    FROM leakage_summary s
) t
WHERE rn = 1;

-- Quick look at the result
SELECT leak_type, COUNT(*) AS flagged, ROUND(SUM(leak_amount_brl), 2) AS leak_brl
FROM leakage_summary
GROUP BY leak_type;