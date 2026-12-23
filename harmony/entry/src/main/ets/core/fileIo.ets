/**
 * HarmonyOS 文件选择与读写（支持导入/保存 .txt、.srt、.vtt，UTF-8）。
 */
import { picker, fileIo as fs } from '@kit.CoreFileKit';
import { common } from '@kit.AbilityKit';
import { util } from '@kit.ArkTS';

export interface PickedTextFile {
  fileName: string;
  content: string;
}

function extractFileName(uri: string): string {
  const decoded: string = decodeURIComponent(uri);
  const idx: number = decoded.lastIndexOf('/');
  return idx >= 0 ? decoded.substring(idx + 1) : decoded;
}

export async function pickTextFile(context: common.UIAbilityContext): Promise<PickedTextFile | null> {
  const selectOpts: picker.DocumentSelectOptions = new picker.DocumentSelectOptions();
  selectOpts.maxSelectNumber = 1;
  selectOpts.fileSuffixFilters = ['.txt', '.srt', '.vtt', '.md'];

  const documentPicker: picker.DocumentViewPicker = new picker.DocumentViewPicker(context);
  const uris: string[] = await documentPicker.select(selectOpts);
  if (!uris || uris.length === 0) {
    return null;
  }
  const uri: string = uris[0];
  const file: fs.File = fs.openSync(uri, fs.OpenMode.READ_ONLY);
  try {
    const stat: fs.Stat = fs.statSync(file.fd);
    const buf: ArrayBuffer = new ArrayBuffer(stat.size);
    fs.readSync(file.fd, buf);
    const decoder: util.TextDecoder = util.TextDecoder.create('utf-8');
    const content: string = decoder.decodeToString(new Uint8Array(buf));
    return {
      fileName: extractFileName(uri),
      content: content,
    };
  } finally {
    fs.closeSync(file);
  }
}

export async function saveTextFile(
  context: common.UIAbilityContext,
  suggestedName: string,
  content: string
): Promise<string | null> {
  const saveOpts: picker.DocumentSaveOptions = new picker.DocumentSaveOptions();
  saveOpts.newFileNames = [suggestedName];

  const documentPicker: picker.DocumentViewPicker = new picker.DocumentViewPicker(context);
  const uris: string[] = await documentPicker.save(saveOpts);
  if (!uris || uris.length === 0) {
    return null;
  }
  const uri: string = uris[0];
  const file: fs.File = fs.openSync(uri, fs.OpenMode.READ_WRITE | fs.OpenMode.TRUNC | fs.OpenMode.CREATE);
  try {
    const encoder: util.TextEncoder = new util.TextEncoder();
    const encoded: Uint8Array = encoder.encodeInto(content);
    fs.writeSync(file.fd, encoded.buffer);
    return uri;
  } finally {
    fs.closeSync(file);
  }
}
