"""首次启动演示数据（仅在非测试环境且尚未初始化时写入）：
- 6 篇带标准 LaTeX 公式与双链的 Obsidian 兼容笔记
- 14 个跨学科概念与类型化关系边（含思想节点）
- 1 个知识库（高等数学核心定理讲义）
- 1 套精选习题集 + 错题记录 + FSRS 复习卡片 + 学习目标
"""
from __future__ import annotations

import asyncio
import logging

from .. import db

log = logging.getLogger("kw.harness.demo_seed")
_BG_TASKS: set[asyncio.Task] = set()


DEMO_NOTES = [
    (
        "数学/傅里叶级数.md",
        {"title": "傅里叶级数", "status": "learning", "mastery": 0.55, "subject": "数学", "tags": ["数学", "信号处理", "基展开"]},
        """# 傅里叶级数

> [!note] 核心命题
> 满足狄利克雷条件的周期函数 $f(x)$（周期 $2\\pi$），可分解为正交三角函数基的线性叠加。

## 级数展开式

$$f(x) = \\frac{a_0}{2} + \\sum_{n=1}^{\\infty} \\left( a_n \\cos nx + b_n \\sin nx \\right)$$

利用 [[三角函数正交性]] 对等式两边投影，可独立解出每一项系数：

$$a_n = \\frac{1}{\\pi} \\int_{-\\pi}^{\\pi} f(x) \\cos nx \\, dx$$

$$b_n = \\frac{1}{\\pi} \\int_{-\\pi}^{\\pi} f(x) \\sin nx \\, dx$$

## 结构联系

- **同构对比**：与 [[泰勒展开]] 同属 [[基展开]] 思想——泰勒采用幂函数基 $1, x, x^2, \\dots$ 做局部逼近，傅里叶采用正交三角基做全局均方逼近。
- **复指数形式**：结合 [[欧拉公式]] $e^{inx} = \\cos nx + i \\sin nx$，可写为更对称的复数形式 $f(x) = \\sum_{n=-\\infty}^{\\infty} c_n e^{inx}$。

> [!warning] 边界与退化
> 在跳跃间断点 $x_0$ 处，级数收敛于左右极限均值 $\\frac{f(x_0^-) + f(x_0^+)}{2}$，且跳变邻域恒存在约 $9\\%$ 的过冲（吉布斯现象）。
""",
    ),
    (
        "数学/泰勒展开.md",
        {"title": "泰勒展开", "status": "mastered", "mastery": 0.85, "subject": "数学", "tags": ["数学", "微积分", "基展开"]},
        """# 泰勒展开

> [!note] 核心命题
> 用一点 $x_0$ 处的各阶导数信息构造多项式，在局部逼近光滑函数。

$$f(x) = \\sum_{n=0}^{\\infty} \\frac{f^{(n)}(x_0)}{n!} (x - x_0)^n$$

## 经典麦克劳林级数

- $e^x = 1 + x + \\frac{x^2}{2!} + \\frac{x^3}{3!} + \\cdots$
- $\\sin x = x - \\frac{x^3}{3!} + \\frac{x^5}{5!} - \\cdots$
- $\\cos x = 1 - \\frac{x^2}{2!} + \\frac{x^4}{4!} - \\cdots$

将 $ix$ 代入 $e^x$ 的级数即可导出 [[欧拉公式]]。与 [[傅里叶级数]] 共享底层的 [[基展开]] 思想。
""",
    ),
    (
        "数学/三角函数正交性.md",
        {"title": "三角函数正交性", "status": "review", "mastery": 0.65, "subject": "数学", "tags": ["数学", "正交"]},
        """# 三角函数正交性

在区间 $[-\\pi, \\pi]$ 上定义函数内积 $\\langle f, g \\rangle = \\int_{-\\pi}^{\\pi} f(x)g(x)\\,dx$，三角函数系 $1, \\cos x, \\sin x, \\cos 2x, \\sin 2x, \\dots$ 两两正交：

$$\\int_{-\\pi}^{\\pi} \\sin mx \\cos nx \\, dx = 0, \\qquad \\int_{-\\pi}^{\\pi} \\cos mx \\cos nx \\, dx = \\pi \\delta_{mn} \\ (m,n \\ge 1)$$

这一性质与无穷维向量空间中的正交基投影同构，是推导 [[傅里叶级数]] 系数的唯一支点。
""",
    ),
    (
        "数学/欧拉公式.md",
        {"title": "欧拉公式", "status": "learning", "mastery": 0.45, "subject": "数学", "tags": ["数学", "复分析"]},
        """# 欧拉公式

$$e^{i\\theta} = \\cos\\theta + i\\sin\\theta$$

当 $\\theta = \\pi$ 时得到恒等式 $e^{i\\pi} + 1 = 0$。几何上，乘以 $e^{i\\theta}$ 等价于复平面上的逆时针旋转 $\\theta$ 弧度。可由 [[泰勒展开]] 严格导出，也是将 [[傅里叶级数]] 推广到复频域的桥梁。
""",
    ),
    (
        "控制与系统/PID控制.md",
        {"title": "PID控制", "status": "learning", "mastery": 0.50, "subject": "自动化", "tags": ["自动化", "反馈"]},
        """# PID 控制

比例-积分-微分控制器根据误差 $e(t) = r(t) - y(t)$ 计算控制量：

$$u(t) = K_p e(t) + K_i \\int_0^t e(\\tau)\\,d\\tau + K_d \\frac{de(t)}{dt}$$

- $K_p$ 响应当前偏差，$K_i$ 消除稳态余差，$K_d$ 预测变化趋势并抑制超调。
- 与电子学中的负反馈放大电路、生理学中的稳态调节同属 **反馈控制** 思想。
""",
    ),
    (
        "计算机/信息熵.md",
        {"title": "信息熵", "status": "learning", "mastery": 0.40, "subject": "计算机", "tags": ["信息论", "熵"]},
        """# 信息熵

香农信息熵度量离散随机变量 $X$ 的平均不确定性：

$$H(X) = -\\sum_{i=1}^{n} p(x_i) \\log_2 p(x_i)$$

当分布均匀时 $H(X)$ 取最大值 $\\log_2 n$；当某一结果确定发生时 $H(X) = 0$。与统计物理中的玻尔兹曼熵 $S = k_B \\ln \\Omega$ 在数学形式上完全同构。
""",
    ),
]


