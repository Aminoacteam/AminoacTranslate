<p align="center">
  <img src="assets/icon.png" width="96" alt="AminoacTranslate Logo" />
</p>

# AminoacTranslate（阿米诺斯语翻译器）

一个用于将中文文本或文档转换为“阿米诺斯语”（分词 → 转拼音 → 字符倒序及词序/句序反转）的跨平台翻译工具，基于 **Flet**（支持 Windows / macOS / Android / **Web 静态网页版**），提供逆向还原、逐词对照、文档/字幕/批量翻译（支持一键打包 ZIP）、自定义词典、历史记录（含置顶收藏）及跨平台语音朗读/音频导出。

> 历史版本更新记录见 [updated.md](updated.md)。旧版 Tkinter 界面（`Aminoac/main.py` / `gui/main_window.py`）已停止维护与 CI 打包，仅作存档保留。

## ✨ 主要功能

- **多风格拼音翻译**：
  - **古韵**（`Style.TONE`）：保留声调符号，如 `nǐ`
  - **音韵**（`Style.TONE2`）：数字标调，如 `ni3`
  - **无声调**（`Style.NORMAL`）：移除声调符号，如 `ni`
- **逆向还原模式（`⇄`）**：一键在「中文 → 阿米诺斯语」与「阿米诺斯语 → 拼音/词典还原」间切换，并自动将风格下拉菜单换到左侧输入栏；命中自定义词典时反查还原原文
- **逐词对照视图**：弹窗展示每个分词的 `分词 | 拼音 | 结果 | 来源`（`词典`/`标点`/`保留`/`拼音`），支持一键带入自定义词典、**复制 Markdown 表格**与**导出 `.md` / `.txt`**
- **翻译规则与偏好持久化**：弹窗开关反转词序、反转句序、保留英文/数字原样、句首自动大写、**去掉中文标点后的多余空格**、**中文标点转英文标点**及历史保留上限（`20` / `50` / `100` / `200`）；自动记忆拼音风格、浅/深色主题、翻译方向与朗读设置（`settings.json`）
- **自定义词典管理与社区词库**：支持增删改查、**实时搜索**、实时生效并持久化，支持 **JSON / CSV** 合并导入、覆盖导入与导出；内置零成本 **GitHub 社区词库**——弹窗一键拉取 `dicts/` 在线词库合并导入，或点击「投稿词库」直达 GitHub Issue 投稿模板
- **文档、字幕与批量翻译**：
  - 支持 `.pdf`（已通过真实多页中文 PDF 样本实测）、`.docx`、`.txt`（自动探测 UTF-8 / GB18030 / UTF-16 / UTF-32）及 **`.srt` / `.vtt` 字幕**（保留序号、时间轴、`WEBVTT` 头与注释）
  - `.docx` 翻译后可直接导出为**保留首 run 样式与表格的 `.docx`**（合并单元格自动去重）
  - `.pdf` 在安装可选桌面依赖 `reportlab` 且存在系统中文字体时支持**直接导出 `.pdf`**；未安装时自动回退导出 `.txt` / `.docx`
  - 支持**多文件批量翻译**：输出到指定目录、实时进度、防重名覆盖、结果汇总弹窗及**一键打包为 ZIP**
- **历史记录**：自动保存并保留原始时间戳与完整文本；支持**置顶收藏**（不受上限裁剪与清空影响）、**实时搜索**、**单条删除**、恢复、复制、清空及导出 **CSV / JSON / TXT**
- **跨平台语音朗读与音频导出**：
  - **桌面端（Windows / macOS）**：`pyttsx3` + `pydub`（识别 Windows/macOS 常见中文语音、兼容 macOS AIFF 与 `afplay`），支持系统语音选择、语速调节（`100–260`）、原音/倒放切换及导出 WAV
  - **移动端（Android）**：新增 [core/mobile_audio.py](core/mobile_audio.py)——支持纯标准库 `reverse_wav_file()` 逐帧倒放 PCM WAV、通过 `pyjnius` 调用系统离线 `android.speech.tts.TextToSpeech`（支持语速与倒放合成）、以及可选纯 Python `gTTS` + `flet-audio` 在线朗读方案
- **主题、快捷键与新手引导**：支持浅/深色模式切换、`Ctrl+Enter`（macOS 为 `⌘+Enter`）快速翻译，以及初次启动自动弹出的**带动画按钮功能引导**（可随时点击顶栏 `?` 按钮重播）

## 🔁 翻译规则示例表

以下输出均由当前 `core/translate.py` 实际计算生成：

