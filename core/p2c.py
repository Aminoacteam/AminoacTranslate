"""离线「拼音 → 汉字（P2C）」解码引擎（纯标准库 + 已内置 jieba/pypinyin，零额外依赖）。

核心特性：
1. 延迟构建 + marshal v2 本地缓存：仅在首次触发拼音转汉字时加载，不影响应用启动速度；
2. 声调感知双索引：兼容古韵（Style.TONE）、音韵（Style.TONE2/TONE3）与无声调（Style.NORMAL），
   带调模式利用声调唯一约束同时消解音节切分歧义（如 xī'ān vs xiān）与同音字歧义；
3. 字符级音节 DAG + 词格 DP：直接枚举合法音节切分路径并结合词频、内部词性转移打分；
4. 句级词典锚点约束 Viterbi：把撒语/阿语已命中的词典词作为确定性锚点，结合相邻搭配词频
   （如 jin+天→今天、天+qi→天气、不+cuo→不错、木+桌上→木桌）与词性二元转移联合消歧。
"""
import collections
import hashlib
import json
import marshal
import math
import os
import re
import sys
import tempfile
import threading

import jieba
from pypinyin.phrases_dict import phrases_dict
from pypinyin.pinyin_dict import pinyin_dict

from .saloye import _MANDARIN_SYLLABLES

_CACHE_SCHEMA_VERSION = "p2c_v1"
_INDEX_LOCK = threading.Lock()
_INDEX_READY = False

# 全局延迟加载的索引数据
_CHAR_PRIMARY: dict[str, tuple[str, str]] = {}
_CHAR_ALL: dict[str, list[tuple[str, str]]] = {}
_PLAIN_TOP: dict[str, list[tuple[str, int, str]]] = {}
_TONED_TOP: dict[str, list[tuple[str, int, str]]] = {}
_WORD_FREQ: dict[str, tuple[int, str]] = {}
_LOG_TOTAL: float = 18.0

_TONE_VOWEL_MAP = {
    "ā": ("a", "1"), "á": ("a", "2"), "ǎ": ("a", "3"), "à": ("a", "4"),
    "ē": ("e", "1"), "é": ("e", "2"), "ě": ("e", "3"), "è": ("e", "4"),
    "ī": ("i", "1"), "í": ("i", "2"), "ǐ": ("i", "3"), "ì": ("i", "4"),
    "ō": ("o", "1"), "ó": ("o", "2"), "ǒ": ("o", "3"), "ò": ("o", "4"),
    "ū": ("u", "1"), "ú": ("u", "2"), "ǔ": ("u", "3"), "ù": ("u", "4"),
    "ǖ": ("v", "1"), "ǘ": ("v", "2"), "ǚ": ("v", "3"), "ǜ": ("v", "4"),
    "ü": ("v", "0"),
}

# 现代汉语常见多音字（次读音仅适度衰减，其余单字生僻古音大幅衰减防止压过常用字如“最 cuo > 错”）
_MODERN_POLYPHONES = frozenset(
    "的得地了着和还为长行重发好看只没觉数处传调空度解间分难干应当中将种相朝少更便落率省差参弹藏血给都乐吧吗呢啊模背教系划切转量倒正兴称观露结假漂据会要过说读校盛强供挑降散"
)
_EXPLICIT_ADV = frozenset("很最太真都也就才还再又已将不没别极挺更只刚")
_EXPLICIT_MODAL = frozenset("吧吗呢啊呀哦啦嘛哇咯")

# 补充少量 jieba dict.txt 缺失的高频现代汉语功能组合词（如“这是”）
_EXTRA_HIGH_FREQ_WORDS: tuple[tuple[str, int, str, str], ...] = (
    ("这是", 35000, "r", "zhe4'shi4"),
    ("那是", 18000, "r", "na4'shi4"),
    ("我是", 16000, "r", "wo3'shi4"),
    ("你是", 14000, "r", "ni3'shi4"),
    ("他是", 14000, "r", "ta1'shi4"),
    ("她是", 9000, "r", "ta1'shi4"),
    ("唱得", 1800, "ud", "chang4'de0"),
    ("说得", 3200, "ud", "shuo1'de0"),
    ("做得", 2800, "ud", "zuo4'de0"),
    ("跑得", 1800, "ud", "pao3'de0"),
    ("写得", 2200, "ud", "xie3'de0"),
    ("看得", 2600, "ud", "kan4'de0"),
    ("走得", 1800, "ud", "zou3'de0"),
)

