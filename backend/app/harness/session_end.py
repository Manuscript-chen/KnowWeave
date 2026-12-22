"""会话结束流水线：总结（按笔记风格）→ 概念抽取 → 关联建议 → 草稿；确认后写入笔记库 / 知识网 / 复习卡片。"""
from __future__ import annotations

import json
import logging
import re

from .. import config, db
from ..providers.mock import register_mock
from ..providers.registry import embed_texts, llm_for
from ..util import cosine, count_tokens, from_blob, truncate_tokens
from . import assembler, context as ctxeng, expression, prompts, sessions

log = logging.getLogger("kw.session_end")

SUMMARY_SYSTEM_STATIC = f"""你是擅长帮学习者做认知整合与图式沉淀的学习导师。请把用户提供的学习对话（含学习者上传的资料与个人理解）严格按文末指定的笔记风格，整理成一篇**因果扎实、剥离前期误区、保留真实直觉、日后一看就能自己重新推一遍**的 Markdown 学习笔记，并提取干净的知识脉络概念与复习卡。

笔记整理硬性原则（基于生成性学习与图式整合）：
1. **讲透因果骨架，拒绝干瘪罗列**：好笔记要把“为什么会遇到这个问题 → 底层模型与关键机制怎么运作 → 每一步怎么从前提自然推出来 → 换个方案或条件边界会怎样”这条因果链写清楚，让学习者隔几周翻开还能沿着主线自己推演出来，不要写成干瘪的“定义、要点、总结”清单。
2. **多轮纠偏去伪存真，同时保留顿悟直觉**：
   - 教学对话常包含试错和改写认识的过程。若学习者早期有过误解或错解、后经讨论纠正，**绝不把早期错误当成正确结论写进主干**；主干章节只写核验后的准确机制，把曾经走过的弯路与迷思概念收进“哪里容易错”“弯路对比表”或 `> [!warning]` 纠偏提醒，说明当时为什么容易这样想以及反例是什么；
   - 若对话或附件里有学习者自己想通后的直觉、生活类比或标黄重点，必须在开篇用 `> [!abstract] 核心洞察` 提炼出来，并与已有 `[[概念名]]` 双链相连，写得像“学习者真正弄懂后用自己的话写下的复盘笔记”。
3. **跨学科自适应，算例与反例齐全**（严格按本次对话实际学科展开）：
   - 理工、数理与编程类：数学公式用标准 LaTeX（`$...$` 与 `$$...$$`），配 `> [!example]` 可核验的数值或代码算例，并明确标出定理或公式的成立前提与边界反例；
   - 法学、人文、社科、外语与艺术类：不生硬套数学公式，围绕构成要件、核心论点、典型案例、语境例句或制度例外展开；
   - 若对话含分步白板（`[白板图解：...]`），把白板表达的空间结构与比喻自然写成清晰文字融入推导，**绝不**粘贴裸 `<svg>` 源码；
   - 结尾用“完整逻辑链”和 `> [!success] 一句话` 干净收尾，自然嵌入已有 `[[双链]]` 与 2–4 个 `#标签`；
   - 有实质讨论内容时写透写实（通常 900–2500 字，除“一页纸速记”控制在 450–650 字外）；若对话只有几句寒暄，则如实精炼整理，绝不编造“学生说过的话”或未讨论过的概念。
4. **严格落实现选笔记风格的版式重构**：当学习者切换风格（如“康奈尔笔记”“原子卡片”“问答式”“教科书式”“一页纸速记”“深度逻辑推导”），正文的**版式和信息组织必须随之实质重构**，绝不只改一两行标注；使用 Markdown 表格（如康奈尔双栏表）时，单元格内严禁出现原始换行符或独立成行的无序列表，多条要点统一用 `<br>` 分隔。
5. **干净的标题与原子概念名（不把口语问句当概念）**：
   - `title` 必须是精炼的学科标题（如 `原码、反码与补码的来历`），绝不能照搬 `我现在想问你一些关于…` 之类的对话原句；
   - `concepts[].name` 必须是 2–14 字的干净学科术语（如 `补码`、`模运算群`、`反码`、`原码`），绝不混入“我”“想问”“一些关于”等口语碎片；单科笔记不混入外学科杂项概念与标签；
   - `cards` 里的每张复习卡紧扣提取练习原则：正面直问一个关键因果、成立前提或易错边界，背面给简洁准确的推理式回答，不写死记硬背的填空废话。
6. **清晰平实的人话书面表达与国标标点规范**：
   - 像头脑清楚的好老师写给学生的讲义：段落自然推进，句子靠真实逻辑衔接（顺口用“所以、不过、接着、反过来”即可，不强行堆砌“由于、在此基础上、进而、然而、综上所述”等僵硬论文套词，也不要连续三句以上无衔接的碎句电报腔）；善用“梳理、厘清、剖析、界定、归因、核验”等准确动词替代模糊口水话；
   - 正面直接把机制和前提说透，不反复套用“不是……而是……”“并非……而是……”“不仅是……更是……”等空洞反差模板；
   - 简体中文正文统一全角标点与国标双弯引号“”（不用直角引号），并列词用顿号“、”或“与、及、或”（正文不用斜杠“/”和中圆点“·”乱拼并列词，量纲与专名除外），含逗号的长分句用分号“；”，每段破折号“——”不超过 1 处；不用审计、门禁驳回、风险项、赋能、抓手、闭环对齐、颗粒度、心智负担等空话，不用彩色 Emoji、装饰 `【】` 或 `***`。
{expression.SUMMARY_TONE_EXAMPLE}

请严格按以下 JSON 格式输出（注意 JSON 字符串内的反斜杠如 LaTeX 公式请正确转义为 `\\\\`）：
{{"title": "精炼学科笔记标题", "subject": "学科（单个主学科名，如 计算机组成原理 / 操作系统 / 高等数学）", "folder": "建议单层文件夹名（严禁包含斜杠/或逗号,；多学科交叉请填 综合笔记）", "body": "完整深度 Markdown 笔记正文",
 "concepts": [{{"name": "2-14字干净概念名", "subject": "学科", "summary": "一句话讲清本质与作用", "mastery": 0.0-1.0}}],
 "cards": [{{"front": "直击核心因果或边界条件的复习提问", "back": "简洁准确的推理式答案"}}],
 "parking": ["对话中提到但暂未展开的延伸话题"],
 "open_questions": ["学习者仍未完全打通的疑问"]}}"""

SUMMARY_USER_TEMPLATE = """学习对话：
{dialog}

知识网已有概念双链词表（正文中出现相关概念时优先复用这里的精确名称写 `[[概念名]]`，避免造断链）：{existing_concepts}

当前指定笔记风格与排布规范：
笔记风格：{style_name}
结构要求：{structure}
语气定位：{tone}
本风格强制排布规范：{instructions}"""

# 兼容别名（保留供既有引用读取）
SUMMARY_PROMPT = SUMMARY_SYSTEM_STATIC + "\n\n" + SUMMARY_USER_TEMPLATE

MARKDOWN_FALLBACK_PROMPT = """请将下面这段学习对话与附件，按“{style_name}”风格整理成一篇因果扎实、好读可复盘的 Markdown 学习笔记。
风格要求：{instructions}
硬性要求：
- 第一行输出：`TITLE: <精炼学科标题>`
- 第二行输出：`SUBJECT: <学科名>`
- 第三行输出：`CONCEPTS: <2-6个干净概念名，用中文顿号分隔>`
- 第四行输出：`---`
- 从第五行起直接输出完整 Markdown 笔记正文（含 `> [!abstract] 核心洞察`、分节因果推导、LaTeX 公式 `$...$` 与 `$$...$$`、`> [!example]` 具体算例、对比表或纠偏提醒、`[[双链]]`、`#标签`、`> [!success] 一句话`；用清晰平实的人话书面表达，正面直接立论，统一全角标点与双弯引号“”，不用斜杠或中圆点拼接并列词）。不要包裹在 JSON 里。

学习对话与资料：
{dialog}"""

LINK_PROMPT = """下面是本次学到的概念，以及知识网中已有的候选概念。请判断它们之间真正成立的学科关系。
关系类型：prereq（前置：学 B 前需要 A）、extend（延伸）、similar（相似/同构）、contrast（对比/易混）、apply（应用）、cross（跨学科同一思想）、part（组成）。
规则：只给出确有把握、对学习有实际帮助的关系，每条附一句“为什么相关”；不要把近乎同名的词强行互连。
本次概念：{new}
已有候选：{cands}
只输出 JSON：{{"links": [{{"from": "概念名", "to": "概念名", "type": "关系类型", "reason": "理由", "confidence": 0.0-1.0}}]}}"""

_BAD_CONCEPT_RE = re.compile(
    r"(?:我现在|我想问|想问你|请问|帮我|告诉我|怎么理解|为什么会|一些关于|的问题$|这个问题|这是我的|学习梳理|新对话)"
)


def _clean_concept_name(name: str) -> str:
    s = re.sub(r"^[\s#*\-•·\d\.、\[\]（）()【】「」『』]+|[\s\[\]（）()【】「」『』？?！!。，,：:]+$", "", str(name or "")).strip()
    return s