| 模式 / 选项 | 输入 | 输出 | 说明 |
| :--- | :--- | :--- | :--- |
| 古韵（`Style.TONE`） | `你好世界` | `Èijìhs oǎhǐn` | 分词 → 带声调拼音 → 字符倒序 + 词序反转 |
| 音韵（`Style.TONE2`） | `你好世界` | `4eij4ihs o3ah3in` | 数字标调，不拆分音节内部数字 |
| 无声调（`Style.NORMAL`） | `你好世界` | `Eijihs oahin` | 移除全部声调符号 |
| 默认标点排版 | `你好，世界。` | `Eijihs， oahin。` | 保留中文标点与句首大写 |
| 去掉中文标点后空格 | `你好，世界。` | `Eijihs，oahin。` | 开启 `trim_punct_space` |
| 转英文标点 + 去空格 | `你好，世界！` | `Eijihs,oahin!` | 同时开启 `trim_punct_space` 与 `normalize_ascii_punct` |
| 保留英文与数字 | `你好 Python 2026` | `2026 Python oahin` | 开启 `keep_ascii` |
| 自定义词典直译 | `4 3` | `World Hello` | 默认词典含 `4: Hello`、`3: World` |
| 逆向还原（`⇄`） | `Eijihs， oahin。` | `nihao， shijie。` | 逆向还原为正常词序拼音 |
| 逆向还原（词典反查） | `World Hello` | `4 3` | 命中自定义词典时反查原文 |
| 成对括号/引号保护 | `测试（你好）` | `（oahin） ihsec` | 反转词序时同步翻转括号方向 |

## 📁 项目结构

```text
AminoacTranslate/
├── flet_Main.py              # Flet 0.85.3 跨平台主入口（推荐）
├── ui/
│   ├── theme.py              # 浅/深色配色与文本预览工具
│   ├── history_panel.py      # 历史面板组件（搜索/置顶/导出/清空）
│   ├── onboarding.py         # 初次启动动画引导弹窗（AnimatedSwitcher）
│   └── dialogs.py            # 规则偏好、词典、朗读设置、逐词对照与批量汇总弹窗
├── Aminoac/
│   ├── main.py               # Tkinter 桌面入口（已停止维护，仅存档）
│   ├── check.py              # 依赖检查与自动安装脚本
│   ├── custom_dict.json      # 默认自定义词典文件
│   └── requirements.txt      # 桌面端依赖列表
├── core/
│   ├── version.py            # 统一版本号读取（以 pyproject.toml 为唯一来源）
│   ├── settings.py           # 用户偏好持久化（风格/主题/模式/规则/朗读/历史上限/新手引导）
│   ├── community_dict.py     # GitHub 静态社区词库拉取与合并导入
│   ├── translate.py          # 分词、拼音转换、括号翻转、逆向还原、逐词对照与词典读写/导入导出
│   ├── subtitle.py           # SRT / WebVTT 字幕解析与翻译
│   ├── file_io.py            # 文档/字幕读取、编码探测、DOCX/PDF 原格式分页导出、批量与 ZIP 打包
│   ├── history.py            # 历史记录模型、置顶裁剪、JSON 持久化与 CSV/JSON/TXT 导出
│   ├── audio.py              # 桌面端 TTS 枚举、语速/倒放合成、WAV 导出与后端探测
│   └── mobile_audio.py       # 移动端 TTS/音频（纯 Python WAV 倒放、Android TTS 桥接、可选 gTTS/flet-audio）
├── gui/
│   └── main_window.py        # Tkinter 主界面（已停止维护，仅存档）
├── assets/                   # 应用图标（icon.png / icon.ico / icon.icns）
├── dicts/                    # 社区共享词库（index.json 及各主题 JSON）
├── tests/
│   ├── test_core.py          # 单元测试（unittest / pytest，39 个用例）
│   └── fixtures/             # 实测样本（UTF-8 / GB18030 TXT、DOCX、2 页中文 PDF）
├── pyproject.toml            # Flet 打包、版本唯一来源与移动端/Android 依赖配置
├── .github/
│   ├── workflows/
│   │   ├── ci.yml            # 测试、Windows / macOS / Android 打包与 Release
│   │   └── deploy-web.yml    # GitHub Pages 静态网页版构建与部署
│   ├── ISSUE_TEMPLATE/       # Bug / 功能 / 社区词库投稿表单模板
│   └── PULL_REQUEST_TEMPLATE.md
├── updated.md                # 更新日志
├── readme.md                 # 项目说明
└── LICENSE                   # 开源协议
```

## 🚀 环境与安装

- **Python**：建议 `3.10`（如 Conda 环境 `aminoac_env`）
- **系统依赖**：桌面端建议安装 **FFmpeg**（用于部分音频格式处理）
- **操作系统**：Windows / macOS / Android（Tkinter 版主要面向 Windows）

```powershell
# 方式一：安装完整桌面依赖
pip install -r Aminoac/requirements.txt

# 方式二：运行依赖检查脚本
python Aminoac/check.py
```

## 💻 启动方式

```powershell
# 启动 Flet 应用
python flet_Main.py
```

> 旧版 Tkinter 入口 `python Aminoac/main.py` 已停止维护。

## 🧪 运行测试

```powershell
python -m unittest discover -s tests -v
```

## 📦 打包与发布（EXE / macOS / APK）

