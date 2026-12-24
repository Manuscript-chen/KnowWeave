"""单一真值的统一学科归一化、三阶无 LLM 补科与同科/跨层兼容性判定深模块。

无数据库依赖、无循环导入，供学习路径（paths.py）、知识网（graph.py）、
跨学科同构（analytics.py）、自动总结（session_end.py）与每日计划（daily_plan.py）共用。
"""
from __future__ import annotations

import re

#: 泛化/非学科容器名（绝不当作具体学科，亦绝不作为跨科合并胶水）
GENERIC_SUBJECTS: frozenset[str] = frozenset({
    "", "通用", "未分类", "综合", "综合学习", "综合笔记", "其他", "其他主题",
    "学习笔记", "我的笔记", "学习梳理", "核心主线", "进阶路径", "默认", "杂项",
    "草稿", "笔记", "会话", "根目录", "对话摘录", "考研408", "408",
    "考研冲刺", "408冲刺", "408考研冲刺", "考研408与数学一冲刺", "考研408与数学二冲刺",
    "冲刺计划", "冲刺规划", "总复习",
    "general", "misc", "other", "uncategorized", "notes",
})

_NON_SUBJECT_FOLDERS: frozenset[str] = GENERIC_SUBJECTS | frozenset({
    "_private", "_memories", "_inbox", ".trash", "attachments",
})

#: 固有单学科名中含“与/和”者不视为多科杂糅
_INTRINSIC_WITH_SUBJECTS: frozenset[str] = frozenset({
    "数据结构与算法", "数据结构与核心算法", "算法与图论", "运筹与建模",
    "电子与嵌入式", "经管与金融", "生物与医学", "概率论与数理统计",
    "分布式与后端", "信号与系统", "数据库与缓存", "MySQL与Redis",
})

_COMPOSITE_SEP_RE = re.compile(r"[/\\,，、;；|]|(?:与|和|及|＋|\+)")
_NON_DISCIPLINE_SUBJ_RE = re.compile(
    r"^(?:我的笔记|未分类|默认|通用|杂项|草稿|笔记|学习笔记|会话|其他|其他主题|核心主线|考研408|408|考研冲刺|408冲刺|总复习)$"
    r"|考研.{0,12}冲刺|冲刺计划|冲刺规划|刷题计划|讲义|合集|知识库|会话文件|教材库",
    re.I,
)
_TRAILING_PAREN_RE = re.compile(r"\s*[（(][^）)]*[）)]\s*$")
_EXAM_PREFIX_RE = re.compile(r"^(?:考研|408|统考|专业课|自命题|大学|现代|基础)\s*", re.I)

#: 允许跨抽象层/跨课程进行跨学科同构观察的白名单学科对
ALLOWED_CROSS_LAYER_PAIRS: frozenset[frozenset[str]] = frozenset({
    frozenset({"操作系统", "计算机组成原理"}),
    frozenset({"操作系统", "计算机网络"}),
    frozenset({"操作系统", "数据库系统"}),
    frozenset({"操作系统", "分布式与后端"}),
    frozenset({"计算机组成原理", "数据库系统"}),
    frozenset({"计算机组成原理", "分布式与后端"}),
    frozenset({"计算机网络", "分布式与后端"}),
    frozenset({"数字逻辑电路", "嵌入式系统"}),
    frozenset({"数字逻辑电路", "计算机组成原理"}),
    frozenset({"模拟电路", "嵌入式系统"}),
    frozenset({"模拟电路", "数字逻辑电路"}),
    frozenset({"模拟电路", "信号处理"}),
    frozenset({"嵌入式系统", "信号处理"}),
})

#: 同科单学科母子关系（仅用于同一学科大类内部路径兼容，严禁跨科混并）
_TRACK_UMBRELLAS: dict[str, frozenset[str]] = {
    "数学": frozenset({"数学", "高等数学", "线性代数", "概率统计", "离散数学", "运筹与建模"}),
    "英语": frozenset({"英语", "外语学习"}),
    "外语学习": frozenset({"外语学习", "英语", "日语"}),
    "电子": frozenset({"电子", "数字逻辑电路", "嵌入式系统", "模拟电路", "信号处理"}),
}

