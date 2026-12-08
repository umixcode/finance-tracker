CREATE INDEX IF NOT EXISTS idx_transactions_time ON transactions (transaction_time);
ANALYZE transactions;

