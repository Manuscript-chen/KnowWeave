"""精选基础知识库目录（数字电路与嵌入式 / 数据结构与算法 / 高等与工程数学 / C·C++·Python·SQL 实战）。

支持一键安装至本地 SQLite + BM25 FTS5 + 向量索引，并自动联动生成知识脉络概念树。
"""
from __future__ import annotations

import logging
from typing import Any

from ..errors import DomainValueError
from . import kb

log = logging.getLogger("kw.rag.catalog")

FOUNDATION_KBS: list[dict[str, Any]] = [
    {
        "catalog_id": "kb_embedded",
        "name": "数字电路与嵌入式开发知识库",
        "category": "电子与嵌入式",
        "description": "涵盖布尔代数与卡诺图化简、触发器与建立保持时间约束、同步状态机设计，以及 STM32 GPIO/EXTI/NVIC/I2C/SPI 寄存器与外设协同机制。",
        "docs": [
            {
                "title": "组合逻辑、卡诺图与竞争冒险",
                "source": "catalog:embedded/combinational_logic.md",
                "text": """# 组合逻辑、卡诺图与竞争冒险

组合逻辑电路在任意时刻的输出仅取决于当时的输入信号组合，不含记忆存储单元。

## 卡诺图格雷码化简法则

卡诺图利用格雷码排列（几何相邻以及上下、左右边界折叠相邻的方格仅有一个变量取值不同），将最小项合并消去互补变量：

1. 画圈方格数必须为 $2^k$（如 $1, 2, 4, 8, 16$），圈越大消去的变量越多（圈住 $2^k$ 格可消去 $k$ 个变量）。
2. 遵循「圈大、圈少、覆盖全部 1 格」原则；同一个 `1` 可以被多个圈重复包含以扩大圈面积。
3. 无关项（Don't Care，记作 $\\times$ 或 $d$）在有利于扩大包围圈时当作 `1` 使用，否则当作 `0` 忽略。

## 德摩根定律与常用恒等式

布尔代数化简中最常使用的核心定律：

$$\\overline{A \\cdot B} = \\overline{A} + \\overline{B}, \\qquad \\overline{A + B} = \\overline{A} \\cdot \\overline{B}$$

冗余律（消除静态险象常用）：

$$AB + \\overline{A}C + BC = AB + \\overline{A}C$$

## 竞争与冒险消除

当信号经不同路径传输存在门延迟差时，组合逻辑输出端可能产生瞬态尖峰毛刺（冒险）：

- **代数判别法**：若表达式在其余变量固定时可化为 $Y = A + \\overline{A}$（0 型冒险）或 $Y = A \\cdot \\overline{A}$（1 型冒险），则可能产生毛刺。
- **工程消除手段**：在卡诺图两相切圈之间增加冗余卡诺圈（消除单变量跳变毛刺）、在输出端并联小滤波电容，或引入同步选通时钟采样。
""",
            },
            {
                "title": "触发器、时序约束与同步状态机",
                "source": "catalog:embedded/sequential_fsm.md",
                "text": """# 触发器、时序约束与同步状态机

时序逻辑电路由组合逻辑与存储单元（触发器）共同构成，电路次态同时取决于当前输入与现态。

## 触发器特性方程

设现态为 $Q^n$，时钟有效沿触发后的次态为 $Q^{n+1}$：

- **D 触发器**：$Q^{n+1} = D$（工程与 FPGA/ASIC 寄存器设计中最核心的基础单元）。
- **JK 触发器**：$Q^{n+1} = J\\overline{Q^n} + \\overline{K}Q^n$（当 $J=K=1$ 时每个时钟周期翻转一次）。
- **T 触发器**：$Q^{n+1} = T \\oplus Q^n$（当 $T=1$ 时构成分频/计数翻转，$T=0$ 保持）。

## 建立时间与保持时间约束

为防止触发器采样进入不确定的**亚稳态（Metastability）**，数据信号在有效时钟沿前后必须满足严格物理时序窗口：

- **建立时间约束（决定最高工作时钟频率 $f_{\\max}$）**：

$$T_{\\text{clk}} \\ge T_{\\text{co(max)}} + T_{\\text{logic(max)}} + T_{\\text{su}} - T_{\\text{skew}}$$

其中 $T_{\\text{co}}$ 为前级触发器时钟到输出延迟，$T_{\\text{logic}}$ 为级间组合逻辑传播延迟，$T_{\\text{su}}$ 为后级建立时间，$T_{\\text{skew}}$ 为时钟偏斜。最高频率 $f_{\\max} = 1 / T_{\\text{clk(min)}}$。

- **保持时间约束（与时钟周期无关，违例不能靠降频解决）**：

$$T_{\\text{co(min)}} + T_{\\text{logic(min)}} \\ge T_h + T_{\\text{skew}}$$

## 同步有限状态机（Moore 与 Mealy）

- **Moore 型状态机**：输出仅由当前状态寄存器决定，输出在时钟沿同步更新，不易将输入毛刺直接传到输出。
- **Mealy 型状态机**：输出由当前状态与当前输入共同决定，响应比 Moore 快一个周期，但需注意异步输入同步化。
- **自启动检查**：当编码存在冗余未使用状态（如 5 个有效态占用 3 bit 共 8 个编码）时，必须验证受干扰落入无效态后能否在有限拍时钟内自动回到有效状态循环。
""",
            },
            {
                "title": "STM32 核心外设机制（GPIO·EXTI·NVIC·I2C·SPI）",
                "source": "catalog:embedded/stm32_peripherals.md",
                "text": """# STM32 核心外设机制（GPIO·EXTI·NVIC·I2C·SPI）

嵌入式微控制器底层交互由通用端口、外部事件中断、内核嵌套向量中断控制器与同步串行总线协同完成。

## GPIO 八种模式与 BSRR 原子操作

- **输入模式**：浮空输入、内部上拉输入、内部下拉输入、模拟输入（关闭施密特触发器，供 ADC 采样低功耗无干扰使用）。
- **输出模式**：推挽输出（高低电平均具备强驱动能力）、开漏输出（高电平呈高阻态，需外接上拉电阻实现电平转换或「线与」总线）、复用推挽与复用开漏。
- **原子置位复位**：直接向 `GPIOx_BSRR` 写 `1` 可在单条总线写周期内独立置位或清零引脚，避免对 `ODR` 进行「读-改-写」时被高优先级中断打断造成数据覆盖。

```c
// 利用 BSRR 原子操作安全控制引脚电平（避免 ODR 读改写竞态）
static inline void led_set_high(GPIO_TypeDef *port, uint16_t pin_mask) {
    port->BSRR = (uint32_t)pin_mask;
}

static inline void led_set_low(GPIO_TypeDef *port, uint16_t pin_mask) {
    port->BSRR = (uint32_t)pin_mask << 16U;
}
```

## EXTI 外部中断与 NVIC 优先级分组

1. **EXTI 信号通路**：GPIO 引脚经 `SYSCFG/AFIO` 多路选择接入 `EXTI0~15`，通过上升沿/下降沿触发器（`RTSR`/`FTSR`）与中断屏蔽寄存器（`IMR`）置位挂起标志寄存器 `EXTI_PR`。在 ISR 结尾必须及时清除 `EXTI_PR` 对应挂起位，否则退出中断后会立刻重复重入。
2. **NVIC 抢占与响应优先级**：Cortex-M 通过优先级分组划分**抢占优先级**与**响应（子）优先级**，寄存器数值越小优先级越高。仅高抢占优先级可以打断正在执行的低抢占优先级中断形成嵌套；抢占优先级相同时，响应优先级仅决定同时挂起时的排队先后，不发生嵌套。

## I2C 开漏仲裁与 SPI 四种时钟模式

- **I2C 双线总线**：`SDA` 与 `SCL` 均采用开漏输出配合上拉电阻（典型 $4.7\\,\\text{k}\\Omega$）。`SCL` 高电平期间 `SDA` 必须稳定；`SCL` 高电平时 `SDA` 下降沿为起始信号（Start），上升沿为停止信号（Stop），每传输 8 bit 后在第 9 个时钟由接收方拉低 `SDA` 发送 `ACK`。
- **SPI 全双工移位交换**：依靠收发移位寄存器在 `SCK` 驱动下同步交换比特。由时钟极性 `CPOL`（空闲电平 0/1）与时钟相位 `CPHA`（第 1 边沿或第 2 边沿采样）组合出 Mode 0 ~ Mode 3 四种模式，主从设备必须严格一致。
""",
            },
        ],
    },
    {
        "catalog_id": "kb_ds_algo",
        "name": "数据结构与核心算法知识库",
        "category": "计算机与算法",
        "description": "涵盖二叉树与堆结构性质、图论邻接表 BFS/DFS/拓扑排序与 Dijkstra 最短路、二分查找循环不变量及排序哈希复杂度分析。",
        "docs": [
            {
                "title": "树、二叉树遍历与堆结构性质",
                "source": "catalog:ds_algo/trees_and_heaps.md",
                "text": """# 树、二叉树遍历与堆结构性质

树形结构通过分层父子指针表达一对多层次关系，是索引（B+ 树）、优先队列（二叉堆）与语法解析树的核心基础。

## 二叉树关键计数性质

1. 在任意非空二叉树中，度为 $0$ 的叶子节点数 $n_0$ 与度为 $2$ 的分支节点数 $n_2$ 恒满足：

$$n_0 = n_2 + 1$$

2. 高度为 $h$（根节点为第 1 层）的二叉树最多有 $2^h - 1$ 个节点；具有 $n$ 个节点的完全二叉树高度为 $\\lfloor \\log_2 n \\rfloor + 1$。

## 前中后序与层序遍历

给定**中序遍历**加**前序遍历**（或中序加后序遍历）可唯一还原一棵二叉树；仅凭前序和后序无法唯一确定含单分支节点的二叉树。

```python
from collections import deque

def level_order_traversal(root):
    if root is None:
        return []

    levels = []
    q = deque([root])

    while q:
        level_size = len(q)
        cur = []
        for _ in range(level_size):
            node = q.popleft()
            cur.append(node.val)
            if node.left:
                q.append(node.left)
            if node.right:
                q.append(node.right)
        levels.append(cur)

    return levels
```

## 二叉堆与自底向上建堆

二叉堆是一棵满足堆序性（小根堆中父节点 $\\le$ 子节点）的完全二叉树，使用连续数组存储（下标从 $0$ 开始时，节点 $i$ 的左右孩子为 $2i+1, 2i+2$，父节点为 $\\lfloor (i-1)/2 \\rfloor$）。

- 单次插入（上浮 `sift_up`）与弹出堆顶（下沉 `sift_down`）时间复杂度均为 $O(\\log n)$。
- 从最后一个非叶节点 $\\lfloor n/2 \\rfloor - 1$ 向前依次执行 `sift_down` 的原地建堆（Floyd 建堆算法）线性时间复杂度为 $O(n)$。
""",
            },
            {
                "title": "图论邻接表、BFS·DFS 与最短路算法",
                "source": "catalog:ds_algo/graph_algorithms.md",
                "text": """# 图论邻接表、BFS·DFS 与最短路算法

稀疏图（边数 $E \\ll V^2$）优先采用邻接表存储，空间复杂度为 $O(V + E)$；稠密图可采用邻接矩阵 $O(V^2)$。

## BFS 最短步数与拓扑排序

- **无权图最短路**：广度优先搜索（BFS）按距离源点的层数逐层扩展，首次入队即确定无权最短边数，时间复杂度 $O(V + E)$。
- **Kahn 拓扑排序**：在有向无环图（DAG）中持续将入度为 $0$ 的节点入队并削减后继入度；若最终出队节点数小于 $V$，说明图中存在有向环。

## Dijkstra 非负权单源最短路

当图中所有边权 $w(u, v) \\ge 0$ 时，使用二叉堆（优先队列）维护当前距离源点最近的未确定顶点执行松弛操作：

$$\\text{dist}[v] = \\min\\big(\\text{dist}[v],\\; \\text{dist}[u] + w(u, v)\\big)$$

```cpp
#include <vector>
#include <queue>
#include <limits>

using Edge = std::pair<int, long long>; // {to, weight}

std::vector<long long> dijkstra(int n, int src, const std::vector<std::vector<Edge>>& adj) {
    const long long INF = std::numeric_limits<long long>::max() / 4;
    std::vector<long long> dist(n, INF);
    using State = std::pair<long long, int>;
    std::priority_queue<State, std::vector<State>, std::greater<State>> pq;

    dist[src] = 0;
    pq.push({0, src});

    while (!pq.empty()) {
        auto [d, u] = pq.top();
        pq.pop();
        if (d > dist[u]) continue;

        for (auto [v, w] : adj[u]) {
            if (dist[u] + w < dist[v]) {
                dist[v] = dist[u] + w;
                pq.push({dist[v], v});
            }
        }
    }

    return dist;
}
```

> [!warning] 负权边限制
> 一旦图中存在负权边，Dijkstra 已出堆顶点的最短性假设失效，必须改用 Bellman-Ford（$O(VE)$）或 Johnson 全源最短路算法。
""",
            },
            {
                "title": "二分边界不变量、排序复杂度与哈希表",
                "source": "catalog:ds_algo/binary_search_sorting.md",
                "text": """# 二分边界不变量、排序复杂度与哈希表

## 二分查找的左闭右开区间不变量

处理存在重复元素的有序数组边界（如 `lower_bound` 找第一个 $\\ge target$ 的下标）时，固定区间语义 `[lo, hi)` 能彻底避免死循环与越界：

```python
def lower_bound(nums, target):
    lo, hi = 0, len(nums)

    while lo < hi:
        mid = (lo + hi) // 2
        if nums[mid] < target:
            lo = mid + 1
        else:
            hi = mid

    return lo
```

循环不变量始终保持：下标 `< lo` 的元素严格 `< target`，下标 `>= hi` 的元素全部 `>= target`，终止时 `lo == hi` 即为答案。

## 经典排序算法性质对比

- **归并排序（Merge Sort）**：时间复杂度稳定 $O(n \\log n)$，额外空间 $O(n)$，**稳定排序**，适合链表排序与外部归并。
- **快速排序（Quick Sort）**：平均 $O(n \\log n)$、最坏退化 $O(n^2)$（可通过随机化基准三路划分避免），原地递归栈 $O(\\log n)$，不稳定。
- **堆排序（Heap Sort）**：最坏与平均均为 $O(n \\log n)$，原地额外空间 $O(1)$，不稳定。

## 哈希表负载因子与冲突解决

哈希表平均查找/插入为 $O(1)$。当负载因子 $\\alpha = n / m$ 超过阈值（如 $0.75$）时触发渐进式或倍增扩容重哈希，常用拉链法（Chaining）或开放寻址线性/二次探测解决哈希碰撞。
""",
            },
        ],
    },
    {
        "catalog_id": "kb_math",
        "name": "高等数学与工程数学知识库",
        "category": "数学基础",
        "description": "涵盖极限与麦克劳林泰勒展开、定积分奇偶对称性与分部换元技巧、傅里叶级数正交投影，以及矩阵特征值与奇异值核心直觉。",
        "docs": [
            {
                "title": "极限、泰勒展开与微分核心法则",
                "source": "catalog:math/calculus_taylor.md",
                "text": """# 极限、泰勒展开与微分核心法则

## 常见麦克劳林级数展开（$x \\to 0$）

在处理高阶无穷小相消（如加减法中不能随意使用一阶等价无穷小替换）时，泰勒展开是最稳健的统一工具：

$$e^x = 1 + x + \\frac{x^2}{2!} + \\frac{x^3}{3!} + o(x^3)$$

$$\\sin x = x - \\frac{x^3}{6} + \\frac{x^5}{120} + o(x^5), \\qquad \\cos x = 1 - \\frac{x^2}{2} + \\frac{x^4}{24} + o(x^4)$$

$$\\ln(1 + x) = x - \\frac{x^2}{2} + \\frac{x^3}{3} + o(x^3), \\qquad (1 + x)^\\alpha = 1 + \\alpha x + \\frac{\\alpha(\\alpha - 1)}{2}x^2 + o(x^2)$$

## 洛必达法则适用前提

对 $\\frac{0}{0}$ 或 $\\frac{\\infty}{\\infty}$ 未定式使用洛必达法则前，必须确认：
1. 分子分母在去心邻域内均可导且分母导数不为 $0$；
2. 导数之比的极限 $\\lim \\frac{f'(x)}{g'(x)}$ **确实存在**（或为无穷大）。若导数比含振荡项（如 $x^2 \\sin(1/x)$ 求导后极限不存在），不能用洛必达判原极限不存在，应直接用夹逼准则。

## 微分中值定理链条

- **罗尔定理**：闭区间连续、开区间可导且 $f(a)=f(b) \\implies \\exists \\xi \\in (a,b),\\; f'(\\xi)=0$。
- **拉格朗日中值定理**：$f(b) - f(a) = f'(\\xi)(b - a)$，建立函数增量与导数上下界的桥梁。
""",
            },
            {
                "title": "定积分奇偶对称性、换元与分部积分",
                "source": "catalog:math/definite_integrals.md",
                "text": """# 定积分奇偶对称性、换元与分部积分

## 对称区间 $[-a, a]$ 上的奇偶化简

计算对称区间定积分时，**第一步永远先拆奇偶项**：

$$\\int_{-a}^{a} f(x)\\,dx = \\begin{cases} 0, & f(-x) = -f(x)\\;(\\text{奇函数}) \\\\[6pt] 2\\displaystyle\\int_{0}^{a} f(x)\\,dx, & f(-x) = f(x)\\;(\\text{偶函数}) \\end{cases}$$

任意连续函数均可唯一分解为偶部与奇部之和，复杂被积函数里的奇函数乘偶函数项在 $[-a, a]$ 上直接消零。

## 区间再现换元公式

令 $t = a + b - x$，可不求原函数直接利用对称性消去一次因子：

$$\\int_{a}^{b} f(x)\\,dx = \\int_{a}^{b} f(a + b - x)\\,dx, \\qquad \\int_{0}^{\\pi} x f(\\sin x)\\,dx = \\frac{\\pi}{2}\\int_{0}^{\\pi} f(\\sin x)\\,dx$$

## 分部积分与华里士点火公式

分部积分公式：$\\int u\\,dv = uv - \\int v\\,du$（凑 `dv` 优先级口诀：反对幂指三，指数与三角优先凑入微分号）。

华里士公式（Wallis Formula）：

$$I_n = \\int_{0}^{\\pi/2} \\sin^n x\\,dx = \\int_{0}^{\\pi/2} \\cos^n x\\,dx = \\begin{cases} \\dfrac{n-1}{n}\\cdot\\dfrac{n-3}{n-2}\\cdots\\dfrac{1}{2}\\cdot\\dfrac{\\pi}{2}, & n\\;\\text{为正偶数} \\\\[10pt] \\dfrac{n-1}{n}\\cdot\\dfrac{n-3}{n-2}\\cdots\\dfrac{2}{3}\\cdot 1, & n\\;\\text{为大于 1 的奇数} \\end{cases}$$
""",
            },
            {
                "title": "傅里叶级数正交投影与特征值分解",
                "source": "catalog:math/fourier_and_linalg.md",
                "text": """# 傅里叶级数正交投影与特征值分解

## 三角函数系正交性与傅里叶系数

在 $[-\\pi, \\pi]$ 上，函数族 $\\{1, \\cos x, \\sin x, \\cos 2x, \\sin 2x, \\dots\\}$ 关于内积 $\\langle f, g \\rangle = \\int_{-\\pi}^{\\pi} f(x)g(x)\\,dx$ 两两正交。利用正交投影可逐项独立求出周期为 $2\\pi$ 函数的展开系数：

$$f(x) \\sim \\frac{a_0}{2} + \\sum_{n=1}^{\\infty}\\big(a_n \\cos nx + b_n \\sin nx\\big)$$

$$a_n = \\frac{1}{\\pi}\\int_{-\\pi}^{\\pi} f(x)\\cos nx\\,dx, \\qquad b_n = \\frac{1}{\\pi}\\int_{-\\pi}^{\\pi} f(x)\\sin nx\\,dx$$

- **狄利克雷收敛定理**：在连续点处傅里叶级数收敛于 $f(x)$；在第一类跳跃间断点 $x_0$ 处收敛于左右极限均值 $\\frac{1}{2}[f(x_0^-) + f(x_0^+)]$，且跳变边缘会出现约 $9\\%$ 的吉布斯过冲现象。

## 矩阵特征值与实对称正交对角化

对 $n$ 阶方阵 $A$，非零向量 $v$ 满足 $Av = \\lambda v$ 时，$\\lambda$ 称为特征值，满足迹与行列式恒等式：

$$\\sum_{i=1}^{n} \\lambda_i = \\operatorname{tr}(A), \\qquad \\prod_{i=1}^{n} \\lambda_i = \\det(A)$$

实对称矩阵（$A^T = A$）的特征值必全为实数，不同特征值对应的特征向量天然正交，且必存在正交矩阵 $Q$（$Q^T Q = I$）使得 $Q^T A Q = \\Lambda$。
""",
            },
        ],
    },
    {
        "catalog_id": "kb_code_sql",
        "name": "C/C++、Python 与 SQL 实战知识库",
        "category": "编程与数据库",
        "description": "涵盖嵌入式 C/C++ volatile 与 RAII 内存安全、Python 可变默认参数与生成器机制、SQL 查询逻辑执行顺序与 B+ 树最左前缀索引优化。",
        "docs": [
            {
                "title": "C与C++指针内存管理与嵌入式编程规范",
                "source": "catalog:code_sql/c_cpp_embedded.md",
                "text": """# C与C++指针内存管理与嵌入式编程规范

## volatile 关键字与硬件寄存器访问

在访问内存映射硬件外设寄存器、DMA 共享缓冲区或中断服务函数（ISR）与主循环共享的标志变量时，必须使用 `volatile` 修饰：

- 阻止编译器将变量缓存在 CPU 通用寄存器中而省略真实内存读写；
- 注意：`volatile` **不保证多线程原子性，也不充当硬件内存屏障**，跨核无锁同步仍需原子指令（`atomic`）或关中断临界区。

```cpp
#include <cstdint>

volatile uint32_t g_tick_ms = 0;

extern "C" void SysTick_Handler(void) {
    g_tick_ms = g_tick_ms + 1U;
}

void delay_ms_blocking(uint32_t wait_ms) {
    const uint32_t start = g_tick_ms;
    while ((g_tick_ms - start) < wait_ms) {
        // 无符号减法天然兼容 32 位溢出回绕
    }
}
```

## RAII 与智能指针所有权

现代 C++ 使用 RAII（资源获取即初始化）把堆内存、互斥锁与文件句柄绑定到栈对象析构期：

- `std::unique_ptr<T>`：零额外开销的独占所有权指针，禁止拷贝、支持移动语义。
- `std::shared_ptr<T>` + `std::weak_ptr<T>`：引用计数共享所有权；双向链表或父子观察者回指必须使用 `weak_ptr` 打破循环引用泄漏。
""",
            },
            {
                "title": "Python 高效容器机制、装饰器与异步并发",
                "source": "catalog:code_sql/python_essentials.md",
                "text": """# Python 高效容器机制、装饰器与异步并发

## 可变默认参数陷阱与正确写法

Python 函数的默认参数在**函数定义期（`def` 执行时）仅求值一次**，若使用 `def append_item(x, buf=[]):`，多次不传 `buf` 的调用会共享并污染同一个列表对象：

```python
from functools import wraps
import time

def append_safe(item, buf=None):
    if buf is None:
        buf = []
    buf.append(item)
    return buf

def timed(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            return fn(*args, **kwargs)
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            print(f"{fn.__name__}: {elapsed_ms:.2f} ms")

    return wrapper
```

## 生成器惰性求值与 asyncio 协程

- **生成器（`yield`）**：按需逐个产出元素，不在内存中一次性展开完整列表，适合流式处理大日志、分页数据库游标与管道变换。
- **`asyncio` 事件循环**：单线程协作式并发，适合高并发网络 I/O（如并发调用大模型流式接口或数据库连接池）；在 `async def` 协程内切勿调用阻塞式 `time.sleep` 或同步 `requests`，应使用 `await asyncio.sleep()` 或 `httpx.AsyncClient`。
""",
            },
            {
                "title": "SQL 查询执行顺序、连接聚合与复合索引优化",
                "source": "catalog:code_sql/sql_indexing.md",
                "text": """# SQL 查询执行顺序、连接聚合与复合索引优化

## SQL 逻辑执行顺序（与书写顺序不同）

理解 `WHERE` 与 `HAVING`、`ON` 的过滤时机，关键在于记住关系型数据库引擎的逻辑求值次序：

1. `FROM` 与 `JOIN ... ON`（笛卡尔积关联与连接条件过滤；注意 `LEFT JOIN` 中右表过滤写进 `ON` 会保留左表空匹配行，写进 `WHERE` 则退化为内连接）
2. `WHERE`（分组前逐行过滤，不可引用聚合函数 `COUNT/SUM` 或 `SELECT` 别名）
3. `GROUP BY`（按维度聚合分桶）
4. `HAVING`（分组后对聚合结果过滤）
5. `SELECT` 与窗口函数 `OVER (PARTITION BY ... ORDER BY ...)`（投影计算）
6. `DISTINCT` $\\to$ `ORDER BY` $\\to$ `LIMIT / OFFSET`

```sql
SELECT
    s.major,
    COUNT(DISTINCT s.student_id) AS student_cnt,
    ROUND(AVG(a.score), 2) AS avg_score
FROM students AS s
JOIN attempts AS a
    ON a.student_id = s.student_id
WHERE a.created_at >= '2026-01-01'
GROUP BY s.major
HAVING COUNT(DISTINCT s.student_id) >= 5
ORDER BY avg_score DESC
LIMIT 10;
```

## B+ 树复合索引与最左前缀原则

对复合索引 `INDEX idx_abc (a, b, c)`：
- B+ 树先按 `a` 排序，`a` 相同时按 `b` 排序，`b` 相同时按 `c` 排序。
- 查询条件命中 `(a)`、`(a, b)` 或 `(a, b, c)` 等值匹配时均可充分利用索引；跳过最左列直接查 `WHERE b = 10` 或对索引列套函数（如 `WHERE YEAR(created_at) = 2026`）会导致索引失效触发全表扫描。
""",
            },
        ],
    },
]