#: 精确/常见别名 → 标准规范学科名
_ALIAS_EXACT: dict[str, str] = {
    # 政治
    "政治": "政治",
    "考研政治": "政治",
    "政治马原": "政治",
    "马原": "政治",
    "马克思主义基本原理": "政治",
    "马克思主义哲学": "政治",
    "毛中特": "政治",
    "思修": "政治",
    "史纲": "政治",
    "中国近现代史纲要": "政治",
    "思想政治": "政治",
    "肖秀荣": "政治",
    # 英语
    "英语": "英语",
    "考研英语": "英语",
    "英语一": "英语",
    "英语二": "英语",
    "考研英语一": "英语",
    "考研英语二": "英语",
    "大学英语": "英语",
    "英文": "英语",
    "english": "英语",
    # 外语（通用“外语/外语学习”收拢至“英语”，独立小语种保持各自学科名）
    "外语": "英语",
    "外语学习": "英语",
    "日语": "日语",
    "法语": "法语",
    "德语": "德语",
    "韩语": "韩语",
    # 数学系列（保留纯“数学”兼容既有测试；高数/微积分/工程数学归一为“高等数学”）
    "数学": "数学",
    "高等数学": "高等数学",
    "高等工程数学": "高等数学",
    "高数": "高等数学",
    "微积分": "高等数学",
    "数学分析": "高等数学",
    "考研数学": "高等数学",
    "考研数学一": "高等数学",
    "考研数学二": "高等数学",
    "考研数学三": "高等数学",
    "数一": "高等数学",
    "数二": "高等数学",
    "数三": "高等数学",
    "线性代数": "线性代数",
    "线代": "线性代数",
    "概率论": "概率统计",
    "概率统计": "概率统计",
    "概率论与数理统计": "概率统计",
    "数理统计": "概率统计",
    "离散数学": "离散数学",
    "运筹学": "运筹与建模",
    "运筹与建模": "运筹与建模",
    "数学建模": "运筹与建模",
    "建模": "运筹与建模",
    "数据可视化": "数据可视化",
    "可视化": "数据可视化",
    "图表可视化": "数据可视化",
    # 408 / 计算机核心课
    "操作系统": "操作系统",
    "操作系统原理": "操作系统",
    "408操作系统": "操作系统",
    "os": "操作系统",
    "计算机组成原理": "计算机组成原理",
    "计算机组成": "计算机组成原理",
    "计组": "计算机组成原理",
    "408计组": "计算机组成原理",
    "coa": "计算机组成原理",
    "数据结构与算法": "数据结构与算法",
    "数据结构与核心算法": "数据结构与算法",
    "数据结构": "数据结构与算法",
    "408数据结构": "数据结构与算法",
    "算法与图论": "数据结构与算法",
    "算法": "数据结构与算法",
    "计算机网络": "计算机网络",
    "计网": "计算机网络",
    "408计网": "计算机网络",
    "数据库系统": "数据库系统",
    "数据库原理": "数据库系统",
    "数据库": "数据库系统",
    "数据库与缓存": "数据库系统",
    "mysql与redis": "数据库系统",
    "mysql": "数据库系统",
    "redis": "数据库系统",
    "缓存技术": "数据库系统",
    "缓存": "数据库系统",
    "分布式与后端": "分布式与后端",
    "后端工程": "分布式与后端",
    "后端架构": "分布式与后端",
    "后端开发": "分布式与后端",
    "后端": "分布式与后端",
    "分布式系统": "分布式与后端",
    "分布式": "分布式与后端",
    "消息队列": "分布式与后端",
    "微服务": "分布式与后端",
    "高并发": "分布式与后端",
    "编程语言": "编程语言",
    "编程语言机理": "编程语言",
    "计算机": "计算机科学",
    "计算机科学": "计算机科学",
    # 硬件、嵌入式与信号处理
    "数字逻辑电路": "数字逻辑电路",
    "数字电路": "数字逻辑电路",
    "数字逻辑": "数字逻辑电路",
    "数电": "数字逻辑电路",
    "嵌入式系统": "嵌入式系统",
    "嵌入式": "嵌入式系统",
    "嵌入式开发": "嵌入式系统",
    "电子与嵌入式": "嵌入式系统",
    "单片机": "嵌入式系统",
    "模拟电路": "模拟电路",
    "模拟电子": "模拟电路",
    "模拟电子技术": "模拟电路",
    "模电": "模拟电路",
    "信号调理": "模拟电路",
    "信号处理": "信号处理",
    "数字信号处理": "信号处理",
    "信号与系统": "信号处理",
    "信号采样": "信号处理",
    "信号采样网课": "信号处理",
    "物联网信号采样": "信号处理",
    "dsp": "信号处理",
    "电子": "电子",
    # 自然科学与社科
    "物理": "物理",
    "大学物理": "物理",
    "化学": "化学",
    "有机化学": "化学",
    "无机化学": "化学",
    "物理化学": "化学",
    "生物": "生物",
    "生物学": "生物与医学",
    "生物与医学": "生物与医学",
    "经管与金融": "经管与金融",
    "经管": "经管与金融",
    "经济学": "经管与金融",
    "金融": "经管与金融",
    "自动化": "自动化",
}