def _is_valid_concept_name(name: str) -> bool:
    s = _clean_concept_name(name)
    if len(s) < 2 or len(s) > 22:
        return False
    if _BAD_CONCEPT_RE.search(s):
        return False
    if len(s) > 14 and any(ch in s for ch in ("，", "。", "？", "?", "！", "!", "的", "了", "吗", "呢")):
        return False
    return True


def _repair_and_parse_json(raw: str) -> dict | None:
    """容错解析包含 LaTeX 反斜杠（如 \\to / \\text / \\frac / \\equiv / \\pmod）的模型 JSON 输出。"""
    from ..util import parse_json
    if not raw or not raw.strip():
        return None
    parsed = parse_json(raw)
    return parsed if isinstance(parsed, dict) else None


_SB_FENCE_RE = re.compile(r"```stepboard[ \t]*\r?\n([\s\S]*?)```", re.I)


def _compact_stepboard_for_summary(text: str) -> str:
    if not text or "```stepboard" not in text.lower():
        return text

    def _repl(m: re.Match) -> str:
        body = m.group(1) or ""
        tm = re.search(r"(?:^|\n)\s*title\s*[:：]\s*([^\n]+)", body, re.I)
        am = re.search(r"(?:^|\n)\s*alt\s*[:：]\s*([^\n]+)", body, re.I)
        title = (tm.group(1).strip() if tm else "分步白板图")[:48]
        alt = (am.group(1).strip() if am else "")[:120]
        return f"[白板图解：{title}" + (f" — {alt}]" if alt else "]")

    return _SB_FENCE_RE.sub(_repl, text)


def _tail_truncate_tokens(text: str, max_tokens: int) -> str:
    """从尾部向前保留最多 max_tokens 的最新文本，确保末尾核心讨论不被截丢。"""
    s = str(text or "")
    if max_tokens <= 0 or not s:
        return ""
    if count_tokens(s) <= max_tokens:
        return s
    lo, hi = 0, len(s)
    while lo < hi:
        mid = (lo + hi) // 2
        if count_tokens(s[mid:]) <= max_tokens:
            hi = mid
        else:
            lo = mid + 1
    return "…" + s[hi:].lstrip()


_MULTI_FOLDER_SEP_RE = re.compile(r"[/\\,，、;；|]+")
_UNSAFE_FOLDER_CHAR_RE = re.compile(r'[<>:"|?*\x00-\x1f]+')
_IDEA_PREFIX_RE = re.compile(r"^(?:想法|顿悟|疑问|易错|摘录|思维模型)\s*[·•：:\-]\s*")
_GENERIC_NOTE_BUCKETS: frozenset[str] = frozenset({
    "", "综合笔记", "学习笔记", "综合学习", "我的笔记", "未分类", "根目录", "学习梳理", "对话摘录",
})


def _strip_idea_prefix(text: str | None) -> str:
    return _IDEA_PREFIX_RE.sub("", str(text or "").strip()).strip()


def _infer_session_subject(text_hint: str, fallback_folder: str = "") -> str:
    """结合学科规则推断真实学科；忽略泛化目录占位名。"""
    from ..learn import daily_plan as _dp
    inferred = _dp._infer_discipline(text_hint, "")
    if inferred:
        return inferred
    fb = str(fallback_folder or "").strip()
    if fb and fb not in _GENERIC_NOTE_BUCKETS:
        fb_disc = _dp._infer_discipline(fb, "")
        return fb_disc or fb
    return ""


def _sanitize_note_folder(raw_folder: str | None, fallback_subject: str = "") -> str:
    """清洗笔记目录名中的斜杠与逗号，多学科交叉统一归入单层目录，绝不建出嵌套/混合怪异目录。"""
    raw = str(raw_folder or "").strip().strip("/\\.,，、;； ")
    fb = str(fallback_subject or "").strip().strip("/\\.,，、;； ")
    if (not raw or raw in _GENERIC_NOTE_BUCKETS) and fb and fb not in _GENERIC_NOTE_BUCKETS:
        raw = fb
    if not raw:
        return ""
    has_list_sep = bool(re.search(r"[,，、;；]", raw))
    segs: list[str] = []
    for part in _MULTI_FOLDER_SEP_RE.split(raw):
        cleaned = _UNSAFE_FOLDER_CHAR_RE.sub("", part).replace("..", "").strip(" .")
        if cleaned and cleaned not in segs:
            segs.append(cleaned)
    if not segs:
        return ""
    if len(segs) >= 3 or (len(segs) >= 2 and has_list_sep):
        if fb and fb not in _GENERIC_NOTE_BUCKETS and not re.search(r"[/\\,，、;；]", fb):
            return fb[:32]
        return "综合笔记"
    # 单层目录：去除斜杠嵌套，仅保留首个干净主学科名
    return segs[0][:32]


_PLACEHOLDER_AUTO_TAGS: frozenset[str] = frozenset({
    "标签", "tag", "tags", "知识点", "关键词", "示例", "待补充", "分类",
})


def _sanitize_tag_token(raw_tag: str) -> str:
    """清洗单个自动标签：剥除想法前缀与前导 #、剔除占位词与未闭合括号碎片。"""
    s = _strip_idea_prefix(str(raw_tag or "").strip().lstrip("#"))
    if not s:
        return ""
    open_stack: list[int] = []
    drop_indices: set[int] = set()
    for idx, ch in enumerate(s):
        if ch in ("(", "（"):
            open_stack.append(idx)
        elif ch in (")", "）"):
            if open_stack:
                open_stack.pop()
            else:
                drop_indices.add(idx)
    if open_stack:
        s = s[: open_stack[0]]
    elif drop_indices:
        s = "".join(ch for i, ch in enumerate(s) if i not in drop_indices)
    # 若仅含外层平衡英文括号备注且整体超过 16 字符，保留干净核心术语；否则保持平衡
    s = re.sub(r"\s+", " ", s).strip()
    t = _clean_concept_name(s)
    if not t or t.casefold() in _PLACEHOLDER_AUTO_TAGS:
        return ""
    if not _is_valid_concept_name(t):
        return ""
    return t


_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")
_FENCE_LINE_RE = re.compile(r"^\s*(```|~~~)")
_NON_TABLE_BLOCK_RE = re.compile(r"^\s*(?:#{1,6}\s|>|```|~~~|(?:---|\*\*\*|___)\s*$)")


def _split_table_cells(row: str) -> list[str]:
    """将一行 Markdown 表格按未转义的 `|` 切分为单元格列表。"""
    s = row.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells: list[str] = []
    cur: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n and s[i + 1] == "|":
            cur.append("\\|")
            i += 2
            continue
        if ch == "|":
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
        i += 1
    cells.append("".join(cur).strip())
    return cells


def _format_table_row(cells: list[str], col_count: int) -> str:
    padded = list(cells)
    if len(padded) < col_count:
        padded.extend([""] * (col_count - len(padded)))
    elif len(padded) > col_count and col_count > 0:
        padded = padded[: col_count - 1] + [" \\| ".join(padded[col_count - 1 :])]
    return "| " + " | ".join(c.strip() for c in padded) + " |"


def _repair_markdown_tables(md: str) -> str:
    """确定性修复康奈尔等 Markdown 表格中被模型硬换行/子列表打断的行，将其合并为同格 `<br>` 续行并齐列。"""
    text = str(md or "")
    if "|" not in text:
        return text
    lines = text.splitlines()
    out: list[str] = []
    in_fence = False
    fence_tok = ""
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        fm = _FENCE_LINE_RE.match(line)
        if fm:
            tok = fm.group(1)
            if not in_fence:
                in_fence = True
                fence_tok = tok
            elif tok == fence_tok:
                in_fence = False
                fence_tok = ""
            out.append(line)
            i += 1
            continue
        if in_fence:
            out.append(line)
            i += 1
            continue

        # 检测表头行 + 分隔行
        if "|" in line and i + 1 < n and _TABLE_SEP_RE.match(lines[i + 1]):
            header_cells = _split_table_cells(line)
            sep_cells = _split_table_cells(lines[i + 1])
            col_count = max(len(header_cells), len(sep_cells), 2)
            out.append(_format_table_row(header_cells, col_count))
            out.append("| " + " | ".join("---" for _ in range(col_count)) + " |")
            i += 2

            rows: list[list[str]] = []
            row_open = False
            while i < n:
                cur = lines[i]
                if _FENCE_LINE_RE.match(cur):
                    break
                stripped = cur.strip()
                if not stripped:
                    # 若当前行尚未补齐列且下一非空行是续行，则跳过误插空行并继续合并；否则正常结束表格
                    if row_open and i + 1 < n and lines[i + 1].strip() and not _NON_TABLE_BLOCK_RE.match(lines[i + 1]):
                        i += 1
                        continue
                    break
                if _NON_TABLE_BLOCK_RE.match(cur):
                    break

                if stripped.startswith("|"):
                    cells = _split_table_cells(cur)
                    ends_pipe = stripped.endswith("|") and not stripped.endswith("\\|")
                    rows.append(cells)
                    row_open = (not ends_pipe) or (len(cells) < col_count)
                    i += 1
                    continue

                # 不以 `|` 开头：若已有前一行，则视为被硬换行打断的单元格续行（常见于 `- 要点` / `1. 步骤`）
                if rows:
                    ends_pipe = stripped.endswith("|") and not stripped.endswith("\\|")
                    cont = stripped[:-1].strip() if ends_pipe else stripped
                    if cont:
                        if rows[-1][-1]:
                            rows[-1][-1] = f"{rows[-1][-1]}<br>{cont}"
                        else:
                            rows[-1][-1] = cont
                    if ends_pipe and len(rows[-1]) >= col_count:
                        row_open = False
                    i += 1
                    continue
                break

            for r_cells in rows:
                out.append(_format_table_row(r_cells, col_count))
            continue

        out.append(line)
        i += 1
    return "\n".join(out)


