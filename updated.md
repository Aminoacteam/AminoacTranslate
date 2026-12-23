# 更新日志

## 更新日志 （2026-12-23 / v2.3.4）
- 基于 `amilogo.png` 生成跨平台应用图标：`assets/icon.png`（1024×1024）、`assets/icon.ico`（Windows 多尺寸）与 `assets/icon.icns`（macOS），并接入 Flet 窗口/界面、打包脚本及 `readme.md`
- 完善 macOS 兼容性：支持 `⌘+Enter`（`meta`）快捷键、`core/audio.py` 新增 macOS 中文语音识别（`Tingting`/`Meijia`/`Sinji` 等）、`AudioSegment.from_file()` 兼容 AIFF 及 `afplay` 播放回退
- 在 GitHub Actions 新增 `build-macos` 任务并接入 `release` 自动发布
- 修复 `jieba` Android 构建源包配置（`tool.flet.source_packages`）与 Release job 显式 `--repo` 参数
- 同步版本号至 `2.3.4`
- 统一版本号唯一来源：新增 `core/version.py` 从 `pyproject.toml` 读取并供 Flet / Tkinter / CI 复用
- 升级朗读功能：`core/audio.py` 新增 `list_tts_voices()` 与 `synthesize_audio()`；Flet 界面新增朗读设置弹窗（系统语音选择、语速滑块、原音/倒放切换及导出 WAV 音频）
- CI 新增 Android Release Keystore 正式签名支持（通过 GitHub Secrets 注入，未配置时自动回退 debug 签名）
- 新增翻译规则选项弹窗（反转词序、反转句序、保留英文/数字原样、句首自动大写，实时重译）
- 新增 `.docx` 段落结构保留导出与历史记录导出（CSV / JSON / TXT）
- 升级 `translate_docx_to_docx()`：翻译 `.docx` 正文段落与表格单元格（含合并单元格去重），并尽量保留首 run 字体/加粗/字号/颜色样式；Flet 单文件导入 `.docx` 后导出优先走原格式保留路径
- 新增多文件批量翻译（`batch_translate_files()` 与 Flet 批量按钮），支持实时进度、同名防覆盖、结果汇总弹窗与历史记录
- 完成真实多页中文 PDF 样本（`tests/fixtures/sample_zh.pdf`）端到端提取与翻译实测并纳入单元测试
- 新增逆向还原模式（`⇄` 阿米诺斯语 → 拼音/词典反查）、逐词对照弹窗（支持一键加入词典）、用户偏好持久化（`core/settings.py`，含历史保留上限设置）及自定义词典 JSON/CSV 合并/覆盖导入导出
- 修复逆向还原模式界面布局：将风格下拉菜单与说明自动切换至左侧输入栏，右侧显示「拼音 / 词典还原」
- 新增移动端 TTS / 音频方案（`core/mobile_audio.py`）：纯标准库 `reverse_wav_file()` 逐帧倒放 PCM WAV、Android `pyjnius` 离线 `TextToSpeech` 桥接（支持语速与倒放合成 WAV）、以及可选纯 Python `gTTS` + `flet-audio` 在线朗读方案，并同步更新 `readme.md` 与 `pyproject.toml`
- 新增标点排版开关（`trim_punct_space` 去掉中文标点后多余空格、`normalize_ascii_punct` 中文标点转英文标点）
- 新增批量翻译结果一键打包 ZIP（`create_zip_from_files()`）
- 新增历史记录置顶/收藏（`HistoryRecord.pinned` 与 `prune_history()`），置顶项排在最前且不受上限裁剪与清空影响
- 停止维护 Tkinter 版本（CI 移除 Tkinter EXE 构建步骤，仅保留源码存档）并明确 Android 音频两条落地路线（离线 `pyjnius` + Python 3.12 / 在线 `gTTS` + `flet-audio`）
- 启用 Android 音频方案 A：`pyproject.toml` 添加 `flet-audio>=0.85.3` 与 `pyjnius; sys_platform == 'android'`；`core/mobile_audio.py` 新增 `_resolve_android_context()`（兼容 `PythonActivity.mActivity` 与 `ActivityThread.currentApplication()` 回退）
- 模块化重构 `flet_Main.py`：拆分出 `ui/theme.py`、`ui/history_panel.py` 与 `ui/dialogs.py`，主入口更清晰易维护
- 新增自定义词典弹窗实时搜索框与逐词对照表复制/导出（Markdown `.md` / `.txt`）
- 新增 GitHub Issue / PR 模板与 `readme.md` 翻译规则示例表（均经实际引擎输出验证）
- 新增初次启动动画引导弹窗（`ui/onboarding.py`，基于 `AnimatedSwitcher` 淡入淡出过渡 + 进度条与圆点动画），支持随时点击顶栏 `?` 重播
- 修复成对括号/引号反转方向错误（如 `）内容（` → `（内容）`）及括号内外多余空格，并同步兼容 `reverse_aminoac_to_pinyin()`
- 新增 Web 静态网页版部署工作流（`.github/workflows/deploy-web.yml`，基于 `flet publish` 部署至 GitHub Pages）与 `emscripten`/Web 运行环境适配
- 新增 `.pdf` 导出支持（`core/file_io.py` 的 `export_pdf()`，基于可选桌面依赖 `reportlab` + 系统中文字体自动查找）；并在 `flet_Main.py` 网页版提示条、`ui/onboarding.py` 及 `readme.md` 中明确标注各平台可用/不可用功能
- 修复 PDF 按页导出分页（`read_pdf_pages()` / `translate_pdf_to_pdf()`）与 CJK 字体缺失大写拼音声调字形（`Ǎ Ī Ǐ Ǒ Ǔ Ǖ Ǘ Ǚ Ǜ`）自动回退拉丁字体
- 新增零成本社区词库流程：`.github/ISSUE_TEMPLATE/dict_submission.yml`、`dicts/` 静态词库与索引、`core/community_dict.py`，以及词典弹窗内的「在线词库」「投稿词库」按钮

## 更新日志 （2026-12-23）
- 合并 Flet 分支（`fetch-merge-flet`）至 `main`，保留 Tkinter 客户端作为备选入口
- 完善 Flet 0.85.3 桌面客户端（原生 `FilePicker` 异步文件选择/保存、历史记录同步/恢复/清空、字符计数、后台线程文档翻译与倒放朗读）
- 修复核心模块已知问题：标点正则丢文本、`CUSTOM_TRANSLATION_DICT` 默认未生效、`Style.TONE2` 数字拆分、`split_long_text` 空片段、UTF-8/GB18030 编码识别及历史时间戳持久化
- 修复 Tkinter 界面线程安全问题并统一复用 `core/audio.py`
- 清理冗余/空文件与临时缓存，取消追踪 `Aminoac/Libs/` 并新增 `.gitignore`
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