#: 学科名称正则别名（处理如“考研政治（马克思主义基本原理）”、“高等数学（微积分）”、“考研英语（英语二）”等复合全称）
_SUBJECT_LABEL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(?:考研)?政治|马原|马克思主义|毛中特|思修|史纲|近现代史纲要", re.I), "政治"),
    (re.compile(r"^(?:考研|大学)?英语|英语[一二12]", re.I), "英语"),
    (re.compile(r"高等数学|高等工程数学|微积分|考研数学|数[一二三123]$|^高数", re.I), "高等数学"),
    (re.compile(r"线性代数|^线代", re.I), "线性代数"),
    (re.compile(r"概率论|概率统计|数理统计", re.I), "概率统计"),
    (re.compile(r"离散数学", re.I), "离散数学"),
    (re.compile(r"运筹|数学建模|^建模$", re.I), "运筹与建模"),
    (re.compile(r"数据可视化|可视化|图表设计", re.I), "数据可视化"),
    (re.compile(r"(?:408)?操作系统", re.I), "操作系统"),
    (re.compile(r"(?:408)?(?:计算机组成|计组)", re.I), "计算机组成原理"),
    (re.compile(r"(?:408)?(?:数据结构|算法与图论)", re.I), "数据结构与算法"),
    (re.compile(r"(?:408)?(?:计算机网络|计网)", re.I), "计算机网络"),
    (re.compile(r"数据库|mysql|redis|缓存技术|缓存系统", re.I), "数据库系统"),
    (re.compile(r"后端(?:工程|架构|开发)?|分布式|微服务|消息队列|kafka|高并发", re.I), "分布式与后端"),
    (re.compile(r"数字逻辑|数字电路|^数电", re.I), "数字逻辑电路"),
    (re.compile(r"模拟电路|模拟电子|^模电", re.I), "模拟电路"),
    (re.compile(r"信号处理|信号与系统|信号采样|物联网信号|^dsp$", re.I), "信号处理"),
    (re.compile(r"嵌入式|单片机", re.I), "嵌入式系统"),
    (re.compile(r"编程语言", re.I), "编程语言"),
)

