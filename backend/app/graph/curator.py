"""常量窗口 AI 知识网整理引擎与确定性健康体检（防规模退化）。

核心机制：
1. 写时局部对齐（`suggest_tags_and_links_for_note`）：
   - 无论图谱有 50 还是 50,000 个节点，单次只召回 O(1) 常量上下文（Top-15 词表匹配 Tag + PPR k=12 局部子图 + L2/L3 金字塔摘要），
     避免上下文膨胀与命名漂移。
2. 脏社区分治整理（`curate_dirty_communities`）：
   - 利用 `graph.communities()` 将大图切分为 10–30 节点的局域社区，仅对近期变更社区或指定学科生成结构化补丁提案
     （`merge_tags` / `add_link` / `invalidate_link` / `retype_link`）。
3. 确定性硬护栏（`validate_graph_ops`）：
   - `prereq` 边严格无环（DAG 校验）；
   - 单节点度数上限防毛线球枢纽；
   - 拦截容器名与元标签；
   - 所有高风险结构整理默认进入 `study_drafts` 草稿箱（`kind='graph_patch'`）经用户确认后原子落库，合并 Tag 时同步回写 Markdown `frontmatter.tags`。
4. 零 LLM 健康体检（`graph_health`）：
   - 实时监测悬空 `note_path`、孤立节点率、`prereq` 环路、高度数枢纽与近义重复 Tag 候选。
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Any

from .. import config, db
from ..errors import DomainValueError
from ..vault import store
from . import auto_link, graph as g, pyramid

log = logging.getLogger("kw.graph.curator")

MAX_PREREQ_IN_DEGREE = 6
MAX_TOTAL_DEGREE = 18
MAX_COMMUNITY_WINDOW = 24
MAX_COMMUNITIES_PER_RUN = 2

#: 明确属于整门课程、大模块或空泛模板的粗粒度概念名（不应直接作为单个学习路径原子节点）
_COARSE_EXACT_NAMES: set[str] = {
    "数字电路", "数字电路基础", "数字逻辑", "数字逻辑电路",
    "离散数学", "离散数学基础",
    "数据结构", "数据结构基础", "数据结构与算法", "数据结构与核心算法", "算法与数据结构", "核心算法",
    "微控制器与外设", "嵌入式", "嵌入式基础", "嵌入式系统", "嵌入式开发", "单片机基础",
    "计算机系统", "计算机系统基础", "计算机组成", "计算机组成原理", "计算机网络", "计算机网络基础",
    "操作系统", "操作系统基础", "操作系统原理", "数据库", "数据库基础", "数据库系统", "数据库原理",
    "高等数学", "高数", "微积分", "微积分基础", "线性代数", "线性代数基础", "概率论", "概率论与数理统计",
    "大学物理", "物理基础", "力学基础", "电磁学基础", "有机化学", "无机化学", "物理化学",
    "c语言", "c语言基础", "c语言与指针内存", "python基础", "java基础", "编程语言机理",
    "人工智能基础", "机器学习基础", "深度学习基础", "外语学习",
    "运动学与牛顿定律", "功、能与动量守恒", "振动与波动",
}

_COARSE_CHAPTER_PREFIX_RE = re.compile(
    r"^(?:第\s*[0-9一二三四五六七八九十百]+\s*[章节讲课单元篇模块]|(?:ch|chapter|unit|module|part|lecture|lec)\s*0*\d+)",
    re.I,
)
_COARSE_TEMPLATE_SUFFIX_RE = re.compile(
    r"(?:基础导论|基础概念|基础知识|基础框架|前置直觉|核心机制|核心原理|关键机制|典型方法|综合实战|实战应用|综合应用|核心体系|总览|概论|导论|综述|全解|合集|知识库|讲义|学习阶段)$"
)
COARSE_TEMPLATE_SUFFIX_RE = _COARSE_TEMPLATE_SUFFIX_RE
_COARSE_BROAD_SUFFIX_RE = re.compile(r"(?:基础|入门|概述|体系|模块|专题)$")
_COARSE_COURSE_PRINCIPLE_RE = re.compile(
    r"(?:操作系统|数据库|计算机组成|编译|通信|微机|电路|自动控制|软件工程|核心|基本|基础)原理$"
)


def is_coarse_concept_name(name: str | None) -> bool:
    """判断名称是否属于整门课程/章节/空泛模板级粗粒度节点（而非 15–25 分钟可检验的原子知识点）。"""
    clean = " ".join(str(name or "").split()).strip()
    if not clean:
        return False
    low = clean.casefold()
    if low in _COARSE_EXACT_NAMES:
        return True
    if _COARSE_CHAPTER_PREFIX_RE.match(clean):
        return True
    if _COARSE_TEMPLATE_SUFFIX_RE.search(clean):
        return True
    if _COARSE_COURSE_PRINCIPLE_RE.search(clean):
        return True
    if len(clean) >= 4 and _COARSE_BROAD_SUFFIX_RE.search(clean):
        return True
    return False


def is_coarse_concept(concept: dict[str, Any] | None) -> bool:
    """判断概念对象是否为粗粒度章节/模板/层级容器节点。"""
    if not isinstance(concept, dict):
        return False
    if str(concept.get("kind") or "concept") == "idea":
        return False
    if str(concept.get("source_origin") or "") == "tag_group":
        return True
    return is_coarse_concept_name(concept.get("name"))


#: 离线/兜底原子级知识链词库：确保每一节点均可在 15–25 分钟讲透并用 1–3 道具体题检验
_ATOMIC_DOMAIN_CHAINS: tuple[tuple[re.Pattern[str], str, list[dict[str, str]]], ...] = (
    (
        re.compile(r"数字电路|数字逻辑|逻辑门|卡诺图|触发器|状态机|组合逻辑|时序逻辑", re.I),
        "数字逻辑电路",
        [
            {"name": "格雷码(Gray码)与二进制补码", "summary": "掌握补码加减溢出判定与格雷码相邻仅变一位的防毛刺编码意义。"},
            {"name": "基本逻辑门与德摩根定律", "summary": "熟练运用与/或/非/异或真值表与德摩根律化简逻辑表达式。"},
            {"name": "卡诺图画圈化简法则", "summary": "按 2^k 相邻方格画最大最简圈并合理利用无关项消去冗余变量。"},
            {"name": "组合逻辑竞争与冒险消除", "summary": "识别 Y=A+A' 尖峰毛刺并用增加冗余卡诺圈或选通时钟消除冒险。"},
            {"name": "D触发器与SR锁存器特性方程", "summary": "区分电平敏感锁存器与边沿触发器，掌握特性方程与约束条件。"},
            {"name": "建立时间与保持时间约束", "summary": "会算最高时钟频率 f_max，并理解为何保持时间违例不能靠降频解决。"},
            {"name": "Moore与Mealy同步状态机", "summary": "完成状态转移图、状态编码与次态激励方程设计及自启动检查。"},
        ],
    ),
    (
        re.compile(r"stm32|单片机|微控制器|外设|gpio|中断|嵌入式|电子|自动化|通信|电气", re.I),
        "电子与嵌入式",
        [
            {"name": "格雷码(Gray码)与位掩码运算", "summary": "掌握置位、清零、翻转位掩码写法以及格雷码编码的硬件防错意义。"},
            {"name": "C语言指针与寄存器地址映射", "summary": "理解指针强转物理地址读写外设寄存器与结构体偏移映射方式。"},
            {"name": "volatile防编译器优化语义", "summary": "明白为何中断标志与硬件状态寄存器必须加 volatile 防止寄存器缓存错读。"},
            {"name": "GPIO推挽与开漏输出模式", "summary": "对比推挽强驱动与开漏线与电平转换，掌握上拉电阻选型场景。"},
            {"name": "BSRR原子置位复位防竞态", "summary": "用 GPIOx_BSRR 单周期写替代 ODR 读-改-写，避免中断打断导致引脚覆写。"},
            {"name": "EXTI外部中断与NVIC抢占优先级", "summary": "理清边沿触发、抢占与响应优先级嵌套规则及退出前清除挂起位。"},
            {"name": "定时器PWM脉宽调制与占空比", "summary": "根据 PSC/ARR/CCR 计算输出频率与占空比并控制电机或亮度。"},
            {"name": "I2C开漏仲裁与SPI四模式时序", "summary": "掌握 I2C 起始/应答/时钟拉伸与 SPI CPOL/CPHA 采样沿配对。"},
        ],
    ),
    (
        re.compile(r"c语言|指针内存|指针与内存|结构体内存", re.I),
        "C语言与内存机理",
        [
            {"name": "栈区堆区与静态存储生命周期", "summary": "分清局部变量栈帧销毁时机与 malloc 堆内存手动释放边界。"},
            {"name": "指针算术与数组退化规则", "summary": "理解 p+1 按类型步长偏移，以及数组传参退化为首元素指针的坑点。"},
            {"name": "二级指针与函数指针回调", "summary": "会用二级指针修改外部指针指向，并写出表驱动/回调接口。"},
            {"name": "结构体内存对齐与位域布局", "summary": "按自然对齐计算 sizeof 填充字节，避免跨端协议解析错位。"},
            {"name": "位运算掩码与大小端字节序", "summary": "熟练做位段提取、拼接及主机序与网络大端字节序转换。"},
            {"name": "volatile与const限定语义", "summary": "区分常量指针与指针常量，掌握硬件寄存器访问中的 volatile 约束。"},
        ],
    ),
    (
        re.compile(r"离散数学|命题逻辑|谓词|二元关系|等价关系|偏序|哈斯图|递推", re.I),
        "离散数学",
        [
            {"name": "命题联结词与真值表构造", "summary": "准确区分蕴含 p->q 假前提真结论语义与双条件等价判定。"},
            {"name": "逻辑等价演算与德摩根律", "summary": "运用吸收律、分配律与德摩根律把复合命题化简到最简形式。"},
            {"name": "主析取范式与主合取范式", "summary": "由真值表成真/成假赋值唯一写出极小项与极大项编码。"},
            {"name": "一阶谓词量词否定与前束范式", "summary": "掌握全称/存在量词取反互换规则及约束变元改名边界。"},
            {"name": "二元关系自反对称传递判定", "summary": "从关系矩阵与有向图快速判断五类性质并求三种闭包。"},
            {"name": "等价关系与等价类划分", "summary": "理解等价关系与集合划分的一一对应及商集构造意义。"},
            {"name": "偏序集与哈斯图极值元", "summary": "绘制哈斯图并准确区分极大元/最大元、上界与最小上界。"},
            {"name": "数学归纳法与递推特征方程", "summary": "用第二数学归纳法证明命题，并用特征根求解常系数线性递推。"},
        ],
    ),
    (
        re.compile(r"数据结构|核心算法|算法|图论|计算机科学|编程|软件|人工智能|机器学习|\bai\b", re.I),
        "数据结构与算法",
        [
            {"name": "顺序表与单链表插删复杂度", "summary": "对比连续内存随机访问与指针断链重连的时间/空间权衡。"},
            {"name": "栈LIFO与循环队列队满判定", "summary": "用栈解括号匹配与单调栈，掌握循环队列留一空位判满条件。"},
            {"name": "二分查找循环不变量与边界", "summary": "严控左闭右闭/左闭右开区间收缩条件，零死循环求上下界。"},
            {"name": "二叉树递归遍历与非递归栈", "summary": "由前序+中序唯一还原树结构，并用显式栈改写中序遍历。"},
            {"name": "哈希冲突开放寻址与链地址法", "summary": "理解装载因子对探查长度的影响及扩容 rehash 触发机制。"},
            {"name": "邻接表与邻接矩阵图存储", "summary": "对比稀疏图与稠密图存储开销，手写带权邻接表结构。"},
            {"name": "BFS层序遍历与无权最短路", "summary": "利用队列先进先出特性按距离层次扩展并记录前驱路径。"},
            {"name": "DFS回溯与DAG拓扑排序", "summary": "用 Kahn 入度队列或 DFS 后序检测有向环并输出拓扑序。"},
            {"name": "Dijkstra非负权贪心松弛", "summary": "理解优先队列出队即确定最短路的贪心前提与负权边失效反例。"},
            {"name": "动态规划状态转移与无后效性", "summary": "提炼子问题状态定义、转移方程与初始边界，完成空间压缩。"},
        ],
    ),
    (
        re.compile(r"操作系统|计算机系统|虚拟内存|页表|进程|线程|死锁|调度", re.I),
        "操作系统",
        [
            {"name": "用户态内核态与系统调用切换", "summary": "理解陷阱指令、上下文保存与特权级保护隔离机制。"},
            {"name": "进程PCB与线程共享地址空间", "summary": "分清进程独立资源分配单位与线程轻量调度及栈隔离边界。"},
            {"name": "互斥锁信号量与生产者消费者", "summary": "用 PV 操作保证临界区互斥与有界缓冲区同步不丢唤醒。"},
            {"name": "死锁四必要条件与银行家算法", "summary": "掌握破坏循环等待的加锁序策略与安全序列试探检验。"},
            {"name": "虚拟内存多级页表与TLB快表", "summary": "完成虚拟地址到物理页框拆解与有效访问时间 EAT 计算。"},
            {"name": "缺页中断与LRU页面置换", "summary": "理解 Belady 异常为何发生在 FIFO 而不会出现在栈类 LRU 算法。"},
        ],
    ),
    (
        re.compile(r"计算机网络|tcp|udp|http|ip|子网|路由|拥塞控制", re.I),
        "计算机网络",
        [
            {"name": "IPv4子网划分与CIDR掩码计算", "summary": "根据掩码速算网络号、广播地址与可用主机范围。"},
            {"name": "ARP地址解析与以太网帧封装", "summary": "理清跨网段转发时 IP 不变而逐跳 MAC 替换的过程。"},
            {"name": "TCP三次握手与四次挥手状态", "summary": "理解 TIME_WAIT 2MSL 等待原因与半关闭 FIN/ACK 交互。"},
            {"name": "TCP滑动窗口与流量控制", "summary": "根据接收方 rwnd 动态调节发送窗口并处理零窗口探测。"},
            {"name": "TCP慢启动与拥塞避免机制", "summary": "区分超时重传与三次冗余 ACK 触发的 cwnd 与 ssthresh 调整。"},
        ],
    ),
    (
        re.compile(r"数据库|sql|索引|b\+树|mvcc|事务|wal", re.I),
        "数据库系统",
        [
            {"name": "主键外键与第三范式消除冗余", "summary": "识别部分函数依赖与传递依赖并完成无损连接分解。"},
            {"name": "B+树索引页结构与范围查询", "summary": "理解非叶节点只存键值与叶节点双向链表对磁盘 I/O 的优化。"},
            {"name": "复合索引最左前缀匹配原则", "summary": "判断联合索引在范围条件与回表覆盖索引下的命中与失效。"},
            {"name": "事务ACID与四种隔离级别异常", "summary": "清晰对比脏读、不可重复读与幻读及对应隔离级别防护。"},
            {"name": "MVCC快照读与ReadView可见性", "summary": "沿 undo log 版本链按 trx_id 判断当前事务可见的数据版本。"},
            {"name": "WAL预写日志与崩溃重做撤销", "summary": "理解 redo log 确保持久性与 undo log 保障原子回滚的协同。"},
        ],
    ),
    (
        re.compile(r"高等数学|高数|微积分|导数|积分|极限|泰勒|傅里叶|级数", re.I),
        "高等数学",
        [
            {"name": "数列极限与ε-N定量定义", "summary": "用 ε-N 语言刻画收敛并判别单调有界与夹逼准则适用场景。"},
            {"name": "等价无穷小替换与乘除边界", "summary": "记牢 sin x~x 等替换公式并避免加减项直接替换引发的错解。"},
            {"name": "导数定义与复合函数链式法则", "summary": "从差商极限推导求导规则并处理分段函数在分界点可导性。"},
            {"name": "洛必达法则前提与失效反例", "summary": "核对 0/0 或 ∞/∞ 型与导数比极限存在条件，防盲目求导循环。"},
            {"name": "泰勒展开与拉格朗日余项估计", "summary": "用高阶导数构造局部多项式逼近并定量估算截断误差上界。"},
            {"name": "定积分换元法与分部积分法", "summary": "掌握换元同步换上下限以及分部积分 LIATE 选取顺序。"},
            {"name": "三角函数正交性与内积投影", "summary": "利用正交积分消去交叉项独立提取周期函数各阶谐波系数。"},
            {"name": "傅里叶级数展开与吉布斯现象", "summary": "写出周期函数正交三角展开并理解间断点处收敛均值与过冲。"},
        ],
    ),
    (
        re.compile(r"线性代数|矩阵|特征值|行列式|向量空间|线性变换", re.I),
        "线性代数",
        [
            {"name": "高斯消元与行最简阶梯形", "summary": "通过初等行变换定位主元列与自由未知量，稳定求解线性方程组。"},
            {"name": "向量线性无关与极大无关组", "summary": "判断向量组是否冗余并把其余向量唯一表示为基底线性组合。"},
            {"name": "矩阵秩与齐次方程基础解系", "summary": "用 n - r(A) 确定解空间维数并写出通解的参数结构。"},
            {"name": "行列式几何体积与余子式展开", "summary": "把 det(A) 理解为线性变换面积/体积缩放因子与可逆判据。"},
            {"name": "特征值特征向量与对角化条件", "summary": "求特征多项式根并判断何时存在 n 个线性无关特征向量。"},
            {"name": "施密特正交化与实对称谱分解", "summary": "构造标准正交基，理解对称矩阵必可正交对角化的几何意义。"},
        ],
    ),
    (
        re.compile(r"概率论|数理统计|贝叶斯|随机变量|正态分布|期望|方差", re.I),
        "概率与统计",
        [
            {"name": "条件概率与全概率公式分解", "summary": "通过完备事件组拆分复杂事件概率，理清独立与互斥的区别。"},
            {"name": "贝叶斯公式先验到后验更新", "summary": "结合基础发病率与似然比计算观测证据后的真实条件概率。"},
            {"name": "二项分布与泊松近似条件", "summary": "掌握 n 次独立伯努利试验分布及大 n 小 p 时的泊松逼近。"},
            {"name": "正态分布标准化与3σ原则", "summary": "通过 Z=(X-μ)/σ 查标准正态分位数并理解分布对称特征。"},
            {"name": "期望方差线性性与协方差计算", "summary": "区分独立与不相关，掌握和的方差中交叉协方差项处理。"},
            {"name": "大数定律与中心极限定理", "summary": "理解样本均值依概率收敛与独立同分布和趋近正态的边界。"},
        ],
    ),
    (
        re.compile(r"物理|力学|电磁|牛顿|动能|动量|振动|波动|麦克斯韦", re.I),
        "物理",
        [
            {"name": "矢量正交分解与隔离体受力图", "summary": "选取合适坐标系分解重力弹力摩擦力，杜绝漏画或错画作用力。"},
            {"name": "牛顿第二定律瞬时加速度方程", "summary": "列写切向/法向分量方程并分析绳断或弹簧瞬时突变问题。"},
            {"name": "变力做功积分与动能定理", "summary": "用功-能关系绕开复杂过程量直接求解初末速度变化。"},
            {"name": "动量守恒与完全弹性碰撞", "summary": "核对系统合外力为零条件并联立动量与机械能守恒解碰后速度。"},
            {"name": "简谐振动回复力与微分方程", "summary": "由 F=-kx 写出角频率 ω 与相位表达式，分析能量周期转换。"},
            {"name": "机械波波函数与相干干涉条件", "summary": "根据波程差与相位差判断干涉加强点与减弱点位置。"},
        ],
    ),
)


def atomic_decomposition_for_topic(topic: str, subject: str = "") -> tuple[str, list[dict[str, str]]] | None:
    """针对常见宽泛课程/章节名提供确定的原子知识点分解链（离线/无模型兜底，杜绝空泛模板占位）。"""
    blob = f"{topic or ''} {subject or ''}".strip()
    if not blob:
        return None
    for pat, subj, steps in _ATOMIC_DOMAIN_CHAINS:
        if pat.search(blob):
            return subj, [dict(s) for s in steps]
    return None


def _norm_key(s: str | None) -> str:
    return re.sub(r"[\s\-_·：:（）()]+", "", str(s or "")).casefold()


def _bigrams(s: str) -> set[str]:
    if len(s) < 2:
        return {s} if s else set()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def _lexical_sim(a: str, b: str) -> float:
    na, nb = _norm_key(a), _norm_key(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if len(na) >= 3 and len(nb) >= 3 and (na in nb or nb in na):
        return round(min(len(na), len(nb)) / max(len(na), len(nb)), 3)
    ga, gb = _bigrams(na), _bigrams(nb)
    if not ga or not gb:
        return 0.0
    inter = len(ga & gb)
    return round(inter / (len(ga) + len(gb) - inter), 3)


def would_create_prereq_cycle(
    src_id: str,
    dst_id: str,
    *,
    extra_edges: list[tuple[str, str]] | None = None,
    removed_edges: set[tuple[str, str]] | None = None,
) -> bool:
    """复用 graph.would_create_prereq_cycle 单一真值执行 DAG 无环校验。"""
    return g.would_create_prereq_cycle(
        src_id,
        dst_id,
        extra_edges=extra_edges,
        removed_edges=removed_edges,
    )


def find_prereq_cycles() -> list[list[str]]:
    """检测当前有效 prereq 子图中的全部有向环（确定性 DFS）。"""
    adj: dict[str, list[str]] = defaultdict(list)
    nodes: set[str] = set()
    for lk in db.q("SELECT src, dst FROM concept_links WHERE type='prereq' AND valid_to IS NULL"):
        u, v = str(lk.get("src") or ""), str(lk.get("dst") or "")
        if u and v:
            adj[u].append(v)
            nodes.add(u)
            nodes.add(v)

    color: dict[str, int] = {}
    stack: list[str] = []
    cycles: list[list[str]] = []
    seen_sigs: set[tuple[str, ...]] = set()

    def _dfs(u: str) -> None:
        color[u] = 1
        stack.append(u)
        for v in sorted(adj.get(u, ())):
            st = color.get(v, 0)
            if st == 1:
                idx = stack.index(v)
                cyc = stack[idx:]
                m_idx = min(range(len(cyc)), key=lambda i: cyc[i])
                norm_cyc = tuple(cyc[m_idx:] + cyc[:m_idx])
                if norm_cyc not in seen_sigs:
                    seen_sigs.add(norm_cyc)
                    cycles.append(list(norm_cyc))
            elif st == 0:
                _dfs(v)
        stack.pop()
        color[u] = 2

    for nid in sorted(nodes):
        if color.get(nid, 0) == 0:
            _dfs(nid)
    return cycles


_SERIES_INDEX_RE = re.compile(
    r"(?:(?:ch|chapter|vol|part|lec|lecture|section|sec|unit|第)\.?\s*\d+|\b(?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\b|\d+)",
    re.I,
)


def _differs_only_in_series_index(name_a: str, name_b: str) -> bool:
    """区分同系列不同章节/分卷（如 ch1 vs ch8、Vol.1 vs Vol.2、卷一 vs 卷二），严禁误判为重复标签。"""
    toks_a = [m.group(0).casefold() for m in _SERIES_INDEX_RE.finditer(name_a or "")]
    toks_b = [m.group(0).casefold() for m in _SERIES_INDEX_RE.finditer(name_b or "")]
    if toks_a and toks_b and toks_a != toks_b:
        skel_a = _SERIES_INDEX_RE.sub("#", (name_a or "").casefold())
        skel_b = _SERIES_INDEX_RE.sub("#", (name_b or "").casefold())
        if _lexical_sim(skel_a, skel_b) >= 0.72:
            return True
    # 同步检查中文卷次/册次差异（上册/中册/下册、卷一/卷二）
    cn_a = re.findall(r"(?:[上中下]册|卷[一二三四五六七八九十]|第[一二三四五六七八九十]+[章节卷])", name_a or "")
    cn_b = re.findall(r"(?:[上中下]册|卷[一二三四五六七八九十]|第[一二三四五六七八九十]+[章节卷])", name_b or "")
    if cn_a and cn_b and cn_a != cn_b:
        return True
    return False


def find_duplicate_tag_candidates(limit: int = 10, *, concept_ids: set[str] | None = None) -> list[dict[str, Any]]:
    """基于归一化字符与 2-gram 相似度，识别同学科/未分类下的近义重复 Tag 候选对。"""
    concepts = [
        c for c in g.list_concepts()
        if c.get("kind") != "idea" and (concept_ids is None or c["id"] in concept_ids)
    ]
    pairs: list[dict[str, Any]] = []
    n = len(concepts)
    for i in range(n):
        a = concepts[i]
        sa = str(a.get("subject") or "").strip().casefold()
        for j in range(i + 1, n):
            b = concepts[j]
            sb = str(b.get("subject") or "").strip().casefold()
            if sa and sb and sa != sb:
                continue
            if _differs_only_in_series_index(a["name"], b["name"]):
                continue
            sim = _lexical_sim(a["name"], b["name"])
            if sim >= 0.68:
                # 保留掌握度更高 / 更早创建 / 关联笔记更多者作为 keep
                keep, drop = (a, b) if (float(a.get("mastery") or 0), -len(a["name"])) >= (float(b.get("mastery") or 0), -len(b["name"])) else (b, a)
                pairs.append({
                    "keep_id": keep["id"],
                    "keep_name": keep["name"],
                    "drop_id": drop["id"],
                    "drop_name": drop["name"],
                    "subject": keep.get("subject") or drop.get("subject") or "",
                    "similarity": sim,
                    "reason": f"名称高度重合（{int(round(sim * 100))}%），疑似同义分裂标签",
                })
    pairs.sort(key=lambda x: (-x["similarity"], x["keep_name"]))
    return pairs[: max(0, int(limit))]


def find_coarse_concept_candidates(
    limit: int = 12,
    *,
    concept_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """识别图谱中粒度过粗（整门课程/章节/模板级）的概念，供首页与整理器一键拆细为原子知识点链。"""
    concepts = [
        c for c in g.list_concepts()
        if c.get("kind") != "idea" and (concept_ids is None or c["id"] in concept_ids)
    ]
    out: list[dict[str, Any]] = []
    for c in concepts:
        if not is_coarse_concept(c):
            continue
        out.append({
            "id": c["id"],
            "name": c["name"],
            "subject": c.get("subject") or "",
            "status": c.get("status") or "new",
            "mastery": round(float(c.get("mastery") or 0.0), 3),
            "source_origin": c.get("source_origin") or "legacy",
            "reason": "粒度偏粗（整章/课程或泛化模板名），建议拆细为 15–25 分钟可验证的具体原子知识点链",
        })
    out.sort(key=lambda x: (0 if x["status"] in ("learning", "review") else 1, -x["mastery"], x["name"]))
    return out[: max(0, int(limit))]


def graph_health() -> dict[str, Any]:
    """零 LLM 知识网健康度体检：监测悬空路径、孤立率、prereq 环路、毛线球枢纽与重复 Tag 候选。"""
    concepts = g.list_concepts()
    links = g.list_links()
    live_notes = {
        str(r["path"])
        for r in db.q("SELECT path, frontmatter FROM notes")
        if r.get("path")
        and not store.is_isolated_path(str(r["path"]))
        and not (config.loads(r.get("frontmatter"), {}) or {}).get("archived")
    }
    bindings = db.q("SELECT concept_id, note_path FROM concept_notes")
    dangling: list[dict[str, str]] = []
    seen_dangling: set[tuple[str, str]] = set()
    for b in bindings:
        np_s = str(b.get("note_path") or "").strip()
        cid_s = str(b.get("concept_id") or "")
        if np_s and np_s not in live_notes and (cid_s, np_s) not in seen_dangling:
            seen_dangling.add((cid_s, np_s))
            dangling.append({"concept_id": cid_s, "note_path": np_s})
    for c in concepts:
        np_s = str(c.get("note_path") or "").strip()
        if np_s and np_s not in live_notes and (c["id"], np_s) not in seen_dangling:
            seen_dangling.add((c["id"], np_s))
            dangling.append({"concept_id": c["id"], "note_path": np_s})

    deg: dict[str, int] = defaultdict(int)
    for lk in links:
        deg[lk["src"]] += 1
        deg[lk["dst"]] += 1

    real_concepts = [c for c in concepts if c.get("kind") != "idea"]
    isolated = [c for c in real_concepts if deg.get(c["id"], 0) == 0]
    hub_warnings = [
        {"id": c["id"], "name": c["name"], "degree": deg[c["id"]]}
        for c in real_concepts
        if deg.get(c["id"], 0) > MAX_TOTAL_DEGREE
    ]
    cycles = find_prereq_cycles()
    dups = find_duplicate_tag_candidates(limit=10)
    coarse = find_coarse_concept_candidates(limit=12)
    kb_untouched = sum(
        1 for c in real_concepts
        if str(c.get("source_origin") or "") == "kb_catalog"
        and c.get("status") == "new"
        and float(c.get("mastery") or 0) <= 0
    )

    total_c = len(real_concepts)
    isolated_ratio = round(len(isolated) / total_c, 3) if total_c else 0.0
    penalty = (
        min(30, len(dangling) * 10)
        + min(30, len(cycles) * 15)
        + min(15, len(hub_warnings) * 5)
        + min(15, len(dups) * 3)
        + min(12, len(coarse) * 3)
        + (10 if total_c >= 6 and isolated_ratio > 0.6 else 0)
    )
    score = max(0, 100 - penalty)
    return {
        "score": score,
        "total_concepts": total_c,
        "total_links": len(links),
        "total_note_bindings": len(bindings),
        "dangling_note_paths": dangling,
        "dangling_count": len(dangling),
        "isolated_count": len(isolated),
        "isolated_ratio": isolated_ratio,
        "prereq_cycles": cycles,
        "prereq_cycle_count": len(cycles),
        "hub_warnings": hub_warnings,
        "duplicate_candidates": dups,
        "coarse_concepts": coarse,
        "coarse_count": len(coarse),
        "kb_catalog_untouched": kb_untouched,
    }


def _degree_maps() -> tuple[dict[str, int], dict[str, int]]:
    total_deg: dict[str, int] = defaultdict(int)
    prereq_in: dict[str, int] = defaultdict(int)
    for lk in g.list_links():
        total_deg[lk["src"]] += 1
        total_deg[lk["dst"]] += 1
        if lk.get("type") == "prereq":
            prereq_in[lk["dst"]] += 1
    return total_deg, prereq_in


def validate_graph_ops(raw_ops: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """确定性图谱操作硬护栏：拦截环路 prereq、自环、超度数枢纽、元标签及非法引用。"""
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    total_deg, prereq_in = _degree_maps()
    added_prereq: list[tuple[str, str]] = []
    removed_prereq: set[tuple[str, str]] = set()
    dropped_ids: set[str] = set()

    for op in raw_ops or []:
        if not isinstance(op, dict):
            continue
        kind = str(op.get("op") or "").strip().lower()
        reason = str(op.get("reason") or "").strip()[:200]

        if kind == "merge_tags":
            keep_id = str(op.get("keep_id") or "").strip()
            drop_id = str(op.get("drop_id") or "").strip()
            if not keep_id or not drop_id or keep_id == drop_id or keep_id in dropped_ids or drop_id in dropped_ids:
                rejected.append({**op, "reject_code": "invalid_merge_endpoints"})
                continue
            kc, dc = g.get_concept(keep_id), g.get_concept(drop_id)
            if not kc or not dc:
                rejected.append({**op, "reject_code": "concept_not_found"})
                continue
            if kc.get("name", "").endswith("知识库") or dc.get("name", "").endswith("知识库"):
                rejected.append({**op, "reject_code": "container_node_forbidden"})
                continue
            dropped_ids.add(drop_id)
            accepted.append({
                "op": "merge_tags",
                "keep_id": keep_id,
                "keep_name": kc["name"],
                "drop_id": drop_id,
                "drop_name": dc["name"],
                "reason": reason or f"合并同义标签「{dc['name']}」至「{kc['name']}」",
            })

        elif kind == "add_link":
            src_id = str(op.get("src_id") or op.get("src") or "").strip()
            dst_id = str(op.get("dst_id") or op.get("dst") or "").strip()
            ltype = str(op.get("type") or "").strip()
            if not src_id or not dst_id or src_id == dst_id or src_id in dropped_ids or dst_id in dropped_ids:
                rejected.append({**op, "reject_code": "invalid_link_endpoints"})
                continue
            if ltype not in g.LINK_TYPES:
                rejected.append({**op, "reject_code": "invalid_link_type"})
                continue
            sc, dc = g.get_concept(src_id), g.get_concept(dst_id)
            if not sc or not dc:
                rejected.append({**op, "reject_code": "concept_not_found"})
                continue
            if auto_link.is_meta_tag(sc["name"]) or auto_link.is_meta_tag(dc["name"]):
                rejected.append({**op, "reject_code": "meta_tag_forbidden"})
                continue
            if total_deg[src_id] >= MAX_TOTAL_DEGREE or total_deg[dst_id] >= MAX_TOTAL_DEGREE:
                rejected.append({**op, "reject_code": "hub_degree_limit"})
                continue
            if ltype == "prereq":
                if prereq_in[dst_id] >= MAX_PREREQ_IN_DEGREE:
                    rejected.append({**op, "reject_code": "prereq_in_degree_limit"})
                    continue
                if would_create_prereq_cycle(src_id, dst_id, extra_edges=added_prereq, removed_edges=removed_prereq):
                    rejected.append({**op, "reject_code": "prereq_cycle_blocked"})
                    continue
                added_prereq.append((src_id, dst_id))
                prereq_in[dst_id] += 1
            total_deg[src_id] += 1
            total_deg[dst_id] += 1
            accepted.append({
                "op": "add_link",
                "src_id": src_id,
                "src_name": sc["name"],
                "dst_id": dst_id,
                "dst_name": dc["name"],
                "type": ltype,
                "reason": reason or f"{sc['name']} → {g.LINK_LABELS.get(ltype, ltype)} → {dc['name']}",
            })

        elif kind == "invalidate_link":
            lid = str(op.get("link_id") or op.get("id") or "").strip()
            lk = g.get_link(lid)
            if not lk or lk.get("valid_to") is not None:
                rejected.append({**op, "reject_code": "link_not_found"})
                continue
            if lk.get("type") == "prereq":
                removed_prereq.add((lk["src"], lk["dst"]))
            accepted.append({
                "op": "invalidate_link",
                "link_id": lid,
                "reason": reason or "修剪过时或方向错误关联",
            })

        elif kind == "retype_link":
            lid = str(op.get("link_id") or op.get("id") or "").strip()
            new_type = str(op.get("new_type") or op.get("type") or "").strip()
            lk = g.get_link(lid)
            if not lk or lk.get("valid_to") is not None or new_type not in g.LINK_TYPES:
                rejected.append({**op, "reject_code": "invalid_retype_link"})
                continue
            if new_type == "prereq" and lk.get("type") != "prereq":
                if would_create_prereq_cycle(lk["src"], lk["dst"], extra_edges=added_prereq, removed_edges=removed_prereq):
                    rejected.append({**op, "reject_code": "prereq_cycle_blocked"})
                    continue
                added_prereq.append((lk["src"], lk["dst"]))
            accepted.append({
                "op": "retype_link",
                "link_id": lid,
                "old_type": lk["type"],
                "new_type": new_type,
                "reason": reason or f"调整边类型为 {g.LINK_LABELS.get(new_type, new_type)}",
            })
        else:
            rejected.append({**op, "reject_code": "unknown_op"})

    return accepted, rejected


def _rewrite_note_tag_on_merge(note_path: str, old_tag_name: str, new_tag_name: str) -> bool:
    """合并两个 Tag 概念时，同步把关联 Markdown 笔记 frontmatter.tags 中的旧 Tag 替换为新 Tag。"""
    if not note_path or store.is_isolated_path(note_path):
        return False
    try:
        note = store.read_note(note_path)
    except Exception as exc:  # noqa: BLE001
        log.debug("Skip tag rewrite on unreadable note %s: %s", note_path, exc)
        return False
    if not note:
        return False
    fm = dict(note.get("frontmatter") or {})
    raw_tags = fm.get("tags")
    if isinstance(raw_tags, str):
        tags_list = [x.strip().lstrip("#") for x in re.split(r"[,\s]+", raw_tags) if x.strip()]
    elif isinstance(raw_tags, list):
        tags_list = [str(x).strip().lstrip("#") for x in raw_tags if str(x).strip()]
    else:
        tags_list = list(note.get("tags") or [])

    old_low = old_tag_name.strip().casefold()
    changed = False
    new_list: list[str] = []
    seen_low: set[str] = set()
    for tg in tags_list:
        segs = [s for s in tg.split("/") if s]
        leaf = segs[-1] if segs else tg
        if leaf.casefold() == old_low or tg.casefold() == old_low:
            replaced = ("/".join(segs[:-1] + [new_tag_name])) if len(segs) > 1 else new_tag_name
            changed = True
        else:
            replaced = tg
        rk = replaced.casefold()
        if rk not in seen_low:
            seen_low.add(rk)
            new_list.append(replaced)

    if not changed:
        return False
    store.update_frontmatter(note_path, {"tags": new_list})
    return True


def apply_graph_patch_ops(raw_ops: list[dict[str, Any]]) -> dict[str, Any]:
    """经过确定性护栏二次验证后，原子应用用户已批准的图谱整理操作。"""
    accepted, rejected = validate_graph_ops(raw_ops)
    applied: list[dict[str, Any]] = []
    notes_rewritten = 0

    for op in accepted:
        kind = op["op"]
        if kind == "merge_tags":
            bound_notes = g.get_concept_notes(op["drop_id"])
            merged = g.merge_concepts(op["keep_id"], op["drop_id"])
            for bn in bound_notes:
                if _rewrite_note_tag_on_merge(bn["path"], op["drop_name"], op["keep_name"]):
                    notes_rewritten += 1
            applied.append({**op, "result_id": merged["id"]})
        elif kind == "add_link":
            lk = g.add_link(
                op["src_id"],
                op["dst_id"],
                op["type"],
                reason=op["reason"],
                confirmed=True,
                origin="ai_curated",
                confidence=0.88,
            )
            applied.append({**op, "result_id": lk["id"]})
        elif kind == "invalidate_link":
            lk = g.invalidate_link(op["link_id"])
            applied.append({**op, "result_id": lk["id"]})
        elif kind == "retype_link":
            old_lk = g.get_link(op["link_id"])
            if old_lk:
                g.invalidate_link(op["link_id"])
                new_lk = g.add_link(
                    old_lk["src"],
                    old_lk["dst"],
                    op["new_type"],
                    reason=op["reason"] or old_lk.get("reason") or "",
                    confirmed=True,
                    origin="ai_curated",
                    confidence=max(0.8, float(old_lk.get("confidence") or 0.8)),
                )
                applied.append({**op, "result_id": new_lk["id"]})

    return {
        "ok": True,
        "applied_count": len(applied),
        "rejected_count": len(rejected),
        "notes_rewritten": notes_rewritten,
        "applied": applied,
        "rejected": rejected,
    }


async def suggest_tags_and_links_for_note(note_path: str) -> dict[str, Any]:
    """写时 O(1) 常量窗口局部对齐：只召回 Top-15 相关已有 Tag + PPR(k=12) 子图 + L2/L3 摘要，
    推荐复用的已有 Tag、可新造的知识点 Tag 以及 1–3 条有向关系边。"""
    if not note_path or store.is_isolated_path(note_path):
        raise DomainValueError("ERR_VAULT_NOTE_NOT_FOUND", status_code=404, params={"path": note_path})
    note = store.read_note(note_path)
    if not note:
        raise DomainValueError("ERR_VAULT_NOTE_NOT_FOUND", status_code=404, params={"path": note_path})

    title = str(note.get("title") or "").strip()
    body = str(note.get("body") or note.get("content") or "")
    current_tags = [str(t).strip().lstrip("#") for t in (note.get("tags") or []) if str(t).strip()]
    fm = note.get("frontmatter") or {}
    note_subj = str(fm.get("subject") or "").strip()

    # 1) O(1) 常量局部召回：从全局 Tag 词表里筛出 Top-15 相关候选
    registry = g.list_tag_registry()
    haystack = f"{title}\n{body[:1800]}".casefold()
    scored_tags: list[tuple[float, dict[str, Any]]] = []
    for t in registry:
        nm_low = t["name"].casefold()
        sc = 0.0
        if nm_low and nm_low in haystack:
            sc += 2.0
        sc += _lexical_sim(title, t["name"]) * 1.5
        if note_subj and t.get("subject") and note_subj.casefold() == str(t["subject"]).casefold():
            sc += 0.4
        if sc > 0.15:
            scored_tags.append((sc, t))
    scored_tags.sort(key=lambda x: (-x[0], -x[1]["note_count"], x[1]["name"]))
    local_tags = [t for _, t in scored_tags[:15]]
    if len(local_tags) < 10:
        seen_ids = {t["id"] for t in local_tags}
        for t in registry:
            if t["id"] not in seen_ids:
                local_tags.append(t)
                seen_ids.add(t["id"])
            if len(local_tags) >= 15:
                break

    seed_ids = [t["id"] for t in local_tags[:3]]
    compact_sub = g.serialize_compact(g.subgraph(seed_ids, k=12)) if seed_ids else ""
    l3_l2 = [s for s in pyramid.get_summaries() if s.get("level") in (2, 3)][:6]
    pyr_txt = "\n".join(f"- [L{s['level']}] {s['title']}: {s['text']}" for s in l3_l2)

    # 2) 尝试调用模型在常量窗口内做结构化判断，离线/不可用时自动走确定性词表兜底
    matched_tags: list[str] = []
    new_tags: list[str] = []
    suggested_links: list[dict[str, Any]] = []
    tag_name_to_id = {t["name"].casefold(): t["id"] for t in registry}
    tag_key_to_canonical = {t["name"].casefold(): t["name"] for t in registry}
    known_subjects: set[str] = {"综合", "通用", "未分类"}
    for t in registry:
        subj_v = str(t.get("subject") or "").strip()
        if subj_v:
            known_subjects.add(subj_v.casefold())
    if note_subj:
        known_subjects.add(note_subj.casefold())

    def _clean_recommended_tag(raw_tag: Any) -> str:
        s = str(raw_tag or "").strip().lstrip("#").strip()
        if not s:
            return ""
        # 剥离模型照抄词表的尾部 [学科:xxx] 元标记
        while True:
            nxt = re.sub(r"\s*\[(?:学科|subject)\s*[:：][^\]]*\]\s*$", "", s, flags=re.I).strip()
            if nxt == s:
                break
            s = nxt
        # 剥离冗余尾部 (学科) / （学科） / (综合)，仅在括号内为已知学科/泛化类目或剥离后精准命中已有标签时移除
        while True:
            m_par = re.search(r"\s*[（(]\s*([^）)]+?)\s*[）)]\s*$", s)
            if not m_par:
                break
            inner = m_par.group(1).strip()
            cand_base = s[: m_par.start()].strip()
            if not cand_base:
                break
            inner_low = inner.casefold()
            if inner_low in known_subjects or cand_base.casefold() in tag_name_to_id:
                s = cand_base
                continue
            break
        s = s.strip().strip("/")
        if not s:
            return ""
        return tag_key_to_canonical.get(s.casefold(), s)

    try:
        from ..providers.registry import llm_for
        vocab_lines = ", ".join(f"#{t['name']} [学科:{t['subject'] or '综合'}]" for t in local_tags) or "暂无已有标签"
        prompt = (
            f"笔记标题：{title}\n已有标签：{', '.join(current_tags) or '无'}\n"
            f"笔记正文节选：\n{body[:1200]}\n\n"
            f"已有局部知识 Tag 词表（优先复用，防同义分裂；方括号内仅为所属学科提示，输出标签名时严禁附带方括号或括号学科后缀）：{vocab_lines}\n"
            + (f"局部知识网子图：\n{compact_sub}\n" if compact_sub else "")
            + (f"学科概览：\n{pyr_txt}\n" if pyr_txt else "")
            + "\n请判断这篇笔记对应哪些核心知识点 Tag（优先复用已有 Tag；若是全新知识点可造 1-2 个清晰 Tag，可使用 `#学科/知识点` 层级格式；不要输出纯状态词如 待复习/测试/草稿），"
            "并给出最多 3 条与已有 Tag 之间的有向逻辑关系（type ∈ {prereq, extend, contrast, cross, apply}）。\n"
            '严格输出 JSON：{"matched_tags": ["已有标签名"], "new_tags": ["新造标签名"], '
            '"suggested_links": [{"from": "概念A", "to": "概念B", "type": "prereq", "reason": "简短理由"}]}'
        )
        parsed = await llm_for("summarize").json(prompt, purpose="extract", default=None, max_tokens=420)
        if isinstance(parsed, dict):
            seen_matched_low: set[str] = set()
            for tg in parsed.get("matched_tags") or []:
                s = _clean_recommended_tag(tg)
                if s and not auto_link.is_meta_tag(s) and s.casefold() not in seen_matched_low:
                    matched_tags.append(s)
                    seen_matched_low.add(s.casefold())
            seen_new_low: set[str] = set()
            for tg in parsed.get("new_tags") or []:
                s = _clean_recommended_tag(tg)
                if not s or auto_link.is_meta_tag(s):
                    continue
                low_s = s.casefold()
                if low_s in tag_name_to_id:
                    if low_s not in seen_matched_low:
                        matched_tags.append(s)
                        seen_matched_low.add(low_s)
                    continue
                if low_s not in seen_matched_low and low_s not in seen_new_low:
                    new_tags.append(s)
                    seen_new_low.add(low_s)
            for lk in (parsed.get("suggested_links") or [])[:3]:
                if isinstance(lk, dict) and lk.get("from") and lk.get("to") and lk.get("type") in g.LINK_TYPES:
                    suggested_links.append({
                        "from": _clean_recommended_tag(lk["from"]) or str(lk["from"]).strip(),
                        "to": _clean_recommended_tag(lk["to"]) or str(lk["to"]).strip(),
                        "type": str(lk["type"]).strip(),
                        "reason": str(lk.get("reason") or "").strip()[:120],
                    })
    except Exception as exc:  # noqa: BLE001
        log.debug("suggest_tags_and_links_for_note falling back to lexical matcher: %s", exc)

    # 3) 确定性兜底：若模型未命中，利用词表匹配与标题提取给出干净候选
    if not matched_tags and not new_tags:
        for sc, t in scored_tags[:3]:
            if sc >= 0.72:
                matched_tags.append(t["name"])
        if title and not auto_link.is_meta_tag(title) and title.casefold() not in {x.casefold() for x in matched_tags}:
            cand = f"{note_subj}/{title}" if note_subj else title
            new_tags.append(cand)

    return {
        "note_path": note["path"],
        "title": title,
        "current_tags": current_tags,
        "matched_tags": list(dict.fromkeys(matched_tags))[:6],
        "new_tags": list(dict.fromkeys(new_tags))[:4],
        "suggested_links": suggested_links,
        "window_size": len(local_tags),
    }


async def curate_dirty_communities(
    *,
    subject: str | None = None,
    stage_to_drafts: bool = True,
) -> dict[str, Any]:
    """按脏社区分治整理知识网（每次仅处理有变更的小社区，常量窗口，提案经护栏后入草稿箱）。"""
    all_concepts = {c["id"]: c for c in g.list_concepts() if c.get("kind") != "idea"}
    if not all_concepts:
        return {"ok": True, "communities_scanned": 0, "ops": [], "rejected_ops": [], "draft": None}

    comms = g.communities()
    subj_filter = str(subject or "").strip().casefold()
    target_windows: list[tuple[str, list[dict[str, Any]]]] = []
    for comm_id, members in comms.items():
        m_objs = [all_concepts[m] for m in members if m in all_concepts]
        if subj_filter:
            m_objs = [c for c in m_objs if str(c.get("subject") or "").strip().casefold() == subj_filter]
        if len(m_objs) < 2:
            continue
        # 严格限制单社区上下文上限，按最近更新时间取前 MAX_COMMUNITY_WINDOW 个
        m_objs.sort(key=lambda c: str(c.get("updated") or c.get("created") or ""), reverse=True)
        target_windows.append((comm_id, m_objs[:MAX_COMMUNITY_WINDOW]))

    # 若尚无连通社区（全是孤立节点），按学科分桶取最近更新的前 20 个节点作为整理窗口
    if not target_windows:
        by_subj: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for c in all_concepts.values():
            sb = str(c.get("subject") or "未分类")
            if subj_filter and sb.casefold() != subj_filter:
                continue
            by_subj[sb].append(c)
        for sb, arr in sorted(by_subj.items(), key=lambda kv: -len(kv[1])):
            if len(arr) >= 2:
                arr.sort(key=lambda c: str(c.get("updated") or c.get("created") or ""), reverse=True)
                target_windows.append((f"subj_{sb}", arr[:MAX_COMMUNITY_WINDOW]))

    # 优先处理最近有活跃更新的脏社区（每次最多 MAX_COMMUNITIES_PER_RUN 个）
    target_windows.sort(
        key=lambda item: max((str(c.get("updated") or "") for c in item[1]), default=""),
        reverse=True,
    )
    selected_windows = target_windows[:MAX_COMMUNITIES_PER_RUN]
    raw_ops: list[dict[str, Any]] = []

    for comm_id, window_nodes in selected_windows:
        w_ids = {c["id"] for c in window_nodes}
        # 1) 确定性近义重复检测
        for dup in find_duplicate_tag_candidates(limit=4, concept_ids=w_ids):
            raw_ops.append({
                "op": "merge_tags",
                "keep_id": dup["keep_id"],
                "drop_id": dup["drop_id"],
                "reason": dup["reason"],
            })

        # 2) 在该社区常量窗口内调用 AI 发现缺失的 prereq/extend/contrast 边或修正错边
        w_links = [lk for lk in g.list_links() if lk["src"] in w_ids and lk["dst"] in w_ids]
        nodes_txt = "\n".join(
            f"- id={c['id']} | name={c['name']} | subject={c.get('subject') or '通用'} | mastery={float(c.get('mastery') or 0):.2f} | summary={(c.get('summary') or '')[:60]}"
            for c in window_nodes
        )
        links_txt = "\n".join(
            f"- lid={lk['id']} | {lk['src']} -[{lk['type']}]-> {lk['dst']} ({lk.get('reason') or ''})"
            for lk in w_links[:30]
        ) or "暂无连边"
        try:
            from ..providers.registry import llm_for
            prompt = (
                f"你是知识图谱治理助手，只负责整理下面这一个局部社区（共 {len(window_nodes)} 个概念）：\n"
                f"概念列表：\n{nodes_txt}\n\n当前连边：\n{links_txt}\n\n"
                "请找出最有价值的 0–4 项结构整理建议（绝不要制造 prereq 环路、不要把泛词连成全连接枢纽）：\n"
                "- 补齐关键缺失关系：{\"op\": \"add_link\", \"src_id\": \"...\", \"dst_id\": \"...\", \"type\": \"prereq|extend|contrast|cross|apply\", \"reason\": \"...\"}\n"
                "- 合并同义分裂标签：{\"op\": \"merge_tags\", \"keep_id\": \"...\", \"drop_id\": \"...\", \"reason\": \"...\"}\n"
                "- 修正错误边类型：{\"op\": \"retype_link\", \"link_id\": \"...\", \"new_type\": \"...\", \"reason\": \"...\"}\n"
                '严格输出 JSON：{"ops": [...]}'
            )
            parsed = await llm_for("summarize").json(prompt, purpose="extract", default=None, max_tokens=500)
            if isinstance(parsed, dict) and isinstance(parsed.get("ops"), list):
                raw_ops.extend([x for x in parsed["ops"][:6] if isinstance(x, dict)])
        except Exception as exc:  # noqa: BLE001
            log.debug("curate_dirty_communities LLM skipped for %s: %s", comm_id, exc)

    accepted_ops, rejected_ops = validate_graph_ops(raw_ops)
    staged_draft = None
    if stage_to_drafts and accepted_ops:
        from ..learn import drafts as draft_store
        title_scope = f"「{subject}」" if subject else f"{len(selected_windows)} 个活跃社区"
        staged_draft = draft_store.create_draft(
            kind="graph_patch",
            title=f"知识网整理提案：{title_scope}（{len(accepted_ops)} 项）",
            payload={
                "ops": accepted_ops,
                "rejected_count": len(rejected_ops),
                "subject": subject or "",
                "communities_scanned": len(selected_windows),
            },
            source_type="graph_curator",
            source_ref=subject or "dirty_communities",
        )

    return {
        "ok": True,
        "communities_scanned": len(selected_windows),
        "ops": accepted_ops,
        "rejected_ops": rejected_ops,
        "draft": staged_draft,
    }


__all__ = [
    "MAX_PREREQ_IN_DEGREE",
    "MAX_TOTAL_DEGREE",
    "is_coarse_concept_name",
    "is_coarse_concept",
    "atomic_decomposition_for_topic",
    "find_coarse_concept_candidates",
    "would_create_prereq_cycle",
    "find_prereq_cycles",
    "find_duplicate_tag_candidates",
    "graph_health",
    "validate_graph_ops",
    "apply_graph_patch_ops",
    "suggest_tags_and_links_for_note",
    "curate_dirty_communities",
]
