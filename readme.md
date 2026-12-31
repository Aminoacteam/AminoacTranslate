<p align="center">
  <img src="assets/icon.png" width="96" alt="AminoacTranslate Logo" />
</p>

# AminoacTranslate（阿米诺斯语 / 撒罗耶语翻译器）

一个支持 **中文 ↔ 阿米诺斯语 ↔ 撒罗耶语（Saloye / SL）** 三语互译的跨平台桌面与移动端翻译工具，基于 **Flet**（支持 Windows / macOS / Android），内置历时层累撒罗耶语引擎（877 条带词性/语源/宽式 IPA 词典 + 轻量句法与派生器）、**离线拼音转汉字（P2C）与词典锚点约束 Viterbi 解码器**、谷歌翻译式双栏语言切换、丝路神经语音（`edge-tts`）与离线韵律朗读、双向逐词对照与多候选交互替换、可选 AI 词典锚定润色、文档/字幕/批量翻译（支持一键打包 ZIP）、四标签词典与形态中心及历史记录。

> 历史版本更新记录见 [updated.md](updated.md)。撒罗耶语完整语言学规范与词典见 [saloye_ipa.md](saloye_ipa.md) 与 [saloye_dict.md](saloye_dict.md)。旧版 Tkinter 界面（`Aminoac/main.py` / `gui/main_window.py`）已停止维护与 CI 打包，仅作存档保留。

## ✨ 主要功能

- **谷歌翻译式三语互译（中文 / 阿米诺斯语 / 撒罗耶语）**：
  - 点击左右语言名称弹出下拉抽屉自由选择源语言与目标语言，支持 `⇄` 一键互换
  - **阿米诺斯语三声调切换**（仅当目标语言为阿米诺斯语时在栏顶显示胶囊）：
    - **古韵**（`Style.TONE`）：保留声调符号，如 `nǐ`
    - **音韵**（`Style.TONE2`）：数字标调，如 `ni3`
    - **无声调**（`Style.NORMAL`）：移除声调符号，如 `ni`
  - **撒罗耶语引擎（默认无声调 · 宽式 IPA）**：
    - 内置 **877 条** 历时层累 JSON 词典（[dicts/saloye.json](dicts/saloye.json)），覆盖古波斯（`OP`）、古突厥（`OT`）、古藏/吐蕃（`TB`）、隋唐切韵（`MC`）、阿拉伯（`AR`）与官网人名/地名/政权外源专名层，全量标注 `pos` 词性与宽式 IPA
    - 三通道构词与正字法归正：第一通道原生词根中心语前置 / OV 自动构词（如 `白云 → Bulut Haq`、`黄沙 → Qum Sarigh`、`开门 → Duvar Hach`）；第二通道正字法归正（`gn/hz/hc/hs → ng/zh/ch/sh`、`-uan → mau-` 圆唇鼻音同化、起音三分法 `y-/v-/h-` 与撇号 `'` 分音）；第三通道专名保留
    - **基于 `pos` 的轻句法与 SOV/OVS 双向还原**：正向自动处理「在/于+名词+方位后置词」「名词+方位」「形容词+地+动词（`La` 副词化）」「已/动词+了（`Zin`，含未收录动词自动识别）」「名词+们（`-lar` 复数）」「使+形容词（`kar` 使动）」；逆向还原内置 **414 合法普通话音节精确 DP 逆映射**（保留数字/时间/编号/外源专名原貌）、词典多义优选与 `bar` 跨词性消歧、迭代名词短语/三词地理复合与嵌套属格归并，自动识别 5 大派生后缀（`-lar / -pa / -ig / -'xan / -i`）并兼容古典 SOV 与标准 OVS 句式
    - **实时宽式 IPA 预览栏**：支持一键复制 IPA；源语言为撒罗耶语时左侧输入栏直接提供 🔊 朗读与实时 IPA 预览
