/**
 * 阿米诺斯语核心翻译引擎（ArkTS 移植版）。
 * 对齐 Python 版 core/translate.py 的音调风格、括号翻转、标点处理、逆向还原与逐词对照。
 */
import { pinyin } from 'pinyin-pro';
import {
  BreakdownRow,
  ToneStyleId,
  TranslationOptions,
  defaultTranslationOptions,
} from '../model/types';

const PUNCT_ONLY_RE: RegExp =
  /^[\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”"'‘’—…·\-]+$/;
const ASCII_ONLY_RE: RegExp = /^[A-Za-z0-9_@#%&+\-*/=<>'"`~^|]+$/;
const SENTENCE_SPLIT_RE: RegExp = /[^。！？!?\n]+(?:[。！？!?]+|$)/g;
const SENTENCE_TAIL_RE: RegExp = /^(.*?)([。！？!?]*)$/;
const SPACE_AFTER_CN_PUNCT_RE: RegExp = /([，；：、。！？（）【】])\s+/g;
const REVERSE_TOKEN_RE: RegExp =
  /[，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”"'‘’—…·]+|[^\s，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”"'‘’—…·]+/g;
const CJK_RE: RegExp = /^[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]$/;
const SINGLE_PUNCT_RE: RegExp =
  /^[，,。\.！!？?；;：:、（）()\[\]【】{}《》〈〉「」『』“”"'‘’—…·\-]$/;
const ASCII_CHAR_RE: RegExp = /^[A-Za-z0-9_@#%&+\-*/=<>'"`~^|]$/;
const HAS_SENTENCE_PUNCT_RE: RegExp = /[。！？!?.,，]/;
const COMBINING_MARK_RE: RegExp = /[\u0300-\u036f]/g;
const SENTENCE_END_CHARS: string = '。.！!？?';
const OPEN_BRACKETS: string = '（([【{《〈「『“‘';

const BRACKET_SWAP_MAP: Map<string, string> = new Map<string, string>([
  ['（', '）'],
  ['）', '（'],
  ['(', ')'],
  [')', '('],
  ['[', ']'],
  [']', '['],
  ['【', '】'],
  ['】', '【'],
  ['{', '}'],
  ['}', '{'],
  ['《', '》'],
  ['》', '《'],
  ['〈', '〉'],
  ['〉', '〈'],
  ['「', '」'],
  ['」', '「'],
  ['『', '』'],
  ['』', '『'],
  ['“', '”'],
  ['”', '“'],
  ['‘', '’'],
  ['’', '‘'],
]);

const CN_TO_ASCII_PUNCT: Map<string, string> = new Map<string, string>([
  ['，', ','],
  ['。', '.'],
  ['！', '!'],
  ['？', '?'],
  ['；', ';'],
  ['：', ':'],
  ['、', ','],
  ['（', '('],
  ['）', ')'],
  ['【', '['],
  ['】', ']'],
  ['“', '"'],
  ['”', '"'],
  ['‘', "'"],
  ['’', "'"],
]);

const SOURCE_LABELS: Map<string, string> = new Map<string, string>([
  ['dict', '词典'],
  ['punct', '标点'],
  ['ascii', '保留'],
  ['pinyin', '拼音'],
]);

export function cloneOptions(options?: TranslationOptions): TranslationOptions {
  if (!options) {
    return defaultTranslationOptions();
  }
  return {
    reverseWordOrder: options.reverseWordOrder,
    reverseSentenceOrder: options.reverseSentenceOrder,
    keepAscii: options.keepAscii,
    autoCapitalize: options.autoCapitalize,
    trimPunctSpace: options.trimPunctSpace,
    normalizeAsciiPunct: options.normalizeAsciiPunct,
  };
}

export function reverseString(text: string): string {
  return Array.from(text).reverse().join('');
}

export function swapPairedBrackets(token: string): string {
  const chars: string[] = Array.from(token);
  const out: string[] = [];
  for (let i = 0; i < chars.length; i++) {
    const ch: string = chars[i];
    const mapped: string | undefined = BRACKET_SWAP_MAP.get(ch);
    out.push(mapped !== undefined ? mapped : ch);
  }
  return out.join('');
}

export function joinTokensSmart(tokens: string[]): string {
  const parts: string[] = [];
  let prevTok: string = '';
  for (let i = 0; i < tokens.length; i++) {
    const tok: string = tokens[i];
    if (!tok) {
      continue;
    }
    const firstChar: string = tok.charAt(0);
    const prevLastChar: string = prevTok.length > 0 ? prevTok.charAt(prevTok.length - 1) : '';
    if (parts.length === 0) {
      parts.push(tok);
    } else if (PUNCT_ONLY_RE.test(tok) && OPEN_BRACKETS.indexOf(firstChar) === -1) {
      parts.push(tok);
    } else if (prevLastChar.length > 0 && OPEN_BRACKETS.indexOf(prevLastChar) !== -1) {
      parts.push(tok);
    } else {
      parts.push(' ' + tok);
    }
    prevTok = tok;
  }
  return parts.join('').trim();
}

export function applyPunctOptions(text: string, opts: TranslationOptions): string {
  let result: string = text;
  if (opts.trimPunctSpace) {
    result = result.replace(SPACE_AFTER_CN_PUNCT_RE, '$1');
  }
  if (opts.normalizeAsciiPunct) {
    const chars: string[] = Array.from(result);
    const mapped: string[] = [];
    for (let i = 0; i < chars.length; i++) {
      const ch: string = chars[i];
      const ascii: string | undefined = CN_TO_ASCII_PUNCT.get(ch);
      mapped.push(ascii !== undefined ? ascii : ch);
    }
    result = mapped.join('');
  }
  return result;
}

export function cleanPinyin(pinyinStr: string, style: ToneStyleId): string {
  if (style === 'normal') {
    const withV: string = pinyinStr.toLowerCase().replace(/[ǖǘǚǜü]/g, 'v');
    const normalized: string = withV.normalize('NFD').replace(COMBINING_MARK_RE, '');
    return normalized.toLowerCase();
  }
  if (style === 'tone2') {
    return pinyinStr.toLowerCase().replace(/\s+/g, ' ').trim().replace(/ü/g, 'v');
  }
  return pinyinStr.replace(/ü/g, 'v');
}

function getWordPinyin(word: string, style: ToneStyleId): string {
  const toneType: 'symbol' | 'num' | 'none' =
    style === 'tone' ? 'symbol' : style === 'tone2' ? 'num' : 'none';
  const arr: string[] = pinyin(word, { toneType: toneType, type: 'array' }) as string[];
  return cleanPinyin(arr.join(''), style);
}

/**
 * 离线分词：优先按自定义词典做最长匹配（保证词典短语不被拆散），
 * 其余按标点块、ASCII 连续块与单汉字切分。
 */
export function tokenize(text: string, customDict: Map<string, string>): string[] {
  const sortedKeys: string[] = [];
  customDict.forEach((_val: string, key: string) => {
    if (key.length > 0) {
      sortedKeys.push(key);
    }
  });
  sortedKeys.sort((a: string, b: string) => b.length - a.length);

  const tokens: string[] = [];
  let i: number = 0;
  const len: number = text.length;

  while (i < len) {
    // 1. 最长词典匹配
    let matchedKey: string = '';
    for (let k = 0; k < sortedKeys.length; k++) {
      const key: string = sortedKeys[k];
      if (i + key.length <= len && text.substring(i, i + key.length) === key) {
        matchedKey = key;
        break;
      }
    }
    if (matchedKey.length > 0) {
      tokens.push(matchedKey);
      i += matchedKey.length;
      continue;
    }

    const ch: string = text.charAt(i);

    // 2. 跳过空白
    if (/\s/.test(ch)) {
      i++;
      continue;
    }

    // 3. 标点连续段
    if (SINGLE_PUNCT_RE.test(ch)) {
      let end: number = i + 1;
      while (end < len && SINGLE_PUNCT_RE.test(text.charAt(end))) {
        end++;
      }
      tokens.push(text.substring(i, end));
      i = end;
      continue;
    }

    // 4. ASCII 连续段
    if (ASCII_CHAR_RE.test(ch)) {
      let end: number = i + 1;
      while (end < len && ASCII_CHAR_RE.test(text.charAt(end))) {
        end++;
      }
      tokens.push(text.substring(i, end));
      i = end;
      continue;
    }

    // 5. 汉字或其他单字符
    if (CJK_RE.test(ch)) {
      tokens.push(ch);
      i++;
      continue;
    }

    tokens.push(ch);
    i++;
  }
  return tokens;
}

function translateToken(
  word: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  keepAscii: boolean
): string {
  const dictVal: string | undefined = customDict.get(word);
  if (dictVal !== undefined) {
    return dictVal;
  }
  if (PUNCT_ONLY_RE.test(word)) {
    return word;
  }
  if (keepAscii && ASCII_ONLY_RE.test(word)) {
    return word;
  }
  return reverseString(getWordPinyin(word, style));
}

function capitalizeSentences(text: string): string {
  if (!text) {
    return '';
  }
  const chars: string[] = Array.from(text);
  let capitalizeNext: boolean = true;
  for (let i = 0; i < chars.length; i++) {
    const c: string = chars[i];
    if (capitalizeNext && /[a-zA-Z\u00c0-\u024f]/.test(c)) {
      chars[i] = c.toUpperCase();
      capitalizeNext = false;
    } else if (SENTENCE_END_CHARS.indexOf(c) !== -1) {
      capitalizeNext = true;
    }
  }
  return chars.join('');
}

export function reversePinyinTranslation(
  chineseText: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): string {
  if (!chineseText) {
    return '';
  }
  const opts: TranslationOptions = cloneOptions(options);
  const fullHit: string | undefined = customDict.get(chineseText);
  if (fullHit !== undefined) {
    return fullHit;
  }
  const words: string[] = tokenize(chineseText, customDict);
  const parts: string[] = [];
  for (let i = 0; i < words.length; i++) {
    parts.push(translateToken(words[i], style, customDict, opts.keepAscii));
  }
  const ordered: string[] = [];
  if (opts.reverseWordOrder) {
    for (let i = parts.length - 1; i >= 0; i--) {
      ordered.push(swapPairedBrackets(parts[i]));
    }
  } else {
    for (let i = 0; i < parts.length; i++) {
      ordered.push(parts[i]);
    }
  }
  const out: string = joinTokensSmart(ordered);
  if (opts.autoCapitalize && out.length > 0) {
    return out.charAt(0).toUpperCase() + out.substring(1);
  }
  return out;
}

export function translateWithPunctuation(
  text: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): string {
  if (!text || !text.trim()) {
    return '';
  }
  const opts: TranslationOptions = cloneOptions(options);
  const matches: string[] | null = text.match(SENTENCE_SPLIT_RE);
  const sentences: string[] = [];
  if (matches) {
    for (let i = 0; i < matches.length; i++) {
      const trimmed: string = matches[i].trim();
      if (trimmed.length > 0) {
        sentences.push(trimmed);
      }
    }
  }
  if (sentences.length === 0) {
    return reversePinyinTranslation(text.trim(), style, customDict, opts);
  }

  const processed: string[] = [];
  for (let i = 0; i < sentences.length; i++) {
    const sentence: string = sentences[i];
    const tailMatch: RegExpMatchArray | null = sentence.match(SENTENCE_TAIL_RE);
    const content: string = tailMatch ? tailMatch[1] : sentence;
    const delimiter: string = tailMatch ? tailMatch[2] : '';

    const words: string[] = tokenize(content, customDict);
    const orderedWords: string[] = opts.reverseWordOrder ? words.slice().reverse() : words;
    const tokens: string[] = [];
    for (let w = 0; w < orderedWords.length; w++) {
      const tok: string = translateToken(orderedWords[w], style, customDict, opts.keepAscii);
      tokens.push(opts.reverseWordOrder ? swapPairedBrackets(tok) : tok);
    }
    processed.push(joinTokensSmart(tokens) + delimiter);
  }

  if (opts.reverseSentenceOrder) {
    processed.reverse();
  }
  let result: string = processed.filter((s: string) => s.length > 0).join(' ').trim();
  if (opts.autoCapitalize) {
    result = capitalizeSentences(result);
  }
  return applyPunctOptions(result, opts);
}

export function translateParagraphs(
  text: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): string {
  const opts: TranslationOptions = cloneOptions(options);
  const lines: string[] = text.split('\n');
  const translated: string[] = [];
  for (let i = 0; i < lines.length; i++) {
    const stripped: string = lines[i].trim();
    if (stripped.length > 0) {
      translated.push(translateWithPunctuation(stripped, style, customDict, opts));
    }
  }
  return translated.join('\n');
}

export function detectAndTranslate(
  text: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): string {
  if (!text || !text.trim()) {
    return '';
  }
  const opts: TranslationOptions = cloneOptions(options);
  if (text.trim().indexOf('\n') !== -1) {
    return translateParagraphs(text, style, customDict, opts);
  }
  if (HAS_SENTENCE_PUNCT_RE.test(text)) {
    return translateWithPunctuation(text, style, customDict, opts);
  }
  return reversePinyinTranslation(text.trim(), style, customDict, opts);
}

function restoreLine(
  line: string,
  inverseDict: Map<string, string>,
  opts: TranslationOptions
): string {
  const matches: string[] | null = line.match(SENTENCE_SPLIT_RE);
  const sentences: string[] = [];
  if (matches) {
    for (let i = 0; i < matches.length; i++) {
      const trimmed: string = matches[i].trim();
      if (trimmed.length > 0) {
        sentences.push(trimmed);
      }
    }
  }
  if (sentences.length === 0) {
    return '';
  }

  const restoredSentences: string[] = [];
  for (let i = 0; i < sentences.length; i++) {
    const sentence: string = sentences[i];
    const tailMatch: RegExpMatchArray | null = sentence.match(SENTENCE_TAIL_RE);
    const content: string = tailMatch ? tailMatch[1] : sentence;
    const delimiter: string = tailMatch ? tailMatch[2] : '';

    const tokens: string[] = content.match(REVERSE_TOKEN_RE) || [];
    const ordered: string[] = opts.reverseWordOrder ? tokens.slice().reverse() : tokens;
    const restoredTokens: string[] = [];
    for (let t = 0; t < ordered.length; t++) {
      const tok: string = ordered[t];
      const low: string = tok.toLowerCase();
      if (PUNCT_ONLY_RE.test(tok)) {
        restoredTokens.push(opts.reverseWordOrder ? swapPairedBrackets(tok) : tok);
      } else {
        const invHit: string | undefined = inverseDict.get(low);
        if (invHit !== undefined) {
          restoredTokens.push(invHit);
        } else if (opts.keepAscii && ASCII_ONLY_RE.test(tok)) {
          restoredTokens.push(tok);
        } else {
          restoredTokens.push(reverseString(low));
        }
      }
    }
    restoredSentences.push(joinTokensSmart(restoredTokens) + delimiter);
  }

  if (opts.reverseSentenceOrder) {
    restoredSentences.reverse();
  }
  const restoredLine: string = restoredSentences
    .filter((s: string) => s.length > 0)
    .join(' ')
    .trim();
  return applyPunctOptions(restoredLine, opts);
}

export function reverseAminoacToPinyin(
  text: string,
  _style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): string {
  if (!text || !text.trim()) {
    return '';
  }
  const opts: TranslationOptions = cloneOptions(options);
  const inverseDict: Map<string, string> = new Map<string, string>();
  customDict.forEach((val: string, key: string) => {
    const cleaned: string = val.trim().toLowerCase();
    if (cleaned.length > 0) {
      inverseDict.set(cleaned, key);
    }
  });

  if (text.trim().indexOf('\n') !== -1) {
    const lines: string[] = text.split(/\r?\n/);
    const out: string[] = [];
    for (let i = 0; i < lines.length; i++) {
      const trimmed: string = lines[i].trim();
      if (trimmed.length > 0) {
        out.push(restoreLine(trimmed, inverseDict, opts));
      }
    }
    return out.join('\n');
  }
  return restoreLine(text.trim(), inverseDict, opts);
}

export function translateBreakdown(
  text: string,
  style: ToneStyleId,
  customDict: Map<string, string>,
  options?: TranslationOptions
): BreakdownRow[] {
  if (!text || !text.trim()) {
    return [];
  }
  const opts: TranslationOptions = cloneOptions(options);
  const words: string[] = tokenize(text.trim(), customDict);
  const rows: BreakdownRow[] = [];

  for (let i = 0; i < words.length; i++) {
    const word: string = words[i];
    const dictVal: string | undefined = customDict.get(word);
    if (dictVal !== undefined) {
      rows.push({
        word: word,
        pinyin: '-',
        result: dictVal,
        source: 'dict',
      });
    } else if (PUNCT_ONLY_RE.test(word)) {
      rows.push({
        word: word,
        pinyin: '-',
        result: word,
        source: 'punct',
      });
    } else if (opts.keepAscii && ASCII_ONLY_RE.test(word)) {
      rows.push({
        word: word,
        pinyin: '-',
        result: word,
        source: 'ascii',
      });
    } else {
      const pyStr: string = getWordPinyin(word, style);
      rows.push({
        word: word,
        pinyin: pyStr,
        result: reverseString(pyStr),
        source: 'pinyin',
      });
    }
  }
  return rows;
}

export function formatBreakdown(rows: BreakdownRow[], fmt: 'md' | 'txt' = 'md'): string {
  if (fmt === 'md') {
    const lines: string[] = [
      '| 分词 | 拼音 | 结果 | 来源 |',
      '| :--- | :--- | :--- | :--- |',
    ];
    for (let i = 0; i < rows.length; i++) {
      const row: BreakdownRow = rows[i];
      const src: string = SOURCE_LABELS.get(row.source) || row.source;
      const word: string = row.word.replace(/\|/g, '\\|');
      const py: string = row.pinyin.replace(/\|/g, '\\|');
      const res: string = row.result.replace(/\|/g, '\\|');
      lines.push(`| ${word} | ${py} | ${res} | ${src} |`);
    }
    return lines.join('\n') + '\n';
  }
  const lines: string[] = ['分词\t拼音\t结果\t来源'];
  for (let i = 0; i < rows.length; i++) {
    const row: BreakdownRow = rows[i];
    const src: string = SOURCE_LABELS.get(row.source) || row.source;
    lines.push(`${row.word}\t${row.pinyin}\t${row.result}\t${src}`);
  }
  return lines.join('\n') + '\n';
}

export function getSourceLabel(source: string): string {
  return SOURCE_LABELS.get(source) || source;
}
