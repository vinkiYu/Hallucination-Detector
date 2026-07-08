# -*- coding: utf-8 -*-
"""
分批检测脚本（前台运行，支持断点续跑）
=====================================
用法: python run_batch.py
- 每次 START..END 的批次（命令行参数）
- 已检测的结果累加保存到 results/detections_partial.json
- 最后用 python run_batch.py finalize 合并并生成报告

示例:
  python run_batch.py 0 4     # 跑第 1-4 条 (索引0-3)
  python run_batch.py 4 8     # 跑第 5-8 条
  ...
  python run_batch.py finalize # 合并 + 评估 + 生成报告
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
from detector import detect_one
from evaluator import evaluate
from report import print_console_summary, gen_markdown_report

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
RESULTS = os.path.join(BASE, "results")
PARTIAL = os.path.join(RESULTS, "detections_partial.json")
os.makedirs(RESULTS, exist_ok=True)


def load_json(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def main():
    args = sys.argv[1:]
    cases = load_json(os.path.join(DATA, "replies.json"))

    if args and args[0] == "finalize":
        finalize(cases)
        return

    if len(args) < 2:
        print("用法: python run_batch.py <start> <end>   或  python run_batch.py finalize")
        print("示例: python run_batch.py 0 4   # 跑索引 0,1,2,3")
        return

    start, end = int(args[0]), int(args[1])
    batch = cases[start:end]
    existing = load_json(PARTIAL)
    done_ids = {d["id"] for d in existing}

    print(f"批次: 索引[{start}:{end}] 共 {len(batch)} 条，已积累 {len(done_ids)} 条结果\n")
    t0 = time.time()
    new_results = list(existing)

    for i, c in enumerate(batch):
        if c["id"] in done_ids:
            print(f"  [{start+i}] {c['id']} 已存在，跳过")
            continue
        tc0 = time.time()
        print(f"  [{start+i}] {c['id']} 检测中... Q: {c['user_question'][:24]}", flush=True)
        try:
            r = detect_one(c, votes=3)
            new_results.append(r)
            save_json(PARTIAL, new_results)  # 每条即时保存
            flag = "幻觉" if r["predicted_is_hallucination"] else "正常"
            print(f"        -> {flag} | {r['predicted_type_label']} | {r['predicted_severity']} | {time.time()-tc0:.1f}s")
        except Exception as e:
            print(f"        -> 出错: {type(e).__name__}: {e}")
            # 出错也记录占位，避免反复重试
            new_results.append({
                "id": c["id"], "user_question": c["user_question"],
                "predicted_is_hallucination": None, "predicted_type": "ERROR",
                "predicted_type_label": "检测出错", "predicted_severity": "—",
                "evidence": str(e), "stage_a": None, "stage_b": None, "confirm_neg": None,
                "error": str(e),
            })
            save_json(PARTIAL, new_results)

    print(f"\n批次完成，耗时 {time.time()-t0:.1f}s。累计已检测 {len(new_results)} 条。")


def finalize(cases):
    """合并所有部分结果，去重排序，评估并生成报告。"""
    partial = load_json(PARTIAL)
    # 按 replies 顺序去重
    by_id = {}
    for d in partial:
        if d.get("predicted_is_hallucination") is not None or "error" not in d:
            by_id[d["id"]] = d

    ordered = [by_id[c["id"]] for c in cases if c["id"] in by_id]
    print(f"合并完成: {len(ordered)}/{len(cases)} 条有效结果")

    if len(ordered) < len(cases):
        missing = [c["id"] for c in cases if c["id"] not in by_id]
        print(f"警告: 缺少 {len(cases)-len(ordered)} 条: {missing}")

    save_json(os.path.join(RESULTS, "detections.json"), ordered)
    print(f"-> 已保存 results/detections.json")

    gt = load_json(os.path.join(DATA, "ground_truth.json"))
    eval_result = evaluate(ordered, gt)
    save_json(os.path.join(RESULTS, "evaluation.json"), eval_result)
    print(f"-> 已保存 results/evaluation.json")

    gt_map = {g["id"]: g for g in gt}
    print_console_summary(ordered, eval_result)
    report_path = os.path.join(RESULTS, "report.md")
    gen_markdown_report(ordered, eval_result, gt_map, report_path)
    print(f"\n-> Markdown 报告: {report_path}")


if __name__ == "__main__":
    main()
