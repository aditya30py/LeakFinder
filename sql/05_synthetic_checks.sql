USE leakfinder;
SELECT leak_type, COUNT(*) AS orders, ROUND(SUM(injected_amount),2) AS leak_brl
FROM leak_labels GROUP BY leak_type;