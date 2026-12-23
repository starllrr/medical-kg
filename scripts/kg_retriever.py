# -*- coding: utf-8 -*-
"""
图谱检索模块（作业4 第2/3步）：
  - 实体识别（复用 text2cypher.extract_entities）
  - 单跳关系检索：疾病 -> 症状/药品/检查/科室/并发症状
  - 多跳路径/子图检索：同症状关联疾病、疾病-药品-疾病 等两步邻居
  - 汇总证据三元组 (头实体, 关系, 尾实体) 与可视化节点/边结构，
    供 GraphRAG 上下文组织与前端图谱可视化使用。
"""
import json
from text2cypher import extract_entities

# 关系标签 -> 关系中文名（证据与展示用）
REL_CN = {
    "has_symptom": "症状",
    "common_drug": "常用药",
    "recommand_drug": "推荐药",
    "need_check": "需做检查",
    "belongs_to": "所属科室",
    "acompany_with": "并发伴随",
}

# 单跳关系方向：Disease -> 尾标签
ONE_HOP = [
    ("has_symptom", "Symptom"),
    ("common_drug", "Drug"),
    ("recommand_drug", "Drug"),
    ("need_check", "Check"),
    ("belongs_to", "Department"),
    ("acompany_with", "Symptom"),
]


class KGRetriever:
    def __init__(self, schema):
        self.schema = schema
        self.client = schema.client

    # ---------- 基础查询 ----------
    def _query(self, script):
        try:
            return self.client.call_cypher(script).get("result", [])
        except Exception:
            return []

    @staticmethod
    def _flat_names(rows):
        """把查询结果拍平成去重名称列表。"""
        out, seen = [], set()
        for row in rows:
            for cell in row:
                if isinstance(cell, list):
                    vals = [str(x) for x in cell if x]
                else:
                    vals = [str(cell)] if cell not in (None, "") else []
                for v in vals:
                    if v not in seen:
                        seen.add(v); out.append(v)
        return out

    # ---------- 对外检索 ----------
    def retrieve(self, question, limit=20, hops=2):
        """
        返回结构化检索结果：
        {
          "entities": {标签: [名称]},
          "evidence": [{"head","rel","tail"}],     # 证据三元组（溯源用）
          "relations": {关系名: [尾实体]},          # 按关系分组
          "paths": [{"head","rel","mid","rel2","tail"}],  # 多跳路径
          "subgraph": {"nodes":[{"id","label","group"}], "edges":[{"from","to","rel"}]},
          "context_text": "供大模型组织的图谱上下文文本"
        }
        """
        entities = extract_entities(question, self.schema)
        diseases = entities.get("Disease", [])
        symptoms = entities.get("Symptom", [])
        head = diseases[0] if diseases else (symptoms[0] if symptoms else None)

        evidence, relations, paths, nodes, edges = [], {}, [], [], []
        node_ids = set()

        def add_node(name, group):
            if name and name not in node_ids:
                node_ids.add(name)
                nodes.append({"id": name, "label": name, "group": group})

        def add_edge(a, rel, b):
            if a and b:
                edges.append({"from": a, "to": b, "rel": rel})

        # 1) 以疾病为中心的单跳关系
        if diseases:
            disease = diseases[0]
            add_node(disease, "Disease")
            for rel, tail_label in ONE_HOP:
                rows = self._query(
                    f"MATCH (d:Disease)-[:{rel}]->(x:{tail_label}) "
                    f"WHERE d.name='{disease}' RETURN x.name"
                )
                tails = self._flat_names(rows)[:limit]
                if tails:
                    relations[REL_CN[rel]] = tails
                    for t in tails:
                        add_node(t, tail_label)
                        add_edge(disease, REL_CN[rel], t)
                        evidence.append({"head": disease, "rel": REL_CN[rel], "tail": t})

            # 2) 多跳路径：与该病共享同一症状的其他疾病（两步邻居）
            if hops >= 2:
                rows = self._query(
                    f"MATCH (d:Disease)-[:has_symptom]->(s:Symptom)<-[:has_symptom]-(d2:Disease) "
                    f"WHERE d.name='{disease}' RETURN DISTINCT d2.name LIMIT 8"
                )
                peers = [x for x in self._flat_names(rows) if x != disease][:6]
                for p in peers:
                    add_node(p, "Disease")
                    paths.append({"head": disease, "rel": "共享症状", "mid": "(症状)", "rel2": "关联", "tail": p})
                    evidence.append({"head": disease, "rel": "共享症状关联疾病", "tail": p})

        # 3) 反向：以症状为中心，检索对应疾病
        if symptoms:
            symptom = symptoms[0]
            add_node(symptom, "Symptom")
            rows = self._query(
                f"MATCH (s:Symptom)<-[:has_symptom]-(d:Disease) WHERE s.name='{symptom}' "
                f"RETURN DISTINCT d.name LIMIT {limit}"
            )
            diseases_hit = self._flat_names(rows)
            relations["相关疾病"] = diseases_hit
            for d in diseases_hit:
                add_node(d, "Disease")
                add_edge(d, "症状", symptom)
                evidence.append({"head": d, "rel": "症状", "tail": symptom})

        context_text = self._build_context(head, relations, evidence, paths)
        return {
            "entities": entities,
            "head": head,
            "evidence": evidence,
            "relations": relations,
            "paths": paths,
            "subgraph": {"nodes": nodes, "edges": edges},
            "context_text": context_text,
        }

    def _build_context(self, head, relations, evidence, paths):
        """把检索到的图谱事实整理成供大模型阅读的结构化上下文。"""
        lines = []
        if head:
            lines.append(f"【中心实体】{head}")
        if relations:
            lines.append("【图谱检索到的事实】")
            for rel, tails in relations.items():
                lines.append(f"- {rel}：{('、'.join(tails[:15]))}")
        if paths:
            lines.append("【多跳路径（共享症状关联疾病）】")
            for p in paths[:6]:
                lines.append(f"- {p['head']} → {p['rel']} → {p['tail']}")
        if not lines:
            lines.append("图谱中未检索到与问题直接相关的实体或关系。")
        return "\n".join(lines)


if __name__ == "__main__":
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) if (os := __import__("os")) else "."
    cfg = json.load(open(os.path.join(base, "config.json"), encoding="utf-8"))
    from kg_schema import KGSchema
    sch = KGSchema(**cfg["tugraph"])
    ret = KGRetriever(sch)
    res = ret.retrieve("胃炎有哪些症状？")
    print(res["context_text"])
    print("\n证据三元组数:", len(res["evidence"]))
    print("子图节点:", len(res["subgraph"]["nodes"]), "边:", len(res["subgraph"]["edges"]))
