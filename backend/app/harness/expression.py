"""知络表达语言约束与轻量化清洗模块（E0 选型落地 · 零额外 LLM 延迟）。

选型定位：
「L0 极简反向禁词与自然短段指令（system）+ 任务/技能侧坏好对照例（出题/错题/引导/总结）
 + 零延迟规则清洗与前端渲染兜底」

设计原则：
1. 绝不拿编造事实换“人味”：只约束语气、黑话、工单腔与符号噪声，不改动公式、代码块与事实引用。
2. 学科语境白名单：若学习者本轮明确在学审计课或网安渗透课，不误伤对应专业术语。
3. 所有规则与词表均为知络面向中文学习辅导场景原创编写，最小有效集控制上下文开销。
"""
from __future__ import annotations

import re
from typing import Any

# L0 系统级人话表达与版面约束（注入 prompts.build_static；控制 Token 开销）
SYSTEM_EXPRESSION_RULES = """## 表达语言与版面约束（人话教学与标点规范）
- 像好老师当面讲课：用自然连贯的短段顺着思路把道理讲明白，句子靠真实逻辑咬合，顺口用“所以、不过、接着、反过来”即可，不要硬塞“由于、在此基础上、进而、然而、综上所述、总而言之”等僵硬的论文连接词，也不要连续三句以上无衔接的电报式碎句。仅真正并列的步骤或要素才用列表，小标题用“这一步做什么”“哪里容易错”这类直白说法。
- 去掉套话与伪热络：不用“让我们一起探索”“这是一个非常深刻的问题”这类空洞开场或收尾；肯定学生时只夸具体做对的那一步，不空泛奉承。直接讲清定义、核心机制与成立前提，不要反复套用“不是……而是……”“并非……而是……”“不仅是……更是……”等空洞反差模板（仅在直接纠正学习者具体误解时可偶尔用一次）。
- 标点与洁净：中文正文一律用全角标点与国标双弯引号“”（不用直角引号，非专有词少加引号）；并列词用顿号“、”或“与、及、或”，不用斜杠“/”和中圆点“·”拼接中文并列词（量纲如 m/s、固定名如 C/C++ 及译名如阿兰·图灵除外）；含内部逗号的长分句用分号“；”，每段破折号“——”不超过 1 处，不括号套括号。禁用审计、门禁驳回、风险项、赋能、抓手、闭环对齐、颗粒度、心智负担、保驾护航、反哺、一等公民等空话腔（专业课点名除外）、彩色 Emoji、装饰【】、成串 *** 及裸 HTML；公式统一用 KaTeX `$...$` 与 `$$...$$`。
- 事实边界：绝不编造未检索到的笔记内容、逻辑链节点或教材出处。"""

# 任务/技能级极短坏→好对照例（仅在对应技能或出题/总结提示中按需加载，不塞全局 system）
TUTOR_TONE_EXAMPLE = (
    "表达对照：\n"
    "- 坏例子：“太棒了！今天让我们一起探索图的最短路径，赋能你的算法思维，以下分三点展开：1. **定义：**…（一口气把全套算法背完）”\n"
    "- 好例子：“先别急着背算法。如果地图上每条路的长度都一样，你以前怎么找从起点到终点的最少步数？先说说你的想法，顺着这个思路我们再看边有了不同权重后会卡在哪一步。”"
)

QUIZ_TONE_EXAMPLE = (
    "出题与错题解析对照：\n"
    "- 坏例子：“【安全审计题】某系统遭遇红队渗透触发门禁驳回，请排查风险项 R1/R2 并完成闭环对齐。”\n"
    "- 好例子：“给一张带权有向图，若把其中一条已松弛边的权值改成负数，Dijkstra 算法哪一步会得出错误距离？试着举一个 3 个顶点的反例说明。”\n"
    "错题解析直接写“你错在哪一步、为什么容易这样想、下次靠什么信号避开”，不用工单编号（如风险项 R1、R2）和恐吓包装。"
)

SUMMARY_TONE_EXAMPLE = (
    "总结入库对照：\n"
    "- 坏例子：“本轮学习形成认知闭环，建议以错题审计为抓手，降低心智负担、细化知识颗粒度。”\n"
    "- 好例子：“这一轮你已经厘清了贪心选择在非负权图里为什么成立，接下来重点补两处容易出错的边界：负权边为什么会破坏已确定点的最短距离，以及优先队列里旧距离条目怎么跳过。”"
)

