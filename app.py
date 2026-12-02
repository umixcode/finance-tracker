import os
from datetime import datetime

import pandas as pd
import psycopg
import streamlit as st


st.set_page_config(
    page_title="Personal Finance Tracker",
    page_icon="💰",
    layout="wide"
)


@st.cache_resource
def get_connection():
    return psycopg.connect(
        host="localhost",
        port=5432,
        dbname="finance_tracker",
        user="umar",
        password=os.getenv("PGPASSWORD", ""),
        autocommit=True
    )


try:
    conn = get_connection()
except Exception as error:
    st.error(f"Could not connect to PostgreSQL: {error}")
    st.stop()


st.title("💰 Personal Finance Tracker")

users = conn.execute("""
    SELECT user_id, username
    FROM users
    ORDER BY username;
""").fetchall()

if not users:
    st.warning("No users found in the database.")
    st.stop()

user_labels = {
    f"{username} (ID {user_id})": user_id
    for user_id, username in users
}

selected_label = st.sidebar.selectbox(
    "Select user",
    list(user_labels.keys())
)

selected_user_id = user_labels[selected_label]

st.sidebar.success(f"Connected as user ID {selected_user_id}")


# Account information
accounts = conn.execute("""
    SELECT account_id
    FROM account
    WHERE user_id = %s
    ORDER BY account_id;
""", (selected_user_id,)).fetchall()


# Budget information
budget = conn.execute("""
    SELECT budget_balance, month, year
    FROM budget
    WHERE user_id = %s
    ORDER BY year DESC
    LIMIT 1;
""", (selected_user_id,)).fetchone()


# Current-month spending
monthly_spending = conn.execute("""
    SELECT COALESCE(SUM(t.amount), 0)
    FROM transactions t
    JOIN account a
        ON t.account_id = a.account_id
    WHERE a.user_id = %s
      AND t.transaction_time >= DATE_TRUNC('month', CURRENT_DATE)
      AND t.transaction_time < DATE_TRUNC('month', CURRENT_DATE)
                                + INTERVAL '1 month';
""", (selected_user_id,)).fetchone()[0]


budget_amount = float(budget[0]) if budget else 0
remaining = budget_amount - float(monthly_spending)


col1, col2, col3 = st.columns(3)

with col1:
    st.metric("Accounts", len(accounts))

with col2:
    st.metric("Monthly Budget", f"${budget_amount:,.2f}")

with col3:
    st.metric("Spent This Month", f"${float(monthly_spending):,.2f}")


st.subheader("Budget Progress")

if budget_amount > 0:
    progress = min(float(monthly_spending) / budget_amount, 1.0)
    st.progress(progress)
    st.write(f"Remaining: **${remaining:,.2f}**")
else:
    st.info("No budget has been created for this user.")


st.subheader("Recent Transactions")

transactions = conn.execute("""
    SELECT
        t.transaction_time::date AS date,
        t.merchant,
        t.description,
        t.amount
    FROM transactions t
    JOIN account a
        ON t.account_id = a.account_id
    WHERE a.user_id = %s
    ORDER BY t.transaction_time DESC
    LIMIT 50;
""", (selected_user_id,)).fetchall()

if transactions:
    transaction_df = pd.DataFrame(
        transactions,
        columns=["Date", "Merchant", "Description", "Amount"]
    )
    st.dataframe(transaction_df, use_container_width=True)
else:
    st.info("No transactions found.")


st.subheader("Add Transaction")

account_ids = [account_id for account_id, in accounts]

if not account_ids:
    st.warning("This user does not have an account.")
else:
    with st.form("transaction_form"):
        account_id = st.selectbox("Account", account_ids)
        amount = st.number_input("Amount", min_value=0.01, step=0.01)
        merchant = st.text_input("Merchant")
        description = st.text_input("Description")
        transaction_date = st.date_input("Date")

        submitted = st.form_submit_button("Add Transaction")

        if submitted:
            transaction_time = datetime.combine(
                transaction_date,
                datetime.min.time()
            )

            conn.execute("""
                INSERT INTO transactions (
                    account_id,
                    amount,
                    description,
                    merchant,
                    transaction_time
                )
                VALUES (%s, %s, %s, %s, %s);
            """, (
                account_id,
                amount,
                description,
                merchant,
                transaction_time
            ))

            st.success("Transaction added successfully!")
            st.rerun()