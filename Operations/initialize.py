"""Non-destructive schema initialization and finance-ledger retention guard."""
import sys
from pathlib import Path
from sqlalchemy import select, text
from sqlmodel import Session
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Database"))
from cafequick_db import DEMO_MODE, DEMO_SCHEMA, MENU, MenuItem, engine, SQLModel

def initialize():
    if engine.dialect.name != "postgresql":
        raise RuntimeError("Deployment requires PostgreSQL")
    if DEMO_MODE:
        with engine.begin() as conn:
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {DEMO_SCHEMA}"))
    SQLModel.metadata.create_all(engine)
    # Preserve all finance history, including the mandatory five-year minimum.
    # Deleting older rows would break wallet balance == sum(ledger); any eventual
    # archival/compaction requires a finance-approved opening-balance migration.
    with engine.begin() as conn:
        conn.execute(text("""
        CREATE OR REPLACE FUNCTION cafequick_protect_ledger() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'TRUNCATE' OR TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Finance ledger is append-only';
          END IF;
          IF NEW.wallet_id IS DISTINCT FROM OLD.wallet_id OR
             NEW.amount IS DISTINCT FROM OLD.amount OR
             NEW.kind IS DISTINCT FROM OLD.kind OR
             NEW.time IS DISTINCT FROM OLD.time OR
             NEW.reference IS DISTINCT FROM OLD.reference THEN
            RAISE EXCEPTION 'Finance ledger fields are immutable';
          END IF;
          RETURN NEW;
        END $$;
        """))
        conn.execute(text("DROP TRIGGER IF EXISTS cq_protect_ledger_rows ON wallettransaction"))
        conn.execute(text("""
          CREATE TRIGGER cq_protect_ledger_rows BEFORE UPDATE OR DELETE
          ON wallettransaction FOR EACH ROW EXECUTE FUNCTION cafequick_protect_ledger()
        """))
        conn.execute(text("DROP TRIGGER IF EXISTS cq_protect_ledger_truncate ON wallettransaction"))
        conn.execute(text("""
          CREATE TRIGGER cq_protect_ledger_truncate BEFORE TRUNCATE ON wallettransaction
          FOR EACH STATEMENT EXECUTE FUNCTION cafequick_protect_ledger()
        """))
    if DEMO_MODE:
        with Session(engine) as db, db.begin():
            db.execute(text("LOCK TABLE menuitem IN SHARE ROW EXCLUSIVE MODE"))
            if db.scalar(select(MenuItem.id).limit(1)) is None:
                db.add_all(MenuItem(name=name, price=price, stock=stock, tags=tags)
                           for name, price, stock, tags in MENU)

if __name__ == "__main__":
    initialize()
