import os
from datetime import date
#from http.server import BaseHTTPRequestHandler, HTTPServer
#from urllib.parse import parse_qs, urlparse
from pathlib import Path
import psycopg

BASE_DIR = Path(__file__).resolve().parent
QUERIES_DIR = BASE_DIR / 'queries'

# Connect to database
DB = dict(host="localhost", port=5432, dbname="finance_tracker",
          user="umar", password=os.getenv("PGPASSWORD", ""))


def connect(sql, params=()):
    with psycopg.connect(**DB) as conn:
        return conn.execute(sql, params).fetchall()

def query_file(path, params=()):
    sql = Path(path).read_text()   # read the SQL text out of the file
    return connect(sql, params)      # run it with your existing query() helper