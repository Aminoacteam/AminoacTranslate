/**
 * 离线朗读模块（基于 @kit.CoreSpeechKit textToSpeech）及纯 TS PCM WAV 倒放工具。
 */
import { textToSpeech } from '@kit.CoreSpeechKit';
import { hilog } from '@kit.PerformanceAnalysisKit';

const TAG: string = 'AminoacTTS';

export class HarmonyTtsService {
  private engine: textToSpeech.TextToSpeechEngine | null = null;

  private async ensureEngine(): Promise<textToSpeech.TextToSpeechEngine> {
    if (this.engine !== null) {
      return this.engine;
    }
    const initParams: textToSpeech.CreateEngineParams = {
      language: 'zh-CN',
      person: 0,
      online: 1,
      extraParams: {
        style: 'interaction-broadcast',
        locate: 'CN',
        name: 'AminoacTTS',
      },
    };
    const engine: textToSpeech.TextToSpeechEngine = await textToSpeech.createEngine(initParams);
    this.engine = engine;
    return engine;
  }

  public async speak(text: string, speed: number = 1.0): Promise<void> {
    const trimmed: string = text.trim();
    if (!trimmed) {
      return;
    }
    const engine: textToSpeech.TextToSpeechEngine = await this.ensureEngine();
    const clampedSpeed: number = Math.max(0.5, Math.min(2.0, speed));
    const speakParams: textToSpeech.SpeakParams = {
      requestId: `aminoac_${Date.now()}`,
      extraParams: {
        queueMode: 0,
        speed: clampedSpeed,
        volume: 1.0,
        pitch: 1.0,
        languageContext: 'zh-CN',
        audioType: 'pcm',
        soundChannel: 3,
        playType: 1,
      },
    };
    engine.speak(trimmed, speakParams);
  }

  public stop(): void {
    if (this.engine !== null) {
      try {
        this.engine.stop();
      } catch (err) {
        hilog.warn(0x0000, TAG, 'stop error: %{public}s', String(err));
      }
    }
  }

  public shutdown(): void {
    if (this.engine !== null) {
      try {
        this.engine.stop();
        this.engine.shutdown();
      } catch (err) {
        hilog.warn(0x0000, TAG, 'shutdown error: %{public}s', String(err));
      }
      this.engine = null;
    }
  }
}

/**
 * 纯 TS 反转 PCM WAV 音频采样帧（支持标准 RIFF/WAVE PCM，对齐 core/mobile_audio.py）。
 */
export function reversePcmWav(buffer: ArrayBuffer): ArrayBuffer {
  const src: DataView = new DataView(buffer);
  const byteLen: number = buffer.byteLength;
  if (byteLen < 44) {
    return buffer.slice(0);
  }

  const readFourCC = (offset: number): string => {
    return (
      String.fromCharCode(src.getUint8(offset)) +
      String.fromCharCode(src.getUint8(offset + 1)) +
      String.fromCharCode(src.getUint8(offset + 2)) +
      String.fromCharCode(src.getUint8(offset + 3))
    );
  };

  if (readFourCC(0) !== 'RIFF' || readFourCC(8) !== 'WAVE') {
    return buffer.slice(0);
  }

  let offset: number = 12;
  let blockAlign: number = 0;
  let dataOffset: number = -1;
  let dataSize: number = 0;

  while (offset + 8 <= byteLen) {
    const chunkId: string = readFourCC(offset);
    const chunkSize: number = src.getUint32(offset + 4, true);
    const payloadStart: number = offset + 8;
    if (chunkId === 'fmt ' && payloadStart + 14 <= byteLen) {
      blockAlign = src.getUint16(payloadStart + 12, true);
    } else if (chunkId === 'data') {
      dataOffset = payloadStart;
      dataSize = Math.min(chunkSize, byteLen - payloadStart);
      break;
    }
    offset = payloadStart + chunkSize + (chunkSize % 2);
  }

  if (dataOffset < 0 || blockAlign <= 0 || dataSize < blockAlign) {
    return buffer.slice(0);
  }

  const outBuf: ArrayBuffer = buffer.slice(0);
  const srcBytes: Uint8Array = new Uint8Array(buffer);
  const outBytes: Uint8Array = new Uint8Array(outBuf);
  const frameCount: number = Math.floor(dataSize / blockAlign);

  for (let i = 0; i < frameCount; i++) {
    const fromStart: number = dataOffset + (frameCount - 1 - i) * blockAlign;
    const toStart: number = dataOffset + i * blockAlign;
    for (let b = 0; b < blockAlign; b++) {
      outBytes[toStart + b] = srcBytes[fromStart + b];
    }
  }
  return outBuf;
}
