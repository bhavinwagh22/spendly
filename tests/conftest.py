import sys
from pathlib import Path

# Make the project root importable so `import app` works from the tests dir.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    """Run every test against a fresh temp DB so the real spendly.db is never touched.

    database.db.get_db() reads the module-level DB_PATH at call time, so
    patching it here is enough — including for app.py's import-time
    init_db()/seed_db() (the client fixture reloads the app module).
    """
    import database.db as db

    db_path = tmp_path / "spendly_test.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    db.init_db()
    db.seed_db()  # ensures demo@spendly.com exists in the isolated DB
    yield db_path
