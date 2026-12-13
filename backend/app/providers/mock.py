"""离线模拟模型：无需 API Key 即可跑通全部流程（开发 / 测试 / 演示）。

- 各业务模块可用 register_mock(purpose, fn) 注册某个用途的模拟输出（fn(req) -> str）。
- 默认对话行为：复述要点 + 引用上下文 + 在需要时发起工具调用。
- 支持显式触发工具：用户消息以 `/tool 工具名 {json参数}` 开头。
- 向量嵌入：字符 n-gram 哈希（256 维），对字面相近的文本给出有意义的相似度。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
from typing import AsyncIterator, Callable

import numpy as np

from .base import ChatRequest, Provider, ToolCall, Usage
from ..util import count_tokens

_handlers: dict[str, Callable[[ChatRequest], str]] = {}
DIM = 256


def register_mock(purpose: str, fn: Callable[[ChatRequest], str]) -> None:
    _handlers[purpose] = fn


def _grams(text: str) -> list[str]:
    text = text.lower()
    words = re.findall(r"[a-z0-9]+", text)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    grams = words + cjk + ["".join(cjk[i:i + 2]) for i in range(len(cjk) - 1)]
    return grams or [text[:8]]


def mock_embed(text: str) -> list[float]:
    v = np.zeros(DIM, dtype=np.float32)
    for g in _grams(text):
        h = int(hashlib.md5(g.encode("utf-8")).hexdigest()[:8], 16)
        v[h % DIM] += 1.0 if len(g) > 1 else 0.5
    n = float(np.linalg.norm(v))
    return (v / n if n else v).tolist()


def _last_user(req: ChatRequest) -> str:
    for m in reversed(req.messages):
        if m.role == "user" and "<conversation_checkpoint>" not in (m.content or ""):
            return m.content or ""
    for m in reversed(req.messages):
        if m.role == "user":
            return m.content or ""
    return ""


def extract_mock_topic(user: str, fallback: str = "当前知识点") -> str:
    """从用户输入里剥离指令客套话，提取干净的核心课题名（绝不把整句请求塞进大纲或题目）。"""
    raw = (user or "").strip()
    if not raw:
        return fallback
    first_line = raw.splitlines()[0].strip()
    # 剥离末尾引导从句（如「，从我已经掌握的前置概念出发，带我循序渐进理解。」）
    s = re.split(
        r"[，,。；;]\s*(?:从我已经掌握|从已掌握|从基础|带我|帮我|请用|用通俗|循序渐进|先别给答案|别直接|结合|给出|并出|再出|最后)",
        first_line,
        maxsplit=1,
    )[0].strip()
    # 剥离常见中文/英文提问前缀
    s = re.sub(
        r"^(?:请帮我|帮我|请|带我学一下|带我学|讲讲|讲一下|什么是|介绍一下|解释一下|我想学|我要学|教我|学习|复习|补短板[：:\s]*|"
        r"explain|teach me|what is|introduce)\s*",
        "",
        s,
        flags=re.I,
    ).strip("？?。！!：:「」\"' ")
    # 剥离尾缀问句词
    s = re.sub(r"(?:的核心思想|的直观含义|是什么|怎么理解|怎么学|有哪些|的基础知识)?[？?。！!]*$", "", s).strip()
    if not s:
        s = first_line[:36].strip("？?。！! ")
    if len(s) > 48:
        cut = s[:48]
        # 英文按词边界收尾，避免截断半个单词（如 "algorithm sim"）
        if re.search(r"[A-Za-z]$", cut) and " " in cut:
            cut = cut.rsplit(" ", 1)[0]
        s = cut.strip(" ,;:.-")
    return s or fallback


def _default_reply(req: ChatRequest) -> tuple[str, list[ToolCall]]:
    last = req.messages[-1] if req.messages else None
    tools = {t.name for t in (req.tools or [])}
    # 工具结果回来后：基于结果作答
    if last is not None and last.role == "tool":
        snippet = (last.content or "").strip().replace("\n", " ")[:160]
        has_ref = "[1]" in (last.content or "")
        suffix = "[1]。" if has_ref else "。"
        return f"结合工具 {last.name} 检索与计算结果：{snippet}\n\n以上是整理出的关键要点{suffix}", []
    user = _last_user(req)
    m = re.match(r"^/tool\s+(\w+)\s*(\{.*\})?\s*$", user.strip(), re.S)
    if m and m.group(1) in tools:
        try:
            args = json.loads(m.group(2)) if m.group(2) else {}
        except ValueError:
            return f"工具 `{m.group(1)}` 的参数 JSON 格式无效，请检查引号与括号后重试。", []
        if not isinstance(args, dict):
            return f"工具 `{m.group(1)}` 参数必须是 JSON 对象。", []
        return "", [ToolCall(f"mock_{hashlib.md5(user.encode()).hexdigest()[:6]}", m.group(1), args)]
    if "search_notes" in tools and re.search(r"搜索|查找|笔记里|找一下", user):
        q = re.sub(r"(请|帮我|搜索|查找|一下|笔记里|笔记|的|找)", "", user).strip() or user
        return "", [ToolCall("mock_search", "search_notes", {"query": q[:40]})]
    sys = req.full_system()
    # 仅在系统/本轮动态上下文中真实挂载了非空 <sources>...</sources> 时才允许引用 [1]，绝不在零附件时伪造引用
    all_ctx = sys + "\n" + "\n".join(m.content or "" for m in req.messages if m.role == "user")
    has_sources = bool(re.search(r"<sources>\s*\S[\s\S]*?</sources>", all_ctx))
    topic = extract_mock_topic(user, "当前问题")
    try:
        from ..harness import prompts as _hp
        rlang, _ = _hp.resolve_reply_language()
    except Exception:  # noqa: BLE001
        rlang = "zh-CN"
    if rlang == "en":
        parts = [
            f"Here is a concise breakdown for **{topic}**:",
            "1. State the core definition and connect it to prerequisites;",
            "2. Check a minimal concrete example and boundary cases;",
            "3. Summarize one transferable rule of thumb.",
        ]
        if has_sources:
            parts.append("This conclusion is grounded in the attached reference materials[1].")
        return "\n".join(parts), []
    if rlang == "ja":
        parts = [
            f"「{topic}」の要点を整理します：",
            "1. 基本定義と前提知識とのつながりを明確にする；",
            "2. 最小の具体例と境界条件で挙動を確かめる；",
            "3. 応用できる判断基準を1文でまとめる。",
        ]
        if has_sources:
            parts.append("添付された参考資料の記述と整合しています[1]。")
        return "\n".join(parts), []
    parts = [f"围绕「{topic}」的核心脉络拆解如下：",
             "1. 先明确核心定义，建立它与前置知识的因果联系；",
             "2. 通过最小可验证实例检验适用边界与常见误区；",
             "3. 提炼出一句话可迁移的判断方法。"]
    if has_sources:
        parts.append("根据已挂载的参考资料，这一结论有据可查[1]。")
    if re.search(r"傅里叶|fourier|级数|谐波|频谱", user, re.I):
        parts.append("例如周期函数可展开为：$$ f(x) = \\frac{a_0}{2} + \\sum_{n=1}^{\\infty} \\left(a_n \\cos nx + b_n \\sin nx\\right) $$")
    elif "$" in user or "公式" in user:
        if re.search(r"数据结构|算法|排序|复杂度|图|树|链表", user, re.I):
            parts.append("例如常见分治算法的递推复杂度关系：$$ T(n) = 2T(n/2) + O(n) = O(n \\log n) $$")
        else:
            parts.append("可用对应学科的核心关系式表达输入与状态的约束关系，例如 $y = f(x)$。")
    visual_pinned = bool(re.search(r"(?:已启用技能|置顶技能|触发技能)：[^\n]*分步白板", req.full_system() or ""))
    if (req.purpose or "chat") in ("chat", "tutor") and (visual_pinned or re.search(r"白板|边讲边画|分步图|画图|stepboard|图解", user, re.I)):
        # 复述检验模式：输出两张同布局对比白板（你讲的模型 + 修正后的模型）
        if re.search(r"复述检验|你讲的模型|用自己的话复述", user):
            sb_retell = (
                f"你抓住了「{topic}」最核心的闭环思想，但漏掉了边界值为什么落在负端这一点。\n\n"
                "```stepboard\n"
                "title: 你讲的模型\n"
                f"alt: 依据学习者复述画出的「{topic}」理解草图，用红字标出混淆处、虚线框标出漏讲的边界约束\n"
                '<svg viewBox="0 0 720 270">\n'
                '  <defs><marker id="ra" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 1L8 5L0 9Z" fill="var(--ink-2)"/></marker></defs>\n'
                '  <rect x="28" y="34" width="184" height="84" rx="12" fill="var(--ok-soft)" stroke="var(--ok)" stroke-width="1.8"/>\n'
                '  <text x="120" y="66" text-anchor="middle" font-size="15.5" font-weight="bold" fill="var(--ink)">模运算封闭环</text>\n'
                '  <text x="120" y="92" text-anchor="middle" font-size="13.5" fill="var(--ink-2)">讲对了：加法自动绕回</text>\n'
                '  <line x1="212" y1="76" x2="262" y2="76" stroke="var(--ink-2)" stroke-width="1.8" marker-end="url(#ra)"/>\n'
                '  <rect x="268" y="34" width="196" height="84" rx="12" fill="var(--paper)" stroke="var(--r-contrast)" stroke-width="2"/>\n'
                '  <text x="366" y="66" text-anchor="middle" font-size="15.5" font-weight="bold" fill="var(--r-contrast)">把减法叫作“连续性”</text>\n'
                '  <text x="366" y="92" text-anchor="middle" font-size="13" fill="var(--r-contrast)">准确说法：封闭环上的加法逆元</text>\n'
                '  <line x1="464" y1="76" x2="508" y2="76" stroke="var(--ink-3)" stroke-width="1.6" stroke-dasharray="5 4" marker-end="url(#ra)"/>\n'
                '  <rect x="514" y="34" width="180" height="84" rx="12" fill="none" stroke="var(--r-contrast)" stroke-width="2" stroke-dasharray="6 4"/>\n'
                '  <text x="604" y="68" text-anchor="middle" font-size="14" font-weight="bold" fill="var(--r-contrast)">这里没讲到：</text>\n'
                '  <text x="604" y="92" text-anchor="middle" font-size="13.5" fill="var(--ink-2)">最高位负权定死 -128</text>\n'
                '  <text x="360" y="182" text-anchor="middle" font-size="14.5" fill="var(--ink-2)">红框是概念叫法偏了，虚线框是少讲的一环；下面保持同样摆法直接改对。</text>\n'
                "</svg>\n"
                "```\n\n"
                "```stepboard\n"
                f"title: {topic} 的完整模型\n"
                f"alt: 在原布局上修正后的「{topic}」完整模型，亮黄标出加法逆元与最高位负权边界\n"
                '<svg viewBox="0 0 720 270">\n'
                '  <defs><marker id="rb" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 1L8 5L0 9Z" fill="var(--accent)"/></marker></defs>\n'
                '  <rect x="28" y="34" width="184" height="84" rx="12" fill="var(--ok-soft)" stroke="var(--ok)" stroke-width="1.8"/>\n'
                '  <text x="120" y="66" text-anchor="middle" font-size="15.5" font-weight="bold" fill="var(--ink)">模运算封闭环</text>\n'
                '  <text x="120" y="92" text-anchor="middle" font-size="13.5" fill="var(--ink-2)">256 个位模式刚好占满</text>\n'
                '  <line x1="212" y1="76" x2="262" y2="76" stroke="var(--accent)" stroke-width="2" marker-end="url(#rb)"/>\n'
                '  <rect x="268" y="34" width="196" height="84" rx="12" fill="var(--accent-soft)" stroke="var(--marker)" stroke-width="3"/>\n'
                '  <text x="366" y="66" text-anchor="middle" font-size="15.5" font-weight="bold" fill="var(--ink)">加法逆元消掉减法</text>\n'
                '  <text x="366" y="92" text-anchor="middle" font-size="13.5" fill="var(--ink-2)">减 b 等于加 256 - b</text>\n'
                '  <line x1="464" y1="76" x2="508" y2="76" stroke="var(--accent)" stroke-width="2" marker-end="url(#rb)"/>\n'
                '  <rect x="514" y="34" width="180" height="84" rx="12" fill="var(--accent-soft)" stroke="var(--marker)" stroke-width="3"/>\n'
                '  <text x="604" y="66" text-anchor="middle" font-size="15.5" font-weight="bold" fill="var(--ink)">最高位带负权</text>\n'
                '  <text x="604" y="92" text-anchor="middle" font-size="13.5" fill="var(--ink-2)">10000000 刚好是 -128</text>\n'
                '  <text x="360" y="182" text-anchor="middle" font-size="14.5" fill="var(--ink)">所以，只要抓住「封闭环 + 加法逆元 + 最高位负权」，就能自己推出任意位宽的表示范围。</text>\n'
                "</svg>\n"
                "```"
            )
            return sb_retell, []
        # 标准左画右讲分步白板（真实环形机制图 + 右侧逐段淡化讲解 + 亮黄聚光圈）
        sb_reply = (
            f"理解「{topic}」只要抓住一条核心规律：**在固定位宽的有限环形空间里，把反向操作变成沿环顺走的等价步骤**。\n\n"
            "```stepboard\n"
            f"title: 从环形时钟看懂「{topic}」\n"
            f"alt: 用 8 位环形表盘（0 到 255 首尾相接）展示「{topic}」的模运算闭环、顺时针等价加法与 -128 边界\n"
            "steps: 8 位位模式卷成一个封闭环 | 往回减等于往前绕大半圈 | 最高位负权把后半环贴成负数 | 跨过 127 直接绕回 -128\n"
            '<svg viewBox="0 0 600 420">\n'
            '  <defs>\n'
            '    <marker id="arrAcc" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 1L8 5L0 9Z" fill="var(--accent)"/></marker>\n'
            '    <marker id="arrCau" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 1L8 5L0 9Z" fill="var(--r-causes)"/></marker>\n'
            '  </defs>\n'
            '  <!-- 左区：真实环形时钟几何图（x: 20..330） -->\n'
            '  <circle cx="172" cy="195" r="106" fill="var(--paper)" stroke="var(--rule)" stroke-width="2"/>\n'
            '  <circle cx="172" cy="89" r="5" fill="var(--accent)"/>\n'
            '  <text x="172" y="72" text-anchor="middle" font-size="14" font-weight="bold" fill="var(--ink)">0（起点兼终点）</text>\n'
            '  <text x="292" y="200" font-size="13.5" fill="var(--ink-2)">64</text>\n'
            '  <text x="172" y="324" text-anchor="middle" font-size="13.5" fill="var(--ink-2)">128</text>\n'
            '  <text x="48" y="200" text-anchor="end" font-size="13.5" fill="var(--ink-2)">192</text>\n'
            '  <g data-say="1">\n'
            '    <text x="356" y="74" font-size="15" fill="var(--ink)">\n'
            '      <tspan x="356" dy="0">先把 8 位能表示的 256 个</tspan>\n'
            '      <tspan x="356" dy="22"><tspan font-weight="bold">位模式</tspan>首尾接成一个圆环，</tspan>\n'
            '      <tspan x="356" dy="22">超过 255 就自然绕回 0。</tspan>\n'
            '    </text>\n'
            '  </g>\n'
            '  <g data-step="2">\n'
            '    <path d="M 184 91 A 106 106 0 1 1 138 95" fill="none" stroke="var(--r-causes)" stroke-width="3" marker-end="url(#arrCau)"/>\n'
            '    <text x="172" y="182" text-anchor="middle" font-size="14" font-weight="bold" fill="var(--r-causes)">顺时针走 253 格</text>\n'
            '    <text x="172" y="202" text-anchor="middle" font-size="13" fill="var(--ink-2)">等价于逆时针退 3 格</text>\n'
            '  </g>\n'
            '  <circle data-step="2-2" cx="144" cy="96" r="24" fill="none" stroke="var(--marker)" stroke-width="3"/>\n'
            '  <g data-say="2">\n'
            '    <text x="356" y="162" font-size="15" fill="var(--ink)">\n'
            '      <tspan x="356" dy="0">在圆环上做减法，根本不用</tspan>\n'
            '      <tspan x="356" dy="22">倒退：往前加它的<tspan font-weight="bold">加法逆元</tspan></tspan>\n'
            '      <tspan x="356" dy="22">（256 减它），落点完全一样。</tspan>\n'
            '    </text>\n'
            '  </g>\n'
            '  <g data-step="3">\n'
            '    <path d="M 172 89 A 106 106 0 0 0 172 301" fill="none" stroke="var(--accent)" stroke-width="6" stroke-opacity="0.32"/>\n'
            '    <rect x="44" y="232" width="118" height="44" rx="8" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="1.4"/>\n'
            '    <text x="103" y="252" text-anchor="middle" font-size="13.5" font-weight="bold" fill="var(--accent)">左半环 128~255</text>\n'
            '    <text x="103" y="269" text-anchor="middle" font-size="12.5" fill="var(--ink-2)">人类读成 -128~-1</text>\n'
            '  </g>\n'
            '  <rect data-step="3-3" x="39" y="227" width="128" height="54" rx="11" fill="none" stroke="var(--marker)" stroke-width="3"/>\n'
            '  <g data-say="3">\n'
            '    <text x="356" y="250" font-size="15" fill="var(--ink)">\n'
            '      <tspan x="356" dy="0">机器只认模加法，但人类把</tspan>\n'
            '      <tspan x="356" dy="22">左半环贴上负数标签，最高</tspan>\n'
            '      <tspan x="356" dy="22">位为 1 就天然成了<tspan font-weight="bold">符号位</tspan>。</tspan>\n'
            '    </text>\n'
            '  </g>\n'
            '  <g data-step="4">\n'
            '    <circle cx="172" cy="301" r="6" fill="var(--r-contrast)"/>\n'
            '    <rect x="192" y="280" width="132" height="44" rx="8" fill="var(--sheet)" stroke="var(--r-contrast)" stroke-width="1.8"/>\n'
            '    <text x="258" y="299" text-anchor="middle" font-size="13.5" font-weight="bold" fill="var(--r-contrast)">127 再加 1 → -128</text>\n'
            '    <text x="258" y="316" text-anchor="middle" font-size="12.5" fill="var(--ink-2)">越过底端发生溢出</text>\n'
            '  </g>\n'
            '  <circle data-step="4-4" cx="172" cy="301" r="22" fill="none" stroke="var(--marker)" stroke-width="3"/>\n'
            '  <g data-say="4">\n'
            '    <text x="356" y="338" font-size="15" fill="var(--ink)">\n'
            '      <tspan x="356" dy="0">因为 0 只占一个坑，多出的</tspan>\n'
            '      <tspan x="356" dy="22">10000000 刚好给到 <tspan font-weight="bold">-128</tspan>，</tspan>\n'
            '      <tspan x="356" dy="22">所以正负区间天生不对称。</tspan>\n'
            '    </text>\n'
            '  </g>\n'
            "</svg>\n"
            "```\n\n"
            "所以，如果把 8 位有符号整数加到 `127` 再加 `1`，位模式会顺着圆环跨过底端变成 `10000000`（也就是 `-128`），这就是硬件上**有符号溢出回绕**的物理根源。"
        )
        return sb_reply, []
    if (req.purpose or "chat") in ("chat", "tutor") and "从零巩固前置概念" not in user and "精炼脉络" not in user and re.search(r"前置|没学过|不太懂|基础薄弱", user):
        missing_name = "模运算与同余类" if re.search(r"补码|反码|原码|模", f"{topic} {user}") else f"{topic}的核心前置基础"
        prereq_obj = {
            "missing": missing_name,
            "current_topic": topic,
            "reason": f"你在理解「{topic}」时卡在了前置概念「{missing_name}」上，先花 5 分钟单独把前置补稳，再回来看主线会立刻通透。",
            "estimated_min": 5,
            "prompt": f"请先带我从零巩固前置概念「{missing_name}」，用直观小例子讲清核心规律并配 1 道小测，巩固完后我再回到「{topic}」。",
        }
        parts.append("\n```prereq\n" + json.dumps(prereq_obj, ensure_ascii=False) + "\n```")
    return "\n".join(parts), []


class MockProvider(Provider):
    async def stream(self, req: ChatRequest) -> AsyncIterator[dict]:
        last = req.messages[-1] if req.messages else None
        user = _last_user(req)
        handler = _handlers.get(req.purpose or "")
        calls: list[ToolCall] = []
        if (last is not None and last.role == "tool") or user.strip().startswith("/tool "):
            text, calls = _default_reply(req)
        elif handler:
            text = handler(req)
        else:
            text, calls = _default_reply(req)
        raw_extra = self.model.get("extra")
        if isinstance(raw_extra, dict):
            extra_obj = raw_extra
        elif isinstance(raw_extra, str) and raw_extra.strip():
            try:
                extra_obj = json.loads(raw_extra)
            except ValueError:
                extra_obj = {}
        else:
            extra_obj = {}
        delay = float((extra_obj.get("delay", 0) if isinstance(extra_obj, dict) else 0) or 0)
        step = 6
        for i in range(0, len(text), step):
            yield {"type": "text", "delta": text[i:i + step]}
            if delay:
                await asyncio.sleep(delay)
        for c in calls:
            yield {"type": "tool_call", "call": c}
        inp = count_tokens(req.full_system()) + sum(count_tokens(m.content) for m in req.messages)
        yield {"type": "usage", "usage": Usage(inp, count_tokens(text), 0)}
        yield {"type": "done", "stop_reason": "tool_use" if calls else "end_turn"}

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [mock_embed(t) for t in texts]
