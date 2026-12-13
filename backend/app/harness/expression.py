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

# L0 系统级极简约束（注入 prompts.build_static，精简 Token 开销同时守住表达底线）
SYSTEM_EXPRESSION_RULES = """## 表达语言与版面约束
- 像头脑清楚、耐心的老师用自然连贯短段讲透道理；仅并列步骤用列表，小标题用“这一步做什么”“哪里容易错”这类直白说法，忌套话开场收尾（如“综上所述/让我们一起探索”）及机械加粗排比。
- 禁用审计/工单/空话腔（如审计、合规审计、安全审计、代码审计、日志审计、门禁驳回、风险项、赋能、抓手、闭环对齐、颗粒度、心智负担，专业课点名除外）；禁止用伪专业恐吓当题干；禁用彩色 Emoji、装饰 `【】`、成串 `***`、`···`、装饰箭头及裸 HTML；数学公式统一用 KaTeX `$...$` / `$$...$$`。
- 事实边界：绝不编造未检索到的笔记内容、逻辑链节点或教材出处。"""

# 任务/技能级极短坏→好对照例（仅在对应技能或出题/总结提示中按需加载，不塞全局 system）
TUTOR_TONE_EXAMPLE = (
    "表达对照：\n"
    "- 坏例子：「综上所述，今天让我们一起探索图的最短路径，赋能你的算法思维，以下是三个核心闭环：1. **定义：**…（直接把全套算法背完）」\n"
    "- 好例子：「先别急着背算法。如果地图上每条路的长度都一样，你以前怎么找从起点到终点的最少步数？先说说你的想法，我们再看边有了不同权重后会卡在哪一步。」"
)

QUIZ_TONE_EXAMPLE = (
    "出题与错题解析对照：\n"
    "- 坏例子：「【安全审计题】某系统遭遇红队渗透触发门禁驳回，请排查风险项 R1/R2 并完成闭环对齐。」\n"
    "- 好例子：「给一张带权有向图，若把其中一条已松弛边的权值改成负数，Dijkstra 算法哪一步会得出错误距离？试着举一个 3 个顶点的反例说明。」\n"
    "错题解析直接写“你错在哪一步、为什么会错、下次怎么避开”，禁止工单编号（如风险项 R1/R2）和恐吓包装。"
)

SUMMARY_TONE_EXAMPLE = (
    "总结入库对照：\n"
    "- 坏例子：「本轮学习形成认知闭环，建议以错题审计为抓手，降低心智负担、细化知识颗粒度。」\n"
    "- 好例子：「这一轮你已经理清了贪心选择在非负权图里为什么成立；下一步重点补两处容易出错的地方：负权边为什么会破坏已确定点的最短距离，以及优先队列里旧距离条目怎么跳过。」"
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

# 仅作抽检提示（不强行替换以免损伤正常语境）的 AI 套话指纹
_CLICHE_LINT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"让我们一起(?:探索|深入|走进)"), "清嗓子开场"),
    (re.compile(r"(?:综上所述|总而言之|毋庸置疑|显而易见的是)"), "套话过渡/总结"),
]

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
        for pat, label in _CLICHE_LINT_PATTERNS:
            for m in pat.finditer(seg):
                issues.append({"category": "ai_cliche", "match": f"{label}:{m.group(0)}"})
                cats.add("ai_cliche")
        return seg

    _apply_outside_protected(text, _scan_segment)
    # 严重违规：审计腔 / 工单腔 / 空话 / 符号噪声 / 恐吓题干
    hard_cats = cats - {"ai_cliche"}
    return {"ok": len(hard_cats) == 0, "issues": issues[:20], "categories": sorted(cats)}


def sanitize_learner_text(text: str, user_text: str = "") -> tuple[str, list[str]]:
    """生成后零延迟清洗：移除审计腔、工单编号、空话与装饰符号噪声，完整保留代码块与公式。"""
    if not text:
        return "", []
    allow_audit = _user_allows_audit(user_text)
    allow_sec = _user_allows_security(user_text)
    cleaned_cats: set[str] = set()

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