- **离线「拼音 → 汉字（P2C）」解码与多候选 / AI 校对（阿语 / 撒语 → 中文）**：
  - **离线双索引 + 词典锚点约束 Viterbi（[core/p2c.py](core/p2c.py)）**：零额外依赖，延迟加载 `jieba` 词频、`pypinyin` 声调与内置领域词典（18.2 万词条，`marshal v2` 本地缓存）；支持古韵/音韵带调消歧（如 `huājiāo → 花椒` / `huājiào → 花轿`、`xīān → 西安`）与词典锚点搭配消歧（如 `白雪 已覆盖 古老 之 城墙.`、`不 破 楼兰 终 不 归.`）；可在设置中随时切回纯拼音输出
  - **阿语内置词典自动反查**：默认融合 [dicts/aminoac.json](dicts/aminoac.json)（331 条，支持多词与含符号专名如 `Ougehgnog Gnabnail Aminoac → 阿米诺斯联邦共和国`、`Al'amic → 阿拉米斯`、`St. Sophia. → 圣索菲亚.`）并兼容 `keep_ascii` 英文/数字保护与 NFD 声调安全反转
  - **双向逐词对照与多候选交互替换**：正向展示 `分词 | 拼音/宽式 IPA | 结果 | 来源(+词性)`；逆向（阿/撒 → 中）自动切换为多候选模式，点击词条下方 Top-5 备选胶囊实时预览并一键 **「应用到译文」**，支持复制 Markdown 与导出 `.md` / `.txt`
  - **可选 AI 语境润色（[core/ai_postedit.py](core/ai_postedit.py)）**：纯标准库兼容 **Ollama 本地 / LM Studio / DeepSeek / OpenAI** 等接口；将规则初译与逐词词典锚点/备选词注入提示词防专名幻觉，在目标语言为中文时通过输出栏 ✨ 按钮一键触发（含设置内连通性测试）
- **四标签「词典与形态中心」**：
  - **撒罗耶词典（877 条）**：搜索中文/撒语/IPA、按语源层与词性双筛选、在线增删并热重载 [dicts/saloye.json](dicts/saloye.json)、一键试听发音、一键跳转派生器
  - **阿米诺斯词典（331 条）**：内置核心词典 [dicts/aminoac.json](dicts/aminoac.json)，收录官网人名、地名、政权与文化专名，支持查阅增删与一键合并到自定义词典
  - **撒语派生器**：输入任意撒语词根或中文词条，实时生成 7 种规范派生词形（`-lar / -pa / -i(-yi) / -ig / -'xan / + kar / + La`）与宽式 IPA，支持复制与试听
  - **自定义词典与社区词库**：实时搜索、JSON / CSV 合并或覆盖导入导出，以及 GitHub 静态社区词库一键拉取与 Issue 投稿入口
- **丝路神经语音 + 离线韵律双轨朗读与音频导出**：
  - **撒罗耶语朗读**：默认接入免费微软神经语音 **`edge-tts`**（首选土耳其男声 `tr-TR-AhmetNeural`，另可选土耳其女声、乌兹别克男女声、阿塞拜疆男声，Windows 原生 `winmm` MCI 零 `ffmpeg` 依赖播放 MP3，支持导出高清 `.mp3`）；断网或选择离线模式时自动回退至带虚词轻读、句尾降调与分级停顿的 **Windows SAPI5 韵律拟音**
  - **阿米诺斯语朗读**：桌面端 `pyttsx3` + `pydub`（支持中文语音选择、语速 `100–260`、原音/倒放切换及导出 WAV）；Android 端 [core/mobile_audio.py](core/mobile_audio.py) 支持离线 `TextToSpeech` + 纯 Python `reverse_wav_file()` 真倒放及可选 `gTTS`
- **文档、字幕与批量翻译**：
  - 支持 `.pdf`（多页中文 PDF 实测）、`.docx`（原样式与表格保留导出）、`.txt`（UTF-8 / GB18030 / UTF-16 / UTF-32 自动探测）及 **`.srt` / `.vtt` 字幕**（保留时间轴与注释）
  - 支持多文件批量翻译（撒罗耶语自动使用 `_saloye` 后缀）、实时进度、结果汇总与一键打包 ZIP
- **规则偏好持久化、历史收藏与新手引导**：自动记忆语言对、声调风格、撒语声线、浅/深色主题、规则开关与历史上限（`settings.json`）；历史面板支持置顶收藏、搜索、单条删除、恢复与 CSV/JSON/TXT 导出；支持 `Ctrl+Enter`（macOS `⌘+Enter`）快捷翻译与初次启动动画引导

## 🔁 翻译规则示例表

以下输出均由当前 `core/translate.py` 与 `core/saloye.py` 实际运行生成：

