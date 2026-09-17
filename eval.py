# -*- coding: utf-8 -*-
"""PromptStudio 自动化评测

运行: python eval.py
"""
import sys

from studio import (
    MODEL_PROFILES,
    WORKFLOW_PRESETS,
    adapt_for_model,
    build_workflow,
    lint_prompt,
    parse_prompt,
    render_preview,
)

PASS = 0
FAIL = 0
DETAILS = []


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [OK]   {name}")
    else:
        FAIL += 1
        print(f"  [FAIL] {name}  {detail}")
    DETAILS.append((name, cond, detail))


def section(t: str) -> None:
    print(f"\n{'─' * 66}\n{t}\n")


GOOD = ("一只橘猫坐在窗台, 写实摄影, 特写, 黄金时刻逆光, 高清, 精细, soft light, "
        "film grain || negative: 低质量, 模糊, 变形 --ar 16:9 --steps 30 --seed 42")
CONFLICT = "赛博朋克城市, 写实照片, 动漫插画, 好看的, 很酷, 好看的, 柔光, 硬光 || negative: 低质量"
SHORT = "一只猫"
LONG = ", ".join(f"细节描述{i}" for i in range(70)) + ", 一只猫"


def test_parse() -> None:
    section("1. 解析模块：维度归类与参数抽取")
    sp = parse_prompt(GOOD)
    check("抽取到主体", len(sp.subject) >= 1, str(sp.subject))
    check("抽取到风格", "写实摄影" in sp.style, str(sp.style))
    check("抽取到镜头", "特写" in sp.camera, str(sp.camera))
    check("抽取到光照", len(sp.lighting) >= 1, str(sp.lighting))
    check("抽取到画质", "高清" in sp.quality, str(sp.quality))
    check("抽取到负面提示词", len(sp.negative) >= 3, str(sp.negative))
    check("负面提示词不含 negative 前缀",
          not any("negative" in n.lower() for n in sp.negative), str(sp.negative))
    check("解析出 aspect_ratio", abs(sp.params.get("aspect_ratio", 0) - 16 / 9) < 1e-3,
          str(sp.params.get("aspect_ratio")))
    check("解析出 steps", sp.params.get("steps") == 30, str(sp.params.get("steps")))
    check("解析出 seed", sp.params.get("seed") == 42, str(sp.params.get("seed")))
    check("参数未污染词表",
          not any("--" in t for t in sp.subject + sp.style + sp.camera),
          str(sp.subject[:3]))
    check("往返拼接保持维度", "写实摄影" in sp.to_prompt())


def test_lint() -> None:
    section("2. 诊断模块：规则触发与评分单调性")
    good = lint_prompt(parse_prompt(GOOD))
    conf = lint_prompt(parse_prompt(CONFLICT))
    short = lint_prompt(parse_prompt(SHORT))
    long_ = lint_prompt(parse_prompt(LONG))

    check("完整提示词得高分（>=90）", good["score"] >= 90, str(good["score"]))
    check("完整提示词无 error 级发现",
          not any(f["level"] == "error" for f in good["findings"]),
          str([f["code"] for f in good["findings"] if f["level"] == "error"]))
    check("冲突提示词检出风格冲突 R08",
          any(f["code"] == "R08" for f in conf["findings"]))
    check("冲突提示词检出光照冲突 R09",
          any(f["code"] == "R09" for f in conf["findings"]))
    check("冲突提示词检出模糊词 R11",
          any(f["code"] == "R11" for f in conf["findings"]))
    check("简略提示词检出词数过少 R02",
          any(f["code"] == "R02" for f in short["findings"]))
    check("简略提示词检出缺风格 R05",
          any(f["code"] == "R05" for f in short["findings"]))
    check("超长提示词检出词数过多 R03",
          any(f["code"] == "R03" for f in long_["findings"]))
    check("评分单调：完整 > 冲突", good["score"] > conf["score"],
          f"{good['score']} vs {conf['score']}")
    check("评分单调：完整 > 简略", good["score"] > short["score"],
          f"{good['score']} vs {short['score']}")
    check("改进版不含冲突风格",
          not ("动漫插画" in conf["improved_prompt"] and "写实照片" in conf["improved_prompt"]),
          conf["improved_prompt"][:80])
    check("改进版剔除模糊词",
          "好看的" not in conf["improved_prompt"], conf["improved_prompt"][:80])
    check("改进版写入可复现参数",
          "--seed" in conf["improved_prompt"] and "--steps" in conf["improved_prompt"])
    check("超长提示词改进版被裁剪",
          len(long_["improved_prompt"]) < len(LONG) * 0.6,
          f"{len(LONG)} -> {len(long_['improved_prompt'])}")
    check("改进版负面提示词单一前缀",
          conf["improved_prompt"].count("negative") == 1,
          str(conf["improved_prompt"].count("negative")))


