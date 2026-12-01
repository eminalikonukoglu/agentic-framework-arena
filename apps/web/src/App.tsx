import { useEffect, useState } from "react";
import { Routes, Route, Link, Navigate, useLocation } from "react-router-dom";
import { THEME } from "./data/mockData";
import { useI18n } from "./i18n";
import { useTheme } from "./theme";
import { DashboardPage } from "./pages/DashboardPage";
import { TaskPipelinePage } from "./pages/TaskPipelinePage";
import { ExecutionArenaPage } from "./pages/ExecutionArenaPage";
import { ComparisonLabPage } from "./pages/ComparisonLabPage";
import { LibraryExporterPage } from "./pages/LibraryExporterPage";
import { ToastHost } from "./components/Toast";

// ---- Sidebar phase/level config ----
// Not: Renkler burada ÇÖZÜLMEZ (THEME.blue gibi) — modül yüklenirken yakalanan
// renk tema değişince bayat kalır. Bunun yerine palet anahtarı (tone) tutulur ve
// render anında THEME[tone] ile güncel paletten okunur.
type PhaseTone = "blue" | "cyan" | "green" | "purple";

const NAV_PHASES: { phase: number; label: string; tone: PhaseTone; items: { path: string; label: string; icon: string }[] }[] = [
  {
    phase: 1,
    label: "Keşif",
    tone: "blue",
    items: [
      { path: "/", label: "Genel Bakış", icon: "⌂" },
    ],
  },
  {
    phase: 2,
    label: "Görev Tasarımı",
    tone: "cyan",
    items: [
      { path: "/task-pipeline", label: "Görev ve Pipeline Stüdyosu", icon: "✎" },
    ],
  },
  {
    phase: 3,
    label: "Analiz",
    tone: "green",
    items: [
      { path: "/execution-arena", label: "Çalıştırma Arenası", icon: "▶" },
    ],
  },
  {
    phase: 4,
    label: "Karar",
    tone: "purple",
    items: [
      { path: "/comparison-lab", label: "Karşılaştırma ve Öneri", icon: "◈" },
      { path: "/library-exporter", label: "Dışa Aktarım", icon: "⤓" },
    ],
  },
];

/** F-26: Tanımsız yollar için 404 sayfası (catch-all route bunu kullanır). */
function NotFound() {
  const { t } = useI18n();
  return (
    <div className="arena-card arena-card-pad" style={{ textAlign: "center", padding: "48px 24px" }}>
      <h1 style={{ fontSize: 22, fontWeight: 700, margin: "0 0 8px" }}>404 · {t("Sayfa bulunamadı")}</h1>
      <p style={{ color: THEME.muted, margin: "0 0 18px" }}>
        {t("Aradığınız sayfa mevcut değil veya taşınmış olabilir.")}
      </p>
      <Link to="/" className="arena-btn arena-btn-primary" style={{ textDecoration: "none" }}>
        {t("Genel Bakış'a dön")}
      </Link>
    </div>
  );
}

