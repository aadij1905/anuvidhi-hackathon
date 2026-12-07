import os
import tempfile

# must be set before app modules import config
os.environ.setdefault("RUNTIME_DIR", tempfile.mkdtemp(prefix="anuviddhi_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{os.environ['RUNTIME_DIR']}/test.db"
os.environ["DEMO_MODE"] = "offline"
os.environ["DEMO_TODAY"] = "2026-11-25"
os.environ["ENABLE_SCHEDULER"] = "0"
os.environ["ANUVIDDHI_NO_DOTENV"] = "1"  # tests never pick up real keys or phones from .env