#: 细粒度文本/概念名推断规则（有序，精确消歧）
_TEXT_INFER_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(
        r"偏移圆|极坐标|极角|θ范围|二重积分|三重积分|换序|积分次序|上下限|左右边界|"
        r"傅里叶|微积分|泰勒|拉普拉斯|微分方程|中值定理|级数收敛|级数|收敛域|导数|极限|积分|"
        r"高数|高等数学|考研数学|数[一二三123]",
        re.I,
    ), "高等数学"),
    (re.compile(
        r"线性代数|线代|特征值|特征向量|矩阵|行列式|正交基|正交投影|基础解系|向量空间|相似对角化|二次型|施密特",
        re.I,
    ), "线性代数"),
    (re.compile(
        r"概率|贝叶斯|随机变量|正态分布|极大似然|假设检验|马尔可夫|大数定律|中心极限定理",
        re.I,
    ), "概率统计"),
    (re.compile(
        r"线性规划|(?<![A-Za-z])(?:LP|MIP)(?![A-Za-z])|整数规划|最优化|数学建模|网络优化|网络流|蒙特卡洛|层次分析",
        re.I,
    ), "运筹与建模"),
    (re.compile(
        r"离散数学|二元关系|命题逻辑|谓词|群论|等价关系|偏序|布尔格",
        re.I,
    ), "离散数学"),
    (re.compile(
        r"STM32|GPIO|DMA_CCR|BDTR|DTG|MOE|"
        r"(?<![A-Za-z])(?:PWM|IWDG|WWDG|EXTI|NVIC|SPI|I2C|UART|USART|ADC|DAC)(?![A-Za-z])|"
        r"TIM\d+|看门狗|互补输出|死区时间|开漏|推挽|寄存器|volatile|嵌入式|外设|FreeRTOS|单片机|MCU",
        re.I,
    ), "嵌入式系统"),
    (re.compile(
        r"Sallen-?Key|运放|运算放大器|差分放大|仪表放大|INA128|压摆率|共模抑制比|"
        r"(?<![A-Za-z])(?:CMRR|DNL|INL|LSB)(?![A-Za-z])|"
        r"波特图|截止频率|低通滤波|高通滤波|带通滤波|二阶有源|RC滤波|无失码|量化误差|模拟电路|模拟电子",
        re.I,
    ), "模拟电路"),
    (re.compile(
        r"卡诺图|布尔代数|德摩根|触发器|锁存器|状态机|(?<![A-Za-z])FSM(?![A-Za-z])|Moore|Mealy|"
        r"组合逻辑|时序约束|建立时间|保持时间|竞争.?冒险|格雷码|数字电路|数字逻辑",
        re.I,
    ), "数字逻辑电路"),
    (re.compile(
        r"虚拟内存|虚存|多级页表|页表|缺页|Belady|页面置换|(?<![A-Za-z])LRU(?![A-Za-z])|"
        r"改进型\s*CLOCK|(?<![A-Za-z])CLOCK(?![A-Za-z])|访问位|修改位|有效访问时间|(?<![A-Za-z])EAT(?![A-Za-z])|"
        r"(?<![A-Za-z])TLB(?![A-Za-z])|快表|物理地址|物理页框|物理内存|逻辑地址|"
        r"进程调度|进程状态|互斥同步|死锁|银行家算法|安全序列|信号量|临界区|操作系统|文件系统|磁盘调度",
        re.I,
    ), "操作系统"),
    (re.compile(
        r"计算机组成|计组|二维数组|行列遍历|Cache|脏位|Dirty\s*Bit|写回法?|写直达|"
        r"局部性原理|空间局部性|时间局部性|组相联|直接映射|全相联|块内偏移|主存地址|主存|"
        r"(?<![A-Za-z])DMA(?![A-Za-z])|周期窃取|程序中断|中断隐指令|中断向量|中断优先级|中断响应|总线仲裁|"
        r"流水线|指令系统|总线|微程序|寻址方式|定点数|浮点数|IEEE\s*754|补码|原码|反码",
        re.I,
    ), "计算机组成原理"),
    (re.compile(
        r"抗混叠|奈奎斯特|采样定理|数字信号处理|信号采样|(?<![A-Za-z])(?:FFT|DFT|FIR|IIR|DSP)(?![A-Za-z])|"
        r"混叠|频谱泄漏|窗函数|Z变换",
        re.I,
    ), "信号处理"),
    (re.compile(
        r"(?<![A-Za-z])(?:TCP|UDP|HTTP|HTTPS|IP|DNS|ARP|OSPF|BGP)(?![A-Za-z])|"
        r"CLOSE_WAIT|TIME_WAIT|拥塞控制|可靠传输|滑动窗口|慢启动|三次握手|四次挥手|路由协议|子网划分|计算机网络|计网",
        re.I,
    ), "计算机网络"),
    (re.compile(
        r"复合索引|联合索引|最左前缀|聚簇索引|回表|(?<![A-Za-z])(?:SQL|MySQL|InnoDB|Redis)(?![A-Za-z])|"
        r"MVCC|WAL|Buffer\s*Pool|缓存穿透|缓存击穿|缓存雪崩|布隆过滤器|事务\s*ACID|隔离级别|崩溃恢复|关系代数|数据库",
        re.I,
    ), "数据库系统"),
    (re.compile(
        r"(?<![A-Za-z])(?:Kafka|RabbitMQ|RocketMQ|gRPC|Raft|Paxos)(?![A-Za-z])|"
        r"消息队列|泄洪|削峰|背压|限流|令牌桶|漏桶|熔断|降级|分布式事务|分布式锁|一致性哈希|微服务|后端架构|后端工程",
        re.I,
    ), "分布式与后端"),
    (re.compile(
        r"数据结构|链表|栈|队列|哈希表|散列表|Dijkstra|迪杰斯特拉|Kruskal|Prim|AOV|拓扑排序|"
        r"最短路|(?<![A-Za-z])(?:BFS|DFS)(?![A-Za-z])|图的遍历|邻接表|邻接矩阵|二叉树|红黑树|"
        r"B\+?\s*树|B-?树|平衡树|AVL|哈夫曼|二分查找|动态规划|贪心|分治|堆排序|快排|归并排序",
        re.I,
    ), "数据结构与算法"),
    (re.compile(
        r"vptr|vtable|虚函数|多态|封装|继承|SOLID|面向对象|RAII|智能指针|asyncio|协程|生成器|装饰器|指针内存|编程语言",
        re.I,
    ), "编程语言"),
    (re.compile(
        r"政治|马原|马克思主义|毛中特|思修|史纲|近代史|辩证法|辩证否定|扬弃|"
        r"主要矛盾|次要矛盾|基本矛盾|阶级矛盾|社会矛盾|矛盾的普遍性|矛盾的特殊性|矛盾关系|矛盾论|对立统一|"
        r"唯物论|唯物辩证|两点论|重点论|政经|剩余价值|肖秀荣",
        re.I,
    ), "政治"),
    (re.compile(
        r"英语|英文|阅读理解|长难句|主谓宾|句法骨架|剥离修饰|同义替换|完形填空|主旨题|指代回溯|"
        r"定语从句|状语从句|倒装句|虚拟语气|非谓语|雅思|托福|CET-?[46]|四级|六级|英文写作|外语学习|英语词汇|英语语法",
        re.I,
    ), "英语"),
    (re.compile(
        r"日语|假名|五段动词|一段动词|て形|助词|JLPT|N[1-5]\b",
        re.I,
    ), "日语"),
    (re.compile(
        r"法语|德语|西班牙语|韩语",
        re.I,
    ), "外语学习"),
    (re.compile(
        r"物理(?!地址|页|块|内存|层|化学)|力学|电磁|麦克斯韦|热力学|光学|量子|相对论|牛顿|拉格朗日|哈密顿|简谐振动",
        re.I,
    ), "物理"),
    (re.compile(
        r"有机化学|无机化学|物理化学|化学反应|分子轨道|电化学|化学键|酸碱平衡",
        re.I,
    ), "化学"),
    (re.compile(
        r"生物学|细胞|基因|DNA|RNA|蛋白质|代谢|免疫|神经科学|解剖|生理|下丘脑",
        re.I,
    ), "生物与医学"),
    (re.compile(
        r"热力图|箱线图|小提琴图|散点图|直方图|密度图|柱状图|条形图|折线图|面积图|饼图|环形图|雷达图|平行坐标|蜂群图|"
        r"桑基图|词云图|相关性热力图|数据可视化|可视化|matplotlib|seaborn|plotly",
        re.I,
    ), "数据可视化"),
    (re.compile(
        r"经济学|宏观经济|微观经济|供需|边际效用|博弈论|金融|会计|资产定价|货币政策",
        re.I,
    ), "经管与金融"),
)

