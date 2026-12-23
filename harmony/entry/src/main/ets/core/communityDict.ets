/**
 * 社区词库拉取与校验（复用仓库 GitHub dicts/ 静态 JSON 与 Issue 投稿入口）。
 * 对齐 Python 版 core/community_dict.py。
 */
import { http } from '@kit.NetworkKit';
import { CommunityDictPack } from '../model/types';
import { parseObjectJsonToMap } from './storage';

export const DEFAULT_COMMUNITY_BASE_URL: string =
  'https://raw.githubusercontent.com/Aminoacteam/AminoacTranslate/main/dicts/';
export const DICT_SUBMISSION_URL: string =
  'https://github.com/Aminoacteam/AminoacTranslate/issues/new?template=dict_submission.yml';

interface CommunityIndexPayload {
  packs?: CommunityDictPack[];
}

export function validatePackFilename(fileName: string): string {
  const clean: string = fileName.trim();
  if (
    clean.length === 0 ||
    clean.indexOf('/') !== -1 ||
    clean.indexOf('\\') !== -1 ||
    clean.indexOf('..') !== -1 ||
    !clean.toLowerCase().endsWith('.json')
  ) {
    throw new Error(`非法的词库文件名: ${fileName}`);
  }
  return clean;
}

function buildUrl(baseUrl: string, fileName: string): string {
  const normalizedBase: string = baseUrl.endsWith('/') ? baseUrl : baseUrl + '/';
  return normalizedBase + fileName;
}

async function fetchText(url: string, timeoutMs: number = 8000): Promise<string> {
  const httpRequest: http.HttpRequest = http.createHttp();
  try {
    const resp: http.HttpResponse = await httpRequest.request(url, {
      method: http.RequestMethod.GET,
      connectTimeout: timeoutMs,
      readTimeout: timeoutMs,
      expectDataType: http.HttpDataType.STRING,
      header: {
        'User-Agent': 'AminoacTranslate-HarmonyOS',
      },
    });
    if (resp.responseCode < 200 || resp.responseCode >= 300) {
      throw new Error(`HTTP ${resp.responseCode}`);
    }
    return String(resp.result);
  } finally {
    httpRequest.destroy();
  }
}

export async function fetchCommunityIndex(
  baseUrl: string = DEFAULT_COMMUNITY_BASE_URL
): Promise<CommunityDictPack[]> {
  const url: string = buildUrl(baseUrl, 'index.json');
  const raw: string = await fetchText(url);
  const payload: CommunityIndexPayload = JSON.parse(raw) as CommunityIndexPayload;
  if (!payload || !Array.isArray(payload.packs)) {
    throw new Error('社区词库索引格式无效');
  }
  const result: CommunityDictPack[] = [];
  for (let i = 0; i < payload.packs.length; i++) {
    const pack: CommunityDictPack = payload.packs[i];
    if (pack && pack.file) {
      result.push(pack);
    }
  }
  return result;
}

export async function fetchCommunityDict(
  fileName: string,
  baseUrl: string = DEFAULT_COMMUNITY_BASE_URL
): Promise<Map<string, string>> {
  const safeName: string = validatePackFilename(fileName);
  const url: string = buildUrl(baseUrl, safeName);
  const raw: string = await fetchText(url);
  const map: Map<string, string> = parseObjectJsonToMap(raw);
  if (map.size === 0) {
    throw new Error('社区词库内容为空或格式无效');
  }
  return map;
}
