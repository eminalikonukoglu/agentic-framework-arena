"""Canlı sağlayıcı smoke'u (C adımı) — SADECE elle koşturulur.

    python scripts/live_provider_smoke.py

Ne yapar (tek küçük tamamlama):
- ``.env`` değerlerini süreç ortamına yükler (değerler ASLA yazdırılmaz).
- ``ARENA_PROVIDER_TRANSPORT=opencode`` + anahtar varsa gerçek OpenCode
  sunucusuna (varsayılan 127.0.0.1:4096) TEK kısa tamamlama gönderir.
- usage kaynağını dürüstçe raporlar: ``provider_reported`` (sunucunun kendisinin
  bildiği token sayımı) / ``estimated`` (tahmin) / hata durumunda dürüst mesaj.
- Ledger geçici dizine yazılır (repo ``data/``'sı temiz kalır).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]

# 1) .env yükle (gizli değerler yazdırılmaz)
for line in (ROOT / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    key, value = line.split("=", 1)
    os.environ.setdefault(key.strip(), value.strip())

# 2) Ledger geçici dizine (repo data/ temiz kalsın)
_temp_ledger = Path(tempfile.gettempdir()) / "arena_live_smoke_ledger.jsonl"
os.environ["ARENA_USAGE_LEDGER"] = str(_temp_ledger)

# 3) Paket yolları
for rel in (
    "packages/kernel/src",
    "packages/contracts/python/src",
    "packages/worker-sdk/python/src",
    "services/model_gateway/src",
):
    sys.path.insert(0, str(ROOT / rel))

from arena_gateway.runtime import ModelGateway  # noqa: E402

transport = os.environ.get("ARENA_PROVIDER_TRANSPORT", "") or "(tanımsız)"
print(f"transport: {transport}")
print("smoke: tek küçük tamamlama başlıyor (OpenCode sunucusu)...")

gateway = ModelGateway()
result = gateway.complete(
    run_id="live_smoke",
    candidate_id="smoke",
    phase="smoke",
    step="live_provider_smoke",
    payload={"task": "Tek kelime: OK"},
    max_tokens=16,
)
usage = result["usage"]
print(f"model: {result['model']}")
print(f"usage_source: {usage['usage_source']}")
print(
    f"token: {usage['prompt_tokens']} + {usage['completion_tokens']}"
    f" = {usage['total_tokens']} (reasoning: {usage['reasoning_tokens']})"
)
print(f"maliyet_tahmini_usd: {usage['cost_usd_estimate']}")
content = (result.get("content") or "").strip().replace("\n", " ")
print(f"yanıt_ilk_40: {content[:40]!r}")
