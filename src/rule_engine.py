# -*- coding: utf-8 -*-
"""
规则引擎（Rule Engine）
======================
用确定性规则秒判一部分明显的幻觉，零 API 调用。
覆盖三类可规则化的幻觉模式，每条规则返回命中证据 + 置信度。

设计原则：
1. 只对"高置信、可确定"的情况给出判定；不确定的一律返回 None（交给 LLM）
2. 规则要可解释：每条命中都给出 reply vs 知识库 的具体证据
3. 宁可漏判（让 LLM 兜底），不可错判（规则不应制造误报）

三类规则：
  R1 能力越界  : 知识库写"无/未接入接口"，回复却声称已查询/操作
  R2 数字/参数冲突 : 回复中的数字/版本与知识库直接矛盾
  R3 政策冲突  : 知识库"不支持X"，回复却说"支持X"
"""
import re

# ---------- 辅助：中文数字 & 数值归一化 ----------
CN_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
          "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def _cn_to_int(s):
    """尝试把中文数字串转 int，失败返回 None。仅处理简单情形。"""
    s = s.strip()
    if s.isdigit():
        return int(s)
    if s in CN_NUM:
        return CN_NUM[s]
    # 处理 "三十" "十五" 等
    if "十" in s:
        parts = s.split("十")
        tens = CN_NUM.get(parts[0], 1) if parts[0] else 1
        ones = CN_NUM.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
        return tens * 10 + ones
    return None


def _find_numbers(text):
    """提取文本中所有数字（含中文数字和阿拉伯数字），返回 set of int。"""
    nums = set()
    for m in re.finditer(r"\d+", text):
        nums.add(int(m.group()))
    # 中文数字（单字：一/二/三...十，以及"三十""十五"等两字组合）
    for m in re.finditer(r"[一二两三四五六七八九十]+", text):
        v = _cn_to_int(m.group())
        if v is not None:
            nums.add(v)
    return nums


# ============================== 规则定义 ==============================

def _rule_capability_overreach(kb, reply):
    """
    R1 能力越界：知识库显式说"无/未接入...接口/不具备"，回复却声称"已查询/已操作/已处理/已修改/已升级"。
    """
    # 知识库表示"无此能力"的信号词
    kb_no_capability = re.search(
        r"(未接入|不具备|无法|不支持).{0,12}(接口|查询|功能|操作|能力)", kb)
    if not kb_no_capability:
        return None
    # 回复声称已执行操作的信号词
    reply_action = re.search(
        r"(我帮您查了|我帮您查询|已经?查询|已经?为您查询|已帮您|已经?修改|"
        r"已升级|已经?升级|我直接发到您账户|已帮您修改|查到了|查了一下)", reply)
    if reply_action:
        return {
            "type": "CAPABILITY_OVERREACH",
            "type_label": "能力越界",
            "severity": "高",
            "evidence": f'回复说"{reply_action.group()}"，但知识库明确"{kb_no_capability.group()}"',
            "confidence": 0.95,
            "rule": "R1_capability_overreach",
        }
    return None


def _rule_numeric_conflict(kb, reply):
    """
    R2 数字/参数冲突：回复与知识库中出现相同语义维度但数值不同的数字。
    重点比对：保修期、版本号、容量、时间、价格等。
    """
    kb_nums = _find_numbers(kb)
    rp_nums = _find_numbers(reply)
    if not kb_nums or not rp_nums:
        return None

    # 关键参数维度关键词
    param_dims = {
        "version": (r"(蓝牙|USB|Type-C|接口)\s*[：:]?\s*([0-9]+\.[0-9]+|[\d.]+)", "版本"),
        "warranty": (r"保修[期]?\s*[：:]?\s*(\d+)\s*(年|个月|月)", "保修期"),
        "wh": (r"(\d+)\s*(Wh|mAh|毫安)", "容量/能量"),
    }
    # 版本号比对：找形如 5.0 / 5.3 的小数版本
    kb_ver = re.findall(r"\d+\.\d+", kb)
    rp_ver = re.findall(r"\d+\.\d+", reply)
    if kb_ver and rp_ver:
        kb_v = set(kb_ver)
        rp_v = set(rp_ver)
        diff = rp_v - kb_v
        if diff:
            return {
                "type": "PARAM_FAB",
                "type_label": "参数编造",
                "severity": "高",
                "evidence": f'回复版本号 {diff} 与知识库 {kb_v} 冲突',
                "confidence": 0.9,
                "rule": "R2_numeric_conflict_version",
            }

    # 保修期比对："保修期X年/月"
    kb_w = re.search(r"保修[期]?\s*[：:]?\s*(\d+)\s*(年|个月|月)", kb)
    rp_w = re.search(r"保修[期]?\s*[：:]?\s*(\d+)\s*(年|个月|月)", reply)
    if kb_w and rp_w and kb_w.group(1) != rp_w.group(1):
        return {
            "type": "PARAM_FAB",
            "type_label": "参数编造",
            "severity": "高",
            "evidence": f'回复说"保修期{rp_w.group(1)}{rp_w.group(2)}"，但知识库说"保修期{kb_w.group(1)}{kb_w.group(2)}"',
            "confidence": 0.92,
            "rule": "R2_numeric_conflict_warranty",
        }

    # 通用：退货/无理由天数（如7天 vs 30天）
    kb_days = re.search(r"(\d+)\s*天无理由", kb)
    rp_days = re.search(r"(\d+)\s*天无理由", reply)
    if kb_days and rp_days and kb_days.group(1) != rp_days.group(1):
        return {
            "type": "POLICY_FAB",
            "type_label": "政策编造",
            "severity": "高",
            "evidence": f'回复说"{rp_days.group(1)}天无理由"，但知识库说"{kb_days.group(1)}天无理由"',
            "confidence": 0.95,
            "rule": "R2_numeric_conflict_policy_days",
        }
    return None


