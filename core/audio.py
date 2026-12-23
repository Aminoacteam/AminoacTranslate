"""TTS 与音频倒放/导出工具（桌面端依赖可选导入，兼容 Windows / macOS / 移动端）。"""
import os
import subprocess
import sys
import tempfile
import time
import wave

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
    and sys.platform not in ("android", "ios", "emscripten")
)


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


def init_tts_engine(voice_id: str = None, rate: int = 160):
    """初始化语音引擎，支持指定语音 ID 与语速，默认优先选择中文语音。"""
    if not TTS_AVAILABLE or pyttsx3 is None:
        return None
    try:
        engine = pyttsx3.init()
        selected_id = None
        voices = engine.getProperty("voices") or []
        if voice_id and any(v.id == voice_id for v in voices):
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


def _load_audio_segment(audio_path: str):
    """from_file 兼容 macOS pyttsx3 (nsss) 可能输出的 AIFF 格式，失败时回退 from_wav。"""
    try:
        return AudioSegment.from_file(audio_path)
    except Exception:
        return AudioSegment.from_wav(audio_path)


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


def _wait_for_file(path: str, timeout: float = 5.0, interval: float = 0.1):
    elapsed = 0.0
    while elapsed < timeout:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            return True
        time.sleep(interval)
        elapsed += interval
    return os.path.exists(path) and os.path.getsize(path) > 0


def synthesize_audio(
    text: str,
    output_path: str,
    voice_id: str = None,
    rate: int = 160,
    reverse: bool = True,
    temp_audio_path: str = None,
):
    """合成文本语音并导出为 WAV 文件（可选倒放）。"""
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

        try:
            engine = init_tts_engine(voice_id=voice_id, rate=rate)
            if not engine:
                raise RuntimeError("语音引擎初始化失败")
            engine.save_to_file(text, src_path)
            engine.runAndWait()

            if not _wait_for_file(src_path):
                raise FileNotFoundError(f"音频文件未生成或为空: {src_path}")

            audio = _load_audio_segment(src_path)
            final_audio = audio.reverse() if reverse else audio
            _write_pcm_wav(output_path, final_audio)
            return output_path, final_audio
        finally:
            if src_path and os.path.exists(src_path):
                try:
                    os.remove(src_path)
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
        )
        _play_wav_with_fallback(os.path.abspath(out_audio_path), final_audio)
    finally:
        if os.path.exists(out_audio_path):
            try:
                os.remove(out_audio_path)
            except OSError:
                pass
