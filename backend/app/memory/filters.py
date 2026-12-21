"""记忆文本过滤、阶段回顾防套娃与时序三元组冲突判定辅助模块。"""
from __future__ import annotations

import re
from typing import Any

from .base import LearningEvent

_TRIVIAL_MEMORY_RE = re.compile(
    r"^(?:你好|您好|嗨|哈喽|早上好|下午好|晚上好|谢谢|感谢|好的|明白|收到|嗯|哦|测试|hi|hello|hey|ok|okay|thanks|thank you)[!！。.,，?？\s]*$",
    re.I,
)
_CHITCHAT_MEMORY_RE = re.compile(
    r"(?:^闲聊[：:]|随便聊聊|聊聊天|天气不错|今天下雨|好困|不想看书|有点累|先歇一?会儿|打个招呼|摸会儿鱼)",
    re.I,
)
_EPHEMERAL_MEMORY_RE = re.compile(
    r"(?:(?:赶地铁|赶时间|只有\s*\d+\s*分钟|这次(?:先)?用?\s*\d*\s*句|这一次|这一轮(?:先)?|临时(?:简单|极简)|先简短说|平时(?:还是|照常))|one[- ]?off|just\s+this\s+once|in\s+a\s+hurry)",
    re.I,
)
_HYPOTHETICAL_CLAUSE_RE = re.compile(
    r"(?:假如|假设|如果以后|万一以后|随便假设问问|开个玩笑|just\s+hypothetically|what\s+if\s+someday)[^。！？!\n]*",
    re.I,
)
_NOISY_MEMORY_RE = re.compile(
    r"(?:只输出\s*JSON|\{\"triples\"|\{\"facts\"|的前置概念出发|带我循序渐进理解)",
    re.I,
)
_REVIEW_PREFIX_RE = re.compile(r"^(?:(?:阶段学习回顾|阶段记忆回顾|学习记录)[：:]\s*)+")
_INNER_REVIEW_PREFIX_RE = re.compile(r"(?<=；)\s*(?:(?:阶段学习回顾|阶段记忆回顾|学习记录)[：:]\s*)+")
_PLACEHOLDER_SUMMARY_RE = re.compile(
    r"^(?:暂无(?:具体|有效)?(?:长期)?(?:学习)?(?:细节|记忆|内容|记录)|无有效(?:长期)?(?:学习)?(?:记忆|内容|记录)|"
    r"没有(?:具体|有效)(?:的)?(?:长期)?(?:学习)?(?:记忆|细节|内容)|无需保留(?:记忆)?|空|无)[!！。.,，?？\s]*$"
)
_META_SHORT_FOLLOWUP_RE = re.compile(
    r"^(?:现在呢|然后呢|接下来呢|接着呢|继续|接着讲|再说说|还有吗|还有呢|怎么样|行不行|能行吗|可以吗|"
    r"对吗|对不对|是吗|那这样呢|这样呢|试试|试试看|看下|看看|再看看|重新来|再来一次|换一个|下一步|讲完了|"
    r"done|continue|next|now\s+what|what\s+now)[!！。.,，?？\s]*$",
    re.I,
)
_META_CAPABILITY_RE = re.compile(
    r"(?:(?:你)?能(?:不能)?看到我的(?:桌面|屏幕|电脑|窗口|文件)|"
    r"(?:你)?能(?:搜索|检索|查|找|读|访问|看)到哪些(?:内容|文件|资料|笔记|知识库|库)|"
    r"你(?:有|支持)哪些(?:工具|功能|模式|技能)|"
    r"你可以(?:搜索|访问|看到)什么|"
    r"你记得我什么|查看我的记忆|清空记忆|"
    r"can\s+you\s+see\s+my\s+(?:desktop|screen|files)|what\s+can\s+you\s+search)",
    re.I,
)
_GENERIC_ACTION_CMD_RE = re.compile(
    r"^(?:请)?(?:结合|根据|基于)我(?:最近|近期|当前)?(?:正在学习的方向|学习方向|学习进度|薄弱点|错题|笔记)"
    r"[^。！!\n]{0,40}(?:出[一两二三几\d]?道|考考我|复习题|练习题|抽背|测验|测试)"
    r"|^(?:请)?(?:帮我|给我)?(?:随便)?(?:出[一两二三几\d]?道(?:核心概念|复习|练习|测验)?题(?:考考我)?|考考我|抽背一下|"
    r"帮我总结一下|帮我整理一下|整理成笔记|画一张图)[!！。.,，?？\s]*$",
    re.I,
)
_DURABLE_EPISODE_CUE_RE = re.compile(
    r"目标|考纲|改考|考研|备考|准备考|掌握|学会|搞懂|理解了|做对|卡在|卡住|不懂|搞混|错因|容易错|"
    r"薄弱|擅长|强项|偏好|习惯|复盘|反思|心得|体会|总结|背景|专业|年级|学习了?|学了|在学|复习|预习|"
    r"关联|相关|同构|前置|mastered|stuck\s+on|preparing\s+for|goal\s+is|prefer",
    re.I,
)
_STUDY_STATE_CUE_RE = re.compile(
    r"目标是|改考|决定改考|掌握了?|学会了?|彻底搞懂|卡在|卡住|不太懂|不懂|在学|学习了?|复习|预习|我的专业|我的背景"
)

