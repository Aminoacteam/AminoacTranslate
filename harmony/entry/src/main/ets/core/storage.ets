/**
 * 本地持久化存储（基于 @kit.ArkData preferences）。
 * 管理用户偏好设置、翻译历史（置顶保护）与自定义词典（首次启动从 rawfile 导入）。
 */
import { preferences } from '@kit.ArkData';
import { common } from '@kit.AbilityKit';
import { util } from '@kit.ArkTS';
import {
  HistoryRecord,
  ToneStyleId,
  TranslateMode,
  UserSettings,
  defaultTranslationOptions,
  defaultUserSettings,
} from '../model/types';

const PREF_NAME: string = 'aminoac_translate_prefs';
const KEY_SETTINGS: string = 'user_settings';
const KEY_HISTORY: string = 'translation_history';
const KEY_CUSTOM_DICT: string = 'custom_dict';
const KEY_DICT_INITIALIZED: string = 'custom_dict_initialized';

let cachedPrefs: preferences.Preferences | null = null;

async function getPrefs(context: common.UIAbilityContext): Promise<preferences.Preferences> {
  if (cachedPrefs !== null) {
    return cachedPrefs;
  }
  const prefs: preferences.Preferences = await preferences.getPreferences(context, PREF_NAME);
  cachedPrefs = prefs;
  return prefs;
}

export function mapToObjectJson(dict: Map<string, string>): string {
  const pairs: string[] = [];
  dict.forEach((value: string, key: string) => {
    pairs.push(`${JSON.stringify(key)}:${JSON.stringify(value)}`);
  });
  return `{${pairs.join(',')}}`;
}

export function parseObjectJsonToMap(jsonStr: string): Map<string, string> {
  const map: Map<string, string> = new Map<string, string>();
  if (!jsonStr || !jsonStr.trim()) {
    return map;
  }
  try {
    const parsed: Record<string, string> = JSON.parse(jsonStr) as Record<string, string>;
    const keys: string[] = Object.keys(parsed);
    for (let i = 0; i < keys.length; i++) {
      const key: string = keys[i].trim();
      const rawVal: string = parsed[keys[i]];
      if (key.length > 0 && rawVal !== undefined && rawVal !== null) {
        map.set(key, String(rawVal).trim());
      }
    }
  } catch (_err) {
    return map;
  }
  return map;
}

export function loadRawDict(context: common.UIAbilityContext, rawFileName: string): Map<string, string> {
  try {
    const bytes: Uint8Array = context.resourceManager.getRawFileContentSync(rawFileName);
    const decoder: util.TextDecoder = util.TextDecoder.create('utf-8');
    const text: string = decoder.decodeToString(bytes);
    return parseObjectJsonToMap(text);
  } catch (_err) {
    return new Map<string, string>();
  }
}

