"""撒罗耶语（Saloye / SL）翻译引擎、内置词典、宽式 IPA 拟音与逆向还原模块。

规则与词库同步自 saloye_ipa.md 与 saloye_dict.md：
- 默认 OVS 倒装语序（对齐 AM 槽位），名词短语中心语前置；
- 历时层累内置词典（古波斯 / 古突厥 / 古藏层 / 隋唐古词 / 阿拉伯层 / 俄统专名 / 已定型撒语词）；
- 未收录词走正字法归正：gn/hz/hc/hs → ng/zh/ch/sh、-uan 唇音同化 → mau-、w → v、
  前/圆唇/开口低元音起音三分法（y-/v-/h-）、三元音缩合与撇号 `'` 分音、…… → ...；
- 自动生成宽式 IPA 拟音（[saloye_ipa.md §四]）。
"""
import collections
import functools
import json
import os
import re
import sys
import unicodedata

import jieba
import jieba.posseg as pseg
from pypinyin import Style, pinyin
from pypinyin.pinyin_dict import pinyin_dict

# 来源标记说明（与 core/translate.py 和 ui/dialogs.py 对齐）
SALOYE_SOURCE_LABELS = {
    "sl_op": "古波斯",
    "sl_ot": "古突厥",
    "sl_tb": "古藏层",
    "sl_mc": "隋唐古词",
    "sl_ar": "阿拉伯层",
    "sl_loan": "外源专名",
    "sl_lex": "撒语词典",
    "sl_comp": "撒语构词",
    "sl_rule": "撒语归正",
}

# 词性中文标签（与 dicts/saloye.json 中的 pos 字段对齐）
SALOYE_POS_LABELS = {
    "n": "名词",
    "v": "动词",
    "adj": "形容词",
    "adv": "副词",
    "pron": "代词",
    "part": "虚词/助词",
    "num": "数词",
    "prop": "专名",
    "phr": "短语",
}

# 内置撒罗耶语核心词典：中文词 -> (撒语词形, 来源层, 宽式 IPA)
# 动态加载自 dicts/saloye.json（与 saloye_dict.md 同步）
SALOYE_LEXICON: dict[str, tuple[str, str, str]] = {}

# 词性查找表：中文词 -> pos 标记（n / v / adj / adv / pron / part / num / prop / phr）
SALOYE_POS_LOOKUP: dict[str, str] = {}

# 反向查找表：撒语词（小写） -> 首选中文 / 全部候选 (中文, pos) / 精确宽式 IPA
_SALOYE_INVERSE_LEXICON: dict[str, str] = {}
_SALOYE_INVERSE_CANDIDATES: dict[str, list[tuple[str, str]]] = {}
_SALOYE_IPA_LOOKUP: dict[str, str] = {}

# 仅对长度 >= 2 的词条建立最长匹配预分词正则，避免把未收录的双字词（如“花椒”“大家”）强拆成单字
_MULTI_CHAR_KEYS: list[str] = []
_MULTI_CHAR_RE = None


def get_saloye_dict_path(file_path: str = None) -> str:
    """定位撒罗耶语内置 JSON 词典路径（兼容源码运行、Flet 打包与 PyInstaller 冻结模式）。"""
    if file_path is not None:
        return file_path
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [os.path.join(project_root, "dicts", "saloye.json")]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "dicts", "saloye.json"))
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "dicts", "saloye.json"))
    return next((p for p in candidates if os.path.exists(p)), candidates[0])

