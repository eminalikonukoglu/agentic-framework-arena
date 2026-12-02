"""Shared test environment for apps/api/tests.

B kapanışı: SDK alt-süreç koşumları (gerçek langgraph/adk import'u ~14 s/dir)
yalnız özel integration testinde (tests/api/test_pilot_sdk_bridge.py) gerçekten
koşulur; bu paketin hızlı akış testleri referans işçi yolunu kullanır.
"""

import os

os.environ.setdefault("ARENA_STATE_FILE", "")
os.environ.setdefault("ARENA_SDK_EXECUTION", "off")
