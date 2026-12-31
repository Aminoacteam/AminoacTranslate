"""TTS 与音频倒放/导出工具（桌面端依赖可选导入，兼容 Windows / macOS / 移动端）。"""
import asyncio
import ctypes
import os
import re
import subprocess
import sys
import tempfile
import time
import wave

try:
    import edge_tts
except ImportError:
    edge_tts = None

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

try:
    from pydub import AudioSegment
    from pydub.playback import play as pydub_play
except ImportError:
    AudioSegment = None
    pydub_play = None

try:
    from playsound import playsound
except ImportError:
    playsound = None

from .mobile_audio import (
    FLET_AUDIO_AVAILABLE,
    GTTS_AVAILABLE,
    android_tts_available,
    detect_mobile_audio_backend,
    reverse_wav_file,
    speak_android_native,
    synthesize_android_wav,
    synthesize_gtts_mp3,
)

TTS_AVAILABLE = (
    pyttsx3 is not None
    and AudioSegment is not None
    and sys.platform not in ("android", "ios")
)
EDGE_TTS_AVAILABLE = edge_tts is not None

# 撒罗耶语推荐神经声线（土耳其 / 乌兹别克 / 阿塞拜疆神经语音 + 离线 SAPI5 兜底）
SALOYE_NEURAL_VOICES = [
    ("tr-TR-AhmetNeural", "安纳托利亚史诗男声（土耳其神经 · 推荐）"),
    ("tr-TR-EmelNeural", "安纳托利亚女声（土耳其神经）"),
    ("uz-UZ-SardorNeural", "丝路沉稳男声（乌兹别克神经）"),
    ("uz-UZ-MadinaNeural", "丝路清亮女声（乌兹别克神经）"),
    ("az-AZ-BabekNeural", "高加索沉稳男声（阿塞拜疆神经）"),
    ("offline_sapi", "离线 SAPI5 韵律拟音（无需联网）"),
]


def get_audio_backend() -> str:
    """探测当前平台首选音频后端：'desktop' | 'android_tts' | 'gtts' | 'none'。"""
    if TTS_AVAILABLE:
        return "desktop"
    return detect_mobile_audio_backend()

_CHINESE_VOICE_KEYWORDS = (
    "chinese",
    "zh",
    "cmn",
    "huihui",
    "kangkang",
    "yaoyao",
    "tingting",
    "meijia",
    "sinji",
    "yu-shu",
)


_ENGLISH_VOICE_KEYWORDS = (
    "english",
    "en-us",
    "en-gb",
    "en_us",
    "en_gb",
    "zira",
    "hazel",
    "david",
    "mark",
    "george",
    "samantha",
    "alex",
    "daniel",
    "karen",
    "moira",
)


_US_ENGLISH_VOICE_KEYWORDS = (
    "en-us",
    "en_us",
    "united states",
    "zira",
    "david",
    "mark",
)


def _is_us_english_voice(voice) -> bool:
    """识别美式英语（en-US）语音，SAPI5 <pron> 音素表依赖 en-US 音素集。"""
    name = (getattr(voice, "name", "") or "").lower()
    vid = (getattr(voice, "id", "") or "").lower()
    if any(kw in name or kw in vid for kw in _US_ENGLISH_VOICE_KEYWORDS):
        return True
    languages = getattr(voice, "languages", None) or []
    for lang in languages:
        lang_str = (
            lang.decode("utf-8", errors="ignore").lower()
            if isinstance(lang, bytes)
            else str(lang).lower()
        )
        if "en-us" in lang_str or "en_us" in lang_str:
            return True
    return False


def _is_english_voice(voice) -> bool:
    """识别 Windows 与 macOS 上的常见英文 TTS 语音（用于撒罗耶语 SAPI5 音素朗读）。"""
    name = (getattr(voice, "name", "") or "").lower()
    if any(kw in name for kw in _ENGLISH_VOICE_KEYWORDS):
        return True
    languages = getattr(voice, "languages", None) or []
    for lang in languages:
        lang_str = (
            lang.decode("utf-8", errors="ignore").lower()
            if isinstance(lang, bytes)
            else str(lang).lower()
        )
        if "en" in lang_str or "english" in lang_str:
            return True
    return False


