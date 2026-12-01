# ADR 0011: Worker transport protocol: stdio JSONL (HTTP optional)

## Status
Accepted

## Context
A fast, reliable, and bidirectional communication channel is needed between the runtime worker container and the control plane.

## Decision
The default worker communication protocol is a line-based JSONL stream over stdin/stdout (stdio JSONL). This way the container is driven directly via `docker run -i`, without port listening, network configuration, or socket complexity. In advanced scenarios, HTTP is the secondary transport.

## Consequences
- **Positive:** Simple, zero network exposure, no port conflicts.
- **Negative:** A structured logging protocol is mandatory so that plain-text logs on stdout do not mix with the JSONL messages.

---

## Türkçe

## Durum
Accepted

## Bağlam
Runtime worker container'ı ile control plane arasında hızlı, güvenilir ve çift yönlü bir iletişim kanalı lazımdır.

## Karar
Varsayılan worker iletişim protokolü stdin/stdout üzerinden satır bazlı JSONL akışıdır (stdio JSONL). Bu sayede port dinleme, ağ yapılandırması veya soket karmaşası olmadan container `docker run -i` ile doğrudan kontrol edilir. İleri senaryolarda HTTP ikincil taşıyıcıdır.

## Sonuçlar
- **Olumlu:** Basit, sıfır ağ açığı, port çakışması yok.
- **Olumsuz:** stdout üzerindeki düz metin loglarının JSONL mesajlarıyla karışmaması için yapılandırılmış log protokolü şarttır.
