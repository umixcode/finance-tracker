create hash index
CREATE INDEX IF NOT EXISTS hash_index1
ON transactions USING HASH (merchant);

ANALYZE transactions;
