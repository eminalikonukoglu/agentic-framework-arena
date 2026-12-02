"""A2/A3 kapanış testleri: aspect eşleştirmesi + sampleCount uygulaması.

Denetim kapanışı iki dürüstlük düzeltmesini kilitler:
- A2: sayı-proxy ("min(predicted, labeled)") yanlış konudaki çelişkileri de
  doğru sayıyordu; aspect modu gerçek eşleşme yapar.
- A3: acceptanceRule.sampleCount yalnız kaydedilip UYGULANMIYORDU; artık
  held-out örnek seçimini gerçekten sınırlar (üst sınırda dürüst not ile).
"""

from __future__ import annotations

from arena_api import runner

_ASPECTS = [
    {"id": "conflict-deadline", "aspect": "teslim tarihi", "keywords": ["teslim tarihi", "15 ocak"]},
    {"id": "conflict-budget", "aspect": "bütçe", "keywords": ["bütçe", "100.000"]},
]


def test_aspect_mode_penalizes_wrong_topic() -> None:
    """2 tahminden biri konu dışı: proxy F1=1.0 der, aspect modu 0.5 der.

    Bu fark kasten korunur: sayı-proxy'nin aşırı kredisi artık görünür.
    """
    output = {
        "status": "completed",
        "conflicts": [
            {"aspect": "teslim tarihi", "detail": "15 Ocak 2027 vs 28 Şubat 2027"},
            {"aspect": "hava durumu", "detail": "ilgisiz bir çelişki"},
        ],
    }
    proxy = runner.score_output(output, 2, 0.9)
    aspect = runner.score_output(output, 2, 0.9, labeled_aspects=_ASPECTS)
    assert proxy["match_mode"] == "count-proxy"
    assert proxy["conflict_f1"] == 1.0  # proxy'nin yanlış kredisi
    assert aspect["match_mode"] == "aspect"
    assert aspect["precision"] == 0.5
    assert aspect["recall"] == 0.5
    assert aspect["conflict_f1"] == 0.5
    assert aspect["aspect_match"]["missed_aspect_ids"] == ["conflict-budget"]


def test_aspect_mode_rewards_all_correct() -> None:
    output = {
        "status": "completed",
        "conflicts": [
            {"aspect": "teslim tarihi", "detail": "Tarihler çelişiyor"},
            {"aspect": "bütçe", "detail": "Bütçe tavanı farklı"},
        ],
    }
    score = runner.score_output(output, 2, 0.9, labeled_aspects=_ASPECTS)
    assert score["conflict_f1"] == 1.0
    assert score["aspect_match"]["matched_aspect_ids"] == ["conflict-deadline", "conflict-budget"]


def test_aspect_mode_requires_conflict_list() -> None:
    """Yalnız sayaç bildiren çıktı → aspect moduna geçilemez, proxy'ye düşer."""
    output = {"status": "completed", "conflicts_detected": 2}
    score = runner.score_output(output, 2, 0.9, labeled_aspects=_ASPECTS)
    assert score["match_mode"] == "count-proxy"


def test_unlabeled_still_runs_mandatory_gate() -> None:
    """Etiketsiz modda mandatoryFailure kapisi ÇALIŞMALI dir (regresyon kilidi)."""
    output = {"status": "completed", "conflicts_detected": 1, "leak": "Tutarlar çelişiyor"}
    score = runner.score_output(output, None, 0.9, {"mandatoryFailure": "Tutarlar çelişiyor"})
    assert score["label_mode"] == "unlabeled"
    assert score["mandatory_failure_hit"] is True
    assert score["eligible"] is False


def test_plan_sample_selection_caps_and_notes() -> None:
    fixture = {
        "held_out_samples": [
            {"labeled": 2, "aspects": _ASPECTS},
            {"labeled": 2, "aspects": _ASPECTS},
        ]
    }
    over = runner.plan_sample_selection(fixture, {"sampleCount": 5})
    assert over["used"] == 2 and over["available"] == 2
    assert over["requested"] == 5 and over["labels"] == [2, 2]
    assert over["note"] and "aşıyor" in over["note"]

    exact = runner.plan_sample_selection(fixture, {"sampleCount": 1})
    assert exact["labels"] == [2] and exact["note"] is None

    default = runner.plan_sample_selection(fixture, None)
    assert default["used"] == 2 and default["requested"] is None

    custom = runner.plan_sample_selection({"labeled_conflicts": None}, None)
    assert custom["labels"] == []  # unlabeled yol


def test_multi_sample_average_in_count_proxy() -> None:
    output = {"status": "completed", "conflicts": [{"aspect": "teslim tarihi", "detail": "x"}]}
    score = runner.score_output(output, 2, 0.4, extra_labels=[3])
    assert score["match_mode"] == "count-proxy"
    assert [s["labeled"] for s in score["sample_scores"]] == [2, 3]
    # vs 2: p=1.0, r=0.5 → f1=0.6667 ; vs 3: p=1.0, r=1/3 → f1=0.5 → ort. 0.5833
    assert score["conflict_f1"] == 0.5833


_EXPECTED_HELD_OUT_SAMPLES = 4  # fixture v2: eval1-4 (bilinçli sabit)
_TERMINAL = {"completed", "failed", "cancelled"}


def test_stock_fixture_held_out_samples_are_labeled_with_aspects() -> None:
    """Stok fixture (v2): held-out örneklerin TAMAMI etiketli + aspect'li.

    v2 büyütmesi: 2 → 4 örnek (eval3/eval4, aynı etiketli gerçeğin farklı
    ifadeleri). Sayı bilinçli sabitlenir — fixture değişimi bu testi de
    bilinçli güncelletir.
    """
    fixture = runner.fixture_state()
    samples = fixture["held_out_samples"]
    assert len(samples) == _EXPECTED_HELD_OUT_SAMPLES
    assert all(s["labeled"] == 2 for s in samples)
    assert all(len(s["aspects"]) == 2 for s in samples)
    assert fixture["integrity_verified"] is True
