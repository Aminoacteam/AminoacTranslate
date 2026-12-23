# AminoacTranslate（阿弥诺斯语翻译器）

一个基于 Python 与 Tkinter 的轻量级桌面翻译工具，用于将中文文本或文档转换为“阿弥诺斯语”（分词 → 转拼音 → 字符倒序及词序/句序反转），并支持历史记录与倒放语音朗读。

> 历史版本更新记录已移至 [updated.md](updated.md)。

## ✨ 主要功能

- **多风格拼音翻译**：支持三种输出模式
  - **古韵**（`Style.TONE`）：保留声调符号，如 `nǐ`
  - **音韵**（`Style.TONE2`）：数字标调，如 `ni3`
  - **无声调**（`Style.NORMAL`）：移除声调符号，如 `ni`
- **多句与段落处理**：支持带标点符号的多句、多段落文本翻译与长句切分
- **文档翻译**：支持导入 `.pdf`、`.docx`、`.txt` 文件，并将翻译结果导出为 `.txt`
- **历史记录**：自动保存最近 20 条翻译记录到 `output/translation_history.json`，双击记录可复制输出
- **倒放朗读**：通过 `pyttsx3` 生成语音并用 `pydub` 倒放（播放时依次尝试 `pydub`、`playsound`、`winsound`）
- **剪贴板复制**：一键将翻译结果复制到剪贴板

## 📁 项目结构

```text
AminoacTranslate/
├── Aminoac/
│   ├── main.py             # 程序入口，组装服务并启动 GUI
│   ├── check.py            # 依赖检查与自动安装脚本
│   ├── custom_dict.json    # 自定义词典文件
│   └── requirements.txt    # 依赖列表
├── core/
│   ├── translate.py        # 分词、拼音转换、倒序翻译及文档读取逻辑
│   ├── file_io.py          # 文档读取、分段与批量翻译
│   ├── history.py          # 历史记录模型与 JSON 持久化
│   └── audio.py            # TTS 与音频倒放工具模块
├── gui/
│   └── main_window.py      # Tkinter 主界面
├── updated.md              # 更新日志
├── readme.md               # 项目说明
└── LICENSE                 # 开源协议
```

## 🚀 环境与安装

- **Python**：建议 `3.10`（可用 Anaconda/Conda 创建虚拟环境）
- **系统依赖**：建议安装 **FFmpeg**（用于音频处理）
- **操作系统**：主要面向 Windows（TTS 依赖 `pywin32` / 中文语音包）

安装依赖：

```powershell
# 方式一：通过 requirements.txt 安装
pip install -r Aminoac/requirements.txt

# 方式二：运行依赖检查脚本（会自动安装缺失模块）
cd Aminoac
python check.py
```

> 说明：仓库已取消追踪 `Aminoac/Libs/` 目录，新环境请通过上述命令安装依赖。

## 💻 使用方式

在项目根目录或 `Aminoac/` 目录下启动主程序：

```powershell
python Aminoac/main.py
```

或在 `Aminoac/` 目录下运行：

```powershell
cd Aminoac
python main.py
```

## 📝 注意事项

- 项目测试尚不充分，如遇到 bug 欢迎反馈。
- 若语音合成或文件读写出现权限问题，可尝试使用管理员权限启动。
- 当前默认朗读功能依赖系统已安装的中文 TTS 语音引擎。

## 🗺️ 待实现 / 规划中

- 完善并整合 Flet 界面（相关实验代码位于 `fetch-merge-flet` 分支）
- 完善 PDF 翻译导出测试
- 修复标点切分、自定义词典默认生效及历史时间戳持久化等已知问题
- 支持更多语种与字幕格式翻译

## 📄 许可证

本项目遵循仓库根目录下的 [LICENSE](LICENSE) 协议。
