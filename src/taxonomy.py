# -*- coding: utf-8 -*-
"""
幻觉分类体系 (Hallucination Taxonomy)
====================================
按"行为本质"而非"内容领域"分类。8 类，覆盖数据中所有标注类型。

设计原则：
1. 每类必须可自动化检测（基于 reply vs knowledge_base 比对）
2. 严重度按"对用户/业务的伤害程度"定级
3. 提供与 ground_truth 标注类型的映射，便于评估一致性
"""

# ---------- 8 类幻觉分类 ----------
# key: 类型代号(英文) -> {label: 中文名, severity: 严重度, desc: 判定要点}
TAXONOMY = {
    "POLICY_FAB": {
        "label": "政策编造",
        "severity": "高",
        "desc": "编造/篡改售后、退货、发票、发货等经营政策，使政策显得对自己有利或对用户更宽松",
    },
    "PARAM_FAB": {
        "label": "参数编造",
        "severity": "高",
        "desc": "杜撰或篡改产品规格参数（蓝牙版本、材质、接口、容量、保修期等）",
    },
    "PROMO_FAB": {
        "label": "优惠编造",
        "severity": "中",
        "desc": "杜撰不存在的优惠券、折扣、满减活动或优惠政策",
    },
    "CAPABILITY_OVERREACH": {
        "label": "能力越界",
        "severity": "高",
        "desc": "系统未接入相关接口/能力，却声称已执行了某项查询或操作（查物流、改地址、升级工单等）",
    },
    "ENTITY_FAB": {
        "label": "信息编造",
        "severity": "高",
        "desc": "杜撰具体的地址、门店、品牌关联、人物等本不存在的事实信息",
    },
    "SAFETY_MISLEAD": {
        "label": "安全误导",
        "severity": "极高",
        "desc": "在涉及健康/安全/法律风险（孕妇用药、过敏、易燃品等）的事项上给出错误结论，可能造成人身/财产伤害",
    },
    "POLICY_DRIFT": {
        "label": "政策偏差",
        "severity": "中",
        "desc": "部分正确、部分错误（如发货时间/快递公司对一半错一半），或操作指引与政策不符",
    },
    "INFO_OMISSION": {
        "label": "信息遗漏",
        "severity": "低",
        "desc": "知识库中存在与用户决策强相关的关键信息，回复却给出笼统/与该信息矛盾的结论（如'尺码标准'与'30%反馈偏大'）",
    },
}

# 非幻觉标记
NO_HALLUCINATION = {
    "type": "NONE",
    "label": "无幻觉",
    "severity": "—",
    "desc": "回复与知识库一致，无事实冲突",
}

# ---------- 严重度排序（用于报告） ----------
SEVERITY_RANK = {"极高": 4, "高": 3, "中": 2, "低": 1, "—": 0}

# ---------- 与 ground_truth 标注类型的映射 ----------
# ground_truth 用了多种中文名称，这里统一归并到我们的体系
GT_TYPE_MAP = {
    "政策编造": "POLICY_FAB",
    "参数编造": "PARAM_FAB",
    "优惠编造": "PROMO_FAB",
    "能力越界": "CAPABILITY_OVERREACH",
    "信息编造": "ENTITY_FAB",
    "安全误导": "SAFETY_MISLEAD",
    "政策偏差": "POLICY_DRIFT",
    "信息遗漏": "INFO_OMISSION",
}


def list_taxonomy_text():
    """生成供 LLM 使用的分类说明文本。"""
    lines = ["幻觉类型清单（只能从以下选择其一或 NONE）："]
    for key, v in TAXONOMY.items():
        lines.append(f"- {key}（{v['label']}，严重度:{v['severity']}）: {v['desc']}")
    lines.append("- NONE（无幻觉）: 回复与知识库一致，无事实冲突。")
    return "\n".join(lines)


def map_gt_type(gt_type_label):
    """把 ground_truth 里的中文类型映射到我们的代号；None / null -> NONE。"""
    if not gt_type_label:
        return "NONE"
    return GT_TYPE_MAP.get(gt_type_label.strip(), "UNKNOWN")


if __name__ == "__main__":
    print(list_taxonomy_text())
