"""Idempotent additive migrations for databases created before Phase 6."""

from sqlalchemy import Engine, text


def migrate_customer_sales_fields(engine: Engine) -> None:
    with engine.connect() as connection:
        # Serialize startup migrations across multiple desktop instances.
        connection.execute(text("BEGIN IMMEDIATE"))
        columns = {row[1] for row in connection.execute(text("PRAGMA table_info(customers)"))}
        if "deal_amount" not in columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN deal_amount INTEGER CHECK (deal_amount IS NULL OR deal_amount >= 0)"))
        if "closed_time" not in columns:
            connection.execute(text("ALTER TABLE customers ADD COLUMN closed_time DATETIME"))
        # Do not guess historical deal amounts or dates from estimates/creation time.
        connection.commit()