EXCLUSIVE_PREDS = {
    "掌握": {"卡住", "卡壳", "不会", "薄弱", "不理解", "混淆", "未掌握"},
    "已掌握": {"卡住", "卡壳", "不会", "薄弱", "不理解", "混淆", "未掌握"},
    "卡住": {"掌握", "已掌握"},
    "目标": {"目标"},
}

_PARAM_TOPIC_STEMS = ("每天", "每日", "每周", "时长", "分钟", "小时", "目标", "考试", "考研", "进度")

_LONG_TERM_EXAM_GOAL_RE = re.compile(
    r"(?:考研|高考|中考|保研|国考|省考|公考|法考|司考|教资|雅思|托福|GRE|GMAT|SAT|JLPT|N[1-5]\b|四级|六级|CET-?[46]|软考|CPA|CFA|期末|冲刺|上岸|备考|改考|数学[一二三123]|数[一二三123]|英语[一二12]|408)",
    re.I,
)
_SHORT_TERM_TASK_FOCUS_RE = re.compile(
    r"(?:大题|小题|例题|真题|计算题|证明题|选择题|填空题|这道题|这题|今天|今晚|本轮|本次|当前|这一章|这节|先看|先刷|先做|先搞定|专项|刷题|练习|复盘|整理)",
    re.I,
)
_GOAL_TRACK_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("math_exam", re.compile(r"(?:考研)?(?:数学[一二三123]|数[一二三123])")),
    ("english_exam", re.compile(r"(?:考研)?(?:英语[一二12]|四级|六级|CET-?[46]|雅思|托福)", re.I)),
    ("politics_exam", re.compile(r"(?:考研)?政治")),
    ("cs408_exam", re.compile(r"(?:考研)?408|计算机统考")),
    ("law_exam", re.compile(r"法考|司考|法硕")),
    ("civil_exam", re.compile(r"国考|省考|公考|公务员")),
)
_MISCONCEPTION_CUE_RE = re.compile(
    r"(?:混淆|误区|错以为|误以为|误解|错误认知|错把|当成了|搞混|弄混|分不清|弄错|错算|理解偏差|概念错误|薄弱|卡住|不懂|不会|不熟)",
    re.I,
)
_MISCONCEPTION_RESOLVED_RE = re.compile(
    r"(?:已经|彻底|终于|现在|完全|熟练|真正)?(?:掌握|学会|搞懂|弄懂|分清|理清|纠正|克服|不再混淆|不再搞混)",
    re.I,
)


def _is_long_term_exam_goal(obj: str) -> bool:
    s = str(obj or "").strip()
    if not s:
        return False
    if _SHORT_TERM_TASK_FOCUS_RE.search(s) and not re.search(r"改考|考研(?:数学|英语|政治|408)", s):
        return False
    return bool(_LONG_TERM_EXAM_GOAL_RE.search(s))


def _is_short_term_task_focus(obj: str) -> bool:
    s = str(obj or "").strip()
    if not s:
        return False
    return bool(_SHORT_TERM_TASK_FOCUS_RE.search(s)) and not _is_long_term_exam_goal(s)


def _goal_track_id(obj: str) -> str:
    s = str(obj or "").strip()
    for tid, pat in _GOAL_TRACK_PATTERNS:
        if pat.search(s):
            return tid
    return ""