# 按语境可豁免的审计/网安类词规则
_AUDIT_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"合规审计"), "规范检查", "audit_jargon"),
    (re.compile(r"安全审计"), "安全检查", "audit_jargon"),
    (re.compile(r"代码审计"), "代码检查", "audit_jargon"),
    (re.compile(r"日志审计"), "日志核对", "audit_jargon"),
    (re.compile(r"门禁驳回"), "检查未通过", "audit_jargon"),
    (re.compile(r"(?<!会计师)(?<!财务)(?<!算法)(?<!模型)(?<!数据)(?<!内部)(?<!外部)审计(?!学|课|师|准则|报告|程序)"), "核查", "audit_jargon"),
]

_SECURITY_SCARE_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"红队演练|红队攻击|红队测试"), "边界反例检验", "scare_stem"),
    (re.compile(r"渗透测试"), "边界检验", "scare_stem"),
]

# 始终禁止的工单腔与互联网空话（保留「控制闭环」「锁的颗粒度」等控制论/OS 专业术语，绝不误伤）
_ALWAYS_CLEAN_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"风险项\s*[Rr]\s*(\d+)\s*[/、,，]\s*[Rr]\s*(\d+)"), r"易错点 \1、\2", "ticket_jargon"),
    (re.compile(r"风险项\s*[Rr]\s*(\d+)\s*[：:]?"), r"易错点 \1：", "ticket_jargon"),
    (re.compile(r"风险项[：:]?"), "易错点：", "ticket_jargon"),
    (re.compile(r"闭环对齐|形成(?:学习|认知|成长|教学|知识|复习|解题)闭环|完成闭环|打通闭环"), "首尾贯通", "slop_buzzword"),
    (re.compile(r"(?<!控制)(?<!反馈)(?<!电路)(?<!信号)(?<!系统)(?:学习|认知|成长|教学|知识|复习|解题|核心|业务|管理)闭环(?:管理)?"), "完整环节", "slop_buzzword"),
    (re.compile(r"心智负担"), "理解压力", "slop_buzzword"),
    (re.compile(r"知识颗粒度"), "细致程度", "slop_buzzword"),
    (re.compile(r"(?:细化|提升|提高|优化|对齐)颗粒度"), "讲得更细", "slop_buzzword"),
    (re.compile(r"(?<!锁的)(?<!锁)(?<!缓存)(?<!并行)(?<!调度)(?<!线程)(?<!事务)(?<!时间)(?<!像素)(?<!网格)(?<!采样)(?<!权限)(?<!粗)(?<!细)颗粒度"), "细致程度", "slop_buzzword"),
    (re.compile(r"赋能"), "帮助", "slop_buzzword"),
    (re.compile(r"核心抓手|重要抓手|抓手"), "切入点", "slop_buzzword"),
    (re.compile(r"保驾护航"), "把关提醒", "slop_buzzword"),
    (re.compile(r"反哺"), "反馈改进", "slop_buzzword"),
    (re.compile(r"一等公民"), "完整支持", "slop_buzzword"),
]

# 视觉符号与内部标记噪声（保留合法 Markdown 分隔线 ***、保留日文标准括号【】与英文/数学点乘符号）
_SYMBOL_CLEAN_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"(?m)^[ \t]*/(?:moc|mock|debug_mock)\b[ \t]*", re.I), "", "internal_cmd"),
    (re.compile(r"(?<!\w)/(?:moc|debug_mock)\b", re.I), "", "internal_cmd"),
    (re.compile(r"\*{4,}"), "", "symbol_noise"),
    (re.compile(r"(?m)(?<=[^\s*])\*{3,}|\*{3,}(?=[^\s*])"), "", "symbol_noise"),
    (re.compile(r"·{3,}"), "…", "symbol_noise"),
    (re.compile(r"[➤►▸▶➜➔➡➢➣]+"), "", "symbol_noise"),
    (re.compile(r"→{2,}|⇒{2,}"), "→", "symbol_noise"),
    (re.compile(r"(?m)^(#{1,4}[ \t]+)\[([^\]\n]{2,20})\]([ \t]*)$"), r"\1\2\3", "symbol_noise"),
    (re.compile(r"<br\s*/?>", re.I), "\n", "raw_html"),
    (re.compile(r"</?(?:font|span|div|p|b|i|u|strong|em|center|hr)\b[^>]*>", re.I), "", "raw_html"),
]

