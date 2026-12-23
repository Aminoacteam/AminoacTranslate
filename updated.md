# 更新日志

## 更新日志 （2026-12-23 / 未发布，拟定 v2.4.0）

### 新增功能
- **逆向还原与逐词对照**：新增 `⇄` 逆向还原模式（阿米诺斯语 → 正常拼音 / 词典反查，风格菜单自动切换至左侧输入栏）；新增逐词对照弹窗，支持一键带入词典、复制 Markdown 表格与导出 `.md` / `.txt`
- **翻译规则与偏好持久化**：新增 `core/settings.py`（`settings.json` 自动记忆风格、主题、方向、规则开关、历史保留上限 `20/50/100/200`、朗读参数与引导状态）；新增翻译规则开关（反转词序、反转句序、保留英文/数字、句首大写、去中文标点后空格、中转英标点）
- **文档、字幕与批量升级**：新增多文件批量翻译（实时进度、防重名、结果汇总与一键打包 ZIP）；`translate_docx_to_docx()` 支持段落样式保留与表格/合并单元格翻译；新增 `export_pdf()` / `translate_pdf_to_pdf()`（基于可选桌面依赖 `reportlab`）
- **词典搜索与社区词库**：词典弹窗支持实时搜索、JSON/CSV 合并或覆盖导入与导出；新增零成本 GitHub 社区词库（`.github/ISSUE_TEMPLATE/dict_submission.yml`、`dicts/` 静态索引与词库、`core/community_dict.py`、弹窗内「在线词库」「投稿词库」）
- **历史置顶与导出**：`HistoryRecord` 新增 `pinned` 收藏置顶（不受上限裁剪与清空影响）；支持导出 CSV（`utf-8-sig`）/ JSON / TXT
- **朗读功能升级与移动端方案**：桌面端新增系统语音选择、语速滑块、原音/倒放切换及导出 WAV；新增 `core/mobile_audio.py`（纯 stdlib `reverse_wav_file()` + Android `pyjnius` 离线 `TextToSpeech` + `flet-audio` 方案 A，以及可选 `gTTS` 在线方案）
- **新手引导与网页版**：新增 `ui/onboarding.py` 动画引导弹窗（`AnimatedSwitcher` + 进度条与圆点动画，顶栏 `?` 可重播）；新增 `.github/workflows/deploy-web.yml`（`flet publish` → GitHub Pages）及网页版不可用功能提示条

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
