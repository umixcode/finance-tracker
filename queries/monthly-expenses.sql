-- B+ Tree 
SELECT COALESCE (SUM(t.amount), 0) -- Adds monthly amount or returns 0 
FROM transactions t
JOIN account a ON t.account_id = a.account_id -- Joins tables based on account_id so we cna get transactions based on accounts
WHERE a.user_id = %s
AND t.transaction_time >= date_trunc('month', CURRENT_TIMESTAMP) -- gets beginning of the current month
AND t.transaction_time < CURRENT_TIMESTAMP -- gets range of transactions from beginning of month till today

-- SHOW data_directory;
-- SHOW wal_level;
-- SHOW max_wal_senders;