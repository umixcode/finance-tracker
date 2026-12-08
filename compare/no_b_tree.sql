-- This query is used for documentation purposes
EXPLAIN ANALYZE
SELECT COALESCE(SUM(t.amount), 0)
FROM transactions t
JOIN account a ON t.account_id = a.account_id
WHERE a.user_id = 1
AND t.transaction_time >= date_trunc('month', CURRENT_TIMESTAMP)
AND t.transaction_time < CURRENT_TIMESTAMP;