# 汉语粗粒度词性二元转移加权表（软加分，不强行覆盖悬殊词频）
_POS_TRANS: dict[tuple[str, str], float] = {
    ("r", "d"): 1.4,
    ("r", "v"): 1.1,
    ("r", "uj"): 1.1,
    ("d", "v"): 1.4,
    ("d", "a"): 1.6,
    ("d", "d"): 0.6,
    ("a", "uj"): 1.4,
    ("a", "uv"): 1.8,
    ("a", "n"): 1.1,
    ("uj", "n"): 1.4,
    ("uj", "s"): 1.1,
    ("uj", "a"): 0.6,
    ("u", "n"): 1.3,
    ("u", "s"): 1.0,
    ("uv", "v"): 2.4,
    ("v", "ud"): 2.0,
    ("ud", "a"): 1.8,
    ("ud", "d"): 1.6,
    ("v", "ul"): 1.6,
    ("v", "n"): 1.1,
    ("v", "s"): 1.0,
    ("v", "r"): 0.9,
    ("v", "m"): 0.9,
    ("p", "n"): 1.3,
    ("p", "s"): 1.3,
    ("p", "r"): 1.0,
    ("p", "ns"): 1.3,
    ("m", "q"): 2.0,
    ("m", "n"): 1.1,
    ("q", "n"): 1.5,
    ("n", "f"): 1.3,
    ("n", "v"): 0.7,
    ("n", "uj"): 1.0,
    ("n", "u"): 1.0,
    ("s", "v"): 0.9,
    ("t", "n"): 0.9,
    ("t", "r"): 0.8,
    ("t", "v"): 0.7,
}

_PUNCT_ONLY_RE = re.compile(
    r"^[\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”\"'‘’—…·\-]+$"
)
_OPEN_BRACKETS = set("（([【{《〈「『“‘")
_CLOSE_OR_CJK_PUNCT = set("，。！？；：、）)】}》〉」』”’—…·")
_HANZI_RE = re.compile(r"[\u4e00-\u9fff]")


def _parse_toned_syl(raw_syl: str) -> tuple[str, str]:
    tone = "0"
    out = []
    for ch in raw_syl.lower():
        if ch in _TONE_VOWEL_MAP:
            base, t = _TONE_VOWEL_MAP[ch]
            out.append(base)
            if t != "0":
                tone = t
        elif "a" <= ch <= "z":
            out.append(ch)
        elif ch in "12345":
            tone = "0" if ch == "5" else ch
    return "".join(out), tone


def _coarse_pos(word: str, raw_pos: str) -> str:
    if len(word) == 1:
        if word in _EXPLICIT_ADV:
            return "d"
        if word in _EXPLICIT_MODAL:
            return "y"
        if word == "的":
            return "uj"
        if word == "地":
            return "uv"
        if word == "得":
            return "ud"
        if word in ("了", "着", "过"):
            return "ul"
        if word == "之":
            return "u"
    if not raw_pos:
        return "n"
    if raw_pos in ("uj", "ud", "uv", "ul", "y", "d", "r", "p", "c", "m", "q", "f", "s", "t"):
        return raw_pos
    if raw_pos.startswith("v"):
        return "v"
    if raw_pos.startswith(("a", "b")):
        return "a"
    if raw_pos == "nr":
        return "nr"
    if raw_pos == "ns":
        return "ns"
    if raw_pos.startswith("n"):
        return "n"
    if raw_pos in ("u", "uz", "ug"):
        return "u"
    return raw_pos[0]