| 模式 / 选项 | 输入 | 输出 | 说明 |
| :--- | :--- | :--- | :--- |
| 阿语 · 古韵（`Style.TONE`） | `你好世界` | `Èijìhs oǎhǐn` | 分词 → 带声调拼音 → 字符倒序 + 词序反转 |
| 阿语 · 音韵（`Style.TONE2`） | `你好世界` | `4eij4ihs o3ah3in` | 数字标调，不拆分音节内部数字 |
| 阿语 · 无声调（`Style.NORMAL`） | `你好世界` | `Eijihs oahin` | 移除全部声调符号 |
| 阿语 · 逆向还原（默认汉字） | `Eijihs， oahin。` / `Haimgim uy Ibash` | `你好，世界。` / `伊巴什与海境` | 内置核心词典多词匹配 + 离线 P2C 声调/Viterbi 解码 |
| 阿语 · 逆向还原（纯拼音模式） | `Eijihs， oahin。`（关闭拼音转汉字） | `nihao， shijie。` | 还原为正常词序拼音（保留 `keep_ascii` 英文/数字） |
| 撒罗耶语 · 自动构词 | `白云` / `黄沙` / `开门` | `Bulut Haq` / `Qum Sarigh` / `Duvar Hach` | 中心语前置定中复合 / OV 动宾复合 |
| 撒罗耶语 · `pos` 轻句法 | `学者们在书院里读书` | `Kitab Voqu Madrasa Nang yiaz Bilgalar` | 复数 `-lar` + 方位后置词 `Nang yiaz` + OVS |
| 撒罗耶语 · 副词与完成体 | `静静地看` / `他已经去了` | `Tinch La Kor` / `Dro Zin Vo` | 形容词 `La` 副词化 / 完成体 `Zin` |
| 撒罗耶语 · 使动轻动词 | `使昏暗` | `Tarik kar` | 形容词 + 轻动词 `kar`（`暗` 避 `Na` 撞音） |
| 撒罗耶语 · 逆向还原（SOV + 锚点） | `Hagar Jangpa Kel Xah, De Hargiz Na Buz.` | `若 战士 将来, 它 终不破.` | 自动识别派生 `-pa`、回指 `De` 与 SOV 句式 |
| 撒罗耶语 · 逆向还原（OOV 汉字） | `Tam baliq zi voal'ug yiag'uf zin qar haq.` | `白雪 已覆盖 古老 之 城墙.` | 414 音节 DP 逆映射 + 词典锚点 Viterbi 转汉字 |
| 阿米诺斯语 → 撒罗耶语 | `Haimgim uy Ibash` | `Hoikim eh Yibash` | 词源直映 + 正字法归正 |
| 成对括号/引号保护 | `测试（你好）` | `（oahin） ihsec` | 反转词序时同步翻转括号方向 |

## 📁 项目结构

