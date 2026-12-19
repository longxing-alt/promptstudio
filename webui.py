# -*- coding: utf-8 -*-
"""PromptStudio Web UI —— 单文件 FastAPI 应用

运行: python webui.py  →  http://127.0.0.1:8767
"""
import os
import sys

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from typing import Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from studio import (  # noqa: E402
    MODEL_PROFILES,
    SAMPLERS,
    WORKFLOW_PRESETS,
    adapt_for_model,
    build_workflow,
    lint_prompt,
    parse_prompt,
    render_preview,
)

PORT = 8767
app = FastAPI(title="PromptStudio · 创意工作流工作台")


class AnalyzeIn(BaseModel):
    prompt: str


class WorkflowIn(BaseModel):
    prompt: str
    preset: str = "text2img"
    seed: int = 42
    overrides: Optional[dict] = None


class PreviewIn(BaseModel):
    prompt: str
    seed: int = 42
    cells: int = 24


class AdaptIn(BaseModel):
    prompt: str
    model: str = "sdxl"
    steps: int = 30


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return INDEX_HTML


@app.get("/api/meta")
def api_meta():
    return {
        "presets": {k: {"name": v["name"], "desc": v["desc"],
                        "n_nodes": len(v["nodes"])}
                    for k, v in WORKFLOW_PRESETS.items()},
        "models": {k: {"name": v["name"], "max_tokens": v["max_tokens"],
                       "negative_ok": v["negative_ok"]}
                   for k, v in MODEL_PROFILES.items()},
        "samplers": SAMPLERS,
    }


@app.post("/api/analyze")
def api_analyze(inp: AnalyzeIn):
    sp = parse_prompt(inp.prompt)
    lint = lint_prompt(sp)
    return JSONResponse({"structured": sp.to_dict(), "lint": lint})


@app.post("/api/workflow")
def api_workflow(inp: WorkflowIn):
    sp = parse_prompt(inp.prompt)
    wf = build_workflow(preset=inp.preset, prompt=sp, seed=inp.seed,
                        overrides=inp.overrides)
    return JSONResponse(wf)


@app.post("/api/preview")
def api_preview(inp: PreviewIn):
    sp = parse_prompt(inp.prompt)
    return JSONResponse(render_preview(sp, seed=inp.seed, cells=inp.cells))


