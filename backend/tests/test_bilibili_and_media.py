from pathlib import Path
from app.services.crawlers.bilibili import decode_bilibili_seg_so, parse_bilibili_xml_danmaku
from app.services.llm.map_reduce import build_summary_plan
from app.services.media.subtitle_extractor import parse_subtitle_file
from app.services.media.timeline_aligner import (
    build_aligned_timeline_blocks,
    compute_density_and_highlights,
)


def _encode_varint(val: int) -> bytes:
    out = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _encode_field_varint(field_num: int, val: int) -> bytes:
    return _encode_varint((field_num << 3) | 0) + _encode_varint(val)


def _encode_field_bytes(field_num: int, data: bytes) -> bytes:
    return _encode_varint((field_num << 3) | 2) + _encode_varint(len(data)) + data


def test_bilibili_protobuf_and_xml_decoders():
    elem = (
        _encode_field_varint(2, 125500)  # progress = 125.5s
        + _encode_field_varint(3, 5)  # top mode
        + _encode_field_varint(5, 0xFF6699)  # color
        + _encode_field_bytes(6, b"mid_abc123")  # midHash
        + _encode_field_bytes(7, "前方高能预警".encode("utf-8"))  # content
    )
    reply = _encode_field_bytes(1, elem)
    decoded = decode_bilibili_seg_so(reply)
    assert len(decoded) == 1
    assert decoded[0]["time_sec"] == 125.5
    assert decoded[0]["mode"] == 5
    assert decoded[0]["color"] == "#FF6699"
    assert decoded[0]["user_hash"] == "mid_abc123"
    assert decoded[0]["text"] == "前方高能预警"

    xml_sample = """<?xml version="1.0" encoding="UTF-8"?>
    <i><d p="32.5,1,25,16777215,1700000000,0,hash99,1">XML降级弹幕</d></i>"""
    xml_items = parse_bilibili_xml_danmaku(xml_sample)
    assert len(xml_items) == 1
    assert xml_items[0]["time_sec"] == 32.5
    assert xml_items[0]["text"] == "XML降级弹幕"
    assert xml_items[0]["user_hash"] == "hash99"


def test_subtitle_parser_and_timeline_alignment(tmp_path: Path):
    srt = tmp_path / "subtitle.srt"
    srt.write_text(
        "1\n00:00:01,000 --> 00:00:05,500\n今天我们来实测新款显卡功耗\n\n"
        "2\n00:01:02,000 --> 00:01:10,000\n这里可以看到满载低了18W\n",
        encoding="utf-8",
    )
    segs = parse_subtitle_file(srt)
    assert len(segs) == 2
    assert segs[0]["start_sec"] == 1.0
    assert "新款显卡" in segs[0]["text"]

    # Create a clear Z-score spike around t=65s across a 300s video
    cleaned = [
        {"time_sec": float(t), "text": "常规讨论", "repeat_count": 1, "info_score": 0.6}
        for t in range(5, 295, 15)
    ]
    cleaned.append({"time_sec": 65.0, "text": "注意看右上角室温变了！", "repeat_count": 48, "info_score": 0.9})

    buckets, highlights = compute_density_and_highlights(cleaned, duration_sec=300)
    assert len(buckets) == 20
    assert len(highlights) >= 1
    assert highlights[0]["weighted_count"] >= 48

    blocks = build_aligned_timeline_blocks(segs, cleaned, duration_sec=300, scope="combined")
    combined_str = "\n".join(b["text"] for b in blocks)
    assert "【视频讲述】" in combined_str
    assert "【弹幕反应】" in combined_str
    assert "(x48)" in combined_str

    # Verify Map-Reduce switches on when context_window is tiny
    plan_direct = build_summary_plan(
        video_title="测试视频",
        author="UP",
        duration_sec=300,
        scope="combined",
        transcript_segments=segs,
        cleaned_danmaku=cleaned,
        highlights=highlights,
        system_prompt="sys",
        user_prompt_template="{{danmaku_timeline}}",
        context_window=64000,
    )
    assert plan_direct.strategy == "direct"

    # Large timeline triggers map_reduce when window is constrained
    huge_dm = [
        {"time_sec": float(i * 15), "text": f"这是一条很长的分析弹幕内容用于验证分片逻辑编号{i}" * 4, "repeat_count": 3, "info_score": 0.8}
        for i in range(400)
    ]
    plan_mr = build_summary_plan(
        video_title="超长视频",
        author="UP",
        duration_sec=6000,
        scope="danmaku",
        transcript_segments=[],
        cleaned_danmaku=huge_dm,
        highlights=highlights,
        system_prompt="sys",
        user_prompt_template="{{danmaku_timeline}}",
        context_window=8000,
    )
    assert plan_mr.strategy == "map_reduce"
    assert plan_mr.chunk_count >= 2
