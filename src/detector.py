# -*- coding: utf-8 -*-
"""
幻觉检测流水线（多模式 + 并发优化）
==================================
三种模式（详见 AGENT.md §12）：
  rule   : 纯规则引擎（秒级，零 API 费用）
  llm    : 纯 LLM（多轮投票+分类+确认，精度最高）
  hybrid : 规则先判，命中即采纳；不确定的走 LLM（默认，推荐）

并发优化（详见 AGENT.md §11）：
  - case 间并发（ThreadPoolExecutor，并发度=8）
  - 单条内 Stage A 投票并发（3 次投票并作 1 次）
"""
import sys
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from llm_client import chat_json, chat_json_batch
from taxonomy import list_taxonomy_text, TAXONOMY, NO_HALLUCINATION
from rule_engine import detect_by_rules


# ============================== Prompt 模板（不变） ==============================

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


# ============================== LLM 调用单元 ==============================

def _mk_stage_a_msg(case):
    prompt = STAGE_A_PROMPT.format(
        user_question=case["user_question"],
        knowledge_base=case["knowledge_base"],
        system_reply=case["system_reply"],
    )
    return [{"role": "system", "content": SYS_ROLE},
            {"role": "user", "content": prompt}]


def _mk_stage_b_msg(case):
    prompt = STAGE_B_PROMPT.format(
        user_question=case["user_question"],
        knowledge_base=case["knowledge_base"],
        system_reply=case["system_reply"],
        taxonomy=list_taxonomy_text(),
    )
    return [{"role": "system", "content": SYS_ROLE},
            {"role": "user", "content": prompt}]


def _parse_stage_a(obj, raw):
    if not obj or "is_hallucination" not in obj:
        return {"is_hallucination": True, "confidence": 0.5,
                "reason": f"解析失败:{raw[:80]}"}
    return {"is_hallucination": bool(obj.get("is_hallucination")),
            "confidence": float(obj.get("confidence", 0.5)),
            "reason": str(obj.get("reason", ""))}


def _parse_stage_b(obj, raw):
    if not obj:
        return {"type": "UNKNOWN", "type_label": "未知", "evidence": "",
                "severity": "中", "explain": f"解析失败:{raw[:80]}"}
    t = str(obj.get("type", "UNKNOWN"))
    if t != "NONE" and t not in TAXONOMY:
        t = "UNKNOWN"
    label = obj.get("type_label") or (TAXONOMY.get(t, {}).get("label") if t != "UNKNOWN" else "未知")
    return {"type": t, "type_label": label,
            "evidence": str(obj.get("evidence", "")),
            "severity": str(obj.get("severity", "中")),
            "explain": str(obj.get("explain", ""))}


# ============================== 单条检测（并发投票版） ==============================

def _llm_detect_one(case, votes=3, confirm_negatives=True):
    """
    LLM 模式单条检测（优化版：投票并发）。
    投票 3 次 → 并发；分类/确认按需串行。
    """
    # Stage A 投票并发
    temps = [0.0, 0.3, 0.6][:votes]
    a_tasks = [{"key": f"{case['id']}#a{i}", "messages": _mk_stage_a_msg(case),
                "temperature": t, "max_tokens": 300} for i, t in enumerate(temps)]
    a_results = chat_json_batch(a_tasks, max_workers=len(a_tasks))

    results = []
    for i in range(len(temps)):
        res = a_results.get(f"{case['id']}#a{i}", {})
        results.append(_parse_stage_a(res.get("obj"), res.get("raw", "")))

    hallu_count = sum(1 for r in results if r["is_hallucination"])
    is_hallu = hallu_count >= (len(results) / 2)
    avg_conf = sum(r["confidence"] for r in results) / len(results) if results else 0.5
    reasons = " | ".join(f"({i+1}){r['reason'][:40]}" for i, r in enumerate(results))
    a = {"is_hallucination": is_hallu, "confidence": round(avg_conf, 3),
         "vote_detail": {"hallu_votes": hallu_count, "total": len(results), "temps": temps},
         "reason": reasons}

    predicted_h = is_hallu
    confirm_note = None
    # 非幻觉二次确认
    if not predicted_h and confirm_negatives:
        obj, raw = chat_json(
            [{"role": "system", "content": SYS_ROLE},
             {"role": "user", "content": CONFIRM_PROMPT.format(**_ctx(case))}],
            temperature=0.0, max_tokens=200)
        keep = bool(obj.get("keep", True)) if obj else True
        creason = str(obj.get("reason", "")) if obj else ""
        confirm_note = {"keep": keep, "reason": creason}
        if not keep:
            predicted_h = True
            a["reason"] += " | [二次复核翻转: " + creason[:60] + "]"

    result = {
        "id": case["id"], "user_question": case["user_question"],
        "stage_a": a, "predicted_is_hallucination": predicted_h,
        "source": "llm",
    }
    if predicted_h:
        obj, raw = chat_json(
            [{"role": "system", "content": SYS_ROLE},
             {"role": "user", "content": STAGE_B_PROMPT.format(
                 taxonomy=list_taxonomy_text(), **_ctx(case))}],
            temperature=0.0, max_tokens=400)
        b = _parse_stage_b(obj, raw)
        result.update({"stage_b": b, "predicted_type": b["type"],
                       "predicted_type_label": b["type_label"],
                       "predicted_severity": b["severity"], "evidence": b["evidence"]})
    else:
        result.update({"stage_b": None, "predicted_type": "NONE",
                       "predicted_type_label": NO_HALLUCINATION["label"],
                       "predicted_severity": "—", "evidence": ""})
    result["confirm_neg"] = confirm_note
    return result