def _is_chinese_voice(voice) -> bool:
    """识别 Windows 与 macOS 上的常见中文 TTS 语音。"""
    name = (getattr(voice, "name", "") or "").lower()
    if any(kw in name for kw in _CHINESE_VOICE_KEYWORDS):
        return True
    languages = getattr(voice, "languages", None) or []
    for lang in languages:
        lang_str = (
            lang.decode("utf-8", errors="ignore").lower()
            if isinstance(lang, bytes)
            else str(lang).lower()
        )
        if "zh" in lang_str or "cmn" in lang_str or "chinese" in lang_str:
            return True
    return False


def _with_com(fn):
    """在 Windows 子线程中安全初始化/释放 COM。"""
    com_initialized = False
    try:
        import pythoncom

        pythoncom.CoInitialize()
        com_initialized = True
    except Exception:
        pass
    try:
        return fn()
    finally:
        if com_initialized:
            try:
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception:
                pass


def list_tts_voices():
    """返回系统可用 TTS 语音列表（中文语音优先）。"""
    if not TTS_AVAILABLE or pyttsx3 is None:
        return []

    def _query():
        engine = pyttsx3.init()
        voices = []
        for voice in engine.getProperty("voices") or []:
            voices.append(
                {
                    "id": voice.id,
                    "name": voice.name or voice.id,
                    "is_chinese": _is_chinese_voice(voice),
                }
            )
        voices.sort(key=lambda item: (not item["is_chinese"], item["name"].lower()))
        return voices

    try:
        return _with_com(_query)
    except Exception as exc:
        print(f"获取语音列表失败: {exc}")
        return []


def init_tts_engine(voice_id: str = None, rate: int = 160, prefer_english: bool = False):
    """初始化语音引擎，支持指定语音 ID 与语速；默认优先中文，撒罗耶语拟音优先英文语音。"""
    if not TTS_AVAILABLE or pyttsx3 is None:
        return None
    try:
        engine = pyttsx3.init()
        selected_id = None
        voices = engine.getProperty("voices") or []
        if prefer_english:
            # 撒罗耶语 SAPI5 <pron> 音素表依赖美式英语（en-US）；优先 en-US，其次其他英语语音
            if voice_id:
                chosen = next((v for v in voices if v.id == voice_id), None)
                if chosen and _is_english_voice(chosen):
                    selected_id = chosen.id
            if not selected_id:
                for voice in voices:
                    if _is_us_english_voice(voice):
                        selected_id = voice.id
                        break
            if not selected_id:
                for voice in voices:
                    if _is_english_voice(voice):
                        selected_id = voice.id
                        break
        elif voice_id and any(v.id == voice_id for v in voices):
            selected_id = voice_id
        else:
            for voice in voices:
                if _is_chinese_voice(voice):
                    selected_id = voice.id
                    break
        if selected_id:
            engine.setProperty("voice", selected_id)
        engine.setProperty("rate", int(rate))
        return engine
    except Exception as exc:
        print(f"语音引擎初始化失败: {exc}")
        return None


_SAPI_PRON_RE = re.compile(r'<pron\s+sym="([^"]+)"\s*/?>', re.IGNORECASE)
_XML_TAG_RE = re.compile(r"<[^>]+>")


def _sapi_xml_to_fallback_text(text: str) -> str:
    """将 SAPI5 XML（含 <pron sym="...">）降级为可供任意语音朗读的纯文本。"""
    if not text or "<" not in text:
        return ""

    def _pron_to_word(match):
        sym = match.group(1)
        # 去掉连字符与重音数字，将音素拼成可读近似词
        cleaned = re.sub(r"[-0-9]", "", sym)
        parts = [p for p in cleaned.split() if p]
        return "".join(parts)

    plain = _SAPI_PRON_RE.sub(_pron_to_word, text)
    plain = _XML_TAG_RE.sub(" ", plain)
    return re.sub(r"\s+", " ", plain).strip()


def _load_audio_segment(audio_path: str):
    """安全读取音频并显式关闭文件句柄，兼容 WAV 与 macOS AIFF。"""
    ext = os.path.splitext(audio_path)[1].lower().lstrip(".")
    if ext == "wav":
        try:
            with open(audio_path, "rb") as f:
                return AudioSegment.from_wav(f)
        except Exception:
            pass
    with open(audio_path, "rb") as f:
        return AudioSegment.from_file(f, format=ext or None)


