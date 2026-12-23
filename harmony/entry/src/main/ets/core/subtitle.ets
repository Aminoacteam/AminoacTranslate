/**
 * 字幕翻译模块（支持 .srt 与 .vtt，保留时间轴、序号与元数据块）。
 * 对齐 Python 版 core/subtitle.py。
 */
import { ToneStyleId, TranslationOptions } from '../model/types';
import { detectAndTranslate } from './translate';

const TIMESTAMP_RE: RegExp =
  /^\s*\d{1,2}:\d{2}(?::\d{2})?[,.]\d{3}\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?[,.]\d{3}(?:.*)?$/;
const VTT_META_PREFIXES: string[] = ['NOTE', 'STYLE', 'REGION'];

export function isSubtitleFile(fileName: string): boolean {
  const lower: string = fileName.toLowerCase();
  return lower.endsWith('.srt') || lower.endsWith('.vtt');
}

function isVttMetaLine(line: string): boolean {
  for (let i = 0; i < VTT_META_PREFIXES.length; i++) {
    const prefix: string = VTT_META_PREFIXES[i];
    if (line === prefix || line.startsWith(prefix + ' ')) {
      return true;
    }
  }
  return false;
}

function translateBlocks(
  content: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  isVtt: boolean,
  options?: TranslationOptions
): string[] {
  const normalized: string = content.replace(/\r\n/g, '\n').replace(/\r/g, '\n');
  const trimmed: string = normalized.replace(/^\n+|\n+$/g, '');
  if (!trimmed.trim()) {
    return [];
  }
  const rawBlocks: string[] = trimmed.split(/\n{2,}/);
  const outBlocks: string[] = [];

  for (let b = 0; b < rawBlocks.length; b++) {
    const block: string = rawBlocks[b];
    const lines: string[] = block.split('\n');
    if (isVtt) {
      const first: string = lines[0].trim();
      if (b === 0 && first.startsWith('WEBVTT')) {
        outBlocks.push(block);
        continue;
      }
      if (isVttMetaLine(first)) {
        outBlocks.push(block);
        continue;
      }
    }

    let tsIdx: number = -1;
    for (let i = 0; i < lines.length; i++) {
      if (TIMESTAMP_RE.test(lines[i])) {
        tsIdx = i;
        break;
      }
    }
    if (tsIdx === -1) {
      outBlocks.push(block);
      continue;
    }

    const outputLines: string[] = [];
    for (let i = 0; i <= tsIdx; i++) {
      outputLines.push(lines[i]);
    }
    for (let i = tsIdx + 1; i < lines.length; i++) {
      const line: string = lines[i];
      if (line.trim().length > 0) {
        outputLines.push(detectAndTranslate(line, style, customDict, options));
      } else {
        outputLines.push(line);
      }
    }
    outBlocks.push(outputLines.join('\n'));
  }

  return outBlocks;
}

export function translateSrt(
  content: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): string {
  const blocks: string[] = translateBlocks(content, style, customDict, false, options);
  return blocks.length > 0 ? blocks.join('\n\n') + '\n' : '';
}

export function translateVtt(
  content: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): string {
  const blocks: string[] = translateBlocks(content, style, customDict, true, options);
  return blocks.length > 0 ? blocks.join('\n\n') + '\n' : '';
}
