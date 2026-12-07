from db import QUERIES_DIR, connect, query_file 


def login():

    

    while True:
        username = input("username: ").strip()
        rows = query_file(QUERIES_DIR / "login.sql", (username,))
        if rows:
            break
        print("Username not found!")
        
    
    user_id, account_id = rows[0]
    print("Logged in as ", username, f"(id: {user_id})")
    return user_id, account_id


# Use B+ Tree Indexing to find a range of data from beginning of the monnthy to today
def monthlyExpense(user_id, account_id): # implement B+ Tree 
    rows = query_file(QUERIES_DIR / "monthly-expenses.sql", (user_id,))
   # print("Monthly spendings: ", rows[0][0])
    return rows[0][0]

def viewAll(): # for testing purposes 
    rows = query_file(QUERIES_DIR / "view-all.sql")
    print(rows)



# Use hash-based indexing to find merchant 
def findMerchantTransactions():

    while True:
        merchant = input("What merchant? ").strip()
        rows = query_file(QUERIES_DIR / 'merchant-transactions.sql', (merchant,))
        if rows:
            break
        return("Merchant not found, try again!")

    return rows[0][2], rows[0][3]
    #print("Amount spent:", rows[0][2], "\nDescription: ",rows[0][3])

def budget(user_id):
    rows = query_file(QUERIES_DIR / 'retrieve-budget.sql', (user_id,))
    if not rows:
        return 0
    return (rows[0][2])

if __name__ == "__main__":

    user_id, account_id = login()
    spending = monthlyExpense(user_id, account_id)
    print("Monthly Spendings: ", spending)

    
    user_budget = budget(user_id)
    print("Budget: ", user_budget)

    merchant = findMerchantTransactions()
    print("Amount spent:", merchant[0], "\nDescription: ", merchant[1])
    