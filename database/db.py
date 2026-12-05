"""SQLite engine, schema initialization, and transactional session helpers."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, URL, create_engine, event, text
from sqlalchemy.orm import Session

from database.models import Base
from database.product_models import Product  # Register additive product metadata.
from database.persona_models import PersonaAnalysis, PersonaCustomer
from database.ad_strategy_models import AdStrategyPlan
from database.ad_performance_models import AdPerformance
from database.growth_report_models import GrowthReport
from database.operations_models import OperationsPlan
from database.migrations import migrate_customer_sales_fields


def initialize_database(database_path: Path) -> Engine:
    """Create the directory and database; safe to call on subsequent starts."""
    database_path = database_path.resolve()
    database_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(URL.create("sqlite", database=str(database_path)))

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _connection_record) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    try:
        # Verify connectivity before creating any missing tables.
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        Base.metadata.create_all(engine)
        migrate_customer_sales_fields(engine)
    except Exception:
        engine.dispose()
        raise
    return engine


@contextmanager
def session_scope(engine: Engine) -> Iterator[Session]:
    """Commit on success, roll back on failure, and always close the session."""
    with Session(engine) as session:
        with session.begin():
            yield session
