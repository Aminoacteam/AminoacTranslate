/**
 * Aminoac 翻译 HarmonyOS NEXT 主界面（ArkUI 声明式 UI）。
 * 对齐 Flet 版核心功能：
 * - 正/逆向模式切换（逆向模式自动将音调下拉框切换至左侧）
 * - 三种音调风格：古韵 / 音韵 / 无声调
 * - 逐词对照弹窗（支持一键加入词典、复制 Markdown）
 * - 自定义词典弹窗（增删改、搜索、本地常用词包与 GitHub 社区词库拉取、Issue 投稿）
 * - 翻译规则设置弹窗（6 项开关 + 历史上限 + 朗读倍速）
 * - 历史记录（置顶保护、搜索、回填、复制、单条删除、清空非置顶）
 * - 文件导入/导出（.txt / .srt / .vtt UTF-8）与离线朗读（CoreSpeechKit）
 */
import { common, Want } from '@kit.AbilityKit';
import { pasteboard } from '@kit.BasicServicesKit';
import { promptAction } from '@kit.ArkUI';
import {
  BreakdownRow,
  CommunityDictPack,
  HistoryRecord,
  TONE_STYLES,
  ToneStyleId,
  TranslateMode,
  TranslationOptions,
  UserSettings,
  defaultTranslationOptions,
} from '../model/types';
import {
  detectAndTranslate,
  formatBreakdown,
  getSourceLabel,
  reverseAminoacToPinyin,
  translateBreakdown,
} from '../core/translate';
import { isSubtitleFile, translateSrt, translateVtt } from '../core/subtitle';
import {
  loadCustomDict,
  loadHistory,
  loadRawDict,
  loadSettings,
  pruneHistory,
  saveCustomDict,
  saveHistory,
  saveSettings,
} from '../core/storage';
import {
  DICT_SUBMISSION_URL,
  fetchCommunityDict,
  fetchCommunityIndex,
} from '../core/communityDict';
import { PickedTextFile, pickTextFile, saveTextFile } from '../core/fileIo';
import { HarmonyTtsService } from '../core/tts';

interface DictEntry {
  key: string;
  value: string;
}

