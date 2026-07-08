# -*- coding: utf-8 -*-
"""小规模冒烟测试：只跑 3 条验证 pipeline 正确性。"""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
from detector import detect_one

with open(os.path.join("data", "replies.json"), encoding="utf-8") as f:
    cases = json.load(f)

# 选 3 条代表性 case：1条政策编造(真幻觉)、1条无幻觉(h12)、1条信息遗漏(边界h20)
picks = {"h01", "h12", "h20"}
selected = [c for c in cases if c["id"] in picks]

for c in selected:
    t0 = time.time()
    print(f"\n===== {c['id']} =====")
    print("Q:", c["user_question"])
    r = detect_one(c, votes=3)
    print("-> 预测幻觉:", r["predicted_is_hallucination"],
          "| 类型:", r["predicted_type_label"],
          "| 严重度:", r["predicted_severity"])
    print("   投票:", r["stage_a"]["vote_detail"], "| 置信:", r["stage_a"]["confidence"])
    if r.get("stage_b"):
        print("   证据:", r["stage_b"]["evidence"][:100])
    print("   耗时: %.1fs" % (time.time() - t0))