def test_workflow() -> None:
    section("3. 工作流模块：拓扑正确性与静态检查")
    sp = parse_prompt(GOOD)
    for preset in WORKFLOW_PRESETS:
        wf = build_workflow(preset=preset, prompt=sp, seed=1234)
        check(f"预设 {preset} 无环依赖", not wf["meta"]["has_cycle"], str(wf["issues"]))
        check(f"预设 {preset} 顺序覆盖全部节点",
              set(wf["order"]) == {n["id"] for n in wf["nodes"]},
              f"{wf['order']} vs {[n['id'] for n in wf['nodes']]}")
        check(f"预设 {preset} 无严重问题",
              not any("缺少" in i for i in wf["issues"]), str(wf["issues"]))

    # 拓扑顺序正确：依赖必须先出现
    wf = build_workflow(preset="controlnet", prompt=sp, seed=1)
    nmap = {n["id"]: n for n in wf["nodes"]}
    order_idx = {i: k for k, i in enumerate(wf["order"])}
    dep_ok = all(order_idx[dep] < order_idx[n["id"]]
                 for n in wf["nodes"] for dep in n["inputs"] if dep in order_idx)
    check("依赖先于消费者执行", dep_ok, str(wf["order"]))

    # 参数注入
    wf2 = build_workflow(preset="text2img", prompt=sp, seed=999)
    sampler = next(n for n in wf2["nodes"] if n["kind"] == "sampler")
    check("提示词 steps 注入采样节点", sampler["params"].get("steps") == 30,
          str(sampler["params"].get("steps")))
    check("显式 seed 为运行权威种子", sampler["params"].get("seed") == 999,
          str(sampler["params"].get("seed")))
    check("记录提示词内声明的 seed",
          wf2["meta"]["prompt_seed"] == 42, str(wf2["meta"]["prompt_seed"]))
    check("标记 seed 被覆盖", wf2["meta"]["seed_overridden"] is True)

    # 节点级覆盖
    wf3 = build_workflow(preset="text2img", prompt=sp, seed=1,
                         overrides={"n2": {"steps": 50, "cfg": 9.0}})
    s3 = next(n for n in wf3["nodes"] if n["id"] == "n2")
    check("节点级覆盖生效", s3["params"]["steps"] == 50 and s3["params"]["cfg"] == 9.0,
          str(s3["params"]))

    # 异常参数应被静态检查捕获
    wf4 = build_workflow(preset="text2img", prompt=sp, seed=1,
                         overrides={"n2": {"steps": 200, "cfg": 30}})
    check("高步数被警告", any("步数" in i for i in wf4["issues"]), str(wf4["issues"]))
    check("高 CFG 被警告", any("CFG" in i for i in wf4["issues"]), str(wf4["issues"]))

    # 未知预设
    try:
        build_workflow(preset="不存在", prompt=sp)
        check("未知预设应抛 KeyError", False, "未抛出")
    except KeyError:
        check("未知预设应抛 KeyError", True)


def test_preview() -> None:
    section("4. 预览模块：确定性")
    sp = parse_prompt(GOOD)
    a = render_preview(sp, seed=42)
    b = render_preview(sp, seed=42)
    c = render_preview(sp, seed=43)
    check("同 seed 渲染完全一致", a["ascii"] == b["ascii"])
    check("不同 seed 渲染不同", a["ascii"] != c["ascii"])
    check("画布尺寸合理", a["width"] >= 12 and a["height"] >= 8,
          f"{a['width']}x{a['height']}")
    check("主体占比在 (0,1)", 0 < a["layout"]["subject_size"] < 1,
          str(a["layout"]["subject_size"]))
    check("主体中心归一化在 [0,1]",
          all(0 <= v <= 1 for v in a["layout"]["subject_center"]),
          str(a["layout"]["subject_center"]))
    check("光照方向已识别",
          a["layout"]["light_direction"] in ("top", "back", "side", "point"),
          a["layout"]["light_direction"])
    check("画面含主体标记 @", "@" in a["ascii"])

    # 特写应比远景主体更大
    close_sp = parse_prompt("一只猫, 特写")
    wide_sp = parse_prompt("一只猫, 远景")
    pc = render_preview(close_sp, seed=1)
    pw = render_preview(wide_sp, seed=1)
    check("特写主体大于远景",
          pc["layout"]["subject_size"] > pw["layout"]["subject_size"],
          f"{pc['layout']['subject_size']} vs {pw['layout']['subject_size']}")

    # 极简风格主体更小
    mini_sp = parse_prompt("一只猫, 极简, 特写")
    check("极简风格缩小主体",
          render_preview(mini_sp, seed=1)["layout"]["subject_size"]
          < pc["layout"]["subject_size"])


