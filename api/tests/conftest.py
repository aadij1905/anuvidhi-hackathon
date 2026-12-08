import os
import tempfile

# must be set before app modules import config
os.environ.setdefault("RUNTIME_DIR", tempfile.mkdtemp(prefix="anuviddhi_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{os.environ['RUNTIME_DIR']}/test.db"
os.environ["DEMO_MODE"] = "offline"
os.environ["DEMO_TODAY"] = "2026-11-25"
os.environ["ENABLE_SCHEDULER"] = "0"
os.environ["ANUVIDDHI_NO_DOTENV"] = "1"  # tests never pick up real keys or phones from .env


def login_and_reset(c, name="Gupta Hardware & Cement", password="gupta123"):
    """Log the test client in as the demo shop and reset the demo (a fresh DB is seeded first)."""
    r = c.post("/auth/login", json={"name": name, "password": password})
    if r.status_code == 401:
        c.post("/demo/reset")
        r = c.post("/auth/login", json={"name": name, "password": password})
    c.headers["Authorization"] = "Bearer " + r.json()["token"]
    return c.post("/demo/reset").json()
