"""移动端 TTS / 音频方案（Android 原生 TextToSpeech 桥接、可选 gTTS 与 Flet Audio 播放）。

说明：
- Android 上优先使用 pyjnius 调用系统离线 `android.speech.tts.TextToSpeech`（支持语速调节与导出 WAV 后纯 Python 倒放）。
- 若未在 Android 原生环境，但安装了纯 Python 的 `gTTS` 与 `flet-audio`，也可作为跨平台在线朗读方案。
- 所有移动端依赖均为可选导入，确保桌面端与精简 APK 构建均不会因缺少可选包而崩溃。
"""
import importlib.util
import os
import sys
import time
import wave

FLET_AUDIO_AVAILABLE = importlib.util.find_spec("flet_audio") is not None
GTTS_AVAILABLE = importlib.util.find_spec("gtts") is not None


def is_android_runtime() -> bool:
    """判断当前是否运行在 Android Python 运行时中。"""
    return (
        sys.platform == "android"
        or "ANDROID_ARGUMENT" in os.environ
        or "ANDROID_PRIVATE" in os.environ
    )


def _has_pyjnius() -> bool:
    return importlib.util.find_spec("jnius") is not None


def android_tts_available() -> bool:
    return is_android_runtime() and _has_pyjnius()


def _rate_to_android_scale(rate: int) -> float:
    """将桌面端语速（100~260，默认 160=1.0x）映射为 Android TextToSpeech speechRate（0.6~1.6）。"""
    clamped = max(100, min(260, int(rate)))
    return max(0.6, min(1.6, round(clamped / 160.0, 2)))


def reverse_wav_file(input_path: str, output_path: str) -> str:
    """使用标准库 wave 逐帧倒放 PCM WAV 文件（零外部依赖，兼容 Android / iOS / 桌面）。"""
    with wave.open(input_path, "rb") as src:
        params = src.getparams()
        frames = src.readframes(params.nframes)

    frame_size = params.nchannels * params.sampwidth
    if frame_size <= 0:
        raise ValueError("无效的 WAV 音频参数")

    if len(frames) % frame_size != 0:
        # 裁齐尾部不完整采样帧，避免错位噪声
        frames = frames[: (len(frames) // frame_size) * frame_size]

    reversed_frames = bytearray(len(frames))
    total_frames = len(frames) // frame_size
    for i in range(total_frames):
        src_start = (total_frames - 1 - i) * frame_size
        dst_start = i * frame_size
        reversed_frames[dst_start : dst_start + frame_size] = frames[
            src_start : src_start + frame_size
        ]

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with wave.open(output_path, "wb") as dst:
        dst.setparams(params)
        dst.writeframes(bytes(reversed_frames))
    return output_path


def _resolve_android_context():
    """获取 Android Context：优先 PythonActivity.mActivity，回退 ActivityThread.currentApplication()。"""
    from jnius import autoclass, cast  # type: ignore

    try:
        PythonActivity = autoclass("org.kivy.android.PythonActivity")
        activity = PythonActivity.mActivity
        if activity is not None:
            return cast("android.content.Context", activity)
    except Exception:
        pass

    ActivityThread = autoclass("android.app.ActivityThread")
    app = ActivityThread.currentApplication()
    if app is None:
        raise RuntimeError("无法获取 Android Context")
    return app.getApplicationContext()


def _get_android_tts_instance(rate: int = 160):
    """通过 pyjnius 获取 Android 系统 TextToSpeech 实例并设置中文与语速。"""
    from jnius import autoclass  # type: ignore

    Locale = autoclass("java.util.Locale")
    TextToSpeech = autoclass("android.speech.tts.TextToSpeech")

    context = _resolve_android_context()
    tts = TextToSpeech(context, None)
    # 等待引擎初始化（最多 3 秒）
    for _ in range(30):
        try:
            if tts.getEngines():
                break
        except Exception:
            pass
        time.sleep(0.1)
    try:
        tts.setLanguage(Locale.CHINA)
    except Exception:
        pass
    tts.setSpeechRate(_rate_to_android_scale(rate))
    return tts, TextToSpeech


def speak_android_native(text: str, rate: int = 160):
    """直接调用 Android 系统 TTS 进行离线原音朗读。"""
    if not android_tts_available():
        raise RuntimeError("当前不是支持 pyjnius 的 Android 运行环境")
    tts, TextToSpeech = _get_android_tts_instance(rate=rate)
    tts.speak(text, TextToSpeech.QUEUE_FLUSH, None, f"aminoac_{int(time.time() * 1000)}")


def synthesize_android_wav(
    text: str, output_path: str, rate: int = 160, reverse: bool = True
) -> str:
    """使用 Android 系统 TTS 合成 WAV 并可选用纯 Python 倒放。"""
    if not android_tts_available():
        raise RuntimeError("当前不是支持 pyjnius 的 Android 运行环境")
    from jnius import autoclass  # type: ignore

    File = autoclass("java.io.File")
    tts, _ = _get_android_tts_instance(rate=rate)
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    raw_path = output_path + ".raw.wav" if reverse else output_path
    utterance_id = f"aminoac_file_{int(time.time() * 1000)}"
    java_file = File(os.path.abspath(raw_path))
    tts.synthesizeToFile(text, None, java_file, utterance_id)

    # 等待 Android TTS 写入完成（最多 8 秒）
    last_size = -1
    stable_ticks = 0
    for _ in range(80):
        if os.path.exists(raw_path):
            cur_size = os.path.getsize(raw_path)
            if cur_size > 44 and cur_size == last_size:
                stable_ticks += 1
                if stable_ticks >= 3:
                    break
            else:
                stable_ticks = 0
            last_size = cur_size
        time.sleep(0.1)

    if not os.path.exists(raw_path) or os.path.getsize(raw_path) <= 44:
        raise FileNotFoundError("Android TTS 未生成有效的音频文件")

    if reverse:
        try:
            reverse_wav_file(raw_path, output_path)
        finally:
            if os.path.exists(raw_path):
                try:
                    os.remove(raw_path)
                except OSError:
                    pass
    return output_path


def synthesize_gtts_mp3(text: str, output_path: str, lang: str = "zh-CN") -> str:
    """可选在线方案：使用纯 Python gTTS 合成中文 MP3（无需 C 扩展）。"""
    try:
        from gtts import gTTS  # type: ignore
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 gTTS（可选包：pip install gTTS）") from exc

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    gTTS(text=text, lang=lang).save(output_path)
    return output_path


async def play_with_flet_audio(page, file_path: str):
    """使用可选扩展 flet-audio 在 Flet（含 Android / iOS）中播放本地音频文件。"""
    try:
        import flet_audio as fta  # type: ignore
    except ImportError as exc:
        raise RuntimeError("当前环境未安装 flet-audio（可选包：pip install flet-audio）") from exc

    audio = fta.Audio(src=os.path.abspath(file_path), autoplay=True)
    page.overlay.append(audio)
    page.update()
    return audio


def detect_mobile_audio_backend() -> str:
    """返回移动端可用音频后端：'android_tts' | 'gtts' | 'none'。"""
    if android_tts_available():
        return "android_tts"
    if GTTS_AVAILABLE:
        return "gtts"
    return "none"