def _sanitize_triple(s: str, p: str, o: str, source_text: str = "") -> tuple[str, str, str] | None:
    """三元组落库前语义护栏：
    1) 严禁把含“混淆/误区/错以为/错误认知”等内容误标为“掌握”，一律拦截转归“卡住”；
    2) 区分长期大考目标与单题/临时刷题焦点，防止“虚拟内存计算大题”类单题焦点冒充长期“目标”。
    """
    ss = str(s or "").strip()
    pp = str(p or "").strip()
    oo = str(o or "").strip()
    if not ss or not pp or not oo:
        return None
    src = str(source_text or "").strip()

    # 1) 拦截把误区/混淆错标为掌握
    if pp in ("掌握", "已掌握"):
        if _MISCONCEPTION_CUE_RE.search(oo):
            cleaned_o = re.sub(r"[（(]\s*(?:错误认知|误区|概念错误)\s*[)）]", "", oo).strip()
            return (ss, "卡住", cleaned_o or oo)
        if src and _MISCONCEPTION_CUE_RE.search(src) and not _MISCONCEPTION_RESOLVED_RE.search(src):
            return (ss, "卡住", oo)

    # 2) 单题/临时焦点不写入长期“目标”谓词，降级为“学习”焦点
    if pp == "目标" and _is_short_term_task_focus(oo):
        return (ss, "学习", oo)

    return (ss, pp, oo)


def _strip_review_prefix(text: str | None, prefix: str = "阶段学习回顾") -> str:
    """剥离重复叠加的阶段回顾前缀（含开头及分号后的嵌套前缀），彻底防止套娃。"""
    s = str(text or "").strip()
    if not s:
        return ""
    if prefix:
        custom_head = re.compile(rf"^(?:{re.escape(prefix)}[：:]\s*)+")
        custom_inner = re.compile(rf"(?<=；)\s*(?:{re.escape(prefix)}[：:]\s*)+")
        s = custom_head.sub("", s).strip()
        s = custom_inner.sub("", s).strip()
    s = _REVIEW_PREFIX_RE.sub("", s).strip()
    s = _INNER_REVIEW_PREFIX_RE.sub("", s).strip()
    return s


def _is_meta_or_non_memory_query(text: str | None) -> bool:
    """识别无长期学习价值的功能试探问句、短追问填充词、泛泛出题指令及空占位摘要。"""
    s = _strip_review_prefix(text)
    if not s:
        return True
    if _PLACEHOLDER_SUMMARY_RE.match(s):
        return True
    if _META_SHORT_FOLLOWUP_RE.match(s):
        return True
    if _GENERIC_ACTION_CMD_RE.search(s):
        return True
    if _META_CAPABILITY_RE.search(s) and not _STUDY_STATE_CUE_RE.search(s):
        return True
    return False


def _should_store_episode(ev: LearningEvent, text: str, triples: list[dict[str, Any]]) -> bool:
    """判定是否将事件写入 V6 情节记忆：非对话事件与产出三元组的事件保留，纯对话仅在含明确长期学习状态线索时保留。"""
    if ev.kind != "message":
        return True
    if triples:
        return True
    s = str(text or "").strip()
    if len(s) < 10 or _is_meta_or_non_memory_query(s):
        return False
    return bool(_DURABLE_EPISODE_CUE_RE.search(s))


def _is_ephemeral_or_chitchat(text: str | None) -> bool:
    """判定是否为纯寒暄或一次性临时要求（绝不污染跨会话长期记忆）。"""
    s = str(text or "").strip()
    if not s:
        return True
    if _CHITCHAT_MEMORY_RE.search(s) and not re.search(r"目标|考研|掌握|学会|卡在|偏好|喜欢|以后", s):
        return True
    if _EPHEMERAL_MEMORY_RE.search(s):
        return True
    return False


def _strip_hypothetical_clauses(text: str) -> str:
    """剥离“假如以后去考…只是随便问问”等假设性从句，避免误覆写用户的真实长期目标。"""
    return _HYPOTHETICAL_CLAUSE_RE.sub("", str(text or "")).strip()


def _is_noisy_memory_text(text: str | None) -> bool:
    s = str(text or "").strip()
    if not s or len(s) < 3:
        return True
    if _TRIVIAL_MEMORY_RE.match(s):
        return True
    if _NOISY_MEMORY_RE.search(s):
        return True
    if _is_ephemeral_or_chitchat(s):
        return True
    if _is_meta_or_non_memory_query(s):
        return True
    # 过滤“用户 记录 你好”或“用户 掌握 的xxx”类残缺三元组
    parts = s.split()
    if len(parts) >= 3 and parts[0] == "用户":
        obj = " ".join(parts[2:]).strip()
        if not obj or obj.startswith(("的", "了", "吗", "呢")) or _TRIVIAL_MEMORY_RE.match(obj):
            return True
    return False


