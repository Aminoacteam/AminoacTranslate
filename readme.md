<p align="center">
  <img src="assets/icon.png" width="96" alt="AminoacTranslate Logo" />
</p>

# AminoacTranslate（阿弥诺斯语翻译器）

一个用于将中文文本或文档转换为“阿弥诺斯语”（分词 → 转拼音 → 字符倒序及词序/句序反转）的桌面翻译工具，同时提供 **Flet**（推荐）和 **Tkinter** 两套界面，并支持历史记录与倒放语音朗读。

> 历史版本更新记录见 [updated.md](updated.md)。

## ✨ 主要功能

- **多风格拼音翻译**：
  - **古韵**（`Style.TONE`）：保留声调符号，如 `nǐ`
  - **音韵**（`Style.TONE2`）：数字标调，如 `ni3`
  - **无声调**（`Style.NORMAL`）：移除声调符号，如 `ni`
- **多句、段落、规则开关、逆向还原与逐词对照**：支持带标点多句/多段落翻译、长句切分；Flet 版支持**`⇄` 逆向还原模式**（阿弥诺斯语 → 正常拼音 / 词典反查）、**逐词对照弹窗**（分词 → 拼音 → 结果，支持一键加入自定义词典）、**翻译规则弹窗**（开关反转词序、反转句序、保留英文/数字、句首大写）及**自定义词典弹窗**（增删改查、**JSON/CSV 合并或覆盖导入与导出**）
- **偏好持久化**：自动记住上次选择的拼音风格、浅/深色主题、翻译方向、规则开关、历史保留上限及朗读语音/语速/倒放模式（`settings.json`）
- **文档、字幕与批量翻译**：支持导入 `.pdf`（已通过真实多页中文 PDF 样本实测）、`.docx`、`.txt`（自动探测 UTF-8 / GB18030 等编码）以及 **`.srt` / `.vtt` 字幕**（保留序号、时间轴、`WEBVTT` 头与注释）；`.docx` 翻译后可直接导出为**保留段落样式与表格的 `.docx`**；Flet 版支持**多文件批量翻译**并输出到指定目录
- **历史记录**：自动保存最近 20 条记录到 `output/translation_history.json`，保留原始时间戳与完整文本；Flet 版支持**实时搜索**、**单条删除**、**导出 CSV/JSON/TXT**、恢复到编辑区、复制译文与清空历史
- **主题与快捷键**：Flet 版支持浅色/深色模式切换与 `Ctrl+Enter`（macOS 为 `⌘+Enter`）快速翻译
- **朗读与音频导出**：通过 `pyttsx3` + `pydub` 合成语音，支持**系统语音选择**、**语速调节**、**原音 / 倒放切换**及**导出 WAV 音频**；后台线程安全执行并自动清理临时文件
- **双端界面**：保留 Tkinter 版（`Aminoac/main.py`）的同时提供基于 Flet 0.85.3 的新版桌面界面（`flet_Main.py`）

## 📁 项目结构

```text
AminoacTranslate/
├── flet_Main.py              # Flet 0.85.3 桌面入口（推荐）
├── Aminoac/
│   ├── main.py               # Tkinter 桌面入口（保留）
│   ├── check.py              # 依赖检查与自动安装脚本
│   ├── custom_dict.json      # 自定义词典文件
│   └── requirements.txt      # 依赖列表
├── core/
│   ├── version.py            # 统一版本号读取（以 pyproject.toml 为唯一来源）
│   ├── settings.py           # 用户偏好持久化（风格/主题/规则/朗读/历史上限）
│   ├── translate.py          # 分词、拼音转换、倒序翻译与自定义词典读写
│   ├── subtitle.py           # SRT / WebVTT 字幕解析与翻译
│   ├── file_io.py            # PDF/DOCX/TXT/SRT/VTT 读取、编码探测与批量翻译
│   ├── history.py            # 历史记录模型与 JSON 持久化
│   └── audio.py              # TTS 语音枚举、语速/倒放合成、WAV 导出与播放
├── gui/
│   └── main_window.py        # Tkinter 主界面
├── tests/
│   └── test_core.py          # 核心模块单元测试（unittest / pytest）
├── assets/                   # 应用图标（icon.png / icon.ico / icon.icns）
├── pyproject.toml            # Flet 打包与移动端依赖拆分配置
├── .github/workflows/ci.yml  # 测试、Windows / macOS / Android 打包与 Release 工作流
├── updated.md                # 更新日志
├── readme.md                 # 项目说明
└── LICENSE                   # 开源协议
```

