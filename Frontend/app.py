"""Super simple finance UI. Run from the project root:
    .venv/bin/python Frontend/app.py
then open http://localhost:8000
"""
import json
import os
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import psycopg

DB = dict(host="localhost", port=5432, dbname="finance_tracker",
          user="umar", password=os.getenv("PGPASSWORD", ""))


def query(sql, params=()):
    with psycopg.connect(**DB) as conn:
        return conn.execute(sql, params).fetchall()


def set_budget(user_id, amount):
    month, year = date.today().strftime("%B"), date.today().year
    with psycopg.connect(**DB) as conn:
        cur = conn.execute("""UPDATE budget SET budget_balance=%s
                              WHERE user_id=%s AND month=%s AND year=%s""",
                           (amount, user_id, month, year))
        if cur.rowcount == 0:
            conn.execute("""INSERT INTO budget (user_id, budget_balance, month, year)
                            VALUES (%s, %s, %s, %s)""", (user_id, amount, month, year))


def get_data(user_id, merchant=None):
    users = query("SELECT user_id, username FROM users ORDER BY user_id")
    if user_id is None and users:
        user_id = users[0][0]
    month, year = date.today().strftime("%B"), date.today().year

    total = query("""SELECT COALESCE(SUM(t.amount),0) FROM transactions t
                     JOIN account a USING(account_id) WHERE a.user_id=%s""", (user_id,))[0][0]
    rows = query("""SELECT budget_balance FROM budget
                    WHERE user_id=%s AND month=%s AND year=%s LIMIT 1""", (user_id, month, year))
    budget = float(rows[0][0]) if rows and rows[0][0] is not None else None  # None = no budget set
    spent = query("""SELECT COALESCE (SUM(t.amount), 0) -- Adds monthly amount or returns 0
                     FROM transactions t
                     JOIN account a ON t.account_id = a.account_id
                     WHERE a.user_id = %s
                     AND t.transaction_time >= date_trunc('month', CURRENT_TIMESTAMP)
                     AND t.transaction_time < CURRENT_TIMESTAMP""",
                  (user_id,))[0][0]
    merchants = [r[0] for r in query("""SELECT DISTINCT t.merchant FROM transactions t
                   JOIN account a USING(account_id)
                   WHERE a.user_id=%s AND t.merchant IS NOT NULL ORDER BY 1""", (user_id,))]
    txs = query("""SELECT t.description, t.merchant, t.amount, t.transaction_time
                   FROM transactions t JOIN account a USING(account_id)
                   WHERE a.user_id=%s AND (%s::text IS NULL OR t.merchant=%s)
                   ORDER BY t.transaction_time DESC""", (user_id, merchant, merchant))
    return {
        "users": [{"id": u[0], "name": u[1]} for u in users],
        "user_id": user_id, "merchants": merchants, "merchant": merchant, "month": f"{month} {year}",
        "total": float(total), "budget": budget, "spent": float(spent),
        "transactions": [{"description": r[0], "merchant": r[1], "amount": float(r[2] or 0),
                          "time": r[3].strftime("%b %d, %Y %I:%M %p")} for r in txs],
    }


PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Finance Tracker</title>
<style>
body{font-family:-apple-system,system-ui,sans-serif;max-width:720px;margin:32px auto;padding:0 16px;color:#222}
h1{font-size:22px} select{font-size:15px;padding:4px}
.cards{display:flex;gap:12px;margin:20px 0}
.card{flex:1;border:1px solid #ddd;border-radius:10px;padding:14px}
.card small{color:#777;display:block;margin-bottom:6px}.card b{font-size:22px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;padding:8px;border-bottom:1px solid #eee}
th{color:#777;font-weight:500;font-size:13px}td.r,th.r{text-align:right}
.over{color:#c0392b}
</style>
<h1>Finance Tracker <select id=user></select></h1>
<div class=cards>
 <div class=card><small>Total amount</small><b id=total></b></div>
 <div class=card><small id=blabel>Monthly budget</small><b id=budget></b></div>
 <div class=card><small>Monthly spending</small><b id=spent></b></div>
</div>
<form id=bform style="margin-bottom:20px">
 <input id=bamount type=number min=0 step=0.01 placeholder="Set monthly budget" required>
 <button>Save budget</button>
</form>
<h3>Transactions <select id=merchant></select></h3>
<table><thead><tr><th>Description</th><th>Merchant</th><th>Time</th><th class=r>Amount</th></tr></thead><tbody id=rows></tbody></table>
<script>
const $=id=>document.getElementById(id), money=n=>'$'+n.toFixed(2);
async function load(uid,m){
  const q=new URLSearchParams(); if(uid)q.set('user',uid); if(m)q.set('merchant',m);
  const d=await (await fetch('/api?'+q)).json();
  $('merchant').innerHTML='<option value="">All merchants</option>'+d.merchants.map(x=>`<option ${x==d.merchant?'selected':''}>${x}</option>`).join('');
  $('user').innerHTML=d.users.map(u=>`<option value=${u.id} ${u.id==d.user_id?'selected':''}>${u.name}</option>`).join('');
  $('total').textContent=money(d.total); $('budget').textContent=d.budget===null?'Not set':money(d.budget);
  $('blabel').textContent='Monthly budget ('+d.month+')';
  $('spent').textContent=money(d.spent); $('spent').className=(d.budget!==null&&d.spent>d.budget)?'over':'';
  $('rows').innerHTML=d.transactions.map(t=>`<tr><td>${t.description}</td><td>${t.merchant}</td><td>${t.time}</td><td class=r>${money(t.amount)}</td></tr>`).join('');
}
$('user').onchange=e=>load(e.target.value);
$('bform').onsubmit=async e=>{e.preventDefault();
  await fetch('/budget',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({user:$('user').value,amount:$('bamount').value})});
  $('bamount').value=''; load($('user').value,$('merchant').value);};
$('merchant').onchange=e=>load($('user').value,e.target.value); load();
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api":
            qs = parse_qs(url.query)
            uid = qs.get("user", [None])[0]
            merchant = qs.get("merchant", [None])[0] or None
            body, ctype = json.dumps(get_data(int(uid) if uid else None, merchant)).encode(), "application/json"
        else:
            body, ctype = PAGE.encode(), "text/html"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if urlparse(self.path).path != "/budget":
            self.send_response(404); self.end_headers(); return
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        try:
            amount = float(data["amount"])
            if amount < 0:
                raise ValueError
            set_budget(int(data["user"]), amount)
            self.send_response(200)
        except (KeyError, ValueError):
            self.send_response(400)
        self.end_headers()


if __name__ == "__main__":
    print("Open http://localhost:8000")
    HTTPServer(("localhost", 8000), Handler).serve_forever()