_PUNCT_ONLY_RE = re.compile(r"^[\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"'‘’—…·\-]+$")
_ASCII_ONLY_RE = re.compile(r"^[A-Za-z0-9_@#%&+\-*/=<>'\"`~^|]+$")
_HANZI_RE = re.compile(r"[\u4e00-\u9fff]")

# --- 第一通道：撒罗耶语词根自动构词表（中心语前置 / OV 组合，普通词小写，句首大写交由句法层） ---
_COMP_MODIFIERS = {
    # 色彩
    "白": ("haq", "[haq]"),
    "黑": ("qara", "[qa.ˈra]"),
    "红": ("qizil", "[qi.ˈzil]"),
    "黄": ("sarigh", "[sa.ˈriɣ]"),
    "青": ("kok", "[kok]"),
    "碧": ("kok", "[kok]"),
    "紫": ("yiz", "[iz]"),
    "金": ("daran", "[da.ˈran]"),
    # 形容词
    "大": ("vulugh", "[vu.ˈluɣ]"),
    "小": ("xurd", "[xurd]"),
    "少": ("haz", "[haz]"),
    "古": ("kohan", "[ko.ˈhan]"),
    "老": ("yeski", "[je.ˈski]"),
    "旧": ("yeski", "[je.ˈski]"),
    "新": ("yangi", "[ja.ˈŋi]"),
    "高": ("burz", "[burz]"),
    "长": ("vuzun", "[vu.ˈzun]"),
    "远": ("yiraq", "[i.ˈraq]"),
    "清": ("harigh", "[ha.ˈriɣ]"),
    "静": ("tinch", "[tintʃ]"),
    "暖": ("garm", "[ɡarm]"),
    "热": ("garm", "[ɡarm]"),
    "暗": ("tarik", "[ta.ˈrik]"),
    "孤": ("tanha", "[tan.ˈha]"),
    "独": ("tanha", "[tan.ˈha]"),
    "寒": ("grang", "[ɡraŋ]"),
    "冷": ("grang", "[ɡraŋ]"),
    "深": ("tering", "[te.ˈriŋ]"),
    "空": ("stong", "[stoŋ]"),
    # 方位与季节时序
    "东": ("ngod", "[ŋod]"),
    "南": ("nan", "[nan]"),
    "西": ("yix", "[ix]"),
    "北": ("yieb", "[jeb]"),
    "春": ("vahar", "[va.ˈhar]"),
    "夏": ("yay", "[jaj]"),
    "秋": ("kuz", "[kuz]"),
    "冬": ("qish", "[qiʃ]"),
    "昼": ("ri", "[ri]"),
    "暮": ("hei", "[hej]"),
    "夜": ("ey", "[ej]"),
    # 常见材质与自然定语
    "木": ("dar", "[dar]"),
    "石": ("tash", "[taʃ]"),
    "砖": ("xisht", "[xiʃt]"),
    "瓷": ("chini", "[tʃi.ˈni]"),
    "丝": ("yipek", "[i.ˈpek]"),
    "湖": ("kol", "[kol]"),
    "山": ("tagh", "[taɣ]"),
    "水": ("suv", "[suv]"),
    "雨": ("yaghmur", "[jaɣ.ˈmur]"),
    "雪": ("qar", "[qar]"),
    "云": ("bulut", "[bu.ˈlut]"),
    "蜜": ("mir", "[mir]"),
    "茶": ("chay", "[tʃaj]"),
    "花": ("gul", "[ɡul]"),
    "钟": ("zang", "[zaŋ]"),
    "风": ("yel", "[jel]"),
    "火": ("hatar", "[ha.ˈtar]"),
    "城": ("baliq", "[ba.ˈliq]"),
    "海": ("darya", "[dar.ˈja]"),
    "河": ("chu", "[tʃu]"),
    "江": ("chu", "[tʃu]"),
    "沙": ("qum", "[qum]"),
    "冰": ("yax", "[jax]"),
    "雾": ("megh", "[meɣ]"),
    "星": ("skar", "[skar]"),
    "玉": ("qash", "[qaʃ]"),
    "铁": ("temur", "[te.ˈmur]"),
    "铜": ("baqir", "[ba.ˈqir]"),
    "草": ("giyah", "[ɡi.ˈjah]"),
    "甲": ("zirih", "[zi.ˈrih]"),
    "军": ("cherig", "[tʃe.ˈriɡ]"),
    "马": ("hasp", "[hasp]"),
    "剑": ("shamshir", "[ʃam.ˈʃir]"),
    "刀": ("qilich", "[qi.ˈlitʃ]"),
    "血": ("xun", "[xun]"),
    "心": ("sning", "[sniŋ]"),
}

_COMP_NOUNS = {
    "云": ("bulut", "[bu.ˈlut]"),
    "山": ("tagh", "[taɣ]"),
    "峰": ("qof", "[qof]"),
    "湖": ("kol", "[kol]"),
    "水": ("suv", "[suv]"),
    "溪": ("suv", "[suv]"),
    "泉": ("suv", "[suv]"),
    "风": ("yel", "[jel]"),
    "雨": ("yaghmur", "[jaɣ.ˈmur]"),
    "雪": ("qar", "[qar]"),
    "石": ("tash", "[taʃ]"),
    "砖": ("xisht", "[xiʃt]"),
    "墙": ("tam", "[tam]"),
    "树": ("yighach", "[i.ˈɣatʃ]"),
    "木": ("dar", "[dar]"),
    "花": ("gul", "[ɡul]"),
    "鸟": ("qush", "[quʃ]"),
    "鱼": ("mahig", "[ma.ˈhiɡ]"),
    "瓜": ("qaghun", "[qa.ˈɣun]"),
    "丝": ("yipek", "[i.ˈpek]"),
    "火": ("hatar", "[ha.ˈtar]"),
    "天": ("tengri", "[teŋ.ˈri]"),
    "月": ("hay", "[haj]"),
    "日": ("kun", "[kun]"),
    "年": ("sard", "[sard]"),
    "岁": ("sard", "[sard]"),
    "城": ("baliq", "[ba.ˈliq]"),
    "邦": ("shahr", "[ʃahr]"),
    "门": ("duvar", "[du.ˈvar]"),
    "路": ("pah", "[pah]"),
    "道": ("pah", "[pah]"),
    "街": ("kucha", "[ku.ˈtʃa]"),
    "巷": ("kucha", "[ku.ˈtʃa]"),
    "塔": ("manar", "[ma.ˈnar]"),
    "钟": ("zang", "[zaŋ]"),
    "铃": ("zang", "[zaŋ]"),
    "船": ("kemi", "[ke.ˈmi]"),
    "舟": ("kemi", "[ke.ˈmi]"),
    "茶": ("chay", "[tʃaj]"),
    "蜜": ("mir", "[mir]"),
    "瓷": ("chini", "[tʃi.ˈni]"),
    "釉": ("sir", "[sir]"),
    "书": ("kitab", "[ki.ˈtab]"),
    "印": ("tamgha", "[tam.ˈɣa]"),
    "乐": ("kug", "[kuɡ]"),
    "曲": ("kug", "[kuɡ]"),
    "香": ("boy", "[boj]"),
    "庙": ("bagh", "[baɣ]"),
    "祠": ("bagh", "[baɣ]"),
    "市": ("bazar", "[ba.ˈzar]"),
    "集": ("bazar", "[ba.ˈzar]"),
    "客": ("qonuq", "[qo.ˈnuq]"),
    "人": ("kishi", "[ki.ˈʃi]"),
    "民": ("kishi", "[ki.ˈʃi]"),
    "王": ("shah", "[ʃah]"),
    "师": ("vustad", "[vu.ˈstad]"),
    "图": ("yot", "[jot]"),
    "海": ("darya", "[dar.ˈja]"),
    "河": ("chu", "[tʃu]"),
    "江": ("chu", "[tʃu]"),
    "沙": ("qum", "[qum]"),
    "原": ("tang", "[taŋ]"),
    "谷": ("rong", "[roŋ]"),
    "冰": ("yax", "[jax]"),
    "雾": ("megh", "[meɣ]"),
    "星": ("skar", "[skar]"),
    "光": ("nur", "[nur]"),
    "影": ("saya", "[sa.ˈja]"),
    "声": ("havaz", "[ha.ˈvaz]"),
    "音": ("havaz", "[ha.ˈvaz]"),
    "色": ("rang", "[raŋ]"),
    "玉": ("qash", "[qaʃ]"),
    "铁": ("temur", "[te.ˈmur]"),
    "铜": ("baqir", "[ba.ˈqir]"),
    "草": ("giyah", "[ɡi.ˈjah]"),
    "心": ("sning", "[sniŋ]"),
    "眼": ("mig", "[miɡ]"),
    "目": ("mig", "[miɡ]"),
    "手": ("lag", "[laɡ]"),
    "血": ("xun", "[xun]"),
    "梦": ("xab", "[xab]"),
    "泪": ("hashk", "[haʃk]"),
    "军": ("cherig", "[tʃe.ˈriɡ]"),
    "兵": ("cherig", "[tʃe.ˈriɡ]"),
    "马": ("hasp", "[hasp]"),
    "剑": ("shamshir", "[ʃam.ˈʃir]"),
    "刀": ("qilich", "[qi.ˈlitʃ]"),
    "甲": ("zirih", "[zi.ˈrih]"),
    "战": ("jang", "[tɕaŋ]"),
    "塞": ("qala", "[qa.ˈla]"),
    "关": ("zong", "[zoŋ]"),
}

_COMP_VERBS = {
    "看": ("kor", "[kor]"),
    "观": ("kor", "[kor]"),
    "走": ("yori", "[jo.ˈri]"),
    "行": ("yori", "[jo.ˈri]"),
    "来": ("kel", "[kel]"),
    "开": ("hach", "[hatʃ]"),
    "建": ("qur", "[qur]"),
    "造": ("kar", "[kar]"),
    "吃": ("xur", "[xur]"),
    "食": ("xur", "[xur]"),
    "喝": ("yich", "[itʃ]"),
    "饮": ("yich", "[itʃ]"),
    "读": ("voqu", "[vo.ˈqu]"),
    "阅": ("voqu", "[vo.ˈqu]"),
    "写": ("biti", "[bi.ˈti]"),
    "记": ("biti", "[bi.ˈti]"),
    "乘": ("min", "[min]"),
    "住": ("qon", "[qon]"),
    "居": ("qon", "[qon]"),
    "买": ("xar", "[xar]"),
    "购": ("xar", "[xar]"),
    "取": ("hal", "[hal]"),
    "领": ("hal", "[hal]"),
    "望": ("ven", "[ven]"),
    "去": ("dro", "[dro]"),
    "往": ("dro", "[dro]"),
    "归": ("yan", "[jan]"),
    "还": ("yan", "[jan]"),
    "破": ("buz", "[buz]"),
    "摧": ("buz", "[buz]"),
    "压": ("bas", "[bas]"),
    "穿": ("tesh", "[teʃ]"),
    "听": ("nyan", "[njan]"),
    "闻": ("nyan", "[njan]"),
    "言": ("zer", "[zer]"),
    "说": ("zer", "[zer]"),
    "吟": ("goy", "[ɡoj]"),
    "咏": ("goy", "[ɡoj]"),
    "知": ("bil", "[bil]"),
    "思": ("dran", "[dran]"),
    "念": ("dran", "[dran]"),
    "飞": ("vuch", "[vutʃ]"),
    "落": ("tush", "[tuʃ]"),
    "流": ("bab", "[bab]"),
    "照": ("tab", "[tab]"),
    "满": ("tol", "[tol]"),
    "生": ("skeh", "[skeh]"),
    "死": ("shi", "[ʃi]"),
}

# 避免误拆并列词或非字面惯用词
_COMP_BLOCKLIST = {
    "东西",
    "南北",
    "大小",
    "多少",
    "高低",
    "长短",
    "新旧",
    "古今",
    "黑白",
    "红白",
    "青红",
    "山水",
    "风雨",
    "天地",
    "日月",
    "花鸟",
    "水火",
    "木石",
    "金石",
    "春夏",
    "秋冬",
    "春秋",
    "冬夏",
    "昼夜",
    "来去",
    "买卖",
    "读写",
    "吃喝",
    "饮食",
    "大人",
    "小人",
    "老人",
    "新人",
    "明白",
    "白日",
    "青年",
    "少年",
    "老年",
    "中年",
    "全年",
    "当年",
    "中心",
    "核心",
    "要道",
    "花朝",
}


def _compose_saloye_compound(word: str):
    """第一通道自动构词：将未整词入库的定中/动宾组合按撒语中心语前置与 OV 规则拼装。"""
    if not word or word in _COMP_BLOCKLIST or not all("\u4e00" <= c <= "\u9fff" for c in word):
        return None
    if len(word) == 2:
        c1, c2 = word[0], word[1]
        # 1. 定语 + 中心名词 -> 中心名词 + 定语（如 白云 -> Bulut Haq）
        if c1 in _COMP_MODIFIERS and c2 in _COMP_NOUNS and c1 != c2:
            m_sl, m_ipa = _COMP_MODIFIERS[c1]
            n_sl, n_ipa = _COMP_NOUNS[c2]
            return f"{n_sl} {m_sl}", f"{n_ipa} {m_ipa}"
        # 2. 核心动词 + 核心名词 -> 宾语名词 + 动词（OV，如 开门 -> Duvar Hach）
        if c1 in _COMP_VERBS and c2 in _COMP_NOUNS:
            v_sl, v_ipa = _COMP_VERBS[c1]
            n_sl, n_ipa = _COMP_NOUNS[c2]
            return f"{n_sl} {v_sl}", f"{n_ipa} {v_ipa}"
    elif len(word) == 3:
        # 3. 修饰1 + 修饰2 + 中心名词 -> 中心名词 + 修饰2 + 修饰1（如 古石门 -> Duvar Tash Kohan）
        c1, c2, c3 = word[0], word[1], word[2]
        if c1 in _COMP_MODIFIERS and c2 in _COMP_MODIFIERS and c3 in _COMP_NOUNS:
            m1_sl, m1_ipa = _COMP_MODIFIERS[c1]
            m2_sl, m2_ipa = _COMP_MODIFIERS[c2]
            n_sl, n_ipa = _COMP_NOUNS[c3]
            return f"{n_sl} {m2_sl} {m1_sl}", f"{n_ipa} {m2_ipa} {m1_ipa}"
    return None

# 辅音音节界判断集
_VOWELS = set("aeiou")
_CODA_NEED_BREAK = set("ptkbdghcjqxfsz")
_ONSET_NEED_BREAK = set("mnlrv")
_DIGRAPH_PAIRS = {("n", "g"), ("z", "h"), ("c", "h"), ("s", "h"), ("g", "h")}

# 词首圆唇元音缩合表（对齐 saloye_ipa.md §二）
_ROUNDED_ONSET_CONTRACTIONS = (
    ("ouh", "voh"),
    ("oul", "vol"),
    ("ouy", "voy"),
    ("uoy", "voy"),
    ("oai", "voa"),
    ("uo", "vo"),
)


def _strip_accents_lower(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text)
    return "".join(c for c in nfd if not unicodedata.combining(c)).lower().replace("ü", "v")


def _transform_reversed_syllable(orig_py: str, is_word_initial: bool) -> str:
    """将单个标准无调拼音音节转换为撒罗耶语音节（含二合字母归正、-uan 唇音同化与起音三分法）。"""
    clean = _strip_accents_lower(orig_py)
    if not clean:
        return ""
    rev = clean[::-1]

    # 1. 二合字母归正：gn/hz/hc/hs → ng/zh/ch/sh
    rev = (
        rev.replace("gn", "ng")
        .replace("hz", "zh")
        .replace("hc", "ch")
        .replace("hs", "sh")
    )

    # 2. 圆唇鼻音同化：紧跟在 ua 后的 n（即原韵母以 uan 结尾，倒写呈 nau-）写作 m（mau-）
    if clean.endswith("uan") and rev.startswith("nau"):
        rev = "m" + rev[1:]

    # 3. 辅音微调与词中三元音缩合
    rev = rev.replace("w", "v")
    if not is_word_initial:
        rev = rev.replace("oai", "oa").replace("ouy", "oy").replace("uoy", "oy")

    # 4. 词首强制起音三分法（仅对词首裸元音触发）
    if is_word_initial and rev and rev[0] in _VOWELS:
        if rev.startswith("iu"):
            # iuhs → yush, iuc → yuc
            rev = "yu" + rev[2:]
        elif rev[0] in ("i", "e"):
            rev = "y" + rev
        elif rev[0] in ("u", "o"):
            matched = False
            for prefix, repl in _ROUNDED_ONSET_CONTRACTIONS:
                if rev.startswith(prefix):
                    rev = repl + rev[len(prefix) :]
                    matched = True
                    break
            if not matched:
                rev = "v" + rev
        elif rev[0] == "a":
            rev = "h" + rev

    return rev


def _needs_apostrophe(left: str, right: str) -> bool:
    if not left or not right:
        return False
    lc, rc = left[-1], right[0]
    # 1. 辅音收尾 + 元音起首
    if lc not in _VOWELS and rc in _VOWELS:
        return True
    # 2. 防止跨音节误拼为二合字母
    if (lc, rc) in _DIGRAPH_PAIRS:
        return True
    # 3. 阻擦音/塞音/喉音收尾 + 鼻/流音起首，或非元音接软腭鼻音 ng-（如 yiah'ngiq, vub'ngozh, yey'ngin）
    if lc in _CODA_NEED_BREAK and rc in _ONSET_NEED_BREAK:
        return True
    if left.endswith(("ch", "sh", "zh")) and rc in _ONSET_NEED_BREAK:
        return True
    if lc not in _VOWELS and right.startswith("ng"):
        return True
    return False


def pinyin_to_saloye_word(chinese_word: str) -> tuple[str, str]:
    """将未收录的中文词按撒罗耶语正字法归正，返回 (撒语词形, 标准无调拼音)。"""
    pys = pinyin(chinese_word, style=Style.NORMAL)
    syllables = [_strip_accents_lower(p[0]) for p in pys if p and p[0]]
    if not syllables:
        return chinese_word, ""
    py_joined = "".join(syllables)

    # 仅含汉字或混合时按音节倒序转换
    rev_syllables = list(reversed(syllables))
    out_parts = []
    for idx, syl in enumerate(rev_syllables):
        if not _HANZI_RE.search(chinese_word) and _ASCII_ONLY_RE.match(syl):
            out_parts.append(syl)
            continue
        transformed = _transform_reversed_syllable(syl, is_word_initial=(idx == 0))
        if out_parts and _needs_apostrophe(out_parts[-1], transformed):
            out_parts.append("'")
        out_parts.append(transformed)

    return "".join(out_parts), py_joined


def _is_known_saloye_unit(piece: str, custom_dict: dict = None) -> bool:
    if custom_dict and piece in custom_dict:
        return True
    if piece in SALOYE_LEXICON:
        return True
    if _compose_saloye_compound(piece) is not None:
        return True
    return False


_NEGATION_CHARS = set("不无非勿莫")
_BIG_NUM_CHARS = set("百千万")
_NUMERAL_CHARS = set("零一二两三四五六七八九十百千万")
_SPATIAL_POST_CHARS = set("上下里内外前后旁边缘畔")
_SPATIAL_POST_WORDS = {
    "上", "之上", "下", "之下", "里", "内", "之中", "里面",
    "外", "之外", "外面", "前", "之前", "后", "之后",
    "旁", "边", "畔", "旁边",
}
_NEG_NUM_BLOCKLIST = {
    "不过",
    "不仅",
    "不但",
    "不然",
    "不如",
    "不论",
    "不管",
    "千万",
    "百万",
    "无奈",
    "无比",
    "无聊",
    "非常",
    "非凡",
    "莫非",
    "非遗",
    "非法",
    "非但",
    "并非",
    "绝非",
    "无非",
}
_SPATIAL_SPLIT_BLOCKLIST = {
    "上下", "前后", "内外", "里外", "左右", "马上", "地下", "天上", "以后", "以前", "之外", "之内", "之中", "之上", "之下", "周边",
}


def _subsplit_saloye_cjk_token(token: str, custom_dict: dict = None) -> list[str]:
    """对 jieba 打包的未收录长汉语串（如古诗整句“黑云压城城欲摧”“金鳞开”）及否定/大数/方位双字短语做细拆。

    优先识别撒罗耶语词典词与第一通道自动构词（如“黑云”-> Bulut Qara、“城”-> Baliq、“开”-> Hach），
    同时拆分含否定虚词（不/无/非/勿/莫）、大数（百/千/万）或“名词+方位后置词”（如“山上”“塞上”“城里”）的 2 字短语；
    保留未收录的常规 2 字词（如“花椒”）与不含已知词根的 3 字词。
    """
    if _is_known_saloye_unit(token, custom_dict):
        return [token]
    if not all("\u4e00" <= c <= "\u9fff" for c in token):
        return [token]

    n = len(token)
    if n <= 1:
        return [token]
    if n == 2:
        if token in _NEG_NUM_BLOCKLIST or token in _COMP_BLOCKLIST:
            return [token]
        c1, c2 = token[0], token[1]
        if c1 in _NEGATION_CHARS or c2 in _NEGATION_CHARS:
            return [c1, c2]
        if c1 in _BIG_NUM_CHARS and c2 not in _NUMERAL_CHARS:
            return [c1, c2]
        if (
            token not in _SPATIAL_SPLIT_BLOCKLIST
            and c2 in _SPATIAL_POST_CHARS
            and c2 in SALOYE_LEXICON
            and get_saloye_pos(c1) in ("n", "prop")
        ):
            return [c1, c2]
        return [token]

    # 3 字词仅当内部确实包含已知撒语词条或构词单元时才拆开（如“金鳞开”），否则保留整词
    if n == 3:
        has_known = any(
            _is_known_saloye_unit(token[i : i + L], custom_dict)
            for L in (2, 1)
            for i in range(n - L + 1)
        )
        if not has_known:
            return [token]

    out: list[str] = []
    i = 0
    while i < n:
        matched = None
        for L in (3, 2):
            if L < n and i + L <= n:
                cand = token[i : i + L]
                if (
                    _is_known_saloye_unit(cand, custom_dict)
                    or cand in _COMP_BLOCKLIST
                    or cand in _NEG_NUM_BLOCKLIST
                    or cand in _SPATIAL_SPLIT_BLOCKLIST
                ):
                    matched = cand
                    break
        if matched is not None:
            out.append(matched)
            i += len(matched)
            continue

        if _is_known_saloye_unit(token[i], custom_dict):
            out.append(token[i])
            i += 1
            continue

        # 未知字：若下一字不是已知词/构词起点，则最多合并 2 个未知字，避免过长倒拼
        next_starts_known = False
        if i + 1 < n:
            next_starts_known = _is_known_saloye_unit(token[i + 1], custom_dict) or any(
                i + 1 + L <= n and _is_known_saloye_unit(token[i + 1 : i + 1 + L], custom_dict)
                for L in (2, 3)
            )
        if i + 2 <= n and not next_starts_known:
            out.append(token[i : i + 2])
            i += 2
        else:
            out.append(token[i])
            i += 1
    return out


_SALOYE_ATOMIC_RE = re.compile(
    r"\d{1,2}:\d{2}(?:\s*[–—\-~]\s*\d{1,2}:\d{2})?"
    r"|\d+(?:\.\d+)?(?:\s*[–—\-~]\s*\d+(?:\.\d+)?)?\s*°[CF]"
    r"|\d+[A-Za-z]+(?:\s*/\s*\d+[A-Za-z]+)+"
    r"|\d+(?:\.\d+)?\s*[–—\-~]\s*\d+(?:\.\d+)?(?:[A-Za-z]+)?"
    r"|[A-Za-z]+\+[A-Za-z0-9]+"
    r"|[A-Za-z]{2,}\d*-[A-Za-z0-9]+"
    r"|(?<!\w)\.[a-z]{2,5}(?!\w)"
    r"|\d+(?:,\d{3})+(?:\.\d+)?"
    r"|\d+\.\d+"
)


def tokenize_for_saloye(text: str, custom_dict: dict = None) -> list[str]:
    """撒罗耶语专用分词：优先保护自定义词典与内置词典多字词，对其余长汉语串自动细拆以命中词根。"""
    if not text:
        return []
    text = text.replace("……", "...")
    custom_multi = sorted(
        [k for k in (custom_dict or {}).keys() if isinstance(k, str) and len(k) >= 2],
        key=len,
        reverse=True,
    )
    if custom_multi:
        combined = sorted(set(custom_multi) | set(_MULTI_CHAR_KEYS), key=len, reverse=True)
        pattern = re.compile("|".join(re.escape(k) for k in combined))
    else:
        pattern = _MULTI_CHAR_RE

    def _cut_plain(sub: str) -> list[str]:
        pieces = []
        for w in jieba.cut(sub, cut_all=False):
            if not w or w.isspace():
                continue
            pieces.extend(_subsplit_saloye_cjk_token(w, custom_dict))
        return pieces

    def _cut_unmatched(chunk: str) -> list[str]:
        pieces = []
        pos = 0
        for m in _SALOYE_ATOMIC_RE.finditer(chunk):
            s, e = m.span()
            if s > pos:
                pieces.extend(_cut_plain(chunk[pos:s]))
            pieces.append(m.group(0))
            pos = e
        if pos < len(chunk):
            pieces.extend(_cut_plain(chunk[pos:]))
        return pieces

    if pattern is None:
        return _cut_unmatched(text)

    tokens = []
    pos = 0
    for match in pattern.finditer(text):
        start, end = match.span()
        if start > pos:
            tokens.extend(_cut_unmatched(text[pos:start]))
        tokens.append(match.group(0))
        pos = end
    if pos < len(text):
        tokens.extend(_cut_unmatched(text[pos:]))
    return tokens


def translate_saloye_token(
    word: str, custom_dict: dict = None, keep_ascii: bool = False
) -> tuple[str, str, str]:
    """翻译单个分词为撒罗耶语，返回 (结果, 拼音/IPA辅助, 来源标记)。"""
    if custom_dict and word in custom_dict:
        res = str(custom_dict[word])
        return res, saloye_to_ipa(res), "dict"
    if word in SALOYE_LEXICON:
        res, src, ipa = SALOYE_LEXICON[word]
        return res, ipa, src
    if _PUNCT_ONLY_RE.match(word):
        # 撒罗耶语省略号习惯使用英文三点 ...
        out_punct = word.replace("……", "...")
        return out_punct, "-", "punct"
    if _ASCII_ONLY_RE.match(word):
        # 外来专名、数字、系统词按 saloye_ipa.md §二 默认保留原貌
        if keep_ascii or not _HANZI_RE.search(word):
            return word, saloye_to_ipa(word) if word.isalpha() else "-", "ascii"
    if not _HANZI_RE.search(word):
        return word, "-", "ascii"

    # 第一通道兜底：尝试按撒罗耶语词根自动构词（如 白云 -> Bulut Haq、青山 -> Tagh Kok）
    composed = _compose_saloye_compound(word)
    if composed is not None:
        res, ipa = composed
        return res, ipa, "sl_comp"

    res, _py = pinyin_to_saloye_word(word)
    return res, saloye_to_ipa(res), "sl_rule"


def _infer_token_pos(word: str) -> str:
    """结合词典 pos 与自动构词结果推断分词词性。"""
    pos = get_saloye_pos(word)
    if pos:
        return pos
    if _compose_saloye_compound(word) is not None:
        if len(word) == 2 and word[0] in _COMP_VERBS and word[1] in _COMP_NOUNS:
            return "v"
        return "n"
    return ""


@functools.lru_cache(maxsize=2048)
def _is_oov_chinese_verb(word: str) -> bool:
    """借助 jieba 词性标注判断未收录汉语词是否为动词（用于 V + 了 -> V zin 避免“了”误转 yel 撞“风”）。"""
    if not word or not all("\u4e00" <= c <= "\u9fff" for c in word):
        return False
    pairs = list(pseg.cut(word))
    if len(pairs) == 1 and pairs[0].flag.startswith("v"):
        return True
    return False


def _is_verb_for_aspect_le(word: str) -> bool:
    pos = _infer_token_pos(word)
    if pos:
        return pos == "v"
    return _is_oov_chinese_verb(word)


def translate_saloye_clause(
    words: list[str],
    custom_dict: dict = None,
    keep_ascii: bool = False,
    reverse_word_order: bool = True,
    bracket_swapper=None,
) -> list[str]:
    """基于 pos 词性与撒罗耶语轻量形态语法翻译单个分句，返回排好序的词块列表。

    支持的轻句法规则：
    1. 在/于 + 名词短语 + 方位后置词 -> NP + LOC + yiaz（如 在山上 -> Tagh Steng yiaz）
    2. 名词短语 + 方位后置词 -> NP + LOC（如 秋色里 -> Rang Kuz Nang、塞上 -> Qala Steng）
    3. 形容词(可叠字) + 地 + 动词 -> Adj La V（如 静静地看 -> Tinch La Kor、远远地望 -> Yiraq La Ven）
    4. 已/已经 + 动词(+了) 或 动词 + 了 -> V Zin（如 他已经去了 -> Dro Zin Vo）
    5. 名词 + 们 -> 复数 -lar（如 游客们 -> Qonuqlar、学者们 -> Bilgalar）
    6. 使 + 形容词 -> 轻动词使动 Adj kar（如 使昏暗 -> Tarik kar）
    """
    clean_words = [w for w in words if w and not w.isspace()]
    if not clean_words:
        return []

    # 若分句完全不含汉字（例如用户直接粘贴了撒罗耶语或英文专名句），保留原词序不再强行倒置
    has_hanzi = any(_HANZI_RE.search(w) for w in clean_words)
    if not has_hanzi:
        return [
            translate_saloye_token(w, custom_dict, keep_ascii=True)[0]
            for w in clean_words
        ]

    def _tr(w: str) -> str:
        return translate_saloye_token(w, custom_dict, keep_ascii=keep_ascii)[0]

    units: list[str] = []
    n = len(clean_words)
    i = 0
    while i < n:
        w = clean_words[i]

        # 1. 在/于 + 名词/专名 + 方位后置词 -> NP LOC yiaz
        if (
            w in ("在", "于")
            and i + 2 < n
            and _infer_token_pos(clean_words[i + 1]) in ("n", "prop", "phr")
            and clean_words[i + 2] in _SPATIAL_POST_WORDS
        ):
            np_sl = _tr(clean_words[i + 1])
            loc_sl = _tr(clean_words[i + 2])
            units.append(f"{np_sl} {loc_sl} {_tr(w)}")
            i += 3
            continue

        # 2. 叠字形容词 + 地 + 动词 -> Adj La V（如 静 静 地 看 -> Tinch La Kor）
        if (
            i + 3 < n
            and clean_words[i] == clean_words[i + 1]
            and _infer_token_pos(clean_words[i]) == "adj"
            and clean_words[i + 2] == "地"
            and _infer_token_pos(clean_words[i + 3]) == "v"
        ):
            adj_sl = _tr(clean_words[i])
            v_sl = _tr(clean_words[i + 3])
            units.append(f"{derive_saloye_form(adj_sl, 'adverb')} {v_sl}")
            i += 4
            continue

        # 3. 形容词 + 地 + 动词 -> Adj La V（如 孤独 地 走 -> Tanha La Yori）
        if (
            i + 2 < n
            and _infer_token_pos(w) == "adj"
            and clean_words[i + 1] == "地"
            and _infer_token_pos(clean_words[i + 2]) == "v"
        ):
            adj_sl = _tr(w)
            v_sl = _tr(clean_words[i + 2])
            units.append(f"{derive_saloye_form(adj_sl, 'adverb')} {v_sl}")
            i += 3
            continue

        # 4. 已/已经 + 动词 + 了 -> V zin（避免多余的“了”）
        if (
            w in ("已", "已经")
            and i + 2 < n
            and _is_verb_for_aspect_le(clean_words[i + 1])
            and clean_words[i + 2] == "了"
        ):
            units.append(f"{_tr(clean_words[i + 1])} zin")
            i += 3
            continue

        # 5. 动词 + 了 -> V zin（如 来了 -> kel zin、覆盖了 -> yiag'uf zin）
        if i + 1 < n and _is_verb_for_aspect_le(w) and clean_words[i + 1] == "了":
            units.append(f"{_tr(w)} zin")
            i += 2
            continue

        # 6. 名词 + 们 -> 复数 -lar（如 游客们 -> Qonuqlar）
        if (
            i + 1 < n
            and _infer_token_pos(w) == "n"
            and clean_words[i + 1] == "们"
        ):
            noun_sl = _tr(w)
            if " " not in noun_sl and not noun_sl.endswith("lar"):
                units.append(derive_saloye_form(noun_sl, "plural"))
                i += 2
                continue

        # 7. 使 + 形容词 -> 轻动词使动 Adj kar（如 使昏暗 -> Tarik kar）
        if w == "使" and i + 1 < n and _infer_token_pos(clean_words[i + 1]) == "adj":
            units.append(derive_saloye_form(_tr(clean_words[i + 1]), "causative"))
            i += 2
            continue

        # 8. 独立 名词/专名 + 方位后置词 -> NP LOC（如 秋色里 -> Rang Kuz Nang、塞上 -> Qala Steng）
        if (
            i + 1 < n
            and _infer_token_pos(w) in ("n", "prop", "phr")
            and clean_words[i + 1] in _SPATIAL_POST_WORDS
        ):
            units.append(f"{_tr(w)} {_tr(clean_words[i + 1])}")
            i += 2
            continue

        units.append(_tr(w))
        i += 1

    if reverse_word_order:
        units = list(reversed(units))
        if bracket_swapper is not None:
            units = [bracket_swapper(u) for u in units]
    return units


def _ipa_single_syllable(syl: str) -> str:
    """将单个撒罗耶语音节（不含撇号）按 saloye_ipa.md §四 转为宽式 IPA。"""
    s = syl.lower()
    if not s:
        return ""
    out = []
    i = 0
    n = len(s)
    while i < n:
        # 三字母组合
        if s.startswith("yia", i):
            out.append("ja")
            i += 3
            continue
        if s.startswith("ouy", i):
            out.append("oj")
            i += 3
            continue
        # 二字母组合
        if i + 2 <= n:
            pair = s[i : i + 2]
            if pair == "ng":
                out.append("ŋ")
                i += 2
                continue
            if pair == "zh":
                out.append("dʒ")
                i += 2
                continue
            if pair == "ch":
                out.append("tʃ")
                i += 2
                continue
            if pair == "sh":
                out.append("ʃ")
                i += 2
                continue
            if pair == "gh":
                out.append("ɣ")
                i += 2
                continue
            if pair == "yu":
                out.append("ju")
                i += 2
                continue
            if pair == "yi":
                out.append("i")
                i += 2
                continue
            if pair == "ia":
                out.append("ja")
                i += 2
                continue
            if pair == "iu":
                out.append("ju")
                i += 2
                continue
            if pair == "iy":
                out.append("ij")
                i += 2
                continue
            if pair in ("ey", "ei"):
                out.append("ej")
                i += 2
                continue
            if pair in ("ay", "ai"):
                out.append("aj")
                i += 2
                continue
            if pair in ("oi", "oy"):
                out.append("oj")
                i += 2
                continue
            if pair == "uy":
                out.append("uj")
                i += 2
                continue
            if pair == "au":
                out.append("aw")
                i += 2
                continue
            if pair == "ou":
                out.append("ow")
                i += 2
                continue
            if pair == "oa":
                out.append("o̯a")
                i += 2
                continue
        ch = s[i]
        if ch == "j":
            out.append("tɕ")
        elif ch == "c":
            out.append("ts")
        elif ch == "g":
            out.append("ɡ")
        elif ch == "y":
            # a/e/o 前及韵尾作 [j]，辅音前单独 y（如 Yl、Ylum）作 [i]
            nxt = s[i + 1] if i + 1 < n else ""
            if nxt in ("a", "e", "o") or nxt == "":
                out.append("j")
            else:
                out.append("i")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _split_saloye_syllables(word: str) -> list[tuple[str, bool]]:
    """按撇号切分撒罗耶语词，返回 [(音节文本, 前方是否有撇号)]。"""
    raw_parts = word.split("'")
    result = []
    for idx, part in enumerate(raw_parts):
        if part:
            result.append((part, idx > 0))
    return result


def saloye_word_to_ipa(word: str) -> str:
    """将单个撒罗耶语词转为宽式 IPA（带方括号），优先查精准词典 IPA。"""
    if not word:
        return ""
    low = word.lower()
    if low in _SALOYE_IPA_LOOKUP:
        return _SALOYE_IPA_LOOKUP[low]
    if not any(ch.isalpha() for ch in word):
        return word

    parts = _split_saloye_syllables(word)
    if not parts:
        return ""

    # 对每个撇号片段转写，并依规则在元音前记 .ʔV、辅音前记 ʔ.C
    ipa_syllables = []
    for idx, (part, has_apos) in enumerate(parts):
        seg_ipa = _ipa_single_syllable(part)
        if not seg_ipa:
            continue
        if has_apos and ipa_syllables:
            first_is_vowel = part[0].lower() in _VOWELS or part.lower().startswith("yi")
            if first_is_vowel:
                ipa_syllables.append("ʔ" + seg_ipa)
            else:
                ipa_syllables[-1] = ipa_syllables[-1] + "ʔ"
                ipa_syllables.append(seg_ipa)
        else:
            ipa_syllables.append(seg_ipa)

    if len(ipa_syllables) >= 2:
        ipa_syllables[-1] = "ˈ" + ipa_syllables[-1]
    return "[" + ".".join(ipa_syllables) + "]"


_IPA_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z']*|[^A-Za-z']+")


