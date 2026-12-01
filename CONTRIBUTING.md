# Contributing to AFA

Thanks for contributing to Agentic Arena. This file summarizes the ground rules; the detailed engineering standards live in [Build Plan §1](docs/plans/build-plan.md#1-engineering-principles-and-standards).

> Türkçe sürüm bu dosyanın en altındadır. · *The Turkish version is at the bottom of this file.*

## Before you start

- For product decisions read the [Technical Development Plan](docs/plans/technical-development-plan.md); for implementation order read the [Build Plan](docs/plans/build-plan.md).
- Open an issue before starting a large change and reference the relevant phase (`phase:F*`) and epic (`epic:E*`).
- If an architectural choice changes, propose a new ADR under `docs/adr/`.

## Workflow

1. Open a short-lived branch from `main`: `<type>/<phase>-<topic>` (e.g. `feat/f1-budget-reservation`).
2. Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/); the scope is the package or service name:
   `feat(gateway): reject model override with 403`
3. A PR contains a single logical change; target ≤ ~400 diff lines.
4. Fill in the PR template: purpose, relevant TDP section, test evidence, security impact.
5. Once CI is green and there is at least one approval, the PR is squash-merged.

## Code standards (summary)

- Python: `ruff` (lint + format), `mypy --strict`, `pytest`.
- TypeScript: `strict: true`, ESLint + Prettier, Vitest, Playwright.
- Control-plane code never imports the frameworks being compared; framework code lives only under `runtimes/<id>/`.
- The domain layer stays pure: I/O, clocks and randomness are injected as ports.
- Never commit a real API key, personal data, or a user document.

## Definition of Done

- [ ] Lint, type checks and tests green.
- [ ] Public interfaces documented.
- [ ] If contracts changed, the schema version and generated code are up to date.
- [ ] Security impact assessed.
- [ ] A line added under `Unreleased` in `CHANGELOG.md`.

---

## Türkçe

# Katkı Rehberi

Agentic Arena'ya katkı verdiğiniz için teşekkürler. Bu dosya kısa kuralları özetler; ayrıntılı mühendislik standartları [İnşa Planı §1](docs/plans/tr/insa-plani.md#1-mühendislik-ilkeleri-ve-standartlar) içindedir.

## Başlamadan önce

- Ürün kararları için [Teknik Geliştirme Planı](docs/plans/tr/gelistirme-plani.md), uygulama sırası için [İnşa Planı](docs/plans/tr/insa-plani.md) okunmalıdır.
- Büyük bir değişiklikten önce bir issue açın ve ilgili faz (`phase:F*`) ile epic'i (`epic:E*`) belirtin.
- Mimari bir seçim değişiyorsa `docs/adr/` altında yeni bir ADR önerin.

## İş akışı

1. `main`'den kısa ömürlü bir dal açın: `<tür>/<faz>-<konu>` (ör. `feat/f1-budget-reservation`).
2. Commit mesajları [Conventional Commits](https://www.conventionalcommits.org/) biçimindedir; scope paket veya servis adıdır:
   `feat(gateway): reject model override with 403`
3. PR tek bir mantıksal değişiklik içerir; hedef ≤ ~400 satır diff.
4. PR şablonunu doldurun: amaç, ilgili GP bölümü, test kanıtı, güvenlik etkisi.
5. CI yeşil ve en az bir onay sonrası squash merge yapılır.

## Kod standartları (özet)

- Python: `ruff` (lint + format), `mypy --strict`, `pytest`.
- TypeScript: `strict: true`, ESLint + Prettier, Vitest, Playwright.
- Control plane kodu karşılaştırılan framework'leri import etmez; framework kodu yalnızca `runtimes/<id>/` içindedir.
- Domain katmanı saf kalır: I/O, saat ve rastgelelik port olarak enjekte edilir.
- Gerçek API anahtarı, kişisel veri veya kullanıcı belgesi commit edilmez.

## Definition of Done

- [ ] Lint, tip kontrolü ve testler yeşil.
- [ ] Public arayüzler belgelenmiş.
- [ ] Sözleşme değiştiyse schema sürümü ve üretilmiş kod güncel.
- [ ] Güvenlik etkisi değerlendirilmiş.
- [ ] `CHANGELOG.md` içinde `Unreleased` altına satır eklenmiş.
