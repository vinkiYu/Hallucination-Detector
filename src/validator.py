# -*- coding: utf-8 -*-
"""
数据文件校验器（Validator）
==========================
三层校验：结构 → 字段 → 传反检测。
run.py（交互，失败重输）和 main.py（命令行，失败退出）共用。

校验项：
  L1 结构：非空 list 数组
  L2 字段：replies 必含 id/user_question/system_reply/knowledge_base
           ground_truth 必含 id/is_hallucination
  L3 传反：用字段特征判断文件类型是否与声称的用途一致
"""
import json
import os

# 各文件类型的必需字段
REQUIRED_FIELDS = {
    "replies": ["id", "user_question", "system_reply", "knowledge_base"],
    "ground_truth": ["id", "is_hallucination"],
}

# 字段特征 → 文件类型指纹（用于传反检测）
FINGERPRINT = {
    "system_reply": "replies",
    "knowledge_base": "replies",
    "user_question": "replies",
    "is_hallucination": "ground_truth",
    "hallucination_type": "ground_truth",
}


class ValidationError(Exception):
    """校验失败异常，message 给用户看。"""
    pass


def _load_json(path):
    """加载 JSON，捕获各类解析错误转成友好提示。"""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ValidationError(f"找不到文件: {path}")
    except json.JSONDecodeError as e:
        raise ValidationError(f"JSON 格式错误（第{e.lineno}行）: {e.msg}")
    except UnicodeDecodeError:
        # 尝试其他编码
        try:
            with open(path, encoding="gbk") as f:
                return json.load(f)
        except Exception:
            raise ValidationError("文件编码无法识别，请保存为 UTF-8 编码")
    except Exception as e:
        raise ValidationError(f"读取文件失败: {e}")


def _check_structure(data, path):
    """L1 结构校验：必须是 list 且非空。"""
    if not isinstance(data, list):
        # 常见错误：{"data":[...]} 这种对象包裹
        if isinstance(data, dict):
            keys = list(data.keys())
            raise ValidationError(
                f"文件应是数组 [...]，但读到一个对象 {{...}}（含字段: {keys[:3]}）。"
                f"请确认 JSON 顶层是一个数组，例如 [{chr(123)}...{chr(125)}, ...]。"
            )
        raise ValidationError(f"文件应是数组 [...]，但读到 {type(data).__name__} 类型。")
    if len(data) == 0:
        raise ValidationError("文件是空数组，没有任何数据。")
    return data


def _check_fields(data, expected_type, path):
    """L2 字段校验：每条记录必含必需字段；L3 传反检测。"""
    required = REQUIRED_FIELDS[expected_type]
    missing_count = {f: 0 for f in required}
    # 统计每条记录缺哪些字段
    non_dict_count = 0
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            non_dict_count += 1
            continue
        for f in required:
            if f not in item:
                missing_count[f] += 1

    # 非字典记录
    if non_dict_count > 0:
        raise ValidationError(
            f"有 {non_dict_count} 条记录不是对象（{chr(123)}...{chr(125)}）格式。"
        )

    # 收集缺失严重的字段（>一半记录缺）
    total = len(data)
    badly_missing = [f for f, c in missing_count.items() if c > total / 2]
    if badly_missing:
        # L3 传反检测：用字段指纹判断是不是填反了
        swapped = _detect_swapped(data, expected_type)
        if swapped:
            other = "ground_truth" if expected_type == "replies" else "replies"
            other_cn = "人工标注文件" if expected_type == "replies" else "回复数据文件"
            raise ValidationError(
                f"该文件缺少 {expected_type} 必需字段 {badly_missing}，"
                f"但含有 {other} 的特征字段（如 {swapped}）。"
                f"\n  → 很可能把这个文件填反了：当前选的是「"
                f"{'回复数据' if expected_type=='replies' else '人工标注'}」，"
                f"但这个文件看起来是「{other_cn}」。请检查后重新选择。"
            )
        raise ValidationError(
            f"文件缺少必需字段: {badly_missing}。"
            f"\n  {expected_type} 文件每条记录应包含: {required}"
        )

    # 个别记录缺字段（<一半）—— 警告但不阻断
    partly_missing = [(f, c) for f, c in missing_count.items() if 0 < c <= total / 2]
    if partly_missing:
        detail = ", ".join(f"{f}(缺{c}条)" for f, c in partly_missing)
        # 返回警告信息，调用方可选择打印
        return f"⚠ 警告: 部分记录缺字段 {detail}（将影响这些记录的处理）"
    return None


def _detect_swapped(data, expected_type):
    """根据字段指纹判断文件是否被填反。返回匹配到的对方特征字段，或 None。"""
    if not data or not isinstance(data[0], dict):
        return None
    sample_keys = set()
    for item in data[:5]:  # 看前5条
        if isinstance(item, dict):
            sample_keys.update(item.keys())
    other_type = "ground_truth" if expected_type == "replies" else "replies"
    # 找有没有对方类型的特征字段
    matched = [k for k in sample_keys if FINGERPRINT.get(k) == other_type]
    return matched[0] if matched else None


def validate_file(path, expected_type):
    """
    校验一个数据文件。失败抛 ValidationError，调用方处理。
    Args:
        path: 文件路径
        expected_type: "replies" 或 "ground_truth"
    Returns:
        (data, warning_or_None): (解析后的数据, 警告信息或None)
    """
    data = _load_json(path)
    data = _check_structure(data, path)
    warning = _check_fields(data, expected_type, path)
    return data, warning


# ============================== 给 run.py 用的交互校验 ==============================

def validate_file_interactive(path, expected_type):
    """
    交互式校验：成功返回 (data, warning)，失败抛 ValidationError（含友好提示）。
    run.py 的 ask_data_file 循环捕获后让用户重输。
    """
    return validate_file(path, expected_type)