# 仅在纯中文语境下清理装饰性方头括号【】（含日文假名时不改动）
_ZH_BRACKET_PAT = re.compile(r"【([^】\n]{1,24})】")

# 仅作抽检提示（不强行替换以免损伤正常语境）的 AI 套话与逻辑标点指纹
_CLICHE_LINT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"让我们一起(?:探索|深入|走进)"), "清嗓子开场"),
    (re.compile(r"(?:综上所述|总而言之|毋庸置疑|显而易见的是)"), "套话过渡或总结"),
]
_FALSE_CONTRAST_RE = re.compile(
    r"(?:(?:不是|并非|并不是)[^。！？\n]{1,36}而是|(?:不仅|不只是)[^。！？\n]{1,36}更是)"
)
_ZH_CORNER_QUOTE_RE = re.compile(r"[「」『』]")
_ZH_SLASH_CHAIN_RE = re.compile(r"[\u4e00-\u9fff]{2,8}/[\u4e00-\u9fff]{2,8}/[\u4e00-\u9fff]{2,8}")
_EM_DASH_RE = re.compile(r"——")

# 保护围栏代码块（同时保护 ```...``` 与 ~~~...~~~）、行内代码、独立与行内 LaTeX 公式不被任何正文规则改动
_PROTECT_RE = re.compile(
    r"(```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]+`|\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\(.+?\\\)|(?<![\\$])\$(?!\s)[^$\n]+?(?<!\s)\$)"
)


def _user_allows_audit(user_text: str) -> bool:
    return bool(re.search(r"审计|注册会计师|CPA|内控", user_text or "", re.I))


def _user_allows_security(user_text: str) -> bool:
    return bool(re.search(r"红队|渗透|网安|网络安全|CTF|攻防", user_text or "", re.I))


def _apply_outside_protected(text: str, fn) -> str:
    if not text:
        return ""
    parts = _PROTECT_RE.split(text)
    for i in range(0, len(parts), 2):
        parts[i] = fn(parts[i])
    return "".join(parts)


def lint_expression(text: str, user_text: str = "") -> dict[str, Any]:
    """轻量规则检测：扫描非代码/非公式正文中的审计腔、工单腔、空话、符号噪声与套话。"""
    if not text:
        return {"ok": True, "issues": [], "categories": []}
    allow_audit = _user_allows_audit(user_text)
    allow_sec = _user_allows_security(user_text)
    issues: list[dict[str, str]] = []
    cats: set[str] = set()

    is_japanese = bool(re.search(r"[\u3040-\u30ff]", text))
    false_contrast_hits: list[str] = []

    def _scan_segment(seg: str) -> str:
        if not allow_audit:
            for pat, _rep, cat in _AUDIT_PATTERNS:
                for m in pat.finditer(seg):
                    issues.append({"category": cat, "match": m.group(0)})
                    cats.add(cat)
        if not allow_sec:
            for pat, _rep, cat in _SECURITY_SCARE_PATTERNS:
                for m in pat.finditer(seg):
                    issues.append({"category": cat, "match": m.group(0)})
                    cats.add(cat)
        for pat, _rep, cat in _ALWAYS_CLEAN_PATTERNS:
            for m in pat.finditer(seg):
                issues.append({"category": cat, "match": m.group(0)})
                cats.add(cat)
        for pat, _rep, cat in _SYMBOL_CLEAN_PATTERNS:
            for m in pat.finditer(seg):
                issues.append({"category": cat, "match": m.group(0).strip() or m.group(0)})
                cats.add(cat)
        if not is_japanese:
            for m in _ZH_BRACKET_PAT.finditer(seg):
                issues.append({"category": "symbol_noise", "match": m.group(0).strip() or m.group(0)})
                cats.add("symbol_noise")
            if _ZH_CORNER_QUOTE_RE.search(seg):
                issues.append({"category": "style_hint", "match": "直角引号「」"})
                cats.add("style_hint")
            for m in _ZH_SLASH_CHAIN_RE.finditer(seg):
                issues.append({"category": "style_hint", "match": f"斜杠并列:{m.group(0)}"})
                cats.add("style_hint")
            for para in re.split(r"\n\s*\n", seg):
                if len(_EM_DASH_RE.findall(para)) >= 2:
                    issues.append({"category": "style_hint", "match": "单段破折号超1处"})
                    cats.add("style_hint")
                    break
        for m in _FALSE_CONTRAST_RE.finditer(seg):
            false_contrast_hits.append(m.group(0))
        for pat, label in _CLICHE_LINT_PATTERNS:
            for m in pat.finditer(seg):
                issues.append({"category": "ai_cliche", "match": f"{label}:{m.group(0)}"})
                cats.add("ai_cliche")
        return seg

    _apply_outside_protected(text, _scan_segment)
    # 教学纠错允许偶发 1 次直接澄清，出现 >= 2 次才记为高频反差模板套话
    if len(false_contrast_hits) >= 2:
        cats.add("ai_cliche")
        issues.append({"category": "ai_cliche", "match": f"高频反差模板({len(false_contrast_hits)}次):{false_contrast_hits[0][:24]}"})
    # 严重违规：审计腔 / 工单腔 / 空话 / 符号噪声 / 恐吓题干（软提示 ai_cliche / style_hint 不强行拦截）
    hard_cats = cats - {"ai_cliche", "style_hint"}
    return {"ok": len(hard_cats) == 0, "issues": issues[:20], "categories": sorted(cats)}


