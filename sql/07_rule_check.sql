USE leakfinder;

-- How many flagged per type, and how many of those were really injected
SELECT s.leak_type,
       COUNT(*) AS flagged,
       SUM(l.order_id IS NOT NULL) AS truly_injected
FROM leakage_summary s
LEFT JOIN leak_labels l
       ON s.order_id = l.order_id AND s.leak_type = l.leak_type
GROUP BY s.leak_type;

-- How many injected leaks per type were caught
SELECT l.leak_type,
       COUNT(*) AS injected,
       SUM(s.order_id IS NOT NULL) AS caught
FROM leak_labels l
LEFT JOIN leakage_summary s
       ON s.order_id = l.order_id AND s.leak_type = l.leak_type
GROUP BY l.leak_type;