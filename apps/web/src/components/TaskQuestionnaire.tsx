import { useEffect, useId, useRef, useState } from "react";
import { Modal } from "./UI";
import { useI18n } from "../i18n";

export type TaskQuestion = readonly [string, ...string[]];

// "Diğer" yuvasının "açık ama boş" durumunun cevaptaki temsili.
// Kural: metin yazıldıysa [metin], "Diğer" seçili/açık ama boşsa [OTHER_SENTINEL] durur;
// tüketen taraf (ör. benchmark planı kurulumu) sentinel'i süzüp atar.
export const OTHER_SENTINEL = "__diğer__";

export function TaskQuestionnaire({
  questions,
  answers,
  onAnswer,
  instruction,
  onInstruction,
  disabled = false,
  multiple = false,
  onFinished,
  finishedLabel,
  initialIndex,
  onIndexChange,
}: {
  questions: readonly TaskQuestion[];
  /** One entry per question: the selected option(s). Single-select keeps at most one. */
  answers: readonly (readonly string[])[];
  onAnswer: (index: number, selected: readonly string[]) => void;
  instruction: string;
  onInstruction: (instruction: string) => void;
  disabled?: boolean;
  /** Allow selecting several options per question (rendered as checkboxes). Boolean or per-question predicate. */
  multiple?: boolean | ((index: number) => boolean);
  /** Soru setinin sonunda gösterilecek, bir sonraki adıma geçiren buton. */
  onFinished?: () => void;
  finishedLabel?: string;
  /** Sayfa yenilendiğinde kaldığı sorudan devam etmek için başlangıç soru indeksi. */
  initialIndex?: number;
  /** Aktif soru indeksi değişince üst bileşene bildirilir (kalıcılık için). */
  onIndexChange?: (index: number) => void;
}) {
  const { t } = useI18n();
  const groupId = useId();
  const [draft, setDraft] = useState(instruction);
  // Kalıcılık: üst bileşen kaydedilen indeksi initialIndex ile geri verir; sınırların dışına taşma kelepçelenir.
  const [index, setIndex] = useState(() => Math.min(Math.max(initialIndex ?? 0, 0), Math.max(questions.length - 1, 0)));
  function goTo(next: number) {
    const clamped = Math.min(Math.max(next, 0), Math.max(questions.length - 1, 0));
    setIndex(clamped);
    onIndexChange?.(clamped);
    // Soru değişince "Diğer" taslağı ve açık durumu sıfırlanır — sorular arası taslak sızması biter.
    setOtherDraft("");
    setOtherOpen(false);
  }
  const [otherDraft, setOtherDraft] = useState("");
  const [otherOpen, setOtherOpen] = useState(false);
  const otherInputRef = useRef<HTMLInputElement | null>(null);
  // "Diğer" girdisi açıldığında odak oraya verilir (klavye ve ekran okuyucu erişilebilirliği).
  useEffect(() => {
    if (otherOpen) otherInputRef.current?.focus();
  }, [otherOpen]);
  const [instructionOpen, setInstructionOpen] = useState(false);
  // Kullanıcının bu soruda kutucuğa (checkbox) gerçekten dokunup dokunmadığı — soru indeksine göre.
  // Kural bunun üzerinden kurulur: geri dönülen/eski yanıtlı sorularda kalan seçimler,
  // otomatik geçişi kapatmamalı; yalnızca BU soruda kutucuk işaretlemek çoklu moda alır.
  const [checkboxTouched, setCheckboxTouched] = useState<ReadonlySet<number>>(() => new Set());
  const markCheckboxTouched = (questionIndex: number) =>
    setCheckboxTouched((previous) => {
      if (previous.has(questionIndex)) return previous;
      const next = new Set(previous);
      next.add(questionIndex);
      return next;
    });
  const current = questions[index];
  if (!current) return null;
  const [question, ...options] = current;
  const multi = typeof multiple === "function" ? multiple(index) : multiple;
  const selected = answers[index] ?? [];
  const isLast = index >= questions.length - 1;
  // [OTHER_SENTINEL] içeren satır da "yanıtlandı" sayılır: "boş Diğer de olur" vaadi böyle gerçek olur.
  const answeredCount = answers.filter((entry) => (entry ?? []).length > 0).length;
  const allAnswered = answeredCount === questions.length;
  // "Diğer" serbest metni: hazır şıkların VE sentinel'in dışında kalan tek giriş.
  const otherValue = selected.find((entry) => !options.includes(entry) && entry !== OTHER_SENTINEL) ?? "";
  const hasOtherSentinel = selected.includes(OTHER_SENTINEL);
  // Diğer yuvasının görünür (işaretli) durumu: sentinel, yazılmış metin ya da açık girdi.
  const otherEngaged = hasOtherSentinel || Boolean(otherValue) || otherOpen;
  // Girdi kutusu: açıkça açıldıysa ya da yuva doluysa (yenileme sonrası restore dahil) görünür.
  const showOtherInput = otherOpen || hasOtherSentinel || Boolean(otherValue);
  // Kutucuk dokunulmuşluğu yalnız state'ten değil ŞEKİLDEN de türetilir:
  // özel "Diğer" metni ya da birden fazla seçim varsa bu soruda kutucuk kullanılmıştır.
  // Böylece yenileme sonrası (state sıfırlandığında) davranış tutarlı kalır.
  const touched =
    checkboxTouched.has(index) ||
    selected.some((entry) => !options.includes(entry) && entry !== OTHER_SENTINEL) ||
    selected.length > 1;

  // "Diğer" yuvasını açar: boşsa sentinel ile temsil edilir (tek seçimde mevcut cevap silinmez),
  // doluysa (sentinel veya metin) mevcut cevaba dokunulmaz; odak girdiye verilir.
  function openOther() {
    if (disabled) return;
    markCheckboxTouched(index);
    setOtherOpen(true);
    if (hasOtherSentinel || otherValue) return;
    const optionSelections = selected.filter((entry) => options.includes(entry));
    onAnswer(index, multi ? [...optionSelections, OTHER_SENTINEL] : [OTHER_SENTINEL]);
  }

  // "Diğer" yuvasını kapatır: sentinel ve özel metin silinir, hazır şık seçimleri korunur.
  function closeOther() {
    if (disabled) return;
    onAnswer(index, selected.filter((entry) => options.includes(entry)));
    setOtherDraft("");
    setOtherOpen(false);
  }

  function setOtherValue(text: string) {
    if (disabled) return;
    const trimmed = text.trim();
    const optionSelections = selected.filter((entry) => options.includes(entry));
    if (!trimmed) {
      // Metin boşaldı: yuva sentinel'e döner — cevap boşaltılmaz, "boş Diğer" sayılır.
      onAnswer(index, multi ? [...optionSelections, OTHER_SENTINEL] : [OTHER_SENTINEL]);
    } else if (multi) {
      onAnswer(index, [...optionSelections, trimmed]);
    } else {
      onAnswer(index, [trimmed]);
    }
  }

  function toggle(option: string) {
    if (disabled) return;
    if (!multi) {
      // Clicking the selected option again clears it; clicking another replaces it.
      const next = selected[0] === option ? [] : [option];
      onAnswer(index, next);
      return;
    }
    const next = selected.includes(option) ? selected.filter((entry) => entry !== option) : [...selected, option];
    onAnswer(index, options.filter((entry) => next.includes(entry)).concat(selected.filter((entry) => !options.includes(entry))));
  }

  // Seçeneğin kendisine tıklama:
  // - Çoklu sorularda BU SORUDA kutucuk işaretlenmişse tıklama "ekle/çıkar" gibi davranır
  //   (mevcut seçimler korunur, soru değişmez — kullanıcının tikleri silinip geçilmez).
  // - Kutucuğa dokunulmadıysa yalnızca o seçenek kabul edilir ve sonraki soruya otomatik geçilir
  //   (soru eski yanıtlarla geri dönülmüş olsa bile).
  function chooseSingle(option: string) {
    if (multi && touched) {
      toggle(option);
      return;
    }
    onAnswer(index, [option]);
    // Tek seçimde artık başka bir şık geçerli: "Diğer" yuvası kapanır (bayat açık girdi/radyo durumu kalmasın).
    setOtherDraft("");
    setOtherOpen(false);
    if (!isLast) goTo(index + 1);
  }

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <fieldset className="arena-card arena-card-pad" disabled={disabled}>
        <legend>{t("Soru")} {index + 1}/{questions.length} · {t(question)}</legend>
        <div className="task-question-options">
          {options.map((option) => {
            const isSelected = selected.includes(option);
            return (
              <label
                key={option}
                className="task-option"
                data-selected={isSelected || undefined}
                onClick={(event) => {
                  if (disabled) return;
                  // Kutucuğun karesine tıklamak input'un kendi onChange'ine bırakılır (çoklu seçim modu).
                  // Kartın GERİ KALAN her yerine (metin, boşluk, kenar) tıklamak "tek seçim + sonraki soruya geç" demektir —
                  // kartın boş alanına rastgele tıklayıp kutucuğu sessizce işaretleyen label varsayılanı preventDefault ile ezilir.
                  if (event.target instanceof HTMLInputElement) return;
                  event.preventDefault();
                  chooseSingle(option);
                }}
              >
                <input
                  type={multi ? "checkbox" : "radio"}
                  name={`${groupId}-${index}`}
                  checked={isSelected}
                  disabled={disabled}
                  onChange={() => {
                    markCheckboxTouched(index);
                    if (multi) toggle(option); else chooseSingle(option);
                  }}
                />
                <span>{t(option)}</span>
                {multi && isSelected && <em>{t("seçili")}</em>}
              </label>
            );
          })}
          <label
            className="task-option task-option-other"
            data-selected={otherEngaged || undefined}
            onClick={(event) => {
              if (disabled) return;
              // Kutucuğun karesi input'un kendi onChange'ine bırakılır (çoklu modda tik ekle/çıkar).
              // Kartın geri kalanına tıklamak yuvayı açar; mevcut cevabı silmez.
              if (event.target instanceof HTMLInputElement) return;
              event.preventDefault();
              openOther();
            }}
          >
            <input
              type={multi ? "checkbox" : "radio"}
              name={`${groupId}-${index}`}
              checked={otherEngaged}
              disabled={disabled}
              onChange={(event) => {
                markCheckboxTouched(index);
                if (multi && !event.target.checked) closeOther(); else openOther();
              }}
            />
            <span>{t("Diğer (kendi cevabını yaz)")}</span>
          </label>
          {showOtherInput && (
            <input
              ref={otherInputRef}
              className="arena-input task-other-input"
              placeholder={t("Cevabını buraya yaz (boş bırakabilirsin)…")}
              aria-label={t("Diğer — kendi cevabınız")}
              maxLength={400}
              disabled={disabled}
              value={otherDraft || otherValue}
              onChange={(event) => {
                setOtherDraft(event.target.value);
                setOtherValue(event.target.value);
              }}
            />
          )}
        </div>
        <p className="task-block-help" role="status">
          {multi
            ? t("Birden fazla seçenek için kutucuğa tıkla. Bu soruda kutucuk işaretlediysen metne tıklamak şıkkı seçim listesine ekler/çıkarır; hiç kutucuk işaretlemediysen yalnızca o şık seçilir ve sonraki soruya otomatik geçilir.")
            : t("Bir seçenek seçtiğin an sonraki soruya otomatik geçilir.")}
          {" "}{t("Seçim anında kaydedilir.")}
        </p>
      </fieldset>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <button type="button" className="arena-btn" disabled={disabled || index === 0} onClick={() => goTo(index - 1)}>{t("← Önceki Soru")}</button>
        {!isLast && (
          <button type="button" className="arena-btn" disabled={disabled} onClick={() => goTo(index + 1)}>{t("Sonraki Soru →")}</button>
        )}
        {isLast && onFinished && (
          <button type="button" className="arena-btn arena-btn-primary" disabled={disabled} onClick={onFinished}>
            {finishedLabel ?? t("Devam Et →")}
          </button>
        )}
        <span role="status">{answeredCount}/{questions.length} {t("yanıtlandı")}</span>
        {allAnswered && isLast && onFinished && <span role="status" style={{ color: "var(--accent-cyan)" }}>{t("Tüm sorular yanıtlandı — devam edebilirsin.")}</span>}
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <button type="button" className="arena-btn" disabled={disabled} onClick={() => setInstructionOpen(true)}>
          ✎ {t("Ek Talimat")} {instruction ? t("(mevcut)") : t("(boş bırakılabilir)")}
        </button>
        {instruction && <span style={{ overflowWrap: "anywhere" }}>{t("Uygulanan talimat:")} {instruction}</span>}
      </div>
      {instructionOpen && (
        <Modal title={t("Ek talimat veya değişiklik isteği")} onClose={() => setInstructionOpen(false)}>
          <textarea
            className="arena-textarea"
            rows={6}
            maxLength={4000}
            disabled={disabled}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            placeholder={t("Boş bırakabilirsin. Yazarsan sorular bu talimata göre güncellenir.")}
          />
          <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
            <button
              type="button"
              className="arena-btn arena-btn-primary"
              disabled={disabled || draft.trim() === instruction}
              onClick={() => { setInstructionOpen(false); onInstruction(draft.trim()); }}
            >
              {t("Talimatla Soruları Güncelle")}
            </button>
            <button type="button" className="arena-btn" onClick={() => setInstructionOpen(false)}>{t("Vazgeç")}</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
