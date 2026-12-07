# FinTrack: Personal Finance Tracker

CS157B (Advanced Database Systems) final project. A PostgreSQL-backed finance and budget tracker used to evaluate three advanced database techniques: B+-tree indexing, hash indexing, and streaming replication.

## Project objective

Personal finance apps accumulate more transactions over time, so common queries such as monthly spending totals get slower. A single database server is also a single point of failure. This project builds a small finance tracker on PostgreSQL and measures how much each technique helps:

| Technique | Problem it addresses | What was measured |
|---|---|---|
| B+-tree index on `transactions(transaction_time)` | Slow monthly spending range query | `EXPLAIN ANALYZE` execution time and plan |
| Hash index on `transactions(merchant)` | Slow exact-match merchant lookup | `EXPLAIN ANALYZE` execution time and plan |
| Streaming replication (primary + replica) | Single point of failure | Time to restore write access after a primary failure |

## Results summary

| Experiment | Without | With | Change |
|---|---|---|---|
| Monthly spending (B+-tree) | 8.702 ms (Seq Scan) | 0.424 ms (Bitmap Index Scan) | about 20x faster |
| Merchant lookup (hash) | 1.506 ms (Seq Scan) | 1.210 ms (Bitmap Heap Scan) | about 20% faster |
| Recovery after primary failure | 0.737 s (restart primary, first connection) | 0.143 s (promote replica, first write) | about 5x faster |

Notes: the table held about 10,000 transactions. The hash gain is small because the test merchant (Safeway) matches about 10% of the rows, so most table pages are still read. The recovery numbers are single runs on one machine and compare first write with first connection. See the project report for the full plans and discussion.

## Database design

Four tables, in 3NF/BCNF:

```
users(user_id PK, username)
account(account_id PK, user_id FK -> users.user_id)
budget(budget_id PK, user_id FK -> users.user_id, budget_balance, month, year)
transactions(transaction_id PK, account_id FK -> account.account_id,
             amount, description, merchant, transaction_time)
```

A user has many accounts and many monthly budgets. Every transaction belongs to one account. Monthly spending is computed from `transactions`, never stored.

## Software requirements

- PostgreSQL 19 (tested with the Homebrew build on macOS; recent PostgreSQL versions should also work)
- Python 3.10 or newer
- `psycopg` (version 3)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install "psycopg[binary]"
```

## Repository layout

Adjust this list if your folders differ.

```
.
├── README.md
├── db.py                  # connection settings and query helpers
├── cli.py                 # command-line program
├── queries/               # SQL files the CLI runs
│   ├── login.sql
│   ├── merchant-transactions.sql
│   ├── monthly-expenses.sql
│   ├── retrieve-budget.sql
│   └── view-all.sql
└── sql/
    ├── schema.sql
    ├── insert_data.sql
    ├── create-b-index.sql
    ├── create-hash-index.sql
    ├── no_b_tree.sql      # EXPLAIN ANALYZE for the monthly query
    └── no_hash.sql        # EXPLAIN ANALYZE for the merchant query
```

## Database setup

1. Start PostgreSQL and create the database:

```bash
createdb finance_tracker
```

2. Create the tables:

```bash
psql finance_tracker -f sql/schema.sql
```

3. Load the sample data:

```bash
psql finance_tracker -f sql/insert_data.sql
```

`insert_data.sql` truncates all four tables first (with `RESTART IDENTITY`), so run it only on a database you are happy to reset. It inserts two users (`umar`, `bilal`), one account each, one budget each, and four transactions.

4. (Optional) Load more rows for the experiments. The performance results used about 10,000 transactions. As an example, this generates 10,000 rows across the two accounts with ten merchants (one of them Safeway) over the last 120 days:

```sql
INSERT INTO transactions (account_id, amount, description, merchant, transaction_time)
SELECT
    1 + (g % 2),
    round((random() * 100 + 1)::numeric, 2),
    'Generated purchase',
    (ARRAY['Safeway','Shell','Netflix','Olive Garden','Target',
           'Costco','Chipotle','Amazon','Walgreens','Starbucks'])[1 + (g % 10)],
    now() - (random() * interval '120 days')
FROM generate_series(1, 10000) AS g;
```

## Configuration

Connection settings are in `db.py`: host `localhost`, port `5432`, database `finance_tracker`, user `umar`. The password is read from the `PGPASSWORD` environment variable:

```bash
export PGPASSWORD='your-password'
```

## How to run

```bash
source .venv/bin/activate
export PGPASSWORD='your-password'
python cli.py
```

The program:

1. Asks for a username (for example `umar`) and logs in.
2. Asks for a merchant (for example `Safeway`) and looks it up.
3. Prints the user's monthly spending, their budget, and the amount and description for that merchant.

The monthly spending total is the B+-tree range query, and the merchant lookup is the hash index query.

## Reproducing the experiments

### B+-tree index (monthly spending)

```bash
psql finance_tracker -c "DROP INDEX IF EXISTS idx_transactions_time;"
psql finance_tracker -f sql/no_b_tree.sql         # before: Seq Scan
psql finance_tracker -f sql/create-b-index.sql    # creates the index and runs ANALYZE
psql finance_tracker -f sql/no_b_tree.sql         # after: Bitmap Index Scan
```

### Hash index (merchant lookup)

```bash
psql finance_tracker -c "DROP INDEX IF EXISTS hash_index1;"
psql finance_tracker -f sql/no_hash.sql           # before: Seq Scan
psql finance_tracker -f sql/create-hash-index.sql # creates the index and runs ANALYZE
psql finance_tracker -f sql/no_hash.sql           # after: Bitmap Heap Scan
```

Compare the `Execution Time` line and the plan nodes before and after. Exact times vary by machine and data.

### Streaming replication

The setup used two servers on one machine: a primary on port 5432 and a replica on port 5433.

1. Create a replication role on the primary:

```bash
psql --port=5432 finance_tracker -c "CREATE USER repuser REPLICATION;"
```

2. Copy the primary to the replica's data directory. The `-R` flag writes `standby.signal` and the connection settings so the copy starts as a standby:

```bash
pg_basebackup -D ~/pg/replica_db -R -P -p 5432
```

3. In `~/pg/replica_db/postgresql.conf`, set `port = 5433`, then start the replica:

```bash
pg_ctl -D ~/pg/replica_db start
```

4. Check that changes reach the replica:

```bash
psql --port=5432 finance_tracker -c "INSERT INTO users (username) VALUES ('replication_test');"
psql --port=5433 finance_tracker -c "SELECT * FROM users WHERE username = 'replication_test';"
```

5. Simulate a primary failure and promote the replica:

```bash
pg_ctl -D ~/pg/replica_db promote -w
```

The recovery time was measured from the failure until the first successful write on the promoted replica. The no-replica case was measured from restarting the primary until the first successful connection.

## Team member responsibilities

Individual project. Umar was responsible for all parts: schema design, SQL implementation, indexing experiments, replication setup, the command-line program, the report and the presentation.

## Future enhancements

- Hash passwords and add real sign-in
- Connect real bank data instead of mock transactions
- Scale the experiments to 100,000+ rows with repeated runs
- Measure index sizes and replication lag
- Add concurrency tests across isolation levels
- Add views, functions and additional constraints (for example, one budget per user per month)

## Project report

The full report is in this repository: `CS157B_Project_Personal_Finance_Tracker.pdf`.