function formatTimestamp(): string {
  const now: Date = new Date();
  const pad = (n: number): string => (n < 10 ? `0${n}` : `${n}`);
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())} ${pad(now.getHours())}:${pad(now.getMinutes())}`;
}

@Entry
@Component
struct Index {
  private ttsService: HarmonyTtsService = new HarmonyTtsService();
  private customDict: Map<string, string> = new Map<string, string>();

  @State private inputText: string = '';
  @State private outputText: string = '';
  @State private toneStyle: ToneStyleId = 'tone';
  @State private mode: TranslateMode = 'to_aminoac';
  @State private isDark: boolean = false;
  @State private maxHistory: number = 20;
  @State private ttsSpeed: number = 1.0;
  @State private reverseWordOrder: boolean = true;
  @State private reverseSentenceOrder: boolean = true;
  @State private keepAscii: boolean = false;
  @State private autoCapitalize: boolean = true;
  @State private trimPunctSpace: boolean = false;
  @State private normalizeAsciiPunct: boolean = false;

  @State private historyList: HistoryRecord[] = [];
  @State private historyQuery: string = '';
  @State private isSpeaking: boolean = false;
  @State private importedFileName: string = '';

  // 弹窗状态
  @State private showBreakdownSheet: boolean = false;
  @State private breakdownRows: BreakdownRow[] = [];

  @State private showDictSheet: boolean = false;
  @State private dictEntries: DictEntry[] = [];
  @State private dictSearchQuery: string = '';
  @State private dictNewKey: string = '';
  @State private dictNewValue: string = '';
  @State private communityPacks: CommunityDictPack[] = [];
  @State private isLoadingCommunity: boolean = false;
  @State private communityStatus: string = '';

  @State private showSettingsSheet: boolean = false;

  aboutToAppear(): void {
    this.bootstrap();
  }

  aboutToDisappear(): void {
    this.ttsService.shutdown();
  }

  private getAbilityContext(): common.UIAbilityContext {
    return getContext(this) as common.UIAbilityContext;
  }

  private currentOptions(): TranslationOptions {
    return {
      reverseWordOrder: this.reverseWordOrder,
      reverseSentenceOrder: this.reverseSentenceOrder,
      keepAscii: this.keepAscii,
      autoCapitalize: this.autoCapitalize,
      trimPunctSpace: this.trimPunctSpace,
      normalizeAsciiPunct: this.normalizeAsciiPunct,
    };
  }

  private async bootstrap(): Promise<void> {
    const ctx: common.UIAbilityContext = this.getAbilityContext();
    const settings: UserSettings = await loadSettings(ctx);
    this.toneStyle = settings.toneStyle;
    this.isDark = settings.isDark;
    this.mode = settings.mode;
    this.maxHistory = settings.maxHistory;
    this.ttsSpeed = settings.ttsSpeed;
    this.reverseWordOrder = settings.options.reverseWordOrder;
    this.reverseSentenceOrder = settings.options.reverseSentenceOrder;
    this.keepAscii = settings.options.keepAscii;
    this.autoCapitalize = settings.options.autoCapitalize;
    this.trimPunctSpace = settings.options.trimPunctSpace;
    this.normalizeAsciiPunct = settings.options.normalizeAsciiPunct;

    this.customDict = await loadCustomDict(ctx);
    this.refreshDictEntries();
    this.historyList = await loadHistory(ctx);
  }

  private async persistSettings(): Promise<void> {
    const ctx: common.UIAbilityContext = this.getAbilityContext();
    const settings: UserSettings = {
      toneStyle: this.toneStyle,
      isDark: this.isDark,
      mode: this.mode,
      maxHistory: this.maxHistory,
      options: this.currentOptions(),
      ttsSpeed: this.ttsSpeed,
      ttsReverse: true,
    };
    await saveSettings(ctx, settings);
  }

  private refreshDictEntries(): void {
    const list: DictEntry[] = [];
    this.customDict.forEach((value: string, key: string) => {
      list.push({ key: key, value: value });
    });
    list.sort((a: DictEntry, b: DictEntry) => a.key.localeCompare(b.key));
    this.dictEntries = list;
  }

  private filteredDictEntries(): DictEntry[] {
    const q: string = this.dictSearchQuery.trim().toLowerCase();
    if (!q) {
      return this.dictEntries;
    }
    return this.dictEntries.filter(
      (item: DictEntry) =>
        item.key.toLowerCase().indexOf(q) !== -1 || item.value.toLowerCase().indexOf(q) !== -1
    );
  }

  private filteredHistory(): HistoryRecord[] {
    const q: string = this.historyQuery.trim().toLowerCase();
    if (!q) {
      return this.historyList;
    }
    return this.historyList.filter(
      (rec: HistoryRecord) =>
        rec.input.toLowerCase().indexOf(q) !== -1 || rec.output.toLowerCase().indexOf(q) !== -1
    );
  }

  private toneStyleName(id: ToneStyleId): string {
    for (let i = 0; i < TONE_STYLES.length; i++) {
      if (TONE_STYLES[i].id === id) {
        return TONE_STYLES[i].name;
      }
    }
    return '古韵';
  }

  private toneStyleIndex(): number {
    for (let i = 0; i < TONE_STYLES.length; i++) {
      if (TONE_STYLES[i].id === this.toneStyle) {
        return i;
      }
    }
    return 0;
  }

  private toast(message: string): void {
    promptAction.showToast({ message: message, duration: 1800 });
  }

  private async copyToClipboard(text: string, hint: string): Promise<void> {
    if (!text) {
      this.toast('没有可复制的内容');
      return;
    }
    try {
      const data: pasteboard.PasteData = pasteboard.createData(pasteboard.MIMETYPE_TEXT_PLAIN, text);
      await pasteboard.getSystemPasteboard().setData(data);
      this.toast(hint);
    } catch (_err) {
      this.toast('复制失败');
    }
  }

  private runTranslate(recordHistory: boolean = true): void {
    const text: string = this.inputText;
    if (!text.trim()) {
      this.toast('请先输入待翻译文本');
      return;
    }
    const opts: TranslationOptions = this.currentOptions();
    let result: string = '';
    if (this.mode === 'to_aminoac') {
      if (this.importedFileName && isSubtitleFile(this.importedFileName)) {
        if (this.importedFileName.toLowerCase().endsWith('.vtt')) {
          result = translateVtt(text, this.toneStyle, this.customDict, opts);
        } else {
          result = translateSrt(text, this.toneStyle, this.customDict, opts);
        }
      } else {
        result = detectAndTranslate(text, this.toneStyle, this.customDict, opts);
      }
    } else {
      result = reverseAminoacToPinyin(text, this.toneStyle, this.customDict, opts);
    }
    this.outputText = result;

    if (recordHistory && result.trim().length > 0) {
      const label: string =
        this.mode === 'to_aminoac' ? this.toneStyleName(this.toneStyle) : '逆向还原';
      const entry: HistoryRecord = {
        timestamp: formatTimestamp(),
        input: text.trim().substring(0, 500),
        output: result.trim().substring(0, 500),
        style: label,
        pinned: false,
      };
      const updated: HistoryRecord[] = [entry];
      for (let i = 0; i < this.historyList.length; i++) {
        updated.push(this.historyList[i]);
      }
      this.historyList = pruneHistory(updated, this.maxHistory);
      saveHistory(this.getAbilityContext(), this.historyList);
    }
  }

  private toggleMode(): void {
    this.mode = this.mode === 'to_aminoac' ? 'to_pinyin' : 'to_aminoac';
    if (this.outputText.trim().length > 0) {
      const prevOutput: string = this.outputText;
      this.outputText = this.inputText;
      this.inputText = prevOutput;
    }
    this.persistSettings();
  }

  private openBreakdown(): void {
    if (!this.inputText.trim()) {
      this.toast('请先输入原文');
      return;
    }
    if (this.mode !== 'to_aminoac') {
      this.toast('逐词对照仅支持正向翻译模式');
      return;
    }
    this.breakdownRows = translateBreakdown(
      this.inputText,
      this.toneStyle,
      this.customDict,
      this.currentOptions()
    );
    this.showBreakdownSheet = true;
  }

  private async addDictEntry(key: string, value: string): Promise<void> {
    const k: string = key.trim();
    const v: string = value.trim();
    if (!k) {
      this.toast('词条原文不能为空');
      return;
    }
    this.customDict.set(k, v);
    this.refreshDictEntries();
    await saveCustomDict(this.getAbilityContext(), this.customDict);
    this.toast(`已保存词条：${k}`);
  }

  private async deleteDictEntry(key: string): Promise<void> {
    this.customDict.delete(key);
    this.refreshDictEntries();
    await saveCustomDict(this.getAbilityContext(), this.customDict);
    this.toast(`已删除：${key}`);
  }

  private async loadBundledCommonPhrases(): Promise<void> {
    const ctx: common.UIAbilityContext = this.getAbilityContext();
    const pack: Map<string, string> = loadRawDict(ctx, 'common_phrases.json');
    let count: number = 0;
    pack.forEach((value: string, key: string) => {
      this.customDict.set(key, value);
      count++;
    });
    this.refreshDictEntries();
    await saveCustomDict(ctx, this.customDict);
    this.communityStatus = `已合并内置常用词包（${count} 条）`;
    this.toast(this.communityStatus);
  }

  private async loadCommunityPacks(): Promise<void> {
    this.isLoadingCommunity = true;
    this.communityStatus = '正在拉取社区词库索引...';
    try {
      const packs: CommunityDictPack[] = await fetchCommunityIndex();
      this.communityPacks = packs;
      this.communityStatus = `已加载 ${packs.length} 个社区词包`;
    } catch (err) {
      this.communityStatus = `拉取失败：${String(err)}`;
    } finally {
      this.isLoadingCommunity = false;
    }
  }

  private async installCommunityPack(pack: CommunityDictPack): Promise<void> {
    this.isLoadingCommunity = true;
    this.communityStatus = `正在拉取 ${pack.name}...`;
    try {
      const entries: Map<string, string> = await fetchCommunityDict(pack.file);
      let count: number = 0;
      entries.forEach((value: string, key: string) => {
        this.customDict.set(key, value);
        count++;
      });
      this.refreshDictEntries();
      await saveCustomDict(this.getAbilityContext(), this.customDict);
      this.communityStatus = `已合并「${pack.name}」（${count} 条）`;
      this.toast(this.communityStatus);
    } catch (err) {
      this.communityStatus = `合并失败：${String(err)}`;
    } finally {
      this.isLoadingCommunity = false;
    }
  }

  private openSubmissionUrl(): void {
    const ctx: common.UIAbilityContext = this.getAbilityContext();
    const want: Want = {
      action: 'ohos.want.action.viewData',
      entities: ['entity.system.browsable'],
      uri: DICT_SUBMISSION_URL,
    };
    ctx.startAbility(want).catch(() => {
      this.copyToClipboard(DICT_SUBMISSION_URL, '无法打开浏览器，已复制投稿链接');
    });
  }

  private async handleImportFile(): Promise<void> {
    try {
      const picked: PickedTextFile | null = await pickTextFile(this.getAbilityContext());
      if (picked === null) {
        return;
      }
      this.importedFileName = picked.fileName;
      this.inputText = picked.content;
      this.toast(`已导入 ${picked.fileName}`);
      this.runTranslate(true);
    } catch (err) {
      this.toast(`导入失败：${String(err)}`);
    }
  }

  private async handleExportFile(): Promise<void> {
    if (!this.outputText.trim()) {
      this.toast('没有可导出的译文');
      return;
    }
    const baseName: string = this.importedFileName ? this.importedFileName : 'aminoac_output.txt';
    const suggested: string =
      isSubtitleFile(baseName) ? `aminoac_${baseName}` : `${baseName.replace(/\.[^.]+$/, '')}_aminoac.txt`;
    try {
      const savedUri: string | null = await saveTextFile(
        this.getAbilityContext(),
        suggested,
        this.outputText
      );
      if (savedUri !== null) {
        this.toast('已导出译文文件');
      }
    } catch (err) {
      this.toast(`导出失败：${String(err)}`);
    }
  }

  private async handleSpeak(): Promise<void> {
    if (this.isSpeaking) {
      this.ttsService.stop();
      this.isSpeaking = false;
      return;
    }
    const text: string = this.outputText.trim() || this.inputText.trim();
    if (!text) {
      this.toast('没有可朗读的文本');
      return;
    }
    try {
      this.isSpeaking = true;
      await this.ttsService.speak(text, this.ttsSpeed);
    } catch (_err) {
      this.isSpeaking = false;
      this.toast('当前设备暂不支持离线语音合成');
    }
  }

  private togglePin(index: number): void {
    const updated: HistoryRecord[] = [];
    for (let i = 0; i < this.historyList.length; i++) {
      const rec: HistoryRecord = this.historyList[i];
      if (i === index) {
        updated.push({
          timestamp: rec.timestamp,
          input: rec.input,
          output: rec.output,
          style: rec.style,
          pinned: !rec.pinned,
        });
      } else {
        updated.push(rec);
      }
    }
    this.historyList = updated;
    saveHistory(this.getAbilityContext(), this.historyList);
  }

  private deleteHistoryItem(index: number): void {
    const updated: HistoryRecord[] = [];
    for (let i = 0; i < this.historyList.length; i++) {
      if (i !== index) {
        updated.push(this.historyList[i]);
      }
    }
    this.historyList = updated;
    saveHistory(this.getAbilityContext(), this.historyList);
  }

  private clearUnpinnedHistory(): void {
    const kept: HistoryRecord[] = this.historyList.filter((rec: HistoryRecord) => rec.pinned);
    this.historyList = kept;
    saveHistory(this.getAbilityContext(), this.historyList);
    this.toast('已清空非置顶记录');
  }

  private bgColor(): string {
    return this.isDark ? '#0F172A' : '#F4F6FA';
  }

  private cardColor(): string {
    return this.isDark ? '#1E293B' : '#FFFFFF';
  }

  private textColor(): string {
    return this.isDark ? '#F1F5F9' : '#0F172A';
  }

  private subTextColor(): string {
    return this.isDark ? '#94A3B8' : '#64748B';
  }

  private borderColor(): string {
    return this.isDark ? '#334155' : '#E2E8F0';
  }

  private accentColor(): string {
    return '#3B82F6';
  }

  @Builder
  private ToneStyleSelector() {
    Select([
      { value: '古韵' },
      { value: '音韵' },
      { value: '无声调' },
    ])
      .selected(this.toneStyleIndex())
      .value(this.toneStyleName(this.toneStyle))
      .font({ size: 13 })
      .fontColor(this.textColor())
      .selectedOptionFont({ size: 13 })
      .optionFont({ size: 13 })
      .onSelect((index: number) => {
        if (index >= 0 && index < TONE_STYLES.length) {
          this.toneStyle = TONE_STYLES[index].id;
          this.persistSettings();
          if (this.inputText.trim().length > 0 && this.mode === 'to_aminoac') {
            this.runTranslate(false);
          }
        }
      })
  }

  @Builder
  private BreakdownSheetBuilder() {
    Column({ space: 12 }) {
      Row() {
        Text('逐词对照表')
          .fontSize(18)
          .fontWeight(FontWeight.Bold)
          .fontColor(this.textColor())
        Blank()
        Button('复制 MD')
          .fontSize(12)
          .height(32)
          .onClick(() => {
            this.copyToClipboard(formatBreakdown(this.breakdownRows, 'md'), '已复制 Markdown 表格');
          })
      }
      .width('100%')

      List({ space: 8 }) {
        ForEach(this.breakdownRows, (row: BreakdownRow, idx: number) => {
          ListItem() {
            Row({ space: 8 }) {
              Text(row.word)
                .fontSize(14)
                .fontWeight(FontWeight.Medium)
                .fontColor(this.textColor())
                .layoutWeight(1.2)
              Text(row.pinyin)
                .fontSize(13)
                .fontColor(this.subTextColor())
                .layoutWeight(1.2)
              Text(row.result)
                .fontSize(14)
                .fontColor(this.accentColor())
                .layoutWeight(1.3)
              Text(getSourceLabel(row.source))
                .fontSize(11)
                .fontColor(this.subTextColor())
                .width(36)
              if (row.source === 'pinyin') {
                Button('+')
                  .fontSize(12)
                  .width(28)
                  .height(28)
                  .padding(0)
                  .onClick(() => {
                    this.addDictEntry(row.word, row.result);
                  })
              }
            }
            .width('100%')
            .padding({ left: 10, right: 10, top: 8, bottom: 8 })
            .borderRadius(8)
            .backgroundColor(this.bgColor())
          }
        }, (row: BreakdownRow, idx: number) => `${idx}_${row.word}_${row.result}`)
      }
      .layoutWeight(1)
      .width('100%')
    }
    .padding(16)
    .width('100%')
    .height('100%')
    .backgroundColor(this.cardColor())
  }

  @Builder
  private DictSheetBuilder() {
    Column({ space: 10 }) {
      Row({ space: 8 }) {
        Text(`自定义词典 (${this.dictEntries.length})`)
          .fontSize(18)
          .fontWeight(FontWeight.Bold)
          .fontColor(this.textColor())
        Blank()
        Button('投稿词库')
          .fontSize(12)
          .height(30)
          .onClick(() => {
            this.openSubmissionUrl();
          })
      }
      .width('100%')

      // 新增词条
      Row({ space: 8 }) {
        TextInput({ placeholder: '原文（如 阿米诺斯）', text: this.dictNewKey })
          .layoutWeight(1)
          .height(38)
          .fontColor(this.textColor())
          .onChange((val: string) => {
            this.dictNewKey = val;
          })
        TextInput({ placeholder: '译文（如 Aminoac）', text: this.dictNewValue })
          .layoutWeight(1)
          .height(38)
          .fontColor(this.textColor())
          .onChange((val: string) => {
            this.dictNewValue = val;
          })
        Button('添加')
          .height(38)
          .fontSize(13)
          .onClick(() => {
            this.addDictEntry(this.dictNewKey, this.dictNewValue);
            this.dictNewKey = '';
            this.dictNewValue = '';
          })
      }
      .width('100%')

      // 词库操作栏
      Row({ space: 8 }) {
        Button('导入内置常用词')
          .fontSize(12)
          .height(32)
          .onClick(() => {
            this.loadBundledCommonPhrases();
          })
        Button(this.isLoadingCommunity ? '加载中...' : '拉取社区词库')
          .fontSize(12)
          .height(32)
          .enabled(!this.isLoadingCommunity)
          .onClick(() => {
            this.loadCommunityPacks();
          })
      }
      .width('100%')

      if (this.communityStatus.length > 0) {
        Text(this.communityStatus)
          .fontSize(12)
          .fontColor(this.subTextColor())
          .width('100%')
      }

      if (this.communityPacks.length > 0) {
        Column({ space: 6 }) {
          ForEach(this.communityPacks, (pack: CommunityDictPack) => {
            Row({ space: 8 }) {
              Column({ space: 2 }) {
                Text(`${pack.name} (${pack.count})`)
                  .fontSize(13)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(this.textColor())
                Text(pack.description)
                  .fontSize(11)
                  .fontColor(this.subTextColor())
              }
              .alignItems(HorizontalAlign.Start)
              .layoutWeight(1)
              Button('合并')
                .fontSize(12)
                .height(28)
                .onClick(() => {
                  this.installCommunityPack(pack);
                })
            }
            .width('100%')
            .padding(8)
            .borderRadius(8)
            .backgroundColor(this.bgColor())
          }, (pack: CommunityDictPack) => pack.id)
        }
        .width('100%')
      }

      // 搜索框
      TextInput({ placeholder: '搜索词条...', text: this.dictSearchQuery })
        .height(36)
        .fontColor(this.textColor())
        .onChange((val: string) => {
          this.dictSearchQuery = val;
        })

      List({ space: 6 }) {
        ForEach(this.filteredDictEntries(), (item: DictEntry) => {
          ListItem() {
            Row({ space: 8 }) {
              Text(item.key)
                .fontSize(14)
                .fontWeight(FontWeight.Medium)
                .fontColor(this.textColor())
                .layoutWeight(1)
              Text('→')
                .fontSize(12)
                .fontColor(this.subTextColor())
              Text(item.value)
                .fontSize(14)
                .fontColor(this.accentColor())
                .layoutWeight(1)
              Button('删')
                .fontSize(11)
                .height(26)
                .padding({ left: 8, right: 8 })
                .backgroundColor('#EF4444')
                .onClick(() => {
                  this.deleteDictEntry(item.key);
                })
            }
            .width('100%')
            .padding({ left: 10, right: 10, top: 6, bottom: 6 })
            .borderRadius(8)
            .backgroundColor(this.bgColor())
          }
        }, (item: DictEntry) => item.key)
      }
      .layoutWeight(1)
      .width('100%')
    }
    .padding(16)
    .width('100%')
    .height('100%')
    .backgroundColor(this.cardColor())
  }

  @Builder
  private SettingsRow(label: string, desc: string, isOn: boolean, onChanged: (val: boolean) => void) {
    Row() {
      Column({ space: 2 }) {
        Text(label)
          .fontSize(14)
          .fontColor(this.textColor())
        Text(desc)
          .fontSize(11)
          .fontColor(this.subTextColor())
      }
      .alignItems(HorizontalAlign.Start)
      .layoutWeight(1)
      Toggle({ type: ToggleType.Switch, isOn: isOn })
        .onChange((checked: boolean) => {
          onChanged(checked);
          this.persistSettings();
          if (this.inputText.trim().length > 0) {
            this.runTranslate(false);
          }
        })
    }
    .width('100%')
    .padding({ top: 6, bottom: 6 })
  }

  @Builder
  private SettingsSheetBuilder() {
    Scroll() {
      Column({ space: 8 }) {
        Row() {
          Text('翻译规则与偏好')
            .fontSize(18)
            .fontWeight(FontWeight.Bold)
            .fontColor(this.textColor())
          Blank()
          Button('恢复默认')
            .fontSize(12)
            .height(30)
            .onClick(() => {
              const def: TranslationOptions = defaultTranslationOptions();
              this.reverseWordOrder = def.reverseWordOrder;
              this.reverseSentenceOrder = def.reverseSentenceOrder;
              this.keepAscii = def.keepAscii;
              this.autoCapitalize = def.autoCapitalize;
              this.trimPunctSpace = def.trimPunctSpace;
              this.normalizeAsciiPunct = def.normalizeAsciiPunct;
              this.ttsSpeed = 1.0;
              this.maxHistory = 20;
              this.persistSettings();
              this.toast('已恢复默认规则');
            })
        }
        .width('100%')

        this.SettingsRow('反转词序', '句内按词倒序并自动翻转成对括号方向', this.reverseWordOrder,
          (v: boolean) => { this.reverseWordOrder = v; })
        this.SettingsRow('反转句序', '多句文本按句号/叹号/问号倒序排列', this.reverseSentenceOrder,
          (v: boolean) => { this.reverseSentenceOrder = v; })
        this.SettingsRow('保留英文与数字', '不倒转纯 ASCII 单词与数字', this.keepAscii,
          (v: boolean) => { this.keepAscii = v; })
        this.SettingsRow('句首自动大写', '译文每句首字母自动大写', this.autoCapitalize,
          (v: boolean) => { this.autoCapitalize = v; })
        this.SettingsRow('移除中文标点后空格', '紧凑排版中文标点后的空白', this.trimPunctSpace,
          (v: boolean) => { this.trimPunctSpace = v; })
        this.SettingsRow('中文标点转英文标点', '输出使用半角标点符号', this.normalizeAsciiPunct,
          (v: boolean) => { this.normalizeAsciiPunct = v; })

        Divider().color(this.borderColor()).margin({ top: 6, bottom: 6 })

        Row() {
          Text(`朗读语速：${this.ttsSpeed.toFixed(1)}x`)
            .fontSize(14)
            .fontColor(this.textColor())
        }
        .width('100%')
        Slider({ value: this.ttsSpeed, min: 0.5, max: 2.0, step: 0.1 })
          .onChange((val: number) => {
            this.ttsSpeed = val;
            this.persistSettings();
          })

        Row() {
          Text(`历史记录上限（非置顶）：${this.maxHistory} 条`)
            .fontSize(14)
            .fontColor(this.textColor())
        }
        .width('100%')
        Slider({ value: this.maxHistory, min: 5, max: 100, step: 5 })
          .onChange((val: number) => {
            this.maxHistory = Math.floor(val);
            this.historyList = pruneHistory(this.historyList, this.maxHistory);
            this.persistSettings();
            saveHistory(this.getAbilityContext(), this.historyList);
          })

        Text('说明：HarmonyOS NEXT 版离线使用 pinyin-pro 与自定义词典最长匹配，与桌面版 jieba 分词在个别多字词切分上可能略有差异。')
          .fontSize(11)
          .fontColor(this.subTextColor())
          .margin({ top: 8 })
      }
      .padding(16)
      .width('100%')
    }
    .width('100%')
    .height('100%')
    .backgroundColor(this.cardColor())
  }

  build() {
    Column() {
      // 顶部标题栏
      Row({ space: 10 }) {
        Image($r('app.media.app_icon'))
          .width(30)
          .height(30)
          .borderRadius(8)
        Text('Aminoac 翻译')
          .fontSize(18)
          .fontWeight(FontWeight.Bold)
          .fontColor(this.textColor())
        Text('V2.4.0')
          .fontSize(10)
          .fontColor('#FFFFFF')
          .padding({ left: 6, right: 6, top: 2, bottom: 2 })
          .borderRadius(10)
          .backgroundColor(this.accentColor())
        Blank()
        Button('词典')
          .fontSize(12)
          .height(30)
          .backgroundColor(this.cardColor())
          .fontColor(this.textColor())
          .border({ width: 1, color: this.borderColor() })
          .onClick(() => {
            this.refreshDictEntries();
            this.showDictSheet = true;
          })
        Button('规则')
          .fontSize(12)
          .height(30)
          .backgroundColor(this.cardColor())
          .fontColor(this.textColor())
          .border({ width: 1, color: this.borderColor() })
          .onClick(() => {
            this.showSettingsSheet = true;
          })
        Button(this.isDark ? '浅色' : '深色')
          .fontSize(12)
          .height(30)
          .backgroundColor(this.cardColor())
          .fontColor(this.textColor())
          .border({ width: 1, color: this.borderColor() })
          .onClick(() => {
            this.isDark = !this.isDark;
            this.persistSettings();
          })
      }
      .width('100%')
      .padding({ left: 16, right: 16, top: 12, bottom: 10 })

      Scroll() {
        Column({ space: 12 }) {
          // 模式切换栏（逆向模式自动将音调选择移至左侧）
          Row({ space: 8 }) {
            if (this.mode === 'to_aminoac') {
              Text('中文原文')
                .fontSize(14)
                .fontWeight(FontWeight.Medium)
                .fontColor(this.textColor())
                .layoutWeight(1)
            } else {
              Row({ space: 6 }) {
                Text('阿米诺斯语')
                  .fontSize(14)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(this.textColor())
                this.ToneStyleSelector()
              }
              .layoutWeight(1)
            }

            Button('⇄')
              .fontSize(16)
              .width(42)
              .height(34)
              .padding(0)
              .backgroundColor(this.accentColor())
              .onClick(() => {
                this.toggleMode();
              })

            if (this.mode === 'to_aminoac') {
              Row({ space: 6 }) {
                Text('阿米诺斯语')
                  .fontSize(14)
                  .fontWeight(FontWeight.Medium)
                  .fontColor(this.textColor())
                this.ToneStyleSelector()
              }
              .justifyContent(FlexAlign.End)
              .layoutWeight(1)
            } else {
              Text('还原拼音')
                .fontSize(14)
                .fontWeight(FontWeight.Medium)
                .fontColor(this.textColor())
                .textAlign(TextAlign.End)
                .layoutWeight(1)
            }
          }
          .width('100%')
          .padding(10)
          .borderRadius(12)
          .backgroundColor(this.cardColor())

          // 输入卡片
          Column({ space: 8 }) {
            Row() {
              Text(this.importedFileName ? `已导入：${this.importedFileName}` : '输入文本')
                .fontSize(12)
                .fontColor(this.subTextColor())
              Blank()
              Text(`${this.inputText.length} 字`)
                .fontSize(12)
                .fontColor(this.subTextColor())
            }
            .width('100%')

            TextArea({
              placeholder:
                this.mode === 'to_aminoac'
                  ? '输入中文，或导入 .txt / .srt / .vtt 文件...'
                  : '输入阿米诺斯语，点击翻译逆向还原为拼音...',
              text: this.inputText,
            })
              .height(140)
              .fontSize(15)
              .fontColor(this.textColor())
              .backgroundColor(this.bgColor())
              .borderRadius(8)
              .onChange((val: string) => {
                this.inputText = val;
              })

            Row({ space: 8 }) {
              Button('导入文件')
                .fontSize(12)
                .height(34)
                .backgroundColor(this.bgColor())
                .fontColor(this.textColor())
                .onClick(() => {
                  this.handleImportFile();
                })
              Button('清空')
                .fontSize(12)
                .height(34)
                .backgroundColor(this.bgColor())
                .fontColor(this.textColor())
                .onClick(() => {
                  this.inputText = '';
                  this.outputText = '';
                  this.importedFileName = '';
                })
              Blank()
              Button('翻译')
                .fontSize(14)
                .height(36)
                .padding({ left: 22, right: 22 })
                .backgroundColor(this.accentColor())
                .onClick(() => {
                  this.runTranslate(true);
                })
            }
            .width('100%')
          }
          .width('100%')
          .padding(12)
          .borderRadius(12)
          .backgroundColor(this.cardColor())

          // 输出卡片
          Column({ space: 8 }) {
            Row() {
              Text('翻译结果')
                .fontSize(12)
                .fontColor(this.subTextColor())
              Blank()
              Text(`${this.outputText.length} 字`)
                .fontSize(12)
                .fontColor(this.subTextColor())
            }
            .width('100%')

            TextArea({ placeholder: '译文将显示在这里...', text: this.outputText })
              .height(140)
              .fontSize(15)
              .fontColor(this.textColor())
              .backgroundColor(this.bgColor())
              .borderRadius(8)
              .onChange((val: string) => {
                this.outputText = val;
              })

            Row({ space: 6 }) {
              Button('复制')
                .fontSize(12)
                .height(34)
                .backgroundColor(this.bgColor())
                .fontColor(this.textColor())
                .onClick(() => {
                  this.copyToClipboard(this.outputText, '已复制译文');
                })
              Button(this.isSpeaking ? '停止' : '朗读')
                .fontSize(12)
                .height(34)
                .backgroundColor(this.bgColor())
                .fontColor(this.textColor())
                .onClick(() => {
                  this.handleSpeak();
                })
              Button('逐词对照')
                .fontSize(12)
                .height(34)
                .backgroundColor(this.bgColor())
                .fontColor(this.textColor())
                .onClick(() => {
                  this.openBreakdown();
                })
              Blank()
              Button('导出')
                .fontSize(12)
                .height(34)
                .backgroundColor(this.accentColor())
                .onClick(() => {
                  this.handleExportFile();
                })
            }
            .width('100%')
          }
          .width('100%')
          .padding(12)
          .borderRadius(12)
          .backgroundColor(this.cardColor())

          // 历史记录卡片
          Column({ space: 8 }) {
            Row({ space: 8 }) {
              Text(`历史记录 (${this.historyList.length})`)
                .fontSize(14)
                .fontWeight(FontWeight.Bold)
                .fontColor(this.textColor())
              Blank()
              Button('清空非置顶')
                .fontSize(11)
                .height(28)
                .backgroundColor(this.bgColor())
                .fontColor(this.subTextColor())
                .onClick(() => {
                  this.clearUnpinnedHistory();
                })
            }
            .width('100%')

            TextInput({ placeholder: '搜索历史记录...', text: this.historyQuery })
              .height(36)
              .fontSize(13)
              .fontColor(this.textColor())
              .backgroundColor(this.bgColor())
              .onChange((val: string) => {
                this.historyQuery = val;
              })

            if (this.filteredHistory().length === 0) {
              Text('暂无历史记录')
                .fontSize(13)
                .fontColor(this.subTextColor())
                .padding(16)
            } else {
              ForEach(this.filteredHistory(), (rec: HistoryRecord, idx: number) => {
                Column({ space: 4 }) {
                  Row({ space: 6 }) {
                    Text(`${rec.pinned ? '★ ' : ''}${rec.style} · ${rec.timestamp}`)
                      .fontSize(11)
                      .fontColor(this.subTextColor())
                      .layoutWeight(1)
                    Button(rec.pinned ? '取消置顶' : '置顶')
                      .fontSize(10)
                      .height(24)
                      .padding({ left: 6, right: 6 })
                      .backgroundColor(this.cardColor())
                      .fontColor(rec.pinned ? '#F59E0B' : this.subTextColor())
                      .onClick(() => {
                        this.togglePin(this.historyList.indexOf(rec));
                      })
                    Button('回填')
                      .fontSize(10)
                      .height(24)
                      .padding({ left: 6, right: 6 })
                      .backgroundColor(this.cardColor())
                      .fontColor(this.accentColor())
                      .onClick(() => {
                        this.inputText = rec.input;
                        this.outputText = rec.output;
                      })
                    Button('复制')
                      .fontSize(10)
                      .height(24)
                      .padding({ left: 6, right: 6 })
                      .backgroundColor(this.cardColor())
                      .fontColor(this.textColor())
                      .onClick(() => {
                        this.copyToClipboard(rec.output, '已复制历史译文');
                      })
                    Button('删')
                      .fontSize(10)
                      .height(24)
                      .padding({ left: 6, right: 6 })
                      .backgroundColor('#EF4444')
                      .onClick(() => {
                        this.deleteHistoryItem(this.historyList.indexOf(rec));
                      })
                  }
                  .width('100%')

                  Text(rec.input)
                    .fontSize(13)
                    .fontColor(this.textColor())
                    .maxLines(1)
                    .textOverflow({ overflow: TextOverflow.Ellipsis })
                    .width('100%')
                  Text(rec.output)
                    .fontSize(13)
                    .fontColor(this.accentColor())
                    .maxLines(2)
                    .textOverflow({ overflow: TextOverflow.Ellipsis })
                    .width('100%')
                }
                .width('100%')
                .padding(10)
                .borderRadius(8)
                .backgroundColor(this.bgColor())
              }, (rec: HistoryRecord, idx: number) => `${idx}_${rec.timestamp}_${rec.pinned}`)
            }
          }
          .width('100%')
          .padding(12)
          .borderRadius(12)
          .backgroundColor(this.cardColor())
        }
        .padding({ left: 16, right: 16, bottom: 24 })
        .width('100%')
      }
      .layoutWeight(1)
    }
    .width('100%')
    .height('100%')
    .backgroundColor(this.bgColor())
    .bindSheet(this.showBreakdownSheet, this.BreakdownSheetBuilder(), {
      height: SheetSize.LARGE,
      dragBar: true,
      onDisappear: () => {
        this.showBreakdownSheet = false;
      },
    })
    .bindSheet(this.showDictSheet, this.DictSheetBuilder(), {
      height: SheetSize.LARGE,
      dragBar: true,
      onDisappear: () => {
        this.showDictSheet = false;
      },
    })
    .bindSheet(this.showSettingsSheet, this.SettingsSheetBuilder(), {
      height: SheetSize.MEDIUM,
      dragBar: true,
      onDisappear: () => {
        this.showSettingsSheet = false;
      },
    })
  }
}