def saloye_to_ipa(text: str) -> str:
    """将整句撒罗耶语文本转为宽式 IPA 拟音串。"""
    if not text or not text.strip():
        return ""
    stripped = text.strip()
    if stripped.lower() in _SALOYE_IPA_LOOKUP:
        return _SALOYE_IPA_LOOKUP[stripped.lower()]

    # 先按多词词条查精确 IPA（如 Bagh Kol, Tagh Yibash, Mauy Linqiu）
    multi_sl = sorted(
        [k for k in _SALOYE_IPA_LOOKUP.keys() if " " in k],
        key=len,
        reverse=True,
    )
    if multi_sl:
        multi_re = re.compile(
            "|".join(r"\b" + re.escape(k) + r"\b" for k in multi_sl),
            flags=re.IGNORECASE,
        )
    else:
        multi_re = None

    def _convert_chunk(chunk: str) -> str:
        out = []
        for tok in _IPA_TOKEN_RE.findall(chunk):
            if tok and tok[0].isalpha():
                out.append(saloye_word_to_ipa(tok))
            else:
                out.append(tok)
        return "".join(out)

    if multi_re is None:
        return _convert_chunk(stripped)

    result_parts = []
    pos = 0
    for m in multi_re.finditer(stripped):
        s, e = m.span()
        if s > pos:
            result_parts.append(_convert_chunk(stripped[pos:s]))
        result_parts.append(_SALOYE_IPA_LOOKUP[m.group(0).lower()])
        pos = e
    if pos < len(stripped):
        result_parts.append(_convert_chunk(stripped[pos:]))
    return "".join(result_parts)


