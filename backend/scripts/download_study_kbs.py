"""根据学习者当前画像（大二 · 计算机科学与技术 · 正在学习数据结构中的图及核心专业课）下载并入库配套知识库。

数据来源：
1. 在线拉取开源教材《Hello 算法》(krahets/hello-algo) 与《OI Wiki》(OI-wiki/OI-wiki) 图论、树、堆、并查集、搜索、回溯、贪心、动态规划章节（自动净化 MkDocs/VuePress 宏标记）；
2. 结合高校计算机专业核心课程体系，整理入库《离散数学与图论代数基础》《数据库系统实现、操作系统与计网》《数字电路、面向对象与数学建模》完整讲义；
3. 自动保存离线 Markdown 副本至 data/downloaded_kbs/，写入 KnowWeave 混合检索知识库（BM25 + 向量嵌入），并将图论与离散数学知识库自动挂载到当前「学习数据结构中的图」会话。
"""
from __future__ import annotations

import asyncio
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config, db  # noqa: E402
from app.harness import sessions  # noqa: E402
from app.rag import kb  # noqa: E402

HELLO_ALGO_BASE = "https://fastly.jsdelivr.net/gh/krahets/hello-algo@main/docs/"
OI_WIKI_BASE = "https://fastly.jsdelivr.net/gh/OI-wiki/OI-wiki@master/docs/"


