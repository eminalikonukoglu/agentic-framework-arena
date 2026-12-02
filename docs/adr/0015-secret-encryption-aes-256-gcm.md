# ADR 0015: Secret encryption (AES-256-GCM, local master key)

## Status
Superseded (2026-12-02): the only implementation (`SecretStore`) was dead code
never wired into any credential path, and it shipped a hard-coded default
master key — AES over a publicly known key is security theater, not security.
It was removed honestly instead of being activated. Credentials today are read
from environment variables only and are never persisted or logged (the
structured-logging redactor keeps them out of logs, including the optional
`ARENA_LOG_FILE` sink). A real secrets design (external key management,
per-credential storage) would require a new ADR before any implementation.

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
Superseded (2026-12-02): tek uygulaması (`SecretStore`) hiçbir credential yoluna
bağlanmamış ölü koddu ve sabit-kodlanmış varsayılan master key ile geliyordu —
herkesin bilebileceği bir anahtarla AES sahte güvenliktir; aktifleştirilmek
yerine dürüstçe silindi. Bugün credential'lar yalnız environment değişkenlerinden
okunur; kalıcı saklanma yoktur ve log redaksiyonu (isteğe bağlı `ARENA_LOG_FILE`
sink'i dahil) sızıntıyı engeller. Gerçek bir gizli yönetimi tasarımı ancak yeni
bir ADR ile gelir.

## Bağlam
Kullanıcının girdiği LLM API anahtarları veritabanında düz metin (plaintext) olarak saklanmamalı ve container loglarına sızmamalıdır.

## Karar
Tüm credential'lar AES-256-GCM ile şifrelenerek saklanır. Şifreleme anahtarı dosya sisteminde 0600 izinleriyle tutulan `ARENA_MASTER_KEY` üzerinden türetilir. Secret yalnızca Model Gateway süreci tarafından bellekte çözülür; hiçbir zaman iş kuyruğuna, aday koduna veya worker container'ına gönderilmez.

## Sonuçlar
- **Olumlu:** Sızma durumunda API anahtarları güvendedir.
- **Olumsuz:** Master key kaybında kayıtlı anahtarlar çözülemez, yeniden girilmelidir.
