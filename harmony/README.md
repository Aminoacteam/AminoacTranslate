# Aminoac 翻译 · 纯血鸿蒙版（HarmonyOS NEXT / ArkTS）

本目录为 **HarmonyOS NEXT（API 12 / 5.0.0）** 原生 ArkTS 工程骨架，采用 Stage 模型，与主仓库共享 [`dicts/`](../dicts/) 社区词库与 [`assets/icon.png`](../assets/icon.png) 图标资源。

> 为什么采用原生 ArkTS？Flet 目前尚无官方 `ohos` / HarmonyOS NEXT 构建目标（见社区 issue `#6455`）。原生 ArkTS + `pinyin-pro` + `@kit.CoreSpeechKit` 体积小、启动快，且支持离线运行。

## 目录结构

```text
harmony/
├── AppScope/
│   ├── app.json5                          # BundleName / 版本号（2.4.0 / 20400）
│   └── resources/base/media/app_icon.png
├── build-profile.json5                    # SDK 版本（5.0.0(12)）
├── hvigorfile.ts
├── oh-package.json5                       # 依赖 pinyin-pro ^3.26.0
└── entry/
    ├── oh-package.json5
    ├── build-profile.json5
    ├── hvigorfile.ts
    └── src/main/
        ├── module.json5                   # 权限与 EntryAbility 注册
        ├── resources/
        │   ├── base/media/app_icon.png
        │   ├── base/profile/main_pages.json
        │   └── rawfile/
        │       ├── default_dict.json      # 与 dicts/default.json 同步
        │       └── common_phrases.json    # 与 dicts/common_phrases.json 同步
        └── ets/
            ├── entryability/EntryAbility.ets
            ├── model/types.ets            # 核心类型与默认配置
            ├── core/
            │   ├── translate.ets          # 翻译引擎、括号翻转、逆向还原、逐词对照
            │   ├── subtitle.ets           # .srt / .vtt 字幕翻译
            │   ├── storage.ets            # @kit.ArkData preferences 持久化
            │   ├── communityDict.ets      # GitHub 社区词库拉取与校验
            │   ├── fileIo.ets             # DocumentViewPicker 文件导入/导出
            │   └── tts.ets                # @kit.CoreSpeechKit 离线朗读 + PCM WAV 倒放
            └── pages/Index.ets            # ArkUI 声明式主界面
```

## 构建与运行（需 DevEco Studio）

> ⚠️ 当前开发环境未安装 DevEco Studio / `hvigor`，因此仓库内的 `.hap` 编译与真机签名需要在本地 **DevEco Studio** 中完成。

1. **打开工程**：安装 **DevEco Studio 5.0+**（包含 HarmonyOS NEXT API 12 SDK），选择 `File → Open`，打开本仓库下的 `harmony/` 目录。
2. **安装依赖**：在 DevEco Studio 终端中执行：
   ```bash
   cd harmony
   ohpm install
   ```
   依赖包含 `pinyin-pro`（离线中文转拼音）。
3. **配置签名**：打开 `File → Project Structure → Project → Signing Configs`，登录华为开发者账号并勾选 **Automatically generate signature**（连接真机或启动模拟器前需完成）。
4. **同步词库（可选）**：主仓库更新 `dicts/` 后，可将其重新复制到 `entry/src/main/resources/rawfile/`。
5. **编译 HAP / 运行**：
   - 调试运行：选择模拟器或真机后点击 ▶ **Run**。
   - 打包 HAP：`Build → Build Hap(s)/APP(s) → Build HAP(s)`，产物位于 `entry/build/default/outputs/default/`。

## 与 Flet 桌面 / Android / Web 版能力对照

| 功能 | HarmonyOS NEXT (ArkTS) | Flet 桌面版 | Flet Android | Flet Web |
| :--- | :---: | :---: | :---: | :---: |
| 正向翻译（古韵 / 音韵 / 无声调） | ✅ | ✅ | ✅ | ✅ |
| 逆向还原（⇄ 切换，音调移至左侧） | ✅ | ✅ | ✅ | ✅ |
| 成对括号/引号翻转与 6 项规则开关 | ✅ | ✅ | ✅ | ✅ |
| 逐词对照 + 一键加入词典 + 复制 MD | ✅ | ✅ | ✅ | ✅ |
| 自定义词典（增删搜 + 持久化） | ✅ | ✅ | ✅ | ✅ |
| 在线拉取 GitHub 社区词库 & 投稿入口 | ✅ | ✅ | ✅ | 仅提示 |
| 历史记录（置顶保护、搜索、回填、删） | ✅ | ✅ | ✅ | ✅ |
| `.txt` / `.srt` / `.vtt` 导入导出 | ✅ | ✅ | ✅ | 部分受限 |
| 离线中文朗读 | ✅ (`CoreSpeechKit`) | ✅ | ✅ (`flet-audio`) | ❌ |
| `.docx` / `.pdf` 排版导出 | 规划中 | ✅ | ✅ | ❌ |
| 多文件批量 ZIP 导出 | 规划中 | ✅ | 规划中 | ❌ |

## 已知差异与注意事项

1. **分词差异**：ArkTS 版无 `jieba` 原生依赖，采用「**自定义词典最长匹配 + 单汉字/ASCII/标点切分**」策略。导入内置常用词包或社区词库后，可确保多字词（如「阿米诺斯」「你好」）整体命中。
2. **TTS 语音**：`tts.ets` 调用 `@kit.CoreSpeechKit` 离线中文引擎（`online: 1`）；部分模拟器镜像若未预装离线语音包，会提示“当前设备暂不支持离线语音合成”。工具函数 `reversePcmWav()` 已就绪，可用于后续接入合成音频倒放。
3. **版本同步**：`AppScope/app.json5` 中的 `versionName` 为 `"2.4.0"`（`versionCode: 20400`），与根仓库 `pyproject.toml` 保持一致。