def _load_saloye_raw(file_path: str = None) -> tuple[dict[str, tuple[str, str, str]], dict[str, str]]:
    path = get_saloye_dict_path(file_path)
    if not os.path.exists(path):
        return {}, {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}, {}
    if not isinstance(raw, dict):
        return {}, {}

    parsed: list[tuple[str, str, str, str, str]] = []
    for zh, entry in raw.items():
        key = str(zh).strip()
        if not key:
            continue
        if isinstance(entry, dict):
            sl = str(entry.get("sl") or "").strip()
            src = str(entry.get("source") or "sl_lex").strip() or "sl_lex"
            ipa = str(entry.get("ipa") or "").strip()
            pos = str(entry.get("pos") or "").strip()
        elif isinstance(entry, str):
            sl = entry.strip()
            src = "sl_lex"
            ipa = ""
            pos = ""
        else:
            continue
        if sl:
            parsed.append((key, sl, src, ipa, pos))

    lexicon: dict[str, tuple[str, str, str]] = {}
    pos_map: dict[str, str] = {}
    for key, sl, src, ipa, pos in parsed:
        final_ipa = ipa if ipa else saloye_to_ipa(sl)
        lexicon[key] = (sl, src, final_ipa)
        if pos:
            pos_map[key] = pos
    return lexicon, pos_map


def load_saloye_lexicon(file_path: str = None) -> dict[str, tuple[str, str, str]]:
    """从 JSON 文件加载撒罗耶语词典。

    同时支持：
    - 结构化词条：{"海境": {"sl": "Hoikim", "source": "sl_loan", "ipa": "[hoj.ˈkim]", "pos": "prop"}}
    - 简写词条：{"海境": "Hoikim"}（默认 source="sl_lex"，自动生成宽式 IPA）
    """
    lexicon, _ = _load_saloye_raw(file_path)
    return lexicon


def get_saloye_pos(word: str) -> str:
    """查询中文词在撒罗耶语词典中的词性标签（未标注时返回空字符串）。"""
    return SALOYE_POS_LOOKUP.get(word, "")


def derive_saloye_form(root: str, kind: str) -> str:
    """按撒罗耶语轻量派生体系生成规范派生词形。

    支持 kind:
    - "plural": 名词/代词复数 -lar（Baliq -> Baliqlar）
    - "agent": 施事者名词 -pa（Jang -> Jangpa）
    - "abstract": 抽象状态名词 -i / -yi（Tarik -> Tariki, Tanha -> Tanhayi）
    - "adj": 名词派形容词 -ig（Qar -> Qarig, Saloye -> Saloyig）
    - "place": 处所/馆舍 -'xan（Kitab -> Kitab'xan）
    - "causative": 轻动词使动/动化 + kar（Tarik -> Tarik kar）
    - "adverb": 形容词向格副词化 + La（Tinch -> Tinch La）
    """
    clean = (root or "").strip()
    if not clean:
        return ""
    if kind == "plural":
        return f"{clean}lar"
    if kind == "agent":
        return f"{clean}pa"
    if kind == "abstract":
        if clean[-1].lower() in _VOWELS:
            return f"{clean}yi"
        return f"{clean}i"
    if kind == "adj":
        if clean[-1].lower() in ("a", "e"):
            return f"{clean[:-1]}ig"
        if clean[-1].lower() in ("i", "o", "u"):
            return f"{clean}yig"
        return f"{clean}ig"
    if kind == "place":
        return f"{clean}'xan"
    if kind == "causative":
        return f"{clean} kar"
    if kind == "adverb":
        return f"{clean} la"
    raise ValueError(f"未知撒罗耶语派生类型: {kind}")


# 撒语逆向还原默认优选通用词根（避免较长特指义压过核心单字词根，如 Baliq -> 城 避免“孤古城”）
_SALOYE_INVERSE_PREFERRED_SHORT = {
    "baliq", "daran", "tengri", "dar", "kemi", "pah", "qof", "ven", "kar", "bar",
}


def _pick_inverse_zh(
    low: str,
    candidates: list[tuple[str, str]] = None,
    prefer_short: bool = False,
    pos_filter: str = None,
) -> str:
    """从同一撒语词形的多个中文义项中选择最合适的译词。"""
    cands = candidates if candidates is not None else _SALOYE_INVERSE_CANDIDATES.get(low, [])
    if not cands:
        return _SALOYE_INVERSE_LEXICON.get(low, "")
    if pos_filter:
        filtered = [c for c in cands if c[1] == pos_filter]
        if filtered:
            cands = filtered
    if len(cands) == 1:
        return cands[0][0]
    # 月份优先保留带阿拉伯数字或标准中文首项（排除 01月 这类补零变体）
    non_padded = [c for c in cands if not (c[0].startswith("0") and c[0].endswith("月"))]
    if non_padded:
        cands = non_padded
    if prefer_short or low in _SALOYE_INVERSE_PREFERRED_SHORT or all(p == "prop" for _, p in cands):
        return min(cands, key=lambda x: len(x[0]))[0]
    return cands[0][0]


def reload_saloye_lexicon(file_path: str = None) -> dict[str, tuple[str, str, str]]:
    """重新从 JSON 加载撒罗耶语词典并就地刷新索引、词性表与预分词正则。"""
    global _MULTI_CHAR_KEYS, _MULTI_CHAR_RE

    loaded, pos_map = _load_saloye_raw(file_path)
    SALOYE_LEXICON.clear()
    SALOYE_LEXICON.update(loaded)
    SALOYE_POS_LOOKUP.clear()
    SALOYE_POS_LOOKUP.update(pos_map)

    _SALOYE_INVERSE_LEXICON.clear()
    _SALOYE_INVERSE_CANDIDATES.clear()
    _SALOYE_IPA_LOOKUP.clear()
    for zh, (sl, _src, ipa) in SALOYE_LEXICON.items():
        low = sl.lower()
        pos = SALOYE_POS_LOOKUP.get(zh, "")
        _SALOYE_INVERSE_CANDIDATES.setdefault(low, []).append((zh, pos))
        if low not in _SALOYE_IPA_LOOKUP and ipa:
            _SALOYE_IPA_LOOKUP[low] = ipa
    for low, cands in _SALOYE_INVERSE_CANDIDATES.items():
        _SALOYE_INVERSE_LEXICON[low] = _pick_inverse_zh(low, cands, prefer_short=False)

    _MULTI_CHAR_KEYS = sorted(
        [k for k in SALOYE_LEXICON.keys() if len(k) >= 2],
        key=len,
        reverse=True,
    )
    _MULTI_CHAR_RE = (
        re.compile("|".join(re.escape(k) for k in _MULTI_CHAR_KEYS))
        if _MULTI_CHAR_KEYS
        else None
    )
    return SALOYE_LEXICON


def _update_dicts_index_count(pack_id: str, new_count: int):
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    idx_path = os.path.join(project_root, "dicts", "index.json")
    if not os.path.exists(idx_path):
        return
    try:
        with open(idx_path, "r", encoding="utf-8") as f:
            idx = json.load(f)
        if not isinstance(idx, dict) or not isinstance(idx.get("packs"), list):
            return
        changed = False
        for pack in idx["packs"]:
            if isinstance(pack, dict) and pack.get("id") == pack_id:
                pack["count"] = new_count
                changed = True
        if changed:
            with open(idx_path, "w", encoding="utf-8") as f:
                json.dump(idx, f, ensure_ascii=False, indent=2)
                f.write("\n")
    except (OSError, json.JSONDecodeError):
        pass


def save_saloye_lexicon_entry(
    zh: str,
    sl: str,
    source: str = "sl_lex",
    pos: str = "n",
    ipa: str = "",
    file_path: str = None,
) -> dict:
    """新增或更新撒罗耶语词典词条并立即热重载生效。"""
    key = (zh or "").strip()
    val = (sl or "").strip()
    if not key or not val:
        raise ValueError("中文词条与撒罗耶语译文均不能为空")
    path = get_saloye_dict_path(file_path)
    data = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
    final_ipa = (ipa or "").strip() or saloye_to_ipa(val)
    entry = {
        "sl": val,
        "source": source if source in SALOYE_SOURCE_LABELS else "sl_lex",
        "ipa": final_ipa,
        "pos": pos if pos in SALOYE_POS_LABELS else "n",
    }
    data[key] = entry
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if file_path is None:
        _update_dicts_index_count("saloye", len(data))
        reload_saloye_lexicon()
    return entry


def delete_saloye_lexicon_entry(zh: str, file_path: str = None) -> bool:
    """从撒罗耶语词典删除指定词条并热重载。"""
    key = (zh or "").strip()
    if not key:
        return False
    path = get_saloye_dict_path(file_path)
    if not os.path.exists(path):
        return False
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or key not in data:
        return False
    del data[key]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    if file_path is None:
        _update_dicts_index_count("saloye", len(data))
        reload_saloye_lexicon()
    return True


