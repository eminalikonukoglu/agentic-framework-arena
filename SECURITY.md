# Security Policy

> Türkçe sürüm bu dosyanın en altındadır. · *The Turkish version is at the bottom of this file.*

## Supported versions

The project is in its planning stage; there is no released, supported version yet. A support table will be published here after `v1.0.0`.

## Reporting a vulnerability

Please do **not** report security vulnerabilities through public GitHub issues. Instead, use GitHub's [private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability) feature (repo → **Security** → **Report a vulnerability**).

In your report, please include:

- The affected component (e.g. model gateway, tool broker, runtime sandbox).
- Reproduction steps plus expected / observed behavior.
- Potential impact (secret leakage, sandbox escape, evaluation manipulation, etc.).

## Scope

Findings in the following areas are prioritized in particular (see Technical Development Plan §16):

- Generated code escaping the sandbox or accessing the host / Docker.
- The provider API key leaking outside the gateway.
- Bypassing the gateway model lock.
- Builder or worker access to held-out evaluation data.
- Path traversal / symlink vulnerabilities in archive import.

---

## Türkçe

# Güvenlik Politikası

## Desteklenen sürümler

Proje planlama aşamasındadır; henüz yayımlanmış ve desteklenen bir sürüm yoktur. `v1.0.0` sonrasında destek tablosu burada yayımlanacaktır.

## Güvenlik açığı bildirimi

Güvenlik açıklarını **herkese açık issue olarak bildirmeyin.** Bunun yerine GitHub'ın [private vulnerability reporting](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability) özelliğini kullanın (repo → **Security** → **Report a vulnerability**).

Bildiriminizde şunları paylaşın:

- Etkilenen bileşen (ör. model gateway, tool broker, runtime sandbox).
- Yeniden üretme adımları ve beklenen / gözlenen davranış.
- Olası etki (secret sızıntısı, sandbox kaçışı, değerlendirme manipülasyonu vb.).

## Kapsam

Özellikle şu alanlardaki bulgular önceliklidir (bkz. Teknik Geliştirme Planı §16):

- Üretilen kodun sandbox dışına çıkması veya host / Docker erişimi.
- Provider API anahtarının gateway dışına sızması.
- Gateway model kilidinin atlatılması.
- Held-out değerlendirme verisine builder veya worker erişimi.
- Arşiv importunda path traversal / symlink açıkları.
