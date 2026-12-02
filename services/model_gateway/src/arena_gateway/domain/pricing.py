"""Katalog bazlı USD maliyet tahmini (usage.json şemasındaki ``cost`` alanı).

Dürüstlük sözleşmesi (denetim kapanışı):
- Buradaki fiyatlar KATALOG TAHMİNİDİR; sağlayıcının faturalanan fiyatını
  birebir yansıtmayabilir (indirimler, regional fiyatlar, sürüm değişiklikleri).
  Her yanıt bu nitelemeyi taşır: ``cost_source: "catalog_estimate"``.
- ``cost`` yalnızca token'ları GÜVENİLİR olan kaynaklarda hesaplanır
  (``provider_reported`` / ``derived``). ``mock`` / ``estimated`` token ile
  maliyet üretilmez — yaklaşık token × fiyat = yanlış kesinlik.
- Bilinmeyen model → None (uydurma fiyat yok). Kurulum, opsiyonel bir override
  dosyasıyla güncellenebilir: ``ARENA_MODEL_PRICES`` ortam değişkeni bir
  ``{"as_of": ..., "prices": {"model-id": {"input_per_1m": .., "output_per_1m": ..}}}``
  JSON'una işaret edebilir; varsa katalog yerine o kullanılır.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# Yerleşik katalog: kamu listelerinin yaklaşık değerleri (1M token başına USD).
# not: alanlar [input_per_1m, output_per_1m].
CATALOG_AS_OF = "2025-12-01"
_CATALOG: dict[str, tuple[float, float]] = {
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "o3": (2.00, 8.00),
    "o4-mini": (1.10, 4.40),
    "claude-sonnet-4": (3.00, 15.00),
    "claude-haiku-4": (0.80, 4.00),
    "claude-opus-4": (15.00, 75.00),
    # Claude 4-5 ailesi (uzun önek eşleşmesi kısa öneki gölgeler: örn.
    # "claude-sonnet-4-5-..." artık 4-5 fiyatına düşer, 4'ün değil).
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "claude-opus-4-5": (5.00, 25.00),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}

_EXACT_COST_SOURCES = ("provider_reported", "derived")

_OVERRIDE_LOADED = False
_OVERRIDE_PRICES: dict[str, tuple[float, float]] = {}
_OVERRIDE_AS_OF: str | None = None


def _normalize(model_id: str) -> str:
    """Provider öneklerini ('openai/gpt-4o', 'anthropic/claude-...') soyar."""
    lowered = model_id.strip().lower()
    if "/" in lowered:
        lowered = lowered.rsplit("/", 1)[-1]
    return lowered


def _match(model_id: str) -> tuple[str, tuple[float, float]] | None:
    """Uzun önek eşleşmesi (en özel ad kazanır)."""
    normalized = _normalize(model_id)
    if not normalized:
        return None
    table = _catalog_table()
    best: tuple[str, tuple[float, float]] | None = None
    for candidate, prices in table.items():
        if normalized == candidate or normalized.startswith(candidate):
            if best is None or len(candidate) > len(best[0]):
                best = (candidate, prices)
    return best


def _catalog_table() -> dict[str, tuple[float, float]]:
    """Birleşik tablo: yerleşik katalog + override (override model başına kazanır).

    Tek modeli güncellemek tüm kataloğu gizlememeli — merge davranışı daha dürüst
    ve kullanışlıdır; model düzeyinde kaynak ``price_for["source"]`` ile raporlanır.
    """
    global _OVERRIDE_LOADED, _OVERRIDE_PRICES, _OVERRIDE_AS_OF
    if not _OVERRIDE_LOADED:
        _OVERRIDE_LOADED = True
        raw = os.environ.get("ARENA_MODEL_PRICES", "").strip()
        if raw:
            try:
                data: dict[str, Any] = json.loads(Path(raw).read_text(encoding="utf-8"))
                prices = data.get("prices")
                if isinstance(prices, dict):
                    parsed: dict[str, tuple[float, float]] = {}
                    for model, entry in prices.items():
                        if isinstance(entry, dict):
                            try:
                                parsed[str(model).lower()] = (
                                    float(entry["input_per_1m"]),
                                    float(entry["output_per_1m"]),
                                )
                            except (KeyError, TypeError, ValueError):
                                continue
                    if parsed:
                        _OVERRIDE_PRICES = parsed
                        _OVERRIDE_AS_OF = str(data.get("as_of") or "override")
            except (OSError, ValueError):
                pass  # bozuk/eksik override: yerleşik katalog kullanılır
    return {**_CATALOG, **_OVERRIDE_PRICES}


def price_for(model_id: str) -> dict[str, Any] | None:
    """Model fiyat bilgisini döndürür; bilinmeyen model → None."""
    normalized = _normalize(model_id)
    if not normalized:
        return None
    table = _catalog_table()
    best: tuple[str, tuple[float, float]] | None = None
    for candidate, prices in table.items():
        if normalized == candidate or normalized.startswith(candidate):
            if best is None or len(candidate) > len(best[0]):
                best = (candidate, prices)
    if best is None:
        return None
    is_override = best[0] in _OVERRIDE_PRICES
    return {
        "model": best[0],
        "input_per_1m_usd": best[1][0],
        "output_per_1m_usd": best[1][1],
        "as_of": _OVERRIDE_AS_OF if is_override else CATALOG_AS_OF,
        "source": "override_file" if is_override else "builtin_catalog_approx",
    }


def estimate_cost_usd(model_id: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    """Katalog fiyattan USD tahmini; eşleşme yoksa None.

    Yalnız güvenilir token kaynaklarıyla çağrılmalı (bkz. modül dokümanı);
    burada ikinci bir kaynak kontrolü yapılmaz — çağıranın sorumluluğu.
    """
    matched = _match(model_id)
    if matched is None:
        return None
    inp_per_1m, out_per_1m = matched[1]
    cost = (prompt_tokens / 1_000_000.0) * inp_per_1m + (completion_tokens / 1_000_000.0) * out_per_1m
    return round(cost, 6)


def cost_allowed_for_source(usage_source: str) -> bool:
    """Bu kullanım kaynağı maliyet tahminine uygun mu?"""
    return usage_source in _EXACT_COST_SOURCES


def reset_override_cache() -> None:
    """Override dosyası önbelleğini sıfırlar (testler ve env değişimi için)."""
    global _OVERRIDE_LOADED, _OVERRIDE_PRICES, _OVERRIDE_AS_OF
    _OVERRIDE_LOADED = False
    _OVERRIDE_PRICES = {}
    _OVERRIDE_AS_OF = None