# 模块加载时从 dicts/saloye.json 初始化内置词典与索引
reload_saloye_lexicon()


def _ipa_syllable_to_sapi_phones(syl_ipa: str) -> str:
    """将单个宽式 IPA 音节映射为 Windows SAPI5 英文音素串（如 'h oy 1 k iy m'）。"""
    stressed = "ˈ" in syl_ipa
    s = syl_ipa.replace("ˈ", "").replace("ː", "").replace("ʔ", "").strip()
    if not s:
        return ""

    phones = []
    i = 0
    n = len(s)
    # 顺序很重要：优先匹配多字符 IPA 音素
    _MULTI_IPA = (
        ("dʒ", ("jh",)),
        ("tʃ", ("ch",)),
        ("tɕ", ("ch",)),
        ("ts", ("t", "s")),
        ("o̯a", ("w", "aa")),
        ("ij", ("iy",)),
        ("ej", ("ey",)),
        ("aj", ("ay",)),
        ("oj", ("oy",)),
        ("uj", ("uw", "y")),
        ("aw", ("aw",)),
        ("ow", ("ow",)),
        ("ja", ("y", "aa")),
        ("je", ("y", "eh")),
        ("jo", ("y", "ao")),
        ("ju", ("y", "uw")),
    )
    _SINGLE_IPA = {
        "ŋ": ("ng",),
        "ʃ": ("sh",),
        "ʒ": ("zh",),
        "ɣ": ("g",),
        "ɡ": ("g",),
        "g": ("g",),
        "q": ("k",),
        "x": ("h",),
        "j": ("y",),
        "ɾ": ("r",),
        "ə": ("ax",),
        "a": ("aa",),
        "e": ("eh",),
        "i": ("iy",),
        "o": ("ao",),
        "u": ("uw",),
        "p": ("p",),
        "b": ("b",),
        "t": ("t",),
        "d": ("d",),
        "k": ("k",),
        "f": ("f",),
        "v": ("v",),
        "s": ("s",),
        "z": ("z",),
        "h": ("h",),
        "m": ("m",),
        "n": ("n",),
        "l": ("l",),
        "r": ("r",),
        "w": ("w",),
    }
    _VOWEL_PHONES = {"aa", "ae", "ah", "ao", "aw", "ax", "ay", "eh", "er", "ey", "ih", "iy", "ow", "oy", "uh", "uw"}

    while i < n:
        matched = False
        for seq, mapped in _MULTI_IPA:
            if s.startswith(seq, i):
                phones.extend(mapped)
                i += len(seq)
                matched = True
                break
        if matched:
            continue
        ch = s[i]
        if ch == "h":
            # 按 saloye_ipa.md §四：词尾/辅音前元音后的 -h 常轻读或化为拖音，且英文 SAPI5 不允许韵尾 h
            next_is_vowel = (i + 1 < n) and (s[i + 1] in "aeiouə")
            if next_is_vowel:
                phones.append("h")
            i += 1
            continue
        if ch in _SINGLE_IPA:
            phones.extend(_SINGLE_IPA[ch])
        i += 1

    if not phones:
        return ""
    if stressed:
        # SAPI5 主重音标记 1 放在该音节第一个元音音素之后
        for idx, ph in enumerate(phones):
            if ph in _VOWEL_PHONES:
                phones[idx] = f"{ph} 1"
                break
    return " ".join(phones)


_SAPI_CHUNK_RE = re.compile(r"\[[^\]]+\]|[0-9]+(?:\.[0-9]+)?|[，,。\.！!？?；;：:·]|[^\[\]，,。\.！!？?；;：:·\s]+")
_SAPI_LIGHT_IPA = {"zi", "eh", "la", "da", "jaz", "ŋots", "idʒ", "na", "ma", "owh"}


def saloye_to_sapi_xml(saloye_text: str) -> str:
    """将撒罗耶语文本转为 Windows SAPI5 韵律音素 XML（含虚词轻读、句尾降调与分级停顿）。"""
    if not saloye_text or not saloye_text.strip():
        return ""

    def _word_to_xml(ipa_word: str) -> str:
        syls = [s for s in ipa_word.split(".") if s]
        parts = []
        cur_group = []
        for idx, syl in enumerate(syls):
            starts_glottal = syl.lstrip("ˈ").startswith("ʔ")
            ends_glottal = syl.endswith("ʔ")
            phones = _ipa_syllable_to_sapi_phones(syl)
            if not phones:
                continue
            if starts_glottal and cur_group:
                parts.append(f'<pron sym="{" - ".join(cur_group)}"/>')
                parts.append('<silence msec="40"/>')
                cur_group = [phones]
            else:
                cur_group.append(phones)
            if ends_glottal and idx < len(syls) - 1:
                parts.append(f'<pron sym="{" - ".join(cur_group)}"/>')
                parts.append('<silence msec="40"/>')
                cur_group = []
        if cur_group:
            parts.append(f'<pron sym="{" - ".join(cur_group)}"/>')
        raw = " ".join(parts)
        if not raw:
            return ""
        bare = ipa_word.replace("ˈ", "").replace("ʔ", "").strip()
        if bare in _SAPI_LIGHT_IPA:
            return f'<rate absspeed="+1"><volume level="82">{raw}</volume></rate>'
        return raw

    all_line_xml = []
    for raw_line in saloye_text.splitlines():
        if not raw_line.strip():
            continue
        ipa_str = saloye_to_ipa(raw_line)
        # 拆成 (kind, content) 序列以识别句末落调词
        items: list[tuple[str, str]] = []
        for chunk in _SAPI_CHUNK_RE.findall(ipa_str):
            if chunk.startswith("[") and chunk.endswith("]"):
                inner = chunk[1:-1].strip()
                for ipa_word in inner.split():
                    w_xml = _word_to_xml(ipa_word)
                    if w_xml:
                        items.append(("word", w_xml))
            elif re.match(r"^[0-9]+(?:\.[0-9]+)?$", chunk):
                items.append(("num", chunk))
            elif chunk in ("，", ",", "·", "；", ";", "：", ":"):
                items.append(("comma", '<silence msec="140"/>'))
            elif chunk in ("。", ".", "！", "!", "？", "?"):
                items.append(("end", '<silence msec="360"/>'))

        # 对句末或行尾的最后一个实词做柔和降调收束，增强吟诵节奏感
        line_parts = []
        for idx, (kind, content) in enumerate(items):
            if kind == "word" and not content.startswith("<rate "):
                next_kind = items[idx + 1][0] if idx + 1 < len(items) else "eol"
                if next_kind in ("end", "eol"):
                    content = f'<pitch absmiddle="-2"><rate absspeed="-1">{content}</rate></pitch>'
            line_parts.append(content)
        if line_parts:
            all_line_xml.append(" ".join(line_parts))

    return ' <silence msec="460"/> '.join(all_line_xml).strip()


_NEURAL_SPECIAL_WORDS = (
    (re.compile(r"\bAminoac\b", flags=re.IGNORECASE), "Aminoash"),
    (re.compile(r"\bSt\.\s*Sophia\b", flags=re.IGNORECASE), "Sent Sofiya"),
    (re.compile(r"\bGinjUh\b", flags=re.IGNORECASE), "Ginchuh"),
    (re.compile(r"\bTUH\b"), "T U H"),
)


def saloye_to_neural_text(saloye_text: str, voice: str = "uz-UZ-SardorNeural") -> str:
    """将撒罗耶语文本适配为中亚神经语音（乌兹别克 / 阿塞拜疆 / 土耳其）的原生正字法文本。

    乌兹别克拉丁正字法与撒罗耶语几乎 1:1 同构（纯五元音 a/e/i/o/u、弹舌 r、真小舌音 q、
    擦音 x、g' [ɣ]、sh/ch/ng 与喉塞 ʼ），可最大化还原真实丝路韵律与质感。
    """
    if not saloye_text or not saloye_text.strip():
        return ""
    v = (voice or "uz-UZ-SardorNeural").lower()
    is_turk = v.startswith("tr-")
    is_azeri = v.startswith("az-")

    def _adapt_word(word: str) -> str:
        low = word.lower()
        is_cap = word[0].isupper()
        s = low
        # 先保护二合字母，避免替换冲突
        s = s.replace("zh", "\x01")
        s = s.replace("ch", "\x02")
        s = s.replace("sh", "\x03")
        s = s.replace("gh", "\x04")
        # 撒语独立 c 读 [ts]
        s = s.replace("c", "ts")
        # 撒语独立 j 读 [tɕ]，在突厥/乌兹别克语中最接近 ch/ç
        s = s.replace("j", "\x02")

        if is_turk:
            s = (
                s.replace("\x01", "c")
                .replace("\x02", "ç")
                .replace("\x03", "ş")
                .replace("\x04", "ğ")
                .replace("q", "k")
                .replace("x", "h")
                .replace("'", "-")
            )
        elif is_azeri:
            s = (
                s.replace("\x01", "c")
                .replace("\x02", "ç")
                .replace("\x03", "ş")
                .replace("\x04", "ğ")
                .replace("'", "-")
            )
        else:
            # 乌兹别克语原生拼写：zh->j, ch->ch, sh->sh, gh->g', 喉塞 ' -> ʼ (U+02BC)
            s = (
                s.replace("'", "ʼ")
                .replace("\x01", "j")
                .replace("\x02", "ch")
                .replace("\x03", "sh")
                .replace("\x04", "gʻ")
            )

        if is_cap and s:
            s = s[0].upper() + s[1:]
        return s

    out_lines = []
    for raw_line in saloye_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        for pat, repl in _NEURAL_SPECIAL_WORDS:
            line = pat.sub(repl, line)
        adapted = re.sub(r"[A-Za-z][A-Za-z']*", lambda m: _adapt_word(m.group(0)), line)
        # 补足行尾标点，让神经语音在诗句换联处自然换气停顿
        if adapted and adapted[-1] not in ".!?,;:。！？，；：":
            adapted += "."
        out_lines.append(adapted)
    return "\n".join(out_lines)


def saloye_to_speech_text(saloye_text: str) -> str:
    """跨平台回退方案（macOS / Android / gTTS）：将撒罗耶语转为英语/拉丁 TTS 易读近似拼写。"""
    if not saloye_text or not saloye_text.strip():
        return ""
    ipa_str = saloye_to_ipa(saloye_text)
    out_parts = []
    _IPA_TO_RESPELL = {
        "dʒ": "j",
        "tʃ": "ch",
        "tɕ": "ch",
        "ts": "ts",
        "o̯a": "wa",
        "ij": "ee",
        "ej": "ay",
        "aj": "ai",
        "oj": "oy",
        "uj": "ooey",
        "aw": "ow",
        "ow": "oh",
        "ja": "ya",
        "je": "ye",
        "jo": "yo",
        "ju": "yoo",
        "ŋ": "ng",
        "ʃ": "sh",
        "ʒ": "zh",
        "ɣ": "g",
        "ɡ": "g",
        "q": "k",
        "x": "h",
        "j": "y",
        "ɾ": "r",
        "ʔ": "-",
        "ˈ": "",
        "ː": "",
        ".": "-",
        "a": "ah",
        "e": "eh",
        "i": "ee",
        "o": "oh",
        "u": "oo",
    }
    _respell_re = re.compile("|".join(re.escape(k) for k in sorted(_IPA_TO_RESPELL, key=len, reverse=True)))
    for chunk in _SAPI_CHUNK_RE.findall(ipa_str):
        if chunk.startswith("[") and chunk.endswith("]"):
            s = _respell_re.sub(lambda m: _IPA_TO_RESPELL[m.group(0)], chunk[1:-1].strip())
            out_parts.append(re.sub(r"-{2,}", "-", s).strip("-"))
        else:
            out_parts.append(chunk)
    return " ".join(p for p in out_parts if p).strip()


_AGENT_SPECIAL_ZH = {
    "jang": "战士",
    "kemi": "舟子",
    "biti": "抄书人",
}


def _reverse_derived_saloye(low: str) -> tuple[str, str] | None:
    """识别撒罗耶语五大派生后缀（-lar / -pa / -ig / -'xan / -i），返回 (中文, pos)。"""
    if len(low) > 4 and low.endswith("'xan"):
        base = low[:-4]
        if base in _SALOYE_INVERSE_LEXICON:
            return f"{_SALOYE_INVERSE_LEXICON[base]}馆", "n"
    if len(low) > 4 and low.endswith("lar"):
        base = low[:-3]
        if base in _SALOYE_INVERSE_LEXICON:
            return f"{_SALOYE_INVERSE_LEXICON[base]}们", "n"
    if len(low) > 3 and low.endswith("pa"):
        base = low[:-2]
        if base in _AGENT_SPECIAL_ZH:
            return _AGENT_SPECIAL_ZH[base], "n"
        if base in _SALOYE_INVERSE_LEXICON:
            return f"{_SALOYE_INVERSE_LEXICON[base]}者", "n"
    if len(low) > 3 and low.endswith("ig"):
        cands = []
        if low.endswith("yig") and len(low) > 4:
            cands.append(low[:-3])
        stem = low[:-2]
        cands.extend([stem, stem + "e", stem + "a"])
        for base in cands:
            if base in _SALOYE_INVERSE_LEXICON:
                return f"{_SALOYE_INVERSE_LEXICON[base]}的", "adj"
    if len(low) > 3 and low.endswith("i"):
        cands = [low[:-2]] if (low.endswith("yi") and len(low) > 4) else []
        cands.append(low[:-1])
        for base in cands:
            if base in _SALOYE_INVERSE_LEXICON:
                base_zh = _SALOYE_INVERSE_LEXICON[base]
                if get_saloye_pos(base_zh) == "adj":
                    return base_zh, "n"
    return None


