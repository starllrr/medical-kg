# -*- coding: utf-8 -*-
"""
Text2Cypher 核心模块：
  - 构造 Schema 感知 Prompt（含 Few-shot 示例、Cypher 约束）
  - 调用大模型把自然语言转为 Cypher；解析/清洗模型输出
  - 未配置 Key 或生成失败时，走规则模板兜底（规则基线）
  - 执行 Cypher 并把结果整理为自然语言答案
"""
import re
import json
from kg_schema import KGSchema
from llm_client import LLMClient

SYSTEM_PROMPT = """你是一个图数据库 Cypher 生成器。根据给定的医疗知识图谱 Schema，把用户的中文自然语言问题翻译成一条可执行的 OpenCypher 查询语句。

要求：
1. 只能使用 Schema 中出现过的顶点标签、属性名和关系标签；不要杜撰标签或属性。
2. 顶点主键属性统一为 name；实体名用单引号字符串，中文不需要加引号以外的修饰。
3. 每条只输出一条 Cypher，不要注释、不要多余解释。
4. 查询症状/药品/检查/科室等列表时，返回对应名称；涉及疾病简介等属性时返回相应属性。
5. 若问题无法映射到图谱，返回 {"cypher": null, "reason": "无法识别的问题"}。
6. 最终以 JSON 返回：{"cypher": "<Cypher语句>"}。

可用 Cypher 语法参考：
- MATCH (d:Disease)-[:has_symptom]->(s:Symptom) WHERE d.name='高血压' RETURN s.name
- MATCH (d:Disease)-[:common_drug|recommand_drug]->(drug:Drug) WHERE d.name='糖尿病' RETURN DISTINCT drug.name
- MATCH (s:Symptom)<-[:has_symptom]-(d:Disease) WHERE s.name='胸痛' RETURN DISTINCT d.name
- MATCH (d:Disease)-[:belongs_to]->(dep:Department) WHERE d.name='胃炎' RETURN dep.name
"""

# Few-shot 示例（自然语言 -> Cypher）
FEW_SHOTS = [
    ("高血压有哪些症状？",
     "MATCH (d:Disease)-[:has_symptom]->(s:Symptom) WHERE d.name='高血压' RETURN s.name"),
    ("糖尿病常用什么药？",
     "MATCH (d:Disease)-[:common_drug]->(drug:Drug) WHERE d.name='糖尿病' RETURN drug.name"),
    ("胸痛可能是哪些病引起的？",
     "MATCH (s:Symptom)<-[:has_symptom]-(d:Disease) WHERE s.name='胸痛' RETURN DISTINCT d.name"),
    ("胃炎属于哪个科室？",
     "MATCH (d:Disease)-[:belongs_to]->(dep:Department) WHERE d.name='胃炎' RETURN dep.name"),
]

# 规则模板关键词 -> 关系标签（兜底基线）；按顺序匹配，先具体后宽泛
RULE_REL = [
    ("常用药", "common_drug", "Drug"),
    ("常用什么药", "common_drug", "Drug"),
    ("什么药", "recommand_drug", "Drug"),
    ("吃什么药", "recommand_drug", "Drug"),
    ("推荐药", "recommand_drug", "Drug"),
    ("推荐吃", "recommand_drug", "Drug"),
    ("并发", "acompany_with", "Symptom"),
    ("伴随", "acompany_with", "Symptom"),
    ("检查", "need_check", "Check"),
    ("科室", "belongs_to", "Department"),
    ("症状", "has_symptom", "Symptom"),
]

# 实体标签优先级：疾病优先于症状（源数据中二者名称有重叠）
LABEL_PRIORITY = ["Disease", "Department", "Drug", "Check", "Symptom"]


def extract_entities(question, schema: KGSchema):
    """从问题中匹配图谱已有实体；长名优先，命中后不再被其他标签重复占用。"""
    # 去掉包裹实体的引号/书名号，便于名称匹配
    q = question.replace("“", "").replace("”", "").replace("《", "").replace("》", "")
    found = {}
    occupied = set()
    for lab in LABEL_PRIORITY:
        if lab not in schema.vertex_labels:
            continue
        res = schema.client.call_cypher(f"MATCH (n:{lab}) RETURN n.name")
        names = [row[0] for row in res.get("result", [])]
        hit = [nm for nm in names if nm and nm in q and nm not in occupied]
        # 过滤掉被更长已命中实体包含的短词（如“血压”被“高血压”包含）
        if hit:
            hit = sorted(hit, key=len, reverse=True)
            long_so_far = [x for x in occupied]
            hit = [nm for nm in hit if not any(nm != x and nm in x for x in long_so_far)]
        if hit:
            found[lab] = hit
            occupied.update(hit)
    return found