async def _seed_async() -> dict:
    from ..vault import store
    from ..graph import graph
    from ..rag import kb
    from ..learn import exercises, fsrs, learner, planner

    for path, fm, body in DEMO_NOTES:
        if not store.read_note(path):
            store.write_note(path, frontmatter=fm, body=body, origin="user")

    concepts_spec = [
        ("三角函数", "数学", "周期正弦与余弦函数及其恒等变换。", "mastered", 0.92, None),
        ("积分", "数学", "定积分与原函数，微积分基本定理。", "mastered", 0.86, None),
        ("换元积分", "数学", "变量替换求积分，定积分需同步变换上下限。", "review", 0.68, None),
        ("内积", "数学", "将向量点积推广到一般线性空间，定义长度与夹角。", "mastered", 0.80, None),
        ("泰勒展开", "数学", "用一点的各阶导数构造幂级数局部逼近光滑函数。", "mastered", 0.85, "数学/泰勒展开.md"),
        ("三角函数正交性", "数学", "不同频率三角函数在整周期上的内积为零。", "review", 0.65, "数学/三角函数正交性.md"),
        ("欧拉公式", "数学", "连接复指数与平面旋转的核心桥梁 e^{iθ}=cosθ+i sinθ。", "learning", 0.45, "数学/欧拉公式.md"),
        ("傅里叶级数", "数学", "将周期函数分解为正交三角函数基的无穷级数。", "learning", 0.55, "数学/傅里叶级数.md"),
        ("傅里叶变换", "数学", "将非周期信号映射到连续频谱的积分变换。", "new", 0.0, None),
        ("主成分分析", "统计", "寻找最大方差正交方向做降维投影。", "new", 0.0, None),
        ("负反馈放大电路", "电子", "引回输出反相信号以稳定增益并减小失真。", "mastered", 0.78, None),
        ("PID控制", "自动化", "利用比例、积分、微分三项偏差校正系统输出。", "learning", 0.50, "控制与系统/PID控制.md"),
        ("热力学熵", "物理", "度量宏观态对应微观状态数的对数 S = k ln Ω。", "mastered", 0.75, None),
        ("信息熵", "计算机", "度量随机变量不确定性的期望信息量 H = -Σ p log p。", "learning", 0.40, "计算机/信息熵.md"),
    ]
    ids: dict[str, str] = {}
    for name, subj, summ, st, m, npath in concepts_spec:
        c = await graph.upsert_concept(name, subj, summ, note_path=npath, status=st)
        graph.set_mastery(c["id"], m, st)
        ids[name] = c["id"]

    idea_basis = await graph.upsert_concept("基展开", "跨学科思想", "选定正交基后，任意对象表示为基上的投影分量之和。", kind="idea", status="idea")
    idea_fb = await graph.upsert_concept("负反馈调节", "跨学科思想", "以输出与目标之差反向修正输入，使系统收敛稳定。", kind="idea", status="idea")
    ids["基展开"] = idea_basis["id"]
    ids["负反馈调节"] = idea_fb["id"]

    links_spec = [
        ("三角函数", "三角函数正交性", "prereq", "正交积分依赖三角恒等式", True),
        ("积分", "三角函数正交性", "prereq", "内积由定积分定义", True),
        ("积分", "换元积分", "extend", "定积分的变量替换法则", True),
        ("三角函数正交性", "傅里叶级数", "prereq", "系数公式完全由正交性消去交叉项导出", True),
        ("泰勒展开", "欧拉公式", "prereq", "将 ix 代入指数幂级数导出欧拉公式", True),
        ("泰勒展开", "傅里叶级数", "similar", "局部幂基逼近 vs 全局三角基逼近", True),
        ("内积", "三角函数正交性", "similar", "函数乘积积分即无穷维函数空间的内积", False),
        ("欧拉公式", "傅里叶变换", "prereq", "复指数核 e^{-iωt} 的基础", True),
        ("傅里叶级数", "傅里叶变换", "extend", "周期趋于无穷时离散谱过渡为连续谱", True),
        ("泰勒展开", "基展开", "idea", "幂函数基展开", True),
        ("傅里叶级数", "基展开", "idea", "正交三角基展开", True),
        ("主成分分析", "基展开", "idea", "协方差特征向量正交基投影", False),
        ("负反馈放大电路", "PID控制", "cross", "均以输出误差反向调节输入", True),
        ("负反馈放大电路", "负反馈调节", "idea", "硬件电路中的负反馈实现", True),
        ("PID控制", "负反馈调节", "idea", "控制工程中的连续负反馈律", True),
        ("热力学熵", "信息熵", "cross", "同构的对数概率度量形式", True),
    ]
    for s, t, tp, rsn, conf in links_spec:
        if s in ids and t in ids:
            graph.add_link(ids[s], ids[t], tp, rsn, confirmed=conf, origin="seed", confidence=0.88)

    if not kb.list_kbs():
        k = kb.create_kb("高等数学核心讲义", "同济高数级数与积分章节摘录，供 RAG 溯源与防幻觉校验。")
        await kb.add_document(
            k["id"],
            "第十二章 傅里叶级数与正交系",
            text=(
                "狄利克雷收敛定理：设 f(x) 是周期为 2π 的周期函数，如果它在一个周期上分段单调且至多有有限个第一类间断点，"
                "则 f(x) 的傅里叶级数收敛；在连续点处收敛于 f(x)，在跳跃间断点 x0 处收敛于 [f(x0-) + f(x0+)] / 2。\n\n"
                "正交性原理：三角函数系 1, cos x, sin x, cos 2x, sin 2x, ... 在 [-π, π] 上两两正交。"
                "任意两个不同频率正弦或余弦函数的乘积在 [-π, π] 上的定积分恒等于 0。\n\n"
                "奇偶函数简化：若 f(x) 为奇函数，则偶函数项系数 a_n = 0，级数只含正弦项（正弦级数）；"
                "若 f(x) 为偶函数，则 b_n = 0，级数只含常数项与余弦项（余弦级数）。"
            ),
            source="同济高等数学·第12章",
        )

    if not exercises.list_sets():
        qset = exercises.create_set("微积分与傅里叶精选题", source="custom", description="含正交性、奇偶简化与换元积分核心题")
        q1 = exercises.add_question(
            qset["id"],
            "计算定积分 $\\int_{-\\pi}^{\\pi} \\sin 3x \\cos 5x \\, dx$ 的值。",
            qtype="blank",
            answer="0",
            explanation="由三角函数系正交性，不同函数的乘积在一个周期 $[-\\pi, \\pi]$ 上积分为 $0$。",
            concepts=["三角函数正交性", "傅里叶级数"],
            difficulty=0.35,
            source="同济高数习题 12-7",
        )
        q2 = exercises.add_question(
            qset["id"],
            "设周期为 $2\\pi$ 的方波在 $(-\\pi,0)$ 取 $-1$，在 $(0,\\pi)$ 取 $1$，其傅里叶级数只包含哪类项？",
            qtype="choice",
            options=["A. 常数项与余弦项", "B. 奇次正弦项 sin(2k-1)x", "C. 偶次正弦项 sin(2kx)", "D. 全部正弦与余弦项"],
            answer="B",
            explanation="该方波为奇函数，故 $a_n = 0$；进一步积分可得偶次项 $b_{2k} = 0$，仅剩奇次正弦项 $\\frac{4}{\\pi}\\sum \\frac{\\sin(2k-1)x}{2k-1}$。",
            concepts=["傅里叶级数"],
            difficulty=0.45,
            source="经典题",
        )
        q3 = exercises.add_question(
            qset["id"],
            "计算定积分 $\\int_0^1 x\\sqrt{1-x^2}\\,dx$。",
            qtype="blank",
            answer="1/3",
            explanation="令 $u = 1 - x^2$，则 $du = -2x\\,dx$，注意积分上下限同步由 $0 \\to 1$ 变为 $1 \\to 0$，积分值为 $\\frac{1}{2}\\int_0^1 u^{1/2}du = \\frac{1}{3}$。",
            concepts=["换元积分"],
            difficulty=0.4,
            source="考研数一基础题",
        )
        await exercises.grade(q1["id"], "pi")   # 预置一道典型错题供穿插与错题本演示
        await exercises.grade(q3["id"], "2/3")

    if not fsrs.due_cards(limit=5):
        fsrs.new_card("concept", "euler", "写出欧拉公式，并说明 $e^{i\\pi}+1$ 的值。", "$$e^{i\\theta} = \\cos\\theta + i\\sin\\theta, \\quad e^{i\\pi} + 1 = 0$$")
        fsrs.new_card("concept", "dirichlet", "傅里叶级数在跳跃间断点 $x_0$ 处收敛于什么值？", "左右极限的算术平均值：$$\\frac{f(x_0^-) + f(x_0^+)}{2}$$")
        fsrs.new_card("concept", "shannon", "写出离散随机变量的信息熵公式。", "$$H(X) = -\\sum_{i=1}^n p(x_i)\\log_2 p(x_i)$$")

    if not planner.list_goals():
        planner.create_goal("考研数学一与信号基础贯通", target_date="2027-03-20", daily_minutes=70,
                            concepts=["傅里叶级数", "欧拉公式", "傅里叶变换", "换元积分"])
    learner.update_profile({"name": "小林", "goal": "考研数学一与跨学科数学直觉", "strengths": ["Python 编程", "几何直觉"], "weaknesses": ["换元积分上下限", "抽象收敛证明"]})
    db.set_setting("demo_seeded", True)
    return {"ok": True, "notes": len(DEMO_NOTES), "concepts": len(ids)}


def ensure_demo_data(force: bool = False) -> dict:
    if not force and db.get_setting("demo_seeded"):
        return {"ok": True, "skipped": True}
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_seed_async())
    # 若已在事件循环中，创建后台任务并保留强引用（防 GC 回收与吞异常）
    task = loop.create_task(_seed_async())
    _BG_TASKS.add(task)

    def _on_done(t: asyncio.Task) -> None:
        _BG_TASKS.discard(t)
        if not t.cancelled():
            exc = t.exception()
            if exc is not None:
                log.warning("Background demo_seed task failed", exc_info=exc)

    task.add_done_callback(_on_done)
    return {"ok": True, "scheduled": True}