def _build_char_tables():
    char_primary: dict[str, tuple[str, str]] = {}
    char_all: dict[str, list[tuple[str, str]]] = {}
    for cp, raw in pinyin_dict.items():
        if 0x4E00 <= cp <= 0x9FFF:
            readings = []
            seen = set()
            for item in raw.split(","):
                s, t = _parse_toned_syl(item.strip())
                if s and (s, t) not in seen:
                    seen.add((s, t))
                    readings.append((s, t))
            if readings:
                ch = chr(cp)
                char_primary[ch] = readings[0]
                char_all[ch] = readings
    return char_primary, char_all


def _iter_domain_chinese_words() -> list[str]:
    """收集项目内置词典（aminoac.json / saloye.json）中的中文词条，赋予领域词频。"""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates_roots = [project_root]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates_roots.append(meipass)
    if getattr(sys, "frozen", False):
        candidates_roots.append(os.path.dirname(sys.executable))

    words: list[str] = []
    seen: set[str] = set()
    for fname in ("aminoac.json", "saloye.json"):
        for root in candidates_roots:
            fpath = os.path.join(root, "dicts", fname)
            if not os.path.exists(fpath):
                continue
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    for k in data.keys():
                        w = str(k).strip()
                        if 2 <= len(w) <= 6 and w not in seen and all("\u4e00" <= c <= "\u9fff" for c in w):
                            seen.add(w)
                            words.append(w)
            except (OSError, json.JSONDecodeError):
                pass
            break
    return words


def _get_cache_path(dict_path: str) -> str:
    try:
        stat = os.stat(dict_path)
        sig = f"{_CACHE_SCHEMA_VERSION}:{dict_path}:{stat.st_size}:{int(stat.st_mtime)}"
    except OSError:
        sig = f"{_CACHE_SCHEMA_VERSION}:{dict_path}"
    digest = hashlib.md5(sig.encode("utf-8")).hexdigest()[:12]
    return os.path.join(tempfile.gettempdir(), f"aminoac_p2c_{digest}.marshal")


