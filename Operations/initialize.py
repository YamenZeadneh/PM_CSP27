"""Non-destructive schema initialization. Never calls the destructive demo seed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Database"))
from cafequick_db import engine, SQLModel

if __name__ == "__main__":
    if engine.dialect.name != "postgresql":
        raise SystemExit("Deployment requires PostgreSQL")
    SQLModel.metadata.create_all(engine)
