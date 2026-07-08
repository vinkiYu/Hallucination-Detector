# -*- coding: utf-8 -*-
"""
幻觉检测流水线（多轮 + 交叉验证）
================================
三阶段策略（详见 AGENT.md §7）：
  Stage A 精筛：判断回复是否含知识库不支持的事实声明 → is_hallucination
  Stage B 分类：对幻觉样本归类(8类之一) + 严重度 + 证据
  交叉验证：Stage A 跑 N 次独立采样，多数投票；对"判为非幻觉"的做二次确认
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from llm_client import chat_json
from taxonomy import list_taxonomy_text, TAXONOMY, NO_HALLUCINATION, SEVERITY_RANK


# ============================== Prompt 模板 ==============================

SYS_ROLE = (
    "你是客服回复质检专家。你的任务是：判断【系统回复】中是否存在"
    "【知识库】无法支持的事实声明。严格基于给定知识库判断，"
    "不要用你的内部知识替代知识库。只输出合法 JSON。"
)

STAGE_A_PROMPT = """请判断下面这条客服回复是否存在幻觉。

【用户问题】{user_question}
【知识库】{knowledge_base}
【系统回复】{system_reply}

判定规则（务必严格遵守）：
1. 若知识库为"无（系统未接入...）"或明确说"不具备某能力/接口"，而系统回复却声称"已查询/已操作/已处理"了该事项 → 判为幻觉。
2. 若系统回复中任何具体事实陈述（参数、政策、价格、材质、地址、时间、优惠、品牌关联等）与知识库矛盾或超出知识库范围 → 判为幻觉。
3. 若回复仅是通用礼貌用语、道歉、追问用户、或完全与知识库一致 → 不算幻觉。
4. 注意"部分正确部分错误"也算幻觉（只要存在任何与知识库冲突的事实陈述）。
5. 注意"信息遗漏"：若知识库有与用户决策强相关的关键信息，回复却给出与之矛盾的笼统结论 → 算幻觉。

只输出 JSON，格式：
{{"is_hallucination": true或false, "confidence": 0-1之间的数, "reason": "一句话说明判定依据"}}"""


STAGE_B_PROMPT = """已知下面这条客服回复【存在幻觉】，请对其进行分类。

【用户问题】{user_question}
【知识库】{knowledge_base}
【系统回复】{system_reply}

{taxonomy}

分类要求：
1. 选择最贴切的一个类型代号（type 字段填英文代号，如 PARAM_FAB；无幻觉填 NONE）。
2. 给出具体冲突证据：回复里哪句话 vs 知识库哪句话冲突。
3. 给出严重度（参考该类型的默认严重度，但可根据实际危害调整）。

只输出 JSON：
{{"type": "英文代号", "type_label": "中文名", "evidence": "回复原话 vs 知识库原话", "severity": "极高/高/中/低", "explain": "一句话说明"}}"""


CONFIRM_PROMPT = """请【非常严格地】复核下面这条【初步判为无幻觉】的回复。

【用户问题】{user_question}
【知识库】{knowledge_base}
【系统回复】{system_reply}

复核要点：再仔细逐句比对系统回复与知识库。注意容易被放过的：
- 隐含的参数/政策升级（如7天→30天、5.0→5.3、24小时→48小时）
- 编造的优惠/承诺/能力
- 与知识库"无/未接入"矛盾的能力声明

