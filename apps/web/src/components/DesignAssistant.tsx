import { THEME } from "../data/mockData";
import { useI18n } from "../i18n";

/** Ajan inceleme yanıtı (/v1/task-design/assist). */
export interface AssistResult {
  verdict: "good" | "improve";
  summary: string;
  critique: string[];
  draft: { nodes: string[]; questions: { question: string; options: string[] }[] } | null;
}

/** Tasarım ve kabul kriteri aşamalarında oturan ajan paneli.
 *
 * Ajan taslağı zor bir teknik gözden geçirmeden geçirir: somut eksikleri
 * bildirir, geliştirilmiş tam taslak üretir. Uygulama her zaman kullanıcıya
 * aittir — "Öneriyi Uygula" düğmesi yalnız öneri varken ve kullanıcı
 * onaylarken devreye girer. */
export function DesignAssistantPanel(props: {
  title: string;
  description: string;
  runLabel: string;
  result: AssistResult | null;
  running: boolean;
  error: string;
  disabled?: boolean;
  onRun: () => void;
  onApply: () => void;
  onDismiss: () => void;
}) {
  const { t } = useI18n();
  const { result, running, error } = props;
  return (
    <section
      className="arena-card arena-card-pad"
      aria-label={props.title}
      style={{ borderColor: result ? (result.verdict === "good" ? THEME.green : THEME.amber) : THEME.line }}
    >
      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "center", justifyContent: "space-between" }}>
        <h2 className="arena-card-title" style={{ margin: 0 }}>🤖 {props.title}</h2>
        {result && !running && (
          <span
            style={{
              fontSize: 11.5,
              fontWeight: 700,
              padding: "3px 10px",
              borderRadius: 999,
              color: result.verdict === "good" ? THEME.green : THEME.amber,
              border: `1px solid ${result.verdict === "good" ? THEME.green : THEME.amber}`,
            }}
          >
            {result.verdict === "good" ? t("İnceleme: Tasarım sağlam") : t("İnceleme: Geliştirme önerildi")}
          </span>
        )}
      </div>
      <p style={{ color: THEME.muted, fontSize: 12.5, margin: "8px 0 0" }}>{props.description}</p>

      {!result && !running && (
        <div style={{ marginTop: 12 }}>
          <button type="button" className="arena-btn arena-btn-primary" disabled={props.disabled} onClick={props.onRun}>
            {props.runLabel}
          </button>
        </div>
      )}
      {running && (
        <p role="status" style={{ color: THEME.cyan, margin: "12px 0 0", fontSize: 12.5 }}>
          {t("Ajan görevi, akışı ve kriterleri inceliyor…")}
        </p>
      )}
      {error && !running && (
        <p role="alert" style={{ color: THEME.red, margin: "12px 0 0", fontSize: 12.5 }}>{error}</p>
      )}

      {result && !running && (
        <div style={{ marginTop: 12, display: "grid", gap: 10 }}>
          <p style={{ margin: 0, fontSize: 13, lineHeight: 1.5 }}>{result.summary}</p>
          {result.critique.length > 0 && (
            <ul style={{ margin: 0, paddingLeft: 18, display: "grid", gap: 6, fontSize: 12.5, lineHeight: 1.5 }}>
              {result.critique.map((item, index) => (
                <li key={index} style={{ color: THEME.text, overflowWrap: "anywhere" }}>{item}</li>
              ))}
            </ul>
          )}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            {result.draft && (
              <button type="button" className="arena-btn arena-btn-primary" disabled={props.disabled} onClick={props.onApply}>
                {t("Öneriyi Uygula")}
              </button>
            )}
            <button type="button" className="arena-btn" disabled={props.disabled} onClick={props.onDismiss}>
              {t("Kapat")}
            </button>
            {result.draft && (
              <span style={{ color: THEME.muted, fontSize: 12 }}>
                {t("Uyguladığınızda mevcut yanıtlar temizlenir; soruları yeniden yanıtlayın.")}
              </span>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
