# ADR 0016: Modular monolith + security-boundary services

## Status
Accepted

## Context
A full microservice architecture brings excessive operational complexity for a single developer or small teams. A full monolith, on the other hand, cannot provide the security isolation required for Docker privileges and LLM secrets.

## Decision
A hybrid structure is adopted: Task Studio, Experiment Controller, Evaluation, Recommendation, and Exporter run as a modular monolith inside the same API process. However, the services that require a security boundary (Model Gateway - secret management; Runtime Manager - Docker API access; Tool Broker - protected data access) are isolated as separate processes/containers.

## Consequences
- **Positive:** A balance of simple development and deployment; minimal attack surface.
- **Negative:** Inter-process configuration and port management are required.

---

## Türkçe

## Durum
Accepted

## Bağlam
Tam bir mikroservis mimarisi tek geliştirici veya küçük ekipler için aşırı operasyonel karmaşıklık getirir. Tam bir monolit ise Docker yetkisi ve LLM secret'ları için gereken güvenlik yalıtımını sağlayamaz.

## Karar
Hibrit bir yapı benimsenir: Task Studio, Experiment Controller, Evaluation, Recommendation ve Exporter aynı API sürecinde modüler bir monolit olarak koşar. Ancak güvenlik sınırı gerektiren servisler (Model Gateway - secret yönetimi; Runtime Manager - Docker API erişimi; Tool Broker - korumalı veri erişimi) ayrı süreçler/container'lar olarak izole edilir.

## Sonuçlar
- **Olumlu:** Basit geliştirme ve dağıtım dengesi; asgari saldırı yüzeyi.
- **Olumsuz:** Süreçler arası yapılandırma ve port yönetimi gerekir.
