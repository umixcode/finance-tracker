-- uses hash based indexing (created in create-index-merchant.sql)

-- create hash index
-- CREATE INDEX IF NOT EXISTS hash_index1
-- ON transactions USING HASH (merchant);

-- ANALYZE transactions;

--transaction
SELECT * 
FROM transactions
WHERE merchant = %s;



-- EXPLAIN 
-- SELECT * 
-- FROM transactions
-- WHERE merchant 