_SUBJECT_FAMILY_MAP: dict[str, str] = {
    "数学": "math",
    "高等数学": "math",
    "高等工程数学": "math",
    "线性代数": "math",
    "概率统计": "math",
    "概率论": "math",
    "离散数学": "math",
    "运筹与建模": "math",
    "数据可视化": "cs",
    "物理": "physics",
    "化学": "chem",
    "生物": "bio",
    "生物与医学": "bio",
    "经管与金融": "econ",
    "外语学习": "lang",
    "英语": "lang",
    "日语": "lang",
    "政治": "politics",
    "计算机科学": "cs",
    "计算机组成原理": "cs",
    "操作系统": "cs",
    "计算机网络": "cs",
    "数据库系统": "cs",
    "分布式与后端": "cs",
    "数据结构与算法": "cs",
    "算法与图论": "cs",
    "编程语言": "cs",
    "编程语言机理": "cs",
    "数字逻辑电路": "ee",
    "模拟电路": "ee",
    "信号处理": "ee",
    "嵌入式系统": "ee",
    "电子": "ee",
    "自动化": "control",
}


def is_generic_subject(raw: str | None) -> bool:
    s = str(raw or "").strip()
    if not s:
        return True
    if s in GENERIC_SUBJECTS or s.casefold() in GENERIC_SUBJECTS:
        return True
    return bool(_NON_DISCIPLINE_SUBJ_RE.search(s))


