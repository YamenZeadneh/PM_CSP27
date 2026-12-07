"""Verify finance records stay intact when the production guard is installed."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from conftest import make_user
from Operations import initialize


def test_finance_retention_protects_transaction_reference(engine, monkeypatch):
    if engine.dialect.name != "postgresql":
        pytest.skip("Finance retention trigger is installed on PostgreSQL")
    monkeypatch.setattr(initialize, "engine", engine)
    monkeypatch.setattr(initialize, "DEMO_MODE", False)
    initialize.initialize()
    make_user(engine, "finance-test@uni.edu", balance=1000)

    for statement, message in (
        ("UPDATE wallettransaction SET reference = NULL", "Finance ledger fields are immutable"),
        ("DELETE FROM wallettransaction", "Finance ledger is append-only"),
        ("TRUNCATE TABLE wallettransaction", "Finance ledger is append-only"),
    ):
        with pytest.raises(DBAPIError, match=message):
            with engine.begin() as connection:
                connection.execute(text(statement))

    with engine.connect() as connection:
        record = connection.execute(text("SELECT amount, reference FROM wallettransaction")).one()
        assert record == (1000, "test")
