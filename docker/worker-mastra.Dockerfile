# ADR-0004 prototip adımı: mastra (Node.js) worker'ı izole OCI imajında.
#
# Dürüst kapsam: bu imaj Node köprüsünü (node_bridge.mjs) konteyner içinde
# koşar. İmaj, benchmarks/bridges/mastra/package-lock.json'a KİLİTLİ gerçek
# SDK (@mastra/core) içerir; çalışma anında ağ YOK (docker run --network
# none), kök dosya sistemi salt-okunur, kullanıcı non-root (65534) ve tüm
# yetenekler çalışma ZAMANINDA düşürülür. İzolasyon bayrakları (--cap-drop,
# --network none, --read-only, tmpfs) Dockerfile'a YAZILMAZ; koşumu açan
# container_executor/test komutlarının sorumluluğudur (crewai imajındaki
# sözleşmeyle aynı).
FROM node:24-slim

WORKDIR /app

# npm ci, package-lock.json'a kilitli kurulum yapar; lock dosyası YOKSA ya
# da package.json ile senkron değilse build BİLİNÇLİ OLARAK BAŞARISIZ olur.
# "npm install" fallback'i bilinçli olarak YOKTUR: lock'suz kurulum hangi
# @mastra/core sürümünün geldiğini belirsizleştirir ve köprünün dürüst
# sürüm beyanını (sdk_versions) bozar.
# Manifest dosyaları köprü dizinine DEĞİL /app KÖKÜNE kopyalanır; çünkü
# (1) ENTRYPOINT yolu sözleşmede sabittir (node
#     benchmarks/bridges/mastra/node_bridge.mjs) ve WORKDIR /app kalmalıdır,
# (2) SBOM envanteri (npm ls --depth=0 --json) da WORKDIR /app'te koşar ve
#     /app/package.json'ı bulmak zorundadır.
COPY benchmarks/bridges/mastra/package.json /app/package.json
COPY benchmarks/bridges/mastra/package-lock.json /app/package-lock.json
# Köprü kaynakları: giriş dosyası sözleşmede sabittir (node_bridge.mjs);
# yanındaki .mjs modüller (adapter kodu) glob ile birlikte alınır. Glob,
# en azından giriş dosyasıyla eşleştiği için boş eşleşme build'i kırmaz.
# (Köprüde .mjs dışında modül türleri eklenirse bu Dockerfile'a satır
# eklenmesi gerekir — sessizce eksik bırakılmaz.)
COPY benchmarks/bridges/mastra/*.mjs /app/benchmarks/bridges/mastra/

RUN npm ci --omit=dev

ENV NODE_ENV=production
# mastra telemetrisi import/çalışma anında dış uç noktalara veri gönderme
# girişiminde bulunabilir; sandbox sözleşmesi "ağ yok" der — telemetri
# baştan kapalı olsun ki imaj hiçbir koşulda ağ istemesin.
ENV MASTRA_TELEMETRY_DISABLED=1
# node:24-slim'de non-root (65534=nobody) kullanıcının passwd HOME'u
# (/nonexistent) salt-okunur rootfs'te yazılamaz — crewai imajındaki
# Home=/tmp kararının aynısı: HOME'u konteynerin TEK yazılabilir alanı olan
# 16MB tmpfs'e (/tmp) bağlamak izolasyon sözleşmesini değiştirmez (ağ yok,
# cap yok, rootfs salt-okunur).
ENV HOME=/tmp

# ADR-0004: non-root kullanıcı (nobody). node_modules root'a kurulu; non-root
# yalnız okur/çalıştırır — çalışma anı yazma ihtiyacı yalnız /tmp'dedir.
USER 65534:65534

# Protokol: stdin'e tek JSON görev; stdout'a JSONL olaylar + sdk_run_summary.
ENTRYPOINT ["node", "benchmarks/bridges/mastra/node_bridge.mjs"]