def is_composite_subject(raw: str | None) -> bool:
    s = str(raw or "").strip()
    if not s or s in _INTRINSIC_WITH_SUBJECTS:
        return False
    # 括号内副标题不算多科复合（如“考研政治（马克思主义基本原理）”）
    head = _TRAILING_PAREN_RE.sub("", s).strip()
    if not head or head in _INTRINSIC_WITH_SUBJECTS:
        return False
    return bool(_COMPOSITE_SEP_RE.search(head))


def normalize_subject_label(raw_subject: str | None) -> str:
    """将显式学科标签归一为标准规范学科名；泛化容器/复合多科返回空串。"""
    s = re.sub(r"本地内置讲义合集[：:]?.*", "", str(raw_subject or "")).strip()
    s = re.sub(r"[\u3000\s]+", " ", s).strip()
    if not s or is_generic_subject(s) or is_composite_subject(s):
        return ""
    low = s.casefold()
    if low in _ALIAS_EXACT:
        return _ALIAS_EXACT[low]
    for pat, canon in _SUBJECT_LABEL_PATTERNS:
        if pat.search(s):
            return canon
    stripped = _TRAILING_PAREN_RE.sub("", s).strip()
    stripped = _EXAM_PREFIX_RE.sub("", stripped).strip()
    if not stripped or is_generic_subject(stripped):
        return ""
    if stripped.casefold() in _ALIAS_EXACT:
        return _ALIAS_EXACT[stripped.casefold()]
    for pat, canon in _SUBJECT_LABEL_PATTERNS:
        if pat.search(stripped):
            return canon
    return stripped[:16]


def infer_subject_from_text(text: str | None) -> str:
    """零 LLM 从概念名/标题/短文本精确推断标准学科名。"""
    s = str(text or "").strip()
    if not s:
        return ""
    for pat, canon in _TEXT_INFER_RULES:
        if pat.search(s):
            return canon
    return ""


