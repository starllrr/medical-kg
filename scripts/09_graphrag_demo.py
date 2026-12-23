# -*- coding: utf-8 -*-
"""
作业4 演示：GraphRAG 检索增强问答批量跑样例问题，结果写入 data/graphrag_demo.txt。
运行：D:\\anaconda\\python.exe scripts\\09_graphrag_demo.py（需环境变量 LLM_API_KEY）
"""
import os
import json
from graphrag_answer import GraphRAG

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))

QUESTIONS = [
    "胃炎有哪些症状？",
    "糖尿病常用什么药？",
    "胃炎属于哪个科室？",
    "胸痛可能是哪些疾病？",
]


def main():
    rag = GraphRAG(CFG)
    lines = ["GraphRAG 检索增强问答演示（DeepSeek Flash + TuGraph medical_kg）", "=" * 50]
    for q in QUESTIONS:
        r = rag.answer(q)
        lines.append(f"\n【问题】{q}")
        lines.append(f"【Cypher】({r['source']}) {r['cypher']}")
        lines.append(f"【答案来源】{r['answer_source']}")
        lines.append(f"【答案】{r['answer']}")
        lines.append(f"【证据三元组 {len(r['evidence'])} 条】")
        for e in r["evidence"][:10]:
            lines.append(f"  - {e['head']} - {e['rel']} - {e['tail']}")
    out = os.path.join(BASE, "data", "graphrag_demo.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("已写入", out)


if __name__ == "__main__":
    main()
