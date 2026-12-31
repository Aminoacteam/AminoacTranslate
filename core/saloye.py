"""撒罗耶语（Saloye / SL）翻译引擎、内置词典、宽式 IPA 拟音与逆向还原模块。

规则与词库同步自 saloye_ipa.md 与 saloye_dict.md：
- 默认 OVS 倒装语序（对齐 AM 槽位），名词短语中心语前置；
- 历时层累内置词典（古波斯 / 古突厥 / 古藏层 / 隋唐古词 / 阿拉伯层 / 俄统专名 / 已定型撒语词）；
- 未收录词走正字法归正：gn/hz/hc/hs → ng/zh/ch/sh、-uan 唇音同化 → mau-、w → v、
  前/圆唇/开口低元音起音三分法（y-/v-/h-）、三元音缩合与撇号 `'` 分音、…… → ...；
- 自动生成宽式 IPA 拟音（[saloye_ipa.md §四]）。
"""
import json
import os
import re
import sys
import unicodedata

import jieba
from pypinyin import Style, pinyin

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

# 反向查找表：撒语词（小写） -> 首选中文 / 精确宽式 IPA
_SALOYE_INVERSE_LEXICON: dict[str, str] = {}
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
            and _infer_token_pos(clean_words[i + 1]) == "v"
            and clean_words[i + 2] == "了"
        ):
            units.append(f"{_tr(clean_words[i + 1])} zin")
            i += 3
            continue

        # 5. 动词 + 了 -> V zin（如 来了 -> kel zin）
        if i + 1 < n and _infer_token_pos(w) == "v" and clean_words[i + 1] == "了":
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


def reload_saloye_lexicon(file_path: str = None) -> dict[str, tuple[str, str, str]]:
    """重新从 JSON 加载撒罗耶语词典并就地刷新索引、词性表与预分词正则。"""
    global _MULTI_CHAR_KEYS, _MULTI_CHAR_RE

    loaded, pos_map = _load_saloye_raw(file_path)
    SALOYE_LEXICON.clear()
    SALOYE_LEXICON.update(loaded)
    SALOYE_POS_LOOKUP.clear()
    SALOYE_POS_LOOKUP.update(pos_map)

    _SALOYE_INVERSE_LEXICON.clear()
    _SALOYE_IPA_LOOKUP.clear()
    for zh, (sl, _src, ipa) in SALOYE_LEXICON.items():
        low = sl.lower()
        if low not in _SALOYE_INVERSE_LEXICON:
            _SALOYE_INVERSE_LEXICON[low] = zh
        if low not in _SALOYE_IPA_LOOKUP and ipa:
            _SALOYE_IPA_LOOKUP[low] = ipa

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
                return _SALOYE_INVERSE_LEXICON[base], "n"
    return None


def reverse_saloye_token(token: str, inverse_custom: dict = None) -> str:
    """将单个撒罗耶语词逆向还原为中文词典原文、派生词中文或近似正常顺序拼音。"""
    low = token.lower()
    if inverse_custom and low in inverse_custom:
        return inverse_custom[low]
    if low in _SALOYE_INVERSE_LEXICON:
        return _SALOYE_INVERSE_LEXICON[low]
    derived = _reverse_derived_saloye(low)
    if derived is not None:
        return derived[0]

    # 规则推导逆向还原：逐音节还原起音、唇音同化与二合字母后倒序
    parts = [p for p in low.split("'") if p]
    if not parts:
        return low
    restored_syllables = []
    for idx, part in enumerate(parts):
        s = part
        if idx == 0:
            if s.startswith("yush"):
                s = "iush" + s[4:]
            elif s.startswith("yuc"):
                s = "iuc" + s[3:]
            elif s.startswith("yi") and len(s) >= 3:
                s = s[1:]
            elif s.startswith("ye") and len(s) >= 3:
                s = s[1:]
            elif s.startswith("voh"):
                s = "ouh" + s[3:]
            elif s.startswith("vol"):
                s = "oul" + s[3:]
            elif s.startswith("voy"):
                s = "ouy" + s[3:]
            elif s.startswith("vo") and len(s) >= 3:
                s = "uo" + s[2:]
            elif s.startswith("v") and len(s) >= 2 and s[1] in ("u", "o"):
                s = s[1:]
            elif s.startswith("h") and len(s) >= 2 and s[1] == "a":
                s = s[1:]
        if s.startswith("mau"):
            s = "n" + s[1:]
        s = (
            s.replace("ng", "gn")
            .replace("zh", "hz")
            .replace("ch", "hc")
            .replace("sh", "hs")
        )
        restored_syllables.append(s[::-1])
    return "".join(reversed(restored_syllables))