def _write_pcm_wav(output_path: str, audio_segment):
    """使用标准库 wave 写出 PCM WAV，避免导出阶段依赖 ffmpeg。"""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with wave.open(output_path, "wb") as wf:
        wf.setnchannels(audio_segment.channels)
        wf.setsampwidth(audio_segment.sample_width)
        wf.setframerate(audio_segment.frame_rate)
        wf.writeframes(audio_segment.raw_data)


def _play_wav_with_fallback(abs_path: str, audio_segment):
    """依次尝试系统原生播放器（winsound / afplay）、playsound、pydub.playback.play 播放音频。"""
    last_exc = None

    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(abs_path, winsound.SND_FILENAME)
            return
        except Exception as exc:
            last_exc = exc

    if sys.platform == "darwin":
        try:
            subprocess.run(["afplay", abs_path], check=True)
            return
        except Exception as exc:
            last_exc = exc

    if playsound is not None:
        try:
            playsound(abs_path)
            return
        except Exception as exc:
            last_exc = exc

    if pydub_play is not None:
        try:
            pydub_play(audio_segment)
            return
        except Exception as exc:
            last_exc = exc

    raise RuntimeError(f"无法播放音频，最后的错误: {last_exc}")


def _wait_for_file(path: str, timeout: float = 5.0, interval: float = 0.1, min_size: int = 1):
    elapsed = 0.0
    while elapsed < timeout:
        if os.path.exists(path) and os.path.getsize(path) >= min_size:
            return True
        time.sleep(interval)
        elapsed += interval
    return os.path.exists(path) and os.path.getsize(path) >= min_size


def _has_real_audio(path: str) -> bool:
    """检查生成的音频文件是否包含真实音频帧（过滤 44 字节空 WAV 头）。"""
    if not os.path.exists(path):
        return False
    size = os.path.getsize(path)
    if path.lower().endswith(".wav"):
        return size > 44
    return size > 0


def synthesize_audio(
    text: str,
    output_path: str,
    voice_id: str = None,
    rate: int = 160,
    reverse: bool = True,
    temp_audio_path: str = None,
    prefer_english: bool = False,
    fallback_text: str = None,
):
    """合成文本语音并导出为 WAV 文件（可选倒放；prefer_english=True 适配撒罗耶语拟音）。

    若传入 SAPI5 XML（如含 <pron>）但当前系统语音不支持该音素表（生成 0 字节或 44 字节空 WAV 头），
    自动回退至 fallback_text 或去标签纯文本重新合成。
    """
    if not TTS_AVAILABLE or AudioSegment is None:
        raise RuntimeError("当前平台/环境未安装语音依赖，暂不支持语音合成")
    if not text or not text.strip():
        raise ValueError("待合成文本为空")

    def _run():
        owns_temp = temp_audio_path is None
        src_path = temp_audio_path
        if owns_temp:
            fd, src_path = tempfile.mkstemp(prefix="aminoac_tts_", suffix=".wav")
            os.close(fd)
        else:
            os.makedirs(os.path.dirname(os.path.abspath(src_path)), exist_ok=True)

        min_bytes = 45 if src_path.lower().endswith(".wav") else 1

        def _reset_pyttsx3_cache():
            cache = getattr(pyttsx3, "_activeEngines", None)
            if cache is not None:
                try:
                    cache.clear()
                except Exception:
                    pass

        def _render_once(payload: str, target_wav: str, eng):
            if os.path.exists(target_wav):
                try:
                    os.remove(target_wav)
                except OSError:
                    pass
            try:
                eng.save_to_file(payload, target_wav)
                eng.runAndWait()
            except Exception:
                return None
            if not _wait_for_file(target_wav, timeout=3.0, min_size=min_bytes):
                return None
            if not _has_real_audio(target_wav):
                return None
            seg = _load_audio_segment(target_wav)
            return seg if len(seg) > 0 else None

        fb_path = None
        try:
            engine = init_tts_engine(
                voice_id=voice_id, rate=rate, prefer_english=prefer_english
            )
            if not engine:
                raise RuntimeError("语音引擎初始化失败")

            # 若包含 SAPI5 <pron> 美式音素标签，但当前所选语音非美式英语（en-US），直接走纯文本降级避免 COM 异常锁文件
            fb_candidate = (fallback_text or "").strip() or _sapi_xml_to_fallback_text(text)
            active_voice_id = ""
            try:
                active_voice_id = str(engine.getProperty("voice") or "")
            except Exception:
                pass
            active_voice_obj = None
            try:
                active_voice_obj = next(
                    (v for v in (engine.getProperty("voices") or []) if v.id == active_voice_id),
                    None,
                )
            except Exception:
                pass

            use_xml = True
            if "<pron" in text.lower() and fb_candidate:
                if active_voice_obj is not None and not _is_us_english_voice(active_voice_obj):
                    use_xml = False

            audio = _render_once(text if use_xml else fb_candidate, src_path, engine)
            if audio is None and use_xml and fb_candidate and fb_candidate != text.strip():
                # pyttsx3 SAPI5 在 Speak 异常时会遗留未关闭的 SPFileStream 并污染引擎实例，重试前重建引擎与新临时文件
                _reset_pyttsx3_cache()
                fd_fb, fb_path = tempfile.mkstemp(prefix="aminoac_tts_fb_", suffix=".wav")
                os.close(fd_fb)
                retry_engine = init_tts_engine(
                    voice_id=voice_id, rate=rate, prefer_english=prefer_english
                )
                if retry_engine:
                    audio = _render_once(fb_candidate, fb_path, retry_engine)

            if audio is None:
                raise RuntimeError(f"系统 SAPI5 语音引擎未输出有效音频（可能缺少可用语音包）: {src_path}")

            final_audio = audio.reverse() if reverse else audio
            _write_pcm_wav(output_path, final_audio)
            return output_path, final_audio
        finally:
            for p in (src_path, fb_path):
                if p and os.path.exists(p):
                    try:
                        os.remove(p)
                    except OSError:
                        pass

    return _with_com(_run)


