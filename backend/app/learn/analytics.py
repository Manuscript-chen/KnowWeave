"""学习统计、日历账本、周报与跨科/延伸发现引擎。"""
from __future__ import annotations

import calendar as _calendar
import logging
import math
import re
from datetime import date as _date, datetime, time, timedelta, timezone
from typing import Any

import numpy as np

from .. import accel, config, db
from ..errors import DomainValueError
from ..util import from_blob
from . import fsrs
from .daily_plan import (
    CHAT_ACTIVE_GAP_MIN,
    CHAT_SINGLE_TURN_MIN,
    MIN_PER_PRACTICE,
    MIN_PER_REVIEW,
    _NON_DISCIPLINE_SUBJ_RE,
    _check_date,
    _concept_retrievability_map,
    _concise_concept_label,
    _gcall,
    _graph,
    _infer_discipline,
    _is_isolated_note_path,
    _iso_to_local_date,
    _real_engaged_concept_ids,
    _resolve,
    daily_plan,
    list_goals,
    list_parking,
    truncate_math_safe,
)

log = logging.getLogger("kw.learn")

def _parse_local_dt(ts: str | None) -> datetime | None:
    """将 ISO 时间戳解析为当前本地时区 datetime。"""
    dt_utc = config.parse_utc_dt(ts)
    if dt_utc is None:
        return None
    return dt_utc.astimezone(config.local_now().tzinfo)


def _estimate_chat_activity_by_day(days_set: set[str], since_utc_iso: str, until_utc_iso: str | None = None) -> tuple[dict[str, int], dict[str, dict[str, dict[str, Any]]]]:
    """Active Session Windowing（借鉴 ActivityWatch AFK 窗口思想）：
    按本地自然日与会话分组扫描消息时间戳；相邻消息间隔 <=10min 累加真实耗时，>10min 按单轮 2min 封顶防挂机虚高。
    返回 (day -> chat_minutes, day -> {session_id -> {minutes, message_count, first_ts, last_ts}})。
    """
    if until_utc_iso:
        rows = db.q(
            "SELECT session_id, role, created FROM messages "
            "WHERE COALESCE(hidden, 0)=0 AND role IN ('user', 'assistant') AND created >= ? AND created <= ? "
            "ORDER BY created",
            (since_utc_iso, until_utc_iso),
        )
    else:
        rows = db.q(
            "SELECT session_id, role, created FROM messages "
            "WHERE COALESCE(hidden, 0)=0 AND role IN ('user', 'assistant') AND created >= ? "
            "ORDER BY created",
            (since_utc_iso,),
        )
    buckets: dict[str, dict[str, list[datetime]]] = {}
    for r in rows:
        dt = _parse_local_dt(r.get("created"))
        if dt is None:
            continue
        ld = config.logical_today(dt).isoformat()
        if ld not in days_set:
            continue
        sid = str(r.get("session_id") or "")
        if not sid:
            continue
        buckets.setdefault(ld, {}).setdefault(sid, []).append(dt)

    day_mins: dict[str, int] = {d: 0 for d in days_set}
    day_sess: dict[str, dict[str, dict[str, Any]]] = {d: {} for d in days_set}
    for d, smap in buckets.items():
        total_f = 0.0
        for sid, dts in smap.items():
            dts.sort()
            if len(dts) == 1:
                sm = 1.0
            else:
                sm = 0.0
                for prev, cur in zip(dts, dts[1:]):
                    gap = max(0.0, (cur - prev).total_seconds() / 60.0)
                    if gap <= CHAT_ACTIVE_GAP_MIN:
                        sm += gap
                    else:
                        sm += CHAT_SINGLE_TURN_MIN
                # 至少有一问一答交互时给一个合理阅读/思考下限（1.5 分钟），避免秒回模型记为 0 分钟
                sm = max(1.5, sm)
            sm_int = max(1, int(round(sm)))
            total_f += sm
            day_sess[d][sid] = {
                "session_id": sid,
                "minutes": sm_int,
                "message_count": len(dts),
                "first_ts": dts[0].isoformat(timespec="seconds"),
                "last_ts": dts[-1].isoformat(timespec="seconds"),
            }
        day_mins[d] = int(round(total_f)) if total_f > 0 else 0
    return day_mins, day_sess