# --- 精确 414 合法普通话音节库与撒语第二通道逆向映射表 ---
_UMLAUT_TO_V = str.maketrans(
    {"ü": "v", "ǖ": "v", "ǘ": "v", "ǚ": "v", "ǜ": "v", "Ü": "v", "Ǖ": "v", "Ǘ": "v", "Ǚ": "v", "Ǜ": "v"}
)
# 针对正字法缩合产生的少量双义音节，按现代汉语常用度微调首选权重（如 lao > liao, dao > diao, luo > lou > lo）
_MANDARIN_SYL_FREQ_BOOST = {
    "lao": 80,
    "dao": 50,
    "bao": 40,
    "mao": 40,
    "nao": 40,
    "pao": 30,
    "tao": 30,
    "huo": 50,
    "luo": 80,
    "you": 100,
    "mo": 60,
    "po": 40,
    "fo": 40,
    "ou": 40,
}


def _build_mandarin_syllable_tables():
    counts: collections.Counter[str] = collections.Counter()
    for cp, raw in pinyin_dict.items():
        if 0x4E00 <= cp <= 0x9FFF:
            for item in raw.split(","):
                cleaned = item.strip().translate(_UMLAUT_TO_V)
                nfd = unicodedata.normalize("NFD", cleaned)
                syl = "".join(c for c in nfd if not unicodedata.combining(c)).lower()
                if syl and syl.isalpha() and any(v in syl for v in "aeiouv"):
                    counts[syl] += 1
    weights = {syl: cnt + _MANDARIN_SYL_FREQ_BOOST.get(syl, 0) for syl, cnt in counts.items()}
    init_inv: dict[str, list[str]] = collections.defaultdict(list)
    mid_inv: dict[str, list[str]] = collections.defaultdict(list)
    for syl in sorted(weights.keys(), key=lambda s: (-weights[s], s)):
        init_inv[_transform_reversed_syllable(syl, is_word_initial=True)].append(syl)
        mid_inv[_transform_reversed_syllable(syl, is_word_initial=False)].append(syl)
    return frozenset(weights.keys()), weights, dict(init_inv), dict(mid_inv)


_MANDARIN_SYLLABLES, _MANDARIN_SYL_WEIGHT, _SL_INIT_SYL_INV, _SL_MID_SYL_INV = (
    _build_mandarin_syllable_tables()
)
_PURE_NUMERIC_RE = re.compile(r"^[0-9]+(?:[.,:/\-–—~][0-9]+)*$")


def is_valid_mandarin_pinyin(text: str) -> bool:
    """判断纯字母串是否能完整切分为合法普通话拼音音节序列（用于区分倒写拼音与英文专名）。"""
    if not text:
        return False
    low = text.lower()
    if not low.isalpha():
        return False
    n = len(low)
    dp = [False] * (n + 1)
    dp[0] = True
    for i in range(n):
        if not dp[i]:
            continue
        for j in range(i + 1, min(n, i + 6) + 1):
            if low[i:j] in _MANDARIN_SYLLABLES:
                dp[j] = True
    return dp[n]


def _dp_reverse_saloye_oov_syllables(token: str) -> tuple[list[str], int] | None:
    """用精确 414 合法拼音音节逆映射表对撒罗耶语归正词做 DP 音节切分与还原。

    返回 (正常语序的无调拼音音节列表, 撇号规则不一致次数)；若无法合法切分则返回 None（视为外源专名/借词）。
    """
    low = token.lower()
    if not low or not all(ch.isalpha() or ch == "'" for ch in low):
        return None
    segs = [p for p in low.split("'") if p]
    if not segs:
        return None

    all_py: list[str] = []
    total_apos_mismatch = 0
    for seg_idx, seg in enumerate(segs):
        n = len(seg)
        dp: list[tuple[tuple[int, int, int], list[tuple[str, str]]] | None] = [None] * (n + 1)
        dp[0] = ((0, 0, 0), [])
        for i in range(n):
            if dp[i] is None:
                continue
            cur_pen, cur_list = dp[i]
            table = _SL_INIT_SYL_INV if (seg_idx == 0 and i == 0) else _SL_MID_SYL_INV
            for j in range(i + 1, min(n, i + 8) + 1):
                piece = seg[i:j]
                cands = table.get(piece)
                if not cands:
                    continue
                best_py = cands[0]
                apos_mismatch = 1 if (cur_list and _needs_apostrophe(cur_list[-1][0], piece)) else 0
                new_pen = (
                    cur_pen[0] + apos_mismatch,
                    cur_pen[1] + 1,
                    cur_pen[2] - _MANDARIN_SYL_WEIGHT.get(best_py, 0),
                )
                if dp[j] is None or new_pen < dp[j][0]:
                    dp[j] = (new_pen, cur_list + [(piece, best_py)])
        if dp[n] is None:
            return None
        total_apos_mismatch += dp[n][0][0]
        all_py.extend(py for _, py in dp[n][1])

    return list(reversed(all_py)), total_apos_mismatch


def _dp_reverse_saloye_oov(token: str) -> tuple[str, int] | None:
    """用精确 414 合法拼音音节逆映射表对撒罗耶语归正词做 DP 音节切分与还原，返回 (拼合拼音, 撇号不一致次数)。"""
    parsed = _dp_reverse_saloye_oov_syllables(token)
    if parsed is None:
        return None
    syls, total_apos_mismatch = parsed
    return "".join(syls), total_apos_mismatch


def _is_preserved_non_saloye_token(token: str) -> bool:
    """判断是否为数字、时间、编号、文件扩展名或全大写缩写等不应反转的原子词块。"""
    if not token:
        return True
    if _PURE_NUMERIC_RE.match(token) or _SALOYE_ATOMIC_RE.fullmatch(token):
        return True
    if len(token) >= 2 and token.isupper() and token.isalpha():
        return True
    if not any(ch.isalpha() for ch in token):
        return True
    return False


def reverse_saloye_token(token: str, inverse_custom: dict = None) -> str:
    """将单个撒罗耶语词逆向还原为中文词典原文、派生词中文、精确拼音或原样保留外源专名/数字。"""
    if _is_preserved_non_saloye_token(token):
        return token
    low = token.lower()
    if inverse_custom and low in inverse_custom:
        return inverse_custom[low]
    if low in _SALOYE_INVERSE_LEXICON:
        return _SALOYE_INVERSE_LEXICON[low]
    derived = _reverse_derived_saloye(low)
    if derived is not None:
        return derived[0]

    parsed = _dp_reverse_saloye_oov(token)
    if parsed is not None:
        restored_py, apos_mismatch = parsed
        # 首字母大写且存在 >=2 处撇号规则违背的多音节词大概率是外源专名（如未收录地名），保留原貌
        if not (token[0].isupper() and apos_mismatch >= 2):
            return restored_py

    # 无法切分为合法普通话倒写音节的外源专名/英文借词（如 Kroran、Python、Visit）保留原貌
    return token


def _dedup_keep_order(items: list[str], limit: int = 5) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
            if len(out) >= limit:
                break
    return out


def get_saloye_inverse_info(
    token: str,
    inverse_custom: dict = None,
    top_k: int = 5,
    pinyin_to_hanzi: bool = True,
) -> dict:
    """获取单个撒罗耶语词逆向解析的详细信息（含来源层、词性、宽式 IPA/拼音与 Top-K 候选译词）。"""
    if _PUNCT_ONLY_RE.match(token):
        return {
            "word": token,
            "pinyin": "-",
            "result": token,
            "source": "punct",
            "pos": "",
            "pos_label": "",
            "candidates": [token],
            "syllables": None,
        }

    low = token.lower()
    if inverse_custom and low in inverse_custom:
        zh = inverse_custom[low]
        pos = get_saloye_pos(zh)
        return {
            "word": token,
            "pinyin": saloye_to_ipa(token),
            "result": zh,
            "source": "dict",
            "pos": pos,
            "pos_label": SALOYE_POS_LABELS.get(pos, ""),
            "candidates": [zh],
            "syllables": None,
        }

    if _is_preserved_non_saloye_token(token):
        return {
            "word": token,
            "pinyin": "-",
            "result": token,
            "source": "ascii",
            "pos": "",
            "pos_label": "",
            "candidates": [token],
            "syllables": None,
        }

    if low in _SALOYE_INVERSE_LEXICON:
        primary = _SALOYE_INVERSE_LEXICON[low]
        raw_cands = [
            zh
            for zh, _ in _SALOYE_INVERSE_CANDIDATES.get(low, [(primary, "")])
            if not (zh.startswith("0") and zh.endswith("月"))
        ]
        cands = _dedup_keep_order([primary] + raw_cands, limit=top_k)
        lex_entry = SALOYE_LEXICON.get(primary)
        src = lex_entry[1] if lex_entry else "sl_lex"
        ipa = lex_entry[2] if lex_entry else saloye_to_ipa(token)
        pos = get_saloye_pos(primary)
        return {
            "word": token,
            "pinyin": ipa,
            "result": primary,
            "source": src,
            "pos": pos,
            "pos_label": SALOYE_POS_LABELS.get(pos, ""),
            "candidates": cands,
            "syllables": None,
        }

    derived = _reverse_derived_saloye(low)
    if derived is not None:
        zh, pos = derived
        alt_derived = [zh]
        if len(low) > 4 and low.endswith("lar") and low[:-3] in _SALOYE_INVERSE_CANDIDATES:
            for base_zh, _ in _SALOYE_INVERSE_CANDIDATES[low[:-3]]:
                alt_derived.append(f"{base_zh}们")
        elif len(low) > 4 and low.endswith("'xan") and low[:-4] in _SALOYE_INVERSE_CANDIDATES:
            for base_zh, _ in _SALOYE_INVERSE_CANDIDATES[low[:-4]]:
                alt_derived.append(f"{base_zh}馆")
        elif len(low) > 3 and low.endswith("pa") and low[:-2] in _SALOYE_INVERSE_CANDIDATES:
            for base_zh, _ in _SALOYE_INVERSE_CANDIDATES[low[:-2]]:
                alt_derived.append(f"{base_zh}者")
        return {
            "word": token,
            "pinyin": saloye_to_ipa(token),
            "result": zh,
            "source": "sl_derived",
            "pos": pos,
            "pos_label": SALOYE_POS_LABELS.get(pos, ""),
            "candidates": _dedup_keep_order(alt_derived, limit=top_k),
            "syllables": None,
        }

    parsed = _dp_reverse_saloye_oov_syllables(token)
    if parsed is not None and not (token[0].isupper() and parsed[1] >= 2):
        syls = parsed[0]
        py_str = "".join(syls)
        ipa = saloye_to_ipa(token)
        if pinyin_to_hanzi:
            from .p2c import pinyin_to_hanzi_candidates

            p2c_cands = pinyin_to_hanzi_candidates(py_str, explicit_syls=syls, top_k=top_k)
            cands = _dedup_keep_order([w for w, _, _ in p2c_cands] + [py_str], limit=top_k)
            return {
                "word": token,
                "pinyin": f"{ipa} · {py_str}",
                "result": cands[0],
                "source": "p2c",
                "pos": "",
                "pos_label": "",
                "candidates": cands,
                "syllables": syls,
            }
        return {
            "word": token,
            "pinyin": f"{ipa} · {py_str}",
            "result": py_str,
            "source": "sl_rule",
            "pos": "",
            "pos_label": "",
            "candidates": [py_str],
            "syllables": syls,
        }

    return {
        "word": token,
        "pinyin": saloye_to_ipa(token) if any(ch.isalpha() for ch in token) else "-",
        "result": token,
        "source": "ascii",
        "pos": "prop" if token and token[0].isupper() else "",
        "pos_label": SALOYE_POS_LABELS["prop"] if token and token[0].isupper() else "",
        "candidates": [token],
        "syllables": None,
    }