def speak_text(
    text: str,
    engine,
    temp_audio_path: str,
    history_dir: str,
    reverse: bool = True,
):
    """使用已有引擎将文本转为音频并播放，结束后清理临时文件。"""
    if not TTS_AVAILABLE or AudioSegment is None:
        raise RuntimeError("当前平台/环境未安装语音依赖，暂不支持倒放朗读")
    if not engine:
        raise RuntimeError("语音引擎不可用")

    os.makedirs(os.path.dirname(os.path.abspath(temp_audio_path)), exist_ok=True)
    os.makedirs(history_dir, exist_ok=True)
    out_audio_path = os.path.join(
        history_dir, f"reversed_audio_{int(time.time() * 1000)}.wav"
    )

    try:
        engine.save_to_file(text, temp_audio_path)
        engine.runAndWait()

        if not _wait_for_file(temp_audio_path):
            raise FileNotFoundError(f"音频文件未生成或为空: {temp_audio_path}")

        audio = _load_audio_segment(temp_audio_path)
        final_audio = audio.reverse() if reverse else audio
        _write_pcm_wav(out_audio_path, final_audio)
        _play_wav_with_fallback(os.path.abspath(out_audio_path), final_audio)
    finally:
        for path in (temp_audio_path, out_audio_path):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass


def speak_text_in_thread(
    text: str,
    temp_audio_path: str,
    history_dir: str,
    voice_id: str = None,
    rate: int = 160,
    reverse: bool = True,
    prefer_english: bool = False,
    fallback_text: str = None,
):
    """在独立线程中安全初始化 COM/TTS 并播放（适配 Windows 多线程）。"""
    if not TTS_AVAILABLE:
        raise RuntimeError("当前平台/环境未安装语音依赖，暂不支持倒放朗读")

    os.makedirs(history_dir, exist_ok=True)
    out_audio_path = os.path.join(
        history_dir, f"playback_audio_{int(time.time() * 1000)}.wav"
    )
    try:
        _, final_audio = synthesize_audio(
            text,
            out_audio_path,
            voice_id=voice_id,
            rate=rate,
            reverse=reverse,
            temp_audio_path=temp_audio_path,
            prefer_english=prefer_english,
            fallback_text=fallback_text,
        )
        _play_wav_with_fallback(os.path.abspath(out_audio_path), final_audio)
    finally:
        if os.path.exists(out_audio_path):
            try:
                os.remove(out_audio_path)
            except OSError:
                pass