- **Windows EXE**：通过 `flet pack`（基于 PyInstaller）与 `assets/icon.ico` 构建 `AminoacTranslate-Flet.exe`（Tkinter 版已停止 CI 构建）。
- **macOS 应用**：在 macOS 或 CI 的 `build-macos`（`macos-15`）上通过 `flet pack` + `assets/icon.icns` 构建 `.app` 并压缩为 `.zip`。
- **Android APK 与音频路线（已启用方案 A）**：仅 Flet 版可通过 `flet build apk`（`arm64-v8a`）打包。`pyproject.toml` 已内置 **方案 A（离线真倒放）** 依赖：
  - `flet-audio>=0.85.3`：用于原生播放倒放后的 WAV 文件
  - `pyjnius; sys_platform == 'android'`：调用系统离线 `android.speech.tts.TextToSpeech`（优先 `PythonActivity.mActivity`，回退 `ActivityThread.currentApplication()`），配合纯标准库 `reverse_wav_file()` 实现离线倒放朗读与 WAV 导出
  - `tool.flet.source_packages = ["jieba"]`：支持无 wheel 的纯 Python 源码包
  - 如需在线原音备选，可额外安装 `[project.optional-dependencies].mobile-online`（`gTTS`）
- **Android 正式签名**：CI 通过 GitHub Secrets 自动签名（未配置时自动回退 debug 签名）。本地用 JDK 生成密钥（**切勿提交到仓库**）：

  ```bash
  keytool -genkey -v -keystore upload-keystore.jks \
    -keyalg RSA -keysize 2048 -validity 10000 -alias upload
  ```

  在仓库 **Settings → Secrets and variables → Actions** 配置以下 4 个 Secrets：
  - `ANDROID_KEYSTORE_BASE64`（`upload-keystore.jks` 的 Base64 编码）
  - `ANDROID_KEYSTORE_PASSWORD`
  - `ANDROID_KEY_PASSWORD`
  - `ANDROID_KEY_ALIAS`（如 `upload`）
- **Web 静态网页版（GitHub Pages）**：已新增 [.github/workflows/deploy-web.yml](.github/workflows/deploy-web.yml)（基于 `flet publish` 构建 Pyodide / WebAssembly 静态站点）。首次使用请在 GitHub 仓库 **Settings → Pages → Source** 选择 **GitHub Actions**，之后推送或手动触发即可部署至 `https://<org>.github.io/<repo>/`。
  - **✅ 网页版可用功能**：核心文本翻译、古韵/音韵/无声调、逆向还原（`⇄`）、逐词对照（复制/导出逻辑）、翻译规则与标点排版开关、自定义词典增删改查、历史记录（当前会话内搜索/置顶/恢复/复制）、浅/深色主题与新手引导动画。
  - **⚠️ 网页版请勿使用 / 暂不支持的功能**：
    - **TTS 语音朗读与 WAV/MP3 导出**（浏览器 Pyodide 环境无 `pyttsx3` / Android 原生 TTS）
    - **PDF / DOCX 文档导入导出**（依赖桌面端 `pdfplumber` / `reportlab` / `python-docx`）
    - **多文件批量翻译到本机目录 & 本地文件对话框**（浏览器安全沙箱限制，无法直接读写本地目录路径）
    - **关闭标签页后的历史/偏好永久保存**（Pyodide 内存文件系统刷新后会重置）
- **自动发布 Release**：推送 `v*` 标签（如 `git tag v2.4.0 && git push origin v2.4.0`）时，CI 会自动将构建产物发布到对应的 GitHub Release（`release` 任务使用 `gh` CLI 与 `actions/download-artifact@v8`）。

## 🤝 社区词库投稿与维护

- **普通用户投稿**：在软件「词典」弹窗点击 **投稿词库**（或直接打开仓库 Issue 选择「社区词库投稿」），粘贴或上传导出的 JSON / CSV 文件即可，无需使用 Git。
- **维护者收录**：审核后将 JSON 词库放入 `dicts/` 目录，并在 [dicts/index.json](dicts/index.json) 中登记 `id`、`name`、`description`、`file` 与 `count`；推送后客户端「在线词库」即可拉取并一键合并导入。

## 📝 注意事项

- 若桌面端语音合成或文件读写遇到权限问题，可尝试以管理员权限启动。
- 桌面端本地朗读依赖系统已安装的中文 TTS 语音引擎；PDF 导出依赖可选桌面包 `reportlab` 及系统中文/拉丁字体（缺失大写声调字形时自动回退拉丁字体）。
- Android 离线倒放朗读需运行在包含 `pyjnius` 的 Android 打包环境且设备已安装中文 TTS 语音包；在线 `gTTS` 模式仅支持正常语速播放/导出 MP3（需联网）。
- 旧版 Tkinter 代码已保留在 `main` 并打本地存档标签 `archive/tkinter-final`，不再随 CI 打包。

## 📄 许可证

本项目遵循仓库根目录下的 [LICENSE](LICENSE) 协议。