def estimate_day_study_minutes(d: str | None = None) -> dict[str, int]:
    """估算指定本地自然日的真实学习分钟数（对话活跃窗口 + 做题/复习 + 计划已勾项 + 当日非私密笔记）。"""
    day_str = _check_date(d)
    d_obj = _date.fromisoformat(day_str)
    since_iso = fsrs._iso(datetime.combine(d_obj - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
    until_iso = fsrs._iso(datetime.combine(d_obj + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))
    chat_map, _ = _estimate_chat_activity_by_day({day_str}, since_iso, until_iso)
    chat_m = int(chat_map.get(day_str, 0))

    raw_att = db.q("SELECT created FROM attempts WHERE created >= ? AND created <= ?", (since_iso, until_iso))
    n_att = sum(1 for a in raw_att if _iso_to_local_date(a.get("created")) == day_str)
    raw_rev = db.q("SELECT created FROM review_logs WHERE created >= ? AND created <= ?", (since_iso, until_iso))
    n_rev = sum(1 for r in raw_rev if _iso_to_local_date(r.get("created")) == day_str)
    act_m = max(1, int(math.ceil(n_att * MIN_PER_PRACTICE + n_rev * MIN_PER_REVIEW))) if (n_att or n_rev) else 0

    row = db.q1("SELECT payload FROM plans WHERE date=?", (day_str,))
    plan_obj = config.loads(row["payload"], None) if row else None
    plan_m = int(((plan_obj or {}).get("progress") or {}).get("minutes_done") or 0)
    total_m = max(plan_m, chat_m + act_m)
    if total_m == 0:
        # 与 calendar_month / day_ledger 统一口径：当日有非私密笔记写作/编辑时计 5 分钟有效学习
        try:
            for nr in db.q("SELECT path, updated FROM notes WHERE updated >= ? AND updated <= ?", (since_iso, until_iso)):
                p = str(nr.get("path") or "")
                if not p or _is_isolated_note_path(p):
                    continue
                if _iso_to_local_date(nr.get("updated")) == day_str:
                    total_m = 5
                    break
        except Exception:  # noqa: BLE001
            log.debug("Failed to scan notes for daily study minutes fallback", exc_info=True)
    return {
        "minutes": total_m,
        "chat_minutes": chat_m,
        "activity_minutes": act_m,
        "plan_minutes": plan_m,
    }


def _name_of(x: Any) -> tuple[str | None, str]:
    """insights 中的 a/b 可能是 id、名称或概念 dict，统一为 (id, 名称)。"""
    if isinstance(x, dict):
        return x.get("id"), str(x.get("name") or x.get("id") or "")
    if isinstance(x, str):
        c = _gcall("get_concept", x)
        return (c["id"], c.get("name", x)) if c else (None, x)
    return None, str(x)


def recommendations() -> list[dict]:
    """推荐：100% 源自真实概念图谱邻域与 FSRS 遗忘曲线（空库返回空列表，零写死模板）：
    - 前置补漏（gap）：在学/待复习概念的未掌握或记忆衰减前置
    - 到期复习（review）：FSRS 到期非错题记忆卡
    - 纵向延伸（extension）：基于已学/在学概念的 1 跳图谱延伸邻域
    - 跨学科关联（insight）：基于真实跨科边/语义桥接的异学科同构
    - 暂存待学（parking）：学习者主动暂存条目
    """
    out: list[dict] = []
    seen: set[str] = set()
    seen_titles: set[str] = set()

    def _clean(raw: Any) -> str:
        return str(raw or "").replace("「", "").replace("」", "").strip()

    def _emit(item: dict) -> None:
        item["title"] = _clean(item.get("title"))
        item["detail"] = _clean(item.get("detail"))
        tk = re.sub(r"\s+", "", item["title"]).lower()
        if not tk or tk in seen_titles:
            return
        seen_titles.add(tk)
        out.append(item)

    # 1) 前置补漏（严格来自真实 concept_links prereq 边 + 批量 C++17 FSRS 遗忘曲线，零 N+1 查询）
    active_c = (
        (_gcall("list_concepts", status="learning", default=[]) or [])[:20]
        + (_gcall("list_concepts", status="review", default=[]) or [])[:10]
    )
    prereq_pairs: list[tuple[dict, dict]] = []
    prereq_nodes_by_id: dict[str, dict] = {}
    for c in active_c:
        for nb in _gcall("neighbors", c["id"], types=["prereq"], hops=1, default=[]) or []:
            pc, link = nb.get("concept") or {}, nb.get("link") or {}
            if link.get("dst") not in (None, c["id"]) or pc.get("id") == c["id"]:
                continue
            pid = str(pc.get("id") or "")
            if not pid or pid in seen or _is_isolated_note_path(pc.get("note_path")):
                continue
            seen.add(pid)
            prereq_nodes_by_id[pid] = pc
            prereq_pairs.append((c, pc))
    ret_map = _concept_retrievability_map(list(prereq_nodes_by_id.values())) if prereq_nodes_by_id else {}
    for c, pc in prereq_pairs:
        pid = str(pc["id"])
        m_val = float(pc.get("mastery") or 0)
        r_val = float(ret_map.get(pid, 1.0))
        if m_val >= 0.6 and not (m_val > 0 and r_val < 0.65):
            continue
        _emit({
            "kind": "gap",
            "kind_label": "补短板",
            "title": f"补短板：{_concise_concept_label(pc.get('name'))}",
            "detail": f"{_concise_concept_label(c.get('name'))} 的前置基础 · 当前掌握 {m_val:.0%}",
            "refs": [pid, c["id"]],
        })

    # 2) 到期复习（严格来自真实 FSRS 到期非错题记忆卡；先拉足量再过滤 kind!='question' 防止错题卡饿死闪卡推荐）
    due_flash = [c for c in fsrs.due_cards(limit=80) if c.get("kind") != "question"][:4]
    for card in due_flash:
        front = truncate_math_safe(card.get("front") or card.get("ref_id") or "", 36)
        if not front:
            continue
        ret_pct = int(round(float(card.get("retrievability") or 0.0) * 100))
        detail = f"遗忘曲线到期提醒 · 当前保持率 {ret_pct}%" if int(card.get("reps") or 0) > 0 else "新建复习卡 · 待首次回忆检验"
        _emit({
            "kind": "review",
            "kind_label": "到期复习",
            "title": front,
            "detail": detail,
            "refs": [card["id"]],
        })

    # 3) 纵向延伸（严格来自真实概念图谱 1 跳 extend/apply/prereq 邻域）
    for ext in vertical_extensions(limit=3):
        _emit({
            "kind": "extension",
            "kind_label": "纵向延伸",
            "title": ext.get("target_concept") or "",
            "detail": ext.get("cut_in_reason") or "",
            "refs": [x for x in (ext.get("target_id"), ext.get("anchor_id")) if x],
        })

    # 4) 跨学科关联（优先真实异学科 cross_insights，回退 graph.insights）
    cross_items = cross_insights(limit=3)
    if cross_items:
        for ci in cross_items:
            _emit({
                "kind": "insight",
                "kind_label": "跨学科关联",
                "title": ci.get("title") or "",
                "detail": ci.get("bridge_insight") or "",
                "refs": [x for x in (ci.get("anchor_id"), ci.get("target_id")) if x],
            })
    else:
        for ins in (_gcall("insights", limit=3, default=[]) or [])[:3]:
            if not isinstance(ins, dict):
                continue
            aid, an = _name_of(ins.get("a"))
            bid, bn = _name_of(ins.get("b"))
            short_a = _concise_concept_label(an)
            short_b = _concise_concept_label(bn)
            _emit({
                "kind": "insight",
                "kind_label": "跨学科关联",
                "title": f"{short_a} ↔ {short_b}",
                "detail": ins.get("reason") or "",
                "refs": [x for x in (aid, bid) if x],
            })

    # 5) 暂存待学（学习者主动放入停车场）
    for p in list_parking(False)[:5]:
        _emit({
            "kind": "parking",
            "kind_label": "暂存待学",
            "title": _concise_concept_label(p["name"]),
            "detail": p.get("reason") or "暂存进阶概念，基础稳固后展开",
            "refs": [p["id"]],
        })
    return out


_DISCIPLINE_FAMILY: dict[str, str] = {
    "数学": "math",
    "高等数学": "math",
    "高等工程数学": "math",
    "线性代数": "math",
    "概率论": "math",
    "离散数学": "math",
    "运筹与建模": "math",
    "物理": "physics",
    "化学": "chem",
    "生物与医学": "bio",
    "经管与金融": "econ",
    "外语": "lang",
    "外语学习": "lang",
    "日语": "lang",
    "英语": "lang",
    "计算机": "cs",
    "计算机科学": "cs",
    "算法与图论": "cs",
    "操作系统": "cs",
    "计算机网络": "cs",
    "数据库系统": "cs",
    "分布式与后端": "cs",
    "编程语言机理": "cs",
    "数字逻辑电路": "ee",
    "模拟电路": "ee",
    "信号处理": "ee",
    "嵌入式系统": "ee",
    "电子": "ee",
    "自动化": "control",
}


def _discipline_family(domain: str) -> str:
    from ..graph import subjects
    return subjects.subject_family(domain)


#: 零嵌入结构同构原型库（8+ 组经得起学科推敲的底层机制同构，必须双侧精确命中真实概念才产出）
_STRUCTURAL_ARCHETYPES: tuple[tuple[str, frozenset[str], re.Pattern[str], frozenset[str], re.Pattern[str], float, str], ...] = (
    (
        "cache_locality",
        frozenset({"操作系统"}),
        re.compile(r"(?<![A-Za-z])(?:TLB|EAT)(?![A-Za-z])|快表|多级页表|页表(?:访存|命中|查找|缓存|遍历)|有效访问时间|虚拟内存|虚存", re.I),
        frozenset({"计算机组成原理"}),
        re.compile(r"(?<![A-Za-z])Cache(?![A-Za-z])|组相联|直接映射|全相联|命中率|主存|局部性", re.I),
        0.84,
        "两层存储体系均以局部性原理与高速小表缓存热数据来压缩平均访存延迟，可用“{a}”的命中加速直觉对照“{b}”",
    ),
    (
        "lazy_dirty_writeback",
        frozenset({"操作系统"}),
        re.compile(r"改进型\s*CLOCK|(?<![A-Za-z])CLOCK(?![A-Za-z])|修改位|访问位|页面置换|缺页|淘汰", re.I),
        frozenset({"计算机组成原理"}),
        re.compile(r"脏位|Dirty|写回|写直达|替换策略|写分配", re.I),
        0.83,
        "同属延迟写回与脏状态标记机制，仅在淘汰被修改过的块或页时才写回下级存储，可用“{a}”对照“{b}”",
    ),
    (
        "order_locality_transform",
        frozenset({"高等数学", "数学", "线性代数"}),
        re.compile(r"二重积分|换序|积分次序|极坐标|区域重述|坐标系|雅可比", re.I),
        frozenset({"计算机组成原理", "数据结构与算法"}),
        re.compile(r"行列遍历|二维数组|空间局部性|数组存储|矩阵转置|步长", re.I),
        0.80,
        "本质都是重排遍历或计算次序以顺应底层结构：数学换序化简积分边界，计组按行遍历贴合缓存行，可用“{a}”对照“{b}”",
    ),
    (
        "principal_skeleton",
        frozenset({"政治"}),
        re.compile(r"主要矛盾|次要矛盾|矛盾主次|矛盾|两点论|重点论|抓重点", re.I),
        frozenset({"英语", "外语学习"}),
        re.compile(r"长难句|主谓宾|句法骨架|剥离修饰|主干|阅读理解|同义替换", re.I),
        0.77,
        "同属先抓主干再理修饰的认知拆解框架：辩证法先定主要矛盾，长难句先抽主谓宾骨架，可用“{a}”对照“{b}”",
    ),
    (
        "boundary_domain_guard",
        frozenset({"高等数学", "数学"}),
        re.compile(r"偏移圆|极角|θ范围|收敛域|边界条件|上下限|左右边界|定义域|极值", re.I),
        frozenset({"数字逻辑电路", "嵌入式系统", "操作系统", "计算机组成原理"}),
        re.compile(r"建立时间|保持时间|时序约束|地址对齐|越界|临界区|竞争.?冒险|溢出", re.I),
        0.76,
        "都在用严格边界约束界定系统有效区：数学靠定义域与上下限防止算错区域，硬件与系统靠时序和越界守卫保障状态可靠，可用“{a}”对照“{b}”",
    ),
    (
        "orthogonal_decomposition",
        frozenset({"高等数学", "数学", "线性代数"}),
        re.compile(r"傅里叶|正交|特征值|特征向量|基变换|内积|级数展开", re.I),
        frozenset({"物理", "数字逻辑电路", "嵌入式系统", "电子"}),
        re.compile(r"频谱|谐波|滤波|简谐振动|矢量分解|采样定理|信号", re.I),
        0.81,
        "同属沿正交基把复杂对象拆为独立分量再叠加分析的底层思想，可用“{a}”对照“{b}”",
    ),
    (
        "feedback_equilibrium",
        frozenset({"计算机网络"}),
        re.compile(r"拥塞控制|滑动窗口|慢启动|流量控制|(?<![A-Za-z])TCP(?![A-Za-z])", re.I),
        frozenset({"自动化", "物理", "生物", "生物与医学", "经管与金融"}),
        re.compile(r"负反馈|稳态|均衡|阻尼|供需|动态平衡|闭环", re.I),
        0.78,
        "同属负反馈闭环稳态调节机制：观测输出偏差后反向收敛输入速率，可用“{a}”对照“{b}”",
    ),
    (
        "dialectical_iteration",
        frozenset({"政治"}),
        re.compile(r"辩证否定|扬弃|螺旋上升|否定之否定", re.I),
        frozenset({"数据结构与算法", "编程语言", "操作系统"}),
        re.compile(r"动态规划|迭代优化|最优子结构|重构|状态转移", re.I),
        0.74,
        "同属保留有效结构并在更高阶段迭代演进的方法论，可用“{a}”对照“{b}”",
    ),
    (
        "hierarchy_index_lookup",
        frozenset({"操作系统"}),
        re.compile(r"多级页表|二级页表|索引节点|inode", re.I),
        frozenset({"数据库系统", "数据结构与算法"}),
        re.compile(r"B\+?\s*树|复合索引|联合索引|哈希表|散列表|前缀树", re.I),
        0.79,
        "同属以多级树状或分段索引压缩海量地址空间的查找深度，兼顾稀疏存储与快速定位，可用“{a}”对照“{b}”",
    ),
    (
        "backpressure_lowpass_smoothing",
        frozenset({"分布式与后端", "计算机网络", "数据库系统"}),
        re.compile(r"限流|令牌桶|漏桶|背压|泄洪|削峰|消息队列|(?<![A-Za-z])Kafka(?![A-Za-z])|拥塞控制|滑动窗口", re.I),
        frozenset({"信号处理", "模拟电路", "嵌入式系统", "物理"}),
        re.compile(r"低通滤波|抗混叠|滤波|平滑|采样|Sallen-?Key|RC滤波|阻尼|积分器", re.I),
        0.82,
        "同属削峰填谷与高频毛刺平滑机制：后端用消息队列与令牌桶吸收突发流量，电路与信号处理用低通滤波滤除高频抖动，可用“{a}”的稳态吞吐直觉对照“{b}”",
    ),
    (
        "tiered_cache_locality_backend",
        frozenset({"数据库系统", "分布式与后端"}),
        re.compile(r"(?<![A-Za-z])Redis(?![A-Za-z])|缓存穿透|缓存击穿|缓存雪崩|多级缓存|热点数据|布隆过滤器|Buffer\s*Pool|聚簇索引", re.I),
        frozenset({"操作系统", "计算机组成原理"}),
        re.compile(r"(?<![A-Za-z])(?:Cache|TLB)(?![A-Za-z])|快表|虚拟内存|多级页表|局部性|写回|脏位", re.I),
        0.81,
        "跨越硬件与后端软件栈的同一套多级缓存思想：用低延迟热层拦截高频访问，并防范冷穿透与写回一致性失衡，可用“{a}”对照“{b}”",
    ),
    (
        "sampling_aliasing_and_windowing",
        frozenset({"信号处理", "嵌入式系统", "模拟电路"}),
        re.compile(r"采样定理|奈奎斯特|混叠|抗混叠|(?<![A-Za-z])(?:ADC|FFT|DFT)(?![A-Za-z])|量化误差|采样率|采样频率", re.I),
        frozenset({"操作系统", "计算机网络", "分布式与后端", "数据库系统"}),
        re.compile(r"心跳|探活|轮询|时间窗口|指标采集|快照|(?<![A-Za-z])MVCC(?![A-Za-z])|检查点|超时|(?<![A-Za-z])(?:CLOSE_WAIT|TIME_WAIT)(?![A-Za-z])", re.I),
        0.79,
        "同属离散观测间隔与系统状态失真的权衡：采样或巡检周期过粗会漏掉瞬态变化导致失真，过密则消耗带宽与算力，可用“{a}”对照“{b}”",
    ),
)


_CACHE_LOCALITY_EXCLUDE_RE = re.compile(r"权限位|保护位|异常分类|特权级|访问控制|读写执行", re.I)
_CACHE_LOCALITY_CORE_LEFT_RE = re.compile(r"(?<![A-Za-z])(?:TLB|EAT)(?![A-Za-z])|快表|缓存|命中|访存", re.I)
_CACHE_LOCALITY_CORE_RIGHT_RE = re.compile(r"(?<![A-Za-z])Cache(?![A-Za-z])|命中率|局部性|组相联|直接映射", re.I)


def _match_structural_isomorphisms(
    by_id: dict[str, dict[str, Any]],
    *,
    used_ids: set[str],
    require_known: bool,
    is_known_fn: Any,
    same_name_fn: Any,
) -> list[tuple[dict[str, Any], dict[str, Any], str, float]]:
    """第三层零嵌入结构同构原型匹配：仅双侧命中库内真实异科概念时产出。"""
    from ..graph import subjects

    items = [c for c in by_id.values() if c.get("domain") and c["id"] not in used_ids]
    if len(items) < 2:
        return []
    matched: list[tuple[dict[str, Any], dict[str, Any], str, float]] = []
    local_used: set[str] = set(used_ids)

    for aid, left_doms, left_re, right_doms, right_re, base_score, reason_tpl in _STRUCTURAL_ARCHETYPES:
        left_cands: list[dict[str, Any]] = []
        right_cands: list[dict[str, Any]] = []
        for c in items:
            if c["id"] in local_used:
                continue
            cname = str(c.get("name") or "")
            blob = f"{cname} {c.get('summary') or ''}"
            dom = c["domain"]
            if dom in left_doms and left_re.search(blob):
                if aid == "cache_locality" and _CACHE_LOCALITY_EXCLUDE_RE.search(cname) and not _CACHE_LOCALITY_CORE_LEFT_RE.search(cname):
                    continue
                left_cands.append(c)
            if dom in right_doms and right_re.search(blob):
                right_cands.append(c)
        if not left_cands or not right_cands:
            continue

        pair_cands: list[tuple[tuple[int, int, int, int, float, int], dict[str, Any], dict[str, Any]]] = []
        for ca in left_cands:
            for cb in right_cands:
                if ca["id"] == cb["id"]:
                    continue
                if not subjects.are_subjects_cross_insight_allowed(ca["domain"], cb["domain"]):
                    continue
                if same_name_fn(ca.get("name") or "", cb.get("name") or ""):
                    continue
                if require_known and not (is_known_fn(ca) or is_known_fn(cb)):
                    continue
                na = str(ca.get("name") or "")
                nb = str(cb.get("name") or "")
                name_hit = int(bool(left_re.search(na))) + int(bool(right_re.search(nb)))
                core_hit = 0
                if aid == "cache_locality":
                    core_hit = int(bool(_CACHE_LOCALITY_CORE_LEFT_RE.search(na))) + int(bool(_CACHE_LOCALITY_CORE_RIGHT_RE.search(nb)))
                both_eng = 1 if (ca["engaged"] and cb["engaged"]) else 0
                any_eng = 1 if (ca["engaged"] or cb["engaged"]) else 0
                max_m = max(float(ca["mastery"]), float(cb["mastery"]))
                rank = (core_hit, name_hit, both_eng, any_eng, max_m, -(len(na) + len(nb)))
                pair_cands.append((rank, ca, cb))
        if not pair_cands:
            continue
        pair_cands.sort(key=lambda x: x[0], reverse=True)
        _, best_a, best_b = pair_cands[0]
        local_used.add(best_a["id"])
        local_used.add(best_b["id"])
        an = _concise_concept_label(best_a["name"])
        bn = _concise_concept_label(best_b["name"])
        score = min(0.92, base_score + (0.04 if (best_a["engaged"] and best_b["engaged"]) else (0.02 if (best_a["engaged"] or best_b["engaged"]) else 0.0)))
        matched.append((best_a, best_b, reason_tpl.format(a=an, b=bn), score))
    return matched


def cross_insights(limit: int = 4, *, require_known: bool = True) -> list[dict[str, Any]]:
    """横向跨学科观察（三层真实证据引擎 + 诚实空态护栏）：
    1) 第一层：跨科图边（cross / similar / contrast / apply / idea）与真实笔记跨科双链共现；
    2) 第二层：真实嵌入向量余弦黄金区间 [0.55, 0.85]（已配置向量模型时生效）；
    3) 第三层：零嵌入结构同构原型库（允许 OS↔计组 等跨抽象层桥接，双侧必须命中库内真实概念）；
    4) 诚实性护栏：单学科（< 2 个有效标准学科）或无真实交集恒返回空列表，绝不硬凑。
    """
    from ..graph import subjects

    raw = db.q(
        "SELECT id, name, subject, summary, status, mastery, kind, embedding, note_path "
        "FROM concepts WHERE COALESCE(kind, 'concept') != 'idea'"
    )
    if len(raw) < 2:
        return []
    engaged_ids = _real_engaged_concept_ids()
    by_id: dict[str, dict[str, Any]] = {}
    for r in raw:
        dom = subjects.normalize_subject(
            r.get("subject"),
            str(r.get("name") or ""),
            note_path=str(r.get("note_path") or ""),
        )
        by_id[r["id"]] = {
            **r,
            "domain": dom,
            "family": subjects.subject_family(dom),
            "mastery": float(r.get("mastery") or 0.0),
            "engaged": str(r["id"]) in engaged_ids,
        }

    distinct_domains = {c["domain"] for c in by_id.values() if c["domain"]}
    if len(distinct_domains) < 2:
        return []

    def _is_known(c: dict[str, Any]) -> bool:
        return bool(c.get("engaged")) or c.get("status") in ("mastered", "learning", "review") or c.get("mastery", 0.0) >= 0.15

    def _same_or_similar_name(na: str, nb: str) -> bool:
        a = re.sub(r"[\s·\-_：:（）()]+", "", str(na or "")).lower()
        b = re.sub(r"[\s·\-_：:（）()]+", "", str(nb or "")).lower()
        if not a or not b:
            return True
        return a == b or (len(a) >= 2 and a in b) or (len(b) >= 2 and b in a)

    out: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    seen_names: set[tuple[str, str]] = set()
    used_ids: set[str] = set()

    def _push(ca: dict[str, Any], cb: dict[str, Any], reason: str, score: float, bridge_tag: str) -> None:
        if not subjects.are_subjects_cross_insight_allowed(ca["domain"], cb["domain"]):
            return
        if _same_or_similar_name(ca.get("name") or "", cb.get("name") or ""):
            return
        if require_known and not (_is_known(ca) or _is_known(cb)):
            return
        # 优先让有真实互动记录 / 掌握度更高的作为锚点 A
        if (1 if cb["engaged"] else 0, cb["mastery"]) > (1 if ca["engaged"] else 0, ca["mastery"]):
            ca, cb = cb, ca
        pkey = tuple(sorted((ca["id"], cb["id"])))
        nkey = tuple(sorted((str(ca["name"]).strip().lower(), str(cb["name"]).strip().lower())))
        if pkey in seen_pairs or nkey in seen_names:
            return
        seen_pairs.add(pkey)
        seen_names.add(nkey)
        used_ids.add(ca["id"])
        used_ids.add(cb["id"])
        an = _concise_concept_label(ca["name"])
        bn = _concise_concept_label(cb["name"])
        clean_r = str(reason or "").strip() or f"{ca['domain']}与{cb['domain']}底层模型结构相通，可相互迁移理解"
        if ca["engaged"]:
            step_txt = f"你已学过 {an}（{ca['domain']} · 掌握 {int(round(ca['mastery'] * 100))}%）"
            prompt_txt = f"请从我已经学过的“{an}”（{ca['domain']}）的直觉出发，帮我串讲它和“{bn}”（{cb['domain']}）在底层原理上的共性与迁移点。"
        else:
            step_txt = f"图谱跨科关联 · {ca['domain']} × {cb['domain']}（尚未实学）"
            prompt_txt = f"请把“{an}”（{ca['domain']}）和“{bn}”（{cb['domain']}）放在一起对比，用直觉讲透它们底层相通的原理。"
        out.append({
            "id": f"cross:{pkey[0]}:{pkey[1]}",
            "anchor_id": ca["id"],
            "anchor_known": an,
            "anchor_engaged": bool(ca["engaged"]),
            "target_id": cb["id"],
            "target_concept": bn,
            "domain_a": ca["domain"],
            "domain_b": cb["domain"],
            "bridge_tag": bridge_tag,
            "score": round(float(score), 3),
            "title": f"{an} ↔ {bn}",
            "step_known": step_txt,
            "bridge_insight": clean_r,
            "entry_prompt": prompt_txt,
        })

    # 1A) 显式跨学科图边（cross / similar / idea / contrast / apply）
    links = db.q(
        "SELECT src, dst, type, reason, confidence FROM concept_links "
        "WHERE type IN ('cross', 'similar', 'idea', 'contrast', 'apply') AND valid_to IS NULL "
        "ORDER BY CASE type WHEN 'cross' THEN 0 WHEN 'similar' THEN 1 WHEN 'idea' THEN 2 WHEN 'contrast' THEN 3 ELSE 4 END, "
        "confidence DESC"
    )
    for lk in links:
        ca = by_id.get(lk.get("src") or "")
        cb = by_id.get(lk.get("dst") or "")
        if ca and cb:
            _push(ca, cb, lk.get("reason") or "", float(lk.get("confidence") or 0.78), "跨学科同构")
            if len(out) >= limit:
                return out

    # 1B) 笔记真实跨科双链共现（从 note_links 反查两端笔记各自绑定的核心概念）
    try:
        path_to_cids: dict[str, list[str]] = {}
        for cn in db.q("SELECT concept_id, note_path FROM concept_notes"):
            np_s = str(cn.get("note_path") or "").strip().casefold()
            cid_s = str(cn.get("concept_id") or "")
            if np_s and cid_s in by_id and not _is_isolated_note_path(np_s):
                path_to_cids.setdefault(np_s, []).append(cid_s)
        for cid_s, c_obj in by_id.items():
            np_s = str(c_obj.get("note_path") or "").strip().casefold()
            if np_s and not _is_isolated_note_path(np_s):
                arr = path_to_cids.setdefault(np_s, [])
                if cid_s not in arr:
                    arr.append(cid_s)
        if path_to_cids:
            nl_rows = db.q(
                "SELECT src, dst_path, target FROM note_links "
                "WHERE dst_path IS NOT NULL AND dst_path != '' ORDER BY rowid DESC LIMIT 120"
            )
            for nl in nl_rows:
                sp = str(nl.get("src") or "").strip().casefold()
                dp = str(nl.get("dst_path") or "").strip().casefold()
                if not sp or not dp or sp == dp:
                    continue
                scids = path_to_cids.get(sp) or []
                dcids = path_to_cids.get(dp) or []
                if not scids or not dcids:
                    continue
                s_best = max((by_id[i] for i in scids), key=lambda x: (1 if x["engaged"] else 0, x["mastery"]))
                d_best = max((by_id[i] for i in dcids), key=lambda x: (1 if x["engaged"] else 0, x["mastery"]))
                if s_best["id"] != d_best["id"]:
                    _push(
                        s_best,
                        d_best,
                        f"你在笔记中用双链将“{_concise_concept_label(s_best['name'])}”（{s_best['domain']}）与“{_concise_concept_label(d_best['name'])}”（{d_best['domain']}）关联起来，底层机理可相互印证",
                        0.80,
                        "笔记跨科双链",
                    )
                    if len(out) >= limit:
                        return out
    except Exception as exc:  # noqa: BLE001
        log.debug("cross_insights note_links scan skipped: %s", exc)

    # 2) 真实向量黄金区间 [0.55, 0.85] 跨学科桥接（调用 C++17 batch_cosine）
    vec_nodes = [c for c in by_id.values() if c.get("embedding") is not None and c["domain"]]
    if len(vec_nodes) >= 2:
        vecs = [from_blob(c["embedding"]) for c in vec_nodes]
        dim = len(vecs[0])
        aligned = [(c, v) for c, v in zip(vec_nodes, vecs) if len(v) == dim]
        if len(aligned) >= 2:
            mat = np.stack([v for _, v in aligned])
            cand_pairs: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
            for i, (ca, va) in enumerate(aligned):
                if require_known and not _is_known(ca):
                    continue
                sims = accel.batch_cosine(mat, va)
                for j, sim in enumerate(sims):
                    if j <= i:
                        continue
                    cb = aligned[j][0]
                    if not subjects.are_subjects_cross_insight_allowed(ca["domain"], cb["domain"]):
                        continue
                    s_val = float(sim)
                    if 0.55 <= s_val <= 0.85:
                        cand_pairs.append((s_val, ca, cb))
            cand_pairs.sort(key=lambda x: -x[0])
            for s_val, ca, cb in cand_pairs:
                _push(
                    ca,
                    cb,
                    f"{ca['domain']} × {cb['domain']} 语义结构跨科呼应，可用“{_concise_concept_label(ca['name'])}”类比理解“{_concise_concept_label(cb['name'])}”",
                    s_val,
                    "跨科迁移",
                )
                if len(out) >= limit:
                    return out[:limit]

    # 3) 零嵌入结构同构原型匹配（在未配置向量模型或结果不足时，挖掘真实跨科机制同构）
    if len(out) < limit:
        arch_hits = _match_structural_isomorphisms(
            by_id,
            used_ids=used_ids,
            require_known=require_known,
            is_known_fn=_is_known,
            same_name_fn=_same_or_similar_name,
        )
        for ca, cb, reason_txt, sc in arch_hits:
            _push(ca, cb, reason_txt, sc, "结构同构")
            if len(out) >= limit:
                break

    return out[:limit]


_REL_CONCEPT_TOK_RE = re.compile(r"[A-Za-z0-9_]{3,}|[\u4e00-\u9fff]{2,}")


def _extract_relevant_excerpt(summary: str | None, concept_name: str) -> str:
    """按目标概念关键词筛选简介段落，杜绝多话题长笔记首段串台到不相关概念卡。"""
    raw = str(summary or "").strip()
    if not raw or raw.startswith(("记录于笔记《", "关联笔记《", "知识标签 #", "层级标签 #")):
        return ""
    cname = str(concept_name or "").strip()
    if not cname:
        return raw
    tokens: list[str] = []
    for tk in _REL_CONCEPT_TOK_RE.findall(cname):
        tl = tk.casefold()
        if tl not in tokens:
            tokens.append(tl)
        if re.fullmatch(r"[\u4e00-\u9fff]{4,}", tk):
            for i in range(0, len(tk) - 1, 2):
                sub = tk[i : i + 2]
                if len(sub) == 2 and sub not in tokens:
                    tokens.append(sub)
    if not tokens:
        return raw

    parts = [p.strip() for p in re.split(r"[\n。！？!?；;]+", raw) if len(p.strip()) >= 6]
    best_p = ""
    best_s = 0
    c_low = cname.casefold()
    for p in (parts or [raw]):
        pl = p.casefold()
        sc = (10 if len(c_low) >= 2 and c_low in pl else 0) + sum(2 for tk in tokens if tk in pl)
        if sc > best_s:
            best_s = sc
            best_p = p
    return best_p if best_s >= 2 else ""


def vertical_extensions(limit: int = 6) -> list[dict[str, Any]]:
    """纵向延伸切入专题（ZPD 1 跳外沿 · 确定性算法）：
    从用户已掌握/在学概念出发，沿 extend / apply / 出向 prereq 寻找 1 跳下游延伸专题，
    强制携带旧知锚点 anchor_concept、切入理由 cut_in_reason 与搭桥指令 entry_prompt。
    """
    today_plan = daily_plan()
    in_plan_ids = {
        str(b.get("concept_id") or (b.get("refs") or [""])[0] or "")
        for b in (today_plan.get("blocks") or [])
    }
    raw = db.q(
        "SELECT id, name, subject, summary, status, mastery, kind, importance "
        "FROM concepts WHERE COALESCE(kind, 'concept') != 'idea'"
    )
    by_id = {r["id"]: r for r in raw}
    anchors = [
        r for r in raw
        if (r.get("status") in ("mastered", "learning", "review") or float(r.get("mastery") or 0) >= 0.15)
    ]
    engaged_ids = _real_engaged_concept_ids()
    # 优先以当下实时主线（未锁定且已实时改道）作为延伸学科焦距，其次取最新活跃目标，绝不被旧预设专业绑死
    ml = today_plan.get("mainline") or {}
    focus_fam = ""
    if ml.get("source") == "activity" and not today_plan.get("pinned"):
        ml_blob = f"{ml.get('subject') or ''} {ml.get('topic') or ''}".strip()
        if ml_blob:
            focus_fam = _discipline_family(_infer_discipline(ml_blob, ml.get("subject") or ""))
    if not focus_fam:
        active_gs = list(reversed(list_goals(active_only=True)))
        goal_blob = " ".join(
            str(g.get("title") or "") + " " + " ".join(str(x) for x in (g.get("concepts") or []))
            for g in active_gs[:1]
        ).lower()
        focus_fam = _discipline_family(_infer_discipline(goal_blob, goal_blob)) if goal_blob.strip() else ""

    def _anchor_rank(c: dict[str, Any]) -> tuple[int, int, float, float]:
        dom = _infer_discipline(c.get("name") or "", c.get("subject") or "")
        fam = _discipline_family(dom)
        eng_rank = 0 if str(c["id"]) in engaged_ids else 1
        focus_hit = 0 if (focus_fam and fam == focus_fam) else 1
        return (eng_rank, focus_hit, -float(c.get("mastery") or 0), -float(c.get("importance") or 0))

    anchors.sort(key=_anchor_rank)

    primary_out: list[dict[str, Any]] = []
    secondary_out: list[dict[str, Any]] = []
    seen_targets: set[str] = set()
    rel_labels = {"extend": "进阶延伸", "apply": "实战应用", "prereq": "下游解锁"}

    for anc in anchors[:32]:
        anc_engaged = str(anc["id"]) in engaged_ids
        links = db.q(
            "SELECT src, dst, type, reason FROM concept_links "
            "WHERE src=? AND type IN ('extend', 'apply', 'prereq') AND valid_to IS NULL",
            (anc["id"],),
        )
        for lk in links:
            tid = str(lk.get("dst") or "")
            if not tid or tid in seen_targets or tid == anc["id"]:
                continue
            tc = by_id.get(tid)
            if not tc or tc.get("status") == "mastered" or float(tc.get("mastery") or 0) >= 0.8:
                continue
            seen_targets.add(tid)
            anc_name = _concise_concept_label(anc.get("name") or "")
            tgt_name = _concise_concept_label(tc.get("name") or "")
            rel = str(lk.get("type") or "extend")
            raw_lk_reason = str(lk.get("reason") or "").strip()
            rel_summary = _extract_relevant_excerpt(tc.get("summary"), tgt_name)
            reason_txt = raw_lk_reason or rel_summary or f"在“{anc_name}”基础上进一步深入“{tgt_name}”"
            raw_sub = str(tc.get("subject") or "").strip()
            subj = (raw_sub if (raw_sub and not _NON_DISCIPLINE_SUBJ_RE.search(raw_sub) and len(raw_sub) <= 10) else "") or _infer_discipline(tc.get("name") or "", raw_sub) or "延伸专题"
            if anc_engaged:
                cut_reason = f"承接你已学的“{anc_name}” · {reason_txt[:72]}"
                entry_p = f"请从我已经学过的“{anc_name}”出发搭桥，带我循序切入“{tgt_name}”，讲清它解决了什么新问题以及两者怎么衔接。"
            else:
                cut_reason = f"关联前置“{anc_name}” · {reason_txt[:72]}"
                entry_p = f"请先简短铺垫“{anc_name}”，再带我循序切入“{tgt_name}”，讲清它解决了什么新问题。"
            item = {
                "id": f"ext:{tid}",
                "anchor_id": anc["id"],
                "anchor_concept": anc_name,
                "anchor_engaged": anc_engaged,
                "target_id": tid,
                "target_concept": tgt_name,
                "subject": subj,
                "_family": _discipline_family(subj),
                "relation": rel,
                "relation_label": rel_labels.get(rel, "延伸专题"),
                "mastery": round(float(tc.get("mastery") or 0.0), 3),
                "status": tc.get("status") or "new",
                "in_today_plan": tid in in_plan_ids,
                "cut_in_reason": cut_reason,
                "entry_prompt": entry_p,
            }
            if tid not in in_plan_ids:
                primary_out.append(item)
            else:
                secondary_out.append(item)

    # 学科多样性重排：同一学科大类在单次展示中最多占 2 条（若全库仅单学科则自然放行）
    all_cands = primary_out + secondary_out
    diverse: list[dict[str, Any]] = []
    fam_count: dict[str, int] = {}
    overflow: list[dict[str, Any]] = []
    for it in all_cands:
        fam = it.get("_family") or "other"
        if fam_count.get(fam, 0) < 2:
            fam_count[fam] = fam_count.get(fam, 0) + 1
            diverse.append(it)
        else:
            overflow.append(it)
    # 仅在全库本来就不足 limit 条时才用 overflow 补齐（但不让单一非目标学科独占 4 格）
    result = diverse[:limit]
    if len(result) < limit and len(fam_count) <= 1:
        result = (diverse + overflow)[:limit]
    for r in result:
        r.pop("_family", None)
    return result


# ================================================================ 时光日历 & 当日学习账单
def calendar_month(month: str | None = None) -> dict[str, Any]:
    """整月热力日历聚合接口（GET /api/learn/calendar?month=YYYY-MM）。"""
    today = config.logical_today()
    if month and re.match(r"^\d{4}-\d{2}$", str(month).strip()):
        y, m = int(month[:4]), int(month[5:7])
        if not 1 <= m <= 12:
            raise DomainValueError("ERR_LEARN_MONTH_INVALID")
    else:
        y, m = today.year, today.month
    _, days_in_month = _calendar.monthrange(y, m)
    day_list = [f"{y:04d}-{m:02d}-{d:02d}" for d in range(1, days_in_month + 1)]
    days_set = set(day_list)

    first_day = _date(y, m, 1)
    last_day = _date(y, m, days_in_month)
    since_iso = fsrs._iso(datetime.combine(first_day - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
    until_iso = fsrs._iso(datetime.combine(last_day + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))

    chat_mins, day_sess = _estimate_chat_activity_by_day(days_set, since_iso, until_iso)

    att_cnt: dict[str, int] = {d: 0 for d in day_list}
    for r in db.q("SELECT created FROM attempts WHERE created >= ? AND created <= ?", (since_iso, until_iso)):
        ld = _iso_to_local_date(r.get("created"))
        if ld in days_set:
            att_cnt[ld] += 1

    rev_cnt: dict[str, int] = {d: 0 for d in day_list}
    for r in db.q("SELECT created FROM review_logs WHERE created >= ? AND created <= ?", (since_iso, until_iso)):
        ld = _iso_to_local_date(r.get("created"))
        if ld in days_set:
            rev_cnt[ld] += 1

    note_cnt: dict[str, int] = {d: 0 for d in day_list}
    for r in db.q("SELECT path, updated FROM notes WHERE updated >= ? AND updated <= ?", (since_iso, until_iso)):
        p = str(r.get("path") or "")
        if "_memory" in p or p.startswith("_private"):
            continue
        ld = _iso_to_local_date(r.get("updated"))
        if ld in days_set:
            note_cnt[ld] += 1

    plan_rows = db.q("SELECT date, payload FROM plans WHERE date >= ? AND date <= ?", (day_list[0], day_list[-1]))
    plan_mins: dict[str, int] = {}
    for pr in plan_rows:
        pobj = config.loads(pr.get("payload"), {}) or {}
        plan_mins[pr["date"]] = int((pobj.get("progress") or {}).get("minutes_done") or 0)

    days_out: list[dict[str, Any]] = []
    total_month_mins = 0
    active_days = 0
    for d in day_list:
        cm = int(chat_mins.get(d, 0))
        a_n = att_cnt[d]
        r_n = rev_cnt[d]
        n_n = note_cnt[d]
        s_n = len(day_sess.get(d) or {})
        am = max(1, int(math.ceil(a_n * MIN_PER_PRACTICE + r_n * MIN_PER_REVIEW))) if (a_n or r_n) else 0
        pm = int(plan_mins.get(d, 0))
        mins = max(pm, cm + am)
        if mins == 0 and n_n > 0:
            mins = 5
        level = 0 if mins <= 0 else (1 if mins < 15 else (2 if mins < 35 else (3 if mins < 60 else 4)))
        total_month_mins += mins
        if mins > 0:
            active_days += 1
        days_out.append({
            "date": d,
            "minutes": mins,
            "chat_minutes": cm,
            "activity_minutes": am,
            "level": level,
            "counts": {"sessions": s_n, "reviews": r_n, "attempts": a_n, "notes": n_n},
        })

    return {
        "month": f"{y:04d}-{m:02d}",
        "year": y,
        "month_num": m,
        "total_minutes": total_month_mins,
        "active_days": active_days,
        "days": days_out,
    }


def day_ledger(date_str: str) -> dict[str, Any]:
    """单日学习账单详情（GET /api/learn/day/{YYYY-MM-DD}），供日历下方原地展开并支持跳回现场。"""
    d = _check_date(date_str)
    d_obj = _date.fromisoformat(d)
    since_iso = fsrs._iso(datetime.combine(d_obj - timedelta(days=1), time(0, 0, 0), tzinfo=timezone.utc))
    until_iso = fsrs._iso(datetime.combine(d_obj + timedelta(days=2), time(0, 0, 0), tzinfo=timezone.utc))

    chat_map, day_sess = _estimate_chat_activity_by_day({d}, since_iso, until_iso)
    chat_m = int(chat_map.get(d, 0))
    sess_meta_map = day_sess.get(d) or {}

    # 1) 当日对话列表
    sessions_out: list[dict[str, Any]] = []
    if sess_meta_map:
        sids = list(sess_meta_map.keys())
        ph = ",".join("?" for _ in sids)
        srows = db.q(f"SELECT id, title, topic, mode, updated FROM sessions WHERE id IN ({ph})", tuple(sids))
        s_by_id = {r["id"]: r for r in srows}
        for sid, info in sorted(sess_meta_map.items(), key=lambda kv: kv[1].get("last_ts", ""), reverse=True):
            sr = s_by_id.get(sid) or {}
            sessions_out.append({
                "id": sid,
                "title": sr.get("title") or sr.get("topic") or "学习对话",
                "topic": sr.get("topic") or "",
                "mode": sr.get("mode") or "chat",
                "minutes": int(info.get("minutes") or 1),
                "message_count": int(info.get("message_count") or 0),
            })

    # 2) 当日复习闪卡
    rev_rows = db.q(
        "SELECT l.card_id, l.rating, l.created, c.front, c.ref_id "
        "FROM review_logs l LEFT JOIN review_cards c ON c.id = l.card_id "
        "WHERE l.created >= ? AND l.created <= ? ORDER BY l.created DESC",
        (since_iso, until_iso),
    )
    day_revs = [r for r in rev_rows if _iso_to_local_date(r.get("created")) == d]
    rev_good = sum(1 for r in day_revs if int(r.get("rating") or 0) >= 3)
    rev_again = sum(1 for r in day_revs if int(r.get("rating") or 0) <= 1)

    # 3) 当日做题记录
    att_rows = db.q(
        "SELECT a.question_id, a.correct, a.cause, a.created, q.stem, q.concepts "
        "FROM attempts a LEFT JOIN questions q ON q.id = a.question_id "
        "WHERE a.created >= ? AND a.created <= ? ORDER BY a.created DESC",
        (since_iso, until_iso),
    )
    day_atts = [a for a in att_rows if _iso_to_local_date(a.get("created")) == d]
    att_ok = sum(1 for a in day_atts if a.get("correct"))
    att_items = [
        {
            "question_id": a.get("question_id") or "",
            "stem": truncate_math_safe(a.get("stem") or "练习题", 42),
            "correct": bool(a.get("correct")),
            "cause": a.get("cause") or "",
        }
        for a in day_atts[:10]
    ]

    # 4) 当日新建/更新笔记
    note_rows = db.q(
        "SELECT path, title, updated FROM notes WHERE updated >= ? AND updated <= ? ORDER BY updated DESC",
        (since_iso, until_iso),
    )
    day_notes = []
    for nr in note_rows:
        p = str(nr.get("path") or "")
        if "_memory" in p or p.startswith("_private"):
            continue
        if _iso_to_local_date(nr.get("updated")) == d:
            day_notes.append({"path": p, "title": nr.get("title") or p})

    # 5) 当日推进的概念（行为事件 + 概念更新）
    day_concepts: list[dict[str, Any]] = []
    seen_c: set[str] = set()
    try:
        ev_rows = db.q(
            "SELECT DISTINCT c.id, c.name, c.subject, c.mastery, c.status, e.created "
            "FROM concept_behavior_events e JOIN concepts c ON c.id = e.concept_id "
            "WHERE e.created >= ? AND e.created <= ? ORDER BY e.created DESC",
            (since_iso, until_iso),
        )
        for er in ev_rows:
            if _iso_to_local_date(er.get("created")) == d and er["id"] not in seen_c:
                seen_c.add(er["id"])
                day_concepts.append({
                    "id": er["id"],
                    "name": _concise_concept_label(er.get("name") or ""),
                    "subject": er.get("subject") or "",
                    "mastery": round(float(er.get("mastery") or 0.0), 3),
                    "status": er.get("status") or "learning",
                })
    except Exception:  # noqa: BLE001
        log.debug("Failed to load day concepts from concept_behavior_events for %s", d, exc_info=True)
    if len(day_concepts) < 6:
        c_rows = db.q(
            "SELECT id, name, subject, mastery, status, updated FROM concepts "
            "WHERE COALESCE(kind, 'concept') != 'idea' AND updated >= ? AND updated <= ? ORDER BY updated DESC",
            (since_iso, until_iso),
        )
        for cr in c_rows:
            if _iso_to_local_date(cr.get("updated")) == d and cr["id"] not in seen_c and float(cr.get("mastery") or 0) > 0:
                seen_c.add(cr["id"])
                day_concepts.append({
                    "id": cr["id"],
                    "name": _concise_concept_label(cr.get("name") or ""),
                    "subject": cr.get("subject") or "",
                    "mastery": round(float(cr.get("mastery") or 0.0), 3),
                    "status": cr.get("status") or "learning",
                })
                if len(day_concepts) >= 8:
                    break

    # 6) 当日计划完成度与总时长汇总
    prow = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
    pobj = config.loads(prow["payload"], {}) if prow else {}
    prog = pobj.get("progress") or {}
    plan_m = int(prog.get("minutes_done") or 0)
    act_m = max(1, int(math.ceil(len(day_atts) * MIN_PER_PRACTICE + len(day_revs) * MIN_PER_REVIEW))) if (day_atts or day_revs) else 0
    total_m = max(plan_m, chat_m + act_m)
    if total_m == 0 and day_notes:
        total_m = 5

    return {
        "date": d,
        "minutes": total_m,
        "chat_minutes": chat_m,
        "activity_minutes": act_m,
        "plan_minutes": plan_m,
        "sessions": sessions_out[:8],
        "concepts": day_concepts[:8],
        "reviews": {
            "total": len(day_revs),
            "good": rev_good,
            "again": rev_again,
            "items": [
                {
                    "card_id": r.get("card_id") or "",
                    "front": truncate_math_safe(r.get("front") or r.get("ref_id") or "记忆卡", 36),
                    "rating": int(r.get("rating") or 0),
                }
                for r in day_revs[:8]
            ],
        },
        "attempts": {
            "total": len(day_atts),
            "correct": att_ok,
            "wrong": len(day_atts) - att_ok,
            "items": att_items,
        },
        "notes": day_notes[:8],
        "plan_summary": {
            "done": int(prog.get("done") or 0),
            "total": int(prog.get("total") or 0),
            "ratio": float(prog.get("ratio") or 0.0),
        },
        "is_empty": total_m == 0 and not sessions_out and not day_revs and not day_atts and not day_notes,
    }


# ================================================================ 周报
def weekly_report() -> dict:
    """最近 7 个自然日学习周报：标题区间、逐日明细与顶部汇总严格按同一本地逻辑自然日口径对齐（含真实对话时长）。"""
    today = config.logical_today()
    days = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    days_set = set(days)
    since_day = days[0]
    until_day = days[-1]

    # 往前多取 1 天 UTC 下界，再按逻辑自然日精确过滤，杜绝跨时区丢数或表头与逐日不一致
    query_since_iso = fsrs._iso(config.logical_day_bounds_utc(today - timedelta(days=7))[0] - timedelta(days=1))
    raw_attempts = db.q("SELECT correct, cause, created FROM attempts WHERE created >= ?", (query_since_iso,))
    raw_reviews = db.q("SELECT rating, created FROM review_logs WHERE created >= ?", (query_since_iso,))
    chat_by_day, _ = _estimate_chat_activity_by_day(days_set, query_since_iso)

    attempts_by_day: dict[str, list[dict]] = {d: [] for d in days}
    for a in raw_attempts:
        ld = _iso_to_local_date(a.get("created"))
        if ld in days_set:
            attempts_by_day[ld].append(a)

    reviews_by_day: dict[str, list[dict]] = {d: [] for d in days}
    for r in raw_reviews:
        ld = _iso_to_local_date(r.get("created"))
        if ld in days_set:
            reviews_by_day[ld].append(r)

    daily = []
    causes: dict[str, int] = {}
    for d in days:
        day_att = attempts_by_day[d]
        day_rev = reviews_by_day[d]
        for a in day_att:
            if a.get("cause"):
                causes[a["cause"]] = causes.get(a["cause"], 0) + 1
        row = db.q1("SELECT payload FROM plans WHERE date=?", (d,))
        plan = config.loads(row["payload"], None) if row else None
        prog = (plan or {}).get("progress") or {}
        plan_minutes = int(prog.get("minutes_done") or 0)
        chat_minutes = int(chat_by_day.get(d, 0))
        # 只要当天有真实做题或记忆卡复习，按基础耗时估算有效学习分钟，避免出现「0 分钟却做了 2 题 / 复习 5 次」
        activity_minutes = (
            max(1, int(math.ceil(len(day_att) * MIN_PER_PRACTICE + len(day_rev) * MIN_PER_REVIEW)))
            if (day_att or day_rev)
            else 0
        )
        day_minutes = max(plan_minutes, chat_minutes + activity_minutes)
        daily.append({
            "date": d,
            "attempts": len(day_att),
            "correct": sum(1 for a in day_att if a["correct"]),
            "reviews": len(day_rev),
            "plan_ratio": prog.get("ratio", 0.0),
            "minutes": day_minutes,
            "chat_minutes": chat_minutes,
            "plan_minutes": plan_minutes,
            "activity_minutes": activity_minutes,
        })

    n_att = sum(d["attempts"] for d in daily)
    n_ok = sum(d["correct"] for d in daily)
    all_rev = [r for d in days for r in reviews_by_day[d]]
    n_rev = len(all_rev)

    wrong_active = db.q1("SELECT COUNT(*) AS n FROM wrong_book WHERE graduated=0")["n"]
    wrong_grad = db.q1("SELECT COUNT(*) AS n FROM wrong_book WHERE graduated=1")["n"]
    raw_wrong = db.q("SELECT last_wrong FROM wrong_book WHERE last_wrong >= ?", (query_since_iso,))
    wrong_new = sum(1 for w in raw_wrong if _iso_to_local_date(w.get("last_wrong")) in days_set)

    concepts = _gcall("list_concepts", default=None)
    if concepts is None:   # 知识网不可用时直接读表
        concepts = db.q("SELECT name, status, mastery, kind FROM concepts")
    status_count: dict[str, int] = {}
    learning_names: list[str] = []
    unmastered_names: list[str] = []
    for c in concepts:
        if (c.get("kind") or "concept") == "idea":
            continue
        st = c.get("status") or "new"
        status_count[st] = status_count.get(st, 0) + 1
        nm = str(c.get("name") or "").strip()
        if nm:
            if st == "learning" and len(learning_names) < 3:
                learning_names.append(nm)
            elif st != "mastered" and len(unmastered_names) < 3:
                unmastered_names.append(nm)
    focus_names = (learning_names or unmastered_names)[:2]
    focus_hint = f"（当前可优先巩固：{'、'.join(focus_names)}）" if focus_names else ""

    acc = round(n_ok / n_att, 3) if n_att else None
    total_mins = sum(d["minutes"] for d in daily)
    active_days = sum(1 for d in daily if d["minutes"] > 0)
    tips: list[str] = []
    if n_att == 0 and n_rev == 0:
        tips.append(f"近 7 天暂无做题与复习记录，建议从 10 分钟随堂小测或 3 张记忆卡开始建立节律{focus_hint}。")
    elif n_att == 0:
        tips.append(f"近 7 天完成了 {n_rev} 次记忆卡复习（累计 {total_mins} 分钟），但尚未提交习题；下周可补一组对应概念的变式题{focus_hint}。")
    elif n_att < 5:
        pct_txt = f"{round((acc or 0) * 100)}%"
        tips.append(f"近 7 天完成了 {n_att} 道练习题（正确率 {pct_txt}，活跃 {active_days} 天），题量偏少，建议围绕同一知识点再做 3~5 道变式题以确认是否真正掌握{focus_hint}。")
    elif acc is not None and acc < 0.6:
        pct_txt = f"{round(acc * 100)}%"
        tips.append(f"近 7 天做题 {n_att} 道、正确率 {pct_txt}，薄弱环节较多，建议放慢新概念节奏，先回看前置定义与错因{focus_hint}。")
    elif acc is not None and acc > 0.9:
        pct_txt = f"{round(acc * 100)}%"
        tips.append(
            f"近 7 天完成 {n_att} 道练习（正确率 {pct_txt}）、复习 {n_rev} 次（累计 {total_mins} 分钟，活跃 {active_days} 天），当前题型掌握稳健；下一步建议针对未掌握节点做综合应用题或费曼复述检验{focus_hint}。"
        )
    else:
        pct_txt = f"{round((acc or 0) * 100)}%"
        tips.append(f"近 7 天完成 {n_att} 道练习（正确率 {pct_txt}）、复习 {n_rev} 次（累计 {total_mins} 分钟），节奏平稳，可继续按计划推进{focus_hint}。")
    if causes:
        top = max(causes.items(), key=lambda x: x[1])[0]
        tips.append({"概念不清": "错因以概念不清为主：回到定义，用自己的话复述。",
                     "方法不会": "错因以方法不会为主：多看范例拆解，再做变式题。",
                     "计算失误": "错因以计算失误为主：放慢计算，养成检验习惯。",
                     "审题错误": "错因以审题错误为主：做题前圈出已知与所求。",
                     "粗心": "错因以粗心为主：做完回头检查符号与单位。"}.get(top, ""))
    if wrong_active > 0:
        tips.append(f"错题本还有 {wrong_active} 道没过关，跟着复习提醒再做几遍，连对 3 次就能消掉。")
    return {
        "since": since_day,
        "until": until_day,
        "attempts": n_att,
        "correct": n_ok,
        "accuracy": acc,
        "reviews": n_rev,
        "review_again": sum(1 for r in all_rev if r["rating"] == 1),
        "wrong": {"active": wrong_active, "graduated": wrong_grad, "new_this_week": wrong_new},
        "causes": causes,
        "daily": daily,
        "concepts": status_count,
        "minutes": total_mins,
        "suggestions": [t for t in tips if t],
    }