def _rate_to_edge_percent(rate: int) -> str:
    """将 100~260 语速滑块映射为 Edge TTS 百分比（默认 160 对应 -8% 庄重吟诵节奏）。"""
    pct = int(round((int(rate) - 172) * 0.45))
    pct = max(-40, min(40, pct))
    return f"{pct:+d}%"


def synthesize_edge_tts_mp3(
    text: str,
    output_path: str,
    voice: str = "tr-TR-AhmetNeural",
    rate: int = 160,
) -> str:
    """使用微软免费神经语音 edge-tts 合成高质量 MP3。"""
    if not EDGE_TTS_AVAILABLE or edge_tts is None:
        raise RuntimeError("未安装 edge-tts，请运行 pip install edge-tts")
    if not text or not text.strip():
        raise ValueError("待合成文本为空")
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    rate_str = _rate_to_edge_percent(rate)

    async def _save():
        comm = edge_tts.Communicate(text, voice=voice, rate=rate_str)
        await comm.save(output_path)

    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(_save())
    finally:
        loop.close()

    if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
        raise FileNotFoundError(f"神经语音 MP3 生成失败：{output_path}")
    return output_path


def play_mp3_file(mp3_path: str):
    """零 ffmpeg 依赖播放 MP3（Windows 原生 winmm MCI / macOS afplay / playsound）。"""
    abs_path = os.path.abspath(mp3_path)
    last_exc = None

    if sys.platform == "win32":
        alias = f"saloye_mp3_{int(time.time() * 1000)}"
        winmm = ctypes.windll.winmm
        try:
            rc = winmm.mciSendStringW(
                f'open "{abs_path}" type mpegvideo alias {alias}', None, 0, 0
            )
            if rc == 0:
                winmm.mciSendStringW(f"play {alias} wait", None, 0, 0)
                return
            last_exc = RuntimeError(f"MCI open failed (rc={rc})")
        except Exception as exc:
            last_exc = exc
        finally:
            try:
                winmm.mciSendStringW(f"close {alias}", None, 0, 0)
            except Exception:
                pass

    if sys.platform == "darwin":
        try:
            subprocess.run(["afplay", abs_path], check=True)
            return
        except Exception as exc:
            last_exc = exc

    if playsound is not None:
        try:
            playsound(abs_path)
            return
        except Exception as exc:
            last_exc = exc

    raise RuntimeError(f"无法播放 MP3 音频：{last_exc}")


def speak_saloye_neural_or_fallback(
    saloye_text: str,
    temp_audio_path: str,
    history_dir: str,
    saloye_voice: str = "tr-TR-AhmetNeural",
    sapi_voice_id: str = None,
    rate: int = 160,
) -> str:
    """朗读撒罗耶语：优先走土耳其/丝路神经语音（edge-tts），离线或失败时自动回退韵律 SAPI5。

    返回实际使用的后端名称：'neural' 或 'offline_sapi'。
    """
    from .saloye import saloye_to_neural_text, saloye_to_sapi_xml, saloye_to_speech_text

    voice = (saloye_voice or "tr-TR-AhmetNeural").strip()
    if EDGE_TTS_AVAILABLE and voice != "offline_sapi":
        os.makedirs(history_dir, exist_ok=True)
        mp3_path = os.path.join(history_dir, f"saloye_neural_{int(time.time() * 1000)}.mp3")
        try:
            adapted = saloye_to_neural_text(saloye_text, voice=voice)
            synthesize_edge_tts_mp3(adapted, mp3_path, voice=voice, rate=rate)
            play_mp3_file(mp3_path)
            return "neural"
        except Exception as exc:
            print(f"撒罗耶语神经语音失败，回退离线 SAPI5: {exc}")
        finally:
            if os.path.exists(mp3_path):
                try:
                    os.remove(mp3_path)
                except OSError:
                    pass

    plain_fallback = saloye_to_speech_text(saloye_text)
    payload = saloye_to_sapi_xml(saloye_text) if sys.platform == "win32" else plain_fallback
    speak_text_in_thread(
        payload,
        temp_audio_path,
        history_dir,
        voice_id=sapi_voice_id,
        rate=rate,
        reverse=False,
        prefer_english=True,
        fallback_text=plain_fallback,
    )
    return "offline_sapi"