export default function App() {
  const location = useLocation();
  const { t, lang, toggleLang } = useI18n();
  const { theme, toggleTheme } = useTheme();

  // F-11: yan çubuktaki durum noktası canlı sağlık yoklamasına bağlıdır (statik yeşil yanıltıcıydı).
  const [apiUp, setApiUp] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    const ping = async () => {
      try {
        const res = await fetch("/healthz", { signal: AbortSignal.timeout(2000) });
        if (alive) setApiUp(res.ok);
      } catch {
        if (alive) setApiUp(false);
      }
    };
    void ping();
    const timer = window.setInterval(ping, 10_000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);

  // Determine active phase
  const activePhase = NAV_PHASES.findIndex((ph) =>
    ph.items.some((it) => it.path === location.pathname)
  ) + 1;

  return (
    <div className="arena-viewport">
      <div className="arena-shell">
        {/* Sidebar */}
        <aside className="arena-sidebar">
          {/* Brand */}
          <div className="arena-brand">
            <span className="arena-brand-icon">△</span>
            <div>
              <div className="arena-brand-title">AGENTIC ARENA</div>
              <div className="arena-brand-sub">Kurumsal Benchmark · v2.4</div>
            </div>
          </div>

          {/* Nav */}
          <nav className="arena-nav" style={{ padding: "10px 10px" }}>
            {NAV_PHASES.map((ph) => (
              <div key={ph.phase} className="arena-nav-group">
                {/* Phase label */}
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 7,
                    padding: "6px 10px 6px",
                  }}
                >
                  <span
                    style={{
                      width: 16,
                      height: 16,
                      borderRadius: "50%",
                      backgroundColor: activePhase >= ph.phase ? THEME[ph.tone] : THEME.line,
                      color: activePhase >= ph.phase ? "var(--bg-shell)" : THEME.muted,
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontSize: 9,
                      fontWeight: 800,
                      flexShrink: 0,
                    }}
                  >
                    {ph.phase}
                  </span>
                  <span
                    className="arena-nav-group-label"
                    style={{
                      padding: 0,
                      color: activePhase >= ph.phase ? THEME[ph.tone] : THEME.muted,
                    }}
                  >
                    {t(ph.label)}
                  </span>
                </div>

                {/* Nav items — indented under phase */}
                <div style={{ paddingLeft: 10 }}>
                  {ph.items.map((item) => {
                    const isActive = location.pathname === item.path;
                    return (
                      <Link
                        key={item.path}
                        to={item.path}
                        className={`arena-nav-link ${isActive ? "active" : ""}`}
                        style={
                          isActive
                            ? { borderLeftColor: THEME[ph.tone], color: THEME[ph.tone] }
                            : {}
                        }
                      >
                        <span className="arena-nav-icon">{item.icon}</span>
                        <span>{t(item.label)}</span>
                      </Link>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>

          <div className="arena-sidebar-footer">
            <div style={{ display: "flex", alignItems: "center", gap: 7, marginBottom: 4 }}>
              <span style={{ width: 7, height: 7, borderRadius: "50%", backgroundColor: apiUp === true ? THEME.green : apiUp === false ? THEME.red : THEME.line }} />
              <span style={{ fontWeight: 600, color: THEME.text }}>{t("10 Framework Kayıtlı")}</span>
            </div>
            <div style={{ fontSize: 10.5, color: THEME.subtle }}>
              {t("Tek Model · Sıfır Önyargı · ADR Uyumlu")}
            </div>
          </div>
        </aside>

        {/* Main column */}
        <div className="arena-main-col">
          <header className="arena-topbar">
            <nav className="arena-phase-progress" aria-label={t("İş akışı aşamaları")}>
              {NAV_PHASES.map((phase) => (
                <Link
                  key={phase.phase}
                  to={phase.items[0]!.path}
                  className="arena-phase-step"
                  data-reached={activePhase >= phase.phase}
                  aria-current={activePhase === phase.phase ? "step" : undefined}
                  style={{ color: activePhase >= phase.phase ? THEME[phase.tone] : THEME.muted }}
                >
                  <span className="arena-phase-number">{phase.phase}</span>
                  <span>{t(phase.label)}</span>
                </Link>
              ))}
            </nav>

            <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
              {/* API sağlık göstergesi: canlı healthz yoklamasından beslenir, her sayfada üst çubukta görünür. */}
              <span
                role="status"
                title={apiUp === null ? t("denetleniyor…") : apiUp ? t("API çalışıyor") : t("API yanıt vermiyor")}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  fontSize: 11.5,
                  fontWeight: 600,
                  color: apiUp === false ? THEME.red : apiUp === true ? THEME.green : THEME.muted,
                  backgroundColor: THEME.panelAlt,
                  border: `1px solid ${THEME.line}`,
                  borderRadius: 999,
                  padding: "4px 10px",
                  whiteSpace: "nowrap",
                }}
              >
                <span
                  aria-hidden="true"
                  style={{
                    width: 7,
                    height: 7,
                    borderRadius: "50%",
                    flexShrink: 0,
                    backgroundColor: apiUp === true ? THEME.green : apiUp === false ? THEME.red : THEME.line,
                  }}
                />
                API {apiUp === null ? t("denetleniyor…") : apiUp ? t("çalışıyor") : t("yanıt vermiyor")}
              </span>

              <button
                type="button"
                className="arena-icon-btn"
                onClick={toggleLang}
                title={lang === "tr" ? "Switch to English" : "Türkçe'ye geç"}
                aria-label={lang === "tr" ? "Switch to English" : "Türkçe'ye geç"}
              >
                <span aria-hidden="true">🌐</span>
                <span className="arena-icon-btn-label">{lang === "tr" ? "EN" : "TR"}</span>
              </button>

              <button
                type="button"
                className="arena-icon-btn"
                onClick={toggleTheme}
                title={theme === "dark" ? t("Açık tema") : t("Koyu tema")}
                aria-label={theme === "dark" ? t("Açık tema") : t("Koyu tema")}
              >
                <span aria-hidden="true">{theme === "dark" ? "☀️" : "🌙"}</span>
              </button>
            </div>
          </header>

          <main className="arena-content">
            <Routes>
              <Route path="/" element={<DashboardPage />} />
              {/* Framework Matrisi Genel Bakış ile birleşti; eski bağlantılar/arşivler bozulmasın. */}
              <Route path="/framework-hub" element={<Navigate to="/" replace />} />
              <Route path="/task-pipeline" element={<TaskPipelinePage />} />
              <Route path="/execution-arena" element={<ExecutionArenaPage />} />
              <Route path="/telemetry-center" element={<Navigate to="/execution-arena" replace />} />
              {/* Geliştirme Stüdyosu kaldırıldı: doğrulama Framework Matrisine taşındı; eski yollar Genel Bakış'a düşer. */}
              <Route path="/evaluation-center" element={<Navigate to="/" replace />} />
              <Route path="/comparison-lab" element={<ComparisonLabPage />} />
              <Route path="/development-studio" element={<Navigate to="/" replace />} />
              <Route path="/library-exporter" element={<LibraryExporterPage />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </main>
        </div>
      </div>
      {/* Global popup bildirim (toast) katmanı — tüm sayfalarda ortak. */}
      <ToastHost />
    </div>
  );
}