def build_rule_cypher(question, entities):
    """规则基线：按关键词选关系，按命中实体拼 Cypher；无法匹配返回 None。"""
    disease = entities.get("Disease", [None])[0] if entities.get("Disease") else None
    symptom = entities.get("Symptom", [None])[0] if entities.get("Symptom") else None
    is_reverse = any(k in question for k in ("哪些病", "什么病", "引起", "对应", "哪些疾病"))

    # 反向问法（症状 -> 疾病）：即使名称被优先归到 Disease，也按症状处理
    if is_reverse:
        sym = symptom or disease
        if sym:
            return ("MATCH (s:Symptom)<-[:has_symptom]-(d:Disease) "
                    f"WHERE s.name='{sym}' RETURN DISTINCT d.name")
        return None

    rel = None
    tail_label = None
    # 关键词按长度降序匹配，避免宽泛词（如“什么药”）抢先于具体词（如“常用药”）
    for kw, r, t in sorted(RULE_REL, key=lambda x: len(x[0]), reverse=True):
        if kw in question:
            rel, tail_label = r, t
            break

    if disease and rel:
        return (f"MATCH (d:Disease)-[:{rel}]->(x:{tail_label}) "
                f"WHERE d.name='{disease}' RETURN x.name")
    return None


def parse_model_output(text):
    """从模型输出中解析 Cypher；兼容带 ```cypher 代码块或纯 JSON。"""
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            obj = json.loads(m.group(0))
            return obj.get("cypher")
        except Exception:
            pass
    m = re.search(r"```(?:cypher)?\s*(.*?)```", text, re.S)
    if m:
        return m.group(1).strip()
    return text.strip()


class Text2Cypher:
    def __init__(self, config):
        self.schema = KGSchema(**config["tugraph"])
        self.llm = LLMClient(config["llm"])
        self.fallback = config.get("fallback", {}).get("enable_rule_baseline", True)
        # 消融开关：是否在 Prompt 中注入 Schema 感知 / Few-shot 示例
        self.use_schema = True
        self.use_fewshot = True

    def _fewshot_block(self):
        lines = ["示例："]
        for q, c in FEW_SHOTS:
            lines.append(f"  问题：{q}\n  Cypher：{c}")
        return "\n".join(lines)

    def generate(self, question, use_llm=True):
        """返回 dict: {cypher, source: 'llm'|'rule'|'none', entities, reason}"""
        entities = extract_entities(question, self.schema)
        blocks = []
        if self.use_schema:
            blocks.append(self.schema.to_prompt_text())
        if self.use_fewshot:
            blocks.append(self._fewshot_block())
        user = "\n".join(blocks) + f"\n\n问题：{question}"

        cypher = None
        source = "none"
        reason = ""

        if use_llm and self.llm.enabled:
            try:
                out = self.llm.chat(SYSTEM_PROMPT, user)
                cypher = parse_model_output(out)
                if cypher:
                    source = "llm"
            except Exception as e:
                reason = f"LLM 调用失败：{e}"

        if not cypher and self.fallback:
            cypher = build_rule_cypher(question, entities)
            if cypher:
                source = "rule"

        return {"cypher": cypher, "source": source, "entities": entities, "reason": reason}

    def run(self, question, use_llm=True):
        """生成并执行 Cypher，返回 {question, cypher, source, answer, raw}"""
        gen = self.generate(question, use_llm=use_llm)
        cypher = gen["cypher"]
        answer, raw = "（未生成可执行的 Cypher）", []
        if cypher:
            res = self.schema.client.call_cypher(cypher)
            raw = res.get("result", [])
            answer = self._format_answer(raw)
        return {"question": question, "cypher": cypher, "source": gen["source"],
                "entities": gen["entities"], "answer": answer, "raw": raw,
                "reason": gen["reason"]}

    @staticmethod
    def _format_answer(raw):
        if not raw:
            return "图谱中未查询到相关结果。"
        # 拍平单元格
        items = []
        for row in raw:
            for cell in row:
                if isinstance(cell, list):
                    items.extend(str(x) for x in cell)
                elif cell not in (None, ""):
                    items.append(str(cell))
        # 去重保序
        seen, uniq = set(), []
        for x in items:
            if x not in seen:
                seen.add(x); uniq.append(x)
        return "；".join(uniq[:30]) + ("（共%d项）" % len(uniq) if len(uniq) > 30 else "")
