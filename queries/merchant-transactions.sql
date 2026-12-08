-- uses hash based indexing (created in create-index-merchant.sql)




--transaction
SELECT * 
FROM transactions
WHERE merchant = %s;



-- EXPLAIN 
-- SELECT * 
-- FROM transactions
-- WHERE merchant 