_SL_LOC_POST = {"steng", "vog", "nang", "berun", "pesh", "pas", "kanar"}
_SL_CASE_POST = {"yiaz", "ngoc", "yizh", "la"}
_SL_ASPECT_POST = {"zin", "xah", "yiazngezh"}
_SL_NEG_WORDS = {"na", "ma"}
_SL_ADV_WORDS = {"hargiz", "kyang", "har", "song"}
# 严格不及物动词黑名单：其余动词在 SOV/OV 句式中均可接受左侧宾语并翻转为汉语 VO
_SL_INTRANSITIVE_VERBS = {
    "vuch", "tush", "bab", "skeh", "shi", "kel", "yan", "qon", "yori", "shikast",
}
_COMP_MODIFIER_SL_SET = frozenset(sl.lower() for sl, _ in _COMP_MODIFIERS.values())
_COMP_NOUN_SL_SET = frozenset(sl.lower() for sl, _ in _COMP_NOUNS.values())
_GEO_HEAD_SL_SET = frozenset({"zong", "baliq", "duvar", "tagh", "kol", "manar", "bagh", "darya", "chu"})
_ANIMATE_NOUN_SL_SET = frozenset({"kishi", "ner", "bilga", "qonuq", "shah", "vustad"})


def restore_saloye_clause(
    tokens: list[str],
    inverse_custom: dict = None,
    reverse_word_order: bool = True,
    bracket_swapper=None,
    pinyin_to_hanzi: bool = False,
) -> list[str]:
    """将撒罗耶语分句按词性与语法结构还原为自然语序的中文（同时兼容 OVS 与诗体 SOV）。"""
    if not tokens:
        return []

    # 记录 OOV 撒语词经精确 DP 切分出的普通话音节列表（供后续 P2C 无边界歧义解码）
    oov_syls_map: dict[str, list[str]] = {}
    oov_pred_map: dict[str, tuple[str, str, list[str] | None]] = {}

    # Step 0: 词项分类（带上下文跨词性消歧与外源专名/数字保护）
    # 四元组：(zh, role, low, flags)
    raw_items: list[tuple[str, str, str, frozenset[str]]] = []
    for tok in tokens:
        if _PUNCT_ONLY_RE.match(tok):
            raw_items.append((tok, "punct", tok, frozenset()))
            continue
        low = tok.lower()
        if inverse_custom and low in inverse_custom:
            zh = inverse_custom[low]
            pos = get_saloye_pos(zh) or "n"
            flags = frozenset({"prop"}) if pos == "prop" else frozenset()
            raw_items.append((zh, pos if pos in ("pron", "v", "adj", "num") else "n", low, flags))
            continue
        if _is_preserved_non_saloye_token(tok):
            role = "num" if _PURE_NUMERIC_RE.match(tok) else "n"
            raw_items.append((tok, role, low, frozenset({"atomic"})))
            continue
        if low in _SALOYE_INVERSE_LEXICON:
            zh = _SALOYE_INVERSE_LEXICON[low]
            pos = get_saloye_pos(zh) or "n"
        else:
            derived = _reverse_derived_saloye(low)
            if derived is not None:
                zh, pos = derived
                dflags = {"derived"}
                if low.endswith("pa") or (
                    low.endswith("lar") and low[:-3] in _ANIMATE_NOUN_SL_SET
                ):
                    dflags.add("animate")
                raw_items.append((zh, "adj" if pos == "adj" else "n", low, frozenset(dflags)))
                continue
            parsed = _dp_reverse_saloye_oov_syllables(tok)
            if parsed is not None and not (tok[0].isupper() and parsed[1] >= 2):
                syls = parsed[0]
                restored = "".join(syls)
                oov_syls_map[low] = syls
                raw_items.append((restored, "other", low, frozenset({"oov"})))
            elif tok[0].isupper():
                raw_items.append((tok, "n", low, frozenset({"prop", "foreign"})))
            else:
                raw_items.append((tok, "other", low, frozenset({"foreign"})))
            continue

        if low == "hagar":
            raw_items.append((zh, "conj", low, frozenset()))
        elif low == "zi":
            raw_items.append((zh, "zi", low, frozenset()))
        elif low in ("eh", "ouh"):
            raw_items.append((zh, "coord", low, frozenset()))
        elif low == "kar":
            raw_items.append((zh, "kar", low, frozenset()))
        elif low == "da":
            raw_items.append((zh, "clause_conj", low, frozenset()))
        elif low in _SL_LOC_POST:
            raw_items.append((zh, "loc_post", low, frozenset()))
        elif low in _SL_CASE_POST:
            raw_items.append((zh, "case_post", low, frozenset()))
        elif low in _SL_ASPECT_POST:
            raw_items.append((zh, "aspect", low, frozenset()))
        elif low in _SL_NEG_WORDS:
            raw_items.append((zh, "neg", low, frozenset()))
        elif low in _SL_ADV_WORDS:
            raw_items.append((zh, "adv", low, frozenset()))
        elif pos == "pron":
            raw_items.append((zh, "pron", low, frozenset({"animate"})))
        elif pos == "v":
            raw_items.append((zh, "v", low, frozenset()))
        elif pos == "adj":
            raw_items.append((zh, "adj", low, frozenset()))
        elif pos == "num":
            raw_items.append((zh, "num", low, frozenset()))
        elif pos in ("n", "prop", "phr"):
            nflags = set()
            if pos == "prop":
                nflags.add("prop")
            if pos == "phr":
                nflags.add("phr")
            if low in _ANIMATE_NOUN_SL_SET:
                nflags.add("animate")
            if " " in low:
                nflags.add("multi")
            raw_items.append((zh, "n", low, frozenset(nflags)))
        else:
            raw_items.append((zh, "other", low, frozenset()))

    # 上下文跨词性消歧（如 bar: 有[v] vs 全部[num]）
    items: list[tuple[str, str, str, frozenset[str]]] = []
    has_other_verb = any(r in ("v", "kar") and lw != "bar" for _, r, lw, _ in raw_items)
    for idx, (zh, role, low, flags) in enumerate(raw_items):
        if low == "bar":
            prev_is_noun = idx > 0 and raw_items[idx - 1][1] in ("n", "pron")
            prev_is_mod = idx > 0 and raw_items[idx - 1][1] in ("neg", "adv")
            next_is_aspect = idx + 1 < len(raw_items) and raw_items[idx + 1][1] in ("aspect", "clause_conj")
            if has_other_verb and prev_is_noun and not prev_is_mod and not next_is_aspect and idx < len(raw_items) - 1:
                items.append(("全部", "num", low, flags))
            else:
                items.append(("有", "v", low, flags))
        else:
            items.append((zh, role, low, flags))

    def _short_form(zh: str, low: str, flags: frozenset[str]) -> str:
        if "compound" in flags or "derived" in flags or "multi" in flags or "atomic" in flags or "foreign" in flags:
            return zh
        short = _pick_inverse_zh(low, prefer_short=True)
        return short or zh

    # Step 1: 归并 Adj + kar (使动动词)、Adj + La (副词) 与相邻数词（如 Ni Hazar -> 二千）
    step1: list[tuple[str, str, str, frozenset[str]]] = []
    i = 0
    while i < len(items):
        zh, role, low, flags = items[i]
        if role == "adj" and i + 1 < len(items) and items[i + 1][1] == "kar":
            adj_s = _short_form(zh, low, flags)
            step1.append((f"使{adj_s}", "v", "kar", frozenset()))
            i += 2
            continue
        if role == "adj" and i + 1 < len(items) and items[i + 1][2] == "la":
            step1.append((f"{zh}地", "adv", f"{low}_la", frozenset()))
            i += 2
            continue
        if role == "num" and i + 1 < len(items) and items[i + 1][1] == "num":
            step1.append((f"{zh}{items[i + 1][0]}", "num", f"{low} {items[i + 1][2]}", frozenset({"compound"})))
            i += 2
            continue
        step1.append((zh, role, low, flags))
        i += 1

    # Step 2a: 归并中心语前置名词短语（Head + Mod 链，兼容 adj / prop / num / 词根定语名词）
    # 先支持三词链 Head(地理/建筑) + Head2(n) + Mod(adj/mod_root)，如 Zong Duvar Qash -> 玉门关
    step2_pre: list[tuple[str, str, str, frozenset[str]]] = []
    i = 0
    while i < len(step1):
        zh, role, low, flags = step1[i]
        if (
            role == "n"
            and low in _GEO_HEAD_SL_SET
            and "compound" not in flags
            and i + 2 < len(step1)
            and step1[i + 1][1] == "n"
            and step1[i + 1][2] in _COMP_NOUN_SL_SET
            and "compound" not in step1[i + 1][3]
            and (
                step1[i + 2][1] == "adj"
                or (step1[i + 2][1] == "n" and step1[i + 2][2] in _COMP_MODIFIER_SL_SET)
            )
        ):
            h1 = _short_form(zh, low, flags)
            h2 = _short_form(step1[i + 1][0], step1[i + 1][2], step1[i + 1][3])
            m = _short_form(step1[i + 2][0], step1[i + 2][2], step1[i + 2][3])
            step2_pre.append((f"{m}{h2}{h1}", "n", low, frozenset({"compound", "has_adj"})))
            i += 3
            continue
        step2_pre.append((zh, role, low, flags))
        i += 1

    step2a: list[tuple[str, str, str, frozenset[str]]] = []
    i = 0
    while i < len(step2_pre):
        zh, role, low, flags = step2_pre[i]
        if role == "n" and "phr" not in flags:
            cur_zh = zh
            cur_low = low
            cur_flags = set(flags)
            j = i + 1
            while j < len(step2_pre):
                m_zh, m_role, m_low, m_flags = step2_pre[j]
                can_merge = False
                is_adj_like = False
                if m_role == "adj" and "has_adj" not in cur_flags:
                    can_merge = True
                    is_adj_like = True
                elif m_role == "num" and "has_num" not in cur_flags and "derived" not in cur_flags:
                    can_merge = True
                    cur_flags.add("has_num")
                elif (
                    m_role == "n"
                    and "prop" in m_flags
                    and "prop" not in cur_flags
                    and "foreign" not in m_flags
                    and "has_prop" not in cur_flags
                ):
                    can_merge = True
                    cur_flags.add("has_prop")
                elif (
                    m_role == "n"
                    and cur_low in _COMP_NOUN_SL_SET
                    and m_low in _COMP_MODIFIER_SL_SET
                    and "compound" not in cur_flags
                    and "derived" not in cur_flags
                    and "animate" not in cur_flags
                    and "multi" not in cur_flags
                    and "multi" not in m_flags
                    and "derived" not in m_flags
                    and m_low != cur_low
                ):
                    # 避免把 SOV 里的“主语 + 宾语(紧接动词)”误合并（如 Bulut Qara Baliq Bas 已靠 compound 拦截）
                    can_merge = True
                if not can_merge:
                    break
                head_text = _short_form(cur_zh, cur_low, frozenset(cur_flags))
                mod_text = (
                    m_zh
                    if (m_role == "num" or "prop" in m_flags or "derived" in m_flags)
                    else _short_form(m_zh, m_low, m_flags)
                )
                cur_zh = f"{mod_text}{head_text}"
                cur_flags.add("compound")
                if is_adj_like:
                    cur_flags.add("has_adj")
                j += 1
            step2a.append((cur_zh, "n", cur_low, frozenset(cur_flags)))
            i = j
            continue
        step2a.append((zh, role, low, flags))
        i += 1

    # Step 2b: 迭代归并属格 NP1 + zi + NP2 (含 NP2 为并列短语 NP2a eh NP2b) -> NP2之NP1
    step2 = list(step2a)
    changed = True
    while changed:
        changed = False
        nxt: list[tuple[str, str, str, frozenset[str]]] = []
        i = 0
        while i < len(step2):
            zh, role, low, flags = step2[i]
            if (
                role == "n"
                and i + 2 < len(step2)
                and step2[i + 1][1] == "zi"
                and step2[i + 2][1] in ("n", "adj", "pron")
            ):
                # 若 zi 右侧紧接并列结构 NP2a eh/ouh NP2b（如 Shahr zi Tagh eh Hav），一并吸纳
                if (
                    i + 4 < len(step2)
                    and step2[i + 3][1] == "coord"
                    and step2[i + 4][1] in ("n", "adj", "pron")
                ):
                    mod_zh = f"{step2[i + 2][0]}{step2[i + 3][0]}{step2[i + 4][0]}"
                    nxt.append((f"{mod_zh}之{zh}", "n", low, frozenset({"compound"})))
                    i += 5
                else:
                    nxt.append((f"{step2[i + 2][0]}之{zh}", "n", low, frozenset({"compound"})))
                    i += 3
                changed = True
                continue
            nxt.append((zh, role, low, flags))
            i += 1
        step2 = nxt

    # Step 3: 归并后置词短语（NP + loc_post + case_post / NP + case_post / NP + loc_post）
    step3: list[tuple[str, str, str, frozenset[str]]] = []
    i = 0
    while i < len(step2):
        zh, role, low, flags = step2[i]
        if (
            role in ("n", "pron")
            and i + 2 < len(step2)
            and step2[i + 1][1] == "loc_post"
            and step2[i + 2][1] == "case_post"
        ):
            step3.append((f"{step2[i + 2][0]}{zh}{step2[i + 1][0]}", "pp", low, frozenset()))
            i += 3
            continue
        if role in ("n", "pron") and i + 1 < len(step2) and step2[i + 1][1] == "case_post":
            step3.append((f"{step2[i + 1][0]}{zh}", "pp", low, frozenset()))
            i += 2
            continue
        if role in ("n", "pron") and i + 1 < len(step2) and step2[i + 1][1] == "loc_post":
            step3.append((f"{zh}{step2[i + 1][0]}", "pp", low, frozenset()))
            i += 2
            continue
        step3.append((zh, role, low, flags))
        i += 1

    # Step 4: 归并谓语块 [adv] + [neg] + v + [aspect]（da 独立作句末分句连词，不混入体貌前缀）
    units: list[tuple[str, str, str, frozenset[str]]] = []
    i = 0
    while i < len(step3):
        zh, role, low, flags = step3[i]
        j = i
        advs = []
        negs = []
        while j < len(step3) and step3[j][1] == "adv":
            advs.append(step3[j][0])
            j += 1
        while j < len(step3) and step3[j][1] == "neg":
            negs.append(step3[j][0])
            j += 1
        if j < len(step3) and (
            step3[j][1] in ("v", "kar")
            or (
                step3[j][1] == "other"
                and j + 1 < len(step3)
                and step3[j + 1][1] == "aspect"
            )
        ):
            v_zh, v_role, v_low, v_flags = step3[j]
            j += 1
            aspects = []
            while j < len(step3) and step3[j][1] == "aspect":
                aspects.append(step3[j][0])
                j += 1
            prefix = "".join(advs) + "".join(aspects) + "".join(negs)
            pred_text = f"{prefix}{v_zh}"
            if "oov" in v_flags:
                oov_pred_map[pred_text] = (prefix, v_zh, oov_syls_map.get(v_low))
            units.append((pred_text, "pred", v_low, v_flags))
            i = j
            continue
        units.append((zh, role, low, flags))
        i += 1

    def _finalize_units(final_units: list[tuple[str, str, str, frozenset[str]]], swap_punct: bool = False) -> list[str]:
        if not pinyin_to_hanzi:
            out_plain = []
            for text_u, role_u, _, _ in final_units:
                if swap_punct and role_u == "punct" and bracket_swapper is not None:
                    out_plain.append(bracket_swapper(text_u))
                else:
                    out_plain.append(text_u)
            return out_plain

        from .p2c import decode_clause_with_anchors

        _ROLE_POS_HINT = {
            "pron": "r",
            "pred": "v",
            "v": "v",
            "adj": "a",
            "adv": "d",
            "neg": "d",
            "num": "m",
            "zi": "u",
            "coord": "c",
            "pp": "p",
            "n": "n",
        }
        p2c_items: list[dict] = []
        for text_u, role_u, low_u, flags_u in final_units:
            if role_u == "punct":
                p_txt = bracket_swapper(text_u) if (swap_punct and bracket_swapper is not None) else text_u
                p2c_items.append({"text": p_txt, "kind": "literal"})
            elif "atomic" in flags_u or "foreign" in flags_u:
                p2c_items.append({"text": text_u, "kind": "literal"})
            elif text_u in oov_pred_map:
                pref, stem_py, syls = oov_pred_map[text_u]
                p2c_items.append(
                    {
                        "text": stem_py,
                        "kind": "prefixed_pinyin",
                        "prefix": pref,
                        "syllables": syls,
                        "pos_hint": "v",
                    }
                )
            elif "oov" in flags_u:
                p2c_items.append(
                    {
                        "text": text_u,
                        "kind": "pinyin",
                        "syllables": oov_syls_map.get(low_u),
                    }
                )
            elif _HANZI_RE.search(text_u):
                p2c_items.append(
                    {
                        "text": text_u,
                        "kind": "anchor",
                        "pos_hint": _ROLE_POS_HINT.get(role_u, ""),
                    }
                )
            else:
                p2c_items.append({"text": text_u, "kind": "literal"})
        return decode_clause_with_anchors(p2c_items)

    if not reverse_word_order or len(units) <= 1:
        return _finalize_units(units, swap_punct=False)

    # Step 5: 判断句式为 SOV 还是 OVS（剥离句末分句连词 da 后判断）
    trailing_conjs: list[tuple[str, str, str, frozenset[str]]] = []
    core_units = list(units)
    while core_units and core_units[-1][1] == "clause_conj":
        trailing_conjs.insert(0, core_units.pop())

    if not core_units:
        return _finalize_units(units, swap_punct=False)

    has_pred = any(u[1] == "pred" for u in core_units)
    # 1. 句首为条件连词(若)、句尾为谓语(SOV/OV)、或无谓语且状语前置主语不在末位(如 Qum Sarigh yiaz Jang Bak)
    is_sov = (
        core_units[0][1] == "conj"
        or core_units[-1][1] == "pred"
        or (not has_pred and core_units[0][1] == "pp" and core_units[-1][1] != "pron")
    )
    if is_sov:
        if core_units[-1][1] == "pred" and len(core_units) >= 2:
            pred_text, _, pred_low, _ = core_units[-1]
            prev_text, prev_role, _, prev_flags = core_units[-2]
            is_transitive = pred_low not in _SL_INTRANSITIVE_VERBS
            # 及物谓语前为非施事/非代词名词（或虽有施事主语更靠前，紧邻宾语为普通名词）时翻转为汉语 VO
            if prev_role in ("n", "other") and is_transitive:
                if "animate" not in prev_flags or len(core_units) >= 3:
                    reordered = core_units[:-2] + [core_units[-1], core_units[-2]] + trailing_conjs
                    return _finalize_units(reordered, swap_punct=False)
        return _finalize_units(core_units + trailing_conjs, swap_punct=False)

    # 标准 OVS：倒序各短语块，同时翻转成对括号
    rev_units = list(reversed(core_units)) + trailing_conjs
    return _finalize_units(rev_units, swap_punct=True)


