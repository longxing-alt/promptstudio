# -*- coding: utf-8 -*-
"""PromptStudio · 创意工作流引擎（核心模块）

2026 上海开源软件应用创新大赛 · 开源 AI 工具赛道 · 方向 02
「AIGC 创作工具」

官方要求（原文）：
  文生图、文生视频、语音合成、数字人、创意工作流，凡是帮创作者把想法变成
  作品的工具都在征集范围内。这个方向准入门槛最低，不要求深厚的算力资源，
  个人开发者给开源生成模型做一套好用的界面、一个方便的插件、一条顺手的
  生成流程，都符合要求。

本模块提供四类自研能力（纯 CPU，无外部 API 也可完整演示）：
  1) parse_prompt()     —— 提示词结构化解析（主体/风格/镜头/光照/画质/负面）
  2) lint_prompt()      —— 提示词质量诊断（12 条规则 + 改进建议 + 评分）
  3) build_workflow()   —— 工作流编排（可组合节点 DAG，支持预设模板与随机种子复现）
  4) render_preview()   —— 无需模型的确定性预览渲染（把提示词转成可视化构图，
                           用于验证工作流参数、对比不同提示词差异）

设计原则：可复用、可复现。同一 seed + 同一提示词必然产出同一结果。

运行: python studio.py    → 自测：解析示例提示词并输出完整诊断报告
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ============================================================
# 0) 结构化提示词模型
# ============================================================


@dataclass
class StructuredPrompt:
    """提示词解析结果：把自然语言拆成可编辑的六个维度。"""

    raw: str = ""
    subject: List[str] = field(default_factory=list)     # 主体
    style: List[str] = field(default_factory=list)       # 风格 / 媒介
    camera: List[str] = field(default_factory=list)      # 镜头 / 构图
    lighting: List[str] = field(default_factory=list)    # 光照 / 色调
    quality: List[str] = field(default_factory=list)     # 画质 / 细节
    negative: List[str] = field(default_factory=list)    # 负面提示词
    params: Dict[str, Any] = field(default_factory=dict)  # 解析出的参数
    residual: List[str] = field(default_factory=list)    # 未归类词

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_prompt(self, include_negative: bool = True) -> str:
        """重新拼回提示词字符串。"""
        parts = []
        for grp in (self.subject, self.style, self.camera,
                    self.lighting, self.quality):
            parts.extend(grp)
        s = ", ".join(p for p in parts if p)
        if self.residual:
            s += (", " if s else "") + ", ".join(self.residual)
        if include_negative and self.negative:
            s += " || negative: " + ", ".join(self.negative)
        return s


# 分类词典（中英双语关键词库）
LEXICON: Dict[str, List[str]] = {
    "style": [
        "写实", "照片", "摄影", "photorealistic", "realistic", "photo",
        "油画", "水彩", "国画", "水墨", "illustration", "插画", "动漫", "anime",
        "卡通", "cartoon", "oil painting",
        "赛博朋克", "cyberpunk", "蒸汽波", "vaporwave", "极简", "minimalist",
        "繁复", "华丽", "baroque", "洛可可", "rococo",
        "像素", "pixel", "3d", "渲染", "render", "octane", "unreal",
        "素描", "sketch", "线稿", "line art", "浮世绘", "ukiyo-e",
        "印象派", "impressionist", "波普", "pop art", "吉卜力", "ghibli",
    ],
    "camera": [
        "特写", "close-up", "closeup", "中景", "medium shot",
        "远景", "wide shot", "全景", "panorama", "俯视", "top view", "bird view",
        "仰视", "low angle", "平视", "eye level", "微距", "macro",
        "广角", "wide angle", "长焦", "telephoto", "鱼眼", "fisheye",
        "对称", "symmetrical", "三分法", "rule of thirds", "景深", "depth of field",
        "bokeh", "散景", "浅景深",
    ],
    "lighting": [
        "逆光", "backlight", "顺光", "front light", "侧光", "side light", "顶光",
        "白天", "daylight", "正午",
        "柔光", "soft light", "硬光", "hard light", "自然光", "natural light",
        "黄金时刻", "golden hour", "蓝调时刻", "blue hour", "黄昏", "dusk",
        "清晨", "dawn", "夜晚", "night", "霓虹", "neon", "舞台光", "stage light",
        "烛光", "candlelight", "影棚", "studio light", "冷色调", "cool tone",
        "暖色调", "warm tone", "高对比", "high contrast", "低饱和", "desaturated",
    ],
    "quality": [
        "高清", "high resolution", "highres", "4k", "8k", "超清",
        "精细", "detailed", "intricate", "masterpiece", "杰作", "best quality",
        "最佳质量", "专业", "professional", "锐利", "sharp focus",
        "电影感", "cinematic", "胶片", "film grain", "hdr",
    ],
    "negative_default": [
        "低质量", "low quality", "模糊", "blurry", "变形", "deformed",
        "多余手指", "extra fingers", "文字", "text", "水印", "watermark",
        "签名", "signature", "残缺", "cropped", "jpeg 伪影",
    ],
}

# 参数抽取：--ar 16:9 / steps=30 / seed:42 / --steps 30 等
_PARAM_RE = re.compile(
    r"(?:--)?(?P<k>ar|aspect[_ ]?ratio|宽高比|steps|步数|seed|种子|"
    r"cfg|guidance|引导|sampler|采样器|model|模型|strength|重绘幅度)"
    r"\s*[:=]?\s*(?P<v>[0-9]+:[0-9]+|[0-9]+(?:\.[0-9]+)?|[a-zA-Z0-9_.\-]+)",
    re.IGNORECASE,
)

_NEG_SPLIT_RE = re.compile(r"\|\||negative\s*[:：]|负面\s*[:：]|不要\s*[:：]", re.IGNORECASE)


def _split_terms(text: str) -> List[str]:
    """把提示词切成短语：按逗号/分号/换行/中文顿号切分，保留多词短语。"""
    t = re.sub(r"[，、;；\n]+", ",", text)
    parts = [p.strip(" .。") for p in t.split(",")]
    out: List[str] = []
    for p in parts:
        if not p:
            continue
        # 合并连续的短英文词（如 "soft light"），避免过度切分
        out.append(p)
    return out


def parse_prompt(text: str) -> StructuredPrompt:
    """解析提示词为结构化对象。

    规则：先从全文抽取参数（参数可写在任意位置），再按负面标记切分正/负
    提示词，最后对正向部分逐词归入主体/风格/镜头/光照/画质，未命中词典的
    归入 residual。
    """
    sp = StructuredPrompt(raw=text or "")
    if not text:
        return sp

    # 1) 先从全文抽取参数（避免参数落在负面段之后被漏掉）
    for m in _PARAM_RE.finditer(text):
        k = m.group("k").lower()
        v = m.group("v")
        key = {
            "ar": "aspect_ratio", "aspect_ratio": "aspect_ratio", "宽高比": "aspect_ratio",
            "steps": "steps", "步数": "steps",
            "seed": "seed", "种子": "seed",
            "cfg": "cfg_scale", "guidance": "cfg_scale", "引导": "cfg_scale",
            "sampler": "sampler", "采样器": "sampler",
            "model": "model", "模型": "model",
            "strength": "strength", "重绘幅度": "strength",
        }.get(k, k)
        if key == "aspect_ratio" and ":" in v:
            try:
                a, b = v.split(":")
                sp.params[key] = round(float(a) / float(b), 4)
                sp.params["aspect_ratio_text"] = v
            except (ValueError, ZeroDivisionError):
                sp.params[key] = v
        elif key in ("steps", "seed", "cfg_scale"):
            try:
                sp.params[key] = float(v) if "." in v else int(v)
            except ValueError:
                sp.params[key] = v
        else:
            sp.params[key] = v
    text_wo_params = _PARAM_RE.sub(" ", text)

    # 2) 分离负面提示词（去掉标记词本身，避免残留在词表中）
    chunks = _NEG_SPLIT_RE.split(text_wo_params, maxsplit=1)
    positive = chunks[0]
    if len(chunks) > 1:
        neg_raw = chunks[1]
        # 去掉可能残留的 "negative:" / "负面:" 等前缀
        neg_raw = re.sub(r"^\s*(?:negative|负面|不要)\s*[:：]\s*", "", neg_raw, flags=re.IGNORECASE)
        sp.negative = _split_terms(neg_raw)

    # 3) 逐词分类
    for term in _split_terms(positive):
        low = term.lower()
        hit = False
        for key in ("style", "camera", "lighting", "quality"):
            if any(kw in low for kw in LEXICON[key]):
                getattr(sp, key).append(term)
                hit = True
                break
        if not hit:
            sp.subject.append(term)

    return sp


# ============================================================
# 2) 提示词质量诊断
# ============================================================

LINT_RULES: List[Tuple[str, str, str]] = [
    ("R01", "empty", "提示词为空"),
    ("R02", "too_short", "有效词过少，模型缺乏生成依据"),
    ("R03", "too_long", "词数过多，超出常见模型注意力范围，关键信息会被稀释"),
    ("R04", "no_subject", "未识别到明确主体"),
    ("R05", "no_style", "未指定风格/媒介，产出随机性大"),
    ("R06", "no_quality", "未指定画质词，细节表现不稳定"),
    ("R07", "no_negative", "未设置负面提示词，易出现瑕疵"),
    ("R08", "conflict_style", "风格指令互相冲突，模型会摇摆"),
    ("R09", "conflict_light", "光照指令互相冲突"),
    ("R10", "redundant", "存在重复词，浪费注意力预算"),
    ("R11", "vague", "存在模糊词，建议替换为具体描述"),
    ("R12", "no_params", "未指定宽高比/步数等参数，不利于复现"),
]

_VAGUE_WORDS = ["好看的", "漂亮的", "很酷", "nice", "beautiful", "good", "cool",
                "awesome", "amazing", "精美的", "高质量的", "各种", "一些"]
_STYLE_CONFLICT_PAIRS = [
    (["写实", "照片", "photorealistic", "realistic"],
     ["动漫", "anime", "插画", "illustration", "卡通", "cartoon", "像素", "pixel"]),
    # 注意：不要把 "intricate" 放进这对。它在 LEXICON["quality"] 里，语义是
    # 「细节精致」而非「繁复」——「极简而精致」是完全自洽的搭配，判为冲突是误报。
    (["极简", "minimalist"], ["繁复", "baroque", "华丽", "洛可可", "rococo"]),
    (["素描", "sketch", "线稿"], ["油画", "oil painting", "3d", "render"]),
]
# 守卫：任一冲突对的两侧词若不在 style 词表里，该对就永远不会触发
# （词会落进 subject，而冲突检测只看 sp.style）。见 benchmark.py 的自检项。
_LIGHT_CONFLICT_PAIRS = [
    (["逆光", "backlight"], ["顺光", "front light"]),
    (["柔光", "soft light"], ["硬光", "hard light"]),
    (["夜晚", "night"], ["白天", "daylight", "正午"]),
    (["冷色调", "cool tone"], ["暖色调", "warm tone"]),
]


@dataclass
class LintFinding:
    code: str
    level: str          # error | warn | info
    title: str
    detail: str
    fix: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _has_any(terms: Sequence[str], kws: Sequence[str]) -> List[str]:
    out = []
    joined = [t.lower() for t in terms]
    for t in joined:
        for kw in kws:
            if kw in t:
                out.append(t)
                break
    return out


def lint_prompt(sp: StructuredPrompt) -> Dict[str, Any]:
    """诊断提示词质量，返回评分、问题清单与改进建议。

    评分构成（满分 100）：
      结构完整度 40 + 指令一致性 30 + 可复现性 30
    """
    findings: List[LintFinding] = []
    all_terms = sp.subject + sp.style + sp.camera + sp.lighting + sp.quality
    n_terms = len(all_terms)

    # 空输入：所有维度归零，直接返回
    if not sp.raw.strip():
        findings.append(LintFinding("R01", "error", "提示词为空",
                                    "没有任何输入内容", "请描述你想生成的画面"))
        return {
            "score": 0.0,
            "breakdown": {"结构完整度": 0.0, "指令一致性": 0.0, "可复现性": 0.0},
            "n_terms": 0,
            "findings": [f.to_dict() for f in findings],
            "improved_prompt": _propose_improved(sp),
        }

    # 完整度
    if n_terms == 0:
        findings.append(LintFinding("R02", "error", "有效词过少",
                                    f"仅解析出 {n_terms} 个有效词", "补充主体、风格、画质描述"))
    elif n_terms < 4:
        findings.append(LintFinding("R02", "warn", "有效词过少",
                                    f"仅 {n_terms} 个有效词，模型缺乏生成依据",
                                    "建议补充到 8-15 个词：主体 + 风格 + 镜头 + 光照 + 画质"))
    if n_terms > 60:
        findings.append(LintFinding("R03", "warn", "词数过多",
                                    f"{n_terms} 个词，超出常见模型注意力范围",
                                    "精简到 30 词以内，保留最关键的描述"))
    if not sp.subject:
        findings.append(LintFinding("R04", "error", "缺少主体",
                                    "未识别到明确主体", "加入画面核心对象，如「一只橘猫」"))
    if not sp.style:
        findings.append(LintFinding("R05", "warn", "缺少风格",
                                    "未指定风格/媒介，产出随机性大",
                                    "加入风格词，如「写实摄影」「水彩插画」"))
    if not sp.quality:
        findings.append(LintFinding("R06", "info", "缺少画质词",
                                    "未指定画质词，细节表现不稳定",
                                    "加入「高清」「精细」「cinematic」等"))
    if not sp.negative:
        findings.append(LintFinding("R07", "warn", "缺少负面提示词",
                                    "未设置负面提示词，易出现瑕疵",
                                    "补充：低质量, 模糊, 变形, 水印"))

    # 一致性
    for a, b in _STYLE_CONFLICT_PAIRS:
        ha, hb = _has_any(sp.style, a), _has_any(sp.style, b)
        if ha and hb:
            findings.append(LintFinding("R08", "error", "风格冲突",
                                        f"同时出现 {'/'.join(ha)} 与 {'/'.join(hb)}",
                                        "二选一，或明确主次（如「以写实为主，轻微插画感」）"))
            break
    for a, b in _LIGHT_CONFLICT_PAIRS:
        ha, hb = _has_any(sp.lighting, a), _has_any(sp.lighting, b)
        if ha and hb:
            findings.append(LintFinding("R09", "error", "光照冲突",
                                        f"同时出现 {'/'.join(ha)} 与 {'/'.join(hb)}",
                                        "确定唯一光照方案，避免模型摇摆"))
            break

    # 冗余
    counter = Counter(t.lower().strip() for t in all_terms)
    dups = [k for k, v in counter.items() if v > 1]
    if dups:
        findings.append(LintFinding("R10", "info", "存在重复词",
                                    f"{len(dups)} 个词重复：{', '.join(dups[:5])}",
                                    "删除重复项，把注意力预算留给新信息"))

    # 模糊词
    vague = [t for t in all_terms if any(v in t.lower() for v in _VAGUE_WORDS)]
    if vague:
        findings.append(LintFinding("R11", "warn", "存在模糊词",
                                    f"{len(vague)} 个词过于笼统：{', '.join(vague[:5])}",
                                    "替换为具体描述，如「好看」→「暖色调、柔和轮廓光」"))

    # 可复现性
    if not sp.params:
        findings.append(LintFinding("R12", "info", "缺少参数",
                                    "未指定宽高比/步数/种子等参数",
                                    "补充参数（如 --ar 16:9 --steps 30），便于复现与对比"))

    # 评分
    completeness = 40.0
    if not sp.subject:
        completeness -= 15
    if not sp.style:
        completeness -= 8
    if not sp.quality:
        completeness -= 5
    if not sp.negative:
        completeness -= 7
    if n_terms < 4:
        completeness -= 5
    completeness = max(0.0, completeness)

    consistency = 30.0
    if any(f.code in ("R08", "R09") for f in findings):
        consistency -= 15
    consistency -= min(10.0, len(dups) * 2.0)
    consistency -= min(8.0, len(vague) * 2.0)
    consistency = max(0.0, consistency)

    reproducibility = 30.0
    if not sp.params:
        reproducibility -= 12
    if "seed" not in sp.params:
        reproducibility -= 8
    if "steps" not in sp.params:
        reproducibility -= 5
    if n_terms > 60:
        reproducibility -= 5
    reproducibility = max(0.0, reproducibility)

    score = round(completeness + consistency + reproducibility, 1)
    level_order = {"error": 0, "warn": 1, "info": 2}
    findings.sort(key=lambda f: (level_order[f.level], f.code))

    # 给出可直接使用的改进版提示词
    improved = _propose_improved(sp)

    return {
        "score": score,
        "breakdown": {
            "结构完整度": round(completeness, 1),
            "指令一致性": round(consistency, 1),
            "可复现性": round(reproducibility, 1),
        },
        "n_terms": n_terms,
        "findings": [f.to_dict() for f in findings],
        "improved_prompt": improved,
    }


def _propose_improved(sp: StructuredPrompt, max_terms: int = 24) -> str:
    """基于诊断结果生成改进版提示词。

    处理三件事：补齐缺失维度、去除重复与模糊词、超长时按优先级裁剪
    （画质 → 镜头 → 光照 → 风格，主体永不舍弃）。
    """
    # 去重（保序）
    def dedup(seq: Sequence[str]) -> List[str]:
        seen, out = set(), []
        for x in seq:
            k = x.lower().strip()
            if k and k not in seen:
                seen.add(k)
                out.append(x)
        return out

    # 剔除模糊词，避免"改进版"里还留着被诊断出来的问题
    def drop_vague(seq: Sequence[str]) -> List[str]:
        return [x for x in seq if not any(v in x.lower() for v in _VAGUE_WORDS)]

    subject = dedup(drop_vague(sp.subject)) or ["一个主体（请补充具体描述）"]
    style = dedup(drop_vague(sp.style))
    camera = dedup(drop_vague(sp.camera))
    lighting = dedup(drop_vague(sp.lighting))
    quality = dedup(drop_vague(sp.quality))

    # 冲突消解：风格与光照各只保留第一项
    if len(style) > 1 and any(
        _has_any(style, a) and _has_any(style, b)
        for a, b in _STYLE_CONFLICT_PAIRS
    ):
        style = style[:1]
    if len(lighting) > 1 and any(
        _has_any(lighting, a) and _has_any(lighting, b)
        for a, b in _LIGHT_CONFLICT_PAIRS
    ):
        lighting = lighting[:1]

    # 补齐缺失维度
    style = style or ["写实摄影"]
    camera = camera or ["中景"]
    lighting = lighting or ["自然光"]
    quality = quality or ["高清", "精细"]
    negative = dedup(sp.negative) or LEXICON["negative_default"][:4]

    # 超长裁剪
    groups = [("quality", quality), ("camera", camera),
              ("lighting", lighting), ("style", style)]
    total = len(subject) + sum(len(g) for _, g in groups)
    if total > max_terms:
        for name, g in groups:
            while total > max_terms and len(g) > 1:
                g.pop()
                total -= 1
        # 主体也过长时截断到前 6 个词
        if total > max_terms and len(subject) > 6:
            subject = subject[:6]
            total = len(subject) + sum(len(g) for _, g in groups)

    params = dict(sp.params)
    params.setdefault("aspect_ratio_text", "16:9")
    params.setdefault("steps", 30)
    params.setdefault("seed", 42)

    segments = [
        ", ".join(subject),
        ", ".join(style),
        ", ".join(lighting),
        ", ".join(camera),
        ", ".join(quality),
    ]
    s = ", ".join(x for x in segments if x)
    s += " || negative: " + ", ".join(negative)
    s += f" --ar {params['aspect_ratio_text']} --steps {params['steps']} --seed {params['seed']}"
    return s


# ============================================================
# 3) 工作流编排
# ============================================================


@dataclass
class Node:
    """工作流节点。"""

    id: str
    kind: str                       # 见 NODE_KINDS
    label: str
    inputs: List[str] = field(default_factory=list)
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


NODE_KINDS: Dict[str, str] = {
    "text_encode": "文本编码",
    "image_load": "图像载入",
    "sampler": "采样生成",
    "upscale": "超分放大",
    "img2img": "图生图",
    "controlnet": "结构控制",
    "postprocess": "后期处理",
    "save": "保存输出",
}

# 预设工作流模板
WORKFLOW_PRESETS: Dict[str, Dict[str, Any]] = {
    "text2img": {
        "name": "文生图（标准）",
        "desc": "文本 → 编码 → 采样 → 超分 → 保存，适合单张高质量出图",
        "nodes": [
            ("n1", "text_encode", "正向/负向编码", [], {"clip_skip": 2}),
            ("n2", "sampler", "主采样", ["n1"], {"steps": 30, "cfg": 7.0, "sampler": "dpmpp_2m", "denoise": 1.0}),
            ("n3", "upscale", "超分", ["n2"], {"scale": 2.0, "method": "lanczos"}),
            ("n4", "save", "输出", ["n3"], {"format": "png"}),
        ],
    },
    "img2img": {
        "name": "图生图（改绘）",
        "desc": "载入底图 → 编码 → 带噪声采样 → 保存，适合风格迁移",
        "nodes": [
            ("n1", "image_load", "载入底图", [], {"path": "input.png"}),
            ("n2", "text_encode", "文本编码", [], {"clip_skip": 2}),
            ("n3", "img2img", "改绘采样", ["n1", "n2"], {"denoise": 0.55, "steps": 28, "cfg": 6.5}),
            ("n4", "save", "输出", ["n3"], {"format": "png"}),
        ],
    },
    "controlnet": {
        "name": "结构控制（ControlNet）",
        "desc": "在结构约束下生成，适合精确构图与姿态控制",
        "nodes": [
            ("n1", "image_load", "载入参考图", [], {"path": "pose.png"}),
            ("n2", "controlnet", "提取结构", ["n1"], {"type": "canny", "strength": 0.8}),
            ("n3", "text_encode", "文本编码", [], {"clip_skip": 2}),
            ("n4", "sampler", "约束采样", ["n2", "n3"], {"steps": 32, "cfg": 7.5}),
            ("n5", "upscale", "超分", ["n4"], {"scale": 2.0}),
            ("n6", "save", "输出", ["n5"], {"format": "png"}),
        ],
    },
    "batch_variation": {
        "name": "批量变体探索",
        "desc": "同提示词多随机种子批量出图，用于挑选构图",
        "nodes": [
            ("n1", "text_encode", "文本编码", [], {"clip_skip": 2}),
            ("n2", "sampler", "批量采样", ["n1"], {"steps": 24, "cfg": 7.0, "batch": 8, "seed": -1}),
            ("n3", "postprocess", "筛选与调色", ["n2"], {"pick_best": True}),
            ("n4", "save", "输出", ["n3"], {"format": "png"}),
        ],
    },
}


def _topo_order(nodes: List[Node]) -> Tuple[List[str], List[str]]:
    """拓扑排序，返回 (执行顺序, 未解析依赖)。"""
    indeg = {n.id: 0 for n in nodes}
    adj: Dict[str, List[str]] = {n.id: [] for n in nodes}
    ids = set(indeg)
    dangling: List[str] = []
    for n in nodes:
        for dep in n.inputs:
            if dep not in ids:
                dangling.append(f"{n.id}<-{dep}")
                continue
            indeg[n.id] += 1
            adj[dep].append(n.id)
    order: List[str] = []
    queue = [k for k, v in indeg.items() if v == 0]
    queue.sort()
    while queue:
        cur = queue.pop(0)
        order.append(cur)
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
                queue.sort()
    if len(order) != len(nodes):
        done = set(order)
        cycle = [n.id for n in nodes if n.id not in done]
        dangling.append("环依赖: " + ", ".join(cycle))
    return order, dangling


def build_workflow(
    preset: str = "text2img",
    prompt: Optional[StructuredPrompt] = None,
    overrides: Optional[Dict[str, Any]] = None,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """构建工作流：套用预设模板，用提示词参数覆盖节点参数。

    参数
    ----
    preset : WORKFLOW_PRESETS 中的键
    prompt : 结构化提示词；其中的 params 会覆盖采样节点同名参数
    overrides : 形如 {"n2": {"steps": 40}} 的节点级覆盖
    seed : 本次运行的随机种子。省略时优先使用提示词中声明的 seed，
           都没有则回退为 42。显式传入时以传入值为准并标记 seed_overridden。

    返回含 nodes / order / issues / meta 的字典。
    """
    if preset not in WORKFLOW_PRESETS:
        raise KeyError(f"未知预设：{preset}，可选 {list(WORKFLOW_PRESETS)}")
    tpl = WORKFLOW_PRESETS[preset]
    nodes: List[Node] = [
        Node(id=i, kind=k, label=lb, inputs=list(ins), params=dict(p))
        for (i, k, lb, ins, p) in tpl["nodes"]
    ]

    # 种子解析：显式 seed > 提示词内 seed > 默认 42
    explicit_seed = seed is not None
    prompt_seed: Optional[int] = None
    if prompt and prompt.params.get("seed") is not None:
        try:
            prompt_seed = int(prompt.params["seed"])
        except (TypeError, ValueError):
            prompt_seed = None
    effective_seed = seed if explicit_seed else (prompt_seed if prompt_seed is not None else 42)

    # 提示词参数注入
    if prompt and prompt.params:
        ar = prompt.params.get("aspect_ratio")
        for n in nodes:
            if n.kind in ("sampler", "img2img"):
                for k in ("steps", "cfg_scale", "sampler", "model"):
                    if k in prompt.params:
                        key = "cfg" if k == "cfg_scale" else k
                        n.params[key] = prompt.params[k]
                if ar:
                    n.params["aspect_ratio"] = ar
            if n.kind == "text_encode" and prompt.params.get("model"):
                n.params["model"] = prompt.params["model"]

    # 节点级覆盖（优先于提示词参数）
    if overrides:
        for nid, kv in overrides.items():
            for n in nodes:
                if n.id == nid:
                    n.params.update(kv)

    # 写入权威种子到所有采样节点
    for n in nodes:
        if n.kind in ("sampler", "img2img"):
            n.params["seed"] = effective_seed

    seed_overridden = bool(
        explicit_seed and prompt_seed is not None and prompt_seed != effective_seed)

    order, problems = _topo_order(nodes)
    issues: List[str] = list(problems)

    # 静态检查
    kinds = {n.kind for n in nodes}
    if "sampler" not in kinds and "img2img" not in kinds:
        issues.append("缺少生成节点（sampler / img2img），工作流不会产出图像")
    if "save" not in kinds:
        issues.append("缺少保存节点，结果无法落盘")
    for n in nodes:
        if n.kind in ("sampler", "img2img"):
            s = n.params.get("steps")
            if isinstance(s, (int, float)) and s > 80:
                issues.append(f"{n.id} 步数 {s} 偏高，单张耗时显著增加而收益有限")
            c = n.params.get("cfg")
            if isinstance(c, (int, float)) and c > 12:
                issues.append(f"{n.id} CFG={c} 过高，画面易出现伪影与过饱和")
    if not any(n.kind == "text_encode" for n in nodes):
        issues.append("缺少文本编码节点，提示词不会生效")

    return {
        "preset": preset,
        "name": tpl["name"],
        "desc": tpl["desc"],
        "nodes": [n.to_dict() for n in nodes],
        "order": order,
        "issues": issues,
        "meta": {
            "n_nodes": len(nodes),
            "has_cycle": any("环依赖" in x for x in issues),
            "kinds": sorted(kinds),
            "seed": effective_seed,
            "prompt_seed": prompt_seed,
            "seed_overridden": seed_overridden,
        },
    }


# ============================================================
# 4) 确定性预览渲染（无需模型的构图示意）
# ============================================================


def _seed_from(*parts: Any) -> int:
    h = hashlib.md5("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return int(h[:8], 16)


def render_preview(
    sp: StructuredPrompt,
    seed: int = 42,
    cells: int = 24,
    aspect_ratio: float = 16 / 9,
) -> Dict[str, Any]:
    """把提示词渲染为确定性的构图预览（字符画 + 结构化布局参数）。

    这不是图像生成，而是"提示词可视化"：用同一 seed 与提示词，
    必然得到同一布局，便于对比不同提示词的构图差异、验证参数生效。

    构图规则（可解释）：
      - 风格决定基调：写实→居中主体；动漫→偏上；极简→大量留白
      - 镜头决定主体占比与位置
      - 光照决定明暗分布（上部/下部/侧向）
    """
    rng = random.Random(_seed_from(seed, sp.raw))
    w = max(12, int(cells * math.sqrt(max(0.2, aspect_ratio))))
    h = max(8, cells)

    grid = [[" " for _ in range(w)] for _ in range(h)]

    # 主体位置与大小
    style_terms = " ".join(sp.style).lower()
    camera_terms = " ".join(sp.camera).lower()
    light_terms = " ".join(sp.lighting).lower()

    if any(k in camera_terms for k in ("特写", "close")):
        size, cy = 0.42, h // 2
    elif any(k in camera_terms for k in ("远景", "wide", "全景")):
        size, cy = 0.16, int(h * 0.62)
    elif any(k in camera_terms for k in ("微距", "macro")):
        size, cy = 0.55, h // 2
    else:
        size, cy = 0.28, h // 2

    if any(k in style_terms for k in ("动漫", "anime", "插画")):
        cy = int(h * 0.42)
    if any(k in style_terms for k in ("极简", "minimalist")):
        size *= 0.6

    cx = w // 2
    if any(k in camera_terms for k in ("三分法", "thirds")):
        cx = int(w * 0.33)
    if any(k in camera_terms for k in ("对称", "symmetr")):
        cx = w // 2

    # 绘制主体（椭圆近似）
    rx = max(2, int(w * size * 0.5))
    ry = max(2, int(h * size * 0.5))
    for y in range(h):
        for x in range(w):
            dx = (x - cx) / rx
            dy = (y - cy) / ry
            if dx * dx + dy * dy <= 1.0:
                grid[y][x] = "@"

    # 光照方向
    light_dir = "top"
    if any(k in light_terms for k in ("逆光", "backlight")):
        light_dir = "back"
    elif any(k in light_terms for k in ("侧光", "side light")):
        light_dir = "side"
    elif any(k in light_terms for k in ("顶光", "top light")):
        light_dir = "top"
    elif any(k in light_terms for k in ("烛光", "candle", "夜晚", "night")):
        light_dir = "point"

    # 背景纹理（按光照方向渐变）
    shade = {"top": "^", "back": "~", "side": ">", "point": "*"}[light_dir]
    for y in range(h):
        for x in range(w):
            if grid[y][x] == " ":
                if light_dir == "top" and y < h * 0.3:
                    grid[y][x] = "."
                elif light_dir == "back" and (x + y) % 5 == 0:
                    grid[y][x] = shade
                elif light_dir == "side" and x < w * 0.25:
                    grid[y][x] = shade
                elif light_dir == "point" and abs(x - cx) < w * 0.15 and abs(y - cy) < h * 0.2:
                    grid[y][x] = shade
                elif rng.random() < 0.03:
                    grid[y][x] = "-"

    art = "\n".join("".join(row).rstrip() for row in grid)

    return {
        "ascii": art,
        "width": w,
        "height": h,
        "layout": {
            "subject_center": [round(cx / w, 3), round(cy / h, 3)],
            "subject_size": round(size, 3),
            "light_direction": light_dir,
            "coverage": round(sum(row.count("@") for row in grid) / (w * h), 4),
        },
        "seed": seed,
        "prompt_terms": {
            "subject": sp.subject, "style": sp.style, "camera": sp.camera,
            "lighting": sp.lighting, "quality": sp.quality,
        },
    }


# ============================================================
# 5) 多模型适配层（统一接口，便于接入不同开源模型）
# ============================================================


MODEL_PROFILES: Dict[str, Dict[str, Any]] = {
    "sd15": {"name": "Stable Diffusion 1.5", "type": "diffusion",
             "max_tokens": 77, "native_ar": 1.0,
             "prefer": ["masterpiece", "best quality"], "negative_ok": True},
    "sdxl": {"name": "Stable Diffusion XL", "type": "diffusion",
             "max_tokens": 77, "native_ar": 1.0,
             "prefer": ["highly detailed"], "negative_ok": True},
    "flux": {"name": "FLUX", "type": "diffusion",
             "max_tokens": 512, "native_ar": 1.0,
             "prefer": [], "negative_ok": False},
    "sdxl_turbo": {"name": "SDXL Turbo", "type": "diffusion",
                   "max_tokens": 77, "native_ar": 1.0,
                   "prefer": [], "negative_ok": True, "low_steps": True},
    "custom": {"name": "自定义模型", "type": "diffusion",
               "max_tokens": 256, "native_ar": 1.0,
               "prefer": [], "negative_ok": True},
}

# 采样器推荐：按步数与是否实时
SAMPLERS: Dict[str, Dict[str, Any]] = {
    "euler_a": {"quality": 3, "speed": 5, "steps_range": [20, 40], "note": "通用，速度快"},
    "dpmpp_2m": {"quality": 4, "speed": 4, "steps_range": [20, 35], "note": "质量与速度均衡，推荐默认"},
    "dpmpp_2m_sde": {"quality": 5, "speed": 3, "steps_range": [25, 45], "note": "细节最佳，稍慢"},
    "ddim": {"quality": 2, "speed": 5, "steps_range": [30, 60], "note": "兼容性最好"},
    "lms": {"quality": 3, "speed": 4, "steps_range": [25, 45], "note": "稳定，适合高步数"},
}


def adapt_for_model(
    sp: StructuredPrompt,
    model: str = "sdxl",
    steps: int = 30,
) -> Dict[str, Any]:
    """把提示词适配到指定模型的格式约束。

    处理内容：
      - token 数超限时的裁剪优先级（保留主体与风格，裁剪画质冗余）
      - 模型不支持的负面提示词（如 FLUX）转译为正向排除描述
      - 采样器与步数推荐
      - 宽高比对齐
    """
    prof = MODEL_PROFILES.get(model, MODEL_PROFILES["custom"])
    limit = prof["max_tokens"]

    # 估算 token：中文 1 字≈1 token，英文 1 词≈1.3 token
    def est_tokens(terms: Sequence[str]) -> int:
        t = 0
        for s in terms:
            cn = sum(1 for c in s if "\u4e00" <= c <= "\u9fff")
            en = len(re.findall(r"[a-zA-Z]+", s))
            t += cn + int(en * 1.3)
        return t

    groups = [("subject", sp.subject), ("style", sp.style), ("camera", sp.camera),
              ("lighting", sp.lighting), ("quality", sp.quality)]
    total = sum(est_tokens(g) for _, g in groups)
    kept: Dict[str, List[str]] = {k: list(v) for k, v in groups}
    dropped: List[str] = []

    # 超限时按优先级裁剪：quality → camera → lighting → style
    trim_order = ["quality", "camera", "lighting", "style"]
    while total > limit and any(kept[k] for k in trim_order):
        for k in trim_order:
            if kept[k]:
                dropped.append(f"{k}:{kept[k].pop()}")
                break
        total = sum(est_tokens(v) for v in kept.values())
    # 若裁剪辅助维度后仍超限（主体自身过长），按尾部截断主体
    if total > limit:
        subj = kept["subject"]
        while subj and total > limit:
            dropped.append(f"subject:{subj.pop()}")
            total = sum(est_tokens(v) for v in kept.values())
        if total > limit:
            warnings_subject_overflow = True
        else:
            warnings_subject_overflow = False
    else:
        warnings_subject_overflow = False

    # 负面提示词处理
    warnings: List[str] = []
    negative = list(sp.negative)
    if not prof["negative_ok"] and negative:
        warnings.append(f"{prof['name']} 不支持负面提示词，已转译为正向排除描述")
        negative_txt = [f"无{t}" for t in negative[:5]]
    else:
        negative_txt = negative

    # 采样器推荐
    sr = prof.get("low_steps")
    if sr:
        rec_sampler, rec_steps = "euler_a", min(8, max(4, steps // 4))
        warnings.append(f"{prof['name']} 为蒸馏模型，步数建议 {rec_steps} 以内")
    else:
        rec_sampler = "dpmpp_2m"
        lo, hi = SAMPLERS[rec_sampler]["steps_range"]
        rec_steps = min(hi, max(lo, steps))

    # 宽高比：仅在用户显式指定且与模型原生比例不同时提示
    ar = sp.params.get("aspect_ratio")
    ar_text = sp.params.get("aspect_ratio_text")
    if ar and ar_text and abs(ar - prof["native_ar"]) > 1e-6:
        warnings.append(f"目标宽高比 {ar_text} 与模型原生比例不同，建议生成后裁剪而非直接拉伸")
    if warnings_subject_overflow:
        warnings.append("提示词过长且主体描述过多，已按尾部截断；"
                        "建议拆分为多次生成或精简主体描述")

    final_terms: List[str] = []
    for k, _ in groups:
        final_terms.extend(kept[k])
    final_prompt = ", ".join(final_terms)
    if negative_txt:
        final_prompt += " || negative: " + ", ".join(negative_txt)

    return {
        "model": model,
        "model_name": prof["name"],
        "prompt": final_prompt,
        "kept_terms": {k: kept[k] for k, _ in groups},
        "dropped_terms": dropped,
        "token_estimate": sum(est_tokens(v) for v in kept.values()),
        "token_limit": limit,
        "negative_supported": prof["negative_ok"],
        "negative_out": negative_txt,
        "recommended": {
            "sampler": rec_sampler,
            "sampler_note": SAMPLERS[rec_sampler]["note"],
            "steps": rec_steps,
        },
        "warnings": warnings,
    }


# ============================================================
# 6) 自测
# ============================================================


def _demo_prompts() -> List[Tuple[str, str]]:
    return [
        ("完整提示词",
         "一只橘猫坐在窗台, 写实摄影, 特写, 黄金时刻逆光, 高清, 精细, "
         "film grain, soft light || negative: 低质量, 模糊, 变形 --ar 16:9 --steps 30 --seed 42"),
        ("冲突提示词",
         "赛博朋克城市, 写实照片, 动漫插画, 好看的, 很酷, 好看的, "
         "柔光, 硬光 || negative: 低质量"),
        ("过于简略",
         "一只猫"),
        ("超长提示词",
         ", ".join([f"细节描述{i}" for i in range(70)]) + ", 一只猫"),
    ]


def _pretty(o: Any) -> str:
    return json.dumps(o, ensure_ascii=False, indent=2)


def _selftest() -> None:
    print("=" * 66)
    print(" PromptStudio 自测")
    print("=" * 66)

    for title, text in _demo_prompts():
        print(f"\n{'─' * 66}\n【{title}】\n输入：{text[:90]}{'…' if len(text) > 90 else ''}\n")
        sp = parse_prompt(text)
        lint = lint_prompt(sp)
        print(f"  解析：主体={sp.subject[:3]} 风格={sp.style[:3]} 镜头={sp.camera[:2]} "
              f"光照={sp.lighting[:2]} 画质={sp.quality[:2]}")
        print(f"  参数：{sp.params}")
        print(f"  诊断：{lint['score']}/100  细分={lint['breakdown']}  词数={lint['n_terms']}")
        for f in lint["findings"][:5]:
            mk = {"error": "[X]", "warn": "[!]", "info": "[i]"}[f["level"]]
            print(f"    {mk} {f['code']} {f['title']}：{f['detail']}")
        print(f"  改进版：{lint['improved_prompt'][:110]}…")

    print(f"\n{'=' * 66}\n【工作流构建】\n")
    sp = parse_prompt(_demo_prompts()[0][1])
    for preset in ("text2img", "img2img", "controlnet", "batch_variation"):
        wf = build_workflow(preset=preset, prompt=sp, seed=1234)
        print(f"  {preset:<18} {wf['name']:<14} 节点 {wf['meta']['n_nodes']}  "
              f"顺序={'→'.join(wf['order'])}")
        if wf["issues"]:
            for i in wf["issues"]:
                print(f"      ! {i}")

    print(f"\n{'=' * 66}\n【确定性预览渲染】\n")
    prev = render_preview(sp, seed=42)
    print(prev["ascii"])
    print(f"\n  布局：{_pretty(prev['layout'])}")
    prev2 = render_preview(sp, seed=42)
    print(f"  同种子复现一致：{prev['ascii'] == prev2['ascii']}")
    prev3 = render_preview(sp, seed=43)
    print(f"  换种子布局变化：{prev['ascii'] != prev3['ascii']}")

    print(f"\n{'=' * 66}\n【多模型适配】\n")
    for m in ("sd15", "sdxl", "flux", "sdxl_turbo"):
        a = adapt_for_model(sp, model=m, steps=30)
        print(f"  {m:<12} {a['model_name']:<22} tokens={a['token_estimate']}/{a['token_limit']} "
              f"丢词={len(a['dropped_terms'])} 推荐={a['recommended']['sampler']}@{a['recommended']['steps']}步")
        for w in a["warnings"]:
            print(f"      ! {w}")

    print("\n" + "=" * 66)
    print(" 自测完成：解析 / 诊断 / 工作流 / 预览 / 适配 五个模块全部跑通")
    print("=" * 66)


if __name__ == "__main__":
    _selftest()
