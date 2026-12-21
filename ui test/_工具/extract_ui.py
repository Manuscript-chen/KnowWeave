"""把 KnowWeave 真实页面拆成「一个板块一个文件夹」的练习沙盒。

用法（在项目根目录运行，需要先用 kw_verify.py 启动一个隔离实例）：
    backend\\.venv\\Scripts\\python.exe "ui test\\_工具\\extract_ui.py" --base-url http://127.0.0.1:<port> --page daily [--force]

输出：ui test/<页面>/<电脑端|手机端>/<板块>/  以及  ui test/_原始快照/  （未改动的备份）
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

UI_ROOT = Path(__file__).resolve().parent.parent
REPO = UI_ROOT.parent
CAPTURE_JS = (Path(__file__).parent / "capture.js").read_text(encoding="utf-8")

LAYER_ORDER = "@layer vendor, tokens, reset, base, layout, components, views, spiro, skins, utilities, a11y;"

DEVICES = {
    "电脑端": dict(viewport={"width": 1440, "height": 900}, is_mobile=False, has_touch=False, pad="24px"),
    "手机端": dict(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, pad="11px"),
}

PAGES = {
    "daily": {
        "dir": "01-今日首页",
        "title": "今日首页",
        "path": "/?lang=zh-CN",
        "blocks": [
            ("B0-离线提示条", "#view-chat > div:not([class]):first-child", "手机端顶部的「离线演示模式」提示"),
            ("B0-顶栏", ".daily-topbar", "页面最上面一条：标题、学习目标、进入对话、更多菜单"),
            ("B1-问候头", ".daily-head", "日期、问候语、学习目标进度卡"),
            ("B2-策略校准条", '[data-bento-id="calibration"]', "通栏提示条：当前讲解模式与节奏"),
            ("B3-今日主线", '[data-bento-id="hero"]', "今天最核心的学习内容 + 快捷提问"),
            ("B4-今日计划", '[data-bento-id="plan"]', "按时间预算排好的任务清单"),
            ("B5-当前必复习", '[data-bento-id="review_guard"]', "到期闪卡、错题、薄弱前置"),
            ("B6-学习路径", '[data-bento-id="learning_path"]', "按学科展示的知识点推进轨道"),
            ("B7-跨学科观察", '[data-bento-id="cross_insight"]', "不同学科之间相通的结构"),
            ("B8-延伸切入专题", '[data-bento-id="extensions"]', "从已学概念往外延伸一步的推荐"),
            ("B9-闪卡与日历", '[data-bento-id="flashcards"]', "闪卡快刷、周报入口、学习日历"),
        ],
    },
}

CATS = [
    ("base", "0-基础重置.css", "基础重置", "只用标签名写的通用规则（* / button / input / svg），把浏览器默认样式抹平；一般不用改"),
    ("container", "1-容器与背景.css", "容器与背景", "板块外框、底色、边框、圆角、阴影、内边距、排版布局（flex / grid）"),
    ("text", "2-文字.css", "文字", "标题、正文、小字说明的字号、粗细、颜色、行高"),
    ("button", "3-按钮与输入框.css", "按钮与输入框", "所有能点的东西：按钮、链接、复选框、输入框、整块可点的卡片"),
    ("icon", "4-图标与插图.css", "图标与插图", "SVG 图标、装饰插图、进度环"),
    ("state", "5-交互状态.css", "交互状态", "鼠标悬停 :hover、按下 :active、键盘聚焦 :focus、勾选 :checked 时的样子"),
    ("motion", "6-动画效果.css", "动画效果", "过渡 transition（状态切换时的补间时长）、动画 animation 与 @keyframes 关键帧"),
]
CAT_FILE = {c[0]: c[1] for c in CATS}
CAT_ZH = {c[0]: c[2] for c in CATS}
SHARED_MIN_BLOCKS = 3


def wrap_key(wrappers):
    return tuple((w["type"], w.get("name") or w.get("text"), w.get("keep", True)) for w in wrappers)


def fmt_css(items, header):
    """items: list of dict(order, src, wrappers, selector, decls)。保持原始顺序，按来源 + 包裹层分组输出。"""
    lines = [header.rstrip(), ""]
    items = sorted(items, key=lambda x: x["order"])
    prev = None
    open_n = 0
    for it in items:
        key = (it["src"], wrap_key(it["wrappers"]))
        if key != prev:
            for _ in range(open_n):
                open_n -= 1
                lines.append("  " * open_n + "}")
            lines.append("")
            layer = next((w["name"] for w in it["wrappers"] if w["type"] == "layer"), None)
            lines.append(f"/* ── 来自 {it['src']}{' · 层级 ' + layer if layer else ''} ── */")
            for w in it["wrappers"]:
                if w["type"] == "layer":
                    lines.append("  " * open_n + f"@layer {w['name']} {{")
                    open_n += 1
                elif w.get("keep"):
                    lines.append("  " * open_n + f"@{w['type']} {w['text']} {{")
                    open_n += 1
                else:
                    lines.append("  " * open_n + f"/* 原本写在 @{w['type']} {w['text']} 里，本设备生效，已展开 */")
            prev = key
        ind = "  " * open_n
        sel = it["selector"].replace("\n", "\n" + ind)
        if it.get("raw"):
            lines.append(ind + it["raw"].replace("\n", "\n" + ind))
            continue
        lines.append(f"{ind}{sel} {{")
        for d in it["decls"]:
            lines.append(f"{ind}  {d};")
        lines.append(f"{ind}}}")
    for _ in range(open_n):
        open_n -= 1
        lines.append("  " * open_n + "}")
    return "\n".join(lines) + "\n"


def keyframe_items(motion_items, keyframes):
    names = set()
    for it in motion_items:
        for d in it["decls"]:
            prop, _, val = d.partition(":")
            if prop.strip().startswith("animation"):
                names.update(re.findall(r"[A-Za-z_][\w-]*", val))
    out = []
    for n in sorted(names):
        kf = keyframes.get(n)
        if kf:
            out.append({"order": 10**9 + len(out), "src": kf["src"], "wrappers": kf["wrappers"], "selector": "",
                        "decls": [], "raw": kf["cssText"].replace("; ", ";\n  ").replace("{ ", "{\n  ").replace(" }", "\n}")})
    return out


def file_header(title, desc, scope):
    return (f"/* =====================================================================\n"
            f"   {title}\n"
            f"   内容：{desc}\n"
            f"   范围：{scope}\n"
            f"   提示：改完保存，浏览器里按 F5 刷新就能看到效果。\n"
            f"   ===================================================================== */")


def esc_attr(v):
    return v.replace("&", "&amp;").replace('"', "&quot;")


def attrs_str(pairs, extra_style=""):
    out = []
    for k, v in pairs:
        if k == "style" and extra_style:
            v = (v + ";" if v else "") + extra_style
            extra_style = ""
        out.append(f'{k}="{esc_attr(v)}"')
    if extra_style:
        out.append(f'style="{esc_attr(extra_style)}"')
    return " ".join(out)


def build_device(page_cfg, device, data, out_dir: Path):
    blocks_cfg = page_cfg["blocks"]
    rules = data["rules"]
    shared_dir = out_dir / "_公共"
    shared_dir.mkdir(parents=True, exist_ok=True)

    # 共享规则：被 >= 3 个板块用到
    found_idx = [i for i, b in enumerate(data["blocks"]) if b.get("found")]
    shared = {c[0]: [] for c in CATS}
    per_block = {i: {c[0]: [] for c in CATS} for i in found_idx}
    for r in rules:
        targets = None if len(r["blocks"]) >= SHARED_MIN_BLOCKS else r["blocks"]
        entries = []
        if r["other"]:
            entries.append((r["cat"], r["other"]))
        if r["motion"]:
            entries.append(("motion", r["motion"]))
        for cat, decls in entries:
            item = {"order": r["order"], "src": r["src"], "wrappers": r["wrappers"], "selector": r["selector"], "decls": decls}
            if targets is None:
                shared[cat].append(item)
            else:
                for bi in targets:
                    per_block[bi][cat].append(item)

    # 页面底座
    base_items = [{"order": a["order"], "src": a["src"], "wrappers": a["wrappers"], "selector": a["selector"], "decls": a["decls"]}
                  for a in data["ancestorRules"]]
    (shared_dir / "页面底座.css").write_text(fmt_css(base_items, file_header(
        f"{page_cfg['title']} · {device} · 页面底座",
        "板块外面那些父级容器传下来的东西：CSS 变量（--xxx）、字体、文字颜色等会被继承的属性",
        "本页所有板块共用；一般不用改")), encoding="utf-8")
    shared_files = []
    for cat, fname, zh, desc in CATS:
        items = shared[cat]
        if cat == "motion":
            items = items + keyframe_items(items, data["keyframes"])
        if not items:
            continue
        name = "通用-" + fname.split("-", 1)[1]
        (shared_dir / name).write_text(fmt_css(items, file_header(
            f"{page_cfg['title']} · {device} · 通用{zh}", desc,
            f"被本页 {SHARED_MIN_BLOCKS} 个以上板块共用（比如通用按钮 .btn）。改这里会影响好几个板块")), encoding="utf-8")
        shared_files.append(name)

    manifest_blocks = []
    for bi in found_idx:
        bname, sel, bdesc = blocks_cfg[bi]
        b = data["blocks"][bi]
        bdir = out_dir / bname
        bdir.mkdir(parents=True, exist_ok=True)
        files = []
        counts = {}
        for cat, fname, zh, desc in CATS:
            items = per_block[bi][cat]
            if cat == "motion":
                items = items + keyframe_items(items, data["keyframes"])
            counts[cat] = len(items)
            if not items:
                continue
            (bdir / fname).write_text(fmt_css(items, file_header(f"{bname} · {device} · {zh}", desc, "只影响这个板块")), encoding="utf-8")
            files.append(fname)

        # index.html
        chain_open = []
        chain_close = []
        for k, c in enumerate(b["chain"]):
            op = c["open"]
            if k == len(b["chain"]) - 1:  # 直接父级：固定成真实宽度
                if ' style="' in op:
                    op = op.replace(' style="', f' data-kw-stage="" style="width:{b["w"]}px; ', 1)
                else:
                    op = op[:-1] + f' data-kw-stage="" style="width:{b["w"]}px">'
            chain_open.append("  " * (k + 1) + op)
            chain_close.insert(0, "  " * (k + 1) + c["close"])
        depth = len(b["chain"]) + 1
        block_html = "\n".join(("  " * depth) + ln for ln in b["html"].split("\n"))
        css_links = "\n".join(f'  <link rel="stylesheet" href="../_公共/{n}">' for n in shared_files)
        own_links = "\n".join(f'  <link rel="stylesheet" href="{n}">' for n in files)
        body_style = f"background:{b['bg']};padding:{DEVICES[device]['pad']}"
        html = f"""<!doctype html>