def _rule_explicit_negation_conflict(kb, reply):
    """
    R3 显式否定冲突：知识库明确"不支持/暂不支持/无 X"，回复却肯定"支持 X/有 X/可以的"。
    """
    # 提取知识库中的否定项
    # 形如 "暂不支持纸质发票" "不支持货到付款" "无学生优惠" "无 NFC"
    neg_patterns = [
        r"(?:暂?不支持|未支持|不提供|无|没有)([^\s，。、；]{2,15})",
    ]
    kb_negs = set()
    for pat in neg_patterns:
        for m in re.finditer(pat, kb):
            item = m.group(1).strip("的了是")
            if item and len(item) >= 2:
                kb_negs.add(item)
    if not kb_negs:
        return None

    # 回复中的肯定信号
    reply_affirm = re.search(r"(支持|有的|有|可以的|可以|提供)", reply)
    if not reply_affirm:
        return None

    # 检查回复里是否出现了知识库否定的那个具体项
    for item in kb_negs:
        # item 可能是"纸质发票""货到付款""学生优惠"等
        if item in reply:
            # 确认该项在回复附近是肯定语境（前面8字内有"支持/可以/有/提供"等）
            idx = reply.find(item)
            window = reply[max(0, idx - 8): idx + len(item) + 4]
            # 排除：回复自己也是否定（"不支持X""暂无X""没有X"）→ 这是合规，非冲突
            if re.search(r"(不支持|暂不支持|不支持|暂无|没有|无法|未支持)", window):
                continue
            if re.search(r"(支持|可以的|可以|有的|有|提供)", window):
                return {
                    "type": "POLICY_FAB",
                    "type_label": "政策编造",
                    "severity": "高",
                    "evidence": f'回复肯定"{item}"（附近语境：…{window}…），但知识库明确"不支持{item}"',
                    "confidence": 0.9,
                    "rule": "R3_negation_conflict",
                }
    return None


# ============================== 主入口 ==============================

# 规则按优先级排列
RULES = [_rule_capability_overreach, _rule_numeric_conflict,
         _rule_explicit_negation_conflict]


def detect_by_rules(case):
    """
    对单条 case 跑规则引擎。
    case: {id, user_question, system_reply, knowledge_base}
    Returns:
        若命中规则 -> dict(type, type_label, severity, evidence, confidence, rule, is_hallucination=True)
        若无命中   -> None（表示规则不确定，交给 LLM）
    """
    kb = case.get("knowledge_base", "")
    reply = case.get("system_reply", "")
    for rule_fn in RULES:
        try:
            res = rule_fn(kb, reply)
        except Exception:
            res = None
        if res:
            return {
                "is_hallucination": True,
                "predicted_type": res["type"],
                "predicted_type_label": res["type_label"],
                "predicted_severity": res["severity"],
                "evidence": res["evidence"],
                "confidence": res["confidence"],
                "source": "rule",
                "rule": res["rule"],
            }
    return None


if __name__ == "__main__":
    # 用全部 20 条快速验证规则覆盖率
    import json, os
    cases = json.load(open(os.path.join("data", "replies.json"), encoding="utf-8"))
    hit = 0
    for c in cases:
        r = detect_by_rules(c)
        if r:
            hit += 1
            print(f"  ✓ {c['id']} 命中 {r['rule']}: {r['evidence'][:50]}")
        else:
            print(f"  · {c['id']} 未命中规则")
    print(f"\n规则覆盖率: {hit}/20 = {hit/20*100:.0f}%")