def fetch_clean_md(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (KnowWeave-KB-Fetcher)"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    # 清理 YAML frontmatter
    raw = re.sub(r"^---\s*\n[\s\S]*?\n---\s*\n", "", raw)
    # 清理 MkDocs 代码外部片段包含宏 --8<-- "..." 与 HTML 注释
    raw = re.sub(r'^[ \t]*--8<--[^\n]*$', "", raw, flags=re.M)
    raw = re.sub(r"<!--[\s\S]*?-->", "", raw)
    # 将 OI-Wiki / Material MkDocs 折叠块 ???+ note "标题" 转为清晰引用标题
    raw = re.sub(r'^[ \t]*\?\?\?\+?\s+\w+(?:\s+"([^"]+)")?[ \t]*$', lambda m: f"\n> **{m.group(1) or '要点说明'}**", raw, flags=re.M)
    raw = re.sub(r'^[ \t]*!!!\s+\w+(?:\s+"([^"]+)")?[ \t]*$', lambda m: f"\n> **{m.group(1) or '核心提示'}**", raw, flags=re.M)
    # 清理本地相对图片链接为纯文字说明，避免无效相对路径干扰检索切块
    raw = re.sub(r"!\[([^\]]*)\]\((?!https?://)[^)]+\)", lambda m: f"（图示：{m.group(1)}）" if m.group(1) else "", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw).strip()
    return raw


GRAPH_STORAGE_SUPPLEMENT = """# 图的存储结构深度对比与工程实现（邻接矩阵 · 邻接表 · 链式前向星）

## 1. 从离散数学二元关系看图的存储本质
设图 $G = (V, E)$，顶点数 $|V| = n$，边数 $|E| = m$。本质上边集 $E \\subseteq V \\times V$ 是顶点集合上的二元关系：
- **稠密图**（$m \\approx n^2$）：直接记录关系特征函数 $\\chi_E: V \\times V \\to \\{0, 1\\}$，对应 **邻接矩阵**；
- **稀疏图**（$m \\ll n^2$，工程与算法题最常见，如道路网、社交关注网、AST 语法树）：仅记录每个元素的后继集合 $N(u) = \\{v \\mid (u, v) \\in E\\}$，对应 **邻接表** 或 **链式前向星**。

## 2. 三大主流存储结构复杂度总表

| 存储方式 | 空间复杂度 | 查询边 $(u,v)$ 是否存在 | 遍历点 $u$ 的所有出边 | 适用场景 |
| --- | --- | --- | --- | --- |
| 邻接矩阵 `adj[n][n]` | $O(V^2)$ | $O(1)$ | $O(V)$ | $V \\le 500$ 的稠密图、Floyd 全源最短路、矩阵快速幂计步 |
| 邻接表 `vector<Edge> adj[n]` | $O(V + E)$ | $O(\\deg^+(u))$ | $O(\\deg^+(u))$ | 绝大多数图算法（BFS、DFS、Dijkstra、拓扑排序）首选 |
| 链式前向星 `head/to/nxt/w` | $O(V + E)$ | $O(\\deg^+(u))$ | $O(\\deg^+(u))$ | 静态数组零动态分配、网络流成对反向边（`i ^ 1`） |

## 3. 标准代码模板（Python 与 C++17）

### 3.1 Python 邻接表与带权图模板
```python
from collections import defaultdict, deque
import heapq

# 带权有向图邻接表：adj[u] = [(v, weight), ...]
adj: dict[int, list[tuple[int, int]]] = defaultdict(list)

def add_edge(u: int, v: int, w: int = 1, directed: bool = False) -> None:
    adj[u].append((v, w))
    if not directed:
        adj[v].append((u, w))
```

### 3.2 C++17 邻接表与链式前向星模板
```cpp
#include <vector>
using namespace std;

// 方式一：现代 C++ 标准邻接表（推荐日常开发与绝大多数算法题）
struct Edge { int to; long long w; };
vector<vector<Edge>> adj(n + 1);
adj[u].push_back({v, w});

// 方式二：链式前向星（网络流 Dinic 常用，支持 idx ^ 1 O(1) 定位反向残量边）
int head[N], to[M], nxt[M], weight[M], tot = 1; // tot 从 2 开始便于异或取反边
void add_arc(int u, int v, int w) {
    to[++tot] = v; weight[tot] = w; nxt[tot] = head[u]; head[u] = tot;
}
```
"""

DISCRETE_MATH_DOCS = [
    (
        "二元关系、关系矩阵布尔幂与图论代数根基",
        """# 二元关系、关系矩阵布尔幂与图论代数根基

## 1. 图与二元关系的严格等价性
给定非空有限集合 $V = \\{v_1, v_2, \\dots, v_n\\}$，笛卡尔积 $V \\times V = \\{(u, v) \\mid u, v \\in V\\}$ 的任意子集 $R \\subseteq V \\times V$ 称为 $V$ 上的一个**二元关系**。
这与有向图 $G = (V, E)$ 完全同构：关系的性质精准对应图的几何形态：
1. **自反性**（$\\forall x \\in V, (x,x) \\in R$）：每个顶点都有自环，关系矩阵主对角线全为 $1$。
2. **反自反性**（$\\forall x \\in V, (x,x) \\notin R$）：无自环简单有向图，主对角线全为 $0$。
3. **对称性**（$(x,y) \\in R \\Rightarrow (y,x) \\in R$）：双向对称弧，恰可退化为**无向图**，邻接矩阵满足 $A = A^T$（实对称矩阵特征值必全为实数，这是谱图论的起点）。
4. **反对称性**与**传递性**：同时满足自反、反对称、传递的关系构成**偏序集 (Poset)**，对应无环有向图（DAG）及其极简骨架**哈斯图 (Hasse Diagram)**——这正是拓扑排序成立的代数前提。
5. **等价关系**（自反 + 对称 + 传递）：将集合 $V$ 唯一划分为互不相交的**等价类** $V / R$，在图论中恰对应无向图的**连通分量**（并查集 DSU 维护的正是动态等价关系！）。

## 2. 邻接矩阵的代数威力：矩阵乘法即路径计数
设 $A$ 为图 $G$ 的 $n \\times n$ 邻接矩阵（$A_{ij} \\in \\{0, 1\\}$）。
考察普通矩阵乘法平方 $(A^2)_{ij} = \\sum_{k=1}^{n} A_{ik} A_{kj}$：
只有当 $A_{ik}=1$ 且 $A_{kj}=1$（即存在两步路径 $i \\to k \\to j$）时乘积项才为 $1$！
**定理（路径计数定理）**：邻接矩阵的 $L$ 次幂 $(A^L)_{ij}$ 的值，恰好等于从顶点 $i$ 到顶点 $j$ **长度为 $L$ 的路径（Walk）总条数**（可通过矩阵快速幂在 $O(n^3 \\log L)$ 时间内求出亿级步数的路径数）。

## 3. 传递闭包与 Warshall-Floyd 算法的统一半环本质
若将普通算术半环 $(\\mathbb{N}, +, \\times)$ 替换为：
- **布尔半环** $(\\{0, 1\\}, \\lor, \\land)$：得到 **Warshall 传递闭包算法** `reach[i][j] |= reach[i][k] & reach[k][j]`，判断任意两点是否可达；
- **热带极小加半环 (Min-Plus Tropical Semiring)** $(\\mathbb{R} \\cup \\{\\infty\\}, \\min, +)$：矩阵乘法立刻化为 `dist[i][j] = min(dist[i][j], dist[i][k] + dist[k][j])`，即 **Floyd-Warshall 全源最短路算法**！
看到这一层同构，就能理解为什么离散数学、线性代数与图论算法本质上是同一套代数结构在不同半环上的投影。
""",
    ),
    (
        "命题谓词逻辑、证明方法与递推关系母函数",
        """# 命题谓词逻辑、归纳证明与组合递推关系

## 1. 命题逻辑与归结推理
- **蕴涵等值式**：$P \\to Q \\iff \\neg P \\lor Q$；逆否命题 $P \\to Q \\iff \\neg Q \\to \\neg P$（反证法与图论充要条件证明的核心工具）。
- **德摩根律**：$\\neg(P \\land Q) \\iff \\neg P \\lor \\neg Q$，$\\neg(\\forall x P(x)) \\iff \\exists x \\neg P(x)$。
- **循环不变量（Loop Invariant）与良基归纳法**：在证明 Dijkstra、二分查找或树形递归正确性时，本质是在自然数良序集上对「初始化 - 保持 - 终止」三步做结构归纳。

## 2. 树与平面图的经典组合恒等式
1. **握手定理**：任意无向图中，$\\sum_{v \\in V} \\deg(v) = 2|E|$，故奇度顶点个数必为偶数。
2. **欧拉握手推论（1736 柯尼斯堡七桥定理）**：连通无向图存在欧拉回路 $\\iff$ 所有顶点度数均为偶数；存在欧拉通路 $\\iff$ 奇度顶点数为 $0$ 或 $2$。
3. **树的等价刻画**（$|V|=n \\ge 1$）：以下命题互相等价——① 连通且无环；② 连通且 $|E| = n - 1$；③ 无环且 $|E| = n - 1$；④ 任意两点间存在唯一简单路径。
4. **连通平面图欧拉公式**：顶点数 $V - $ 边数 $E + $ 面数 $F = 2$（由此可推导出简单平面图边数上界 $E \\le 3V - 6$，证明 $K_5$ 与 $K_{3,3}$ 非平面图）。

## 3. 常系数线性齐次递推与主定理（Master Theorem）
- 斐波那契与线性递推 $a_n = c_1 a_{n-1} + c_2 a_{n-2}$：特征方程 $r^2 - c_1 r - c_2 = 0$。
- 分治复杂度主定理 $T(n) = a T(n/b) + f(n)$（$d = \\log_b a$）：
  - 若 $f(n) = O(n^{d - \\epsilon})$，则 $T(n) = \\Theta(n^d)$；
  - 若 $f(n) = \\Theta(n^d \\log^k n)$，则 $T(n) = \\Theta(n^d \\log^{k+1} n)$（如归并排序 $a=2,b=2,f(n)=n \\Rightarrow \\Theta(n \\log n)$）；
  - 若 $f(n) = \\Omega(n^{d + \\epsilon})$ 且满足正则条件，则 $T(n) = \\Theta(f(n))$。
""",
    ),
]

SYSTEMS_DB_NET_DOCS = [
    (
        "数据库系统实现：B+树索引、MVCC并发控制与WAL恢复",
        """# 数据库系统实现核心机制（存储索引 · 事务 MVCC · 崩溃恢复）

## 1. 为什么数据库索引选 B+ 树而非红黑树或哈希表？
1. **磁盘页 I/O 友好（高扇出 Fan-out）**：B+ 树非叶节点只存键值（Key）与子页指针，不存完整行记录（Row Payload），单个 16KB 页（如 InnoDB）可容纳上千个指针，3~4 层即可索引千万至上亿行数据，仅需 3~4 次磁盘随机 I/O（且上层节点常驻 Buffer Pool）。
2. **叶子双向链表支持高效范围扫描**：所有数据按主键有序存放在叶子层并通过双向指针相连，`WHERE score BETWEEN 80 AND 95 ORDER BY score` 只需一次树定位加顺序线性扫描；而哈希索引不支持范围查询与排序。
3. **聚簇索引 vs 二级索引与回表**：聚簇索引叶子即整行数据；二级索引叶子存主键值，未命中**覆盖索引**时需回聚簇索引二次查找（回表）。遵循**最左前缀原则**。

## 2. 事务 ACID 与 MVCC 多版本并发控制
- **隔离级别演进**：读未提交（脏读）→ 读已提交 RC（不可重复读）→ 可重复读 RR（InnoDB 默认）→ 串行化。
- **MVCC 无锁读原理**：每行隐藏 `trx_id`（最近修改事务 ID）与 `roll_pointer`（指向 Undo Log 历史版本链）。事务读取时生成 **ReadView**（记录当前活跃未提交事务集合），沿 Undo 链找到对当前 ReadView 可见的最新已提交版本，从而实现**读写不阻塞**。RC 每次 SELECT 新建 ReadView，RR 在事务首次 SELECT 时固定复用同一 ReadView。

## 3. WAL（Write-Ahead Logging）与两阶段崩溃恢复
- **Redo Log（物理重做日志）**保证**持久性 Durability**：先顺序追加写日志再异步刷脏页（随机写转顺序写）。
- **Undo Log（逻辑回滚日志）**保证**原子性 Atomicity** 并支撑 MVCC。
""",
    ),
    (
        "操作系统原理：进程调度、虚拟内存页表与同步死锁",
        """# 操作系统原理核心脉络（进程调度 · 虚拟内存 · 并发同步 · I/O 多路复用）

## 1. 进程、线程与上下文切换
- **进程**是资源分配（独立虚拟地址空间、文件描述符表）的基本单位；**线程**是 CPU 调度的基本单位（共享进程地址空间，拥有独立栈与寄存器上下文）。同一进程内线程切换无需切换页表基址寄存器（CR3），TLB 不会整体失效，开销远低于进程切换。
- **调度算法**：FCFS、SJF（最短平均等待时间）、时间片轮转 RR、多级反馈队列 MLFQ 与 Linux CFS（基于红黑树维护虚拟运行时间 `vruntime`）。

## 2. 虚拟内存、多级页表与缺页中断
- 虚拟地址拆分为 `[页目录索引 | 页表索引 | 页内偏移]`，由 MMU + **TLB 快表**完成硬件级地址翻译。
- **缺页异常（Page Fault）与页面置换**：OPT（理论最优）、FIFO（Belady 异常）、LRU（最近最少使用，哈希表+双向链表 $O(1)$ 实现）与 Clock 近似算法。写时复制 **Copy-On-Write (COW)** 让 `fork()` 无需立即复制物理页。

## 3. 互斥同步与死锁四大必要条件
- 死锁必须同时满足：**互斥**、**持有并等待**、**不可剥夺**、**循环等待**（在资源分配图中表现为环路——直接应用图论有向图判环算法！）。破坏循环等待在工程上最常用：**全局按固定锁序号加锁**。
- **Linux I/O 多路复用**：`select/poll` 每次线性轮询 $O(N)$；`epoll` 在内核维护**红黑树**管理监控 fd，通过设备中断回调将就绪 fd 放入**就绪双向链表**，达到 $O(1)$ 唤醒复杂度。
""",
    ),
    (
        "计算机网络协议：TCP可靠传输、拥塞控制与图论路由算法",
        """# 计算机网络协议核心机制（TCP 状态机 · 拥塞控制 · 路由图算法）

## 1. TCP 可靠传输与连接管理
- **三次握手核心目的**：双向确认收发能力并同步双方初始序列号（ISN），防止历史滞留旧重复 SYN 连接请求造成资源浪费。
- **四次挥手与 TIME_WAIT（2MSL）**：主动关闭方等待 2MSL，确保最后一个 ACK 丢失时被动方重传的 FIN 能被正常处理，并使本连接所有旧报文在网络中自然消亡。
- **滑动窗口与累计确认 / SACK**：接收窗口 `rwnd` 实现端到端**流量控制**；拥塞窗口 `cwnd` 实现网络**拥塞控制**（实际发送窗口 $= \\min(\\text{cwnd}, \\text{rwnd})$）。
- **拥塞控制四阶段**：慢启动（指数翻倍至 `ssthresh`）→ 拥塞避免（每 RTT 线性 $+1$）→ 快重传（收到 3 个重复 ACK 立即重传，不等超时）→ 快恢复。现代内核广泛采用基于带宽与时延乘积 BDP 建模的 **BBR** 算法。

## 2. 网络层路由协议与数据结构图论的直接结合
互联网路由器组成的拓扑就是一张动态带权图 $G = (V, E)$：
- **OSPF（开放最短路径优先，链路状态协议）**：每台路由器通过洪泛同步全网拓扑数据库 LSDB，在本地以自身为源点运行 **Dijkstra 单源最短路径算法**生成最短路径树 SPT！
- **RIP（距离向量协议）**：相邻路由器周期交换距离向量，底层数学模型正是 **Bellman-Ford 动态规划松弛方程** $D_x(y) = \\min_v \\{c(x,v) + D_v(y)\\}$。
""",
    ),
]

DIGITAL_OOP_MODELING_DOCS = [
    (
        "数字电路与逻辑设计：布尔代数、卡诺图、触发器与状态机",
        """# 数字电路核心原理（组合逻辑 · 时序触发器 · 同步有限状态机 FSM）

## 1. 布尔代数公理与卡诺图化简
- **德摩根定理**：$\\overline{A \\cdot B} = \\overline{A} + \\overline{B}$，$\\overline{A + B} = \\overline{A} \\cdot \\overline{B}$（使得与非门 NAND 或或非门 NOR 单独即可构成功能完备集）。
- **卡诺图（Karnaugh Map）格雷码相邻性**：相邻格仅 1 位变量不同，圈取 $2^k$ 个相邻最小项可消去 $k$ 个互补变量；引入无关项（Don't Care `×`）可进一步极小化门电路面积，增加冗余共识项可消除静态**竞争与冒险**毛刺。

## 2. 锁存器、边沿触发器与建立保持时间
- **D 触发器特性方程**：$Q^{n+1} = D$；**JK 触发器**：$Q^{n+1} = J\\overline{Q^n} + \\overline{K}Q^n$。
- **静态时序分析（STA）核心不等式**：
  - 建立时间约束（决定最高时钟频率）：$T_{\\text{clk}} \\ge t_{cq} + t_{\\text{comb,max}} + t_{\\text{setup}}$；
  - 保持时间约束（与时钟周期无关，违例会导致亚稳态）：$t_{cq,\\text{min}} + t_{\\text{comb,min}} \\ge t_{\\text{hold}}$。

## 3. 同步有限状态机（FSM：Moore 型 vs Mealy 型）
状态转移图本质上是一张带标签的**有向图**！
- **Moore 状态机**：输出仅取决于当前状态 $y = g(S)$，输出与时钟同步，更抗输入毛刺；
- **Mealy 状态机**：输出同时取决于当前状态与当前输入 $y = g(S, X)$，通常比等价 Moore 机少 1 个状态且响应快半~一个周期。
""",
    ),
    (
        "面向对象设计原理、C++虚函数内存模型与核心设计模式",
        """# 面向对象（OOP）底层机制与软件设计模式

## 1. 封装、继承与运行时多态的底层实现（vptr 与 vtable）
- 在 C++ / Java 等面向对象语言中，当类声明了虚函数（`virtual`），编译器会为该类生成一张只读**虚函数表（vtable）**，并在每个对象实例头部隐式插入一个**虚表指针（vptr）**。
- 派生类重写（override）基类虚函数时，派生类 vtable 对应槽位被替换为派生类函数地址。通过基类指针/引用调用 `ptr->draw()` 时，运行时经 `ptr->vptr[slot]()` 完成动态分派（Dynamic Dispatch）。**基类析构函数必须声明为 `virtual`**，否则通过基类指针 `delete` 派生类对象会导致派生类资源泄漏。

## 2. SOLID 面向对象五大设计原则
1. **单一职责原则 (SRP)**：一个类只应有一个引起它变化的原因。
2. **开闭原则 (OCP)**：对扩展开放，对修改关闭。
3. **里氏替换原则 (LSP)**：子类对象必须能够透明替换基类对象而不破坏程序契约。
4. **接口隔离原则 (ISP)**：客户端不应被迫依赖它不使用的方法。
5. **依赖倒置原则 (DIP)**：高层模块与低层模块都应依赖于抽象接口（组合优于继承）。

## 3. 高频工程设计模式速查
- **策略模式（Strategy）**：将可互换的算法族（如不同排序/路由/记忆检索策略）封装为统一接口并动态注入，消除庞大 `if-else` 分支。
- **观察者 / 发布订阅模式（Observer）**：状态变更时自动通知订阅者，解耦数据模型与 UI 视图。
- **装饰器模式（Decorator）**：在不修改原类代码的前提下，通过包装层动态叠加缓存、日志、权限等职责。
""",
    ),
    (
        "数学建模核心方法：最优化规划、图网络流与评价预测模型",
        """# 数学建模核心算法与实战框架（规划 · 图网络 · 评价 · 预测）

## 1. 线性规划（LP）、整数规划（MIP）与非线性最优化
- 标准型：$\\min c^T x$，满足 $Ax \\le b, x \\ge 0$。可行域为凸多面体，最优解必在极点（顶点）处取到（单纯形法沿多面体棱在相邻极点间迭代；内点法在多项式时间内穿越内部）。
- **0-1 整数规划与指派/选址模型**：引入二元决策变量 $x_{ij} \\in \\{0, 1\\}$，配合分支定界法（Branch and Bound）与割平面法求解排班、设施选址、旅行商 TSP 问题。

## 2. 图与网络优化模型（数学建模国赛/美赛高频母题）
1. **最短路与多目标路径规划**：Dijkstra / Floyd / A* 启发式搜索（$f(n) = g(n) + h(n)$，当启发函数 $h(n)$ 可采纳即不高于真实距离时保证最优）。
2. **最小生成树管网铺设**：Kruskal / Prim 求解通信光纤、输水电网最低造价连通方案。
3. **最大流最小割定理（Max-Flow Min-Cut）**：有源汇容量网络的最大可行流量严格等于最小割容量（Dinic 分层图 + 当前弧优化求解最大吞吐量与二分图最大匹配）。

## 3. 综合评价与预测模型选型指南
- **客观赋权 vs 主观赋权**：熵权法（利用指标信息熵度量离散度客观赋权）+ TOPSIS 优劣解距离法 + 层次分析法 AHP（注意一致性检验 $CR = CI / RI < 0.1$）。
- **预测与回归**：多重共线性下采用岭回归（L2 正则）或 LASSO（L1 特征选择）；小样本单调序列可用灰色预测 GM(1,1)（需做级比检验）；周期时序采用 ARIMA 或分解趋势项 + 季节项。
""",
    ),
]


async def main() -> None:
    out_dir = config.data_dir() / "downloaded_kbs"
    out_dir.mkdir(parents=True, exist_ok=True)

    existing_kbs = {row["name"]: row for row in kb.list_kbs()}

    def ensure_kb(name: str, desc: str) -> tuple[dict, set[str]]:
        if name in existing_kbs:
            k = existing_kbs[name]
        else:
            k = kb.create_kb(name=name, description=desc, allow_cloud=True, contextual=False, chunk_size=650)
            existing_kbs[name] = k
        existing_titles = {d["title"] for d in kb.list_documents(k["id"])}
        return k, existing_titles

    async def save_and_ingest(kb_obj: dict, existing_titles: set[str], folder: str, title: str, content: str, source: str) -> None:
        safe_fn = re.sub(r'[\\/:*?"<>|·\s]+', "_", title).strip("_") + ".md"
        local_fp = out_dir / folder / safe_fn
        local_fp.parent.mkdir(parents=True, exist_ok=True)
        local_fp.write_text(content, encoding="utf-8")
        if title in existing_titles:
            print(f"  [已存在跳过] {kb_obj['name']} / {title}")
            return
        doc = await kb.add_document(kb_obj["id"], title=title, text=content, source=source)
        existing_titles.add(title)
        print(f"  [已入库 ✓] {kb_obj['name']} / {title} ({doc['chunk_count']} 块)")

    # 1. 数据结构与图论核心知识库（在线拉取 Hello 算法 + OI Wiki + 存储专题）
    kb_graph, graph_titles = ensure_kb(
        "数据结构与图论核心知识库",
        "针对正在学习的「数据结构·图」深度定制：整合《Hello 算法》与《OI Wiki》图论基础、邻接矩阵/邻接表/链式前向星、BFS/DFS、拓扑排序、Dijkstra/Floyd 最短路、Kruskal/Prim 最小生成树、并查集及树与堆。",
    )
    online_graph_sources = [
        ("图论基础概念、度数定理与连通性（OI Wiki）", OI_WIKI_BASE + "graph/concept.md", "OI-Wiki CC BY-SA 4.0"),
        ("图的基本定义与常见分类（Hello 算法）", HELLO_ALGO_BASE + "chapter_graph/graph.md", "Hello 算法"),
        ("图的基础操作：邻接矩阵与邻接表实现（Hello 算法）", HELLO_ALGO_BASE + "chapter_graph/graph_operations.md", "Hello 算法"),
        ("图的遍历：广度优先搜索 BFS 与深度优先搜索 DFS（Hello 算法）", HELLO_ALGO_BASE + "chapter_graph/graph_traversal.md", "Hello 算法"),
        ("有向无环图 DAG 与拓扑排序 Kahn·DFS 算法（OI Wiki）", OI_WIKI_BASE + "graph/topo.md", "OI-Wiki CC BY-SA 4.0"),
        ("最短路径全解：Floyd、Dijkstra、Bellman-Ford 与 SPFA（OI Wiki）", OI_WIKI_BASE + "graph/shortest-path.md", "OI-Wiki CC BY-SA 4.0"),
        ("最小生成树：Kruskal、Prim 与切分定理证明（OI Wiki）", OI_WIKI_BASE + "graph/mst.md", "OI-Wiki CC BY-SA 4.0"),
        ("并查集 DSU：路径压缩与按秩合并（OI Wiki）", OI_WIKI_BASE + "ds/dsu.md", "OI-Wiki CC BY-SA 4.0"),
        ("二叉树结构、遍历与层序队列（Hello 算法）", HELLO_ALGO_BASE + "chapter_tree/binary_tree.md", "Hello 算法"),
        ("堆与优先队列：建堆复杂度与 Top-K 问题（Hello 算法）", HELLO_ALGO_BASE + "chapter_heap/heap.md", "Hello 算法"),
    ]
    await save_and_ingest(
        kb_graph,
        graph_titles,
        "01_graph_and_ds",
        "图的存储结构深度对比与模板（邻接矩阵·邻接表·链式前向星）",
        GRAPH_STORAGE_SUPPLEMENT,
        "KnowWeave 图论精编讲义",
    )
    for title, url, src in online_graph_sources:
        try:
            md_txt = fetch_clean_md(url)
            if len(md_txt) >= 200:
                await save_and_ingest(kb_graph, graph_titles, "01_graph_and_ds", title, f"# {title}\n\n{md_txt}", f"{src} ({url})")
        except Exception as e:
            print(f"  [拉取告警] {title}: {e}")

    # 2. 经典算法设计与竞赛实战知识库（在线拉取 Hello 算法）
    kb_algo, algo_titles = ensure_kb(
        "经典算法设计与竞赛实战知识库",
        "涵盖二分查找边界不变量、回溯剪枝状态树、动态规划状态转移与背包模型、贪心策略交换论证等核心算法范式。",
    )
    online_algo_sources = [
        ("二分查找与区间开闭边界不变量（Hello 算法）", HELLO_ALGO_BASE + "chapter_searching/binary_search.md", "Hello 算法"),
        ("回溯算法框架与剪枝策略（Hello 算法）", HELLO_ALGO_BASE + "chapter_backtracking/backtracking_algorithm.md", "Hello 算法"),
        ("动态规划初探：最优子结构与无后效性（Hello 算法）", HELLO_ALGO_BASE + "chapter_dynamic_programming/intro_to_dynamic_programming.md", "Hello 算法"),
        ("0-1 背包与完全背包状态压缩推导（Hello 算法）", HELLO_ALGO_BASE + "chapter_dynamic_programming/knapsack_problem.md", "Hello 算法"),
        ("贪心算法原理与正确性证明思路（Hello 算法）", HELLO_ALGO_BASE + "chapter_greedy/greedy_algorithm.md", "Hello 算法"),
    ]
    for title, url, src in online_algo_sources:
        try:
            md_txt = fetch_clean_md(url)
            if len(md_txt) >= 200:
                await save_and_ingest(kb_algo, algo_titles, "02_algorithms", title, f"# {title}\n\n{md_txt}", f"{src} ({url})")
        except Exception as e:
            print(f"  [拉取告警] {title}: {e}")

    # 3. 离散数学与图论代数基础知识库
    kb_disc, disc_titles = ensure_kb(
        "离散数学与图论代数基础知识库",
        "贯通集合二元关系 R⊆V×V、关系矩阵布尔幂、Warshall 传递闭包、等价/偏序关系、欧拉公式与数理逻辑证明，支撑图论底层逻辑学习。",
    )
    for title, body in DISCRETE_MATH_DOCS:
        await save_and_ingest(kb_disc, disc_titles, "03_discrete_math", title, body, "离散数学与图论同构精要")

    # 4. 数据库系统实现、操作系统与计算机网络知识库
    kb_sys, sys_titles = ensure_kb(
        "数据库系统、操作系统与计算机网络知识库",
        "贴合大二计科核心计划：B+ 树索引与 MVCC/WAL 事务内核、虚拟内存页表与同步死锁、TCP 拥塞控制与 OSPF(Dijkstra) 路由协议。",
    )
    for title, body in SYSTEMS_DB_NET_DOCS:
        await save_and_ingest(kb_sys, sys_titles, "04_systems_db_net", title, body, "计算机专业核心课精编")

    # 5. 数字电路、面向对象与数学建模知识库
    kb_extra, extra_titles = ensure_kb(
        "数字电路、面向对象与数学建模知识库",
        "覆盖布尔代数卡诺图与触发器状态机、C++/Java 虚函数多态内存模型与 SOLID 设计模式、数学建模最优化与图网络流方法。",
    )
    for title, body in DIGITAL_OOP_MODELING_DOCS:
        await save_and_ingest(kb_extra, extra_titles, "05_digital_oop_modeling", title, body, "跨课程综合知识库")

    # 自动将「数据结构与图论核心知识库」与「离散数学与图论代数基础知识库」挂载到用户正在进行的「学习数据结构中的图」会话
    for s in sessions.list_sessions():
        title_str = str(s.get("title") or "")
        if "图" in title_str or "数据结构" in title_str:
            cur_ids = list(s.get("kb_ids") or [])
            for kid in (kb_graph["id"], kb_disc["id"]):
                if kid not in cur_ids:
                    cur_ids.append(kid)
            sessions.update_session(s["id"], {"kb_ids": cur_ids})
            print(f"[会话自动挂载 ✓] 已为会话 {s['id']} ({title_str}) 挂载图论与离散数学知识库")

    summary = kb.list_kbs()
    print(f"\n=== 知识库总览（共 {len(summary)} 个知识库） ===")
    for item in summary:
        print(f"- {item['name']}：文档 {item['doc_count']} 篇 · 检索切块 {item['chunk_count']} 块")


if __name__ == "__main__":
    asyncio.run(main())