def list_catalog() -> list[dict[str, Any]]:
    """列出精选基础知识库目录及当前安装状态。"""
    installed_by_name = {k["name"]: k for k in kb.list_kbs()}
    out = []
    for item in FOUNDATION_KBS:
        hit = installed_by_name.get(item["name"])
        out.append({
            "catalog_id": item["catalog_id"],
            "name": item["name"],
            "category": item["category"],
            "description": item["description"],
            "doc_count": len(item["docs"]),
            "doc_titles": [d["title"] for d in item["docs"]],
            "installed": bool(hit),
            "installed_kb_id": hit["id"] if hit else None,
            "chunk_count": hit.get("chunk_count", 0) if hit else 0,
        })
    return out


async def install_catalog_kb(catalog_id: str = "all") -> dict[str, Any]:
    """一键安装指定或全部精选基础知识库，并自动联动写入知识脉络。"""
    targets = FOUNDATION_KBS if catalog_id == "all" else [x for x in FOUNDATION_KBS if x["catalog_id"] == catalog_id]
    if not targets:
        raise DomainValueError("ERR_KB_CATALOG_NOT_FOUND", status_code=404, params={"catalog_id": catalog_id})

    installed_kbs: list[dict[str, Any]] = []
    docs_added = 0
    existing_by_name = {k["name"]: k for k in kb.list_kbs()}

    for item in targets:
        target_kb = existing_by_name.get(item["name"])
        if not target_kb:
            target_kb = kb.create_kb(
                item["name"],
                item["description"],
                allow_cloud=True,
                contextual=False,
                chunk_size=620,
            )
            existing_by_name[item["name"]] = target_kb

        cur_titles = {d["title"] for d in kb.list_documents(target_kb["id"])}
        for doc in item["docs"]:
            if doc["title"] in cur_titles:
                continue
            await kb.add_document(
                target_kb["id"],
                title=doc["title"],
                text=doc["text"],
                source=doc["source"],
            )
            docs_added += 1

        try:
            from ..graph.auto_link import sync_kb_to_graph
            await sync_kb_to_graph(target_kb["id"])
        except Exception:  # noqa: BLE001
            log.warning("Failed to auto-sync installed catalog KB %s to graph", target_kb["id"], exc_info=True)

        installed_kbs.append(kb.get_kb(target_kb["id"]))

    return {
        "ok": True,
        "installed_count": len(installed_kbs),
        "docs_added": docs_added,
        "kbs": installed_kbs,
    }