export async function loadSettings(context: common.UIAbilityContext): Promise<UserSettings> {
  const defaults: UserSettings = defaultUserSettings();
  try {
    const prefs: preferences.Preferences = await getPrefs(context);
    const raw: string = (await prefs.get(KEY_SETTINGS, '')) as string;
    if (!raw) {
      return defaults;
    }
    const parsed: Partial<UserSettings> = JSON.parse(raw) as Partial<UserSettings>;
    const toneStyle: ToneStyleId =
      parsed.toneStyle === 'tone2' || parsed.toneStyle === 'normal' ? parsed.toneStyle : 'tone';
    const mode: TranslateMode = parsed.mode === 'to_pinyin' ? 'to_pinyin' : 'to_aminoac';
    const opts = parsed.options || defaultTranslationOptions();
    return {
      toneStyle: toneStyle,
      isDark: Boolean(parsed.isDark),
      mode: mode,
      maxHistory:
        typeof parsed.maxHistory === 'number' && parsed.maxHistory >= 5 && parsed.maxHistory <= 200
          ? Math.floor(parsed.maxHistory)
          : defaults.maxHistory,
      options: {
        reverseWordOrder:
          typeof opts.reverseWordOrder === 'boolean' ? opts.reverseWordOrder : true,
        reverseSentenceOrder:
          typeof opts.reverseSentenceOrder === 'boolean' ? opts.reverseSentenceOrder : true,
        keepAscii: typeof opts.keepAscii === 'boolean' ? opts.keepAscii : false,
        autoCapitalize: typeof opts.autoCapitalize === 'boolean' ? opts.autoCapitalize : true,
        trimPunctSpace: typeof opts.trimPunctSpace === 'boolean' ? opts.trimPunctSpace : false,
        normalizeAsciiPunct:
          typeof opts.normalizeAsciiPunct === 'boolean' ? opts.normalizeAsciiPunct : false,
      },
      ttsSpeed:
        typeof parsed.ttsSpeed === 'number' && parsed.ttsSpeed >= 0.5 && parsed.ttsSpeed <= 2.0
          ? parsed.ttsSpeed
          : defaults.ttsSpeed,
      ttsReverse: typeof parsed.ttsReverse === 'boolean' ? parsed.ttsReverse : defaults.ttsReverse,
    };
  } catch (_err) {
    return defaults;
  }
}

export async function saveSettings(
  context: common.UIAbilityContext,
  settings: UserSettings
): Promise<void> {
  const prefs: preferences.Preferences = await getPrefs(context);
  await prefs.put(KEY_SETTINGS, JSON.stringify(settings));
  await prefs.flush();
}

export function pruneHistory(records: HistoryRecord[], maxItems: number): HistoryRecord[] {
  let pinnedCount: number = 0;
  for (let i = 0; i < records.length; i++) {
    if (records[i].pinned) {
      pinnedCount++;
    }
  }
  const keepUnpinned: number = Math.max(0, maxItems - pinnedCount);
  let keptUnpinned: number = 0;
  const result: HistoryRecord[] = [];
  for (let i = 0; i < records.length; i++) {
    const rec: HistoryRecord = records[i];
    if (rec.pinned) {
      result.push(rec);
    } else if (keptUnpinned < keepUnpinned) {
      result.push(rec);
      keptUnpinned++;
    }
  }
  return result;
}

export async function loadHistory(context: common.UIAbilityContext): Promise<HistoryRecord[]> {
  try {
    const prefs: preferences.Preferences = await getPrefs(context);
    const raw: string = (await prefs.get(KEY_HISTORY, '[]')) as string;
    const parsed: HistoryRecord[] = JSON.parse(raw) as HistoryRecord[];
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed;
  } catch (_err) {
    return [];
  }
}

export async function saveHistory(
  context: common.UIAbilityContext,
  records: HistoryRecord[]
): Promise<void> {
  const prefs: preferences.Preferences = await getPrefs(context);
  await prefs.put(KEY_HISTORY, JSON.stringify(records));
  await prefs.flush();
}

export async function loadCustomDict(context: common.UIAbilityContext): Promise<Map<string, string>> {
  const prefs: preferences.Preferences = await getPrefs(context);
  const initialized: boolean = (await prefs.get(KEY_DICT_INITIALIZED, false)) as boolean;
  if (!initialized) {
    const seeded: Map<string, string> = loadRawDict(context, 'default_dict.json');
    await saveCustomDict(context, seeded);
    await prefs.put(KEY_DICT_INITIALIZED, true);
    await prefs.flush();
    return seeded;
  }
  const raw: string = (await prefs.get(KEY_CUSTOM_DICT, '{}')) as string;
  return parseObjectJsonToMap(raw);
}

export async function saveCustomDict(
  context: common.UIAbilityContext,
  dict: Map<string, string>
): Promise<void> {
  const prefs: preferences.Preferences = await getPrefs(context);
  await prefs.put(KEY_CUSTOM_DICT, mapToObjectJson(dict));
  await prefs.put(KEY_DICT_INITIALIZED, true);
  await prefs.flush();
}
