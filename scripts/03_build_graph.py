# -*- coding: utf-8 -*-
"""
作业3 第2步（下）：在 TuGraph 中建模并批量导入医疗图谱
流程：
  1. 登录 medical_kg 子图；
  2. 写入/确认 Schema（5 类顶点 + 6 类边）；
  3. 可选清空旧数据（DROP_OLD=True）；
  4. 批量导入顶点(/node)；
  5. 按疾病分组，用 Cypher 按名称 MERGE 边（避免名称->数值 vid 的二次映射）；
  6. 回写导入统计 data/import_report.txt。
运行：D:\\anaconda\\python.exe 03_build_graph.py
"""
import csv
import json
import os
import httpx

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")

HOST = "http://127.0.0.1:7070"
USER = "admin"
PASSWORD = "73@TuGraph"
GRAPH = "medical_kg"

SAMPLE_RATIO = 1.0          # 导入规模比例（1.0=全量；调试可设 0.1）
DROP_OLD = True             # 导入前清空旧点边（保留 Schema）
VERTEX_BATCH = 2000
EDGE_GROUP = 1              # 每条 Cypher 处理的疾病数（1=按疾病逐条，最稳）

SCHEMA = {
    "schema": [
        {"label": "Disease", "type": "VERTEX", "primary": "name",
         "properties": [
             {"name": "name", "type": "STRING", "optional": False, "unique": True},
             {"name": "desc", "type": "STRING", "optional": True},
             {"name": "cause", "type": "STRING", "optional": True},
             {"name": "prevent", "type": "STRING", "optional": True},
             {"name": "cure_lasttime", "type": "STRING", "optional": True},
             {"name": "cured_prob", "type": "STRING", "optional": True},
             {"name": "easy_get", "type": "STRING", "optional": True},
             {"name": "get_way", "type": "STRING", "optional": True},
             {"name": "cost_money", "type": "STRING", "optional": True},
             {"name": "yibao_status", "type": "STRING", "optional": True},
         ]},
        {"label": "Symptom", "type": "VERTEX", "primary": "name",
         "properties": [{"name": "name", "type": "STRING", "optional": False, "unique": True}]},
        {"label": "Drug", "type": "VERTEX", "primary": "name",
         "properties": [{"name": "name", "type": "STRING", "optional": False, "unique": True}]},
        {"label": "Check", "type": "VERTEX", "primary": "name",
         "properties": [{"name": "name", "type": "STRING", "optional": False, "unique": True}]},
        {"label": "Department", "type": "VERTEX", "primary": "name",
         "properties": [{"name": "name", "type": "STRING", "optional": False, "unique": True}]},
        {"label": "has_symptom", "type": "EDGE", "constraints": [["Disease", "Symptom"]], "properties": []},
        {"label": "common_drug", "type": "EDGE", "constraints": [["Disease", "Drug"]], "properties": []},
        {"label": "recommand_drug", "type": "EDGE", "constraints": [["Disease", "Drug"]], "properties": []},
        {"label": "need_check", "type": "EDGE", "constraints": [["Disease", "Check"]], "properties": []},
        {"label": "belongs_to", "type": "EDGE", "constraints": [["Disease", "Department"]], "properties": []},
        {"label": "acompany_with", "type": "EDGE", "constraints": [["Disease", "Symptom"]], "properties": []},
    ]
}

VERTEX_FILES = [
    ("diseases.csv", "Disease",
     ["name", "desc", "cause", "prevent", "cure_lasttime", "cured_prob",
      "easy_get", "get_way", "cost_money", "yibao_status"]),
    ("symptoms.csv", "Symptom", ["name"]),
    ("drugs.csv", "Drug", ["name"]),
    ("checks.csv", "Check", ["name"]),
    ("departments.csv", "Department", ["name"]),
]

# 关系名 -> 尾标签
REL_TAIL = {"has_symptom": "Symptom", "common_drug": "Drug", "recommand_drug": "Drug",
            "need_check": "Check", "belongs_to": "Department", "acompany_with": "Symptom"}


def cypher_str(v):
    """转义为 Cypher 单引号字符串字面量。"""
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


