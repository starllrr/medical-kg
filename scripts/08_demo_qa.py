# -*- coding: utf-8 -*-
"""作业3 演示：批量跑几条问答，打印 问题->实体->Cypher->答案，留存为演示输出。"""
import os, json
from text2cypher import Text2Cypher

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
bot = Text2Cypher(CFG)

QS = [
    "高血压有哪些症状？",
    "糖尿病常用什么药？",
    "胃炎属于哪个科室？",
    "胸痛可能是哪些疾病引起的？",
    "感冒需要做哪些检查？",
]
for q in QS:
    r = bot.run(q)
    print("=" * 60)
    print("问题：", q)
    print("识别实体：", json.dumps(r["entities"], ensure_ascii=False))
    print("生成Cypher：", r["cypher"], f"[{r['source']}]")
    print("答案：", r["answer"])
