"""Ortak probe yardımcıları (ADR-0005 dürüstlük).

``CapabilityStatus`` enum'unda "failed" üyesi YOKTUR (o değer
``CriterionStatus``'tadır); geçmişte ``CapabilityStatus.FAILED`` erişimi
AttributeError ile patlıyordu (örtük latent hata). Kimlik/oturum eksikliği ya
da uç noktaya ulaşılamaması probe'ta dürüst "failed" etiketiyle raporlanır —
CapabilityStatus bir StrEnum olduğundan düz dize değeri aynı sözleşmesel
metinle karşılaştırılabilir ("failed" == status).
"""

from typing import Any

# ADR-0005: probe yalnız ERİŞİLEBİLİRLİK/KİMLİK okunabilirliği hakkında konuşur;
# özellik iddiaları gerçek kullanım doğrulanana dek pending kalır.
_PROBE_CAPABILITIES = ("tool_calling", "streaming", "structured_output", "usage_reporting")

_PROBE_FAILED_VALUE = "failed"


def probe_all(value: Any) -> dict[str, Any]:
    """Her bilinen yetkiye aynı dürüst durumu etiketler."""
    return {key: value for key in _PROBE_CAPABILITIES}


def probe_pending() -> dict[str, Any]:
    """Uç nokta erişilebilir ama özellikler henüz doğrulanmadı."""
    return probe_all("pending_provider_probe")


def probe_failed() -> dict[str, Any]:
    """Probe dürüstçe başarısız oldu (erişilemez uç nokta / okunamayan kimlik)."""
    return probe_all(_PROBE_FAILED_VALUE)