_STEPBOARD_OPEN_RE = re.compile(r"^[ \t]{0,3}```(stepboard|whiteboard|svg)[ \t]*$", re.I)
_ANY_FENCE_OPEN_RE = re.compile(r"^[ \t]{0,3}```([a-zA-Z0-9_+#.-]+)[ \t]*$")
_BARE_FENCE_CLOSE_RE = re.compile(r"^[ \t]{0,3}```[ \t]*$")
_SVG_CONTAINER_TAGS = {
    "svg", "g", "text", "tspan", "defs", "marker", "clippath",
    "lineargradient", "radialgradient", "pattern", "mask", "symbol",
}
_SVG_TAG_TOKEN_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9:-]*)([^>]*?)(/?)>")


def _repair_truncated_svg_fragment(fragment: str) -> str:
    """修补截断的 SVG 片段：去掉末尾残缺注释与半截标签，并按逆序补齐未闭合容器标签直至 </svg>。"""
    last_comment_open = fragment.rfind("<!--")
    last_comment_close = fragment.rfind("-->")
    body = fragment[:last_comment_open] if last_comment_open > last_comment_close else fragment
    # 剥离末尾不完整的起始/结束标签（如 `<rect x="10"`）
    last_lt = body.rfind("<")
    last_gt = body.rfind(">")
    if last_lt > last_gt:
        body = body[:last_lt]
    body = body.rstrip()

    stack: list[str] = []
    for m in _SVG_TAG_TOKEN_RE.finditer(body):
        is_close = bool(m.group(1))
        raw_tag = m.group(2)
        tag_low = raw_tag.lower()
        self_close = bool(m.group(4))
        if tag_low not in _SVG_CONTAINER_TAGS:
            continue
        if is_close:
            for i in range(len(stack) - 1, -1, -1):
                if stack[i].lower() == tag_low:
                    del stack[i:]
                    break
        elif not self_close:
            stack.append(raw_tag)

    closing = "".join(f"</{tag}>" for tag in reversed(stack))
    if closing:
        return f"{body}\n{closing}" if "\n" in body else f"{body}{closing}"
    return body


