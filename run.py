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


def ask_mode():
    """第2步：数字菜单选择检测模式。"""
    banner("第 2 步：选择检测模式")
    print("  [1] hybrid  规则 + LLM 混合（推荐，约30秒，精度最高）")
    print("  [2] llm     纯 LLM（约90秒，不依赖规则）")
    print("  [3] rule    纯规则（秒级，零 API 费用，但召回率较低）")
    while True:
        choice = input("\n请输入数字选择模式 [1/2/3]（默认 1）: ").strip()
        if choice in ("", "1"):
            return "hybrid"
        if choice == "2":
            return "llm"
        if choice == "3":
            return "rule"
        print("  [!] 请输入 1、2 或 3。")


def ask_data_file(file_type, description, default_name):
    """
    第3步：让用户提供 JSON 数据文件。
    file_type: 'replies' 或 'ground_truth'
    description: 文件用途说明
    default_name: 项目自带的默认文件名（如 replies.json）
    返回: 文件路径，或 None（用户跳过，仅 ground_truth 允许）
    """
    default_path = os.path.join(BASE, "data", default_name)
    has_default = os.path.exists(default_path)

    required = (file_type == "replies")
    # 强调必需/可选
    req_tag = "【必需】" if required else "【可选】"
    banner(f"第 3 步：提供 {description} {req_tag}")
    print(f"  请提供 {file_type} 数据文件（JSON 格式）。")
    if required:
        print(f"  ⚠ 这是必需文件，必须提供才能检测。")
    else:
        print(f"  这是可选文件 —— 提供则计算检出率(P/R/F1)，不提供则仅输出检测结果。")
    if has_default:
        print(f"  - 直接回车：使用项目自带的 {default_path}")
        print(f"  - 或输入你自己的 JSON 文件路径（绝对或相对路径）")
    else:
        if required:
            print(f"  - 项目未自带 {default_name}，必须输入 JSON 文件路径")
        else:
            print(f"  - 项目未自带 {default_name}，可输入路径或 skip 跳过")
    if not required:
        print(f"  - 输入 skip 跳过（跳过则不计算检出率，仅输出检测结果）")

    while True:
        hint = "回车=自带默认" if has_default else ("skip=跳过" if not required else "必填")
        inp = input(f"\n  {description} {req_tag} 文件路径 [{hint}]: ").strip().strip('"').strip("'")
        # 空输入
        if inp == "":
            if has_default:
                return default_path
            if not required:
                return None
            print(f"  [!] 必须提供 {description} 文件，请输入路径。")
            continue
        # 跳过
        if inp.lower() == "skip":
            if not required:
                print(f"  已跳过 {description}（将不计算检出率）。")
                return None
            print(f"  [!] {description} 是必需的，不能跳过。")
            continue
        # 校验文件
        if not os.path.exists(inp):
            print(f"  [!] 找不到文件: {inp}，请重新输入。")
            continue
        # 用 validator 做结构/字段/传反校验
        try:
            sys.path.insert(0, os.path.join(BASE, "src"))
            from validator import validate_file, ValidationError
            data, warning = validate_file(inp, file_type)
            if warning:
                print(f"  {warning}")
            print(f"  [✓] 已选择: {inp}（{len(data)} 条）")
            return inp
        except ValidationError as e:
            print(f"  [!] 校验失败: {e}")
            print(f"      请重新输入正确的 {description} 文件路径。")
            continue


def ensure_key_for_mode(mode):
    """第4步：按需引导配置 Key。rule 模式不需要。返回 True=继续, False=中止。"""
    if mode == "rule":
        print("\n[第 4 步] 当前为 rule 模式，无需 API Key，跳过配置。")
        return True

    banner("第 4 步：配置 DeepSeek API Key")
    key = get_env_key()
    if key:
        print(f"  [✓] 已从 .env 读取到 API Key（{key[:6]}...{key[-4:]}）")
        return True

    print(f"  {mode} 模式需要 DeepSeek API Key。")
    print("  获取方式：https://platform.deepseek.com/ → API Keys（新用户有免费额度）\n")
    while True:
        inp = input("  请粘贴 Key（sk-开头），或输入 skip 中止: ").strip()
        if inp.lower() == "skip":
            print("\n  已中止。你可以：")
            print("    - 重新运行并输入 Key")
            print("    - 选择 rule 模式（无需 Key）")
            print("    - 运行 python main.py --demo 查看已有结果")
            return False
        if not inp.startswith("sk-"):
            print("  [!] Key 应以 sk- 开头，请检查。")
            continue
        _write_env_key(inp)
        print(f"  [✓] Key 已保存到 .env（已加入 .gitignore，不会上传 GitHub）")
        return True


def main():
    banner("0110 客服回复幻觉检测 — 一键启动")

    # 支持命令行直接传参跳过交互（高级用户）
    args = sys.argv[1:]
    if "--demo" in args:
        # demo 模式直接转发
        check_python()
        _forward(args)
        return

    # ---- 5 步交互流程 ----
    # 第 1 步：检查 Python
    banner("第 1 步：检查运行环境")
    check_python()

    # 第 2 步：选择模式
    mode = ask_mode()

    # 第 3 步：提供数据文件
    replies_path = ask_data_file("replies", "待检测回复数据", "replies.json")
    gt_path = ask_data_file("ground_truth", "人工标注(用于算检出率)", "ground_truth.json")

    # 第 4 步：配置 Key（按模式）
    if not ensure_key_for_mode(mode):
        return

    # 第 5 步：开始检测
    banner("第 5 步：开始检测")
    print(f"  模式: {mode}")
    print(f"  回复数据: {replies_path}")
    print(f"  人工标注: {gt_path or '无（仅检测）'}")
    confirm = input("\n  回车开始检测，或输入 q 退出: ").strip()
    if confirm.lower() == "q":
        print("已退出。")
        return

    # 组装命令转发给 main.py
    cmd_args = ["--mode", mode, "--replies", replies_path]
    if gt_path:
        cmd_args += ["--ground-truth", gt_path]
    else:
        cmd_args += ["--no-ground-truth"]  # 用户主动跳过 gt
    print("\n启动检测...\n")
    _forward(cmd_args)


def _forward(extra_args):
    """转发给 main.py。"""
    main_path = os.path.join(BASE, "main.py")
    cmd = [sys.executable, main_path] + extra_args
    subprocess.call(cmd)


if __name__ == "__main__":
    main()
