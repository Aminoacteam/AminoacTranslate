# 更新日志

## 更新日志 （2026-12-31 / v2.5.0）

### 新增功能
- **撒罗耶语（Saloye / SL）完整语言引擎与双向互译**：新增 [core/saloye.py](core/saloye.py)，支持**中文 ↔ 撒罗耶语**、**阿米诺斯语 ↔ 撒罗耶语**全向互译；内置三通道构词引擎（原生词根中心语前置 / OV 自动构词 → 二合字母归正 `gn/hz/hc/hs → ng/zh/ch/sh`、`-uan → mau-` 圆唇鼻音同化、起音三分法 `y-/v-/h-` 与撇号分音 → 外源专名保留）、宽式 IPA 实时预览与一键复制
- **谷歌翻译式三语下拉抽屉与条件声调胶囊**：重构 [flet_Main.py](flet_Main.py) 双栏语言选择为「中文 / 汉语」「阿米诺斯语」「撒罗耶语」下拉抽屉与一键互换；当输出语言为阿米诺斯语时显示三声调切换胶囊（`古韵 | 音韵 | 无声调`），输出为撒罗耶语时默认无声调并显示宽式 IPA 预览栏；源语言为撒罗耶语时左侧栏直接提供 🔊 朗读按钮与实时 IPA 预览
- **正式 JSON 词典迁移与四标签「词典与形态中心」**：
  - 移除废弃示例包 `dicts/default.json`、`dicts/common_phrases.json`，新建 [dicts/saloye.json](dicts/saloye.json)（**877** 条历时层累与官网专名词条，含 `sl`、`source`、`ipa` 与全量 `pos` 词性标注）与 [dicts/aminoac.json](dicts/aminoac.json)（**331** 条阿米诺斯语核心与官网专名词典），同步更新 [dicts/index.json](dicts/index.json)
  - 升级 [ui/dialogs.py](ui/dialogs.py) 词典弹窗为四标签中心：**撒罗耶词典**（按语源层与词性双筛选、在线增删热重载、一键试听与派生跳转）、**阿米诺斯词典**（增删与一键合并到自定义词典）、**撒语派生器**（一键生成 `-lar / -pa / -i(-yi) / -ig / -'xan / kar / La` 7 种规范派生词形与 IPA）、**自定义词典**
- **基于 `pos` 词性的撒罗耶语轻句法与双语序还原**：
  - 正向翻译自动处理「在/于 + 名词 + 方位后置词」「名词 + 方位后置词」「形容词(叠字) + 地 + 动词（`La` 副词化）」「已/动词 + 了（`Zin` 完成体）」「名词 + 们（`-lar` 复数）」「使 + 形容词（`kar` 使动）」
  - 逆向还原（撒罗耶语 → 中文）支持识别 5 大派生后缀（`-lar / -pa / -ig / -'xan / -i`），并自动兼容古典 **SOV** 与标准 **OVS** 句式还原
  - 逐词对照弹窗在撒罗耶语模式下同步显示**语源层徽章**（古波斯 / 古突厥 / 古藏层 / 隋唐古词 / 阿拉伯层 / 外源专名 / 撒语词典 / 撒语构词 / 撒语归正）与 **`pos` 词性徽章**
- **丝路神经语音（`edge-tts`）+ 离线韵律 SAPI5 双轨朗读**：
  - 接入免费微软神经语音 `edge-tts`，内置土耳其（默认 `tr-TR-AhmetNeural` / `tr-TR-EmelNeural`）、乌兹别克（`uz-UZ-SardorNeural` / `uz-UZ-MadinaNeural`）、阿塞拜疆（`az-AZ-BabekNeural`）神经声线及专用正字法适配，Windows 原生 `winmm` MCI 零 `ffmpeg` 依赖播放 MP3，支持高清 MP3 导出
  - 同步升级离线 Windows SAPI5 韵律 XML（虚词轻读、句尾降调、分句/换联分级停顿），断网或未装 `edge-tts` 时自动无缝回退
- **撒罗耶语规范与词典文档完稿**：系统整理 [saloye_ipa.md](saloye_ipa.md)（严格对齐官网《通史》的伯叔支谱系、四轮历时音变排序、文白两层、轻量词性派生与雅言韵律四则）及 [saloye_dict.md](saloye_dict.md)，并从官方阿米诺斯 Wiki 抓取补全全量人名、地名、政权、民族与文化专名写入双语 JSON 词典