# AM -> SL 常见专名与既定词直映表（供阿米诺斯语直接转撒罗耶语使用）
_AM_TO_SL_DIRECT = {
    "haimgim": "Hoikim",
    "haigim": "Hoikim",
    "aminoac": "Aminoac",
    "ibash": "Yibash",
    "saloye": "Saloye",
    "ginjuh": "GinjUh",
    "jonsteigh": "Jonsteigh",
    "cherndu": "ChernDu",
    "pavlov": "Pavlov",
    "suhyi": "Shuyeh",
    "uy": "eh",
    "nas": "som",
    "ihsoaix": "Hurs",
    "oaibid": "Dimbiu",
    "naitiab": "Ri",
    "uwaix": "Hei",
    "ey": "Ey",
    "ougoait": "Yog'ait",
    "naujnahz": "Nauj'nazh",
    "iazgnehz": "yiazngezh",
    "gnehcur": "Ngech'ur",
    "gniynauh": "ngiymauh",
    "gnohzeynaf": "Ngozh'ey'naf",
    "ihzgnehc": "Izhcherg",
    "ut": "Yot",
    "idnep": "yinnep",
    "naixuoynam": "Miax'ouyman",
    "uoynam": "voyman",
    "naiquwgnef": "Miaq'uvngef",
    "uwgnef": "Yu'ngef",
    "ul": "Yl",
    "naiqgnix": "miaqngix",
    "gnahzij": "Ngazh'ij",
    "ulum": "Ylum",
    "icgnidehs": "Yic'ngid'esh",
    "ouh": "ouh",
    "uruhs": "yur'ush",
    "gnokad": "Ngok'ad",
    "oaipnay": "Yoap'nay",
    "oaipnaux": "Yoap'mauq",
    "naluy": "Yol'uy",
    "eyehz": "Yeyezh",
    "niyad": "niy'ad",
    "gnitnaz": "Ngit'naz",
    "uxij": "Vux'yij",
    "iuhsgnaij": "yush'ngaij",
    "uliab": "Vuliab",
    "ujoamgnef": "Vujoam'ngef",
    "ihsey": "yish'ey",
    "naungnehz": "Maun'ngezh",
    "ouhnay": "Hatar",
    "ouhgned": "Hatar",
    "nulud": "Kemi",
    "iamnahs": "Tagh",
    "oaimnehs": "Bagh",
}

_AM_TOKEN_SPLIT_RE = re.compile(
    r"……|\.\.\.|[A-Za-z0-9']+|[，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"‘’—·\-]+|\s+|[^\s]+"
)


def aminoac_to_saloye(text: str, custom_dict: dict = None) -> str:
    """将阿米诺斯语（含古韵/音韵/无声调）直接归正并词源映射为撒罗耶语。"""
    if not text or not text.strip():
        return ""

    inverse_custom = {
        str(v).strip().lower(): str(k)
        for k, v in (custom_dict or {}).items()
        if str(v).strip()
    }

    def _convert_am_token(tok: str) -> str:
        if tok == "……":
            return "..."
        if not any(ch.isalpha() for ch in tok):
            return tok

        # 先去声调符号与数字标调得到无调阿语词干
        plain = re.sub(r"[1-5]", "", _strip_accents_lower(tok))
        if not plain:
            return tok
        was_cap = tok[0].isupper()

        if plain in inverse_custom:
            zh = inverse_custom[plain]
            if zh in SALOYE_LEXICON:
                res = SALOYE_LEXICON[zh][0]
                return res[0].upper() + res[1:] if was_cap and res else res

        if plain in _AM_TO_SL_DIRECT:
            res = _AM_TO_SL_DIRECT[plain]
            return res[0].upper() + res[1:] if was_cap and res and not res[0].isupper() else res

        # 通用规则归正：二合字母 + w→v + 三元音缩合 + 词首三分起音
        res = (
            plain.replace("gn", "ng")
            .replace("hz", "zh")
            .replace("hc", "ch")
            .replace("hs", "sh")
            .replace("w", "v")
        )
        # 倒写词首 nau- 若对应 -uan 韵母（常见于 naug/nauh/naun/naux/naul/naud/nauhz）
        if re.match(r"^nau(?:g|h|n|x|l|d|ch|sh|zh|j|k|m|q|s|t|y|z)\b", res):
            res = "m" + res[1:]
        if res and res[0] in _VOWELS:
            if res.startswith("iu"):
                res = "yu" + res[2:]
            elif res[0] in ("i", "e"):
                res = "y" + res
            elif res[0] in ("u", "o"):
                matched = False
                for prefix, repl in _ROUNDED_ONSET_CONTRACTIONS:
                    if res.startswith(prefix):
                        res = repl + res[len(prefix) :]
                        matched = True
                        break
                if not matched:
                    res = "v" + res
            elif res[0] == "a":
                res = "h" + res
        res = res.replace("oai", "oa").replace("ouy", "oy").replace("uoy", "oy")
        if was_cap and res:
            res = res[0].upper() + res[1:]
        return res

    lines = []
    for line in text.splitlines():
        if not line.strip():
            lines.append("")
            continue
        out = "".join(_convert_am_token(tok) for tok in _AM_TOKEN_SPLIT_RE.findall(line))
        lines.append(out)
    return "\n".join(lines)


def saloye_to_aminoac(
    text: str, tone_style, custom_dict: dict = None, options: dict = None
) -> str:
    """将撒罗耶语转换为指定声调风格的阿米诺斯语（词典词反查中文再转阿语，其余规则去归正）。"""
    if not text or not text.strip():
        return ""
    from .translate import (
        _PUNCT_ONLY_RE,
        _capitalize_sentences,
        _join_tokens_smart,
        _normalize_options,
        _tokenize_saloye_reverse,
        _translate_token,
    )

    opts = _normalize_options(options)
    active_dict = custom_dict or {}
    inverse_custom = {
        str(v).strip().lower(): str(k)
        for k, v in active_dict.items()
        if str(v).strip()
    }

    def _convert_line(line: str) -> str:
        tokens = _tokenize_saloye_reverse(line.strip())
        out_tokens = []
        for tok in tokens:
            low = tok.lower()
            if _PUNCT_ONLY_RE.match(tok):
                out_tokens.append("……" if tok == "..." else tok)
            elif low in inverse_custom:
                zh = inverse_custom[low]
                out_tokens.append(
                    _translate_token(zh, tone_style, active_dict, keep_ascii=opts["keep_ascii"])
                )
            elif low in _SALOYE_INVERSE_LEXICON:
                zh = _SALOYE_INVERSE_LEXICON[low]
                out_tokens.append(
                    _translate_token(zh, tone_style, active_dict, keep_ascii=opts["keep_ascii"])
                )
            else:
                # 未入库撒语词：还原为近似拼音后再倒序为阿米诺斯语
                py = reverse_saloye_token(tok, inverse_custom)
                out_tokens.append(py[::-1])
        joined = _join_tokens_smart(out_tokens)
        if opts.get("auto_capitalize") and joined:
            joined = _capitalize_sentences(joined)
        return joined

    return "\n".join(_convert_line(line) if line.strip() else "" for line in text.splitlines())