```text
AminoacTranslate/
├── flet_Main.py                      # Flet 0.85.3 跨平台主入口（三语下拉抽屉 + IPA + 双轨语音）
├── ui/
│   ├── theme.py                      # 浅/深色配色与文本预览工具
│   ├── history_panel.py              # 历史面板组件（搜索/置顶/导出/清空）
│   ├── onboarding.py                 # 初次启动动画引导弹窗
│   └── dialogs.py                    # 规则偏好（含可选 AI 配置）、四标签词典与形态中心、朗读设置、双向逐词多候选与批量汇总
├── core/
│   ├── version.py                    # 统一版本号读取（以 pyproject.toml 为唯一来源）
│   ├── settings.py                   # 用户偏好持久化（语言对/声调/撒语声线/主题/规则/AI 配置/历史上限）
│   ├── saloye.py                     # 撒罗耶语引擎（JSON 动态词典/414音节逆映射/POS轻句法/派生器/IPA/神经与SAPI5适配/SOV-OVS还原）
│   ├── p2c.py                        # 离线「拼音 → 汉字」声调感知双索引 + 词典锚点约束 Viterbi 解码器
│   ├── ai_postedit.py                # 可选 AI 词典锚定语境润色（纯标准库兼容 Ollama / OpenAI / DeepSeek）
│   ├── community_dict.py             # 本地核心词典读写（aminoac.json）与 GitHub 社区词库拉取
│   ├── translate.py                  # 分词、拼音转换、括号翻转、双向逐词对照、逆向还原与自定义词典
│   ├── subtitle.py                   # SRT / WebVTT 字幕解析与翻译
│   ├── file_io.py                    # 文档/字幕读取、编码探测、DOCX/PDF 导出、批量与 ZIP 打包
│   ├── history.py                    # 历史记录模型、置顶裁剪与 CSV/JSON/TXT 导出
│   ├── audio.py                      # 桌面端 TTS（edge-tts 神经语音 + winmm MCI + SAPI5 离线回退）
│   └── mobile_audio.py               # 移动端 TTS/音频（纯 Python WAV 倒放、Android TTS、可选 gTTS）
├── dicts/
│   ├── index.json                    # 词库索引（aminoac 331 条 + saloye 877 条）
│   ├── saloye.json                   # 撒罗耶语历时层累全量词典（含 sl/source/ipa/pos）
│   └── aminoac.json                  # 阿米诺斯语核心词典
├── saloye_ipa.md                     # 撒罗耶语整体设计规范（谱系/历时音变/词性派生/IPA/雅言韵律）
├── saloye_dict.md                    # 撒罗耶语权威词典文档（含数词与十二月神名历）
├── Aminoac/
│   ├── main.py                       # Tkinter 桌面入口（已停止维护，仅存档）
│   ├── check.py                      # 依赖检查与自动安装脚本
│   ├── custom_dict.json              # 默认自定义词典文件
│   └── requirements.txt              # 桌面端依赖列表
├── assets/                           # 应用图标（icon.png / icon.ico / icon.icns）
├── tests/
│   ├── test_core.py                  # 单元测试（54 个用例）
│   └── fixtures/                     # 实测样本（UTF-8 / GB18030 TXT、DOCX、2 页中文 PDF）
├── pyproject.toml                    # Flet 打包、版本唯一来源（v2.6.0）与桌面/移动端依赖
├── .github/                          # CI/CD 工作流与 Issue/PR 模板
├── updated.md                        # 更新日志
├── readme.md                         # 项目说明
└── LICENSE                           # 开源协议
```

## 🚀 环境与安装

- **Python**：建议 `3.10`（如 Conda 环境 `aminoac_env`）
- **操作系统**：Windows / macOS / Android（桌面端撒罗耶语神经语音需安装 `edge-tts`，Windows 播放 MP3 零 `ffmpeg` 依赖）

```powershell
# 方式一：安装完整桌面依赖（含 edge-tts）
pip install -r Aminoac/requirements.txt
pip install edge-tts

# 方式二：运行依赖检查脚本
python Aminoac/check.py
```

## 💻 启动与测试

```powershell
# 启动 Flet 应用
python flet_Main.py

# 运行全部 54 项单元测试
python -m unittest discover -s tests -v
```

## 📦 打包与发布（EXE / macOS / APK）

- **Windows EXE / macOS `.app`**：通过 `flet pack` 与 `assets/icon.ico` / `assets/icon.icns` 构建。
- **Android APK（方案 A 离线真倒放）**：通过 `flet build apk`（`arm64-v8a`）打包，`pyproject.toml` 已声明 `flet-audio>=0.85.3`、`pyjnius; sys_platform == 'android'` 与 `source_packages = ["jieba"]`。
- **Android 正式签名**：在仓库 **Settings → Secrets and variables → Actions** 配置 `ANDROID_KEYSTORE_BASE64`、`ANDROID_KEYSTORE_PASSWORD`、`ANDROID_KEY_PASSWORD`、`ANDROID_KEY_ALIAS`（未配置时自动回退 debug 签名）。
- **自动发布 Release**：推送 `v*` 标签（如 `git tag v2.6.0 && git push origin v2.6.0`）自动触发 CI 打包并发布 GitHub Release。

## 🤝 社区词库投稿与维护

- **普通用户投稿**：在「词典 → 自定义」点击 **投稿词库**（或打开仓库 Issue 选择「社区词库投稿」），粘贴或上传导出的 JSON / CSV 即可。
- **维护者收录**：将 JSON 词库放入 `dicts/`（同时支持扁平 `"词": "译文"` 与结构化 `{"sl": "...", "source": "...", "ipa": "...", "pos": "..."}` 格式）并在 [dicts/index.json](dicts/index.json) 登记条目数即可。

## 📄 许可证

本项目遵循仓库根目录下的 [LICENSE](LICENSE) 协议。
