import subprocess
import sys

# 需要的第三方模块（导入名: 推荐的安装包）
required_packages = {
    "pypinyin": "pypinyin",
    "jieba": "jieba",
    "pdfplumber": "pdfplumber",
    "pyperclip": "pyperclip",
    "docx": "python-docx",
    "charset_normalizer": "charset-normalizer",
    "pydub": "pydub",
    "playsound": "playsound",
    "pyttsx3": "pyttsx3",
    "flet": "flet flet-desktop",
}

if sys.platform == "win32":
    required_packages["win32api"] = "pywin32"


def is_installed(module_name):
    try:
        __import__(module_name)
        return True
    except ImportError:
        return False


def install_package(packages_str):
    print(f"正在安装：{packages_str}")
    subprocess.check_call([sys.executable, "-m", "pip", "install"] + packages_str.split())


def main():
    missing = []
    for module, install_cmd in required_packages.items():
        if not is_installed(module):
            print(f"[缺少] {module}")
            missing.append(install_cmd)

    if missing:
        unique_pkgs = []
        for cmd in missing:
            for pkg in cmd.split():
                if pkg not in unique_pkgs:
                    unique_pkgs.append(pkg)
        all_to_install = " ".join(unique_pkgs)
        print(f"\n需要安装的依赖包：{all_to_install}\n")
        try:
            install_package(all_to_install)
            print("\n✅ 所有缺失模块已安装完毕！")
        except Exception as e:
            print(f"❌ 安装失败: {e}")
            print("请手动运行：")
            print(f"pip install {all_to_install}")
    else:
        print("\n✅ 所有依赖模块都已安装，无需操作。")


if __name__ == "__main__":
    main()
    print("检查完成！")
