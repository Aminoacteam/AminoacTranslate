"""TTS 与音频倒放工具（桌面端依赖可选导入，兼容 Windows / macOS / 移动端）。"""
import os
import subprocess
import sys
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

TTS_AVAILABLE = (
    pyttsx3 is not None
    and AudioSegment is not None
    and sys.platform not in ("android", "ios")
)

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
        lang_str = lang.decode("utf-8", errors="ignore").lower() if isinstance(lang, bytes) else str(lang).lower()
        if "zh" in lang_str or "cmn" in lang_str or "chinese" in lang_str:
            return True
    return False


def init_tts_engine():
    """初始化语音引擎，并优先选择中文语音。"""
    if not TTS_AVAILABLE or pyttsx3 is None:
        return None
    try:
        engine = pyttsx3.init()
        for voice in engine.getProperty("voices"):
            if _is_chinese_voice(voice):
                engine.setProperty("voice", voice.id)
                engine.setProperty("rate", 160)
                return engine
        engine.setProperty("rate", 160)
        return engine
    except Exception as exc:
        print(f"语音引擎初始化失败: {exc}")
        return None


def _play_wav_with_fallback(abs_path: str, audio_segment):
    """依次尝试系统原生播放器（winsound / afplay）、playsound、pydub.playback.play 播放音频。"""
    last_exc = None

    # 1) Windows 内建 winsound（无外部依赖且兼容中文路径）
    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(abs_path, winsound.SND_FILENAME)
            return
        except Exception as exc:
            last_exc = exc

    # 2) macOS 内建 afplay（无外部依赖且支持 WAV/AIFF）
    if sys.platform == "darwin":
        try:
            subprocess.run(["afplay", abs_path], check=True)
            return
        except Exception as exc:
            last_exc = exc

    # 3) playsound
    if playsound is not None:
        try:
            playsound(abs_path)
            return
        except Exception as exc:
            last_exc = exc

    # 4) pydub.playback.play（回退）
    if pydub_play is not None:
        try:
            pydub_play(audio_segment)
            return
        except Exception as exc:
            last_exc = exc

    raise RuntimeError(f"无法播放音频，最后的错误: {last_exc}")


def speak_text(text: str, engine, temp_audio_path: str, history_dir: str):
    """将输入文本转为音频并播放倒放后的结果，播放结束后清理临时文件。"""
    if not TTS_AVAILABLE or AudioSegment is None:
        raise RuntimeError("当前平台/环境未安装语音依赖，暂不支持倒放朗读")
    if not engine:
        raise RuntimeError("语音引擎不可用")

    os.makedirs(os.path.dirname(os.path.abspath(temp_audio_path)), exist_ok=True)
    os.makedirs(history_dir, exist_ok=True)
    reversed_audio_path = os.path.join(
        history_dir, f"reversed_audio_{int(time.time() * 1000)}.wav"
    )

    try:
        engine.save_to_file(text, temp_audio_path)
        engine.runAndWait()

        wait_seconds = 5.0
        interval = 0.1
        elapsed = 0.0
        while elapsed < wait_seconds:
            if os.path.exists(temp_audio_path) and os.path.getsize(temp_audio_path) > 0:
                break
            time.sleep(interval)
            elapsed += interval

        if not os.path.exists(temp_audio_path) or os.path.getsize(temp_audio_path) == 0:
            raise FileNotFoundError(f"音频文件未生成或为空: {temp_audio_path}")

        # from_file 兼容 macOS pyttsx3 (nsss) 可能输出的 AIFF 格式，失败时回退 from_wav
        try:
            audio = AudioSegment.from_file(temp_audio_path)
        except Exception:
            audio = AudioSegment.from_wav(temp_audio_path)
        reversed_audio = audio.reverse()

        with wave.open(reversed_audio_path, "wb") as wf:
            wf.setnchannels(reversed_audio.channels)
            wf.setsampwidth(reversed_audio.sample_width)
            wf.setframerate(reversed_audio.frame_rate)
            wf.writeframes(reversed_audio.raw_data)

        _play_wav_with_fallback(os.path.abspath(reversed_audio_path), reversed_audio)
    finally:
        for path in (temp_audio_path, reversed_audio_path):
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass


def speak_text_in_thread(text: str, temp_audio_path: str, history_dir: str):
    """在独立线程中安全初始化 COM/TTS 并倒放朗读（适配 Windows 多线程）。"""
    if not TTS_AVAILABLE:
        raise RuntimeError("当前平台/环境未安装语音依赖，暂不支持倒放朗读")

    com_initialized = False
    try:
        import pythoncom

        pythoncom.CoInitialize()
        com_initialized = True
    except Exception:
        pass

    try:
        engine = init_tts_engine()
        if not engine:
            raise RuntimeError("语音引擎初始化失败")
        speak_text(text, engine, temp_audio_path, history_dir)
    finally:
        if com_initialized:
            try:
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception:
                pass
