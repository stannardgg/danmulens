from pathlib import Path
from app.services.danmaku.ass_exporter import export_danmaku_to_ass, export_danmaku_to_csv_bytes
from app.services.danmaku.normalizer import normalize_danmaku_text
from app.services.danmaku.pipeline import run_danmaku_pipeline


def test_l1_normalization_and_elongation():
    res = normalize_danmaku_text("　哈哈哈哈哈哈哈哈！！！\u200b", compress_elongated=True, trad_to_simp=True)
    assert res.text == "哈哈哈!"
    assert res.emotion_multiplier > 1.5

    t2s = normalize_danmaku_text("這個視頻的彈幕過濾非常厲害", trad_to_simp=True)
    assert "这个视频的弹幕过滤非常厉害" == t2s.text


def test_four_stage_danmaku_pipeline_standard():
    raw = [
        # L2 low value
        {"time_sec": 1.0, "text": "第一", "user_hash": "u1"},
        {"time_sec": 2.0, "text": "前排打卡", "user_hash": "u2"},
        # L2 ad
        {"time_sec": 3.0, "text": "加v信 abc99881 领内部课", "user_hash": "u3"},
        # L2 pure punctuation & digits
        {"time_sec": 4.0, "text": "？？？？？", "user_hash": "u4"},
        {"time_sec": 5.0, "text": "6666666", "user_hash": "u5"},
        # L3 same-user flood (5 identical messages within 5s)
        {"time_sec": 10.0, "text": "这里讲错了", "user_hash": "flood_u"},
        {"time_sec": 11.0, "text": "这里讲错了", "user_hash": "flood_u"},
        {"time_sec": 12.0, "text": "这里讲错了", "user_hash": "flood_u"},
        {"time_sec": 13.0, "text": "这里讲错了", "user_hash": "flood_u"},
        {"time_sec": 14.0, "text": "这里讲错了", "user_hash": "flood_u"},
        # L3 group repeat folding (6 distinct users within 15s)
        {"time_sec": 50.0, "text": "前方高能", "user_hash": "g1"},
        {"time_sec": 51.0, "text": "前方高能", "user_hash": "g2"},
        {"time_sec": 52.0, "text": "前方高能！", "user_hash": "g3"},
        {"time_sec": 53.5, "text": "前方高能", "user_hash": "g4"},
        {"time_sec": 55.0, "text": "前方高能", "user_hash": "g5"},
        {"time_sec": 56.0, "text": "前方高能", "user_hash": "g6"},
        # L4 gibberish
        {"time_sec": 60.0, "text": "asdfghjklzxc", "user_hash": "u_gib"},
        # High-value analytical comment
        {"time_sec": 80.0, "text": "注意看右上角室温变了，满载功耗对比存在变量偏差", "user_hash": "u_pro"},
    ]

    rules = {
        "l1_normalize": True,
        "l1_compress_elongated": True,
        "l2_block_ads": True,
        "l2_block_low_value": True,
        "l2_block_invalid_chars": True,
        "l2_block_toxic": True,
        "l2_min_length": 2,
        "l3_same_user_flood": True,
        "l3_user_window_sec": 10,
        "l3_user_max_similar": 3,
        "l3_group_fold": True,
        "l3_group_window_sec": 15,
        "l4_block_gibberish": True,
    }

    out = run_danmaku_pipeline(raw, rules)
    assert out.raw_count == len(raw)
    assert out.stats["breakdown"]["spam_ad_blocked"] == 1
    assert out.stats["breakdown"]["low_value_template_blocked"] == 2
    assert out.stats["breakdown"]["invalid_char_blocked"] == 2
    assert out.stats["breakdown"]["same_user_flood_blocked"] == 2
    assert out.stats["breakdown"]["group_repeat_folded"] >= 5
    assert out.stats["breakdown"]["info_density_blocked"] == 1

    # Verify clustered representative retained repeat_count=6
    clustered = [c for c in out.cleaned if c["text"] == "前方高能"]
    assert len(clustered) == 1
    assert clustered[0]["repeat_count"] == 6
    assert clustered[0]["is_clustered"] is True

    # Verify high-value comment retained with high info score
    pro = [c for c in out.cleaned if "室温变了" in c["text"]]
    assert len(pro) == 1
    assert pro[0]["info_score"] >= 0.55


def test_whitelist_overrides_l2_and_exports(tmp_path: Path):
    raw = [
        {"time_sec": 5.0, "text": "第一", "user_hash": "u1"},
        {"time_sec": 12.0, "text": "测试正常弹幕", "user_hash": "u2", "color": "#FF6699"},
    ]
    out = run_danmaku_pipeline(
        raw,
        {
            "l2_block_low_value": True,
            "custom_whitelist_words": ["第一"],
        },
    )
    assert out.cleaned_count == 2

    ass_file = export_danmaku_to_ass(out.cleaned, tmp_path / "test.ass", title="Unit Test")
    ass_text = ass_file.read_text(encoding="utf-8-sig")
    assert "[V4+ Styles]" in ass_text
    assert "测试正常弹幕" in ass_text

    csv_bytes = export_danmaku_to_csv_bytes(out.cleaned)
    assert b"time_formatted" in csv_bytes
    assert "测试正常弹幕".encode("utf-8") in csv_bytes
