from db import QUERIES_DIR, connect, query_file 


def login():
    username = input("username: ").strip()

    rows = query_file(QUERIES_DIR / "login.sql", (username,))

    if not rows:
        print("username not found")
        return
    
    user_id, account_id = rows[0]
    print("Logged in as ", username, f"(id: {user_id})")
    return user_id, account_id


def monthlyExpense(user_id, account_id):
    rows = query_file(QUERIES_DIR / "monthly-expenses.sql", (user_id,))
    print(rows[0][0])

def viewAll():
    rows = query_file(QUERIES_DIR / "view-all.sql")
    print(rows)

def budget():
    pass

if __name__ == "__main__":
    # login()
    user_id, account_id = login()
    monthlyExpense(user_id, account_id)
    viewAll()
    