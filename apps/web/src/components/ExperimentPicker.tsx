import { Link } from "react-router-dom";
import { STATUS_LABEL, type ExperimentSummary } from "../api/client";
import { THEME } from "../data/mockData";
import { useI18n } from "../i18n";

export function ExperimentPicker({
  list,
  value,
  onChange,
  prominent = false,
}: {
  list: ExperimentSummary[];
  value: string | null;
  onChange: (id: string) => void;
  /** Karar sayfalarında seçim alanını büyütüp vurgular (daha belirgin seçim kutusu). */
  prominent?: boolean;
}) {
  const { t, locale } = useI18n();
  if (!list.length) return null;
  return (
    <label style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: prominent ? 13 : 12, fontWeight: prominent ? 700 : 400, color: prominent ? THEME.text : THEME.muted }}>
      {t("Deney")}
      <select
        className="arena-select"
        value={value ?? ""}
        onChange={(event) => onChange(event.target.value)}
        style={{
          maxWidth: prominent ? 420 : 320,
          fontSize: prominent ? 13 : undefined,
          fontWeight: 600,
          background: THEME.panelAlt,
          color: THEME.text,
          border: `1px solid ${prominent ? THEME.cyan : THEME.line}`,
          borderRadius: 6,
          padding: prominent ? "8px 12px" : "6px 8px",
          cursor: "pointer",
        }}
      >
        {list.map((item) => (
          <option key={item.id} value={item.id}>
            {new Date(item.created_at).toLocaleString(locale)} · {t(STATUS_LABEL[item.status])} · {item.objective.slice(0, 40) || item.id}
          </option>
        ))}
      </select>
    </label>
  );
}

export function NoExperiment({ loading, error }: { loading: boolean; error: string }) {
  const { t } = useI18n();
  return (
    <section className="arena-card arena-card-pad" role={error ? "alert" : "status"}>
      {loading ? (
        <p>{t("Deneyler yükleniyor…")}</p>
      ) : error ? (
        <p style={{ color: THEME.red }}>{error}</p>
      ) : (
        <>
          <h2 className="arena-card-title">{t("Henüz bir deney yok")}</h2>
          <p style={{ color: THEME.muted }}>
            {t("Önce Görev Stüdyosu’nda bir görev tanımlayıp benchmark kriterlerini onaylayın ve arenayı başlatın.")}
          </p>
          <Link to="/task-pipeline" className="arena-btn arena-btn-primary">{t("Görev Stüdyosuna Git →")}</Link>
        </>
      )}
    </section>
  );
}
