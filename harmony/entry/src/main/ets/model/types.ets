/**
 * 与 Python 版 core/ 对齐的核心类型定义。
 */

export type ToneStyleId = 'tone' | 'tone2' | 'normal';

export interface ToneStyleDef {
  id: ToneStyleId;
  name: string;
  description: string;
}

export const TONE_STYLES: ToneStyleDef[] = [
  { id: 'tone', name: '古韵', description: '保留声调符号，如 nǐ' },
  { id: 'tone2', name: '音韵', description: '用数字表示声调，如 ni3' },
  { id: 'normal', name: '无声调', description: '移除所有声调符号，如 ni' },
];

export type TranslateMode = 'to_aminoac' | 'to_pinyin';

export interface TranslationOptions {
  reverseWordOrder: boolean;
  reverseSentenceOrder: boolean;
  keepAscii: boolean;
  autoCapitalize: boolean;
  trimPunctSpace: boolean;
  normalizeAsciiPunct: boolean;
}

export function defaultTranslationOptions(): TranslationOptions {
  return {
    reverseWordOrder: true,
    reverseSentenceOrder: true,
    keepAscii: false,
    autoCapitalize: true,
    trimPunctSpace: false,
    normalizeAsciiPunct: false,
  };
}

export type BreakdownSource = 'dict' | 'punct' | 'ascii' | 'pinyin';

export interface BreakdownRow {
  word: string;
  pinyin: string;
  result: string;
  source: BreakdownSource;
}

export interface HistoryRecord {
  timestamp: string;
  input: string;
  output: string;
  style: string;
  pinned: boolean;
}

export interface UserSettings {
  toneStyle: ToneStyleId;
  isDark: boolean;
  mode: TranslateMode;
  maxHistory: number;
  options: TranslationOptions;
  ttsSpeed: number;
  ttsReverse: boolean;
}

export function defaultUserSettings(): UserSettings {
  return {
    toneStyle: 'tone',
    isDark: false,
    mode: 'to_aminoac',
    maxHistory: 20,
    options: defaultTranslationOptions(),
    ttsSpeed: 1.0,
    ttsReverse: true,
  };
}

export interface CommunityDictPack {
  id: string;
  name: string;
  description: string;
  file: string;
  count: number;
}
