CREATE INDEX hash_index1
ON transactions USING HASH (merchant);

ANALYZE transactions;

SELECT * 
FROM transactions
WHERE merchant = 'Safeway';

EXPLAIN 
SELECT * 
FROM transactions
WHERE merchant = 'Safeway';