def normalize_subject(
    raw_subject: str | None,
    concept_name: str = "",
    *,
    note_path: str = "",
    session_hint: str = "",
) -> str:
    """三阶统一学科归一化：
    1) 显式有效学科标签归一化（剥离括号副标题与考试前缀、合并别名）；
    2) 概念名细粒度关键词推断（自动补齐 subject=None 或泛化容器概念）；
    3) 关联笔记首层目录推断（跳过通用/内部目录），必要时回退会话主题提示。
    无法归科时返回空串。
    """
    lbl = normalize_subject_label(raw_subject)
    if lbl:
        return lbl
    if concept_name:
        inferred = infer_subject_from_text(concept_name)
        if inferred:
            return inferred
    np_clean = str(note_path or "").strip().replace("\\", "/").lstrip("/")
    if "/" in np_clean:
        folder0 = np_clean.split("/", 1)[0].strip()
        if folder0 and folder0 not in _NON_SUBJECT_FOLDERS and folder0.casefold() not in _NON_SUBJECT_FOLDERS:
            # 剥离导入笔记库常见根目录容器后缀（如「建模知识库」→「建模」→「运筹与建模」，「可视化知识库」→「数据可视化」）
            folder_core = re.sub(r"(?:知识库|笔记库|资料库|专题库)$", "", folder0).strip() or folder0
            f_lbl = (
                normalize_subject_label(folder0)
                or normalize_subject_label(folder_core)
                or infer_subject_from_text(folder_core)
            )
            if f_lbl:
                return f_lbl
    if session_hint:
        s_lbl = infer_subject_from_text(session_hint) or normalize_subject_label(session_hint)
        if s_lbl:
            return s_lbl
    return ""


def subject_family(canon_subject: str | None) -> str:
    d = normalize_subject_label(canon_subject) or str(canon_subject or "").strip()
    if not d:
        return ""
    if d in _SUBJECT_FAMILY_MAP:
        return _SUBJECT_FAMILY_MAP[d]
    if any(k in d for k in ("数学", "代数", "微积分", "泛函", "几何", "概率", "统计")):
        return "math"
    if any(k in d for k in ("物理", "力学", "电磁", "热力学")):
        return "physics"
    if any(k in d for k in ("政治", "马原", "毛中特", "思修", "史纲", "辩证")):
        return "politics"
    if any(k in d for k in ("外语", "日语", "英语", "法语", "德语", "韩语", "语言")):
        return "lang"
    if any(k in d for k in ("化学", "分子", "反应")):
        return "chem"
    if any(k in d for k in ("生物", "医学", "细胞", "基因")):
        return "bio"
    if any(k in d for k in ("经济", "金融", "会计", "管理")):
        return "econ"
    if any(k in d for k in ("嵌入", "电路", "电子", "硬件", "芯片", "单片机", "信号", "采样")):
        return "ee"
    if any(k in d for k in ("计算机", "算法", "编程", "系统", "网络", "数据库", "软件", "后端", "分布式", "缓存")):
        return "cs"
    return d.casefold()


def are_subjects_same_track(subj_a: str | None, subj_b: str | None) -> bool:
    """严格判定两个学科是否可归入同一条学习路径轨道（绝不允许跨科或泛化容器粘连）。"""
    ca = normalize_subject_label(subj_a)
    cb = normalize_subject_label(subj_b)
    if not ca or not cb:
        return False
    if ca.casefold() == cb.casefold():
        return True
    if ca in _TRACK_UMBRELLAS and cb in _TRACK_UMBRELLAS[ca]:
        return True
    if cb in _TRACK_UMBRELLAS and ca in _TRACK_UMBRELLAS[cb]:
        return True
    return False


def are_subjects_prereq_compatible(subj_a: str | None, subj_b: str | None) -> bool:
    """判定单条路径内的前置链遍历是否兼容：同科轨道 + 硬件底层直连（数电 ↔ 嵌入式）。"""
    if are_subjects_same_track(subj_a, subj_b):
        return True
    ca = normalize_subject_label(subj_a)
    cb = normalize_subject_label(subj_b)
    if not ca or not cb:
        return False
    return frozenset({ca, cb}) == frozenset({"数字逻辑电路", "嵌入式系统"})


def are_subjects_cross_insight_allowed(subj_a: str | None, subj_b: str | None) -> bool:
    """判定两学科是否构成有效的跨学科/跨抽象层同构观察配对。"""
    ca = normalize_subject_label(subj_a)
    cb = normalize_subject_label(subj_b)
    if not ca or not cb or ca.casefold() == cb.casefold():
        return False
    if frozenset({ca, cb}) in ALLOWED_CROSS_LAYER_PAIRS:
        return True
    fa = subject_family(ca)
    fb = subject_family(cb)
    return bool(fa and fb and fa != fb)
