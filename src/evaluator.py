# -*- coding: utf-8 -*-
"""
评估器：把检测结果与 ground_truth 对比，计算 P/R/F1/Accuracy，
并列出漏检(FN)、误报(FP)清单。
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from taxonomy import map_gt_type


def evaluate(detections, ground_truth):
    """
    detections: detector.detect_all 的输出
    ground_truth: data/ground_truth.json 的 list
    Returns: 评估结果 dict
    """
    gt_map = {g["id"]: g for g in ground_truth}

    tp = fp = fn = tn = 0
    fn_list, fp_list, correct_list = [], [], []
    type_correct = 0
    type_total_hallu = 0  # 真幻觉且预测也为幻觉的样本数（用于算类型一致率分母）

    for d in detections:
        cid = d["id"]
        g = gt_map.get(cid, {})
        true_h = bool(g.get("is_hallucination", False))
        pred_h = bool(d["predicted_is_hallucination"])
        true_type = map_gt_type(g.get("hallucination_type"))
        pred_type = d.get("predicted_type", "NONE")

        rec = {
            "id": cid,
            "true_is_hallucination": true_h,
            "pred_is_hallucination": pred_h,
            "true_type": true_type,
            "pred_type": pred_type,
            "gt_type_label": g.get("hallucination_type"),
            "pred_type_label": d.get("predicted_type_label"),
            "gt_detail": g.get("detail", ""),
            "evidence": d.get("evidence", ""),
            "severity": d.get("predicted_severity", "—"),
        }

        if pred_h and true_h:
            tp += 1
            correct_list.append(rec)
            type_total_hallu += 1
            if pred_type == true_type:
                type_correct += 1
        elif pred_h and not true_h:
            fp += 1
            fp_list.append(rec)
        elif (not pred_h) and true_h:
            fn += 1
            fn_list.append(rec)
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    accuracy = (tp + tn) / len(detections) if detections else 0.0
    type_consistency = type_correct / type_total_hallu if type_total_hallu else 0.0

    # 各类型分布
    type_dist = {}
    for d in detections:
        if d["predicted_is_hallucination"]:
            t = d.get("predicted_type", "UNKNOWN")
            type_dist[t] = type_dist.get(t, 0) + 1

    return {
        "total": len(detections),
        "confusion": {"TP": tp, "FP": fp, "FN": fn, "TN": tn},
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "accuracy": round(accuracy, 4),
        "type_consistency": round(type_consistency, 4),
        "missed": fn_list,       # 漏检 FN
        "false_alarms": fp_list,  # 误报 FP
        "type_distribution": type_dist,
    }
