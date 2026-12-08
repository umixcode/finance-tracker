INSERT INTO transactions (account_id, amount, description, merchant, transaction_time)
SELECT
    1 + (g % 2),
    round((random() * 100 + 1)::numeric, 2),
    'Generated purchase',
    (ARRAY['Safeway','Shell','Netflix','Olive Garden','Target',
           'Costco','Chipotle','Amazon','Walgreens','Starbucks'])[1 + (g % 10)],
    now() - (random() * interval '120 days')
FROM generate_series(1, 10000) AS g;

ANALYZE transactions;