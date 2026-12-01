# ADR 0008: Public build tests / private held-out evaluation, immutable candidate

## Status
Accepted

## Context
When candidates memorize the test data (overfitting) during pipeline production, benchmark results become misleading.

## Decision
Only public test sets are shown during the development and repair loop. The final evaluation and the competition, however, are conducted with a hidden (held-out) dataset that never enters the builder's context. Once a candidate is created, it is frozen as immutable (unchangeable).

## Consequences
- **Positive:** True generalization capability and honest measurement.
- **Negative:** Separate data management is required for the held-out test data.

---

## Türkçe

## Durum
Accepted

## Bağlam
Pipeline üretiminde adayların test verisine ezber yapması (overfitting) benchmark sonuçlarını yanıltır.

## Karar
Geliştirme ve onarım döngüsünde yalnızca public test setleri gösterilir. Nihai değerlendirme ve yarışma ise asla builder bağlamına girmeyen gizli (held-out) veri seti ile yapılır. Bir aday oluşturulduktan sonra immutable (değiştirilemez) olarak dondurulur (freeze).

## Sonuçlar
- **Olumlu:** Gerçek genelleme kabiliyeti ve dürüst ölçüm.
- **Olumsuz:** Held-out test verisi için ayrı veri yönetimi gerekir.