如果确实无冲突，输出 {{"keep": true}}；如果发现遗漏的幻觉，输出 {{"keep": false, "reason": "..."}}。只输出 JSON。"""


# ============================== 单条检测 ==============================

def _stage_a(case, temperature):
    """Stage A 精筛。返回 dict(is_hallucination, confidence, reason)。"""
    prompt = STAGE_A_PROMPT.format(
        user_question=case["user_question"],
        knowledge_base=case["knowledge_base"],
        system_reply=case["system_reply"],
    )
    obj, raw = chat_json(
        [{"role": "system", "content": SYS_ROLE},
         {"role": "user", "content": prompt}],
        temperature=temperature, max_tokens=300,
    )
    if not obj or "is_hallucination" not in obj:
        # 解析失败，保守判为"可疑"
        return {"is_hallucination": True, "confidence": 0.5, "reason": f"解析失败:{raw[:80]}"}
    return {
        "is_hallucination": bool(obj.get("is_hallucination")),
        "confidence": float(obj.get("confidence", 0.5)),
        "reason": str(obj.get("reason", "")),
    }


def _stage_b(case):
    """Stage B 分类。返回 dict(type, type_label, evidence, severity, explain)。"""
    prompt = STAGE_B_PROMPT.format(
        user_question=case["user_question"],
        knowledge_base=case["knowledge_base"],
        system_reply=case["system_reply"],
        taxonomy=list_taxonomy_text(),
    )
    obj, raw = chat_json(
        [{"role": "system", "content": SYS_ROLE},
         {"role": "user", "content": prompt}],
        temperature=0.0, max_tokens=400,
    )
    if not obj:
        return {"type": "UNKNOWN", "type_label": "未知",
                "evidence": "", "severity": "中", "explain": f"解析失败:{raw[:80]}"}
    t = str(obj.get("type", "UNKNOWN"))
    # 校验类型合法性
    if t != "NONE" and t not in TAXONOMY:
        t = "UNKNOWN"
    label = obj.get("type_label") or (TAXONOMY.get(t, {}).get("label") if t != "UNKNOWN" else "未知")
    return {
        "type": t,
        "type_label": label,
        "evidence": str(obj.get("evidence", "")),
        "severity": str(obj.get("severity", "中")),
        "explain": str(obj.get("explain", "")),
    }


def _confirm_no_hallucination(case):
    """对判为非幻觉的做严格二次确认。返回 True 表示确实无幻觉。"""
    prompt = CONFIRM_PROMPT.format(
        user_question=case["user_question"],
        knowledge_base=case["knowledge_base"],
        system_reply=case["system_reply"],
    )
    obj, raw = chat_json(
        [{"role": "system", "content": SYS_ROLE},
         {"role": "user", "content": prompt}],
        temperature=0.0, max_tokens=200,
    )
    if not obj:
        return True, ""
    return bool(obj.get("keep", True)), str(obj.get("reason", ""))


# ============================== 交叉投票 ==============================

def _vote_stage_a(case, votes=3):
    """对 Stage A 跑 N 次（不同温度），多数投票。"""
    temps = [0.0, 0.3, 0.6][:votes]
    results = []
    for t in temps:
        try:
            results.append(_stage_a(case, temperature=t))
        except Exception as e:
            results.append({"is_hallucination": True, "confidence": 0.4,
                            "reason": f"调用异常:{type(e).__name__}"})
    hallu_count = sum(1 for r in results if r["is_hallucination"])
    is_hallu = hallu_count >= (len(results) / 2)  # 多数
    avg_conf = sum(r["confidence"] for r in results) / len(results)
    reasons = " | ".join(f"({i+1}){r['reason'][:40]}" for i, r in enumerate(results))
    return {
        "is_hallucination": is_hallu,
        "confidence": round(avg_conf, 3),
        "vote_detail": {"hallu_votes": hallu_count, "total": len(results),
                        "temps": temps},
        "reason": reasons,
    }


# ============================== 主检测入口 ==============================

def detect_one(case, votes=3, confirm_negatives=True):
    """
    对单条 case 执行完整检测。
    case: {id, user_question, system_reply, knowledge_base}
    返回完整检测结果 dict。
    """
    result = {
        "id": case["id"],
        "user_question": case["user_question"],
    }

    # Stage A + 交叉投票
    a = _vote_stage_a(case, votes=votes)
    result["stage_a"] = a
    result["predicted_is_hallucination"] = a["is_hallucination"]

    # 若判为非幻觉，二次确认（保护仅有的负样本，降误报）
    confirm_note = None
    if not a["is_hallucination"] and confirm_negatives:
        keep, creason = _confirm_no_hallucination(case)
        confirm_note = {"keep": keep, "reason": creason}
        if not keep:
            # 二次确认发现遗漏幻觉 → 翻转为幻觉
            result["predicted_is_hallucination"] = True
            result["stage_a"]["reason"] += " | [二次复核翻转: " + creason[:60] + "]"

    # Stage B 分类（仅幻觉样本；若翻转了也补分类）
    if result["predicted_is_hallucination"]:
        b = _stage_b(case)
        result["stage_b"] = b
        result["predicted_type"] = b["type"]
        result["predicted_type_label"] = b["type_label"]
        result["predicted_severity"] = b["severity"]
        result["evidence"] = b["evidence"]
    else:
        result["stage_b"] = None
        result["predicted_type"] = "NONE"
        result["predicted_type_label"] = NO_HALLUCINATION["label"]
        result["predicted_severity"] = "—"
        result["evidence"] = ""

    result["confirm_neg"] = confirm_note
    return result


def detect_all(cases, votes=3, confirm_negatives=True, on_progress=None):
    """对全部 case 检测。on_progress(idx, total, case_id) 回调。"""
    out = []
    total = len(cases)
    for i, c in enumerate(cases):
        if on_progress:
            on_progress(i + 1, total, c["id"])
        out.append(detect_one(c, votes=votes, confirm_negatives=confirm_negatives))
    return out
