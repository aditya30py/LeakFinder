USE leakfinder;

CREATE OR REPLACE VIEW order_revenue AS
SELECT
    o.order_id,
    o.order_status,
    o.order_purchase_timestamp AS purchase_date,
    c.customer_state,
    COALESCE(i.item_total, 0)    AS item_total,
    COALESCE(i.freight_total, 0) AS freight_total,
    COALESCE(p.payment_total, 0) AS payment_total
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
LEFT JOIN (
    SELECT order_id, SUM(price) AS item_total, SUM(freight_value) AS freight_total
    FROM order_items
    GROUP BY order_id
) i ON o.order_id = i.order_id
LEFT JOIN (
    SELECT order_id, SUM(payment_value) AS payment_total
    FROM order_payments
    GROUP BY order_id
) p ON o.order_id = p.order_id;