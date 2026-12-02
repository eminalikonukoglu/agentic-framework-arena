"""Sağlayıcı yokken görev-özgü soru üretimi (heuristic fallback).

Yerleşik jenerik soru seti herhangi bir göreve uyar — ama hiçbirine AİT değildir.
Bu modül, görev metninden ve kullanıcı bağlamından belirgin terimleri çıkarıp
netleştirme (scope) ve kabul kriteri (benchmark) sorularını O görevin sözlüğüyle
kurar: "«sözleşmeleri» içinde hangi örnekler ayrıca ele alınmalı?" gibi. Böylece
AI sağlayıcısı yapılandırılmamışken bile 10 soru kullanıcının projesiyle ilgili
kalır; sorular deterministik üretilir (test edilebilirlik) ve yanıtlanabilir
anlamda jenerik setin yerini tutar.

Terim çıkarımı kasıtlı olarak basittir: alıntılanmış ifadeler önceliklidir, ardından
sık geçen İngilizce/Türkçe işlev sözcüklerinden arınmış belirgin sözcükler gelir.
Amaç doğruluk değil, soruları kullanıcının sözlüğüne yerleştirmektir.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Callable

_TR_STOPWORDS = frozenset(
    """
    hakkında olarak olaraksa ağzını acele acaba aldığı altında altında da ama ancek
    anyways yaklaşık yaklaşık yaklaşık array aslında ayrıca az baş başı başında
    belirli ben benden beni benim beri beş bile bir birşey birçoğu biri birkaç
    biz bizden bize bizi bizim bazı böyle böylece bu bukadar bundan bununla buna
    bunlar bunlara bunları bunların bunun burada böylelikle çünkü çok çoğu çocuk
    de dahi daha dahi daha doğrusu değişik demiş diğer diye diğer doksan dokuz
    eden ederek ederek edilecek ediliyor edilmesi ediyou ederek elli enamel en
    etmesi etti ettiği ettiğini etmek etmesi etmez eylemin fakat fazla felaket
    gazete gene gibi gibi göreceğiz hareket halinde halen hazır hayır hep hepsi
    hiç hiçbir ile ilgili inde inda ise ister istersen iziniz itibaren iyi sonra
    kaçı karın kendi kendine kendini kez ki kim kimden kime kimi kırk madem mi
    mı mu münasep monro nasıl nazaran neden nedenle nerde nerede nereye niçin
    nothing nothing on ona ondan onlar onlara onlardan onları onların onun oysa
    oysaki oldukça o pek per per rikki room sahibi sek sen senden seni senin
    seniz siz sizde sizden size sizi sizin şey şeyden şeyi şeyler şeylere şu
    şuna şunları şunun şurada şunlarla tarz aynen önce üzere üzerine yalnız
    yani yap yapar yapılan yapılması yaparak yapmayın yaptığına yaptığıını
    yerine yeter yine yola yüz tarafından karşı karşıyorsa kadar katrilyon
    sorun sorunların sorunu task görev taskının birde ancak and or the of to in
    for with that this from into on at by be is are was were an a your you their
    they them its it's it has have had not no yes all any can could should would
    will shall may might must do does did done using use used please need needs
    make makes made also very more most much many some such only own same so
    than too then once here there when where which who whom what why how
    """.split()
)

# Sorular 2-3 terim kullanır; fazlası sıkıştırılır.
_MAX_TERMS = 8

_QUOTED_RE = re.compile(r"[«“\"']([^«»“”\"']{2,48})[»”\"']")
_WORD_RE = re.compile(r"[^\W\d_]+(?:['’]?[^\W\d_]+)*", re.UNICODE)


# Soru/terim uzunluk sınırları: DesignQuestion şemasıyla (300/180) uyumlu tutulur.
_MIN_TERM_LEN = 3
_MIN_QUOTE_LEN = 2
_MIN_FLOW_NODES = 2
_MAX_QUOTE_LEN = 48
_MAX_SUBJECT_LEN = 40


def salient_terms(text: str, limit: int = _MAX_TERMS) -> list[str]:
    """Görev metninden belirgin terimleri frekans sırasına göre döndürür.

    Alıntılanmış ifadeler («...», "...") en önde gelir; ardından işlev
    sözcükleri elenmiş, 3+ harfli sözcükler frekans + ilk geçiş sırasıyla gelir.
    Dönen terimler ham biçimde kalır (kökstenme yok) — sorularda tırnak içinde
    kullanıldıkları için çekimli halleri de doğal okunur.
    """
    if not text or not text.strip():
        return []
    terms: list[str] = []
    seen: set[str] = set()

    def _push(raw: str) -> None:
        cleaned = raw.strip().strip(".,;:!?()[]{}")
        key = cleaned.casefold()
        if len(cleaned) >= _MIN_TERM_LEN and key not in seen and key not in _TR_STOPWORDS:
            seen.add(key)
            terms.append(cleaned)

    for match in _QUOTED_RE.finditer(text):
        phrase = match.group(1).strip()
        if _MIN_QUOTE_LEN <= len(phrase) <= _MAX_QUOTE_LEN:
            _push(phrase)

    counter: Counter[str] = Counter()
    order: dict[str, int] = {}
    for index, word in enumerate(_WORD_RE.findall(text)):
        key = word.casefold()
        if key in _TR_STOPWORDS or len(word) < _MIN_TERM_LEN:
            continue
        counter[word] += 1
        order.setdefault(word, index)
    ranked = sorted(counter, key=lambda w: (-counter[w], order[w]))
    for word in ranked:
        _push(word)
        if len(terms) >= limit:
            break
    return terms[:limit]


def _subject(terms: list[str]) -> str:
    """Sorularda 'görev' yerine geçen kısa özne: ilk terim (uzunsa kırpılır)."""
    if not terms:
        return "bu görev"
    subject = terms[0]
    if len(subject) > _MAX_SUBJECT_LEN:
        subject = subject[: _MAX_SUBJECT_LEN - 3].rstrip() + "…"
    return subject


# Slot sırası AI istemiyle bilinçli olarak aynıdır: goal, audience, inputs, edge
# cases, missing inputs, conflicting sources, deliverable, evidence, approval,
# trade-offs — böylece heuristic taslak ile AI taslağı birbirinin yerine geçebilir.
def scope_questions(terms: list[str]) -> list[dict[str, list[str] | str]]:
    s = _subject(terms)
    t0 = terms[0] if terms else "görev"
    t1 = terms[1] if len(terms) > 1 else "kapsam"
    return [
        {
            "question": f"«{s}» görevinde ajan öncelikle hangi ihtiyacı karşılamalı?",
            "options": [
                f"«{t0}» ile ilgili sorunları tespit etmek",
                f"«{t0}» için seçenekleri karşılaştırmak",
                "Kullanılabilir bir çıktı üretmek",
            ],
        },
        {
            "question": f"«{s}» sonucunu kim kullanacak?",
            "options": ["Operasyon ekibi", "Teknik ekip", "Karar vericiler"],
        },
        {
            "question": f"«{s}» için hangi girdiler kapsama girsin?",
            "options": [
                f"Yalnızca sağlanan «{t0}» verileri",
                "İlgili iç kaynaklar da dahil",
                "Onaylı dış kaynaklar da dahil",
            ],
        },
        {
            "question": f"«{t0}» içinde hangi örnekler ayrıca ele alınmalı?",
            "options": [
                "Eksik girdiler",
                "Çelişkili girdiler",
                "Nadir ve istisnai girdiler",
                "Hepsi",
            ],
        },
        {
            "question": f"«{s}» için girdi eksikse ne yapılmalı?",
            "options": ["Açıklama iste", "Varsayımı bildirerek devam et", "Etkilenen bölümü atla"],
        },
        {
            "question": f"«{t0}» ile «{t1}» farklı kaynaklarda çelişirse ne yapılmalı?",
            "options": [
                "Her iki kaynağı raporla",
                "En güncel kaynağı önceliklendir",
                "Kullanıcı onayı iste",
            ],
        },
        {
            "question": f"«{s}» görevinin çıktısı hangi biçimde teslim edilmeli?",
            "options": ["JSON", "Markdown raporu", "CSV tablosu"],
        },
        {
            "question": f"«{s}» bulguları nasıl gerekçelendirilmeli?",
            "options": [
                "Her bulguya kaynak ekle",
                "Yalnızca kritik bulgulara kaynak ekle",
                "Gerekçeyi özetle",
            ],
        },
        {
            "question": f"«{s}» sürecinde hangi işlemler kullanıcı onayı gerektirmeli?",
            "options": ["Harici işlem ve veri değişikliği", "Belirsiz kararlar", "Her kritik adım"],
        },
        {
            "question": f"«{s}» başarırken bir kısıtla karşılaşılırsa öncelik ne olmalı?",
            "options": ["Daha kapsamlı sonuç", "Daha kısa süre", "Daha düşük kaynak kullanımı"],
        },
    ]


# Slot sırası AI istemiyle aynıdır: dataset source, scenarios, count, reference,
# metric, threshold, hard gate, repetitions, measurements, reporting. Sayısal
# yuvalar (count/threshold/repetitions) kasıtlı olarak jenerik kalır — arayüz
# bunları ayrıştırılabilir seçeneklerle sabitler.
def benchmark_questions(terms: list[str]) -> list[dict[str, list[str] | str]]:
    s = _subject(terms)
    t0 = terms[0] if terms else "görev"
    return [
        {
            "question": f"«{s}» görevinin benchmark girdileri nereden alınmalı?",
            "options": [
                f"Sağlanan «{t0}» verisinden etiketli örnekler",
                "Anonim geçmiş örnekler",
                "Sentetik örnekler",
            ],
        },
        {
            "question": f"«{s}» testinde hangi senaryolar kapsansın?",
            "options": [
                "Normal akış",
                "Normal ve sınır durumları",
                "Normal, sınır ve hata durumları",
            ],
        },
        {"question": "Kaç test örneği kullanılsın?", "options": ["10", "30", "100"]},
        {
            "question": f"«{s}» için beklenen sonuç nasıl belirlensin?",
            "options": ["Referans cevap", "Uzman kontrol listesi", "Otomatik doğrulama kuralları"],
        },
        {
            "question": f"«{s}» için ana başarı ölçütü ne olsun?",
            "options": ["Görev başarı oranı", "F1 skoru", "Referansla tam eşleşme"],
        },
        {"question": "Ana ölçütün kabul eşiği kaç olsun?", "options": ["%80", "%90", "%95"]},
        {
            "question": f"«{s}» çıktısında hangi hata doğrudan başarısız sayılmalı?",
            "options": [
                "Geçersiz çıktı biçimi",
                "Kritik bulgunun atlanması",
                "Dayanaksız sonuç",
                "Hepsi",
            ],
        },
        {"question": "Her senaryo kaç kez tekrarlansın?", "options": ["1", "2", "3", "5", "10"]},
        {
            "question": "Hangi ek ölçümler kaydedilsin?",
            "options": ["Süre", "Token kullanımı", "Süre ve token kullanımı", "Ek ölçüm yok"],
        },
        {
            "question": f"«{s}» başarısız sonuçları nasıl raporlansın?",
            "options": ["Örnek bazında", "Hata türüne göre", "Her iki şekilde"],
        },
    ]


def heuristic_draft(
    mode: str,
    objective: str,
    context: list[str] | None = None,
    nodes: list[str] | None = None,
) -> dict[str, list]:
    """Görev metninden türetilmiş DesignDraft benzeri sözlük döndürür.

    ``mode`` ``"scope"`` ya da ``"benchmark"`` olmalı; ``nodes`` boşsa standart
    4 adımlı akış önerilir.
    """
    corpus = " ".join([objective or "", *(context or [])])
    terms = salient_terms(corpus)
    builder: Callable[[list[str]], list[dict[str, list[str] | str]]] = (
        scope_questions if mode == "scope" else benchmark_questions
    )
    questions = builder(terms)
    step_nodes = [node for node in (nodes or []) if node and node.strip()]
    if len(step_nodes) < _MIN_FLOW_NODES:
        subject = _subject(terms)
        step_nodes = [
            f"input:Görev girdisini al ({subject})",
            "agent:Görevi işle",
            "validate:Çıktıyı doğrula",
            "output:Sonucu teslim et",
        ]
    return {"nodes": step_nodes[:16], "questions": questions}
