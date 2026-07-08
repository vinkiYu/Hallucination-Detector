# -*- coding: utf-8 -*-
"""
0110 客服回复幻觉检测 — 主入口
============================
运行: python main.py
流程: 加载数据 → 多轮交叉验证检测 → 对比 ground_truth 评估 → 生成报告
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
from detector import detect_all
from evaluator import evaluate
from report import print_console_summary, gen_markdown_report

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
RESULTS = os.path.join(BASE, "results")
os.makedirs(RESULTS, exist_ok=True)
LOG_PATH = os.path.join(BASE, "run.log")


def log(msg):
    """同时输出到控制台和日志文件，文件实时 flush（解决后台运行看不到进度的问题）。"""
    print(msg, flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(msg + "\n")
        f.flush()


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def main():
    # 重置日志
    with open(LOG_PATH, "w", encoding="utf-8") as f:
        f.write("")
    log("=" * 70)
    log("0110 客服回复幻觉检测")
    log("模型: DeepSeek (deepseek-chat) | 策略: 多轮交叉验证")
    log("=" * 70)

    cases = load("replies.json")
    gt = load("ground_truth.json")
    gt_map = {g["id"]: g for g in gt}

    # ---- 检测 ----
    log(f"\n[1/3] 开始检测 {len(cases)} 条回复（每条 3 轮投票 + 非幻觉二次确认）...")
    t0 = time.time()

    def progress(i, total, cid):
        elapsed = time.time() - t0
        eta = elapsed / i * (total - i) if i else 0
        log(f"  ({i}/{total}) {cid}  已用 {elapsed:.0f}s, 剩余约 {eta:.0f}s")

    detections = detect_all(cases, votes=3, confirm_negatives=True, on_progress=progress)
    log(f"检测完成，总耗时 {time.time() - t0:.1f}s")

    # 保存原始检测结果
    det_path = os.path.join(RESULTS, "detections.json")
    with open(det_path, "w", encoding="utf-8") as f:
        json.dump(detections, f, ensure_ascii=False, indent=2)
    log(f"  -> 检测结果已保存: {det_path}")

    # ---- 评估 ----
    log("\n[2/3] 对比 ground_truth 计算检出率...")
    eval_result = evaluate(detections, gt)
    eval_path = os.path.join(RESULTS, "evaluation.json")
    with open(eval_path, "w", encoding="utf-8") as f:
        json.dump(eval_result, f, ensure_ascii=False, indent=2)
    log(f"  -> 评估结果已保存: {eval_path}")

    # ---- 报告 ----
    log("\n[3/3] 生成报告...")
    print_console_summary(detections, eval_result)
    report_path = os.path.join(RESULTS, "report.md")
    gen_markdown_report(detections, eval_result, gt_map, report_path)
    log(f"\n  -> Markdown 报告已保存: {report_path}")
    log("\n===== 全部完成 =====")


if __name__ == "__main__":
    main()
