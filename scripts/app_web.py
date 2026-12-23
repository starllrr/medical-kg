# -*- coding: utf-8 -*-
"""
作业4 第4步：前后端一体化医疗知识图谱应用（GraphRAG 问答 + 图谱可视化）
运行：D:\\anaconda\\python.exe scripts\\app_web.py
浏览器访问 http://127.0.0.1:5000

功能：
  - 交互问答：自然语言问题 -> Text2Cypher 生成 Cypher -> GraphRAG 检索增强生成答案
  - 图谱可视化：检索到的实体节点与关系连线（内嵌 vis-network，离线可用）
  - 证据溯源：展示支撑答案的三元组（头实体-关系-尾实体）
  - 业务场景约束：仅限医疗知识图谱内事实，不编造药品/诊断；不提供诊疗建议
"""
import os
import json
import html
import client_patch  # noqa: F401  先于 TuGraphClient 应用线程事件循环补丁
from flask import Flask, request, jsonify, Response
from graphrag_answer import GraphRAG

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
VIS_DIR = os.path.join(BASE, "scripts", "lib", "vis-9.1.2")

rag = GraphRAG(CFG)
app = Flask(__name__, static_folder=os.path.join(BASE, "static"), static_url_path="/static")

# 业务场景约束（前端展示与后端 Prompt 一致）
SCENE_RULES = [
    "本系统仅面向医疗知识图谱的科普与信息检索，不构成诊断、用药或治疗建议。",
    "答案严格依据图谱内已有的实体与关系，不编造图谱之外的疾病、药品或检查项目。",
    "如症状严重或持续，请前往线下医疗机构就诊。",
]

PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>医疗知识图谱问答系统（TuGraph + GraphRAG）</title>
<link rel="stylesheet" href="/static/vis-network.css">
<style>
  :root{--bg:#f5f7fa;--card:#fff;--line:#e3e8ef;--primary:#2563eb;--text:#1f2937;--muted:#6b7280}
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:"Microsoft YaHei",system-ui,sans-serif;background:var(--bg);color:var(--text);padding:20px}
  .wrap{max-width:1200px;margin:0 auto}
  h1{font-size:20px;margin-bottom:4px}
  .sub{color:var(--muted);font-size:13px;margin-bottom:16px}
  .rules{background:#fff7ed;border:1px solid #fed7aa;border-radius:10px;padding:10px 14px;font-size:13px;color:#9a3412;margin-bottom:16px}
  .rules li{margin-left:18px;margin-top:2px}
  .grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
  @media(max-width:900px){.grid{grid-template-columns:1fr}}
  .card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px;box-shadow:0 1px 3px rgba(0,0,0,.06)}
  .card h2{font-size:15px;margin-bottom:10px}
  .bar{display:flex;gap:8px}
  input[type=text]{flex:1;padding:10px 12px;border:1px solid var(--line);border-radius:10px;font-size:14px}
  button{padding:10px 16px;background:var(--primary);color:#fff;border:0;border-radius:10px;font-size:14px;cursor:pointer}
  button:disabled{opacity:.5}
  .examples{margin-top:10px;font-size:12px;color:var(--muted)}
  .examples span{display:inline-block;margin:3px 6px 0 0;background:#eef2ff;border-radius:8px;padding:4px 8px;cursor:pointer}
  .answer{margin-top:14px;font-size:14px;line-height:1.7;white-space:pre-wrap}
  .meta{margin-top:10px;font-size:12px;color:var(--muted);border-top:1px dashed var(--line);padding-top:10px}
  .cypher{background:#0f172a;color:#e2e8f0;border-radius:10px;padding:10px;font-size:12px;margin-top:8px;overflow-x:auto;font-family:Consolas,monospace}
  .tag{display:inline-block;border-radius:6px;padding:1px 8px;font-size:12px;margin-right:6px}
  .tag.llm{background:#dcfce7;color:#166534}.tag.rule{background:#fef3c7;color:#92400e}
  #graph{height:420px;border:1px solid var(--line);border-radius:10px}
  table{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:8px}
  th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left}
  th{color:var(--muted)}
  .empty{color:var(--muted);font-size:13px}
</style>
</head>
<body>
<div class="wrap">
  <h1>医疗知识图谱问答系统（TuGraph + GraphRAG）</h1>
  <div class="sub">子图 medical_kg · 23966 顶点 / 197045 边 · 检索增强生成 + 证据溯源 + 图谱可视化</div>
  <div class="rules">业务场景约束：<ul>__RULES__</ul></div>
  <div class="grid">
    <div class="card">
      <h2>交互问答</h2>
      <div class="bar">
        <input id="q" type="text" placeholder="例如：胃炎有哪些症状和常用药？" />
        <button id="btn" onclick="ask()">提问</button>
      </div>
      <div class="examples">
        示例：
        <span onclick="fill('胃炎有哪些症状？')">胃炎有哪些症状？</span>
        <span onclick="fill('糖尿病常用什么药？')">糖尿病常用什么药？</span>
        <span onclick="fill('胃炎属于哪个科室？')">胃炎属于哪个科室？</span>
        <span onclick="fill('胸痛可能是哪些疾病？')">胸痛可能是哪些疾病？</span>
      </div>
      <div id="answer" class="answer empty">输入问题后，系统将生成 Cypher、检索图谱事实并给出带来源的答案。</div>
      <div id="meta" class="meta"></div>
    </div>
    <div class="card">
      <h2>图谱可视化（本次问题相关子图）</h2>
      <div id="graph"></div>
    </div>
  </div>
  <div class="card" style="margin-top:16px">
    <h2>证据溯源（支撑答案的三元组）</h2>
    <table id="ev"><thead><tr><th>头实体</th><th>关系</th><th>尾实体</th></tr></thead><tbody></tbody></table>
  </div>
</div>
<script src="/static/vis-network.min.js"></script>
<script>
let network=null;
function fill(t){document.getElementById('q').value=t;ask();}
async function ask(){
  const q=document.getElementById('q').value.trim();
  if(!q)return;
  const btn=document.getElementById('btn');btn.disabled=true;
  document.getElementById('answer').textContent='检索与生成中…';
  try{
    const r=await fetch('/api/qa',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})});
    const d=await r.json();
    document.getElementById('answer').textContent=d.answer||'（无答案）';
    const src=d.answer_source==='llm_rag'
      ?'<span class="tag llm">大模型 GraphRAG</span>':'<span class="tag rule">规则兜底</span>';
    const t2=d.source==='llm'?'<span class="tag llm">LLM 生成</span>':'<span class="tag rule">规则模板</span>';
    document.getElementById('meta').innerHTML=src+t2+
      '<div class="cypher">'+(d.cypher||'（未生成 Cypher）')+'</div>';
    renderGraph(d.retrieved.subgraph);
    renderEvidence(d.evidence);
  }catch(e){
    document.getElementById('answer').textContent='请求失败：'+e;
  }finally{btn.disabled=false;}
}
function renderGraph(g){
  const nodes=(g.nodes||[]).map(n=>({id:n.id,label:n.label,group:n.group,title:n.group}));
  const edges=(g.edges||[]).map(e=>({from:e.from,to:e.to,label:e.rel,arrows:'to',title:e.rel}));
  const ds=new vis.DataSet(nodes), es=new vis.DataSet(edges);
  const data={nodes:ds,edges:es};
  const opt={physics:{barnesHut:{gravitationalConstant:-8000}},groups:{
    Disease:{color:'#2563eb',font:{color:'#fff'}},Symptom:{color:'#f59e0b'},
    Drug:{color:'#10b981'},Check:{color:'#8b5cf6'},Department:{color:'#ef4444'}},
    edges:{font:{size:11},color:'#94a3b8'}};
  if(network)network.destroy();
  network=new vis.Network(document.getElementById('graph'),data,opt);
}
function renderEvidence(ev){
  const tb=document.querySelector('#ev tbody');tb.innerHTML='';
  (ev||[]).slice(0,30).forEach(e=>{
    const tr=document.createElement('tr');
    tr.innerHTML='<td>'+e.head+'</td><td>'+e.rel+'</td><td>'+e.tail+'</td>';
    tb.appendChild(tr);
  });
}
document.getElementById('q').addEventListener('keydown',e=>{if(e.key==='Enter')ask();});
</script>
</body>
</html>"""


@app.route("/")
def index():
    rules = "".join(f"<li>{html.escape(r)}</li>" for r in SCENE_RULES)
    return Response(PAGE.replace("__RULES__", rules), mimetype="text/html")


@app.route("/api/qa", methods=["POST"])
def qa():
    data = request.get_json(force=True, silent=True) or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"answer": "请输入问题。", "cypher": None, "answer_source": "rule_fallback",
                        "source": "none", "evidence": [], "retrieved": {"subgraph": {"nodes": [], "edges": []}}})
    result = rag.answer(question)
    return jsonify({
        "question": result["question"],
        "answer": result["answer"],
        "answer_source": result["answer_source"],
        "source": result["source"],
        "cypher": result["cypher"],
        "evidence": result["evidence"],
        "retrieved": result["retrieved"],
    })


@app.route("/static/<path:fname>")
def static_file(fname):
    from flask import send_from_directory
    static_dir = os.path.join(BASE, "static")
    app.logger.info("static request %s -> %s exists=%s", fname, os.path.join(static_dir, fname), os.path.exists(os.path.join(static_dir, fname)))
    return send_from_directory(static_dir, fname)


if __name__ == "__main__":
    # 拷贝离线 vis 静态资源到 static（仅首次）
    static_dir = os.path.join(BASE, "static")
    os.makedirs(static_dir, exist_ok=True)
    for f in ("vis-network.min.js", "vis-network.css"):
        src = os.path.join(VIS_DIR, f)
        dst = os.path.join(static_dir, f)
        if os.path.exists(src) and not os.path.exists(dst):
            with open(src, "rb") as rf, open(dst, "wb") as wf:
                wf.write(rf.read())
    print("GraphRAG 医疗知识图谱应用：http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=False)
