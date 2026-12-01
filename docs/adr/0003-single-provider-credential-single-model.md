# ADR 0003: Single provider credential and single model, all LLM phases

## Status
Accepted

## Context
Using different models or hidden fallbacks at different steps (code generation, execution, judging) skews the results and breaks cost/quality fairness.

## Decision
All LLM traffic is routed through a single user-defined API key and a single model. Model fallback is forbidden in code generation, candidate execution, and judge evaluation. The gateway rejects model override requests coming from outside.

## Consequences
- **Positive:** A 100% fair and reproducible benchmark; no hidden cost.
- **Negative:** If the model provider goes down, the pipeline temporarily waits.

---

## Türkçe

## Durum
Accepted

## Bağlam
Farklı adımlarda (kod üretimi, çalıştırma, hakemlik) farklı modeller veya gizli fallback'ler kullanılması sonuçları saptırır ve maliyet/kalite adaletini bozar.

## Karar
Tüm LLM trafiği kullanıcının tanımladığı tek bir API anahtarı ve tek bir model üzerinden yönlendirilir. Kod üretimi, aday çalıştırma ve hakem değerlendirmesinde model fallback'i yasaktır. Gateway dışarıdan gelen model override isteklerini reddeder.

## Sonuçlar
- **Olumlu:** %100 adil ve tekrarlanabilir benchmark; gizli maliyet yok.
- **Olumsuz:** Model sağlayıcı kesintiye uğrarsa pipeline geçici olarak bekler.
