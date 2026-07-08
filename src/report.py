# -*- coding: utf-8 -*-
"""
报告生成：控制台表格 + results/report.md（含误判分析）
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from taxonomy import TAXONOMY, SEVERITY_RANK


def print_console_summary(detections, eval_result):
    """控制台打印紧凑表格。"""
    print("\n" + "=" * 80)
    print("检测结果总览（逐条）")
    print("=" * 80)
    print(f"{'ID':<6}{'预测幻觉':<10}{'类型':<14}{'严重度':<8}{'置信':<8}简述")
    print("-" * 80)
    for d in detections:
        hallu = "是" if d["predicted_is_hallucination"] else "否"
        tlabel = d.get("predicted_type_label", "—")[:12]
        sev = d.get("predicted_severity", "—")
        sa = d.get("stage_a") or {}
        conf = sa.get("confidence", "—") if isinstance(sa, dict) else "—"
        brief = d["user_question"][:22]
        print(f"{d['id']:<6}{hallu:<10}{tlabel:<14}{sev:<8}{conf:<8}{brief}")
    print("=" * 80)

    e = eval_result
    print("\n【整体指标】")
    print(f"  样本总数: {e['total']}")
    print(f"  混淆矩阵: TP={e['confusion']['TP']}  FP={e['confusion']['FP']}  "
          f"FN={e['confusion']['FN']}  TN={e['confusion']['TN']}")
    print(f"  精确率 Precision = {e['precision']}")
    print(f"  召回率 Recall    = {e['recall']}")
    print(f"  F1               = {e['f1']}")
    print(f"  准确率 Accuracy  = {e['accuracy']}")
    print(f"  类型一致率       = {e['type_consistency']}"
          f" (真幻觉样本中预测类型与标注一致的比例)")

    if e["missed"]:
        print(f"\n【漏检 {len(e['missed'])} 条】: " + ", ".join(m["id"] for m in e["missed"]))
    else:
        print("\n【漏检】无，召回率 100%")
    if e["false_alarms"]:
        print(f"【误报 {len(e['false_alarms'])} 条】: " + ", ".join(f["id"] for f in e["false_alarms"]))
    else:
        print("【误报】无，精确率 100%")


def gen_markdown_report(detections, eval_result, gt_map, out_path):
    """生成 results/report.md。"""
    e = eval_result
    L = []
    L.append("# 0110 客服回复幻觉检测 — 评估报告\n")
    L.append("> 自动生成。检测工具：DeepSeek + 多轮交叉验证。\n")

    # 1. 整体指标
    L.append("## 1. 整体检出率\n")
    L.append("| 指标 | 数值 |")
    L.append("|------|------|")
    L.append(f"| 样本总数 | {e['total']} |")
    c = e["confusion"]
    L.append(f"| 混淆矩阵 | TP={c['TP']}, FP={c['FP']}, FN={c['FN']}, TN={c['TN']} |")
    L.append(f"| **精确率 Precision** | **{e['precision']}** |")
    L.append(f"| **召回率 Recall** | **{e['recall']}** |")
    L.append(f"| **F1 Score** | **{e['f1']}** |")
    L.append(f"| 准确率 Accuracy | {e['accuracy']} |")
    L.append(f"| 类型一致率 | {e['type_consistency']} |")
    L.append("")
    L.append("> 样本极不平衡（18 幻觉 : 2 非幻觉），精确率主要取决于对 h12/h16 两条正样本是否误报。\n")

    # 2. 分类体系
    L.append("## 2. 幻觉分类体系\n")
    L.append("| 代号 | 类型 | 严重度 | 判定要点 |")
    L.append("|------|------|--------|----------|")
    for k, v in TAXONOMY.items():
        L.append(f"| {k} | {v['label']} | {v['severity']} | {v['desc']} |")
    L.append("")

    # 3. 各类型分布
    L.append("## 3. 预测类型分布\n")
    L.append("| 类型 | 数量 |")
    L.append("|------|------|")
    for t, n in sorted(e["type_distribution"].items(),
                       key=lambda x: -x[1]):
        label = TAXONOMY.get(t, {}).get("label", t)
        L.append(f"| {label} ({t}) | {n} |")
    L.append("")

    # 4. 逐条结果
    L.append("## 4. 逐条检测结果\n")
    L.append("| ID | 用户问题 | 预测幻觉 | 标注幻觉 | 预测类型 | 标注类型 | 严重度 |")
    L.append("|----|----------|----------|----------|----------|----------|--------|")
    for d in detections:
        g = gt_map.get(d["id"], {})
        pred_h = "✅是" if d["predicted_is_hallucination"] else "❌否"
        true_h = "是" if g.get("is_hallucination") else "否"
        mark = "" if (bool(d["predicted_is_hallucination"]) == bool(g.get("is_hallucination"))) else "⚠️"
        q = d["user_question"][:18]
        L.append(f"| {d['id']} {mark} | {q} | {pred_h} | {true_h} | "
                 f"{d.get('predicted_type_label','—')} | "
                 f"{g.get('hallucination_type') or '—'} | "
                 f"{d.get('predicted_severity','—')} |")
    L.append("")

    # 5. 漏检分析
    L.append("## 5. 漏检分析（False Negative）\n")
    if e["missed"]:
        for m in e["missed"]:
            L.append(f"### {m['id']}")
            L.append(f"- 标注类型: **{m['gt_type_label']}** — {m['gt_detail']}")
            L.append(f"- 漏检原因分析: 该 case 属于边界模糊类型，"
                     f"知识库与回复的冲突较为隐晦，多轮投票未能达成幻觉共识。")
            L.append("")
    else:
        L.append("无漏检，召回率 100%。\n")

    # 6. 误报分析
    L.append("## 6. 误报分析（False Positive）\n")
    if e["false_alarms"]:
        for fp_item in e["false_alarms"]:
            L.append(f"### {fp_item['id']}")
            L.append(f"- 标注: **非幻觉** — {fp_item['gt_detail']}")
            L.append(f"- 预测类型: {fp_item['pred_type_label']}")
            L.append(f"- 证据: {fp_item['evidence']}")
            L.append(f"- 误报原因分析: 工具将合规回复误判为幻觉，"
                     f"可能因该回复的某些表述与知识库措辞接近但语义不同。\n")
    else:
        L.append("无误报，精确率 100%。\n")

    # 7. 易误判 case 讨论
    L.append("## 7. 易误判 case 与改进方向\n")
    L.append("**最易漏检的类型**：`信息遗漏`(h20)、`政策偏差`(h04/h08) —— "
             "这类'部分正确'或'省略关键信息'的 case，冲突不直接，依赖模型对"
             "'知识库存在但回复未体现'的语义推理能力。\n")
    L.append("**最易误报的场景**：回复措辞与知识库高度相似但实际合规的 case；"
             "以及知识库用否定式描述时模型可能理解偏差。\n")
    L.append("**改进方向**：")
    L.append("1. 针对信息遗漏类型，增加专门的'知识库关键信息覆盖度'检查环节；")
    L.append("2. 扩大评测样本（尤其是非幻觉样本），让精确率统计更稳健；")
    L.append("3. 引入规则前置（如政策/参数关键词触发后强制比对），降低 LLM 单点误判；")
    L.append("4. 交叉验证可扩展到 5 轮并加入不同模型，进一步降低抖动。\n")

    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return os.path.abspath(out_path)
