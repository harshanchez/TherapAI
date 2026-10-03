from __future__ import annotations

import os
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

os.environ.setdefault("THERAPAI_TEST_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
os.environ.setdefault("THERAPAI_DATA_DIR", str(Path(tempfile.gettempdir()) / "therapai-test-api"))
os.environ.setdefault("THERAPAI_CHAT_MODE", "fake")