@app.post("/api/adapt")
def api_adapt(inp: AdaptIn):
    sp = parse_prompt(inp.prompt)
    return JSONResponse(adapt_for_model(sp, model=inp.model, steps=inp.steps))


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>PromptStudio · 创意工作流工作台</title>
<style>
:root{--ink:#16181d;--sub:#606a78;--line:#e4e7ed;--bg:#f6f7f9;--card:#fff;
--brand:#7c3aed;--ok:#1f9d55;--warn:#d97706;--err:#dc2626;--info:#0891b2;}
*{box-sizing:border-box}
body{margin:0;font:14px/1.62 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
color:var(--ink);background:var(--bg)}
header{background:var(--card);border-bottom:1px solid var(--line);padding:17px 26px;
display:flex;align-items:baseline;gap:13px;position:sticky;top:0;z-index:10}
h1{font-size:19px;margin:0;font-weight:650}
.tag{font-size:12px;color:var(--sub);border:1px solid var(--line);border-radius:20px;padding:2px 10px}
main{max-width:1200px;margin:0 auto;padding:20px 26px 60px}
.tabs{display:flex;gap:6px;margin-bottom:16px;flex-wrap:wrap}
.tabs button{border:1px solid var(--line);background:var(--card);padding:8px 15px;border-radius:8px;
cursor:pointer;font-size:13px;color:var(--sub)}
.tabs button.on{background:var(--brand);color:#fff;border-color:var(--brand);font-weight:600}
.panel{display:none}.panel.on{display:block}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:17px 19px;margin-bottom:15px}
.card h2{font-size:15px;margin:0 0 11px;font-weight:650}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:11px}
button.act{background:var(--brand);color:#fff;border:none;padding:9px 17px;border-radius:8px;
cursor:pointer;font-size:13px;font-weight:600}
button.act:hover{filter:brightness(1.08)}
button.ghost{background:var(--card);color:var(--sub);border:1px solid var(--line)}
label{font-size:13px;color:var(--sub);display:flex;align-items:center;gap:6px}
input[type=number],input[type=text],select{border:1px solid var(--line);border-radius:6px;
padding:6px 9px;font-size:13px;font-family:inherit}
textarea{width:100%;min-height:110px;border:1px solid var(--line);border-radius:8px;padding:10px;
font:13px/1.6 inherit;resize:vertical}
.score{font-size:34px;font-weight:700;line-height:1}
.score.good{color:var(--ok)}.score.mid{color:var(--warn)}.score.bad{color:var(--err)}
.groups{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px;margin:12px 0}
.grp{border:1px solid var(--line);border-radius:8px;padding:9px 11px}
.grp b{display:block;font-size:12px;color:var(--sub);margin-bottom:6px;font-weight:600}
.chips{display:flex;gap:5px;flex-wrap:wrap}
.chip{font-size:12px;background:#f3eefe;color:var(--brand);border-radius:6px;padding:2px 8px}
.chip.alt{background:#eef2f7;color:var(--sub)}
table.mini{width:100%;border-collapse:collapse;font-size:13px}
table.mini th,table.mini td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left}
table.mini th{font-size:12px;color:var(--sub);font-weight:600;background:#fafbfc}
.lv{display:inline-block;font-size:11px;padding:1px 7px;border-radius:10px;font-weight:600}
.lv.error{background:#fde8e8;color:var(--err)}
.lv.warn{background:#fef3e2;color:var(--warn)}
.lv.info{background:#e0f2f7;color:var(--info)}
pre.ascii{background:#12141a;color:#c8d0dc;padding:14px;border-radius:8px;overflow:auto;
font:13px/1.15 ui-monospace,Consolas,monospace;letter-spacing:1px}
.kv{display:grid;grid-template-columns:repeat(auto-fill,minmax(215px,1fr));gap:9px}
.kv div{border:1px solid var(--line);border-radius:8px;padding:8px 11px}
.kv b{display:block;font-size:12px;color:var(--sub);font-weight:600;margin-bottom:2px}
.kv span{font-size:14px;font-weight:600}
.flow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:12px 0;overflow-x:auto;padding-bottom:6px}
.node{border:1.5px solid var(--brand);border-radius:9px;padding:9px 13px;background:#faf7ff;min-width:104px}
.node .id{font-size:11px;color:var(--brand);font-weight:700}
.node .lb{font-size:13px;font-weight:600;margin:2px 0}
.node .kd{font-size:11px;color:var(--sub)}
.arrow{color:var(--sub);font-size:17px}
.note{font-size:12px;color:var(--sub);margin-top:7px}
.warnbox{font-size:13px;padding:7px 11px;background:#fef8ee;border-left:3px solid var(--warn);
border-radius:5px;margin-bottom:6px}
.okbox{font-size:13px;padding:7px 11px;background:#f0faf4;border-left:3px solid var(--ok);border-radius:5px}
.hint{font-size:12px;color:var(--sub);background:#f6f7f9;border-radius:7px;padding:9px 12px;margin-bottom:11px}
</style>
</head>
<body>
<header>
  <h1>PromptStudio</h1>
  <span class="tag">提示词诊断 · 工作流编排 · 构图预览 · 多模型适配</span>
</header>
<main>
<div class="tabs">
  <button class="on" data-p="p1">① 提示词诊断</button>
  <button data-p="p2">② 工作流编排</button>
  <button data-p="p3">③ 构图预览</button>
  <button data-p="p4">④ 多模型适配</button>
</div>

<section class="panel on" id="p1">
  <div class="card">
    <h2>输入提示词</h2>
    <div class="hint">支持基础提示词与参数写法（<code>--ar 16:9 --steps 30 --seed 42</code>），负面提示词用 <code>|| negative:</code> 分隔。工具会拆解结构并诊断 12 类常见问题。</div>
    <div class="row">
      <button class="act ghost" onclick="demo('good')">完整示例</button>
      <button class="act ghost" onclick="demo('conflict')">冲突示例</button>
      <button class="act ghost" onclick="demo('short')">简略示例</button>
      <button class="act" onclick="analyze()">开始诊断</button>
    </div>
    <textarea id="p1p" style="min-height:86px"></textarea>
  </div>
  <div id="aout"></div>
</section>

<section class="panel" id="p2">
  <div class="card">
    <h2>工作流编排</h2>
    <div class="hint">选择预设模板，工具会构建节点 DAG、拓扑排序、注入提示词参数并做静态检查。</div>
    <div class="row">
      <label>预设 <select id="preset"></select></label>
      <label>随机种子 <input type="number" id="wseed" value="42" style="width:90px"></label>
      <button class="act" onclick="buildWf()">构建工作流</button>
    </div>
    <div id="wout"></div>
  </div>
</section>

<section class="panel" id="p3">
  <div class="card">
    <h2>确定性构图预览</h2>
    <div class="hint">同一提示词 + 同一 seed 必然产出同一布局，用于对比不同提示词的构图差异、验证参数是否生效。这不是图像生成，是可解释的提示词可视化。</div>
    <div class="row">
      <label>随机种子 <input type="number" id="pseed" value="42" style="width:90px"></label>
      <label>网格尺寸 <input type="number" id="pcells" value="24" min="10" max="60" style="width:80px"></label>
      <button class="act" onclick="runPreview()">生成预览</button>
    </div>
    <div id="pout"></div>
  </div>
</section>

<section class="panel" id="p4">
  <div class="card">
    <h2>多模型适配</h2>
    <div class="hint">把同一提示词适配到不同开源模型的格式约束：token 超限按优先级裁剪、不支持负面提示词的模型自动转译、推荐采样器与步数。</div>
    <div class="row">
      <label>目标模型 <select id="model"></select></label>
      <label>期望步数 <input type="number" id="steps" value="30" style="width:80px"></label>
      <button class="act" onclick="runAdapt()">适配</button>
    </div>
    <div id="adout"></div>
  </div>
</section>
</main>

<script>
const $ = s => document.querySelector(s);
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => {
  document.querySelectorAll('.tabs button').forEach(x => x.classList.remove('on'));
  document.querySelectorAll('.panel').forEach(x => x.classList.remove('on'));
  b.classList.add('on'); $('#' + b.dataset.p).classList.add('on');
});
const post = (u,b) => fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json());
const esc = s => String(s).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const cls = s => s>=85?'good':s>=60?'mid':'bad';

const DEMOS = {
  good: '一只橘猫坐在窗台, 写实摄影, 特写, 黄金时刻逆光, 高清, 精细, film grain, soft light || negative: 低质量, 模糊, 变形 --ar 16:9 --steps 30 --seed 42',
  conflict: '赛博朋克城市, 写实照片, 动漫插画, 好看的, 很酷, 好看的, 柔光, 硬光 || negative: 低质量',
  short: '一只猫'
};
let CUR = DEMOS.good;
function demo(k){ CUR = DEMOS[k]; $('#p1p').value = CUR; }
$('#p1p').value = DEMOS.good;

async function analyze(){
  CUR = $('#p1p').value;
  const r = await post('/api/analyze', {prompt: CUR});
  const sp = r.structured, L = r.lint;
  const grp = (name, arr) => `<div class="grp"><b>${name} · ${arr.length}</b>
    <div class="chips">${arr.length ? arr.map(x=>`<span class="chip">${esc(x)}</span>`).join('') : '<span style="color:#98a2b3;font-size:12px">未识别</span>'}</div></div>`;
  const bd = Object.entries(L.breakdown).map(([k,v]) =>
    `<tr><td>${k}</td><td><b>${v}</b></td></tr>`).join('');
  const fs = L.findings.length ? L.findings.map(f =>
    `<tr><td><span class="lv ${f.level}">${f.level}</span></td><td><b>${f.code}</b></td>
     <td>${esc(f.title)}</td><td>${esc(f.detail)}</td><td>${esc(f.fix)}</td></tr>`).join('')
    : '<tr><td colspan="5" style="color:#1f9d55">未发现问题，提示词质量良好</td></tr>';
  const params = Object.keys(sp.params).length
    ? Object.entries(sp.params).map(([k,v])=>`<span class="chip alt">${k} = ${v}</span>`).join('')
    : '<span style="color:#98a2b3;font-size:12px">未解析到参数</span>';
  $('#aout').innerHTML = `
  <div class="card">
    <h2>诊断结果</h2>
    <div style="display:flex;align-items:baseline;gap:15px;margin-bottom:10px">
      <div class="score ${cls(L.score)}">${L.score.toFixed(1)}</div>
      <div><div style="font-size:13px;color:#606a78">总分 / 100 · 有效词 ${L.n_terms} 个</div></div>
    </div>
    <div class="groups">
      ${grp('主体', sp.subject)}${grp('风格', sp.style)}${grp('镜头', sp.camera)}
      ${grp('光照', sp.lighting)}${grp('画质', sp.quality)}${grp('负面', sp.negative)}
    </div>
    <div style="margin-bottom:12px"><b style="font-size:12px;color:#606a78">解析参数</b>
      <div class="chips" style="margin-top:5px">${params}</div></div>
    <div style="display:grid;grid-template-columns:200px 1fr;gap:16px">
      <div><table class="mini"><thead><tr><th>维度</th><th>得分</th></tr></thead><tbody>${bd}</tbody></table></div>
      <div><table class="mini"><thead><tr><th>级别</th><th>码</th><th>问题</th><th>详情</th><th>修复建议</th></tr></thead>
      <tbody>${fs}</tbody></table></div>
    </div>
  </div>
  <div class="card"><h2>改进版提示词</h2>
    <textarea readonly style="min-height:70px;background:#fafbfc">${esc(L.improved_prompt)}</textarea>
    <div class="note">已补齐缺失维度、去除重复与模糊词、消解冲突、并写入可复现参数。</div>
  </div>`;
}

async function loadMeta(){
  const m = await fetch('/api/meta').then(r=>r.json());
  $('#preset').innerHTML = Object.entries(m.presets).map(([k,v]) =>
    `<option value="${k}">${v.name}（${v.n_nodes} 节点）</option>`).join('');
  $('#model').innerHTML = Object.entries(m.models).map(([k,v]) =>
    `<option value="${k}"${k==='sdxl'?' selected':''}>${v.name} · 上限 ${v.max_tokens} tok${v.negative_ok?'':' · 无负向'}</option>`).join('');
}
loadMeta();

async function buildWf(){
  const r = await post('/api/workflow', {prompt: CUR, preset: $('#preset').value,
    seed: parseInt($('#wseed').value)});
  const nmap = {}; r.nodes.forEach(n => nmap[n.id] = n);
  const flow = r.order.map(id => {
    const n = nmap[id];
    const ps = Object.entries(n.params).map(([k,v]) => `${k}=${v}`).join(' ');
    return `<div class="node"><div class="id">${n.id}</div><div class="lb">${esc(n.label)}</div>
      <div class="kd">${n.kind}</div>${ps ? `<div class="kd" style="margin-top:4px">${esc(ps)}</div>` : ''}</div>`;
  }).join('<span class="arrow">→</span>');
  const iss = r.issues.length
    ? r.issues.map(i => `<div class="warnbox">${esc(i)}</div>`).join('')
    : '<div class="okbox">静态检查通过：无环依赖、节点完整、参数在合理区间</div>';
  $('#wout').innerHTML = `
  <div class="card">
    <h2>${esc(r.name)}</h2>
    <div class="note" style="margin-top:0;margin-bottom:10px">${esc(r.desc)}</div>
    <div class="flow">${flow}</div>
    <div class="kv">
      <div><b>节点总数</b><span>${r.meta.n_nodes}</span></div>
      <div><b>执行顺序</b><span>${r.order.join(' → ')}</span></div>
      <div><b>随机种子</b><span>${r.meta.seed}</span></div>
      <div><b>节点类型数</b><span>${r.meta.kinds.length}</span></div>
    </div>
    <h2 style="margin-top:15px">静态检查</h2>${iss}
  </div>`;
}

async function runPreview(){
  const r = await post('/api/preview', {prompt: CUR, seed: parseInt($('#pseed').value),
    cells: parseInt($('#pcells').value)});
  $('#pout').innerHTML = `
  <div class="card">
    <h2>构图预览（seed = ${r.seed}）</h2>
    <pre class="ascii">${esc(r.ascii)}</pre>
    <div class="kv" style="margin-top:12px">
      <div><b>画布尺寸</b><span>${r.width} × ${r.height}</span></div>
      <div><b>主体中心</b><span>[${r.layout.subject_center.join(', ')}]</span></div>
      <div><b>主体占比</b><span>${(r.layout.subject_size*100).toFixed(1)}%</span></div>
      <div><b>光照方向</b><span>${r.layout.light_direction}</span></div>
      <div><b>画面填充率</b><span>${(r.layout.coverage*100).toFixed(1)}%</span></div>
    </div>
    <div class="note">@ = 主体　~ ^ > * = 光照纹理　. - = 背景细节。改动 seed 或提示词会改变布局。</div>
  </div>`;
}

async function runAdapt(){
  const r = await post('/api/adapt', {prompt: CUR, model: $('#model').value,
    steps: parseInt($('#steps').value)});
  const kept = Object.entries(r.kept_terms).map(([k,v]) =>
    `<tr><td>${k}</td><td>${v.length}</td><td>${esc(v.join(', ') || '—')}</td></tr>`).join('');
  const wr = r.warnings.length
    ? r.warnings.map(w => `<div class="warnbox">${esc(w)}</div>`).join('')
    : '<div class="okbox">无需特殊处理，提示词可直接使用</div>';
  const dr = r.dropped_terms.length
    ? `<div class="warnbox">因 token 上限被裁剪：${esc(r.dropped_terms.join(', '))}</div>` : '';
  $('#adout').innerHTML = `
  <div class="card">
    <h2>${esc(r.model_name)} 适配结果</h2>
    <div class="kv">
      <div><b>Token 估算 / 上限</b><span>${r.token_estimate} / ${r.token_limit}</span></div>
      <div><b>支持负面提示词</b><span>${r.negative_supported ? '是' : '否'}</span></div>
      <div><b>推荐采样器</b><span>${r.recommended.sampler}</span></div>
      <div><b>推荐步数</b><span>${r.recommended.steps}</span></div>
    </div>
    <div class="note">${esc(r.recommended.sampler_note)}</div>
    <h2 style="margin-top:14px">适配后提示词</h2>
    <textarea readonly style="min-height:70px;background:#fafbfc">${esc(r.prompt)}</textarea>
    <h2 style="margin-top:14px">词表保留情况</h2>
    <table class="mini"><thead><tr><th>维度</th><th>词数</th><th>内容</th></tr></thead><tbody>${kept}</tbody></table>
    <h2 style="margin-top:14px">提示与警告</h2>${wr}${dr}
  </div>`;
}
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import uvicorn
    print(f"PromptStudio Web UI → http://127.0.0.1:{PORT}")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
