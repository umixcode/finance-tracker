CREATE TABLE users(
    user_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username VARCHAR(50)
);

CREATE TABLE account(
    account_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id INTEGER REFERENCES users(user_id)
);

CREATE TABLE budget(
    budget_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id INTEGER REFERENCES users(user_id),
    budget_balance NUMERIC,
    month VARCHAR(10),
    year int
);

CREATE TABLE transactions(
    transaction_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id INTEGER REFERENCES account(account_id),
    amount NUMERIC,
    description VARCHAR(50),
    merchant VARCHAR(50),
    transaction_time TIMESTAMP
);

-- ensures one budget per month 
ALTER TABLE budget
    ADD CONSTRAINT budget_user_period_key UNIQUE (user_id, month, year);