## 🚀 环境与安装

- **Python**：建议 `3.10`（如 Conda 环境 `aminoac_env`）
- **系统依赖**：建议安装 **FFmpeg**（用于部分音频格式处理）
- **操作系统**：主要面向 Windows（TTS 依赖 `pywin32` / 中文语音包）

```powershell
# 方式一：通过 requirements.txt 安装
pip install -r Aminoac/requirements.txt

# 方式二：运行依赖检查脚本
python Aminoac/check.py
```

## 💻 启动方式

```powershell
# 启动 Flet 新版界面（推荐）
python flet_Main.py

# 启动 Tkinter 经典界面
python Aminoac/main.py
```

## 🧪 运行测试

```powershell
python -m unittest discover -s tests -v
```

## 📦 打包说明（EXE / APK）

- **Windows EXE**：可打包。
  - **Flet 版**：使用 `flet pack`（基于 PyInstaller）或 `flet build windows`（基于 Flutter SDK）。
  - **Tkinter 版**：使用 PyInstaller 打包 `Aminoac/main.py`。
  - 仓库已内置 `.github/workflows/ci.yml`，可在 GitHub Actions 中手动触发或打 `v*` 标签自动构建 Windows 可执行文件产物。
- **Android APK**：**仅 Flet 版**可通过 `flet build apk` 打包。已完成移动端依赖拆分（`pyproject.toml` 核心依赖仅保留纯 Python 包：`flet`、`pypinyin`、`jieba`、`charset-normalizer`），并对 PDF/DOCX、`pyperclip` 及 TTS/音频依赖做了条件/延迟导入；移动端默认支持纯文本与 `.txt` 翻译、历史记录（写入 `FLET_APP_STORAGE_DATA`）及竖屏自适应布局，`.github/workflows/ci.yml` 已内置 `build-android` 任务（手动触发或打 `v*` 标签运行）。
- **macOS 应用**：可在 macOS（或 CI 的 `build-macos` 任务）通过 `flet pack` 打包为 `.app`（zip 归档）；已兼容 `⌘+Enter` 快捷键、macOS 中文语音识别、`from_file`（AIFF/WAV）及系统自带 `afplay` 播放回退。
- **自动发布 GitHub Release**：推送 `v*` 标签（例如 `git tag v2.3.4 && git push origin v2.3.4`）时，CI 会自动将构建出的 Windows `.exe`、macOS `.zip` 与 Android `.apk` 附件发布到对应的 GitHub Release（`release` 任务使用 `gh` CLI 与 `actions/download-artifact@v8`）。
- **Android 正式签名配置**：CI 已支持通过 GitHub Secrets 自动签名（未配置时自动回退 debug 签名）。本地用 JDK 生成签名密钥（**切勿提交到仓库**）：

  ```bash
  keytool -genkey -v -keystore upload-keystore.jks \
    -keyalg RSA -keysize 2048 -validity 10000 -alias upload
  ```

  在仓库 **Settings → Secrets and variables → Actions** 中添加以下 4 个 Secrets（`ANDROID_KEYSTORE_BASE64` 为 `upload-keystore.jks` 的 Base64 编码）：
  - `ANDROID_KEYSTORE_BASE64`
  - `ANDROID_KEYSTORE_PASSWORD`
  - `ANDROID_KEY_PASSWORD`
  - `ANDROID_KEY_ALIAS`（如 `upload`）

## 📝 注意事项

- 项目仍在持续完善中，如遇到 bug 欢迎反馈。
- 若语音合成或文件读写遇到权限问题，可尝试以管理员权限启动。
- 倒放朗读依赖系统已安装的中文 TTS 语音引擎。

## 📄 许可证

本项目遵循仓库根目录下的 [LICENSE](LICENSE) 协议。
