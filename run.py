# -*- coding: utf-8 -*-
"""
一键启动脚本（跨平台）
====================
clone 后直接运行：
    python run.py            # 默认 hybrid 模式
    python run.py --mode llm
    python run.py --demo     # 无需 Key 看结果

功能：
  1. 检查 Python 版本
  2. 检查 .env / API Key，没有则交互式引导填入
  3. 转发给 main.py 执行
"""
import os
import sys
import shutil
import subprocess

# ---- Windows 控制台 UTF-8 设置（解决中文乱码，Linux/Mac 无害）----
if sys.platform == "win32":
    try:
        os.system("chcp 65001 >nul 2>nul")
    except Exception:
        pass
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
ENV_EXAMPLE = os.path.join(BASE, ".env.example")
ENV_FILE = os.path.join(BASE, ".env")


def banner(msg):
    print("\n" + "=" * 60)
    print(msg)
    print("=" * 60)


def check_python():
    if sys.version_info < (3, 6):
        print("[X] 需要 Python 3.6+，当前版本:", sys.version)
        sys.exit(1)
    print(f"[✓] Python {sys.version.split()[0]}")


def get_env_key():
    """从 .env 读取已有的 Key。"""
    if not os.path.exists(ENV_FILE):
        return None
    with open(ENV_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith("DEEPSEEK_API_KEY="):
                v = line.split("=", 1)[1].strip()
                if v and not v.startswith("sk-在这里") and not v.startswith("sk-xxx"):
                    return v
    return None


def guide_setup_key():
    """交互式引导用户配置 Key。"""
    banner("首次运行：需要配置 DeepSeek API Key")
    print("本工具用 DeepSeek 大模型做幻觉检测。需要一个 API Key。")
    print("\n获取方式：")
    print("  1. 访问 https://platform.deepseek.com/")
    print("  2. 注册/登录后进入 API Keys 页面创建 Key（形如 sk-xxxxxxxx）")
    print("  3. 新用户有免费额度，足够跑完本项目的 20 条数据\n")

    # 拷贝模板
    if not os.path.exists(ENV_FILE):
        if os.path.exists(ENV_EXAMPLE):
            shutil.copy(ENV_EXAMPLE, ENV_FILE)
        else:
            # 直接创建
            with open(ENV_FILE, "w", encoding="utf-8") as f:
                f.write("DEEPSEEK_API_KEY=\nDEEPSEEK_BASE_URL=https://api.deepseek.com\n"
                        "DEEPSEEK_MODEL=deepseek-chat\n")

    while True:
        key = input("请粘贴你的 DeepSeek API Key（sk-开头），或输入 skip 跳过: ").strip()
        if key.lower() == "skip":
            print("\n已跳过。你可以：")
            print("  - 手动编辑 .env 填入 Key 后重新运行")
            print("  - 运行 python main.py --mode rule 用纯规则模式（无需 Key）")
            print("  - 运行 python main.py --demo 查看已有结果")
            return False
        if not key.startswith("sk-"):
            print("  [!] Key 应以 sk- 开头，请检查后重新输入。")
            continue
        # 写入 .env
        _write_env_key(key)
        print(f"\n[✓] Key 已保存到 .env（已加入 .gitignore，不会上传 GitHub）")
        return True


def _write_env_key(key):
    """把 key 写入 .env 的 DEEPSEEK_API_KEY 行。"""
    lines = []
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE, encoding="utf-8") as f:
            lines = f.readlines()
    found = False
    for i, line in enumerate(lines):
        if line.strip().startswith("DEEPSEEK_API_KEY="):
            lines[i] = f"DEEPSEEK_API_KEY={key}\n"
            found = True
            break
    if not found:
        lines.insert(0, f"DEEPSEEK_API_KEY={key}\n")
    # 确保其他默认项也在
    has_base = any("DEEPSEEK_BASE_URL=" in l for l in lines)
    has_model = any("DEEPSEEK_MODEL=" in l for l in lines)
    if not has_base:
        lines.append("DEEPSEEK_BASE_URL=https://api.deepseek.com\n")
    if not has_model:
        lines.append("DEEPSEEK_MODEL=deepseek-chat\n")
    with open(ENV_FILE, "w", encoding="utf-8") as f:
        f.writelines(lines)


def main():
    banner("0110 客服回复幻觉检测 — 一键启动")

    # 1. 检查 Python
    check_python()

    # 2. 解析参数
    args = sys.argv[1:]

    # demo 模式或 rule 模式不需要 Key
    need_key = ("--demo" not in args) and not (
        "--mode" in args and args[args.index("--mode") + 1] == "rule"
    )

    if need_key:
        key = get_env_key()
        if not key:
            ok = guide_setup_key()
            if not ok:
                return

    # 3. 转发给 main.py（用 subprocess，正确处理含空格的 python 路径）
    print("\n启动检测...\n")
    main_path = os.path.join(BASE, "main.py")
    cmd = [sys.executable, main_path] + args
    subprocess.call(cmd)


if __name__ == "__main__":
    main()
