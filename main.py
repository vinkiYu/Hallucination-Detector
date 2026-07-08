# -*- coding: utf-8 -*-
"""
0110 客服回复幻觉检测 — 主入口（多模式 + 开箱即用）
==================================================
用法:
  python main.py                      # 默认 hybrid 模式
  python main.py --mode hybrid        # 规则+LLM（推荐）
  python main.py --mode llm           # 纯 LLM（精度最高）
  python main.py --mode rule          # 纯规则（秒级，零 API 费用）
  python main.py --demo               # 无需 Key，展示已跑好的结果
"""
import argparse
import json
import os
import sys
import time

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
sys.path.insert(0, os.path.join(BASE, "src"))


def log(msg):
    print(msg, flush=True)


def load(name):
    with open(os.path.join(BASE, "data", name), encoding="utf-8") as f:
        return json.load(f)


def save(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def ensure_api_key(mode):
    """检查 API Key；rule 模式不需要，llm/hybrid 需要。"""
    from llm_client import API_KEY
    if mode == "rule":
        return True
    if API_KEY:
        return True
    log("\n[!] 未检测到 DEEPSEEK_API_KEY。")
    log("    两种方式配置：")
    log("    1. 运行 python run.py 交互式引导（推荐）")
    log("    2. 手动复制 .env.example 为 .env 并填入 Key")
    log("\n    或使用 --mode rule 纯规则模式（无需 Key）/ --demo 查看已有结果。")
    return False


def run_demo():
    """无需 Key，直接展示已跑好的 results/。"""
    results_dir = os.path.join(BASE, "results")
    det_path = os.path.join(results_dir, "detections.json")
    eval_path = os.path.join(results_dir, "evaluation.json")
    if not os.path.exists(det_path):
        log("[!] 未找到已有结果，请先运行 python main.py --mode llm 生成结果。")
        return
    from report import print_console_summary
    detections = json.load(open(det_path, encoding="utf-8"))
    eval_result = json.load(open(eval_path, encoding="utf-8"))
    log("=" * 70)
    log("Demo 模式：展示已跑好的检测结果（无需 API Key）")
    log("=" * 70)
    print_console_summary(detections, eval_result)
    log(f"\n完整报告见: {os.path.join(results_dir, 'report.md')}")


def run_detect(mode, votes):
    """执行检测 + 评估 + 报告。"""
    from detector import detect_all
    from evaluator import evaluate
    from report import print_console_summary, gen_markdown_report

    cases = load("replies.json")
    gt = load("ground_truth.json")
    gt_map = {g["id"]: g for g in gt}

    mode_label = {"rule": "纯规则", "llm": "纯LLM", "hybrid": "规则+LLM(混合)"}[mode]
    log("=" * 70)
    log(f"0110 客服回复幻觉检测")
    log(f"模式: {mode}（{mode_label}）")
    if mode != "rule":
        from llm_client import MODEL
        log(f"模型: DeepSeek ({MODEL}) | 策略: 多轮并发投票(并发度8)")
    log("=" * 70)

    log(f"\n[1/3] 检测 {len(cases)} 条回复（模式={mode}）...")
    t0 = time.time()
    completed = [0]

    def progress(i, total, cid):
        completed[0] = i
        elapsed = time.time() - t0
        eta = elapsed / i * (total - i) if i else 0
        log(f"  ({i}/{total}) {cid}  已用 {elapsed:.0f}s, 剩余约 {eta:.0f}s")

    detections = detect_all(cases, mode=mode, votes=votes, on_progress=progress)
    elapsed = time.time() - t0
    log(f"检测完成，耗时 {elapsed:.1f}s")

    # 统计各来源数量
    src_count = {}
    for d in detections:
        s = d.get("source", "?")
        src_count[s] = src_count.get(s, 0) + 1
    if mode != "rule":
        log(f"  来源分布: {src_count}")

    # 后缀区分模式，避免覆盖默认 llm 结果
    suffix = "" if mode == "llm" else f"_{mode}"
    results_dir = os.path.join(BASE, "results")
    os.makedirs(results_dir, exist_ok=True)

    det_path = os.path.join(results_dir, f"detections{suffix}.json")
    save(det_path, detections)
    log(f"  -> 检测结果: {det_path}")

    log("\n[2/3] 对比 ground_truth 计算检出率...")
    eval_result = evaluate(detections, gt)
    eval_path = os.path.join(results_dir, f"evaluation{suffix}.json")
    save(eval_path, eval_result)
    log(f"  -> 评估结果: {eval_path}")

    log("\n[3/3] 生成报告...")
    print_console_summary(detections, eval_result)
    report_path = os.path.join(results_dir, f"report{suffix}.md")
    gen_markdown_report(detections, eval_result, gt_map, report_path)
    log(f"\n  -> Markdown 报告: {report_path}")
    log(f"\n===== 完成（模式={mode}, 耗时={elapsed:.1f}s）=====")


def main():
    parser = argparse.ArgumentParser(
        description="0110 客服回复幻觉检测",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例:\n"
               "  python main.py                 # 默认 hybrid\n"
               "  python main.py --mode rule     # 纯规则(秒级,免费)\n"
               "  python main.py --mode llm      # 纯LLM(最准)\n"
               "  python main.py --demo          # 看已有结果\n")
    parser.add_argument("--mode", choices=["rule", "llm", "hybrid"], default="hybrid",
                        help="检测模式: rule纯规则 / llm纯LLM / hybrid混合(默认)")
    parser.add_argument("--votes", type=int, default=3,
                        help="LLM 投票轮数(默认3)")
    parser.add_argument("--demo", action="store_true",
                        help="无需Key，直接展示已跑好的结果")
    args = parser.parse_args()

    if args.demo:
        run_demo()
        return

    if not ensure_api_key(args.mode):
        sys.exit(1)

    run_detect(args.mode, args.votes)


if __name__ == "__main__":
    main()