def _extract_auto_tags(
    concepts: list | None,
    body: str = "",
    existing_tags: list | None = None,
    limit: int = 6,
    *,
    target_subject: str = "",
    note_title: str = "",
) -> list[str]:
    """提取或自动回填本场核心概念作为笔记 frontmatter tags（剥离想法前缀、屏蔽占位废词、过滤外学科杂项并去重）。"""
    from ..graph import subjects as _subj

    canon_target = _subj.normalize_subject_label(target_subject) if target_subject else ""
    title_low = str(note_title or "").casefold()
    out: list[str] = []
    seen: set[str] = set()

    def _is_cross_subject_intruder(token: str) -> bool:
        if not canon_target or not token:
            return False
        if token.casefold() in title_low:
            return False
        inferred = _subj.infer_subject_from_text(token)
        if not inferred:
            return False
        return not _subj.are_subjects_same_track(canon_target, inferred)

    def _push(raw_tag: str) -> None:
        t = _sanitize_tag_token(raw_tag)
        if not t or _is_cross_subject_intruder(t):
            return
        k = t.casefold()
        if k not in seen and len(out) < limit:
            seen.add(k)
            out.append(t)

    if isinstance(existing_tags, list):
        for t in existing_tags:
            _push(str(t or ""))
    if out:
        return out

    if isinstance(concepts, list):
        for c in concepts:
            if isinstance(c, dict):
                _push(str(c.get("name") or ""))
            elif isinstance(c, str):
                _push(c)

    if len(out) < 2 and body:
        for w in re.findall(r"\[\[([^\]]+)\]\]", body):
            _push(w.split("|")[0].split("#")[0])
        if len(out) < 2:
            # 仅提取正文内非标题行的 #标签（跳过占位词与未闭合括号）
            for m_tag in re.finditer(r"(?:^|[\s，。；、（(])#([\u4e00-\u9fffA-Za-z0-9_+-]{2,20})", body):
                _push(m_tag.group(1))
    return out[:limit]


