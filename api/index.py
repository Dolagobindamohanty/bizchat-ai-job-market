import os
import sys
from pathlib import Path

# Ensure project root is importable in Vercel serverless
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from api.main import app  # noqa: E402

# Vercel Python ASGI runtime detects `app`
