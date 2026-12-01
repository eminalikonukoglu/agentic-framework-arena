# ADR 0007: Hard acceptance gates before user-weighted ranking

## Status
Accepted

## Context
Declaring a candidate that fails its tests or exceeds its budget as the winner based on weighted scores is misleading.

## Decision
Evaluation is two-stage: (1) Hard gates (passing all acceptance tests, not exceeding the budget, not violating security). (2) Among the candidates that pass the hard gates, ranking by the user's quality/speed/cost weights (soft ranking). A candidate that fails a hard gate cannot be the winner.

## Consequences
- **Positive:** Non-working or rule-violating candidates are eliminated; a trustworthy recommendation is provided.
- **Negative:** If all candidates are eliminated, no winner can be selected (`NO_ELIGIBLE_CANDIDATES`).

---

## Türkçe

## Durum
Accepted

## Bağlam
Testleri geçemeyen veya bütçe aşan adayların ağırlıklı skorlarla kazanan ilan edilmesi yanıltıcıdır.

## Karar
Değerlendirme iki aşamalıdır: (1) Hard kapılar (tüm kabul testlerinden geçme, bütçe aşmama, güvenlik ihlali yapmama). (2) Hard kapıları geçen adaylar arasında kullanıcının kalite/hız/maliyet ağırlıklarına göre sıralama (soft ranking). Hard kapıyı geçemeyen aday kazanan olamaz.

## Sonuçlar
- **Olumlu:** Çalışmayan veya kural çiğneyen adaylar elenir; güvenilir öneri sağlanır.
- **Olumsuz:** Tüm adaylar elenirse kazanan seçilemez (`NO_ELIGIBLE_CANDIDATES`).
