# ADR 0009: Secret-free standalone export

## Status
Accepted

## Context
The user wants to move the winning pipeline into their own standalone project.

## Decision
The exported project directory contains no platform secrets (API keys, Arena tokens). It is packaged as a standalone codebase that runs on its own, without depending on the arena platform, including a standard `pyproject.toml` or `package.json` and a Dockerfile.

## Consequences
- **Positive:** There is no vendor lock-in; the user can deploy the code anywhere they want.
- **Negative:** Producing the export requires additional packaging templates.

---

## Türkçe

## Durum
Accepted

## Bağlam
Kullanıcı kazanan pipeline'ı kendi bağımsız projesine aktarmak ister.

## Karar
Dışa aktarılan (export) proje dizini hiçbir platform gizli bilgisini (API anahtarı, Arena token'ı) barındırmaz. Standart bir `pyproject.toml` veya `package.json` ile Dockerfile içeren, arena platformuna bağımlı olmadan tek başına çalışan bağımsız bir kod tabanı olarak paketlenir.

## Sonuçlar
- **Olumlu:** Vendor lock-in yoktur; kullanıcı kodu istediği yere deploy edebilir.
- **Olumsuz:** Export üretimi ek paketleme şablonları gerektirir.
