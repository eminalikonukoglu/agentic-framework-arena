# ADR 0015: Secret encryption (AES-256-GCM, local master key)

## Status
Accepted

## Context
The user's LLM API keys must not be stored in the database as plaintext and must not leak into container logs.

## Decision
All credentials are stored encrypted with AES-256-GCM. The encryption key is derived from `ARENA_MASTER_KEY`, which is kept on the filesystem with 0600 permissions. Secrets are decrypted in memory only by the Model Gateway process; they are never sent to the job queue, the candidate code, or the worker container.

## Consequences
- **Positive:** In the event of a breach, the API keys remain secure.
- **Negative:** If the master key is lost, the stored keys cannot be decrypted and must be re-entered.

---

## Türkçe

## Durum
Accepted

## Bağlam
Kullanıcının girdiği LLM API anahtarları veritabanında düz metin (plaintext) olarak saklanmamalı ve container loglarına sızmamalıdır.

## Karar
Tüm credential'lar AES-256-GCM ile şifrelenerek saklanır. Şifreleme anahtarı dosya sisteminde 0600 izinleriyle tutulan `ARENA_MASTER_KEY` üzerinden türetilir. Secret yalnızca Model Gateway süreci tarafından bellekte çözülür; hiçbir zaman iş kuyruğuna, aday koduna veya worker container'ına gönderilmez.

## Sonuçlar
- **Olumlu:** Sızma durumunda API anahtarları güvendedir.
- **Olumsuz:** Master key kaybında kayıtlı anahtarlar çözülemez, yeniden girilmelidir.
