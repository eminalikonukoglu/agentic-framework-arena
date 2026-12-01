# ADR 0005: Explicit requirement approval, free-form fields, and a separate security watchdog

## Status
Accepted

## Context
Pipeline production with vague or incomplete requirements leads to failure and wasted resources. Untrusted user input carries prompt injection risks.

## Decision
Task requirements are locked in as a TaskSpec with the user's explicit approval. No build can happen without approval. User text is audited by a separate security watchdog, and the locked TaskSpec is sealed with a canonical RFC 8785 hash.

## Consequences
- **Positive:** Consistent requirements; no one can go beyond the approved scope.
- **Negative:** Requires an initial approval step from the user.

---

## Türkçe

## Durum
Accepted

## Bağlam
Belirsiz veya eksik gereksinimlerle pipeline üretimi başarısızlığa ve kaynak israfına yol açar. Güvensiz kullanıcı girdileri prompt injection tehlikesi barındırır.

## Karar
Görev gereksinimleri kullanıcının açık onayı ile TaskSpec olarak kilitlenir. Onaysız inşa yapılamaz. Kullanıcı metinleri ayrı bir güvenlik watchdog'u tarafından denetlenir ve kilitlenen TaskSpec kanonik RFC 8785 hash'i ile mühürlenir.

## Sonuçlar
- **Olumlu:** Tutarlı gereksinimler; onaylanan kapsam dışına çıkılamaz.
- **Olumsuz:** Kullanıcıdan başlangıçta onay adımı gerektirir.
