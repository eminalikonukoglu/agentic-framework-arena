import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { THEME } from "../data/mockData";
import { api, STATUS_LABEL, type SystemStatus } from "../api/client";
import { useExperimentList } from "../api/useExperiment";
import { FrameworkMatrixSection } from "./FrameworkHubPage";
import { useI18n } from "../i18n";

/** Son Deneyler listesinde sayfa başına gösterilen deney sayısı. */
const EXPERIMENTS_PER_PAGE = 4;

export function DashboardPage() {
  const { t, locale } = useI18n();
  const { list, error: listError, loading: listLoading, refresh } = useExperimentList();
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [systemError, setSystemError] = useState("");
  // Son Deneyler sayfalama durumu (sayfa başına EXPERIMENTS_PER_PAGE deney).
  const [experimentsPage, setExperimentsPage] = useState(1);
  const totalPages = Math.max(1, Math.ceil(list.length / EXPERIMENTS_PER_PAGE));
  const currentPage = Math.min(experimentsPage, totalPages);
  useEffect(() => {
    // Liste kısaldığında (deney silme vb.) sayfa göstergesinin taşmasını önle.
    if (experimentsPage > totalPages) setExperimentsPage(totalPages);
  }, [experimentsPage, totalPages]);
  useEffect(() => {
    api<SystemStatus>("/v1/system/status").then(setSystem).catch((e: Error) => setSystemError(e.message));
  }, []);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      {/* E5: sayfada görsel h1 yok (başlıklar h2 ile başlar); ekran okuyucular için sr-only h1. */}
      <h1 className="sr-only">{t("Agentic Arena Genel Bakış")}</h1>
      {/* How it works */}
      <section className="arena-card arena-card-pad">
        <h2 style={{ fontSize: 15, fontWeight: 700, margin: "0 0 16px" }}>{t("Nasıl Çalışır?")}</h2>
        <div className="arena-grid-4">
          {[
            {
              phase: 1,
              color: THEME.blue,
              icon: "⊞",
              title: t("Keşif"),
              desc: t("Framework Matrisinde adayları ve yeteneklerini inceleyin."),
              path: "#framework-matrisi",
              cta: t("Matrise Git →"),
            },
            {
              phase: 2,
              color: THEME.cyan,
              icon: "✎",
              title: t("Görev Tasarımı"),
              desc: t("Görev Stüdyosu'nda ne yapılmasını istediğinizi serbest dilde yazın. Sorularla netleştirin."),
              path: "/task-pipeline",
              cta: t("Stüdyoya Git →"),
            },
            {
              phase: 3,
              color: THEME.green,
              icon: "▶",
              title: t("Analiz"),
              desc: t("Arenada framework ilerlemesini ve seçili framework’ün telemetrisini inceleyin."),
              path: "/execution-arena",
              cta: t("Arenaya Git →"),
            },
            {
              phase: 4,
              color: THEME.purple,
              icon: "◈",
              title: t("Karar"),
              desc: t("F1 skoru, token verimliliği ve hız ölçütlerine göre en iyi framework'ü seçin. Dışa aktarın."),
              path: "/comparison-lab",
              cta: t("Laboratuvara Git →"),
            },
          ].map((step) => (
            <div
              key={step.phase}
              style={{
                backgroundColor: THEME.panelAlt,
                border: `1px solid ${THEME.line}`,
                borderRadius: 10,
                padding: "18px 20px",
                display: "flex",
                flexDirection: "column",
                gap: 10,
              }}
            >
              <div
                style={{
                  width: 36,
                  height: 36,
                  borderRadius: "50%",
                  backgroundColor: `${step.color}26`,
                  border: `1.5px solid ${step.color}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  fontSize: 16,
                  color: step.color,
                }}
              >
                {step.icon}
              </div>
              <div>
                <div style={{ fontSize: 14, fontWeight: 700, color: THEME.text, marginBottom: 6 }}>
                  {step.title}
                </div>
                <p style={{ fontSize: 12.5, color: THEME.muted, margin: 0, lineHeight: 1.55 }}>
                  {step.desc}
                </p>
              </div>
              {step.path.startsWith("#") ? (
                <a
                  href={step.path}
                  style={{
                    marginTop: "auto",
                    fontSize: 12,
                    fontWeight: 600,
                    color: step.color,
                    textDecoration: "none",
                  }}
                >
                  {step.cta}
                </a>
              ) : (
                <Link
                  to={step.path}
                  style={{
                    marginTop: "auto",
                    fontSize: 12,
                    fontWeight: 600,
                    color: step.color,
                    textDecoration: "none",
                  }}
                >
                  {step.cta}
                </Link>
              )}
            </div>
          ))}
        </div>
      </section>

      {/* Framework yetenek matrisi — eski /framework-hub sekmesi buraya birleşti */}
      <section id="framework-matrisi" style={{ display: "flex", flexDirection: "column", gap: 14, scrollMarginTop: 76 }}>
        <div>
          <h2 style={{ fontSize: 15, fontWeight: 700, margin: 0 }}>{t("10 Framework Yetenek ve Profil Merkezi")}</h2>
          <p style={{ fontSize: 12.5, color: THEME.muted, margin: "4px 0 0", lineHeight: 1.5 }}>
            {t("Tüm kayıtlı framework'lerin yerel ve adaptör yeteneklerini karşılaştırın. Bir framework'e tıklayarak detaylı mimari, bağlantılar ve puanları görün.")}
          </p>
        </div>
        <FrameworkMatrixSection />
      </section>

      {/* Live system status */}
      <section className="arena-card arena-card-pad" aria-labelledby="system-status">
        <h2 id="system-status" style={{ fontSize: 15, fontWeight: 700, margin: "0 0 14px" }}>{t("Sistem Durumu")}</h2>
        {systemError ? (
          <p role="alert" style={{ color: THEME.red, margin: 0 }}>{systemError}</p>
        ) : (
          <div style={{ display: "flex", gap: 18, flexWrap: "wrap", fontSize: 12.5 }}>
            <span style={{ color: system?.fixture.integrity_verified ? THEME.green : THEME.muted }}>
              {system ? `${system.fixture.integrity_verified ? "✓" : "✗"} ${t("Benchmark verisi bütünlüğü")} (${system.fixture.benchmark_id})` : "…"}
            </span>
            <span style={{ color: THEME.muted }}>{system ? `${system.frameworks} ${t("framework işçisi")}` : ""}</span>
            <span style={{ color: system?.design_model_configured ? THEME.green : "var(--accent-amber-ink)" }}>
              {system ? (system.design_model_configured ? t("✓ AI görev tasarımı yapılandırıldı") : t("AI görev tasarımı için ARENA_DESIGN_MODEL / ARENA_DESIGN_API_KEY tanımlı değil (demo görev kullanılabilir)")) : ""}
            </span>
          </div>
        )}
        <h3 style={{ fontSize: 12, fontWeight: 700, margin: "18px 0 8px", color: THEME.muted, textTransform: "uppercase", letterSpacing: "0.07em" }}>{t("Son Deneyler")}</h3>
        {listError ? (
          <div
            role="alert"
            style={{
              // E5: sabit rgba/#b3261e yerine tema değişkenleri — açık/koyu temada da doğru kontrast.
              padding: "12px 14px",
              backgroundColor: "var(--accent-rose-soft)",
              border: "1px solid var(--accent-rose-line)",
              borderRadius: 8,
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              gap: 10,
            }}
          >
            <span style={{ flex: "1 1 240px", color: THEME.red, fontSize: 12.5, fontWeight: 600 }}>
              {t("Deney listesi alınamadı:")} {listError}
            </span>
            <button type="button" className="arena-btn" disabled={listLoading} onClick={() => void refresh()}>
              {t("Tekrar Dene")}
            </button>
          </div>
        ) : list.length === 0 ? (
          <p style={{ color: THEME.muted, margin: 0, fontSize: 12.5 }}>{t("Henüz deney yok. Görev Stüdyosu'ndan başlatın.")}</p>
        ) : (
          <>
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {list.slice((currentPage - 1) * EXPERIMENTS_PER_PAGE, currentPage * EXPERIMENTS_PER_PAGE).map((e) => (
                <div key={e.id} style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "center", fontSize: 12.5, padding: "8px 12px", background: THEME.panelAlt, borderRadius: 8, border: `1px solid ${THEME.lineSubtle}` }}>
                  <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{e.objective || e.id}</span>
                  <span className="arena-mono" style={{ color: THEME.muted }}>{new Date(e.created_at).toLocaleString(locale)}</span>
                  <span style={{ color: e.status === "completed" ? THEME.green : e.status === "failed" ? THEME.red : THEME.cyan, fontWeight: 600 }}>{t(STATUS_LABEL[e.status])} · {e.completed_count}/{e.total_count}</span>
                  <Link to="/execution-arena" state={{ experimentId: e.id }} style={{ color: THEME.cyan, textDecoration: "none", fontWeight: 600 }}>{t("Arena")}</Link>
                  <Link to="/comparison-lab" state={{ experimentId: e.id }} style={{ color: THEME.purple, textDecoration: "none", fontWeight: 600 }}>{t("Karşılaştır")}</Link>
                </div>
              ))}
            </div>
            {/* Sayfalama: her sayfada 4 deney */}
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 10, gap: 10, flexWrap: "wrap" }}>
              <span style={{ fontSize: 12, color: THEME.muted }}>{t("Toplam")} {list.length} {t("deney")}</span>
              {totalPages > 1 && (
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <button
                    type="button"
                    className="arena-btn"
                    disabled={currentPage <= 1}
                    onClick={() => setExperimentsPage(currentPage - 1)}
                    aria-label={t("Önceki sayfa")}
                    style={{ opacity: currentPage <= 1 ? 0.5 : 1 }}
                  >
                    {t("← Önceki")}
                  </button>
                  <span className="arena-mono" style={{ fontSize: 12, color: THEME.muted }} aria-live="polite">{t("Sayfa")} {currentPage} / {totalPages}</span>
                  <button
                    type="button"
                    className="arena-btn"
                    disabled={currentPage >= totalPages}
                    onClick={() => setExperimentsPage(currentPage + 1)}
                    aria-label={t("Sonraki sayfa")}
                    style={{ opacity: currentPage >= totalPages ? 0.5 : 1 }}
                  >
                    {t("Sonraki →")}
                  </button>
                </div>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