def retired_syllabus_patterns(new_text: str) -> list[re.Pattern[str]]:
    """识别长期考纲切换语句中应当失效的旧考纲词正则（如改考数学二/不考概率论 → 失效数学一/概率论）。"""
    s = str(new_text or "").strip()
    if not s:
        return []
    out: list[re.Pattern[str]] = []
    to_math2 = bool(
        re.search(r"(?:改考|改为|换成|转考|冲刺|备考|目标)[^。！？\n]{0,16}(?:数学二|数二)", s)
        or (re.search(r"数学二|数二", s) and not re.search(r"(?:改考|改为|换成|转考)[^。！？\n]{0,8}(?:数学一|数一)", s))
        or re.search(r"不考概率|放弃概率|取消概率", s)
    )
    to_math1 = (not to_math2) and bool(
        re.search(r"(?:改考|改为|换成|转考|冲刺|备考|目标)[^。！？\n]{0,16}(?:数学一|数一)", s)
    )
    if to_math2:
        out.append(re.compile(r"数学一|数一|概率论|概率统计|数理统计", re.I))
    elif to_math1:
        out.append(re.compile(r"数学二|数二", re.I))
    to_eng2 = bool(
        re.search(r"(?:改考|改为|换成|转考|冲刺|备考|目标)[^。！？\n]{0,16}英语二", s)
        or ("英语二" in s and not re.search(r"(?:改考|改为|换成|转考)[^。！？\n]{0,8}英语一", s))
    )
    to_eng1 = (not to_eng2) and bool(
        re.search(r"(?:改考|改为|换成|转考|冲刺|备考|目标)[^。！？\n]{0,16}英语一", s)
    )
    if to_eng2:
        out.append(re.compile(r"英语一", re.I))
    elif to_eng1:
        out.append(re.compile(r"英语二", re.I))
    return out


def _same_concept_object(old_o: str, new_o: str) -> bool:
    """精准判定两个三元组宾语是否指代同一概念，防止单字/短词子串（如“图”与“图论”）误判冲突。"""
    a = str(old_o or "").strip().casefold()
    b = str(new_o or "").strip().casefold()
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) < 2:
        return False
    if short.isascii() and long_.isascii():
        if len(short) / max(1, len(long_)) < 0.65:
            return False
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(short)}(?![a-z0-9])", long_))
    # 含中文核心术语 >= 3 字时允许前后细化词包容（如“银行家算法” ↔ “银行家算法安全性检查”），
    # 2 字短词仍维持 >= 0.65 长度占比防止误伤无关长短语
    if re.search(r"[\u4e00-\u9fff]", short) and len(short) >= 3 and short in long_:
        return True
    if len(short) / max(1, len(long_)) < 0.65:
        return False
    return short in long_


def _is_triple_conflict(p: str, old_p: str, old_o: str, new_o: str) -> bool:
    """判定新三元组 (s, p, new_o) 是否与旧三元组 (s, old_p, old_o) 语义冲突。"""
    if old_o == new_o and old_p == p:
        return False
    # 考纲切换冲突：如新目标切为“数学二”或声明“不考概率论”，令旧的“数学一/概率论”目标/学习/卡点失效
    retired_pats = retired_syllabus_patterns(new_o)
    if retired_pats and any(pat.search(old_o) for pat in retired_pats):
        if old_p in ("目标", "学习", "备考", "计划", "卡住", "卡壳", "薄弱", "不理解", "不会", "待学"):
            return True
    # 同谓词参数化数值变更（如“每天学习75分钟”改为“每天学习30分钟”）
    if old_p == p and any(ch.isdigit() for ch in old_o) and any(ch.isdigit() for ch in new_o):
        if any(st in old_o and st in new_o for st in _PARAM_TOPIC_STEMS):
            return True
    if old_p in EXCLUSIVE_PREDS.get(p, set()):
        if _same_concept_object(old_o, new_o):
            return True
        if p == "目标" and old_p == "目标":
            old_long = _is_long_term_exam_goal(old_o)
            new_long = _is_long_term_exam_goal(new_o)
            # 保护长期大考目标：单题/临时学习焦点（如“虚拟内存计算大题”）绝不覆写长期大考目标（如“考研数学二”）
            if old_long and not new_long:
                return False
            if not old_long and new_long:
                return False
            if old_long and new_long:
                # 同科目考纲切换（如“考研数学一”→“考研数学二”、“英语一”→“英语二”）触发冲突覆盖；多科并行目标（如“考研数学二”与“考研408”）共存
                t_old = _goal_track_id(old_o)
                t_new = _goal_track_id(new_o)
                if t_old and t_new:
                    return t_old == t_new
                return True
            return False
    return False
