"""Test ortamı: arena_mcp'yi src dizisinden import edilebilir kılar.

Repo kuralı PYTHONPATH'tir (bkz. run_system.bat / ci.yml); bu conftest yalnız
PYTHONPATH ayarlanmadan koşan yerel `pytest services/mcp_server -q` çağrıları
için güvenlik ağıdır.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path and not os.environ.get("ARENA_SKIP_CONFTEST_PATH"):
    sys.path.insert(0, str(_SRC))
