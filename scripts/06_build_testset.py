# -*- coding: utf-8 -*-
"""
作业3 第4步：构建 Text2Cypher 测试集
从图谱按关系类型抽样真实实体，生成 {question, gold_cypher, relation, head, tail_type}，
输出 data/testset.csv；覆盖 6 类关系 + 反向（症状->疾病）问法。
运行：D:\\anaconda\\python.exe 06_build_testset.py
"""
import csv
import os
import random
from TuGraphClient import TuGraphClient

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
GRAPH = "medical_kg"
random.seed(42)

# 每类关系抽样条数
PER_REL = 12

# 关系 -> (尾标签, 问题模板, 期望 Cypher 模板)
REL_TPL = {
    "has_symptom": ("Symptom", "{d}有哪些症状？",
                    "MATCH (d:Disease)-[:has_symptom]->(x:Symptom) WHERE d.name='{d}' RETURN x.name"),
    "common_drug": ("Drug", "{d}常用什么药？",
                    "MATCH (d:Disease)-[:common_drug]->(x:Drug) WHERE d.name='{d}' RETURN x.name"),
    "recommand_drug": ("Drug", "{d}推荐吃什么药？",
                       "MATCH (d:Disease)-[:recommand_drug]->(x:Drug) WHERE d.name='{d}' RETURN x.name"),
    "need_check": ("Check", "{d}需要做哪些检查？",
                   "MATCH (d:Disease)-[:need_check]->(x:Check) WHERE d.name='{d}' RETURN x.name"),
    "belongs_to": ("Department", "{d}属于哪个科室？",
                   "MATCH (d:Disease)-[:belongs_to]->(x:Department) WHERE d.name='{d}' RETURN x.name"),
    "acompany_with": ("Symptom", "{d}容易和哪些症状并发？",
                      "MATCH (d:Disease)-[:acompany_with]->(x:Symptom) WHERE d.name='{d}' RETURN x.name"),
}


def split_tails(v):
    """TuGraph collect() 可能返回字符串化列表 '[a,b,c]'，统一拆成元素列表。"""
    if isinstance(v, list):
        return [str(x) for x in v if x]
    s = str(v).strip()
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1]
    return [x.strip() for x in s.split(",") if x.strip()]


def main():
    c = TuGraphClient("127.0.0.1:7070", "admin", "73@TuGraph", graph=GRAPH)
    rows = []

    for rel, (tail, tpl_q, tpl_c) in REL_TPL.items():
        res = c.call_cypher(
            f"MATCH (d:Disease)-[:{rel}]->(x:{tail}) RETURN d.name, collect(x.name) LIMIT 200")
        pairs = [(r[0], r[1]) for r in res.get("result", [])]
        random.shuffle(pairs)
        picked = pairs[:PER_REL]
        for d, tails in picked:
            tails = split_tails(tails)
            rows.append({
                "question": tpl_q.format(d=d),
                "gold_cypher": tpl_c.format(d=d),
                "relation": rel,
                "head": d,
                "tail_type": tail,
                "gold_tails": "；".join(tails[:5]),
            })

    # 反向问法：症状 -> 疾病（has_symptom 反向）
    res = c.call_cypher("MATCH (s:Symptom)<-[:has_symptom]-(d:Disease) "
                        "RETURN s.name, collect(DISTINCT d.name) LIMIT 200")
    rev = [(r[0], r[1]) for r in res.get("result", [])]
    random.shuffle(rev)
    for s, dis in rev[:PER_REL]:
        dis = split_tails(dis)
        rows.append({
            "question": f"“{s}”可能是哪些疾病引起的？",
            "gold_cypher": f"MATCH (s:Symptom)<-[:has_symptom]-(d:Disease) "
                           f"WHERE s.name='{s}' RETURN DISTINCT d.name",
            "relation": "has_symptom_reverse",
            "head": s,
            "tail_type": "Disease",
            "gold_tails": "；".join(dis[:5]),
        })

    out = os.path.join(DATA, "testset.csv")
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["question", "gold_cypher", "relation",
                                          "head", "tail_type", "gold_tails"])
        w.writeheader()
        w.writerows(rows)

    from collections import Counter
    print("测试集条数:", len(rows))
    print("按关系分布:", dict(Counter(r["relation"] for r in rows)))
    print("已写入:", out)


if __name__ == "__main__":
    main()
