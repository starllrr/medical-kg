# -*- coding: utf-8 -*-
"""
GraphRAG 检索增强生成模块（作业4 第3步）：
  1. 由 Text2Cypher 生成并执行 Cypher，拿到图谱事实；
  2. KGRetriever 组织结构化上下文（实体/关系/多跳路径/证据三元组）；
  3. 把检索上下文作为依据交给大模型（DeepSeek Flash）生成自然语言答案；
  4. 答案附带证据来源（溯源）：列出支撑结论的三元组；
  5. 未配置 Key 或大模型失败时，回退到规则拼接答案，保证链路可演示。
"""
import json
from text2cypher import Text2Cypher
from kg_retriever import KGRetriever

RAG_SYSTEM = """你是一名医疗知识图谱问答助手。请严格依据下方"图谱检索上下文"回答用户问题。

要求：
1. 只能使用上下文中出现的实体、症状、药品、检查、科室等事实，不要编造上下文之外的疾病、药品或数据。
2. 回答用简洁的中文，分点或分条说明；信息较多时保留最相关的前若干项。
3. 若上下文中没有相关信息，明确说明"图谱中未检索到相关信息"，不要臆测。
4. 不要输出 Cypher、内部标签或表格字段名。
5. 若引用了具体事实，可在句末用括号标注来源实体，例如（依据：胃炎-症状-反酸）。
"""


class GraphRAG:
    def __init__(self, config):
        self.bot = Text2Cypher(config)
        self.retriever = KGRetriever(self.bot.schema)
        self.llm = self.bot.llm

    def answer(self, question, use_llm=True, max_evidence=15):
        """
        返回：
        {
          "question", "cypher", "source", "retrieved": 检索结果dict,
          "answer": 自然语言答案, "answer_source": "llm_rag"|"rule_fallback",
          "evidence": [溯源三元组], "context": 上下文文本
        }
        """
        # 1) 生成并执行 Cypher（Text2Cypher，含规则兜底）
        gen = self.bot.generate(question, use_llm=use_llm)
        cypher = gen["cypher"]
        cypher_rows = []
        if cypher:
            try:
                cypher_rows = self.bot.schema.client.call_cypher(cypher).get("result", [])
            except Exception:
                cypher_rows = []

        # 2) 图谱检索：上下文 + 证据 + 子图
        retrieved = self.retriever.retrieve(question)
        context = retrieved["context_text"]
        evidence = retrieved["evidence"][:max_evidence]

        # 3) 生成答案
        answer, answer_source = self._compose(question, context, use_llm)

        return {
            "question": question,
            "cypher": cypher,
            "source": gen["source"],
            "cypher_rows": cypher_rows,
            "retrieved": retrieved,
            "context": context,
            "answer": answer,
            "answer_source": answer_source,
            "evidence": evidence,
        }

    def _compose(self, question, context, use_llm):
        """优先大模型基于上下文生成；失败/未启用则规则拼接兜底。"""
        if use_llm and self.llm.enabled:
            try:
                user = f"用户问题：{question}\n\n图谱检索上下文：\n{context}\n\n请依据上下文作答。"
                out = self.llm.chat(RAG_SYSTEM, user, response_json=False)
                if out and out.strip():
                    return out.strip(), "llm_rag"
            except Exception:
                pass
        # 规则兜底：直接用检索到的关系拼接
        return self._rule_fallback(context), "rule_fallback"

    @staticmethod
    def _rule_fallback(context):
        if "未检索到" in context or not context.strip():
            return "图谱中未检索到相关信息。"
        return "根据图谱检索结果：\n" + context


if __name__ == "__main__":
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) if (os := __import__("os")) else "."
    cfg = json.load(open(os.path.join(base, "config.json"), encoding="utf-8"))
    rag = GraphRAG(cfg)
    r = rag.answer("胃炎有哪些症状和常用药？")
    print("答案来源:", r["answer_source"])
    print("Cypher:", r["cypher"])
    print("\n答案:\n" + r["answer"])
    print("\n证据(前5):")
    for e in r["evidence"][:5]:
        print(f"  {e['head']} - {e['rel']} - {e['tail']}")