def test_adapt() -> None:
    section("5. 多模型适配：token 裁剪与负面提示词转译")
    sp = parse_prompt(GOOD)

    a = adapt_for_model(sp, model="sdxl", steps=30)
    check("SDXL 保留全部词", len(a["dropped_terms"]) == 0, str(a["dropped_terms"]))
    check("SDXL 支持负面提示词", a["negative_supported"] is True)
    check("SDXL 推荐采样器合理", a["recommended"]["sampler"] in ("dpmpp_2m", "euler_a"),
          a["recommended"]["sampler"])
    check("SDXL 推荐步数在区间内", 20 <= a["recommended"]["steps"] <= 35,
          str(a["recommended"]["steps"]))

    # FLUX 不支持负面提示词
    f = adapt_for_model(sp, model="flux", steps=30)
    check("FLUX 标记不支持负面", f["negative_supported"] is False)
    check("FLUX 转译负面提示词",
          any("转译" in w for w in f["warnings"]), str(f["warnings"]))
    check("FLUX token 上限更高", f["token_limit"] > 77, str(f["token_limit"]))

    # Turbo 低步数
    t = adapt_for_model(sp, model="sdxl_turbo", steps=30)
    check("Turbo 推荐低步数", t["recommended"]["steps"] <= 8,
          str(t["recommended"]["steps"]))
    check("Turbo 给出蒸馏模型警告",
          any("蒸馏" in w for w in t["warnings"]), str(t["warnings"]))

    # 超长提示词在 SD1.5 上应被裁剪
    long_sp = parse_prompt(LONG)
    al = adapt_for_model(long_sp, model="sd15", steps=30)
    check("超长提示词在 SD1.5 上被裁剪",
          len(al["dropped_terms"]) > 0, str(len(al["dropped_terms"])))
    check("裁剪后 token 不超限", al["token_estimate"] <= al["token_limit"],
          f"{al['token_estimate']} > {al['token_limit']}")
    check("裁剪不移除主体", len(al["kept_terms"]["subject"]) > 0,
          str(al["kept_terms"]["subject"]))

    # 宽高比警告：需提示词显式声明非原生比例
    ar_sp = parse_prompt(GOOD + " --ar 9:16")
    aar = adapt_for_model(ar_sp, model="sd15", steps=30)
    check("非原生宽高比被提示",
          any("宽高比" in w for w in aar["warnings"]), str(aar["warnings"]))
    native = adapt_for_model(parse_prompt("一只猫, 写实摄影"), model="sd15", steps=30)
    check("未声明宽高比时不误报",
          not any("宽高比" in w for w in native["warnings"]), str(native["warnings"]))


def test_edge() -> None:
    section("6. 边界情况")
    empty = parse_prompt("")
    check("空提示词不崩溃", empty.raw == "" and empty.subject == [])
    le = lint_prompt(empty)
    check("空提示词检出 R01", any(f["code"] == "R01" for f in le["findings"]))
    check("空提示词得分为 0", le["score"] == 0.0, str(le["score"]))

    only_neg = parse_prompt("|| negative: 低质量")
    check("仅负面提示词不崩溃", only_neg.raw != "")

    check("模型档案完整",
          all("max_tokens" in v for v in MODEL_PROFILES.values()))


def main() -> int:
    print("=" * 66)
    print(" PromptStudio 自动化评测")
    print("=" * 66)
    test_parse()
    test_lint()
    test_workflow()
    test_preview()
    test_adapt()
    test_edge()

    total = PASS + FAIL
    print(f"\n{'=' * 66}")
    print(f" 结果：{PASS}/{total} 通过" + (f"，{FAIL} 失败" if FAIL else "，全部通过"))
    print("=" * 66)
    if FAIL:
        print("\n失败项：")
        for name, ok, detail in DETAILS:
            if not ok:
                print(f"  · {name}  {detail}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