<html {attrs_str(data['htmlAttrs'])}>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{bname} · {device}</title>
  <!-- ① 样式层级顺序：决定哪一组样式优先级更高（不要删） -->
  <style>
    {LAYER_ORDER}
    @import url("../../../shared/vendor/katex/katex.min.css") layer(vendor);
  </style>
  <link rel="stylesheet" href="../../../shared/vendor/fonts/fonts.css">
  <!-- ② 设计变量：全站颜色、字号、圆角、间距都在这里定义 -->
  <link rel="stylesheet" href="../../../shared/tokens.css">
  <!-- ③ 本页公共：页面底座 + 多个板块共用的组件 -->
  <link rel="stylesheet" href="../_公共/页面底座.css">
{css_links}
  <!-- ④ 本板块自己的样式（你主要改这里） -->
{own_links}
  <!-- ⑤ 预览外框，不属于产品 -->
  <link rel="stylesheet" href="../../../shared/playground.css">
</head>
<body {attrs_str(data['bodyAttrs'], body_style)}>
  <!-- 下面这几层空壳是「父级容器」，保留它们是为了让 CSS 选择器能对上，别删 -->
{chr(10).join(chain_open)}
{"  " * depth}<!-- ================= {bname} 开始 ================= -->
{block_html}
{"  " * depth}<!-- ================= {bname} 结束 ================= -->
{chr(10).join(chain_close)}
</body>
</html>
"""
        (bdir / "index.html").write_text(html, encoding="utf-8")

        # 说明.md
        md = [f"# {bname} · {device}", "", f"**这是什么**：{bdesc}", "",
              f"**实际尺寸**：{b['w']} × {b['h']} px（宽 × 高）", "",
              "## 文件分工", "", "| 文件 | 管什么 | 规则数 |", "|---|---|---|",
              "| `index.html` | 板块的骨架（HTML 结构），每个元素前面都有中文注释说明它是什么 | — |"]
        for cat, fname, zh, desc in CATS:
            if counts.get(cat):
                md.append(f"| `{fname}` | {desc} | {counts[cat]} |")
        md.append("| `../_公共/` | 本页多个板块共用的样式，改了会影响别的板块 | — |")
        md += ["", "## 元素清单", "", "「样式在」一栏告诉你：想改这个元素，应该去哪个文件找。", "",
               "| 类型 | 内容 | 尺寸 | class 名 | 样式在 |", "|---|---|---|---|---|"]
        for it in b["inventory"]:
            ind = "　" * min(it["depth"], 6)
            cats = "、".join(CAT_ZH[c] for c in sorted(it["cats"], key=lambda x: [k[0] for k in CATS].index(x))) or "—"
            lbl = (it["label"] or "").replace("|", "/")
            md.append(f"| {ind}{it['zh']} | {lbl} | {it['w']}×{it['h']} | `{it['cls'] or it['tag']}` | {cats} |")
        md += ["", "## 不在 CSS 里的动画", "",
               "有些动画是 JavaScript 控制的（比如弹窗从按钮位置「飞出来」、天体轨道插图转动），",
               "它们不在 `6-动画效果.css` 里，需要改的时候告诉我，我们一起去 `frontend/js/` 里找。", ""]
        (bdir / "说明.md").write_text("\n".join(md), encoding="utf-8")
        manifest_blocks.append({"name": bname, "desc": bdesc, "w": b["w"], "h": b["h"], "files": files})
    return manifest_blocks


def verify(ctx, out_dir: Path, data, page_cfg):
    keys = data["metricKeys"]
    report = []
    pg = ctx.new_page()
    for bi, b in enumerate(data["blocks"]):
        if not b.get("found"):
            continue
        bname = page_cfg["blocks"][bi][0]
        pg.goto((out_dir / bname / "index.html").as_uri())
        pg.wait_for_timeout(400)
        pg.evaluate("document.fonts.ready.then(() => 1)")
        got = pg.evaluate("""(keys) => {
          const stage = document.querySelector('[data-kw-stage]');
          const root = stage && stage.firstElementChild;
          if (!root) return null;
          const M = keys.slice(2);
          return [root, ...root.querySelectorAll('*')].map((el) => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
            return [Math.round(r.width), Math.round(r.height), ...M.map((k) => cs[k])]; });
        }""", keys)
        if got is None:
            report.append((bname, 0, 0, ["找不到板块根元素"]))
            continue
        live = b["live"]
        bad = 0
        samples = []
        for i, (a, g) in enumerate(zip(live, got)):
            diffs = []
            for k, x, y in zip(keys, a, g):
                if k in ("w", "h"):
                    if abs(int(x) - int(y)) > 1:
                        diffs.append(f"{k}:{x}->{y}")
                elif x != y:
                    diffs.append(f"{k}:{x}->{y}")
            if diffs:
                bad += 1
                if len(samples) < 6:
                    samples.append(f"#{i} " + "; ".join(diffs[:4]))
        if len(live) != len(got):
            samples.insert(0, f"元素数量不同 {len(live)} vs {len(got)}")
        report.append((bname, len(live), bad, samples))
    pg.close()
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--page", default="daily", choices=list(PAGES))
    ap.add_argument("--force", action="store_true", help="覆盖已有页面文件夹（会丢掉你在里面的修改！）")
    args = ap.parse_args()
    cfg = PAGES[args.page]
    page_dir = UI_ROOT / cfg["dir"]
    if page_dir.exists() and not args.force:
        sys.exit(f"{page_dir.name} 已存在。为保护你的修改，默认不覆盖；确实要重新生成请加 --force")
    if page_dir.exists():
        shutil.rmtree(page_dir)

    manifest_path = UI_ROOT / "manifest.js"
    manifest = {}
    if manifest_path.exists():
        txt = manifest_path.read_text(encoding="utf-8")
        manifest = json.loads(txt[txt.index("=") + 1:].strip().rstrip(";"))

    blocks_arg = [{"name": n, "selector": s} for n, s, _ in cfg["blocks"]]
    all_reports = {}
    page_manifest = {"title": cfg["title"], "dir": cfg["dir"], "devices": {}}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        for device, dcfg in DEVICES.items():
            ctx = browser.new_context(viewport=dcfg["viewport"], is_mobile=dcfg["is_mobile"],
                                      has_touch=dcfg["has_touch"], device_scale_factor=1)
            page = ctx.new_page()
            page.goto(args.base_url + cfg["path"])
            page.wait_for_timeout(3500)
            data = page.evaluate(CAPTURE_JS, [blocks_arg])
            page.close()
            if data["notes"]:
                print("notes:", data["notes"][:5])
            out_dir = page_dir / device
            page_manifest["devices"][device] = {
                "viewport": dcfg["viewport"], "blocks": build_device(cfg, device, data, out_dir)}
            all_reports[device] = verify(ctx, out_dir, data, cfg)
            ctx.close()
        browser.close()

    manifest[args.page] = page_manifest
    manifest_path.write_text("window.UI_MANIFEST = " + json.dumps(manifest, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    snap = UI_ROOT / "_原始快照" / cfg["dir"]
    if snap.exists():
        shutil.rmtree(snap)
    shutil.copytree(page_dir, snap)

    for device, rep in all_reports.items():
        print(f"===== 校验 {device} =====")
        for bname, n, bad, samples in rep:
            print(f"  {bname}: {n} 个元素，{bad} 个和真实页面不一致")
            for s in samples:
                print("     ", s)


if __name__ == "__main__":
    main()
