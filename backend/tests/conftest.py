import os
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

# Local-test defaults, set before any app module is imported.
os.environ.setdefault("INTERVIA_AUTH", "off")
os.environ.setdefault("INTERVIA_STORE", "memory")
os.environ.setdefault("INTERVIA_LLM", "mock")