### 修复
- 修复撒罗耶语多分句/多句翻译跨句号倒序与英文句号 `.` 位置错乱问题（改为分句保序、分句内 OVS 倒序，并保护小数 `572.9`、`St. Sophia` 与 `...`）
- 修复 `jieba` 将古诗整句（如 `黑云压城城欲摧`）打包为超长词导致跳过撒语词根的问题，新增智能长串细拆与否定/大数/方位双字拆词
- 修复 `Aminoac` 宽式 IPA 词尾 `[k]` 误读为 `[ʃ]`（修正为 `[a.mi.ˈno.aʃ]`），以及 `暗` 倒写 `na` 与否定词 `Na` 撞音问题（确立波斯同音回避词 `Tarik`）
- 修复 `b / d / g / h / y` 接 `ng-` 漏加分音撇号的问题（如 `yiah'ngiq`、`yey'ngin`）
- 修复纯拉丁/撒语粘贴到「中文 → 撒罗耶语」模式被强行倒乱词序的问题；修复温度（`14–22°C`）、数字区间（`2–3`）、编号/快捷键（`EXV-T01`、`Ctrl+K`）与扩展名（`.txt`）被倒序或误大写的问题；修复 `周边 / 中心 / 青年 / 要道 / 非遗` 误拆撞词根以及阿米诺斯语分词拆散含间隔号 `·` 专名的问题；修复社区词库拉取不支持结构化 `{"sl": ...}` JSON 词条的问题

### 测试与版本
- 单元测试扩充至 **49** 个全部通过（覆盖撒罗耶语词典动态加载、词性与派生、`pos` 轻句法、SOV/OVS 还原、神经文本适配、SAPI5 韵律 XML、语言对持久化与迁移等）；版本号统一更新至 `2.5.0`

## 更新日志 （2026-12-23 / v2.4.0）

### 新增功能
- **逆向还原与逐词对照**：新增 `⇄` 逆向还原模式（阿米诺斯语 → 正常拼音 / 词典反查，风格菜单自动切换至左侧输入栏）；新增逐词对照弹窗，支持一键带入词典、复制 Markdown 表格与导出 `.md` / `.txt`
- **翻译规则与偏好持久化**：新增 `core/settings.py`（`settings.json` 自动记忆风格、主题、方向、规则开关、历史保留上限 `20/50/100/200`、朗读参数与引导状态）；新增翻译规则开关（反转词序、反转句序、保留英文/数字、句首大写、去中文标点后空格、中转英标点）
- **文档、字幕与批量升级**：新增多文件批量翻译（实时进度、防重名、结果汇总与一键打包 ZIP）；`translate_docx_to_docx()` 支持段落样式保留与表格/合并单元格翻译；新增 `export_pdf()` / `translate_pdf_to_pdf()`（基于可选桌面依赖 `reportlab`）
- **词典搜索与社区词库**：词典弹窗支持实时搜索、JSON/CSV 合并或覆盖导入与导出；新增零成本 GitHub 社区词库（`.github/ISSUE_TEMPLATE/dict_submission.yml`、`dicts/` 静态索引与词库、`core/community_dict.py`、弹窗内「在线词库」「投稿词库」）
- **历史置顶与导出**：`HistoryRecord` 新增 `pinned` 收藏置顶（不受上限裁剪与清空影响）；支持导出 CSV（`utf-8-sig`）/ JSON / TXT
- **朗读功能升级与移动端方案**：桌面端新增系统语音选择、语速滑块、原音/倒放切换及导出 WAV；新增 `core/mobile_audio.py`（纯 stdlib `reverse_wav_file()` + Android `pyjnius` 离线 `TextToSpeech` + `flet-audio` 方案 A，以及可选 `gTTS` 在线方案）
- **新手引导**：新增 `ui/onboarding.py` 动画引导弹窗（`AnimatedSwitcher` + 进度条与圆点动画，顶栏 `?` 可重播）

### 修复
- 统一项目用词为「阿米诺斯语」（修正全部 `阿弥诺斯` 拼写）
- 修复成对括号/引号反转方向错误（如 `）内容（` → `（内容）`）及括号内外多余空格，并同步适配 `reverse_aminoac_to_pinyin()`
- 修复 PDF 导出未保留原分页问题与 `msyh.ttc` 缺失大写拼音声调字形（`Ǎ Ī Ǐ Ǒ Ǔ Ǖ Ǘ Ǚ Ǜ`）问题（自动回退拉丁字体）
- 修复 `TtsDialogController` 中误插入社区词库按钮行的问题

