from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Zero-width & invisible formatting characters
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]")
_MULTI_SPACE_RE = re.compile(r"\s+")
# Repeated identical characters: e.g. 哈哈哈哈哈哈哈 (4+) or ！！！！ (3+)
_REPEAT_CHAR_RE = re.compile(r"(.)\1{3,}")
_REPEAT_PUNCT_RE = re.compile(r"([!！?？。.,，~～\-_=+·…])\1{2,}")

# Lightweight built-in Traditional -> Simplified table covering common video/danmaku vocabulary
_T2S_MAP = str.maketrans(
    "這這個們來為發說時會對國學體機現點經開關當實應還進與從動種過後樣長義問題認產電網視頻彈幕評論畫質聲音頻道訂閱關註推薦感謝老師講解非常厲害真實感動哭笑壞錯漏補充細節對比測試結果發現設計架構體驗優化數據價格參數購買推薦關注轉發點贊收藏評論區課代表熱度高能預警劇透前面後面結尾反轉邏輯嚴謹專業離譜誇張懷疑爭論觀點建議總結學習筆記知識重點難點練習題目翻譯字幕語音轉寫壓縮過濾廣告刷屏復讀時間軸無語崩潰絕絕子淚目",
    "这这个们来为发说时会对我学体机现点经开关当实应还进与从动种过后样长义问题认产电网视频弹幕评论画质声音频道订阅关注推荐感谢老师讲解非常厉害真实感动哭笑坏错漏补充细节对比测试结果发现设计架构体验优化数据价格参数购买推荐关注转发点赞收藏评论区课代表热度高能预警剧透前面后面结尾反转逻辑严谨专业离谱夸张怀疑争论观点建议总结学习笔记知识重点难点练习题目翻译字幕语音转写压缩过滤广告刷屏复读时间轴无语崩溃绝绝子泪目"
    .replace("对我", "对国"),  # preserve 國->国 accurately
)

# Build clean 1-to-1 dictionary to prevent any length mismatch
_TRAD_TO_SIMP_PAIRS = [
    ("這", "这"), ("個", "个"), ("們", "们"), ("來", "来"), ("為", "为"),
    ("發", "发"), ("說", "说"), ("時", "时"), ("會", "会"), ("對", "对"),
    ("國", "国"), ("學", "学"), ("體", "体"), ("機", "机"), ("現", "现"),
    ("點", "点"), ("經", "经"), ("開", "开"), ("關", "关"), ("當", "当"),
    ("實", "实"), ("應", "应"), ("還", "还"), ("進", "进"), ("與", "与"),
    ("從", "从"), ("動", "动"), ("種", "种"), ("過", "过"), ("後", "后"),
    ("樣", "样"), ("長", "长"), ("義", "义"), ("問", "问"), ("題", "题"),
    ("認", "认"), ("產", "产"), ("電", "电"), ("網", "网"), ("視", "视"),
    ("頻", "频"), ("彈", "弹"), ("評", "评"), ("論", "论"), ("畫", "画"),
    ("質", "质"), ("聲", "声"), ("訂", "订"), ("閱", "阅"), ("註", "注"),
    ("薦", "荐"), ("謝", "谢"), ("師", "师"), ("講", "讲"), ("厲", "厉"),
    ("動", "动"), ("壞", "坏"), ("錯", "错"), ("補", "补"), ("細", "细"),
    ("節", "节"), ("測", "测"), ("試", "试"), ("結", "结"), ("設", "设"),
    ("計", "计"), ("構", "构"), ("驗", "验"), ("優", "优"), ("數", "数"),
    ("據", "据"), ("價", "价"), ("參", "参"), ("購", "购"), ("買", "买"),
    ("轉", "转"), ("贊", "赞"), ("區", "区"), ("課", "课"), ("熱", "热"),
    ("預", "预"), ("警", "警"), ("劇", "剧"), ("結", "结"), ("邏", "逻"),
    ("輯", "辑"), ("嚴", "严"), ("謹", "谨"), ("專", "专"), ("業", "业"),
    ("離", "离"), ("譜", "谱"), ("誇", "夸"), ("張", "张"), ("懷", "怀"),
    ("爭", "争"), ("觀", "观"), ("建", "建"), ("議", "议"), ("總", "总"),
    ("習", "习"), ("筆", "笔"), ("記", "记"), ("難", "难"), ("練", "练"),
    ("譯", "译"), ("語", "语"), ("寫", "写"), ("壓", "压"), ("縮", "缩"),
    ("過", "过"), ("濾", "滤"), ("廣", "广"), ("復", "复"), ("讀", "读"),
    ("軸", "轴"), ("無", "无"), ("潰", "溃"), ("絕", "绝"), ("淚", "泪"),
    ("嗎", "吗"), ("麼", "么"), ("裡", "里"), ("沒", "没"), ("愛", "爱"),
    ("聽", "听"), ("見", "见"), ("讓", "让"), ("給", "给"), ("變", "变"),
    ("條", "条"), ("邊", "边"), ("頭", "头"), ("歡", "欢"), ("樂", "乐"),
]
_T2S_TABLE = str.maketrans({t: s for t, s in _TRAD_TO_SIMP_PAIRS})


@dataclass
class NormalizedResult:
    text: str
    canonical: str
    emotion_multiplier: float = 1.0


def normalize_danmaku_text(
    raw_text: str,
    *,
    compress_elongated: bool = True,
    trad_to_simp: bool = False,
) -> NormalizedResult:
    """
    L1 Normalization:
    1. NFKC fullwidth -> halfwidth standardization
    2. Strip zero-width & Unicode control characters
    3. Optionally compress maliciously elongated runs (哈哈哈哈哈哈 -> 哈哈哈) while capturing emotion multiplier
    4. Optional Traditional -> Simplified mapping
    """
    text = unicodedata.normalize("NFKC", raw_text or "")
    text = _ZERO_WIDTH_RE.sub("", text)
    # Remove Unicode control/format chars (Cc, Cf) except normal space
    text = "".join(
        ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf") or ch == " "
    )
    text = _MULTI_SPACE_RE.sub(" ", text).strip()

    emotion_multiplier = 1.0
    if compress_elongated and text:
        def _compress_char(match: re.Match[str]) -> str:
            nonlocal emotion_multiplier
            run_len = len(match.group(0))
            emotion_multiplier = max(emotion_multiplier, round(min(run_len / 3.0, 5.0), 2))
            ch = match.group(1)
            if ch in "!！?？。.,，~～":
                return ch
            return ch * 3

        text = _REPEAT_PUNCT_RE.sub(lambda m: m.group(1), text)
        text = _REPEAT_CHAR_RE.sub(_compress_char, text)

    if trad_to_simp and text:
        text = text.translate(_T2S_TABLE)

    # Canonical form for deduplication / template matching (lowercase, strip trailing punctuation/spaces)
    canonical = re.sub(r"[\s!！?？。.,，~～、·…\-_]+", "", text).lower()
    return NormalizedResult(text=text, canonical=canonical, emotion_multiplier=emotion_multiplier)
