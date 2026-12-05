"""Synthetic pre-sales-migration fixture; never reads a user's database."""
import sqlite3
from services.password_service import hash_password


def create_legacy_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        with connection:
            connection.executescript("""
                CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL, role TEXT NOT NULL, created_time DATETIME NOT NULL);
                CREATE TABLE customers (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, whatsapp TEXT NOT NULL, country TEXT NOT NULL,
                    source TEXT NOT NULL, customer_type TEXT NOT NULL, product_interest TEXT NOT NULL,
                    estimated_order_amount INTEGER NOT NULL, status TEXT NOT NULL, last_contact_time DATETIME,
                    notes TEXT NOT NULL, created_time DATETIME NOT NULL, owner_id INTEGER NOT NULL REFERENCES users(id));
            """)
            connection.execute("INSERT INTO users VALUES (1, ?, ?, 'admin', '2025-01-01')",
                               ("legacy-admin", hash_password("Legacy-Test-123")))
            connection.execute("INSERT INTO customers VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, 1)",
                               ("旧版客户", "+12025550123", "US", "Facebook", "B端批发客户", "女士包",
                                12345, "成交", "兼容测试：保留原始备注", "2025-01-01"))
        return connection.execute("SELECT * FROM users").fetchall(), connection.execute("SELECT * FROM customers").fetchall()
    finally:
        connection.close()
