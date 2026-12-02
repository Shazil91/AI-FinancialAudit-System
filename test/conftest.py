
# test/conftest.py

import os
from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from dotenv import load_dotenv
from app.db.base import Base
from app.models.accounting import (
    Account,
    AccountingPeriod,
    Organization,
)
from app.models.source_document import SourceDocument
from app.models.extracted_document import (
    ExtractedDocument,
    DocumentChunk,
)
load_dotenv()


@pytest.fixture(scope="session")
def test_engine():
    """
    Connect to the existing Alembic-migrated test database.

    Never create or drop database tables here.
    Schema changes must be handled through test-database migrations.
    """

    test_database_url = os.getenv("TEST_DATABASE_URL")
    database_url = os.getenv("DATABASE_URL")

    if not test_database_url:
        pytest.skip(
            "Set TEST_DATABASE_URL to run PostgreSQL integration tests."
        )

    if database_url and test_database_url == database_url:
        pytest.fail(
            "TEST_DATABASE_URL must not be the same as DATABASE_URL."
        )

    try:
        database_name = make_url(test_database_url).database
    except Exception as exc:
        pytest.fail(
            f"TEST_DATABASE_URL is not a valid database URL: {exc}"
        )

    if not database_name or "test" not in database_name.lower():
        pytest.fail(
            "The TEST_DATABASE_URL database name must contain 'test'."
        )

    engine = create_engine(
        test_database_url,
        pool_pre_ping=True,
    )

    try:
        # Verify that the existing database is reachable.
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")

        yield engine

    finally:
        # Dispose connections only. Never drop database tables.
        engine.dispose()

@pytest.fixture
def session(test_engine):
    """
    Provide a database session for one test.

    Each test runs inside a transaction that is rolled back
    afterward so its data does not persist.
    """

    connection = test_engine.connect()
    transaction = connection.begin()

    db_session = Session(
        bind=connection,
        expire_on_commit=False,
    )

    try:
        yield db_session
    finally:
        db_session.close()

        if transaction.is_active:
            transaction.rollback()

        connection.close()


@pytest.fixture
def accounting_setup(session):
    """
    Create a test organization, an accounting period,
    and three accounts for ledger and trial balance tests.
    """

    # 1. Create the organization.
    organization = Organization(
        id=uuid4(),
        name="Ledger Test Company",
        functional_currency="PKR",
    )

    session.add(organization)
    session.flush()

    # 2. Create the 2026 accounting period.
    period = AccountingPeriod(
        organization_id=organization.id,
        name=f"Test Period {uuid4()}",
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
        is_closed=False,
    )

    session.add(period)
    session.flush()

    # 3. Create the Cash account.
    cash = Account(
        organization_id=organization.id,
        code="1000",
        name="Cash",
        account_type="asset",
        is_active=True,
        is_cash_equivalent=True,
    )

    # 4. Create the Sales Revenue account.
    revenue = Account(
        organization_id=organization.id,
        code="4000",
        name="Sales Revenue",
        account_type="revenue",
        is_active=True,
    )

    # 5. Create the Office Expense account.
    expense = Account(
        organization_id=organization.id,
        code="5000",
        name="Office Expense",
        account_type="expense",
        is_active=True,
    )

    session.add_all([cash, revenue, expense])
    session.flush()

    return {
        "organization": organization,
        "period": period,
        "cash": cash,
        "revenue": revenue,
        "expense": expense,
    }
