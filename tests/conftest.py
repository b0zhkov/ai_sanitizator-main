import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _paths  # noqa: E402,F401  registers the module folders on sys.path

# the tests never call the model; set first, so that a local .env cannot supply real keys
os.environ["CF_ACCOUNT_ID"] = "test"
os.environ["CF_AI_API_KEY"] = "test"