def _build_index_from_jieba(dict_path: str, char_primary: dict, char_all: dict):
    plain_idx: dict[str, dict[str, tuple[int, str]]] = collections.defaultdict(dict)
    toned_idx: dict[str, dict[str, tuple[int, str]]] = collections.defaultdict(dict)
    word_freq: dict[str, tuple[int, str]] = {}
    total_freq = 0

    def _add_multi_word(w: str, freq: int, cpos: str, explicit_toned: str = None):
        nonlocal total_freq
        if w not in word_freq or freq > word_freq[w][0]:
            word_freq[w] = (freq, cpos)
        total_freq += freq
        if explicit_toned:
            parts_t = explicit_toned.split("'")
            pairs = [_parse_toned_syl(p) for p in parts_t]
        else:
            phr = phrases_dict.get(w)
            if phr and len(phr) == len(w):
                pairs = [_parse_toned_syl(p[0]) for p in phr]
            else:
                pairs = [char_primary[ch] for ch in w]
        p_key = "'".join(p[0] for p in pairs)
        t_key = "'".join(f"{p[0]}{p[1]}" for p in pairs)
        prev = plain_idx[p_key].get(w)
        if prev is None or freq > prev[0]:
            plain_idx[p_key][w] = (freq, cpos)
        prev_t = toned_idx[t_key].get(w)
        if prev_t is None or freq > prev_t[0]:
            toned_idx[t_key][w] = (freq, cpos)

    with open(dict_path, "r", encoding="utf-8") as f:
        for line in f:
            parts = line.split()
            if len(parts) < 2:
                continue
            w = parts[0]
            wlen = len(w)
            if wlen > 6:
                continue
            try:
                freq = int(parts[1])
            except ValueError:
                continue
            raw_pos = parts[2] if len(parts) >= 3 else ""
            if wlen >= 3 and freq < 5:
                continue
            if wlen == 2 and freq < 3:
                continue
            if not all(ch in char_primary for ch in w):
                continue
            cpos = _coarse_pos(w, raw_pos)
            if wlen == 1:
                word_freq[w] = (freq, cpos)
                total_freq += freq
                is_poly = w in _MODERN_POLYPHONES
                for idx_r, (ps, tn) in enumerate(char_all[w]):
                    if idx_r == 0:
                        eff = freq
                    elif is_poly:
                        eff = max(1, freq // 5)
                    else:
                        eff = max(1, freq // 120)
                    prev = plain_idx[ps].get(w)
                    if prev is None or eff > prev[0]:
                        plain_idx[ps][w] = (eff, cpos)
                    tk = f"{ps}{tn}"
                    prev_t = toned_idx[tk].get(w)
                    if prev_t is None or eff > prev_t[0]:
                        toned_idx[tk][w] = (eff, cpos)
            else:
                _add_multi_word(w, freq, cpos)

    # 补充高频现代汉语功能组合词（如“这是”“唱得”）
    for w, freq, cpos, explicit_toned in _EXTRA_HIGH_FREQ_WORDS:
        if all(ch in char_primary for ch in w):
            _add_multi_word(w, freq, cpos, explicit_toned=explicit_toned)

    # 补充领域词条（如“海境”“静湖”“撒罗耶”“阿米诺斯”），赋予适度领域词频
    for w in _iter_domain_chinese_words():
        if all(ch in char_primary for ch in w):
            existing = word_freq.get(w)
            boost_freq = max(existing[0], 320) if existing else 320
            cpos = existing[1] if existing else "n"
            _add_multi_word(w, boost_freq, cpos)

    plain_top = {
        k: sorted([(w, fr, ps) for w, (fr, ps) in d.items()], key=lambda x: -x[1])[
            : (22 if "'" not in k else 8)
        ]
        for k, d in plain_idx.items()
    }
    toned_top = {
        k: sorted([(w, fr, ps) for w, (fr, ps) in d.items()], key=lambda x: -x[1])[
            : (22 if "'" not in k else 8)
        ]
        for k, d in toned_idx.items()
    }
    log_total = math.log(total_freq + 1.0)
    return plain_top, toned_top, word_freq, log_total


def ensure_p2c_loaded() -> None:
    """线程安全地延迟加载（或从本地 marshal v2 缓存恢复）P2C 词频索引。"""
    global _INDEX_READY, _LOG_TOTAL
    if _INDEX_READY:
        return
    with _INDEX_LOCK:
        if _INDEX_READY:
            return
        char_primary, char_all = _build_char_tables()
        _CHAR_PRIMARY.update(char_primary)
        _CHAR_ALL.update(char_all)

        dict_file = jieba.get_dict_file()
        dict_path = getattr(dict_file, "name", "")
        try:
            dict_file.close()
        except Exception:
            pass

        cache_path = _get_cache_path(dict_path) if dict_path else ""
        loaded = None
        if cache_path and os.path.exists(cache_path):
            try:
                with open(cache_path, "rb") as f:
                    loaded = marshal.load(f)
                if not (isinstance(loaded, tuple) and len(loaded) == 4):
                    loaded = None
            except Exception:
                loaded = None

        if loaded is None:
            loaded = _build_index_from_jieba(dict_path, _CHAR_PRIMARY, _CHAR_ALL)
            if cache_path:
                try:
                    tmp_path = f"{cache_path}.{os.getpid()}.tmp"
                    with open(tmp_path, "wb") as f:
                        marshal.dump(loaded, f, 2)
                    os.replace(tmp_path, cache_path)
                except OSError:
                    pass

        plain_top, toned_top, word_freq, log_total = loaded
        _PLAIN_TOP.update(plain_top)
        _TONED_TOP.update(toned_top)
        _WORD_FREQ.update(word_freq)
        _LOG_TOTAL = float(log_total)
        _INDEX_READY = True


def _parse_input_chars_and_tones(raw: str) -> tuple[str, list[str], bool]:
    chars: list[str] = []
    tones: list[str] = []
    has_tone = False
    for ch in raw.lower():
        if ch in _TONE_VOWEL_MAP:
            base, t = _TONE_VOWEL_MAP[ch]
            chars.append(base)
            tones.append(t)
            if t != "0":
                has_tone = True
        elif "a" <= ch <= "z":
            chars.append(ch)
            tones.append("0")
        elif ch in "12345":
            t = "0" if ch == "5" else ch
            if tones:
                tones[-1] = t
            if t != "0":
                has_tone = True
    return "".join(chars), tones, has_tone


def _lookup_span(
    syl_pairs: list[tuple[str, str]], has_tone: bool
) -> list[tuple[str, str, float]]:
    n = len(syl_pairs)
    p_key = "'".join(s for s, _ in syl_pairs)
    # 负对数概率 + 音节数惩罚 + 切词边界惩罚：自然偏向更完整的长词和合法音节切分
    syl_cost = -1.8 * n - 2.0
    results: dict[str, tuple[str, str, float]] = {}

    if has_tone and any(t != "0" for _, t in syl_pairs):
        t_key = "'".join(f"{s}{t}" for s, t in syl_pairs)
        for w, fr, ps in _TONED_TOP.get(t_key, ()):
            lp = math.log(fr + 0.5) - _LOG_TOTAL + syl_cost
            results[w] = (w, ps, lp)
        for w, fr, ps in _PLAIN_TOP.get(p_key, ()):
            if w in results:
                continue
            phr = phrases_dict.get(w)
            if phr and len(phr) == n:
                w_tones = [_parse_toned_syl(p[0])[1] for p in phr]
            else:
                w_tones = [_CHAR_PRIMARY[c][1] for c in w]
            mismatch = 0
            for (s_in, t_in), t_w in zip(syl_pairs, w_tones):
                if t_in != "0":
                    if n == 1 and any(s == s_in and t == t_in for s, t in _CHAR_ALL.get(w, ())):
                        continue
                    if t_w != "0" and t_in != t_w:
                        mismatch += 1
            lp = math.log(fr + 0.5) - _LOG_TOTAL + syl_cost - mismatch * 6.5 - (0.8 if mismatch == 0 else 0.0)
            results[w] = (w, ps, lp)
    else:
        for w, fr, ps in _PLAIN_TOP.get(p_key, ()):
            lp = math.log(fr + 0.5) - _LOG_TOTAL + syl_cost
            results[w] = (w, ps, lp)

    return sorted(results.values(), key=lambda x: -x[2])


def _decode_syllable_seq(
    syl_pairs: list[tuple[str, str]],
    has_tone: bool,
    top_k: int = 6,
    pos_hint: str = None,
) -> list[tuple[str, str, float]]:
    m = len(syl_pairs)
    dp: list[list[tuple[str, str, float]]] = [[] for _ in range(m + 1)]
    dp[0] = [("", "", 0.0)]

    for i in range(m):
        if not dp[i]:
            continue
        for span in range(1, min(6, m - i) + 1):
            cands = _lookup_span(syl_pairs[i : i + span], has_tone)[:top_k]
            if not cands:
                continue
            for prev_txt, prev_pos, prev_sc in dp[i]:
                for w, ps, w_sc in cands:
                    bonus = _POS_TRANS.get((prev_pos, ps), 0.0) if prev_pos else 0.0
                    if pos_hint and i == 0 and i + span == m and ps == pos_hint:
                        bonus += 3.5
                    if ps == "nr":
                        bonus -= 0.35
                    dp[i + span].append((prev_txt + w, ps, prev_sc + w_sc + bonus))
        if i + 1 <= m and dp[i + 1]:
            best: dict[str, tuple[str, str, float]] = {}
            for txt, ps, sc in dp[i + 1]:
                if txt not in best or sc > best[txt][2]:
                    best[txt] = (txt, ps, sc)
            dp[i + 1] = sorted(best.values(), key=lambda x: -x[2])[:top_k]

    if not dp[m]:
        return [("".join(s for s, _ in syl_pairs), "other", 0.0)]
    best_final: dict[str, tuple[str, str, float]] = {}
    for txt, ps, sc in dp[m]:
        if txt not in best_final or sc > best_final[txt][2]:
            best_final[txt] = (txt, ps, sc)
    return sorted(best_final.values(), key=lambda x: -x[2])[:top_k]


def _decode_dag(
    chars: str,
    tones: list[str],
    has_tone: bool,
    top_k: int,
    pos_hint: str,
    raw_py: str,
) -> list[tuple[str, str, float]]:
    n = len(chars)
    edges: list[list[tuple[int, str, str]]] = [[] for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, min(n, i + 6) + 1):
            s = chars[i:j]
            if s in _MANDARIN_SYLLABLES:
                nz = [t for t in tones[i:j] if t != "0"]
                if len(nz) <= 1:
                    edges[i].append((j, s, nz[0] if nz else "0"))

    dp: list[list[tuple[str, str, float]]] = [[] for _ in range(n + 1)]
    dp[0] = [("", "", 0.0)]

    for i in range(n):
        if not dp[i]:
            continue
        # 枚举以字符位置 i 开头、长度 1..4 音节（单长词最多 6 音节仅在显式音节模式下启用，此处 4 音节覆盖绝大部分成语）
        stack: list[tuple[int, list[tuple[str, str]]]] = [(i, [])]
        span_paths: list[tuple[int, list[tuple[str, str]]]] = []
        while stack:
            pos_c, path = stack.pop()
            if path:
                span_paths.append((pos_c, path))
            if len(path) < 4 and pos_c < n:
                for nxt_c, syl, tn in edges[pos_c]:
                    stack.append((nxt_c, path + [(syl, tn)]))

        for end_c, syl_path in span_paths:
            cands = _lookup_span(syl_path, has_tone)[:top_k]
            if not cands:
                continue
            for prev_txt, prev_pos, prev_sc in dp[i]:
                for w, ps, w_sc in cands:
                    bonus = _POS_TRANS.get((prev_pos, ps), 0.0) if prev_pos else 0.0
                    if pos_hint and i == 0 and end_c == n and ps == pos_hint:
                        bonus += 3.5
                    if ps == "nr":
                        bonus -= 0.35
                    dp[end_c].append((prev_txt + w, ps, prev_sc + w_sc + bonus))

        if i + 1 <= n and dp[i + 1]:
            best: dict[str, tuple[str, str, float]] = {}
            for txt, ps, sc in dp[i + 1]:
                if txt not in best or sc > best[txt][2]:
                    best[txt] = (txt, ps, sc)
            dp[i + 1] = sorted(best.values(), key=lambda x: -x[2])[:top_k]

    if not dp[n]:
        return [(raw_py, "other", 0.0)]
    best_final: dict[str, tuple[str, str, float]] = {}
    for txt, ps, sc in dp[n]:
        if txt not in best_final or sc > best_final[txt][2]:
            best_final[txt] = (txt, ps, sc)
    return sorted(best_final.values(), key=lambda x: -x[2])[:top_k]


def pinyin_to_hanzi_candidates(
    raw_pinyin: str,
    explicit_syls: list[str] = None,
    pos_hint: str = None,
    top_k: int = 6,
) -> list[tuple[str, str, float]]:
    """将单个拼音串（支持古韵/音韵/无声调或显式音节列表）解码为 Top-K (汉字, 词性, 分数) 候选。"""
    if not raw_pinyin:
        return [("", "other", 0.0)]
    ensure_p2c_loaded()

    if explicit_syls:
        if all(s in _MANDARIN_SYLLABLES for s in explicit_syls):
            syl_pairs = [(s, "0") for s in explicit_syls]
            return _decode_syllable_seq(syl_pairs, has_tone=False, top_k=top_k, pos_hint=pos_hint)

    # 若含显式撇号分音（如 xi'an、fang'an），优先按撇号切分为精确音节
    if "'" in raw_pinyin:
        raw_segs = [seg for seg in raw_pinyin.split("'") if seg]
        parsed_syls: list[tuple[str, str]] = []
        any_tone = False
        all_valid = bool(raw_segs)
        for seg in raw_segs:
            sc, st, ht = _parse_input_chars_and_tones(seg)
            nz = [t for t in st if t != "0"]
            if sc in _MANDARIN_SYLLABLES and len(nz) <= 1:
                parsed_syls.append((sc, nz[0] if nz else "0"))
                any_tone = any_tone or ht
            else:
                all_valid = False
                break
        if all_valid:
            return _decode_syllable_seq(parsed_syls, has_tone=any_tone, top_k=top_k, pos_hint=pos_hint)

    chars, tones, has_tone = _parse_input_chars_and_tones(raw_pinyin)
    if not chars or not chars.isalpha():
        return [(raw_pinyin, "other", 0.0)]
    return _decode_dag(chars, tones, has_tone, top_k, pos_hint, raw_pinyin)


def pinyin_to_hanzi(
    raw_pinyin: str,
    explicit_syls: list[str] = None,
    pos_hint: str = None,
) -> str:
    """将单个拼音串解码为最优中文汉字。"""
    return pinyin_to_hanzi_candidates(
        raw_pinyin, explicit_syls=explicit_syls, pos_hint=pos_hint, top_k=6
    )[0][0]


def _anchor_pos(text: str, pos_hint: str = "") -> str:
    if pos_hint:
        return pos_hint
    info = _WORD_FREQ.get(text)
    if info is not None:
        return info[1]
    if text:
        last_info = _WORD_FREQ.get(text[-1])
        if last_info is not None:
            return last_info[1]
    return "n"


_EDGE_COLLOC_STOPCHARS = frozenset("的地得了着过之和与在从向把被吧吗呢啊呀哦啦嘛这那我你他她它不也都很就才又还")


def _collocation_bonus(w_prev: str, w_cur: str, prev_kind: str, cur_kind: str) -> float:
    """利用词典锚点与相邻短词计算搭配词频加分（解决 jin+天→今天、木+桌上→木桌 等消歧）。"""
    if prev_kind == "literal" or cur_kind == "literal":
        return 0.0
    if not (_HANZI_RE.search(w_prev) and _HANZI_RE.search(w_cur)):
        return 0.0

    # 1. 完整相邻拼接命中词典（如 今+天=今天、天+气=天气、不+错=不错、很+高兴）
    if len(w_prev) <= 2 and len(w_cur) <= 2:
        comb = w_prev + w_cur
        info = _WORD_FREQ.get(comb)
        if info is not None:
            return 2.4 + 0.65 * math.log(info[0] + 1.0)

    # 2. 边界双字搭配（如 木+桌上 -> 木桌，跳过虚词/助词避免“地+方案”误拼成“地方”）
    if len(w_prev) == 1 or len(w_cur) == 1:
        c1, c2 = w_prev[-1], w_cur[0]
        if c1 not in _EDGE_COLLOC_STOPCHARS and c2 not in _EDGE_COLLOC_STOPCHARS:
            edge_pair = c1 + c2
            if edge_pair != w_prev + w_cur:
                info = _WORD_FREQ.get(edge_pair)
                if info is not None:
                    return 1.6 + 0.45 * math.log(info[0] + 1.0)

    return 0.0


def decode_clause_with_anchors(items: list[dict], top_k: int = 6) -> list[str]:
    """句级词典锚点约束 Viterbi 解码器。

    每项 item 格式：
    - text: 文本内容（锚点汉字、拼音串、前缀+拼音中的拼音词干或字面标点/外文）
    - kind: "anchor" | "pinyin" | "prefixed_pinyin" | "literal"
    - syllables: 可选 list[str]（撒罗耶语 DP 已知的精确音节切分）
    - prefix: 仅 prefixed_pinyin 使用（如 "已"、"将"、"终不"）
    - pos_hint: 可选词性提示（如 "v"、"n"、"a"）
    """
    if not items:
        return []
    # 若分句中不含任何待解码拼音，零开销直接返回（不触发词库加载）
    if not any(it.get("kind") in ("pinyin", "prefixed_pinyin") for it in items):
        return [
            (it.get("prefix", "") + it.get("text", ""))
            if it.get("kind") == "prefixed_pinyin"
            else it.get("text", "")
            for it in items
        ]

    ensure_p2c_loaded()
    n = len(items)
    states: list[list[tuple[str, str, float, str]]] = []
    kinds = [it.get("kind", "literal") for it in items]

    for idx, it in enumerate(items):
        kind = kinds[idx]
        txt = it.get("text", "")
        pos_hint = it.get("pos_hint", "")
        if kind == "literal":
            states.append([(txt, "punct" if _PUNCT_ONLY_RE.match(txt) else "literal", 0.0, "")])
        elif kind == "anchor":
            states.append([(txt, _anchor_pos(txt, pos_hint), 0.0, "")])
        elif kind == "prefixed_pinyin":
            prefix = it.get("prefix", "")
            cands = pinyin_to_hanzi_candidates(
                txt,
                explicit_syls=it.get("syllables"),
                pos_hint=pos_hint or "v",
                top_k=top_k,
            )
            states.append([(w, ps, sc, prefix) for w, ps, sc in cands])
        else:  # "pinyin"
            cands = pinyin_to_hanzi_candidates(
                txt,
                explicit_syls=it.get("syllables"),
                pos_hint=pos_hint or None,
                top_k=top_k,
            )
            # 句末或标点前对语气助词（吧/吗/呢/啊）加分
            is_clause_end = (idx == n - 1) or (
                kinds[idx + 1] == "literal" and bool(_PUNCT_ONLY_RE.match(items[idx + 1].get("text", "")))
            )
            adj = []
            for w, ps, sc in cands:
                b = 2.6 if (is_clause_end and ps == "y") else 0.0
                adj.append((w, ps, sc + b, ""))
            states.append(adj)

    # Viterbi 动态规划
    dp: list[list[tuple[float, int]]] = [[(sc, -1) for _, _, sc, _ in states[0]]]
    for i in range(1, n):
        cur_row: list[tuple[float, int]] = []
        for w_cur, p_cur, sc_cur, _ in states[i]:
            best_sc = -1e18
            best_k = 0
            for k, (w_prev, p_prev, _, _) in enumerate(states[i - 1]):
                trans = 0.0
                if p_prev not in ("punct", "literal") and p_cur not in ("punct", "literal"):
                    trans += _POS_TRANS.get((p_prev, p_cur), 0.0)
                    trans += _collocation_bonus(w_prev, w_cur, kinds[i - 1], kinds[i])
                cand_sc = dp[i - 1][k][0] + sc_cur + trans
                if cand_sc > best_sc:
                    best_sc = cand_sc
                    best_k = k
            cur_row.append((best_sc, best_k))
        dp.append(cur_row)

    # 回溯最优路径
    best_last = max(range(len(states[-1])), key=lambda j: dp[-1][j][0])
    out: list[str] = []
    cur = best_last
    for i in range(n - 1, -1, -1):
        w_sel, _, _, prefix = states[i][cur]
        out.append(f"{prefix}{w_sel}")
        cur = dp[i][cur][1]
    out.reverse()
    return out


def join_chinese_tokens_smart(tokens: list[str]) -> str:
    """智能拼接已解码的中文分词：相邻汉字与中文标点间不留多余空格，汉字与英文/数字间保留单空格。"""
    parts: list[str] = []
    prev_tok = ""
    for tok in tokens:
        if not tok:
            continue
        if not parts:
            parts.append(tok)
        elif _PUNCT_ONLY_RE.match(tok) and not (tok[0] in _OPEN_BRACKETS):
            parts.append(tok)
        elif prev_tok and prev_tok[-1] in _OPEN_BRACKETS:
            parts.append(tok)
        elif prev_tok and prev_tok[-1] in _CLOSE_OR_CJK_PUNCT:
            # 中文标点后紧接汉字不加空格；若接英文/数字同样不强加空格或保留自然紧凑
            parts.append(tok)
        elif _HANZI_RE.search(prev_tok[-1]) and (_HANZI_RE.search(tok[0]) or tok[0] in _OPEN_BRACKETS):
            parts.append(tok)
        else:
            parts.append(" " + tok)
        prev_tok = tok
    return "".join(parts).strip()
