# ADR 0010: KOVAN optional plugin, not a core dependency

## Status
Accepted

## Context
Enterprise orchestration or custom test environments (such as KOVAN) must not constrain the core system architecture.

## Decision
The KOVAN integration is positioned not as a prerequisite inside the core platform but as an external plugin adapter in the F8 phase. The core system runs independently.

## Consequences
- **Positive:** The core system stays lightweight and suitable for general use.
- **Negative:** Future integrations await the plugin interface.

---

## Türkçe

## Durum
Accepted

## Bağlam
Kurumsal orkestrasyon veya özel test ortamları (KOVAN gibi) çekirdek sistem mimarisini kısıtlamamalıdır.

## Karar
KOVAN entegrasyonu çekirdek platformun içinde bir ön koşul değil, F8 fazında harici bir plugin adaptörü olarak konumlandırılır. Çekirdek sistem bağımsız olarak çalışır.

## Sonuçlar
- **Olumlu:** Çekirdek sistem hafif ve genel kullanıma uygun kalır.
- **Olumsuz:** İleri entegrasyonlar plugin arayüzü bekler.
