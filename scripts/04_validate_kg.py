# -*- coding: utf-8 -*-
"""
作业3 第2步（验证 + 质量评估）：
  A. 标准 Cypher 验证：各类实体/关系计数、抽样多跳查询；
  B. 图谱质量评估：孤立节点、重复实体、空属性、度数分布、关系覆盖度、匹配率；
  C. 结果写入 data/kg_quality_report.txt 并打印。
运行：D:\\anaconda\\python.exe 04_validate_kg.py
"""
import json
import os
from collections import Counter
from TuGraphClient import TuGraphClient

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
GRAPH = "medical_kg"

client = TuGraphClient("127.0.0.1:7070", "admin", "73@TuGraph", graph=GRAPH)


def cypher(q):
    r = client.call_cypher(q)
    return r.get("result", [])


def count(q):
    res = cypher(q)
    return res[0][0] if res else 0


def main():
    report = {}

    # A. 实体与关系计数
    labels = ["Disease", "Symptom", "Drug", "Check", "Department"]
    rels = ["has_symptom", "common_drug", "recommand_drug", "need_check",
            "belongs_to", "acompany_with"]
    v_count = {l: count(f"MATCH (n:{l}) RETURN count(n)") for l in labels}
    e_count = {r: count(f"MATCH ()-[e:{r}]->() RETURN count(e)") for r in rels}
    report["vertex_by_label"] = v_count
    report["edge_by_label"] = e_count
    report["vertex_total"] = sum(v_count.values())
    report["edge_total"] = sum(e_count.values())

    # B. 质量评估
    # 1) 孤立节点（TuGraph 不支持 NOT 关系模式，改为：全部节点 - 有边节点，Python 侧求差集）
    def all_node_ids():
        res = cypher("MATCH (n) RETURN id(n)")
        return {row[0] for row in res}

    def linked_node_ids():
        res = cypher("MATCH (a)-[r]->(b) RETURN id(a), id(b)")
        ids = set()
        for a, b in res:
            ids.add(a); ids.add(b)
        return ids

    all_ids = all_node_ids()
    linked_ids = linked_node_ids()
    isolated = len(all_ids - linked_ids)
    report["isolated_vertices"] = isolated
    report["isolated_ratio"] = round(isolated / report["vertex_total"], 4)

    # 2) 重复名称（同名同标签出现多次，应≈0）
    dup = count("MATCH (n) WITH n.name AS nm, labels(n) AS lb "
                "WITH nm, lb, count(*) AS c WHERE c>1 RETURN count(*)")
    report["duplicate_name_groups"] = dup

    # 3) 疾病空简介/空预防等关键属性
    empty_desc = count("MATCH (d:Disease) WHERE d.name='' OR d.desc IS NULL OR d.desc='' RETURN count(d)")
    report["disease_empty_desc"] = empty_desc

    # 4) 度数分布（疾病平均出边数：先按疾病分组计数，Python 侧求平均）
    deg_rows = cypher("MATCH (d:Disease)-[r]->() RETURN d.name, count(r)")
    degs = [row[1] for row in deg_rows]
    report["disease_avg_out_degree"] = round(sum(degs) / len(degs), 2) if degs else 0

    # 5) 度数最高的疾病（ hubs ）
    top = cypher("MATCH (d:Disease)-[r]->() RETURN d.name, count(r) AS deg "
                 "ORDER BY deg DESC LIMIT 5")
    report["top_hub_diseases"] = [[t[0], t[1]] for t in top]

    # 6) 关系覆盖：有症状关联的疾病占比（按疾病名 Python 侧去重）
    dis_total = v_count["Disease"]
    sym_rows = cypher("MATCH (d:Disease)-[:has_symptom]->() RETURN d.name")
    dis_with_sym = len({row[0] for row in sym_rows})
    report["disease_with_symptom"] = dis_with_sym
    report["disease_with_symptom_ratio"] = round(dis_with_sym / dis_total, 4)

    # 7) 抽样多跳查询：某疾病 -> 症状 / 常用药 / 推荐药 / 检查 / 科室
    sample_q = ("MATCH (d:Disease)-[:has_symptom]->(s:Symptom) "
                "RETURN d.name, collect(DISTINCT s.name) LIMIT 3")
    report["sample_symptom"] = cypher(sample_q)
    sample_drug = ("MATCH (d:Disease)-[:common_drug|recommand_drug]->(drug:Drug) "
                   "RETURN d.name, collect(DISTINCT drug.name) LIMIT 3")
    report["sample_drug"] = cypher(sample_drug)

    # 写报告
    with open(os.path.join(DATA, "kg_quality_report.txt"), "w", encoding="utf-8") as f:
        f.write("医疗图谱质量评估报告（TuGraph / medical_kg）\n" + "=" * 36 + "\n")
        for k, v in report.items():
            f.write(f"{k}: {json.dumps(v, ensure_ascii=False)}\n")

    print("=" * 50)
    for k, v in report.items():
        print(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    print("=" * 50)
    print("报告已写入 data/kg_quality_report.txt")


if __name__ == "__main__":
    main()
