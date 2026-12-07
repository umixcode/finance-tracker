-- insert mock data 
BEGIN;

TRUNCATE TABLE
    transactions,
    budget,
    account,
    users
RESTART IDENTITY CASCADE;

-- Users
INSERT INTO users (username)
VALUES
    ('umar'),
    ('bilal');

-- Accounts
INSERT INTO account (user_id)
VALUES
    (1),
    (2);

-- Budgets
INSERT INTO budget (
    user_id,
    budget_balance,
    month,
    year
)
VALUES
    (1, 1000.00, 'December', 2026),
    (2, 750.00, 'December', 2026);

-- Transactions
INSERT INTO transactions (
    account_id,
    amount,
    description,
    merchant,
    transaction_time
)
VALUES
    (1, 45.50, 'Groceries', 'Safeway', '2026-12-01 10:30:00'),
    (1, 20.00, 'Gas', 'Shell', '2026-12-02 14:00:00'),
    (2, 12.99, 'Streaming subscription', 'Netflix', '2026-12-03 09:15:00'),
    (2, 60.25, 'Restaurant dinner', 'Olive Garden', '2026-12-04 19:30:00');

COMMIT;