def _build_dialog_with_attachments(msgs: list[dict], max_tokens: int = 11000) -> str:
    """组装对话与上传附件（脱水原始 SVG 并纳入学习者标黄重点）；超长时采用头尾均衡保留（前 35% 背景 + 保底后 55% 最新对话），绝不丢掉近期讨论。"""
    head_budget = max(400, int(max_tokens * 0.35))
    tail_budget = max(600, int(max_tokens * 0.55))
    per_msg_cap = min(1400, max(240, tail_budget // 4))
    per_att_cap = min(2800, max(400, tail_budget // 2))
    parts: list[str] = []
    for m in msgs:
        role_lbl = "我" if m["role"] == "user" else "导师"
        raw_c = _compact_stepboard_for_summary(str(m.get("content") or "").strip())
        content = truncate_tokens(raw_c, per_msg_cap)
        block = f"{role_lbl}：{content}" if content else f"{role_lbl}：（发送了附件）"
        meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
        hls = [str(h.get("text") or "").strip() for h in (meta.get("highlights") or []) if isinstance(h, dict) and str(h.get("text") or "").strip()]
        if hls:
            block += "\n[学习者标黄重点：" + "；".join(hls[:6])[:320] + "]"
        atts = meta.get("attachments") or []
        for a in atts:
            if not isinstance(a, dict):
                continue
            fname = str(a.get("filename") or "附件").strip()
            atxt = str(a.get("text") or "").strip()
            if atxt:
                block += f"\n\n[学习者上传附件：{fname}]\n{truncate_tokens(atxt, per_att_cap)}\n[/附件]"
        parts.append(block)
    full_text = "\n\n".join(parts)
    if count_tokens(full_text) <= max_tokens:
        return full_text

    # 1) 保底保留最后 55% 的最新对话（按消息完整度优先，确保步 12-14 等尾部核心讨论完整入笔记）
    tail_parts: list[str] = []
    tail_used = 0
    tail_start_idx = len(parts)
    for idx in range(len(parts) - 1, -1, -1):
        p = parts[idx]
        pt = count_tokens(p) + 2
        if tail_used + pt <= tail_budget:
            tail_parts.append(p)
            tail_used += pt
            tail_start_idx = idx
        elif not tail_parts:
            head_snip = truncate_tokens(p, min(180, tail_budget // 3))
            tail_snip = _tail_truncate_tokens(p, max(120, tail_budget - min(200, tail_budget // 3)))
            tail_parts.append(f"{head_snip}\n...\n{tail_snip}")
            tail_used = tail_budget
            tail_start_idx = idx
            break
        else:
            break
    tail_parts.reverse()

    # 2) 保留前 35% 的开局背景与前期主线
    head_parts: list[str] = []
    head_used = 0
    head_end_idx = 0
    for idx in range(0, tail_start_idx):
        p = parts[idx]
        pt = count_tokens(p) + 2
        if head_used + pt <= head_budget:
            head_parts.append(p)
            head_used += pt
            head_end_idx = idx + 1
        elif not head_parts:
            head_parts.append(truncate_tokens(p, head_budget))
            head_used = head_budget
            head_end_idx = idx + 1
            break
        else:
            break

    omitted_cnt = max(0, tail_start_idx - head_end_idx)
    if omitted_cnt == 0 and head_parts and tail_parts:
        return "\n\n".join([*head_parts, *tail_parts])
    if head_parts and tail_parts:
        marker = f"\n\n[...中间省略 {omitted_cnt} 条过渡对话，已完整保留开局背景与最近 {len(tail_parts)} 条最新讨论...]\n\n"
        return "\n\n".join(head_parts) + marker + "\n\n".join(tail_parts)
    return "\n\n".join(tail_parts or head_parts)


def _mock_summary(req) -> str:
    from ..util import extract_topic

    text = req.messages[-1].content
    dialog = text.split("对话：", 1)[-1].split("知识网已有概念双链词表：", 1)[0]
    users = re.findall(r"我：(.+)", dialog)
    topic = extract_topic(users[0] if users else "学习笔记", "学习笔记")
    style = re.search(r"笔记风格：(.+)", text)
    low = f"{topic} {dialog[:400]}".lower()
    if re.search(r"傅里叶|fourier|微积分|导数|积分|矩阵|概率|数学", low):
        subj, rel_concept = "数学", "三角函数"
        extra_line = "- **公式**：$$f(x)=\\frac{a_0}{2}+\\sum_{n=1}^{\\infty}(a_n\\cos nx+b_n\\sin nx)$$" if "傅里叶" in low else "- **关键关系**：梳理前提条件与推导步骤"
    elif re.search(r"数据结构|算法|链表|树|图|操作系统|网络|数据库|sql|python|c\+\+", low):
        subj, rel_concept = "计算机科学", "复杂度分析"
        extra_line = "- **核心权衡**：对比不同结构在查询、插入、删除上的时间与空间开销"
    elif re.search(r"数字电路|嵌入式|单片机|stm32|寄存器|中断|逻辑门", low):
        subj, rel_concept = "电子与嵌入式", "时序逻辑"
        extra_line = "- **关键约束**：关注信号时序、寄存器配置与硬件边界条件"
    else:
        subj, rel_concept = "综合学习", "前置概念"
        extra_line = "- **关键要点**：对照核心定义、推导过程与适用边界"
    style_label = style.group(1).strip() if style else "深度逻辑推导"
    if "康奈尔" in style_label:
        body = (
            f"> [!abstract] 核心洞察\n> 围绕「{topic}」把底层动机与关键机制串联起来，避免死记硬背结论。\n\n"
            f"## 线索提问 × 推演笔记\n\n"
            f"| 线索提问 | 核心推演与验证 |\n| --- | --- |\n"
            f"| 为什么需要「{topic}」？ | 围绕「{topic}」建立与 [[{rel_concept}]] 的因果联系，解决朴素方案的边界缺陷。 |\n"
            f"| 最核心的推导或机制是什么？ | {extra_line.lstrip('- ')} |\n"
            f"| 哪里最容易混淆或踩坑？ | 忽略前提假设与边界失效条件。 |\n\n"
            f"## 底部核心总结\n> [!success] 一句话\n> {topic}的核心在于厘清基本定义、因果机制与适用边界。\n"
        )
    elif "大纲" in style_label or "outline" in style_label.lower():
        body = (
            f"## 核心大纲 · {topic}\n"
            f"- **一、核心定义**：围绕“{topic}”建立与 [[{rel_concept}]] 的结构关联。\n"
            f"- **二、关键要点**：{extra_line.lstrip('- ')}\n"
            f"- **三、易错边界**：注意前提假设与边界失效条件。\n\n"
            f"## 待确认疑问\n- 暂无\n"
        )
    else:
        body = (
            f"> [!abstract] 核心洞察\n> “{topic}”由底层结构与 [[{rel_concept}]] 自然推演而来，理解它需要先抓住背后的约束条件。\n\n"
            f"## 问题起点与底层模型\n"
            f"面对复杂对象的分解与刻画，朴素直觉往往在边界处失效；引入“{topic}”的核心动机，是把问题映射到可分析的底层模型里。\n\n"
            f"## 逐步推导与机制建立\n"
            f"1. **前提假设**：明确对象所属空间与成立条件，承接 [[{rel_concept}]]。\n"
            f"2. **核心机制**：{extra_line.lstrip('- ')}\n"
            f"3. **因果收束**：每一步变换都由上一步的不变量驱动，而不是凭空套公式。\n\n"
            f"> [!example] 具体算例验证\n> 代入典型边界条件逐步验算，可以直观确认“{topic}”在正例成立而在破坏前提时失效。\n\n"
            f"## 完整逻辑链\n"
            f"问题动机 → 底层模型 → [[{rel_concept}]] → {topic}核心推导 → 边界检验\n\n"
            f"> [!success] 一句话\n> 理解“{topic}”的关键，是抓牢它从底层模型推演出来的因果链条与成立边界。\n"
        )
    return json.dumps(
        {"title": topic, "subject": subj, "folder": subj, "body": body,
         "concepts": [{"name": topic, "subject": subj, "summary": f"{topic}的核心定义与适用边界", "mastery": 0.6}],
         "cards": [{"front": f"“{topic}”最核心的判断标准或适用前提是什么？", "back": "明确定义、关键机制以及边界失效条件。"}],
         "parking": [], "open_questions": []},
        ensure_ascii=False,
    )


def _mock_links(req) -> str:
    text = req.messages[-1].content
    new = re.search(r"本次概念：(.+)", text)
    cands = re.search(r"已有候选：(.+)", text)
    names = [n.strip() for n in (new.group(1) if new else "").split("、") if n.strip()]
    cnames = [c.strip() for c in (cands.group(1) if cands else "").split("、") if c.strip()]
    links = []
    for n in names[:1]:
        for i, c in enumerate(cnames[:3]):
            links.append({"from": c, "to": n, "type": "prereq" if i == 0 else "similar", "reason": f"{c}与{n}在思想上相关", "confidence": 0.7 - i * 0.1})
    return json.dumps({"links": links}, ensure_ascii=False)


register_mock("session_summary", _mock_summary)
register_mock("link_suggest", _mock_links)


async def _candidate_concepts(names: list[str], k: int = 8) -> list[dict]:
    rows = db.q("SELECT id, name, subject, embedding FROM concepts WHERE embedding IS NOT NULL AND kind='concept'")
    if not rows or not names:
        return []
    vecs = await embed_texts(names)
    scored: dict[str, tuple[float, dict]] = {}
    for v in vecs:
        for r in rows:
            rname = str(r.get("name") or "")
            if rname in names or not _is_valid_concept_name(rname):
                continue
            e = from_blob(r["embedding"])
            if e is None or len(e) != len(v):
                continue
            s = cosine(v, e)
            if s > scored.get(r["id"], (0, None))[0]:
                scored[r["id"]] = (s, r)
    best = sorted(scored.values(), key=lambda x: -x[0])[:k]
    return [{"id": r["id"], "name": r["name"], "subject": r["subject"], "sim": round(s, 3)} for s, r in best]


async def _build_summary_payload(session_id: str, style_id: str | None = None) -> dict:
    from .seed import settings
    s = sessions.get_session(session_id)
    if not s:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_CHAT_SESSION_NOT_FOUND", params={"session_id": session_id})
    style = prompts.note_style(style_id or (s.get("settings") or {}).get("note_style") or settings().get("default_note_style"))
    msgs = [
        m for m in sessions.list_messages(session_id)
        if m["role"] in ("user", "assistant")
        and (m.get("content") or ((m.get("meta") or {}).get("attachments")))
    ]
    if not msgs:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_CHAT_SESSION_EMPTY", params={"session_id": session_id})
    dialog = _build_dialog_with_attachments(msgs)
    from ..graph import subjects as _subj
    sess_subj = str(s.get("topic") or s.get("title") or "").strip()
    existing_vocab = "暂无"
    try:
        canon_sess_subj = _subj.normalize_subject(sess_subj, f"{sess_subj} {dialog[:600]}")
        dialog_low = dialog.casefold()
        rows_c = db.q(
            "SELECT name, subject, note_path FROM concepts "
            "WHERE COALESCE(kind,'concept')!='idea' ORDER BY mastery DESC, updated DESC LIMIT 80"
        )
        valid_cnames: list[str] = []
        for r in rows_c:
            nm = _clean_concept_name(r.get("name") or "")
            if not _is_valid_concept_name(nm):
                continue
            mentioned = len(nm) >= 2 and nm.casefold() in dialog_low
            if canon_sess_subj and not mentioned:
                c_subj = _subj.normalize_subject(
                    r.get("subject"),
                    nm,
                    note_path=str(r.get("note_path") or ""),
                )
                if not c_subj or not _subj.are_subjects_same_track(canon_sess_subj, c_subj):
                    continue
            valid_cnames.append(nm)
        if valid_cnames:
            existing_vocab = "、".join(f"[[{nm}]]" for nm in list(dict.fromkeys(valid_cnames))[:18])
    except Exception:  # noqa: BLE001
        log.debug("Failed loading existing concept vocabulary for session summary", exc_info=True)
    # 会话总结前先将本会话暂存的普通问答记忆缓冲合批抽取落库
    try:
        from . import hooks as _hooks
        await _hooks.flush_pending_memory_buffer(session_id)
    except Exception:  # noqa: BLE001
        log.debug("Failed flushing pending memory buffer before session summary %s", session_id, exc_info=True)
    # 静态规则上提至纯静态 system（跨会话 & 切风格 100% 字节稳定），user 严格按 dialog → existing_concepts → style 排序
    summary_user_payload = SUMMARY_USER_TEMPLATE.format(
        dialog=dialog,
        existing_concepts=existing_vocab,
        style_name=style.get("name"),
        structure="、".join(style.get("structure", [])),
        tone=style.get("tone", ""),
        instructions=style.get("instructions", ""),
    )
    assembled = assembler.build_scenario_prompt(
        "session_summary",
        task_payload=summary_user_payload,
        session_settings=s.get("settings") or {},
        include_learner=True,
        subject=sess_subj,
    )
    summary_static_sys = f"{assembled.system_static}\n\n{SUMMARY_SYSTEM_STATIC}"
    sum_llm = llm_for("summarize")
    is_mock_model = str(sum_llm.model.get("provider") or "").lower() == "mock"
    data = None
    try:
        res = await sum_llm.complete(
            assembled.user_prompt,
            system=summary_static_sys,
            system_dynamic=assembled.system_dynamic,
            purpose="session_summary",
            session_id=session_id,
            temperature=0.35,
            max_tokens=4096,
            json_mode=True,
        )
        data = _repair_and_parse_json(res.text)
    except Exception:  # noqa: BLE001
        data = None

    # 若含大量 LaTeX 导致 JSON 解析失败，自动退回纯 Markdown 文本生成（不丢失深度内容，绝不退回原始对话截断）
    if (not isinstance(data, dict) or not str(data.get("body") or "").strip()) and not is_mock_model:
        try:
            fb_prompt = MARKDOWN_FALLBACK_PROMPT.format(
                style_name=style.get("name"),
                instructions=style.get("instructions", ""),
                dialog=dialog,
            )
            fb_txt = await sum_llm.text(
                fb_prompt,
                system=assembled.system_static,
                purpose="summarize",
                session_id=session_id,
                temperature=0.35,
                max_tokens=4096,
            )
            if fb_txt and fb_txt.strip():
                title_m = re.search(r"^TITLE:\s*(.+)$", fb_txt, re.M)
                subj_m = re.search(r"^SUBJECT:\s*(.+)$", fb_txt, re.M)
                conc_m = re.search(r"^CONCEPTS:\s*(.+)$", fb_txt, re.M)
                body_part = re.split(r"(?m)^---\s*$", fb_txt, maxsplit=1)[-1].strip() if "---" in fb_txt else fb_txt.strip()
                c_names = [
                    _clean_concept_name(x)
                    for x in re.split(r"[、,，;；]", conc_m.group(1) if conc_m else "")
                    if _is_valid_concept_name(x)
                ]
                subj_val = (subj_m.group(1).strip() if subj_m else "") or "综合学习"
                data = {
                    "title": (title_m.group(1).strip() if title_m else "") or s["title"],
                    "subject": subj_val,
                    "folder": subj_val,
                    "body": body_part,
                    "concepts": [{"name": cn, "subject": subj_val, "summary": f"围绕「{cn}」的核心机制梳理", "mastery": 0.65} for cn in c_names[:6]],
                    "cards": [],
                    "parking": [],
                    "open_questions": [],
                }
        except Exception:  # noqa: BLE001
            pass

    if not isinstance(data, dict) or not str(data.get("body") or "").strip():
        fb_body = dialog if len(dialog) <= 2400 else (dialog[:900] + "\n\n...\n\n" + dialog[-1400:])
        data = {"title": s["title"], "subject": "", "folder": "", "body": fb_body, "concepts": [], "cards": [], "parking": []}

    # 零延迟清洗总结草稿中的审计腔/空话/符号噪声与潜在受损 LaTeX 控制字符（保留公式与代码块）
    from ..util import repair_corrupted_latex_text
    topic_ctx = f"{s.get('title', '')} {dialog[:300]}"
    raw_title = repair_corrupted_latex_text(str(data.get("title") or s["title"]).strip())
    if _BAD_CONCEPT_RE.search(raw_title) and len(raw_title) > 14:
        h1_m = re.search(r"(?m)^#\s+(.+)$", str(data.get("body") or ""))
        if h1_m and not _BAD_CONCEPT_RE.search(h1_m.group(1)):
            raw_title = h1_m.group(1).strip()
    data["title"], _ = expression.sanitize_learner_text(raw_title, topic_ctx)
    raw_body_fixed = repair_corrupted_latex_text(str(data.get("body") or ""))
    data["body"], _ = expression.sanitize_learner_text(raw_body_fixed, topic_ctx)
    data["body"] = _repair_markdown_tables(data["body"])
    if isinstance(data.get("cards"), list):
        for card in data["cards"]:
            if isinstance(card, dict):
                if card.get("front"):
                    card["front"], _ = expression.sanitize_learner_text(repair_corrupted_latex_text(str(card["front"])), topic_ctx)
                if card.get("back"):
                    card["back"], _ = expression.sanitize_learner_text(repair_corrupted_latex_text(str(card["back"])), topic_ctx)

    raw_subj = str(data.get("subject") or "").strip()
    pre_names = [
        _clean_concept_name(_strip_idea_prefix(c.get("name") or ""))
        for c in (data.get("concepts") if isinstance(data.get("concepts"), list) else [])
        if isinstance(c, dict)
    ]
    if not raw_subj or raw_subj in _GENERIC_NOTE_BUCKETS:
        hint_blob = f"{s.get('topic') or ''} {s.get('title') or ''} {data['title']} {' '.join(n for n in pre_names[:4] if n)}"
        inferred_subj = _infer_session_subject(hint_blob, str(data.get("folder") or ""))
        if inferred_subj:
            raw_subj = inferred_subj
            data["subject"] = raw_subj
    canon_note_subj = _subj.normalize_subject(raw_subj, f"{data['title']} {s.get('topic') or ''}")
    if canon_note_subj:
        raw_subj = canon_note_subj
        data["subject"] = raw_subj
    title_low = str(data.get("title") or "").casefold()

    clean_concepts: list[dict] = []
    seen_cn: set[str] = set()
    for c in data.get("concepts", []) if isinstance(data.get("concepts"), list) else []:
        if not isinstance(c, dict):
            continue
        cn = _clean_concept_name(_strip_idea_prefix(c.get("name") or ""))
        if not _is_valid_concept_name(cn) or cn.casefold() in seen_cn:
            continue
        # 单科笔记总结严禁顺手把外学科杂项概念（如在操作系统笔记里混进 B+树）写入概念列表
        if canon_note_subj and cn.casefold() not in title_low:
            c_subj_norm = _subj.normalize_subject(c.get("subject"), cn)
            if c_subj_norm and not _subj.are_subjects_same_track(canon_note_subj, c_subj_norm):
                continue
        seen_cn.add(cn.casefold())
        c_sum, _ = expression.sanitize_learner_text(repair_corrupted_latex_text(str(c.get("summary") or "")), topic_ctx)
        c_final_subj = _subj.normalize_subject(c.get("subject"), cn) or raw_subj
        clean_concepts.append({**c, "name": cn, "subject": c_final_subj, "summary": c_sum})
    data["concepts"] = clean_concepts

    data["folder"] = _sanitize_note_folder(data.get("folder") or raw_subj, fallback_subject=raw_subj)
    data["tags"] = _extract_auto_tags(
        clean_concepts,
        body=str(data.get("body") or ""),
        existing_tags=data.get("tags") if isinstance(data.get("tags"), list) else None,
        target_subject=canon_note_subj,
        note_title=str(data.get("title") or ""),
    )

    names = [c["name"] for c in clean_concepts]
    cands = await _candidate_concepts(names)
    links = []
    if names and cands:
        ld = await llm_for("extract").json(LINK_PROMPT.format(new="、".join(names), cands="、".join(c["name"] for c in cands)),
                                           purpose="link_suggest", session_id=session_id, default={"links": []})
        valid = set(names) | {c["name"] for c in cands}
        seen_pair: set[tuple[str, str]] = set()
        for l in (ld or {}).get("links", []) if isinstance(ld, dict) else []:
            if not isinstance(l, dict):
                continue
            src, dst = str(l.get("from") or "").strip(), str(l.get("to") or "").strip()
            if src not in valid or dst not in valid or src == dst:
                continue
            if not (_is_valid_concept_name(src) and _is_valid_concept_name(dst)):
                continue
            if src.casefold() in dst.casefold() or dst.casefold() in src.casefold():
                continue
            if (src.casefold(), dst.casefold()) in seen_pair:
                continue
            seen_pair.add((src.casefold(), dst.casefold()))
            links.append({"from": src, "to": dst, "type": l.get("type", "similar"), "reason": l.get("reason", ""),
                          "confidence": float(l.get("confidence", 0.6) or 0.6)})
    style_short = str(style["id"]).removeprefix("style:")
    return {
        **data,
        "session_id": session_id,
        "style": style["id"],
        "style_id": style_short,
        "style_name": style.get("name") or style["id"],
        "model_used": sum_llm.model.get("name") or sum_llm.model.get("model") or sum_llm.id,
        "is_mock": is_mock_model,
        "source": "summary",
        "links": links,
        "candidates": cands,
        "session_title": s["title"],
    }


async def create_draft(session_id: str, style_id: str | None = None) -> dict:
    payload = await _build_summary_payload(session_id, style_id)
    return _insert_draft_row(session_id, payload, source="summary")


def _local_distill_handoff(s: dict, msgs: list[dict], att_names: list[str]) -> str:
    """离线/快速兜底：将源会话与附件提炼为 260-420 字紧凑承接摘要，绝不原样复制整段长文。"""
    topic = str(s.get("title") or "当前主题").strip()
    user_pts: list[str] = []
    ai_pts: list[str] = []
    att_insights: list[str] = []
    for m in msgs[-8:]:
        txt = re.sub(r"<uploaded_file[^>]*>[\s\S]*?(?:</uploaded_file>|$)", "", str(m.get("content") or "")).strip()
        txt = re.sub(r"```(?:quiz|lesson|plot|feynman|prereq)[\s\S]*?```", "", txt, flags=re.I)
        txt = re.sub(r"\s+", " ", txt).strip()
        if m["role"] == "user" and txt:
            user_pts.append(txt[:90])
        elif m["role"] == "assistant" and txt:
            ai_pts.append(txt[:120])
        for a in (m.get("meta") or {}).get("attachments") or []:
            if not isinstance(a, dict):
                continue
            atxt = str(a.get("text") or "")
            abs_m = re.search(r">\s*\[!abstract\][^\n]*\n((?:>.*\n?){1,4})", atxt, re.I)
            if abs_m:
                clean_abs = re.sub(r"^>\s?", "", abs_m.group(1), flags=re.M).strip()
                att_insights.append(f"{a.get('filename', '附件')}：{re.sub(r'\\s+', ' ', clean_abs)[:140]}")
            else:
                heads = re.findall(r"(?m)^#{1,2}\s+(.+)$", atxt)[:4]
                if heads:
                    att_insights.append(f"{a.get('filename', '附件')}（要点：{' / '.join(h.strip() for h in heads)}）")
    lines = [f"- 核心议题：{topic}"]
    if user_pts:
        lines.append(f"- 学习者提问与直觉：{'；'.join(user_pts[-2:])}")
    if att_insights:
        lines.append(f"- 附件核心脉络：{'；'.join(att_insights[:2])}")
    elif att_names:
        lines.append(f"- 涉及附件：{'、'.join(att_names[:3])}")
    if ai_pts:
        lines.append(f"- 已有推进结论：{ai_pts[-1]}")
    return "\n".join(lines)[:460]


DISTILL_HANDOFF_PROMPT = """请把下面这段学习对话（含附件要点）提炼为一份极精炼的「跨会话承接摘要」，供新开的分支或逻辑梳理会话节省上下文使用。
硬性要求：
1. 总字数严格控制在 240–420 字以内，绝不抄录大段原文；
2. 用 4 条清晰短句概括：
   - 核心议题（1 句，用精炼学科标题，不要抄口语问句）
   - 已理清共识与学习者核心洞察（保留学习者自己的独到视角与比喻）
   - 关键公式或硬结论（保留精确符号）
   - 尚待深挖/验证的 1–2 个逻辑节点或前置薄弱点
3. 直接输出纯 Markdown 列表（4 行左右），不要套 JSON、不要寒暄。

原会话内容：
{dialog}"""


async def distill_session_handoff(
    session_id: str,
    *,
    upto_message_id: str | None = None,
    focus: str = "fork",
) -> dict:
    """将源会话精炼为 ~300-420 字承接摘要，避免分叉或开启逻辑梳理新会话时浪费数千 token 上下文。"""
    s = sessions.get_session(session_id)
    if not s:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_CHAT_SOURCE_SESSION_NOT_FOUND", params={"session_id": session_id})
    raw_msgs = sessions.list_messages(session_id)
    msgs: list[dict] = []
    for m in raw_msgs:
        if m["role"] in ("user", "assistant") and (m.get("content") or ((m.get("meta") or {}).get("attachments"))):
            msgs.append(m)
        if upto_message_id and m["id"] == upto_message_id:
            break
    if not msgs:
        return {"digest": "", "topic": s.get("title") or "新对话", "message_count": 0, "attachment_names": [], "saved_chars": 0}

    att_names: list[str] = []
    raw_total_chars = 0
    for m in msgs:
        raw_total_chars += len(str(m.get("content") or ""))
        for a in (m.get("meta") or {}).get("attachments") or []:
            if isinstance(a, dict):
                raw_total_chars += len(str(a.get("text") or ""))
                if a.get("filename"):
                    att_names.append(str(a["filename"]))
    att_names = list(dict.fromkeys(att_names))

    digest = ""
    llm = llm_for("summarize")
    is_mock = str(llm.model.get("provider") or "").lower() == "mock"
    if not is_mock and raw_total_chars > 360:
        dialog = _build_dialog_with_attachments(msgs, max_tokens=4800)
        try:
            txt = await llm.text(
                DISTILL_HANDOFF_PROMPT.format(dialog=dialog),
                system=expression.SYSTEM_EXPRESSION_RULES,
                purpose="compact",
                session_id=session_id,
                temperature=0.2,
                max_tokens=520,
            )
            cleaned, _ = expression.sanitize_learner_text((txt or "").strip(), s.get("title") or "")
            if cleaned and len(cleaned) >= 40:
                digest = cleaned[:680]
        except Exception:  # noqa: BLE001
            digest = ""
    if not digest:
        digest = _local_distill_handoff(s, msgs, att_names)

    clean_topic = str(s.get("title") or "学习主题").strip()
    if _BAD_CONCEPT_RE.search(clean_topic) and len(clean_topic) > 12:
        m_top = re.search(r"核心议题[：:]\s*([^\n]{2,26})", digest)
        if m_top:
            clean_topic = m_top.group(1).strip().strip("*#「」 ")
        elif att_names:
            clean_topic = re.sub(r"\.[a-zA-Z0-9]{1,6}$", "", att_names[0]).strip()[:24]

    return {
        "digest": digest,
        "topic": clean_topic,
        "message_count": len(msgs),
        "attachment_names": att_names,
        "raw_chars": raw_total_chars,
        "saved_chars": max(0, raw_total_chars - len(digest)),
        "is_mock": is_mock,
    }


def record_session_draft_ref(
    session_id: str | None,
    draft_id: str,
    *,
    title: str = "",
    style_name: str = "",
    status: str = "pending",
    note_path: str = "",
    source: str = "summary",
    message_id: str = "",
) -> None:
    """在会话 meta.draft_refs 中维护草稿箱索引，便于会话内随时点击直达对应草稿或草稿箱。"""
    if not session_id:
        return
    s = sessions.get_session(session_id)
    if not s:
        return
    meta = dict(s.get("meta") or {})
    refs = [r for r in (meta.get("draft_refs") or []) if isinstance(r, dict)]
    now_iso = db.now()
    existing = next((r for r in refs if r.get("id") == draft_id), None)
    if status == "rejected":
        refs = [r for r in refs if r.get("id") != draft_id]
    else:
        entry = {
            "id": draft_id,
            "title": (title or (existing or {}).get("title") or "笔记草稿")[:80],
            "style_name": style_name or (existing or {}).get("style_name") or "",
            "status": status,
            "note_path": note_path or (existing or {}).get("note_path") or "",
            "source": source or (existing or {}).get("source") or "summary",
            "message_id": message_id or (existing or {}).get("message_id") or "",
            "updated": now_iso,
        }
        refs = [entry, *[r for r in refs if r.get("id") != draft_id]][:16]
    meta["draft_refs"] = refs
    sessions.update_session(session_id, {"meta": meta})


_record_session_draft_ref = record_session_draft_ref


def _insert_draft_row(session_id: str, payload: dict, *, source: str = "summary", message_id: str = "") -> dict:
    from ..learn import drafts as draft_store

    pl = {**payload, "session_id": session_id}
    source_type = "chat_message" if source == "chat_message" else "chat_summary"
    source_ref = f"session:{session_id}#{message_id}" if message_id else (f"session:{session_id}" if session_id else "")
    row = draft_store.create_draft(
        kind="note",
        title=str(pl.get("title") or "笔记草稿"),
        payload=pl,
        source_type=source_type,
        source_ref=source_ref,
    )
    _record_session_draft_ref(
        session_id,
        row["id"],
        title=str(pl.get("title") or "笔记草稿"),
        style_name=str(pl.get("style_name") or ""),
        status="pending",
        source=source,
        message_id=message_id,
    )
    return row


async def create_message_draft(
    session_id: str,
    *,
    message_id: str = "",
    title: str = "",
    body: str = "",
    folder: str = "",
    subject: str = "",
    style_id: str | None = None,
    is_idea: bool = False,
) -> dict:
    """将对话中的单条解答送入草稿箱（而非绕过草稿箱直接落库），支持审阅与编辑知识脉络后再正式入库。"""
    from .seed import settings
    from ..util import repair_corrupted_latex_text

    s = sessions.get_session(session_id)
    if not s:
        from ..errors import DomainNotFoundError
        raise DomainNotFoundError("ERR_CHAT_SESSION_NOT_FOUND", params={"session_id": session_id})
    clean_body = repair_corrupted_latex_text(str(body or "").strip())
    if not clean_body and message_id:
        m = sessions.get_message(message_id)
        clean_body = repair_corrupted_latex_text(str((m or {}).get("content") or "").strip())
    if not clean_body:
        from ..errors import DomainValueError
        raise DomainValueError("ERR_CHAT_DRAFT_BODY_EMPTY")
    clean_title = repair_corrupted_latex_text(str(title or s.get("title") or "对话摘录").strip())
    if _BAD_CONCEPT_RE.search(clean_title) and len(clean_title) > 14:
        h1_m = re.search(r"(?m)^#{1,3}\s+(.+)$", clean_body)
        if h1_m and not _BAD_CONCEPT_RE.search(h1_m.group(1)):
            clean_title = h1_m.group(1).strip()
    clean_title, _ = expression.sanitize_learner_text(clean_title, clean_body[:200])
    clean_body, _ = expression.sanitize_learner_text(clean_body, clean_title)

    idea_flag = bool(is_idea or _IDEA_PREFIX_RE.match(clean_title))
    req_folder = str(folder or "").strip()
    req_subject = str(subject or "").strip()
    sess_meta_subj = str(((s.get("meta") or {}).get("subject")) or "").strip()
    hint_blob = f"{s.get('topic') or ''} {s.get('title') or ''} {clean_title} {clean_body[:260]}"
    inferred_subj = _infer_session_subject(hint_blob, sess_meta_subj)

    if req_subject and req_subject not in _GENERIC_NOTE_BUCKETS:
        subj = req_subject
    elif req_folder and req_folder not in _GENERIC_NOTE_BUCKETS:
        subj = _infer_session_subject(req_folder, req_folder) or req_folder
    elif inferred_subj:
        subj = inferred_subj
    else:
        subj = "学习笔记"

    eff_folder_raw = req_folder if (req_folder and req_folder not in _GENERIC_NOTE_BUCKETS) else subj
    clean_folder = _sanitize_note_folder(eff_folder_raw, fallback_subject=subj) or "学习笔记"

    style = prompts.note_style(style_id or (s.get("settings") or {}).get("note_style") or settings().get("default_note_style"))
    style_short = str(style["id"]).removeprefix("style:")
    # 剥离“想法 · ”等前缀后提取候选概念并按 casefold 去重，彻底杜绝 [想法 · X, X] 双重标签
    stripped_title_concept = _clean_concept_name(_strip_idea_prefix(clean_title))
    wiki_terms = [_clean_concept_name(_strip_idea_prefix(w.split("|")[0].split("#")[0])) for w in re.findall(r"\[\[([^\]]+)\]\]", clean_body)]
    inline_hash_tags = [
        _clean_concept_name(_strip_idea_prefix(m_t.group(1)))
        for m_t in re.finditer(r"(?:^|[\s，。；、（(])#([\u4e00-\u9fffA-Za-z0-9_+-]{2,20})", clean_body)
    ]
    raw_candidates = ([*inline_hash_tags, *wiki_terms, stripped_title_concept] if idea_flag and inline_hash_tags else [stripped_title_concept, *wiki_terms, *inline_hash_tags])
    seed_names: list[str] = []
    seen_seed: set[str] = set()
    for n in raw_candidates:
        if not n or not _is_valid_concept_name(n):
            continue
        k = n.casefold()
        if k not in seen_seed:
            seen_seed.add(k)
            seed_names.append(n)
            if len(seed_names) >= (2 if idea_flag else 4):
                break
    cands = await _candidate_concepts(seed_names, k=6) if seed_names else []
    auto_tags = _extract_auto_tags(seed_names, body=clean_body, limit=2 if idea_flag else 6)
    concept_kind = "idea" if idea_flag else "concept"
    payload = {
        "session_id": session_id,
        "title": clean_title or "对话摘录",
        "subject": subj,
        "folder": clean_folder,
        "tags": auto_tags,
        "is_idea": idea_flag,
        "body": clean_body,
        "raw_source_body": clean_body,
        "concepts": [
            {"name": cn, "subject": subj, "kind": concept_kind, "summary": f"来自对话摘录：{clean_title}", "mastery": 0.55}
            for cn in seed_names
        ],
        "cards": [],
        "parking": [],
        "open_questions": [],
        "style": style["id"],
        "style_id": style_short,
        "style_name": style.get("name") or "深度逻辑推导（默认）",
        "model_used": "对话摘录",
        "is_mock": False,
        "source": "chat_message",
        "source_message_id": message_id or "",
        "links": [],
        "candidates": cands,
        "session_title": s.get("title") or "",
    }
    return _insert_draft_row(session_id, payload, source="chat_message", message_id=message_id or "")


def _local_restyle_note(title: str, raw_body: str, style: dict) -> str:
    """将已有单篇笔记草稿按目标体裁（deep_logic / outline / cornell 等）就地重构，忠实保留原有事实与公式。"""
    sid = str(style.get("id") or "style:deep_logic").removeprefix("style:")
    clean_raw = str(raw_body or "").strip()
    lines = [ln.strip() for ln in clean_raw.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    bullets = [re.sub(r"^[-*>\d\.\s]+", "", ln).strip() for ln in lines if re.sub(r"^[-*>\d\.\s]+", "", ln).strip()]
    core_snippet = bullets[0] if bullets else f"围绕「{title}」梳理底层机制与适用前提。"
    if sid == "outline":
        pts = bullets[:8] or [clean_raw or f"围绕「{title}」记录核心定义与关键结论。"]
        bullet_md = "\n".join(f"- {p}" for p in pts)
        return (
            f"## 核心大纲 · {title}\n\n"
            f"### 一、结构化要点\n{bullet_md}\n\n"
            f"### 二、易错边界与待确认\n- 核对每一步推导的前提假设与边界条件。\n"
        )
    if sid == "cornell":
        pts = bullets[:5] or [clean_raw or f"围绕「{title}」记录核心推导。"]
        rows = "\n".join(f"| 要点 {i + 1} | {p.replace('|', '/')} |" for i, p in enumerate(pts))
        return (
            f"> [!abstract] 核心洞察\n> {core_snippet}\n\n"
            f"## 线索提问 × 推演笔记\n\n"
            f"| 线索提问 | 核心内容与推导 |\n| --- | --- |\n{rows}\n\n"
            f"## 底部核心总结\n> [!success] 一句话\n> {title} 的关键在于理清前提、推演步骤与边界。\n"
        )
    # deep_logic (默认深度逻辑推导)
    return (
        f"> [!abstract] 核心洞察\n> {core_snippet}\n\n"
        f"## 问题起点与底层模型\n"
        f"围绕「{title}」，先定位待解决的核心问题与背后的底层模型约束。\n\n"
        f"## 逐步推导与机制展开\n"
        f"{clean_raw or core_snippet}\n\n"
        f"## 完整逻辑链\n"
        f"问题动机 → 前提条件 → 「{title}」核心推导 → 边界检验\n\n"
        f"> [!success] 一句话\n> 掌握「{title}」要紧扣因果推导链条与前提失效边界。\n"
    )


async def restyle_note_draft(did: str, style_id: str | None = None) -> dict:
    """原地切换单篇待审笔记草稿的体裁（deep_logic / outline 等），不生成重复草稿且不写入正式库。"""
    from ..learn import drafts as draft_store

    d = draft_store.get_draft(did)
    if not d or d["status"] != "pending":
        from ..errors import DomainValueError
        raise DomainValueError("ERR_CHAT_DRAFT_NOT_PENDING", params={"draft_id": did})
    if d.get("kind") != "note":
        from ..errors import DomainValueError
        raise DomainValueError("ERR_CHAT_DRAFT_NOT_NOTE", params={"draft_id": did})

    target_style = prompts.note_style(style_id or "deep_logic")
    style_short = str(target_style["id"]).removeprefix("style:")
    cur_p = dict(d.get("payload") or {})
    sid = d.get("session_id") or cur_p.get("session_id")

    if cur_p.get("source") == "summary" and not cur_p.get("body_edited_by_user") and sid and sessions.get_session(sid):
        regenerated = await _build_summary_payload(sid, style_short)
        next_payload = {
            **cur_p,
            **regenerated,
            "title": cur_p.get("title") or regenerated.get("title") or d.get("title"),
            "folder": cur_p.get("folder") or regenerated.get("folder") or "",
            "subject": cur_p.get("subject") or regenerated.get("subject") or "",
            "style": target_style["id"],
            "style_id": style_short,
            "style_name": target_style.get("name") or style_short,
        }
        if cur_p.get("links"):
            next_payload["links"] = cur_p["links"]
    else:
        raw_src = str(cur_p.get("raw_source_body") or cur_p.get("body") or "").strip()
        title = str(cur_p.get("title") or d.get("title") or "笔记草稿").strip()
        sum_llm = llm_for("summarize")
        is_mock_model = str(sum_llm.model.get("provider") or "").lower() == "mock"
        new_body = ""
        if not is_mock_model and raw_src:
            try:
                restyle_prompt = (
                    f"请将以下学习笔记按「{target_style.get('name')}」体裁重新排布，忠实保留原有事实、公式与个人理解，不编造新内容：\n"
                    f"结构要求：{' → '.join(target_style.get('structure', []))}\n"
                    f"风格指令：{target_style.get('instructions', '')}\n\n"
                    f"标题：{title}\n原文：\n{truncate_tokens(raw_src, 3600)}\n\n"
                    "直接输出重构后的 Markdown 正文，不要包裹 JSON。"
                )
                txt = await sum_llm.text(
                    restyle_prompt,
                    system=expression.SYSTEM_EXPRESSION_RULES,
                    purpose="summarize",
                    session_id=sid,
                    temperature=0.25,
                    max_tokens=3072,
                )
                if txt and txt.strip():
                    new_body, _ = expression.sanitize_learner_text(txt.strip(), title)
            except Exception:  # noqa: BLE001
                new_body = ""
        if not new_body:
            new_body = _local_restyle_note(title, raw_src, target_style)
        new_body = _repair_markdown_tables(new_body)
        next_payload = {
            **cur_p,
            "raw_source_body": raw_src,
            "body": new_body,
            "style": target_style["id"],
            "style_id": style_short,
            "style_name": target_style.get("name") or style_short,
        }

    updated = draft_store.update_draft_row(
        did,
        title=str(next_payload.get("title") or d.get("title") or "笔记草稿"),
        payload=next_payload,
    )
    if sid:
        _record_session_draft_ref(
            sid,
            did,
            title=str(next_payload.get("title") or "笔记草稿"),
            style_name=str(next_payload.get("style_name") or ""),
            status="pending",
            source=str(next_payload.get("source") or "summary"),
            message_id=str(next_payload.get("source_message_id") or ""),
        )
    return updated


async def accept_draft(did: str, edits: dict | None = None) -> dict:
    """确认笔记草稿：写笔记 → 经单一双轨事件入口更新知识网 → 复习卡片 → 停车场 → 记忆。"""
    from ..learn import drafts as draft_store

    d = draft_store.get_draft(did)
    if not d or d["status"] != "pending":
        from ..errors import DomainValueError
        raise DomainValueError("ERR_CHAT_DRAFT_NOT_PENDING", params={"draft_id": did})
    if d.get("kind") != "note":
        from ..errors import DomainValueError
        raise DomainValueError("ERR_CHAT_DRAFT_NOT_NOTE", params={"draft_id": did})
    from ..util import repair_corrupted_latex_text
    ed = edits or {}
    orig_payload = d["payload"] if isinstance(d.get("payload"), dict) else {}
    orig_folder = str(orig_payload.get("folder") or "").strip()
    orig_subject = str(orig_payload.get("subject") or "").strip()
    p = {**orig_payload, **{k: v for k, v in ed.items() if k in ("title", "body", "folder", "subject", "tags")}}
    # 若用户在草稿箱显式修改了目标 folder 且未单独指定新 subject，则同步修正 subject 与草稿内概念学科，避免跨科分裂
    new_folder_ed = str(ed.get("folder") or "").strip() if "folder" in ed else ""
    explicit_subj_ed = str(ed.get("subject") or "").strip() if "subject" in ed else ""
    if new_folder_ed and new_folder_ed != orig_folder and (not explicit_subj_ed or explicit_subj_ed == orig_subject):
        synced_subj = _infer_session_subject(new_folder_ed, new_folder_ed) or new_folder_ed
        p["subject"] = synced_subj
        if isinstance(p.get("concepts"), list):
            synced_concepts: list[dict] = []
            for c_item in p["concepts"]:
                if isinstance(c_item, dict):
                    c_sub = str(c_item.get("subject") or "").strip()
                    if not c_sub or c_sub == orig_subject or c_sub == orig_folder:
                        synced_concepts.append({**c_item, "subject": synced_subj})
                    else:
                        synced_concepts.append(c_item)
                else:
                    synced_concepts.append(c_item)
            p["concepts"] = synced_concepts
    p["title"] = repair_corrupted_latex_text(str(p.get("title") or "未命名笔记"))
    p["body"] = _repair_markdown_tables(repair_corrupted_latex_text(str(p.get("body") or "")))
    # 优先采纳用户在弹窗中手动编辑/新增/删改后的 links 列表；否则兼容旧版 accepted_links 下标过滤
    orig_links = [l for l in (orig_payload.get("links") or []) if isinstance(l, dict)]
    if isinstance(ed.get("links"), list):
        links = draft_store.sanitize_draft_links(ed["links"])
        p["links"] = links
    else:
        accepted = ed.get("accepted_links")
        links = p.get("links", [])
        if accepted is not None:
            links = [l for i, l in enumerate(links) if i in set(accepted)]
    approved_pairs: set[tuple[str, str]] = set()
    for l in links:
        if isinstance(l, dict):
            a_nm = str(l.get("from") or "").strip().casefold()
            b_nm = str(l.get("to") or "").strip().casefold()
            if a_nm and b_nm:
                approved_pairs.add((a_nm, b_nm))
                approved_pairs.add((b_nm, a_nm))
    rejected_pairs: set[tuple[str, str]] = set()
    for l in orig_links:
        a_nm = str(l.get("from") or "").strip().casefold()
        b_nm = str(l.get("to") or "").strip().casefold()
        if a_nm and b_nm and (a_nm, b_nm) not in approved_pairs:
            rejected_pairs.add((a_nm, b_nm))
            rejected_pairs.add((b_nm, a_nm))
    result = {"note": None, "concepts": [], "links": [], "cards": 0}
    main_mastery = min(
        0.72,
        max([float(c.get("mastery", 0.5) or 0.5) for c in p.get("concepts", []) if isinstance(c, dict)] or [0.5]),
    )
    from ..vault import store
    sid = d.get("session_id") or p.get("session_id") or ""
    src_type = str(d.get("source_type") or ("chat_message" if p.get("source") == "chat_message" else "chat_summary"))
    note_style_short = str(p.get("style_id") or str(p.get("style") or "deep_logic").removeprefix("style:"))
    fm: dict = {
        "status": "learning",
        "mastery": round(main_mastery, 2),
        "subject": p.get("subject") or "",
        "source": f"session-{sid}" if sid else (d.get("source_ref") or p.get("source") or "ai_draft"),
        "source_type": src_type,
        "draft_id": did,
        "note_style": note_style_short,
        "origin": "ai",
    }
    if p.get("source_message_id"):
        fm["source_message_id"] = str(p["source_message_id"])
    raw_draft_tags = [str(x).strip().lstrip("#") for x in (p.get("tags") or []) if str(x).strip()] if isinstance(p.get("tags"), list) else []
    draft_tags = _extract_auto_tags(
        p.get("concepts") if isinstance(p.get("concepts"), list) else [],
        body=str(p.get("body") or ""),
        existing_tags=raw_draft_tags,
        target_subject=str(p.get("subject") or ""),
        note_title=str(p.get("title") or ""),
    )
    if draft_tags:
        fm["tags"] = draft_tags
        p["tags"] = draft_tags
    clean_folder = _sanitize_note_folder(p.get("folder") or p.get("subject") or "", fallback_subject=str(p.get("subject") or ""))
    p["folder"] = clean_folder
    note = store.create_note(
        p.get("title") or "未命名笔记",
        p.get("body", ""),
        clean_folder,
        frontmatter=fm,
        origin="ai",
    )
    result["note"] = note["path"]
    # 网课随堂笔记草稿批准入库后，自动将正式笔记路径回写到 media_lessons.notes_path，打通双向跳转闭环
    lesson_id = str(p.get("lesson_id") or "").strip()
    if not lesson_id and str(d.get("source_ref") or "").startswith("media:"):
        lesson_id = str(d.get("source_ref"))[6:].strip()
    if lesson_id:
        try:
            db.exec(
                "UPDATE media_lessons SET notes_path=?, updated=? WHERE id=?",
                (note["path"], db.now(), lesson_id),
            )
            result["lesson_id"] = lesson_id
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed updating media_lessons.notes_path for %s: %s", lesson_id, exc)
    if draft_tags:
        try:
            from ..graph import auto_link
            await auto_link.sync_note_to_graph(
                note["path"],
                defer_embed=True,
                exclude_link_pairs=rejected_pairs or None,
            )
        except Exception as exc:  # noqa: BLE001
            log.debug("Failed syncing approved tagged draft note %s to graph: %s", note["path"], exc)
    try:
        from ..graph import graph
        name2id: dict[str, str] = {}
        for i, c in enumerate(p.get("concepts", [])):
            if not isinstance(c, dict) or not c.get("name"):
                continue
            row = await graph.upsert_concept(c["name"], c.get("subject") or p.get("subject"), c.get("summary"),
                                             note_path=note["path"] if i == 0 else None)
            graph.record_concept_event(
                row["id"],
                "note_written",
                {
                    "note_path": note["path"],
                    "source": "draft_commit",
                    "draft_id": did,
                },
            )
            name2id[c["name"]] = row["id"]
            result["concepts"].append(row["name"])
        for cand in p.get("candidates", []):
            name2id.setdefault(cand["name"], cand["id"])
        for l in links:
            src_name = str(l.get("from") or "").strip()
            dst_name = str(l.get("to") or "").strip()
            if not src_name or not dst_name or src_name == dst_name:
                continue
            a = name2id.get(src_name)
            if not a:
                existing_a = graph.find_concept(src_name)
                if existing_a:
                    a = existing_a["id"]
                else:
                    row_a = await graph.upsert_concept(src_name, p.get("subject") or p.get("folder") or "综合学习", f"关联于笔记《{p.get('title') or ''}》")
                    a = row_a["id"]
                name2id[src_name] = a
            b = name2id.get(dst_name)
            if not b:
                existing_b = graph.find_concept(dst_name)
                if existing_b:
                    b = existing_b["id"]
                else:
                    row_b = await graph.upsert_concept(dst_name, p.get("subject") or p.get("folder") or "综合学习", f"关联于笔记《{p.get('title') or ''}》")
                    b = row_b["id"]
                name2id[dst_name] = b
            if a and b and a != b:
                ltype = str(l.get("type") or "similar").strip()
                if ltype == "prereq" and graph.would_create_prereq_cycle(a, b):
                    continue
                graph.add_link(
                    a,
                    b,
                    ltype,
                    l.get("reason", ""),
                    confirmed=True,
                    origin=l.get("origin") or "ai",
                    confidence=float(l.get("confidence", 0.7) or 0.7),
                )
                result["links"].append(f"{src_name} -{ltype}-> {dst_name}")
    except ImportError:
        pass
    try:
        from ..learn import fsrs, planner
        for c in p.get("cards", []):
            if isinstance(c, dict) and c.get("front"):
                fsrs.new_card("card", note["path"], c["front"], c.get("back", ""))
                result["cards"] += 1
        for item in p.get("parking", []):
            if item:
                planner.add_parking(str(item), "总结时提取", d["session_id"])
    except ImportError:
        pass
    try:
        from ..memory import strategies
        from ..memory.base import LearningEvent
        from .seed import settings
        s = sessions.get_session(sid) if sid else {}
        s = s or {}
        strat = strategies.get_strategy(s.get("memory_strategy") or settings().get("default_memory", "v6"))
        if sid:
            await strat.ingest(LearningEvent("session_end", session_id=sid, content=p.get("body", "")[:3000],
                                             data={"title": p.get("title"), "concepts": result["concepts"]}))
            try:
                await strat.consolidate()
            except Exception:  # noqa: BLE001
                pass
            ctxeng.invalidate(sid)
    except Exception:  # noqa: BLE001
        pass
    from ..learn import drafts as draft_store

    draft_store.update_draft_row(
        did,
        title=str(p.get("title") or d.get("title") or "笔记草稿"),
        payload={**p, "result": result},
        status="committed",
    )
    _record_session_draft_ref(
        d.get("session_id"),
        did,
        title=str(p.get("title") or "笔记草稿"),
        style_name=str(p.get("style_name") or ""),
        status="accepted",
        note_path=note["path"],
        source=str(p.get("source") or "summary"),
        message_id=str(p.get("source_message_id") or ""),
    )
    if p.get("source") != "chat_message" and d.get("session_id"):
        sessions.update_session(d["session_id"], {"ended": 1})
    return result