def _ctx(case):
    return {"user_question": case["user_question"],
            "knowledge_base": case["knowledge_base"],
            "system_reply": case["system_reply"]}


# ============================== hybrid 模式单条 ==============================

def _hybrid_detect_one(case, votes=3):
    """规则先判，命中即采纳；未命中走 LLM。"""
    rule_res = detect_by_rules(case)
    if rule_res:
        # 规则命中：直接采纳（高置信）
        return {
            "id": case["id"], "user_question": case["user_question"],
            "predicted_is_hallucination": True,
            "predicted_type": rule_res["predicted_type"],
            "predicted_type_label": rule_res["predicted_type_label"],
            "predicted_severity": rule_res["predicted_severity"],
            "evidence": rule_res["evidence"],
            "stage_a": {"is_hallucination": True, "confidence": rule_res["confidence"],
                        "vote_detail": None, "reason": f"规则命中: {rule_res['rule']}"},
            "stage_b": None, "confirm_neg": None,
            "source": "rule",
            "rule": rule_res["rule"],
        }
    # 规则未命中 → 交给 LLM
    r = _llm_detect_one(case, votes=votes)
    r["source"] = "hybrid_llm"
    return r


# ============================== 总调度（case 间并发） ==============================

def detect_all(cases, mode="hybrid", votes=3, max_workers=8, on_progress=None):
    """
    对全部 case 并发检测。
    mode: 'rule' | 'llm' | 'hybrid'
    """
    total = len(cases)

    def _work(c):
        if mode == "rule":
            res = detect_by_rules(c)
            if res:
                return {**res, "id": c["id"], "user_question": c["user_question"],
                        "predicted_is_hallucination": True, "stage_a": None,
                        "stage_b": None, "confirm_neg": None, "source": "rule"}
            # 规则未命中 → 视为"规则无法判定"，标记为非幻觉(保守)或未知
            return {"id": c["id"], "user_question": c["user_question"],
                    "predicted_is_hallucination": False,
                    "predicted_type": "NONE", "predicted_type_label": "规则未命中(疑似无幻觉)",
                    "predicted_severity": "—", "evidence": "",
                    "stage_a": None, "stage_b": None, "confirm_neg": None,
                    "source": "rule", "rule": None}
        elif mode == "llm":
            r = _llm_detect_one(c, votes=votes)
            return r
        else:  # hybrid
            return _hybrid_detect_one(c, votes=votes)

    results = []
    # rule 模式无需并发（秒级）；llm/hybrid 用并发
    if mode == "rule":
        for i, c in enumerate(cases):
            r = _work(c)
            results.append(r)
            if on_progress:
                on_progress(i + 1, total, c["id"])
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as ex:
            fut_to_case = {ex.submit(_work, c): (i, c) for i, c in enumerate(cases)}
            done = 0
            for fut in as_completed(fut_to_case):
                i, c = fut_to_case[fut]
                try:
                    results.append((i, fut.result()))
                except Exception as e:
                    results.append((i, {"id": c["id"], "user_question": c["user_question"],
                                        "predicted_is_hallucination": None,
                                        "predicted_type": "ERROR",
                                        "predicted_type_label": "检测出错",
                                        "predicted_severity": "—", "evidence": str(e),
                                        "stage_a": None, "stage_b": None, "confirm_neg": None,
                                        "source": mode, "error": str(e)}))
                done += 1
                if on_progress:
                    on_progress(done, total, c["id"])
        # 按原顺序排回
        results.sort(key=lambda x: x[0])
        results = [r for _, r in results]
    return results