_SL_LOC_POST = {"steng", "vog", "nang", "berun", "pesh", "pas", "kanar"}
_SL_CASE_POST = {"yiaz", "ngoc", "yizh", "la"}
_SL_ASPECT_POST = {"zin", "xah", "da", "yiazngezh"}
_SL_NEG_WORDS = {"na", "ma"}
_SL_ADV_WORDS = {"hargiz", "kyang", "har", "song"}
_SL_TRANSITIVE_VERBS = {
    "hach", "yich", "xur", "biti", "voqu", "dran", "ven", "kor", "bas",
    "tesh", "kar", "qur", "xar", "hal", "min", "nyan", "zer", "goy", "bil", "tab", "tol",
}


def restore_saloye_clause(
    tokens: list[str],
    inverse_custom: dict = None,
    reverse_word_order: bool = True,
    bracket_swapper=None,
) -> list[str]:
    """将撒罗耶语分句按词性与语法结构还原为自然语序的中文（同时兼容 OVS 与诗体 SOV）。"""
    if not tokens:
        return []

    def _classify(tok: str) -> tuple[str, str, str]:
        if _PUNCT_ONLY_RE.match(tok):
            return tok, "punct", tok
        low = tok.lower()
        if inverse_custom and low in inverse_custom:
            zh = inverse_custom[low]
            return zh, get_saloye_pos(zh) or "n", low
        if low in _SALOYE_INVERSE_LEXICON:
            zh = _SALOYE_INVERSE_LEXICON[low]
            pos = get_saloye_pos(zh) or "n"
        else:
            derived = _reverse_derived_saloye(low)
            if derived is not None:
                zh, pos = derived
            else:
                return reverse_saloye_token(tok, inverse_custom), "other", low

        if low == "hagar":
            return zh, "conj", low
        if low == "zi":
            return zh, "zi", low
        if low == "eh":
            return zh, "eh", low
        if low == "kar":
            return zh, "kar", low
        if low in _SL_LOC_POST:
            return zh, "loc_post", low
        if low in _SL_CASE_POST:
            return zh, "case_post", low
        if low in _SL_ASPECT_POST:
            return zh, "aspect", low
        if low in _SL_NEG_WORDS:
            return zh, "neg", low
        if low in _SL_ADV_WORDS:
            return zh, "adv", low
        if pos == "pron":
            return zh, "pron", low
        if pos == "v":
            return zh, "v", low
        if pos == "adj":
            return zh, "adj", low
        if pos in ("n", "prop", "phr", "num"):
            return zh, "n", low
        return zh, "other", low

    items = [_classify(t) for t in tokens]

    # Step 1: 先归并 Adj + kar (使动动词) 与 Adj + La (副词)
    step1: list[tuple[str, str, str]] = []
    i = 0
    while i < len(items):
        zh, role, low = items[i]
        if role == "adj" and i + 1 < len(items) and items[i + 1][1] == "kar":
            step1.append((f"使{zh}", "v", "kar"))
            i += 2
            continue
        if role == "adj" and i + 1 < len(items) and items[i + 1][2] == "la":
            step1.append((f"{zh}地", "adv", f"{low}_la"))
            i += 2
            continue
        step1.append((zh, role, low))
        i += 1

    # Step 2: 归并中心语前置名词短语（Head + zi + Mod / Head + Adj / Head + Prop）
    step2: list[tuple[str, str, str]] = []
    i = 0
    while i < len(step1):
        zh, role, low = step1[i]
        # Head + zi + Mod -> Mod之Head
        if (
            role == "n"
            and i + 2 < len(step1)
            and step1[i + 1][1] == "zi"
            and step1[i + 2][1] in ("n", "adj", "pron")
        ):
            step2.append((f"{step1[i + 2][0]}之{zh}", "n", low))
            i += 3
            continue
        # Head(n) + Mod(adj/prop/num) -> ModHead（如 Baliq Shuyeh -> 术伊古城, Shah Saloyig -> 撒罗耶的王）
        if (
            role == "n"
            and i + 1 < len(step1)
            and step1[i + 1][1] in ("adj", "n")
            and (
                step1[i + 1][1] == "adj"
                or get_saloye_pos(step1[i + 1][0]) in ("prop", "num")
            )
        ):
            mod_zh = step1[i + 1][0]
            step2.append((f"{mod_zh}{zh}", "n", low))
            i += 2
            continue
        step2.append((zh, role, low))
        i += 1

    # Step 3: 归并后置词短语（NP + loc_post + case_post / NP + case_post / NP + loc_post）
    step3: list[tuple[str, str, str]] = []
    i = 0
    while i < len(step2):
        zh, role, low = step2[i]
        if (
            role in ("n", "pron")
            and i + 2 < len(step2)
            and step2[i + 1][1] == "loc_post"
            and step2[i + 2][1] == "case_post"
        ):
            step3.append((f"{step2[i + 2][0]}{zh}{step2[i + 1][0]}", "pp", low))
            i += 3
            continue
        if role in ("n", "pron") and i + 1 < len(step2) and step2[i + 1][1] == "case_post":
            step3.append((f"{step2[i + 1][0]}{zh}", "pp", low))
            i += 2
            continue
        if role in ("n", "pron") and i + 1 < len(step2) and step2[i + 1][1] == "loc_post":
            step3.append((f"{zh}{step2[i + 1][0]}", "pp", low))
            i += 2
            continue
        step3.append((zh, role, low))
        i += 1

    # Step 4: 归并谓语块 [adv] + [neg] + v + [aspect]
    units: list[tuple[str, str, str]] = []
    i = 0
    while i < len(step3):
        zh, role, low = step3[i]
        # 检查从 i 开始是否构成谓语块
        j = i
        advs = []
        negs = []
        while j < len(step3) and step3[j][1] == "adv":
            advs.append(step3[j][0])
            j += 1
        while j < len(step3) and step3[j][1] == "neg":
            negs.append(step3[j][0])
            j += 1
        if j < len(step3) and step3[j][1] in ("v", "kar"):
            v_zh, _, v_low = step3[j]
            j += 1
            aspects = []
            while j < len(step3) and step3[j][1] == "aspect":
                aspects.append(step3[j][0])
                j += 1
            # 汉语自然顺序：副词 + 体貌(已/将/便) + 否定 + 动词
            prefix = "".join(advs) + "".join(aspects) + "".join(negs)
            pred_text = f"{prefix}{v_zh}"
            units.append((pred_text, "pred", v_low))
            i = j
            continue
        units.append((zh, role, low))
        i += 1

    if not reverse_word_order or len(units) <= 1:
        return [u[0] for u in units]

    # Step 5: 判断句式为 SOV 还是 OVS
    # 若句首是连词(若) 或 句尾是谓语(SOV/OV 句式)，保持主语/状语在前，仅对及物宾动翻转为 VO
    is_sov = units[0][1] == "conj" or units[-1][1] == "pred"
    if is_sov:
        if units[-1][1] == "pred" and len(units) >= 2:
            pred_text, _, pred_low = units[-1]
            prev_text, prev_role, _ = units[-2]
            if prev_role == "n" and pred_low in _SL_TRANSITIVE_VERBS:
                reordered = units[:-2] + [units[-1], units[-2]]
                return [u[0] for u in reordered]
        return [u[0] for u in units]

    # 标准 OVS：倒序各短语块，同时翻转成对括号
    rev_units = list(reversed(units))
    out = []
    for text_u, role_u, _ in rev_units:
        if role_u == "punct" and bracket_swapper is not None:
            out.append(bracket_swapper(text_u))
        else:
            out.append(text_u)
    return out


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

