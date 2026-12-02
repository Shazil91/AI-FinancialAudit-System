
import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import make_url

from app.db.base import Base

# Load all models so Alembic can discover their tables.
import app.models  # noqa: F401
import app.models.accounting  # noqa: F401
import app.models.source_document  # noqa: F401
import app.models.extracted_document  # noqa: F401
import app.models.financial_statement  # noqa: F401


# Load environment variables from .env.
load_dotenv()

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# Tell Alembic where our SQLAlchemy models are.
target_metadata = Base.metadata


# Normalize the environment flag.
# This handles values such as "true ", " TRUE", and "True".
use_test_database = (
    os.getenv("ALEMBIC_USE_TEST_DATABASE", "").strip().lower() == "true"
)


# Select the database URL.
test_database_url = os.getenv("TEST_DATABASE_URL")
production_database_url = os.getenv("DATABASE_URL")

if use_test_database:
    if not test_database_url:
        raise ValueError(
            "TEST_DATABASE_URL is missing. "
            "Cannot run Alembic in test database mode."
        )

    if not production_database_url:
        raise ValueError(
            "DATABASE_URL is missing. "
            "Cannot verify that the test database is separate from production."
        )

    test_url = make_url(test_database_url)
    production_url = make_url(production_database_url)

    # Require different database URLs.
    if test_database_url == production_database_url:
        raise ValueError(
            "TEST_DATABASE_URL must be different from DATABASE_URL."
        )

    # Also compare the actual database endpoint identity.
    # Different query parameters alone must not make the same database
    # appear to be a separate test database.
    test_identity = (
        test_url.host,
        test_url.port,
        test_url.database,
        test_url.username,
    )

    production_identity = (
        production_url.host,
        production_url.port,
        production_url.database,
        production_url.username,
    )

    if test_identity == production_identity:
        raise ValueError(
            "TEST_DATABASE_URL points to the same database endpoint "
            "as DATABASE_URL. Refusing to run test migrations."
        )

    # Require the test database name to contain "test".
    database_name = test_url.database

    if not database_name or "test" not in database_name.lower():
        raise ValueError(
            "The test database name must contain 'test'. "
            f"Received database name: {database_name!r}"
        )

    database_url = test_database_url

else:
    # Normal mode uses the application database.
    database_url = production_database_url

    if not database_url:
        raise ValueError(
            "DATABASE_URL is missing. Check your .env file."
        )


def run_migrations_offline() -> None:
    """Run migrations without creating a database connection."""

    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations using a live database connection."""

    connectable = create_engine(
        database_url,
        poolclass=pool.NullPool,
    )

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                compare_type=True,
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