def load_csv(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    client = httpx.Client(base_url=HOST, timeout=120)
    tok = client.post("/login", json={"user": USER, "password": PASSWORD}).json()["jwt"]
    headers = {"Authorization": "Bearer " + tok}

    def cypher(script):
        r = client.post("/cypher", headers=headers,
                        json={"graph": GRAPH, "script": script})
        r.raise_for_status()
        return r.json()

    # 1) Schema
    print("[1] 写入 Schema ...")
    r = client.post(f"/db/{GRAPH}/schema/text", headers=headers,
                    json={"description": json.dumps(SCHEMA, ensure_ascii=False)})
    r.raise_for_status()
    print("    schema/text ->", r.status_code)

    # 2) 可选清空
    if DROP_OLD:
        print("[2] 清空旧点边 ...")
        cypher("CALL db.dropAllVertex()")

    # 3) 批量导入顶点
    print("[3] 导入顶点 ...")
    v_count = {}
    total_v = 0
    for fname, label, cols in VERTEX_FILES:
        rows = load_csv(os.path.join(DATA, fname))
        if SAMPLE_RATIO < 1.0:
            rows = rows[:max(1, int(len(rows) * SAMPLE_RATIO))]
        values = [[(row.get(c) or "") for c in cols] for row in rows]
        for i in range(0, len(values), VERTEX_BATCH):
            batch = values[i:i + VERTEX_BATCH]
            rr = client.post(f"/db/{GRAPH}/node", headers=headers,
                             json={"label": label, "fields": cols, "values": batch})
            rr.raise_for_status()
        v_count[label] = len(rows)
        total_v += len(rows)
        print(f"    {label}: {len(rows)}")

    # 4) 按疾病分组导入边（Cypher MERGE，按名称匹配）
    print("[4] 导入边（按疾病分组 MERGE）...")
    rel_rows = load_csv(os.path.join(DATA, "relations.csv"))
    # 与顶点抽样保持同一批疾病，避免未抽样疾病的边匹配不到
    disease_names = {v["name"] for v in (load_csv(os.path.join(DATA, "diseases.csv")))}
    if SAMPLE_RATIO < 1.0:
        keep = set(list(disease_names)[:max(1, int(len(disease_names) * SAMPLE_RATIO))])
    else:
        keep = disease_names
    rel_rows = [r for r in rel_rows if r["head"] in keep]

    # group[rel][head] = [tail,...]
    groups = {rel: {} for rel in REL_TAIL}
    for row in rel_rows:
        groups[row["relation"]].setdefault(row["head"], []).append(row["tail"])

    e_count = {}
    total_e = 0
    edge_fail = 0
    for rel, tails_by_head in groups.items():
        tail_label = REL_TAIL[rel]
        n = 0
        heads = list(tails_by_head.items())
        for i in range(0, len(heads), EDGE_GROUP):
            chunk = heads[i:i + EDGE_GROUP]
            parts = []
            for head, tails in chunk:
                tail_list = ", ".join(cypher_str(t) for t in dict.fromkeys(tails))
                parts.append(
                    f"MATCH (d:Disease), (t:{tail_label}) WHERE d.name={cypher_str(head)} "
                    f"AND t.name IN [{tail_list}] MERGE (d)-[:{rel}]->(t)"
                )
            script = " ".join(parts)
            try:
                cypher(script)
                n += sum(len(set(v)) for _, v in chunk)
            except Exception as e:
                edge_fail += len(chunk)
                print("    边失败:", rel, str(e)[:120])
        e_count[rel] = n
        total_e += n
        print(f"    {rel}: {n}")

    report = {
        "graph": GRAPH, "sample_ratio": SAMPLE_RATIO,
        "vertex_total": total_v, "vertex_by_label": v_count,
        "edge_total": total_e, "edge_by_label": e_count, "edge_fail_groups": edge_fail,
    }
    with open(os.path.join(DATA, "import_report.txt"), "w", encoding="utf-8") as f:
        f.write("TuGraph 图谱导入统计\n" + "=" * 30 + "\n")
        for k, v in report.items():
            f.write(f"{k}: {v}\n")
    print("\n导入完成：", json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