def close_unclosed_stepboard_blocks(text: str) -> tuple[str, bool]:
    """未闭合分步白板 SVG 收口保护：
    1) 若模型输出截断导致 ```stepboard 内部 <svg> 未闭合，清理残缺半标签并逆序闭合容器标签、</svg> 与 ```；
    2) 若 </svg> 已闭合但漏写收尾 ``` 就接着写了正文或 ```quiz，在最后一个 </svg> 后补回 ```，保护后续推导、引文与测验不被吞进代码块。
    """
    low = text.lower()
    if not text or (
        "```stepboard" not in low
        and "```whiteboard" not in low
        and "```svg" not in low
    ):
        return text, False

    lines = text.splitlines(keepends=True)
    out: list[str] = []
    changed = False
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.rstrip("\r\n")
        if _STEPBOARD_OPEN_RE.match(stripped):
            block_lines = [line]
            j = i + 1
            closed_cleanly = False
            stopped_at_new_fence = False
            while j < n:
                cur_ln = lines[j]
                cur_s = cur_ln.rstrip("\r\n")
                if _BARE_FENCE_CLOSE_RE.match(cur_s):
                    block_lines.append(cur_ln)
                    closed_cleanly = True
                    j += 1
                    break
                if _ANY_FENCE_OPEN_RE.match(cur_s):
                    stopped_at_new_fence = True
                    break
                block_lines.append(cur_ln)
                j += 1

            if closed_cleanly:
                inner = "".join(block_lines[1:-1])
                has_open_svg = bool(re.search(r"<svg\b", inner, re.I))
                open_cnt = len(re.findall(r"<svg\b", inner, re.I))
                close_cnt = len(re.findall(r"</svg\s*>", inner, re.I))
                if has_open_svg and close_cnt < open_cnt:
                    repaired = _repair_truncated_svg_fragment(inner)
                    out.append(block_lines[0])
                    out.append(repaired + "\n")
                    out.append(block_lines[-1])
                    changed = True
                else:
                    out.extend(block_lines)
                i = j
                continue

            # 未闭合的 ```stepboard 围栏（到达 EOF 或撞到后续 ```quiz / ```python 等新围栏）
            inner_full = "".join(block_lines[1:])
            open_cnt = len(re.findall(r"<svg\b", inner_full, re.I))
            close_cnt = len(re.findall(r"</svg\s*>", inner_full, re.I))
            last_svg_close = None
            for m_end in re.finditer(r"</svg\s*>", inner_full, re.I):
                last_svg_close = m_end

            if open_cnt > 0 and open_cnt > close_cnt:
                # 最后一个 <svg>（包括 Way B 多帧白板第 2 帧）未闭合：整块修补并收口，绝不把半截 <svg> 漏进正文
                repaired = _repair_truncated_svg_fragment(inner_full)
                out.append(block_lines[0])
                out.append(repaired + "\n```" + ("\n" if stopped_at_new_fence else ""))
                changed = True
            elif last_svg_close is not None:
                svg_part = inner_full[: last_svg_close.end()].rstrip()
                trailing_part = inner_full[last_svg_close.end():]
                out.append(block_lines[0])
                out.append(svg_part + "\n```\n")
                if trailing_part:
                    out.append(trailing_part.lstrip("\r\n"))
                changed = True
            else:
                out.extend(block_lines)
                out.append("\n```" + ("\n" if stopped_at_new_fence else ""))
                changed = True
            i = j
            continue

        # 跳过普通代码块，避免误匹配其内部的字面 ```stepboard 示例
        if _ANY_FENCE_OPEN_RE.match(stripped):
            out.append(line)
            i += 1
            while i < n:
                out.append(lines[i])
                if _BARE_FENCE_CLOSE_RE.match(lines[i].rstrip("\r\n")):
                    i += 1
                    break
                i += 1
            continue

        out.append(line)
        i += 1

    return ("".join(out), changed) if changed else (text, False)


def sanitize_learner_text(text: str, user_text: str = "") -> tuple[str, list[str]]:
    """生成后零延迟清洗：先对未闭合分步白板执行收口保护，再移除审计腔、工单编号、空话与装饰符号噪声，完整保留代码块与公式。"""
    if not text:
        return "", []
    text, sb_closed = close_unclosed_stepboard_blocks(text)
    allow_audit = _user_allows_audit(user_text)
    allow_sec = _user_allows_security(user_text)
    cleaned_cats: set[str] = set()
    if sb_closed:
        cleaned_cats.add("stepboard_autoclose")

    is_japanese = bool(re.search(r"[\u3040-\u30ff]", text))

    def _clean_segment(seg: str) -> str:
        out = seg
        if not allow_audit:
            for pat, rep, cat in _AUDIT_PATTERNS:
                nxt, n = pat.subn(rep, out)
                if n:
                    cleaned_cats.add(cat)
                    out = nxt
        if not allow_sec:
            for pat, rep, cat in _SECURITY_SCARE_PATTERNS:
                nxt, n = pat.subn(rep, out)
                if n:
                    cleaned_cats.add(cat)
                    out = nxt
        for pat, rep, cat in _ALWAYS_CLEAN_PATTERNS:
            nxt, n = pat.subn(rep, out)
            if n:
                cleaned_cats.add(cat)
                out = nxt
        for pat, rep, cat in _SYMBOL_CLEAN_PATTERNS:
            nxt, n = pat.subn(rep, out)
            if n:
                cleaned_cats.add(cat)
                out = nxt
        if not is_japanese:
            nxt, n = _ZH_BRACKET_PAT.subn(r"\1", out)
            if n:
                cleaned_cats.add("symbol_noise")
                out = nxt
        return out

    cleaned = _apply_outside_protected(text, _clean_segment)
    return cleaned, sorted(cleaned_cats)
