# -*- coding: utf-8 -*-
"""
Schema 感知模块：从 TuGraph 动态读取当前子图的顶点标签、属性、关系约束，
生成供 Text2Cypher Prompt 使用的结构化 Schema 描述。
"""
import json
from TuGraphClient import TuGraphClient


class KGSchema:
    def __init__(self, host_port, user, password, graph):
        self.client = TuGraphClient(host_port, user, password, graph=graph)
        self.graph = graph
        self.vertex_labels = []
        self.edge_labels = []
        self.vertex_props = {}
        self.edge_constraints = {}
        self.refresh()

    def _call(self, script):
        try:
            return self.client.call_cypher(script)
        except Exception:
            return {"result": []}

    def refresh(self):
        v = self._call("CALL db.vertexLabels()")
        self.vertex_labels = [r[0] for r in v.get("result", [])]
        e = self._call("CALL db.edgeLabels()")
        self.edge_labels = [r[0] for r in e.get("result", [])]

        for label in self.vertex_labels:
            info = self._call(f"CALL db.getVertexSchema('{label}')")
            props = []
            for row in info.get("result", []):
                # 行内容可能为 [字段名, 类型, optional] 或字典
                props.append(row)
            self.vertex_props[label] = props

        # 关系约束按建模约定固定映射（也可从 getEdgeSchema 读取）
        self.edge_constraints = {
            "has_symptom": ("Disease", "Symptom"),
            "common_drug": ("Disease", "Drug"),
            "recommand_drug": ("Disease", "Drug"),
            "need_check": ("Disease", "Check"),
            "belongs_to": ("Disease", "Department"),
            "acompany_with": ("Disease", "Symptom"),
        }

    def to_dict(self):
        return {
            "graph": self.graph,
            "vertex_labels": self.vertex_labels,
            "edge_labels": self.edge_labels,
            "vertex_props": self.vertex_props,
            "edge_constraints": self.edge_constraints,
        }

    def to_prompt_text(self):
        lines = ["当前医疗知识图谱 Schema（子图: %s）：" % self.graph, ""]
        lines.append("【顶点标签】")
        prop_hint = {
            "Disease": "name(疾病名), desc(简介), cause(病因), prevent(预防), cure_lasttime(疗程), cured_prob(治愈率), easy_get(易感人群), get_way(传染方式), cost_money(参考费用), yibao_status(医保)",
            "Symptom": "name(症状名)",
            "Drug": "name(药品名)",
            "Check": "name(检查项目名)",
            "Department": "name(科室名)",
        }
        for lab in self.vertex_labels:
            lines.append(f"  - {lab}: {prop_hint.get(lab, 'name')}")
        lines.append("")
        lines.append("【关系标签（起点 -> 终点）】")
        for rel, (s, t) in self.edge_constraints.items():
            lines.append(f"  - (:{s})-[:{rel}]->(:{t})")
        lines.append("")
        lines.append("【可查询的典型问题】某病有哪些症状/常用药/推荐药/做哪些检查/属于哪个科室；某症状对应哪些疾病；某病与哪些病并发。")
        return "\n".join(lines)


if __name__ == "__main__":
    import os
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = json.load(open(os.path.join(base, "config.json"), encoding="utf-8"))
    s = KGSchema(**cfg["tugraph"])
    print(s.to_prompt_text())