### 重构与工程化
- 统一版本号唯一来源：新增 `core/version.py` 读取 `pyproject.toml`，供 Flet / CI 共用
- 模块化拆分 `flet_Main.py`（1,570 行 → 约 800 行）为 `ui/theme.py`、`ui/history_panel.py`、`ui/onboarding.py`、`ui/dialogs.py`
- CI 新增 Android Release Keystore 正式签名支持（未配置 Secrets 时自动回退 debug）；移除 Tkinter EXE 构建（代码保留并打存档标签 `archive/tkinter-final`）
- 新增 GitHub Issue / PR 模板、`readme.md` 实测翻译规则示例表、以及 `tests/fixtures/`（UTF-8 / GB18030 TXT、DOCX、2 页中文 PDF）；单元测试扩充至 **39** 个全部通过

## 更新日志 （2026-12-23 / v2.3.4）
- 基于 `amilogo.png` 生成跨平台应用图标：`assets/icon.png`（1024×1024）、`assets/icon.ico`（Windows 多尺寸）与 `assets/icon.icns`（macOS），并接入 Flet 窗口/界面、打包脚本及 `readme.md`
- 完善 macOS 兼容性：支持 `⌘+Enter`（`meta`）快捷键、`core/audio.py` 新增 macOS 中文语音识别（`Tingting`/`Meijia`/`Sinji` 等）、`AudioSegment.from_file()` 兼容 AIFF 及 `afplay` 播放回退
- 在 GitHub Actions 新增 `build-macos` 任务并接入 `release` 自动发布（`macos-15` 降级容错）
- 修复 `jieba` Android 构建源包配置（`tool.flet.source_packages`）与 Release job 显式 `--repo` 参数
- 同步版本号至 `2.3.4`

## 更新日志 （2026-12-23）
- 合并 Flet 分支（`fetch-merge-flet`）至 `main`，保留 Tkinter 客户端作为备选入口
- 完善 Flet 0.85.3 桌面客户端（原生 `FilePicker` 异步文件选择/保存、历史记录同步/恢复/清空、字符计数、后台线程文档翻译与倒放朗读）
- 修复核心模块已知问题：标点正则丢文本、`CUSTOM_TRANSLATION_DICT` 默认未生效、`Style.TONE2` 数字拆分、`split_long_text` 空片段、UTF-8/GB18030 编码识别及历史时间戳持久化
- 修复 Tkinter 界面线程安全问题并统一复用 `core/audio.py`
- 清理冗余/空文件与临时缓存，取消追踪 `Aminoac/Libs/` 并新增 `.gitignore`，完成 `.git` 历史瘦身（95 MiB → 2.4 MiB）
- 对齐 `Aminoac/requirements.txt` 与 `Aminoac/check.py`
- 新增 `tests/test_core.py` 单元测试与 GitHub Actions CI/Windows 打包工作流
- 拆分移动端依赖（新增 `pyproject.toml`，对 PDF/DOCX/TTS/`pyperclip` 改为可选导入），适配 Flet 移动端竖屏布局与 `FLET_APP_STORAGE_DATA` 存储路径，并在 CI 中新增 `build-android`（APK）构建任务
- 新增 Flet 功能增强：自定义词典管理弹窗（实时增删改查并持久化）、`.srt`/`.vtt` 字幕翻译（保留时间轴并原格式导出）、历史记录搜索与单条删除、深色/浅色主题切换及 `Ctrl+Enter` 快捷翻译

## 更新日志 （2026-07-11）
- 添加虚拟环境
- 添加github action自动打包
- 更新requirements.txt
- 修复若干个小bug
- 代码完全模块化，提高可读性，优化维护性

## 更新日志 （2025-05-01）
- 新增测试功能
- 导入word翻译并导出
- 导入txt翻译并导出
- 实现多长句翻译
- 底层代码优化
- 逻辑优化
- 结构优化
- 注释优化

## 更新日志 （2025-04-26）
- 增加AI朗读
- 重构框架
- 项目结构重组
- 修复若干bug
- 增加词库

## 更新日志 （2025-04-16）
- 加了词库
- 更新了更多bug

## 更新日志（2025-04-06）
- 优化代码结构
- 新增分词功能
- 兼容txt
