# ADR 0002: Native pipeline single-tenant comparison policy

## Status
Accepted

## Context
If framework comparisons are made through artificial abstractions or a single common wrapper, each framework's true strength and native paradigms are lost.

## Decision
Each framework is built independently with its own natural design primitives (StateGraph, Agent, Crew/Task, Graph/Workflow, etc.). No artificial wrapper layer is written at the common denominator; the competition takes place among native codebases.

## Consequences
- **Positive:** Fair and realistic comparison; the best practices recommended by the framework vendors are exercised.
- **Negative:** Expert prompts and code-generation rules must be written separately for each framework.

---

## Türkçe

## Durum
Accepted

## Bağlam
Framework karşılaştırmaları yapay soyutlamalar veya tek bir ortak sarmalayıcı ile yapılırsa her framework'ün gerçek gücü ve native paradigmaları kaybolur.

## Karar
Her framework kendi doğal tasarım primitive'leri (StateGraph, Agent, Crew/Task, Graph/Workflow vb.) ile bağımsız olarak inşa edilir. Ortak paydada yapay bir sarmalayıcı katman yazılmaz; yarışma native kodlar arasında gerçekleşir.

## Sonuçlar
- **Olumlu:** Adil ve gerçekçi kıyaslama; framework üreticilerinin tavsiye ettiği en iyi pratikler test edilir.
- **Olumsuz:** Her framework için uzman prompt ve kod üretim kuralları ayrı yazılmalıdır.
