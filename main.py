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


def load_file(path):
    """从指定路径加载 JSON 文件。"""
    with open(path, encoding="utf-8") as f:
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


def run_detect(mode, votes, replies_path=None, ground_truth_path=None, no_gt=False):
    """执行检测 + 评估（gt可选）+ 报告。"""
    from detector import detect_all
    from evaluator import evaluate
    from report import print_console_summary, gen_markdown_report

    # 加载数据文件
    if replies_path is None:
        replies_path = os.path.join(BASE, "data", "replies.json")
    cases = load_file(replies_path)

    # ground_truth 可选：no_gt=True 表示用户主动跳过；否则按指定路径或默认路径加载
    gt = None
    gt_map = {}
    if not no_gt:
        if ground_truth_path is None:
            default_gt = os.path.join(BASE, "data", "ground_truth.json")
            if os.path.exists(default_gt):
                ground_truth_path = default_gt
        if ground_truth_path and os.path.exists(ground_truth_path):
            gt = load_file(ground_truth_path)
            gt_map = {g["id"]: g for g in gt}

    mode_label = {"rule": "纯规则", "llm": "纯LLM", "hybrid": "规则+LLM(混合)"}[mode]
    log("=" * 70)
    log(f"0110 客服回复幻觉检测")
    log(f"模式: {mode}（{mode_label}）")
    log(f"数据: {replies_path}（{len(cases)} 条）")
    if gt:
        log(f"标注: {ground_truth_path}（{len(gt)} 条，将计算检出率）")
    else:
        log(f"标注: 未提供（仅检测，不计算检出率）")
    if mode != "rule":
        from llm_client import MODEL
        log(f"模型: DeepSeek ({MODEL}) | 策略: 多轮并发投票(并发度8)")
    log("=" * 70)

    has_gt = gt is not None
    total_steps = 3 if has_gt else 2
    log(f"\n[1/{total_steps}] 检测 {len(cases)} 条回复（模式={mode}）...")
    t0 = time.time()

    def progress(i, total, cid):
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

    if has_gt:
        log(f"\n[2/{total_steps}] 对比 ground_truth 计算检出率...")
        eval_result = evaluate(detections, gt)
        eval_path = os.path.join(results_dir, f"evaluation{suffix}.json")
        save(eval_path, eval_result)
        log(f"  -> 评估结果: {eval_path}")
        log(f"\n[3/{total_steps}] 生成报告...")
        print_console_summary(detections, eval_result)
        report_path = os.path.join(results_dir, f"report{suffix}.md")
        gen_markdown_report(detections, eval_result, gt_map, report_path)
        log(f"\n  -> Markdown 报告: {report_path}")
    else:
        # 无 gt：只输出检测结果摘要，不算 P/R/F1
        log(f"\n[2/{total_steps}] 生成检测结果摘要（无 ground_truth，跳过检出率计算）...")
        _print_detection_only_summary(detections)
        report_path = os.path.join(results_dir, f"detections{suffix}_summary.txt")
        log(f"\n  -> 检测结果已保存: {det_path}")
    log(f"\n===== 完成（模式={mode}, 耗时={elapsed:.1f}s）=====")


def _print_detection_only_summary(detections):
    """无 ground_truth 时，只打印检测结果（不算指标）。"""
    from taxonomy import TAXONOMY
    print("\n" + "=" * 70)
    print("检测结果（未提供 ground_truth，仅展示检测项，不计检出率）")
    print("=" * 70)
    print(f"{'ID':<8}{'是否幻觉':<10}{'类型':<14}{'严重度':<8}简述")
    print("-" * 70)
    type_dist = {}
    for d in detections:
        hallu = "是" if d["predicted_is_hallucination"] else "否"
        tlabel = d.get("predicted_type_label", "—")[:12]
        sev = d.get("predicted_severity", "—")
        brief = d.get("user_question", "")[:22]
        print(f"{d['id']:<8}{hallu:<10}{tlabel:<14}{sev:<8}{brief}")
        if d["predicted_is_hallucination"]:
            t = d.get("predicted_type", "UNKNOWN")
            type_dist[t] = type_dist.get(t, 0) + 1
    print("=" * 70)
    hallu_n = sum(1 for d in detections if d["predicted_is_hallucination"])
    print(f"共 {len(detections)} 条，其中判定为幻觉 {hallu_n} 条。")
    if type_dist:
        print("类型分布: " + ", ".join(f"{TAXONOMY.get(k,{}).get('label',k)}({v})" for k, v in type_dist.items()))


def main():
    parser = argparse.ArgumentParser(
        description="0110 客服回复幻觉检测",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例:\n"
               "  python main.py                          # 默认 hybrid\n"
               "  python main.py --mode rule              # 纯规则(秒级,免费)\n"
               "  python main.py --mode llm               # 纯LLM(最准)\n"
               "  python main.py --demo                   # 看已有结果\n"
               "  python main.py --replies my.json        # 用自己的数据\n"
               "  python main.py --replies a.json --ground-truth b.json\n")
    parser.add_argument("--mode", choices=["rule", "llm", "hybrid"], default="hybrid",
                        help="检测模式: rule纯规则 / llm纯LLM / hybrid混合(默认)")
    parser.add_argument("--votes", type=int, default=3,
                        help="LLM 投票轮数(默认3)")
    parser.add_argument("--demo", action="store_true",
                        help="无需Key，直接展示已跑好的结果")
    parser.add_argument("--replies", default=None,
                        help="待检测的回复数据文件路径(默认 data/replies.json)")
    parser.add_argument("--ground-truth", dest="ground_truth", default=None,
                        help="人工标注文件路径(可选，有则计算检出率)")
    parser.add_argument("--no-ground-truth", dest="no_gt", action="store_true",
                        help="明确不使用 ground_truth（仅检测，不算检出率）")
    args = parser.parse_args()

    if args.demo:
        run_demo()
        return

    # 校验 replies 文件
    if args.replies and not os.path.exists(args.replies):
        log(f"[!] 找不到文件: {args.replies}")
        sys.exit(1)
    if args.ground_truth and not os.path.exists(args.ground_truth):
        log(f"[!] 找不到文件: {args.ground_truth}")
        sys.exit(1)

    if not ensure_api_key(args.mode):
        sys.exit(1)

    run_detect(args.mode, args.votes, args.replies, args.ground_truth, args.no_gt)


if __name__ == "__main__":
    main()
