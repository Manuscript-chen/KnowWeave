"""零 Token 级联多库路由与知识库推荐深模块（TF-IDF + HippoRAG C++17 PPR + 惰性 CRCS FTS5 验证）。"""
from __future__ import annotations

import logging
import math
import re
from collections import Counter
from typing import Any

from .. import config, db
from . import kb as _kb_mod

log = logging.getLogger("kw.rag.recommender")

list_kbs = _kb_mod.list_kbs
list_documents = _kb_mod.list_documents
_QUESTION_WORDS = _kb_mod._QUESTION_WORDS
_bm25 = _kb_mod._bm25
_placeholders = _kb_mod._placeholders
_query_terms = _kb_mod._query_terms
_is_isolated_vault_source = _kb_mod._is_isolated_vault_source
_vault_store = _kb_mod._vault_store

# ------------------------------------------------------------------ 零 Token 级联多库路由引擎
# Stage 1 (sub-5ms): 信息量门控 + 丰富会话状态（Logic DAG / Seeds / Summary / 去噪历史）
#                    + BM25F/领域同义消歧 + 知识网 C++17 PPR 聚合（HippoRAG）+ 语料 IDF 稀疏路由
# Stage 2 (惰性触发): 仅在 search 模式或 Stage 1 置信度不足（如深正文冷门定理、全新自定义学科库）时
#                    才触发语料规模归一化 CRCS FTS5 正文验证；彻底废弃 mock_embed 假语义质心。
_DOMAIN_HINTS: list[tuple[tuple[str, ...], tuple[str, ...]]] = [
    (("高数", "微积分", "泰勒展开", "余项", "麦克劳林", "吉布斯现象", "傅里叶级数", "正交基", "换元积分"),
     ("高等数学与工程数学", "数学分析教材与讲义库")),
    (("线代", "若尔当标准型", "广义特征空间", "奇异值分解", "pca", "主成分分析"),
     ("高等代数与线性代数", "数学建模算法与最优化")),
    (("计网", "2msl", "三次握手", "四次挥手", "滑动窗口", "拥塞控制"),
     ("计算机系核心教材库",)),
    (("os", "银行家算法", "缺页中断", "页表", "tlb", "virtual memory", "paging", "deadlock", "进程调度", "调度算法"),
     ("操作系统与编译原理扩展库", "计算机系核心教材库")),
    (("计组", "五级流水线", "数据冒险", "伪共享", "mesi"),
     ("计算机组成原理与体系结构教材库",)),
    (("数模", "国赛", "拉格朗日乘子", "kkt", "熵权法", "topsis", "模拟退火"),
     ("数学建模算法与最优化库",)),
    (("red-black", "红黑树", "avl", "bst", "binary tree", "heap", "dijkstra", "shortest path"),
     ("数据结构专项教材库", "数据结构与核心算法知识库", "oi-wiki 算法精讲：图论")),
    (("bayes", "central limit theorem", "mle", "normal distribution", "markov"),
     ("概率论与数理统计教材库",)),
    (("normal subgroup", "normal subgroups", "sylow", "galois", "group theory", "principal ideal", "主理想整环", "唯一分解整环"),
     ("抽象代数与群论教材库",)),
    (("uart", "dma", "exti", "nvic", "gpio", "stm32", "rtos", "pwm", "spi", "i2c"),
     ("数字电路与嵌入式开发知识库", "英文嵌入式学习路线", "中文数字逻辑")),
    (("0-1背包", "0-1 背包", "背包", "区间dp", "区间 dp", "树形dp", "状态压缩", "状态转移方程", "dp"),
     ("oi-wiki 算法精讲：动态规划", "数据结构与核心算法")),
    (("热力学熵", "玻尔兹曼熵", "麦克斯韦", "薛定谔", "拉格朗日力学", "哈密顿力学"),
     ("物理系核心教材与四大力学库", "高中物理")),
    (("信息熵", "香农熵", "香农信息熵"),
     ("我的笔记知识库", "机器学习理论与现代密码学")),
    (("可变默认参数", "浅拷贝", "深拷贝", "生成器", "装饰器", "自由线程", "无gil", "gil"),
     ("c/c++、python 与 sql 实战", "计算机系核心教材库")),
    (("最左前缀", "复合索引", "间隙锁", "快照读", "幻读", "mvcc", "回表", "innodb", "b+树", "b+ 树"),
     ("数据库系统与sql教材库", "c/c++、python 与 sql 实战")),
    (("python", "think python", "pip", "切片", "列表推导", "装饰器", "生成器", "迭代器", "gil"),
     ("python", "c/c++、python", "think python", "open data structures python")),
    (("c++", "c语言", "指针", "引用", "raii", "stl", "虚函数", "rust", "所有权", "生命周期", "java", "jvm"),
     ("c/c++", "python 与 sql", "数据结构专项")),
    (("计算机科学", "计算机核心", "计科", "计算机基础", "存储程序", "抽象层次", "408"),
     ("计算机系核心", "组成原理与体系结构", "操作系统与编译原理", "数据结构专项", "数据库系统与sql")),
    (("计算机网络", "计网", "tcp", "udp", "http", "https", "socket", "ip协议", "路由", "拥塞控制", "time_wait", "dns", "arp", "三次握手", "四次挥手"),
     ("计算机系核心", "computer networks")),
    (("数据库", "mysql", "sql", "mvcc", "aries", "wal", "b+树", "b+tree", "2pl", "范式", "bcnf", "3nf", "事务", "锁", "索引", "查询优化", "innodb", "redis", "join", "回表", "覆盖索引"),
     ("数据库系统与sql", "c/c++、python 与 sql", "计算机系核心")),
    (("数据结构", "链表", "二叉树", "avl", "红黑树", "跳表", "线段树", "树状数组", "并查集", "堆排序", "快排", "归并排序", "哈希表", "单调栈", "单调队列", "摊还", "kmp", "trie", "b树"),
     ("数据结构专项", "数据结构与核心算法", "计算机系核心")),
    (("动态规划", "背包", "区间dp", "树形dp", "状压dp", "lis", "lcs", "贪心", "分治", "回溯", "二分查找", "tarjan", "dijkstra", "kruskal", "prim", "floyd", "spfa"),
     ("oi-wiki 算法精讲", "数据结构专项", "数据结构与核心算法", "计算机系核心")),
    (("离散数学", "命题逻辑", "谓词", "偏序", "哈斯", "hasse", "布尔代数", "cantor", "可数", "等价关系", "欧拉定理", "rsa", "同余", "数论", "证明之书"),
     ("离散数学专项", "oi-wiki 数学")),
    (("操作系统", "进程", "线程", "死锁", "虚拟内存", "页表", "tlb", "调度", "mlfq", "cfs", "信号量", "条件变量", "文件系统", "xv6", "ostep", "编译原理", "编译器", "解释器", "词法", "语法分析", "ast", "pratt", "lr(1)", "ll(1)", "左递归", "垃圾回收", "gc", "字节码"),
     ("操作系统与编译原理", "计算机系核心")),
    (("组成原理", "计组", "体系结构", "流水线", "冒险", "前递", "cache", "mesi", "risc-v", "riscv", "汇编", "补码", "ieee 754", "dma", "中断", "alu", "总线"),
     ("组成原理与体系结构", "数字逻辑", "数字电路")),
    (("计算理论", "形式语言", "自动机", "dfa", "nfa", "cfg", "pda", "图灵机", "停机问题", "rice", "np完全", "np-complete", "sat", "归约", "泵引理", "chomsky"),
     ("计算理论与形式语言",)),
    (("机器学习", "深度学习", "神经网络", "transformer", "注意力", "cnn", "rnn", "lstm", "vc维", "pac", "核方法", "svm", "反向传播", "动手学深度学习", "d2l", "密码学", "aes", "ind-cpa", "diffie-hellman", "ecc", "tls", "sha-256", "数字签名", "加密"),
     ("机器学习理论与现代密码学", "数学建模算法与最优化")),
    (("实变函数", "实变", "泛函分析", "泛函", "测度论", "测度", "lebesgue", "勒贝格", "fatou", "控制收敛", "banach", "hilbert", "hahn-banach", "闭图像", "开映射", "一致有界", "弱收敛", "紧算子", "riesz", "cantor集", "vitali"),
     ("实变函数与泛函分析",)),
    (("抽象代数", "近世代数", "群论", "正规子群", "商群", "sylow", "lagrange", "burnside", "群作用", "环论", "理想", "pid", "ufd", "galois", "伽罗瓦", "域扩张", "有限域"),
     ("抽象代数与群论",)),
    (("图论", "组合数学", "欧拉回路", "哈密顿", "平面图", "kuratowski", "hall", "konig", "最大流", "最小割", "menger", "ramsey", "turan", "mantel", "着色", "五色定理", "cayley", "prufer", "生成函数", "catalan", "错排", "polya"),
     ("图论与组合数学", "oi-wiki 算法精讲：图论")),
    (("数学分析", "微积分", "确界", "柯西", "cauchy", "一致收敛", "一致连续", "dini", "stolz", "泰勒", "中值定理", "darboux", "隐函数", "stokes", "格林公式", "散度定理", "傅里叶", "反常积分", "重积分"),
     ("数学分析教材与讲义库", "高等数学与工程数学")),
    (("高等代数", "线性代数", "线代", "矩阵", "行列式", "特征值", "jordan", "若尔当", "极小多项式", "谱定理", "正定", "二次型", "svd", "奇异值", "正交", "最小二乘", "子空间", "相似", "合同", "sylvester"),
     ("高等代数与线性代数", "oi-wiki 数学")),
    (("复变函数", "复变", "全纯", "解析函数", "留数", "laurent", "rouche", "保角", "常微分方程", "偏微分方程", "微分方程", "ode", "pde", "picard", "lyapunov", "热传导", "波动方程", "laplace", "格林函数", "sturm-liouville"),
     ("复变函数与微分方程",)),
    (("概率论", "数理统计", "概率", "统计", "期望", "方差", "正态分布", "泊松", "贝叶斯", "bayes", "大数定律", "中心极限定理", "clt", "极大似然", "mle", "假设检验", "卡方", "马尔可夫", "markov", "chernoff", "hoeffding", "cramer-rao"),
     ("概率论与数理统计",)),
    (("拓扑学", "点集拓扑", "代数拓扑", "拓扑", "同胚", "紧致", "连通", "hausdorff", "tychonoff", "urysohn", "基本群", "同伦", "覆叠", "微分几何", "流形", "曲率", "frenet", "gauss-bonnet", "绝妙定理", "测地线"),
     ("拓扑学与微分几何",)),
    (("数值分析", "计算方法", "插值", "龙格", "runge", "样条", "数值积分", "高斯求积", "牛顿法", "共轭梯度", "条件数", "runge-kutta", "cholesky", "qr分解", "浮点误差"),
     ("数值分析与计算方法",)),
    (("数学建模", "数模", "凸优化", "最优化", "kkt", "拉格朗日对偶", "slater", "线性规划", "整数规划", "单纯形", "分支定界", "ahp", "层次分析", "熵权", "topsis", "模拟退火", "遗传算法", "时间序列", "arima", "sir", "pareto", "lasso"),
     ("数学建模算法与最优化",)),
    (("物理", "力学", "理论力学", "电动力学", "热力学", "统计物理", "量子力学", "拉格朗日", "哈密顿", "诺特", "麦克斯韦", "电磁", "配分函数", "系综", "薛定谔", "不确定性", "波函数", "微扰", "相对论"),
     ("物理系核心教材", "高中物理")),
    (("嵌入式", "stm32", "verilog", "fpga", "数字逻辑", "数字电路", "逻辑门", "触发器", "计数器", "卡诺图", "i2c", "spi", "uart", "pwm", "adc"),
     ("数字电路与嵌入式", "中文数字逻辑", "英文嵌入式", "kuphaldt")),
]

# 续聊 / 回指 / 纯寒暄短句门控：命中时在自动推荐模式下自动继承当前会话主题，绝不拿口语搜正文
_CONTINUATION_RE = re.compile(
    r"^(?:我们)?(?:继续|接着讲|接着说|下一步|下一节|下一个|往下讲|展开讲讲|再讲讲|再讲细一点|讲细一点|讲慢一点|慢一点|"
    r"举个例子|举个反例|给个例子|再举个例子|为什么|为什么呢|怎么理解|没听懂|不太懂|还是不懂|不懂|卡住了|"
    r"好的|好哒|好吧|行|明白|明白了|懂了|收到|嗯|嗯嗯|哦|谢谢|感谢|辛苦了|可以|没问题|对|是的|没错|"
    r"你好|您好|嗨|哈喽|早上好|下午好|晚上好|在吗|测试|test|hi|hello|hey|ok|okay|yes|no|continue|next|"
    r"再给我出一题|出一道题|来道题|做题|刷题|考考我|现在呢|然后呢|还有吗|还有呢|总结一下|复盘一下|换个方式讲|"
    r"这里为什么报错|哪里错了|帮我看看|帮我改改|怎么改|怎么写|好的，?继续吧|没听懂，?慢一点|哈哈+)"
    r"[!！。.,，?？~～\s]*$",
    re.I,
)

_ENG_REC_STOPWORDS = {
    "the", "and", "or", "not", "near", "for", "with", "from", "what", "how", "why", "who", "when", "where",
    "this", "that", "these", "those", "are", "was", "were", "been", "being", "have", "has", "had", "does",
    "did", "can", "could", "will", "would", "should", "may", "might", "must", "into", "onto", "over", "under",
    "about", "between", "through", "using", "based", "open", "book", "notes", "edition", "vol", "part", "chapter",
    "introduction", "fundamentals", "principles", "guide", "course", "lecture", "lectures", "problem", "problems",
    "file", "line", "return", "print", "self", "none", "true", "false", "else", "elif", "while", "break",
    "continue", "class", "error", "traceback", "most", "recent", "call", "last", "main", "test", "hello", "world",
    "item", "list", "dict", "data", "value", "name", "type", "code", "void", "int", "char", "float", "double",
    "bool", "const", "auto", "public", "private", "select", "table", "explain", "work", "configure", "first",
    "second", "third", "basic", "basics", "modern", "applied", "elementary", "advanced", "complete", "short",
    "study", "learn", "learning", "text", "pages", "pdf", "md", "txt", "theorem", "theorems", "lemma",
    "method", "methods", "example", "examples", "question", "answer", "please", "help", "show", "give",
    "difference", "compare", "rebalancing", "miss", "interrupt", "equation",
}

_REC_STOP_TERMS = _ENG_REC_STOPWORDS | {
    "定理", "原理", "概念", "基础", "核心", "证明", "方法", "问题", "区别", "什么", "如何", "怎么",
    "推导", "讲解", "分析", "系统", "结构", "理论", "应用", "学习", "课程", "教材", "知识", "资料",
    "帮我", "一下", "这个", "那个", "哪些", "为什么", "是否", "可以", "关于", "搜索", "内容", "范围",
    "请问", "讲讲", "介绍", "出发", "掌握", "前置", "循序渐进", "理解", "总结", "入门", "专题", "精讲",
    "讲义", "笔记", "教程", "实战", "全书", "经典", "开源", "专项", "扩展", "教材库", "知识库", "资料库",
    "计算", "技术", "科学", "设计", "工程", "模型", "实现", "处理", "管理", "使用", "进行", "通过",
    "我们", "你们", "他们", "继续", "我们继续", "接着", "下一步", "下一节", "例子", "反例", "展开",
    "细一点", "慢一点", "快一点", "听懂", "没听懂", "明白", "知道", "看看", "桌面", "文件", "现在",
    "今天", "明天", "昨天", "中午", "天气", "不错", "你好", "谢谢", "好的", "报错", "出错", "代码",
    "函数", "变量", "联系", "意思", "作用", "意义", "步骤", "过程", "结果", "简单", "复杂", "容易",
    "困难", "详细", "深入", "直观", "具体", "实际", "常用", "常见", "基本", "完整", "主要", "重要",
    "关键", "相关", "对应", "不同", "相同", "如果", "但是", "因为", "所以", "或者", "以及", "并且",
    "然后", "而且", "就是", "还是", "已经", "正在", "需要", "应该", "希望", "这里", "那里", "刚才",
    "之前", "之后", "上面", "下面", "里面", "外面", "一点", "一些", "一个", "两个", "几个", "一种",
    "怎样", "哪里", "多少", "请帮", "请你", "给我", "带我", "教我", "告诉", "解释", "说明", "演示",
    "模拟", "比较", "对比", "求解", "验证", "检查", "修改", "优化", "调试", "运行", "查询", "查看",
    "阅读", "精读", "梳理", "整理", "回顾", "复习", "巩固", "练习", "出题", "顺便", "问下", "讨论",
    "聊聊", "说说", "谈谈", "想想", "哈哈", "哈哈哈", "好听", "起名", "询问", "可搜索", "牛肉面",
    "红烧肉", "角度", "同构", "导致", "发生", "影响", "机制", "特性", "特点", "条件", "性质", "公式",
    "方程", "算法", "思想",
}

_BOILERPLATE_STRIP_RE = re.compile(
    r"(?:从我已经掌握的前置概念出发|带我循序渐进理解|请从底层数学与结构同构的角度|为我深度串讲|"
    r"请先联网搜索并精读一条(?:可靠文档页面|官方)?文档|请帮我|帮我|请问你能|请你给我|请你|请问|"
    r"介绍一下|讲讲|讲解一下|循序渐进|结合我的|根据我的|搜索到哪些内容|有哪些内容|能搜索到哪些|"
    r"你能看到我的桌面(?:上的文件)?吗|顺便讲一下|顺便问一下|再讲细一点|举个例子|我们继续)"
)

_NEGATION_CLAUSE_RE = re.compile(r"(?:不是|不要|别讲|非)[^，。,.;；\n]{1,18}[，,、\s]+")

# 代码片段 / 堆栈报错语言识别器（0 token）
_CODE_SIGNALS: list[tuple[re.Pattern, list[str]]] = [
    (re.compile(r"(?:Traceback \(most recent call last\)|def\s+\w+\s*\(|import\s+\w+|elif\s+|__init__|KeyError|TypeError|IndexError|AttributeError|NameError|pytest)", re.I), ["python"]),
    (re.compile(r"(?:std::|#include\s*<|unique_ptr|shared_ptr|nullptr|malloc\s*\(|sizeof\s*\(|template\s*<|struct\s+\w+\s*\{)", re.I), ["c++", "指针"]),
    (re.compile(r"(?:\bSELECT\b[\s\S]{1,120}\bFROM\b|\bCREATE\s+TABLE\b|\bINNER\s+JOIN\b|\bLEFT\s+JOIN\b|\bGROUP\s+BY\b|\bEXPLAIN\s+(?:ANALYZE\s+)?(?:SELECT|QUERY)\b|\bPRIMARY\s+KEY\b)", re.I), ["sql", "数据库"]),
    (re.compile(r"(?:\bmodule\s+\w+|\balways\s*@\s*\(|\bposedge\b|\bnegedge\b|\breg\s*\[|\bwire\s*\[|HAL_GPIO|RCC_APB|NVIC_|EXTI_|TIM\d->)", re.I), ["嵌入式", "verilog", "数字逻辑"]),
]

# 多义缩写上下文消歧（如 PID 控制器 vs 抽象代数主理想整环 PID）
_DISAMBIG_HINTS: list[tuple[str, re.Pattern, tuple[str, ...], tuple[str, ...]]] = [
    (
        "pid",
        re.compile(r"控制|调参|整定|超调|闭环|反馈|电机|稳态|pwm|stm32|传感器|无人机|误差|比例|微分|积分控制", re.I),
        ("我的笔记", "数字电路与嵌入式", "物理系核心教材"),
        ("抽象代数与群论",),
    ),
    (
        "pid",
        re.compile(r"整环|理想|环论|ufd|群论|代数|素元|唯一分解|欧几里得整环|代数结构|principal ideal", re.I),
        ("抽象代数与群论",),
        ("我的笔记",),
    ),
]

_CENTROID_CACHE: dict[str, Any] = {"sig": None, "state": None}


def invalidate_router_cache() -> None:
    """清空多库路由内存缓存（KB/文档/概念变动时可主动触发，常规查询也会按签名自动失效）。"""
    _CENTROID_CACHE["sig"] = None
    _CENTROID_CACHE["state"] = None


def _strip_kb_suffix(s: str) -> str:
    return re.sub(r"(?:专项教材库|教材与讲义库|教材库|知识库|扩展库|讲义库|资料库|库)$", "", (s or "").strip()).strip().lower()


_ZH_FUNC_CHARS = frozenset("的了在是和与为有这那一不中对于将把被使从以由到可能会议要就都也还但而且或并很更最该各其之于及等让给按向往")


def _tokenize_for_tfidf(text: str, vocab: list[str]) -> list[str]:
    low = str(text or "").lower()
    toks: list[str] = []
    for m in re.findall(r"[a-z][a-z0-9_+#\-]{1,24}", low):
        t = m.strip("-")
        if len(t) >= 2 and t not in _ENG_REC_STOPWORDS:
            toks.append(t)
    for v in vocab:
        if v in low and not re.fullmatch(r"[a-z0-9_]+", v):
            toks.append(v)
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", low):
        if len(seg) <= 4 and seg not in _REC_STOP_TERMS:
            toks.append(seg)
        for i in range(len(seg) - 1):
            bg = seg[i : i + 2]
            if bg not in _REC_STOP_TERMS:
                toks.append(bg)
        # 3 字中文特征串（跳过虚词首尾）：让未硬编码的新学科专词（如「外消旋」「华法林」「瓦尔登」）在任意库规模下均可自动发现
        if len(seg) >= 3:
            for i in range(len(seg) - 2):
                tg = seg[i : i + 3]
                if tg[0] not in _ZH_FUNC_CHARS and tg[-1] not in _ZH_FUNC_CHARS and tg not in _REC_STOP_TERMS:
                    toks.append(tg)
    return toks


def _build_router_cache(kbs: list[dict], doc_titles_by_kb: dict[str, list[str]]) -> dict[str, Any]:
    """构建并缓存零 Token 级联路由索引：概念→库映射、语料动态词表、无监督语料 IDF 稀疏画像。"""
    try:
        c_cnt_row = db.q1("SELECT COUNT(*) AS c FROM concepts WHERE kind='concept'")
        l_cnt_row = db.q1("SELECT COUNT(*) AS c FROM concept_links")
        c_total = int((c_cnt_row or {}).get("c") or 0)
        l_total = int((l_cnt_row or {}).get("c") or 0)
    except Exception:  # noqa: BLE001
        c_total, l_total = 0, 0

    sig = (
        str(config.db_path()),
        len(kbs),
        sum(int(k.get("chunk_count") or 0) for k in kbs),
        sum(int(k.get("doc_count") or 0) for k in kbs),
        c_total,
        l_total,
    )
    if _CENTROID_CACHE["sig"] == sig and _CENTROID_CACHE["state"] is not None:
        return _CENTROID_CACHE["state"]

    # 1. 自动建立 知识网概念 -> 知识库 映射（零手工维护，自动适配自定义库）
    try:
        concepts = db.q("SELECT id, name, subject FROM concepts WHERE kind='concept'")
    except Exception:  # noqa: BLE001
        concepts = []
    concept_by_id = {c["id"]: c for c in concepts}
    concept_to_kbs: dict[str, list[str]] = {}
    kb_concept_counts: Counter = Counter()

    kb_norms = [(k["id"], (k.get("name") or "").strip().lower(), _strip_kb_suffix(k.get("name") or "")) for k in kbs]
    for c in concepts:
        subj = (c.get("subject") or "").strip().lower()
        subj_s = _strip_kb_suffix(subj)
        matched_kids: list[str] = []
        if subj:
            for kid, kn, ks in kb_norms:
                if subj == kn or subj == ks or (len(subj) >= 4 and (kn.startswith(subj) or (len(ks) >= 4 and subj.startswith(ks)))):
                    matched_kids.append(kid)
                elif subj_s and len(subj_s) >= 4 and (subj_s == ks or ks.startswith(subj_s) or subj_s.startswith(ks)):
                    matched_kids.append(kid)
        if not matched_kids:
            cn = (c.get("name") or "").strip().lower()
            if len(cn) >= 2:
                for k in kbs:
                    dts = doc_titles_by_kb.get(k["id"], [])
                    if any(cn in dt.lower() for dt in dts):
                        matched_kids.append(k["id"])
        matched_kids = list(dict.fromkeys(matched_kids))
        if matched_kids:
            concept_to_kbs[c["id"]] = matched_kids
            for kid in matched_kids:
                kb_concept_counts[kid] += 1

    # 2. 动态词表：领域词典 + 库名/简介/文档标题 + 抽样 Markdown 标题 + 知识网概念名
    vocab_set: set[str] = set()
    for triggers, _ in _DOMAIN_HINTS:
        for tr in triggers:
            tl = tr.lower()
            if len(tl) >= 2 and tl not in _REC_STOP_TERMS:
                vocab_set.add(tl)

    split_re = re.compile(r"[\s·：:，,。、/\\()（）【】《》\-—+&与和及的]+")
    chunk_samples_by_kb: dict[str, list[str]] = {}
    for k in kbs:
        kid = k["id"]
        c_rows = db.q("SELECT text FROM chunks WHERE kb_id=? LIMIT 40", (kid,))
        samples = [str(r.get("text") or "")[:360] for r in c_rows]
        chunk_samples_by_kb[kid] = samples

        texts = [str(k.get("name") or ""), str(k.get("description") or "")] + doc_titles_by_kb.get(kid, [])[:20]
        for stxt in samples[:20]:
            for m_hd in re.findall(r"(?:^|\n)#{1,3}\s+([^\n]{2,36})", stxt):
                texts.append(m_hd)
        for txt in texts:
            for seg in split_re.split(txt):
                s = seg.strip().lower()
                if 2 <= len(s) <= 14 and s not in _REC_STOP_TERMS and not s.isdigit():
                    s_trim = _strip_kb_suffix(s)
                    if 2 <= len(s_trim) <= 12 and s_trim not in _REC_STOP_TERMS:
                        vocab_set.add(s_trim)

    kb_names_low = {(k.get("name") or "").strip().lower() for k in kbs}
    concept_terms: list[tuple[str, str, str]] = []
    seen_ct: set[tuple[str, str]] = set()
    for c in concepts:
        cid = c["id"]
        cname = str(c.get("name") or "").strip()
        clow = cname.lower()
        if 2 <= len(clow) <= 14 and clow not in _REC_STOP_TERMS:
            vocab_set.add(clow)
        for seg in split_re.split(clow):
            s = seg.strip()
            if 2 <= len(s) <= 12 and s not in _REC_STOP_TERMS and not s.isdigit():
                vocab_set.add(s)
        if clow in kb_names_low:
            continue
        if 2 <= len(clow) <= 30 and clow not in _REC_STOP_TERMS:
            if (clow, cid) not in seen_ct:
                seen_ct.add((clow, cid))
                concept_terms.append((clow, cid, cname))
        for seg in split_re.split(clow):
            s = seg.strip()
            if 2 <= len(s) <= 16 and s not in _REC_STOP_TERMS and not s.isdigit():
                if (s, cid) not in seen_ct:
                    seen_ct.add((s, cid))
                    concept_terms.append((s, cid, cname))

    vocab = sorted(vocab_set, key=lambda x: -len(x))

    # 3. 无监督语料 IDF 稀疏画像 + 自动发现低频专有术语（保障全新自定义学科库零配置泛化）
    kb_tf: dict[str, Counter] = {}
    df: Counter = Counter()
    for k in kbs:
        kid = k["id"]
        dtitles = " ".join(doc_titles_by_kb.get(kid, [])[:24])
        cnames = " ".join(
            str(concept_by_id[cid]["name"])
            for cid, kids in concept_to_kbs.items()
            if kid in kids and cid in concept_by_id
        )
        cnt: Counter = Counter()
        for t in _tokenize_for_tfidf(f"{k.get('name') or ''} {k.get('name') or ''} {k.get('description') or ''} {dtitles} {cnames}", vocab):
            cnt[t] += 3.0
        chunk_sample = " ".join(chunk_samples_by_kb.get(kid, []))
        for t in _tokenize_for_tfidf(chunk_sample, vocab):
            cnt[t] += 0.5
        kb_tf[kid] = cnt
        for t in cnt:
            df[t] += 1

    n_kbs = max(1, len(kbs))
    max_df_ratio = 0.70 if n_kbs <= 5 else 0.45
    tfidf_idf: dict[str, float] = {}
    rare_corpus_terms: set[str] = set()
    for t, d in df.items():
        if n_kbs >= 3 and (d / n_kbs > max_df_ratio):
            continue
        tfidf_idf[t] = math.log(1.0 + (n_kbs - d + 0.5) / (d + 0.5))
        if d == 1 and t not in _REC_STOP_TERMS and (len(t) >= 3 or (not t.isascii() and len(t) == 2 and n_kbs <= 6)):
            rare_corpus_terms.add(t)

    kb_tfidf_vecs: dict[str, dict[str, float]] = {}
    for kid, cnt in kb_tf.items():
        vec: dict[str, float] = {}
        norm_sq = 0.0
        for t, tf in cnt.items():
            idf = tfidf_idf.get(t)
            if not idf:
                continue
            w = (1.0 + math.log(tf)) * idf
            vec[t] = w
            norm_sq += w * w
        norm = math.sqrt(norm_sq) or 1.0
        kb_tfidf_vecs[kid] = {t: w / norm for t, w in vec.items()}

    state = {
        "vocab": vocab,
        "concepts": concepts,
        "concept_by_id": concept_by_id,
        "concept_to_kbs": concept_to_kbs,
        "kb_concept_counts": kb_concept_counts,
        "concept_terms": concept_terms,
        "tfidf_idf": tfidf_idf,
        "rare_corpus_terms": rare_corpus_terms,
        "kb_tfidf_vecs": kb_tfidf_vecs,
    }
    _CENTROID_CACHE["sig"] = sig
    _CENTROID_CACHE["state"] = state
    return state


def _extract_domain_terms(
    text: str,
    vocab: list[str],
    *,
    rare_corpus_terms: set[str] | None = None,
    allow_short_raw: bool = False,
    allow_oov_tech: bool = True,
) -> list[str]:
    """抽取干净的领域/概念/代码术语：跳过续聊口语与否定从句，严格按 ASCII 词边界匹配。"""
    raw = str(text or "").strip()
    if not raw or _CONTINUATION_RE.match(raw):
        return []
    cleaned = _NEGATION_CLAUSE_RE.sub(" ", raw) if not allow_short_raw else raw
    cleaned = _BOILERPLATE_STRIP_RE.sub(" ", cleaned)
    cleaned = _QUESTION_WORDS.sub(" ", cleaned).strip()
    if not cleaned:
        return []
    low = cleaned.lower()
    rare_set = rare_corpus_terms or set()

    terms: list[str] = []
    seen: set[str] = set()

    def _push(t: str) -> None:
        tl = t.strip().lower()
        if len(tl) < 2 or tl in _REC_STOP_TERMS or tl in seen:
            return
        if re.fullmatch(r"[\d\W_]+", tl):
            return
        seen.add(tl)
        terms.append(tl)

    # 0. 代码 / 堆栈报错语言识别
    for pat, lang_terms in _CODE_SIGNALS:
        if pat.search(raw):
            for lt in lang_terms:
                _push(lt)

    # 1. 带符号专有名词与连字符复合词（C++ / B+树 / RISC-V / LL(1) / IND-CPA / Bellman-Ford / Copy-on-Write）
    for tok in re.findall(
        r"(?:c\+\+|b\+\s*树|b\+|risc-v|ll\(1\)|lr\(1\)|ind-cpa|sha-256|ieee\s*754|stm32|oi-wiki|0-1\s*背包|sn1|sn2|e1|e2|[a-z]{2,14}-[a-z]{2,14}(?:-[a-z]{2,14})?)",
        low,
    ):
        _push(tok.replace(" ", ""))

    # 2. 英文/技术标识符（非停用词且属于词表/低频语料词或 >=4 字符的未登录技术专词）
    for eng in re.findall(r"[A-Za-z][A-Za-z0-9_+#.\-]{1,24}", cleaned):
        el = eng.strip(".-").lower()
        if el in _ENG_REC_STOPWORDS:
            continue
        if el in vocab or el in rare_set or (allow_oov_tech and len(el) >= 4 and not el.isdigit()) or (allow_short_raw and len(el) >= 2):
            _push(el)

    # 3. 领域词表最长匹配（纯英文词严格做单词边界校验，避免 ai 误匹配 main、gc 误匹配 gcd）
    for v in vocab:
        if v in low:
            if re.fullmatch(r"[a-z0-9_]+", v):
                if not re.search(rf"(?<![a-z0-9_]){re.escape(v)}(?![a-z0-9_])", low):
                    continue
            _push(v)
            if len(terms) >= 24:
                break

    # 4. 自动发现的语料低频专有词（保障未硬编码的自定义学科库在正文提问时也能精准触发）
    if allow_oov_tech and rare_set and len(terms) < 10:
        for seg in re.findall(r"[\u4e00-\u9fff]{2,}", low):
            for span_len in (4, 3, 2):
                if len(seg) < span_len:
                    continue
                for i in range(len(seg) - span_len + 1):
                    sub = seg[i : i + span_len]
                    if sub in rare_set:
                        _push(sub)

    # 5. 仅显式搜索模式（mode="search"）兜底原始 2~6 字短词；自动推荐模式绝不对口语开此兜底！
    if allow_short_raw and not terms:
        for seg in re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]{2,6}|[a-z0-9_+#]{2,16}", cleaned.lower()):
            if seg not in _REC_STOP_TERMS:
                _push(seg)

    return terms[:24]


def _load_profile_hint_text() -> str:
    parts: list[str] = []
    try:
        pref = config.loads((db.q1("SELECT value FROM settings WHERE key='user_preferences'") or {}).get("value"), {})
        prof = (pref or {}).get("profile") if isinstance(pref, dict) else {}
        if isinstance(prof, dict):
            if prof.get("major"):
                parts.append(str(prof["major"]))
            for tr in prof.get("learning_tracks") or []:
                if tr:
                    parts.append(str(tr))
        # 兼容仅在 learner 表填写了学段/主方向/路线的情况
        for lk in ("profile.major", "profile.learning_tracks", "profile.goal"):
            row = db.q1("SELECT value FROM learner WHERE key=?", (lk,))
            val = config.loads(row["value"], None) if row else None
            if isinstance(val, list):
                parts.extend(str(x) for x in val if x)
            elif isinstance(val, str) and val.strip():
                parts.append(val.strip())
        for g in db.q("SELECT title FROM goals WHERE active=1 ORDER BY created DESC LIMIT 2"):
            if g.get("title"):
                parts.append(str(g["title"]))
    except Exception:  # noqa: BLE001
        log.debug("Failed to collect learner/goal profile keywords for KB recommendation", exc_info=True)
    return " ".join(dict.fromkeys(p.strip() for p in parts if p and p.strip())).strip()


def _extract_session_topic(session_id: str) -> dict[str, Any]:
    """抽取当前会话的丰富零-Token 学习上下文：
    复用 sessions.topic / title / summary、逻辑链 logic_dag_state.computed_active_propositions、
    上一轮上下文引擎缓存的 last_report.seeds，以及跳过续聊短句的最近用户实质消息（绝不混入助手自我介绍）。
    """
    empty: dict[str, Any] = {
        "title": "", "topic": "", "summary": "", "propositions": [],
        "seeds": [], "user_msgs": [], "has_content": False,
    }
    if not session_id or str(session_id).startswith("local-"):
        return empty
    try:
        s_row = db.q1("SELECT title, topic, summary, meta FROM sessions WHERE id=?", (session_id,))
        if not s_row:
            return empty
        title = str(s_row.get("title") or "").strip()
        if title in ("新对话", "并排对照会话", "未命名会话", "AI 抽背复习"):
            title = ""
        topic = str(s_row.get("topic") or "").strip()
        summary = str(s_row.get("summary") or "").strip()[:800]
        meta = config.loads(s_row.get("meta"), {}) or {}
        dag = meta.get("logic_dag_state") if isinstance(meta, dict) else {}
        props = [
            re.sub(r"^\s*-\s*\[[^\]]{1,24}\]\s*", "", str(p)).strip()
            for p in ((dag or {}).get("computed_active_propositions") or [])
            if str(p).strip()
        ]
        props = [p for p in props if p][:6]

        # 往前最多回溯 12 条用户发言，跳过「我们继续/懂了/下一步」等续聊短句，取最多 4 条实质内容
        m_rows = db.q(
            "SELECT content FROM messages WHERE session_id=? AND role='user' ORDER BY created DESC LIMIT 12",
            (session_id,),
        )
        user_msgs: list[str] = []
        for mr in m_rows:
            txt = re.sub(r"```[\s\S]*?```", " ", str(mr.get("content") or "")).strip()
            if not txt or txt.startswith("/") or _CONTINUATION_RE.match(txt):
                continue
            user_msgs.append(txt[:280])
            if len(user_msgs) >= 4:
                break

        seeds: list[str] = []
        try:
            from ..harness import context as ctx_mod
            rep = ctx_mod.last_report(session_id) or {}
            seeds = [str(x).strip() for x in (rep.get("seeds") or []) if str(x).strip()][:6]
        except Exception:  # noqa: BLE001
            log.debug("Failed to load harness context seeds for session %s", session_id, exc_info=True)

        has_content = bool(title or topic or summary or props or seeds or user_msgs)
        return {
            "title": title, "topic": topic, "summary": summary, "propositions": props,
            "seeds": seeds, "user_msgs": user_msgs, "has_content": has_content,
        }
    except Exception:  # noqa: BLE001
        return empty


def _get_disambig_sets(effective: str, disambig_ctx: str) -> tuple[list[str], list[str], set[str]]:
    eff_low = (effective or "").lower()
    ctx_low = (disambig_ctx or effective or "").lower()
    boost_markers: list[str] = []
    suppress_markers: list[str] = []
    suppressed_triggers: set[str] = set()
    for term_k, ctx_re, b_mk, s_mk in _DISAMBIG_HINTS:
        if re.search(rf"(?<![a-z0-9_]){re.escape(term_k)}(?![a-z0-9_])", eff_low) and ctx_re.search(ctx_low):
            boost_markers.extend(b_mk)
            suppress_markers.extend(s_mk)
            if "抽象代数与群论" in s_mk:
                suppressed_triggers.add(term_k)
    return boost_markers, suppress_markers, suppressed_triggers


def _tfidf_router_scores(text: str, state: dict[str, Any]) -> dict[str, float]:
    tfidf_idf = state.get("tfidf_idf") or {}
    kb_vecs = state.get("kb_tfidf_vecs") or {}
    if not text or not tfidf_idf or not kb_vecs:
        return {}
    toks = _tokenize_for_tfidf(text, state.get("vocab") or [])
    if not toks:
        return {}
    qcnt = Counter(toks)
    qvec: dict[str, float] = {}
    nsq = 0.0
    for t, tf in qcnt.items():
        idf = tfidf_idf.get(t)
        if not idf:
            continue
        w = (1.0 + math.log(tf)) * idf
        qvec[t] = w
        nsq += w * w
    if nsq <= 0:
        return {}
    qn = math.sqrt(nsq)
    qvec = {t: w / qn for t, w in qvec.items()}
    out: dict[str, float] = {}
    for kid, kvec in kb_vecs.items():
        dot = sum(w * kvec[t] for t, w in qvec.items() if t in kvec)
        if dot > 0:
            out[kid] = dot
    return out


def _graph_ppr_router_scores(
    *,
    effective: str,
    primary_text: str,
    source_kind: str,
    terms: list[str],
    primary_terms: set[str],
    sess: dict[str, Any] | None,
    suppress_kbs: set[str],
    suppressed_triggers: set[str],
    kbs: list[dict],
    state: dict[str, Any],
) -> tuple[dict[str, float], dict[str, str]]:
    """HippoRAG 风格路由：复用已有知识网概念节点 + C++17 graph.ppr() 扩散，再按 subject 聚合回知识库。"""
    concepts = state.get("concepts") or []
    if not concepts:
        return {}, {}
    try:
        from ..graph import graph as _graph
    except Exception:  # noqa: BLE001
        return {}, {}

    eff_low = (effective or "").lower()
    prim_low = (primary_text or effective or "").lower()
    term_set = set(terms)
    concept_by_id = state["concept_by_id"]
    concept_to_kbs = state["concept_to_kbs"]
    kb_concept_counts = state["kb_concept_counts"]
    seed_scores: dict[str, float] = {}

    if source_kind == "session" and sess:
        for sn in sess.get("seeds") or []:
            sl = sn.lower()
            for cid, c in concept_by_id.items():
                if (c.get("name") or "").lower() == sl:
                    seed_scores[cid] = max(seed_scores.get(cid, 0.0), 3.2)

    for term_low, cid, cname in state.get("concept_terms") or []:
        if term_low in suppressed_triggers:
            continue
        hit, w = False, 0.0
        if term_low == cname.lower() and term_low in eff_low:
            if re.fullmatch(r"[a-z0-9_]+", term_low):
                pat = rf"(?<![a-z0-9_]){re.escape(term_low)}(?![a-z0-9_])"
                if re.search(pat, prim_low):
                    hit, w = True, 2.8
                elif re.search(pat, eff_low):
                    hit, w = True, 1.4
            else:
                hit, w = True, (2.8 if term_low in prim_low else 1.4)
        elif term_low in primary_terms:
            hit, w = True, 1.8
        elif term_low in term_set:
            hit, w = True, 0.9
        if hit:
            seed_scores[cid] = max(seed_scores.get(cid, 0.0), w)

    if not seed_scores:
        return {}, {}

    top_seeds = [cid for cid, _ in sorted(seed_scores.items(), key=lambda x: -x[1])[:8]]
    try:
        ranked_concepts = _graph.ppr(top_seeds, k=28, alpha=0.28)
    except Exception:  # noqa: BLE001
        return {}, {}

    kb_scores: dict[str, float] = {}
    kb_hits: dict[str, list[tuple[int, float, str]]] = {}
    kb_rank_cnt: Counter = Counter()
    kb_names = {k.get("name") or "" for k in kbs}

    for cid, c_sc in ranked_concepts:
        if c_sc <= 0:
            continue
        c_obj = concept_by_id.get(cid)
        if not c_obj:
            continue
        seed_w = seed_scores.get(cid, 0.0)
        direct_mul = (1.8 if seed_w >= 1.8 else 1.1) if cid in seed_scores else 0.65
        hit_prio = 2 if seed_w >= 1.8 else (1 if cid in seed_scores else 0)
        for kid in concept_to_kbs.get(cid) or []:
            if kid in suppress_kbs:
                continue
            r_in_kb = kb_rank_cnt[kid]
            if r_in_kb >= 4:
                continue
            kb_rank_cnt[kid] += 1
            c_cnt = max(4, kb_concept_counts.get(kid, 4))
            size_norm = 1.0 / (1.0 + 0.22 * math.log(c_cnt))
            kb_scores[kid] = kb_scores.get(kid, 0.0) + float(c_sc) * direct_mul * (1.0 / (1.0 + 0.55 * r_in_kb)) * size_norm
            cname = str(c_obj.get("name") or "")
            if cname and cname not in kb_names:
                bucket = kb_hits.setdefault(kid, [])
                if not any(existing_nm == cname for _, _, existing_nm in bucket):
                    bucket.append((hit_prio, float(c_sc) * direct_mul, cname))

    reasons: dict[str, str] = {}
    for kid, items in kb_hits.items():
        if items:
            items.sort(key=lambda x: (-x[0], -x[1]))
            reasons[kid] = f"知识网关联：{' / '.join(nm for _, _, nm in items[:2])}"
    return kb_scores, reasons


def _term_in_body(term: str, body_low: str) -> bool:
    if re.fullmatch(r"[a-z0-9_]+", term):
        return bool(re.search(rf"(?<![a-z0-9_]){re.escape(term)}(?![a-z0-9_])", body_low))
    return term in body_low


def _crcs_fts_router_scores(
    terms: list[str],
    source_kind: str,
    kbs: list[dict],
    kb_by_id: dict[str, dict],
    suppress_kbs: set[str],
    suppressed_triggers: set[str],
    *,
    top_k_chunks: int = 32,
) -> tuple[dict[str, float], dict[str, str]]:
    """联邦检索 CRCS（指数秩衰减 + 多词覆盖加权 + 语料规模阻尼 + 词边界校验）。"""
    if not terms or source_kind not in ("query", "session"):
        return {}, {}
    clean_terms = [t for t in terms[:8] if t not in suppressed_triggers]
    if not clean_terms:
        return {}, {}
    all_ids = [k["id"] for k in kbs]
    fts_query = " ".join(clean_terms)
    try:
        fts_cids = _bm25(fts_query, all_ids, limit=top_k_chunks)
    except Exception:  # noqa: BLE001
        return {}, {}
    if not fts_cids:
        return {}, {}

    placeholders = _placeholders(len(fts_cids))
    rows = db.q(
        f"SELECT c.id, c.kb_id, c.text, d.title FROM chunks c LEFT JOIN documents d ON d.id = c.doc_id "
        f"WHERE c.id IN ({placeholders})",
        fts_cids,
    )
    by_cid = {r["id"]: r for r in rows}
    scores: dict[str, float] = {}
    reasons: dict[str, str] = {}
    kb_votes: Counter = Counter()

    beta = 0.08
    for rank, cid in enumerate(fts_cids):
        r = by_cid.get(cid)
        if not r:
            continue
        kid = r["kb_id"]
        if kid not in kb_by_id or kid in suppress_kbs:
            continue
        body_low = str(r.get("text") or "").lower()
        hit_cnt = sum(1 for t in clean_terms if _term_in_body(t, body_low))
        if hit_cnt == 0:
            continue
        if kb_votes[kid] >= 4:
            continue
        kb_votes[kid] += 1
        ck_cnt = max(1, int(kb_by_id[kid].get("chunk_count") or 1))
        size_damp = 1.0 / (1.0 + 0.45 * math.log10(ck_cnt + 10))
        coverage_mul = 1.0 + 0.35 * min(3, hit_cnt - 1)
        scores[kid] = scores.get(kid, 0.0) + 9.0 * math.exp(-beta * rank) * size_damp * coverage_mul
        if kid not in reasons and r.get("title"):
            reasons[kid] = f"正文命中《{str(r['title'])[:24]}》"

    return scores, reasons


def recommend_kbs(query: str = "", session_id: str | None = None, limit: int = 4, mode: str = "recommend") -> dict:
    """零 Token 级联多知识库路由引擎（信息量门控 + 丰富会话上下文 + BM25F + C++17 知识网 PPR + 语料 IDF + 惰性 CRCS FTS5）。

    - mode="search"：严格按用户搜索词检索，绝不混入当前会话旧消息。
    - mode="recommend"：
      1) 若输入框草稿含明确学科术语/代码特征 → 按草稿路由（支持中途切题，防串台）；
      2) 若草稿为空或仅含续聊口语（如「我们继续」「下一步」「举个例子」）→ 自动继承当前会话的
         topic / title / Logic DAG 活跃命题 / last_report.seeds / summary / 去噪历史消息；
      3) 若草稿与会话均为空白 → 按学习者画像兜底；
      4) 若仅含闲聊无学科信号 → 诚实返回 source="none" 与空列表，绝不硬凑无关库。
    """
    kbs = list_kbs()
    if not kbs:
        return {"query": query or "", "source": "empty", "context_label": "", "recommendations": []}
    limit = max(1, min(int(limit or 4), 12))
    is_search = str(mode or "recommend").lower() == "search"

    raw_q = (query or "").strip()
    # 超长粘贴保留头尾，避免关键词埋在末尾被截断
    q_clean = (raw_q[:1000] + "\n" + raw_q[-600:]) if len(raw_q) > 1600 else raw_q
    q_eff = _NEGATION_CLAUSE_RE.sub(" ", q_clean).strip() if not is_search else q_clean

    # 预加载文档标题 & 缓存多库路由索引（概念映射 + 词表 + 无监督语料 IDF）
    doc_titles_by_kb: dict[str, list[str]] = {}
    for dr in db.q("SELECT kb_id, title FROM documents"):
        doc_titles_by_kb.setdefault(dr["kb_id"], []).append(str(dr.get("title") or ""))
    state = _build_router_cache(kbs, doc_titles_by_kb)
    vocab = state["vocab"]
    rare_terms = state["rare_corpus_terms"]
    kb_by_id = {k["id"]: k for k in kbs}

    # ---------- 信号来源门控与上下文继承
    sess: dict[str, Any] | None = None
    if is_search:
        source_kind = "query"
        effective = q_clean
        primary_text = q_clean
        title_boost_text = q_clean
        disambig_ctx = q_clean
        terms = _extract_domain_terms(q_clean, vocab, rare_corpus_terms=rare_terms, allow_short_raw=True, allow_oov_tech=True)
        primary_terms = set(terms)
        context_label = q_clean[:20]
    else:
        q_terms = _extract_domain_terms(q_eff, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=True) if q_eff else []
        sess = _extract_session_topic(session_id or "")
        if q_terms:
            source_kind = "query"
            effective = q_eff
            primary_text = q_eff
            title_boost_text = q_eff
            sess_hint = f"{sess['title']} {sess['topic']} {sess['summary']}" if sess["has_content"] else ""
            disambig_ctx = f"{q_eff} {sess_hint}".strip()
            terms = q_terms
            primary_terms = set(q_terms)
            context_label = q_clean[:20]
        elif sess["has_content"]:
            source_kind = "session"
            primary_text = " ".join(p for p in (sess["topic"], sess["title"], " ".join(sess["seeds"]), " ".join(sess["user_msgs"])) if p).strip()
            secondary_text = " ".join(p for p in (" ".join(sess["propositions"]), sess["summary"]) if p).strip()
            effective = f"{primary_text} {secondary_text}".strip()
            if not primary_text:
                primary_text = effective
            title_boost_text = f"{sess['topic']} {sess['title']} {' '.join(sess['seeds'])}".strip()
            disambig_ctx = effective
            p_terms = _extract_domain_terms(primary_text, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=True)
            terms = _extract_domain_terms(effective, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=True)
            primary_terms = set(p_terms)
            lbl = sess["topic"] or sess["title"] or (sess["seeds"][0] if sess["seeds"] else "")
            context_label = lbl[:20]
        elif not q_clean:
            source_kind = "profile"
            prof_txt = _load_profile_hint_text()
            effective = prof_txt
            primary_text = prof_txt
            title_boost_text = prof_txt
            disambig_ctx = prof_txt
            terms = _extract_domain_terms(prof_txt, vocab, rare_corpus_terms=rare_terms, allow_short_raw=False, allow_oov_tech=False)
            primary_terms = set(terms)
            context_label = ""
        else:
            return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}

    has_session_seeds = bool(source_kind == "session" and sess and sess.get("seeds"))
    if not effective or (not terms and not has_session_seeds):
        return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}

    eff_low = effective.lower()
    prim_low = primary_text.lower()
    title_low = title_boost_text.lower()

    # ---------- 通道 1：BM25F 字段长度归一化 + 集合级 IDF + 消歧领域同义
    n_kbs = len(kbs)
    kb_meta_lower: dict[str, tuple[str, str, list[str]]] = {
        k["id"]: (
            (k.get("name") or "").lower(),
            (k.get("description") or "").lower(),
            [dt.lower() for dt in doc_titles_by_kb.get(k["id"], [])],
        )
        for k in kbs
    }
    term_idf: dict[str, float] = {}
    for t in terms:
        df = sum(1 for nm, ds, dts in kb_meta_lower.values() if t in nm or t in ds or any(t in dt for dt in dts))
        term_idf[t] = math.log(1.0 + (n_kbs - df + 0.5) / (df + 0.5))

    boost_markers, suppress_markers, suppressed_triggers = _get_disambig_sets(effective, disambig_ctx)
    suppress_kbs = {k["id"] for k in kbs if any(sm in (k.get("name") or "").lower() for sm in suppress_markers)}

    domain_boosts: list[tuple[str, tuple[str, ...], float]] = []
    seen_dom_groups: set[int] = set()
    sec_dom_mul = 0.28 if primary_terms else 0.85
    for gidx, (triggers, kb_markers) in enumerate(_DOMAIN_HINTS):
        hit_tr, weight_mul = None, 1.0
        for tr in triggers:
            if tr in suppressed_triggers:
                continue
            if re.fullmatch(r"[a-z0-9_]+", tr):
                pat = rf"(?<![a-z0-9_]){re.escape(tr)}(?![a-z0-9_])"
                if re.search(pat, prim_low):
                    hit_tr, weight_mul = tr, 1.15
                    break
                if re.search(pat, eff_low):
                    hit_tr, weight_mul = tr, sec_dom_mul
                    break
            else:
                if tr in prim_low:
                    hit_tr, weight_mul = tr, 1.15
                    break
                if tr in eff_low:
                    hit_tr, weight_mul = tr, sec_dom_mul
                    break
        if hit_tr and gidx not in seen_dom_groups:
            seen_dom_groups.add(gidx)
            domain_boosts.append((hit_tr, kb_markers, weight_mul))

    for pat, lang_terms in _CODE_SIGNALS:
        if pat.search(effective):
            for lt in lang_terms:
                for gidx, (triggers, kb_markers) in enumerate(_DOMAIN_HINTS):
                    if lt in triggers and gidx not in seen_dom_groups:
                        seen_dom_groups.add(gidx)
                        domain_boosts.append((lt, kb_markers, 1.15))
                        break

    bm_scores: dict[str, float] = {k["id"]: 0.0 for k in kbs}
    bm_reasons: dict[str, str] = {}
    matched_map: dict[str, list[str]] = {k["id"]: [] for k in kbs}

    for k in kbs:
        kid = k["id"]
        nm, ds, dts_low = kb_meta_lower[kid]
        dtitles_raw = doc_titles_by_kb.get(kid, [])
        name_len_norm = 1.0 / (1.0 + 0.02 * len(nm))
        desc_len_norm = 1.0 / (1.0 + 0.004 * len(ds))
        doc_cnt_norm = 1.0 / (1.0 + 0.12 * max(1, len(dtitles_raw)))

        sc = 0.0
        matched_t: list[str] = []
        matched_low: set[str] = set()
        matched_doc = ""

        def _add_term(term: str) -> None:
            tl = term.lower()
            if tl not in matched_low:
                matched_low.add(tl)
                matched_t.append(term)

        if is_search and q_clean and len(q_clean) >= 2:
            ql = q_clean.lower()
            if ql in nm:
                sc += 16.0 * name_len_norm
                _add_term(q_clean)
            elif ql in ds:
                sc += 7.0 * desc_len_norm
                _add_term(q_clean)

        for t in terms:
            if t in suppressed_triggers and kid in suppress_kbs:
                continue
            idf = term_idf.get(t, 1.5)
            sec_term_mul = 0.30 if primary_terms else 0.85
            role_mul = 1.65 if (title_low and t in title_low) else (1.15 if t in primary_terms else sec_term_mul)
            if t in nm:
                sc += 6.8 * idf * name_len_norm * role_mul
                _add_term(t)
            else:
                doc_hits = 0
                for idx_d, dtl in enumerate(dts_low):
                    if t in dtl:
                        doc_hits += 1
                        if not matched_doc:
                            matched_doc = dtitles_raw[idx_d]
                if doc_hits > 0:
                    tf_sat = doc_hits / (doc_hits + 1.2)
                    sc += 5.4 * idf * tf_sat * doc_cnt_norm * role_mul
                    _add_term(t)
                elif t in ds:
                    sc += 3.4 * idf * desc_len_norm * role_mul
                    _add_term(t)

        for trig, markers, w_mul in domain_boosts:
            for rank_m, mk in enumerate(markers):
                if mk in nm or any(mk in dtl for dtl in dts_low):
                    sc += max(3.0, 8.2 - rank_m * 2.0) * w_mul
                    _add_term(trig)
                    break

        if any(bm in nm for bm in boost_markers):
            sc += 7.5
            _add_term("PID控制")
        if kid in suppress_kbs:
            sc *= 0.12

        if sc > 0:
            bm_scores[kid] = sc
            matched_map[kid] = matched_t[:4]
            if matched_doc and not any(t in nm for t in matched_t):
                bm_reasons[kid] = f"含《{matched_doc[:26]}》"
            elif source_kind == "profile":
                bm_reasons[kid] = "贴合你的专业与路线"
            elif matched_t:
                bm_reasons[kid] = f"匹配：{' / '.join(matched_t[:3])}"

    # ---------- 通道 2：知识网 C++17 PPR 聚合（HippoRAG 风格）
    ppr_scores, ppr_reasons = _graph_ppr_router_scores(
        effective=effective,
        primary_text=primary_text,
        source_kind=source_kind,
        terms=terms,
        primary_terms=primary_terms,
        sess=sess,
        suppress_kbs=suppress_kbs,
        suppressed_triggers=suppressed_triggers,
        kbs=kbs,
        state=state,
    )

    # ---------- 通道 3：无监督语料 IDF 稀疏主题向量
    tf_scores = _tfidf_router_scores(primary_text, state) if terms else {}

    max_bm = max(bm_scores.values()) if bm_scores else 0.0
    max_ppr = max(ppr_scores.values()) if ppr_scores else 0.0
    vals_tf = list(tf_scores.values())
    mean_tf = sum(vals_tf) / max(1, n_kbs) if vals_tf else 0.0
    std_tf = max(math.sqrt(sum((v - mean_tf) ** 2 for v in vals_tf) / max(1, n_kbs)), 0.03) if vals_tf else 0.05

    # ---------- 通道 4（惰性 Stage 2）：仅在 search 弱命中或 Stage 1 缺乏高置信命中时触发 CRCS FTS5
    need_fts = (is_search and max_bm < 12.0) or (max_bm < 6.0) or (max_bm < 9.5 and max_ppr <= 0.0)
    ft_scores, ft_reasons = (
        _crcs_fts_router_scores(terms, source_kind, kbs, kb_by_id, suppress_kbs, suppressed_triggers, top_k_chunks=32)
        if need_fts
        else ({}, {})
    )
    max_ft = max(ft_scores.values()) if ft_scores else 0.0

    # ---------- 多路共识融合 + 接地证据门控
    scores: dict[str, float] = {}
    reasons: dict[str, str] = {}
    fts_scale = 8.5 if (max_bm < 2.0 and max_ppr <= 0.0) else 5.8

    for k in kbs:
        kid = k["id"]
        b_v = bm_scores.get(kid, 0.0)
        p_v = (ppr_scores.get(kid, 0.0) / max_ppr * 8.2) if max_ppr > 0 else 0.0
        f_v = (ft_scores.get(kid, 0.0) / max_ft * fts_scale) if max_ft > 0 else 0.0
        tv = tf_scores.get(kid, 0.0)
        z_tf = (tv - mean_tf) / std_tf
        t_v = min(5.2, tv * 14.0 + max(0.0, z_tf - 0.85) * 1.3) if (tv >= 0.08 and (z_tf >= 0.75 or n_kbs <= 4)) else 0.0

        # 必须至少具备一项接地证据（BM25F / 知识网 PPR / CRCS 正文 / 强语料主题），杜绝弱统计噪音
        if b_v <= 0 and p_v < 2.2 and f_v < 2.0 and t_v < 2.8 and not is_search:
            continue

        channels_active = sum(1 for x in (b_v >= 2.5, p_v >= 2.0, f_v >= 2.0, t_v >= 1.8) if x)
        consensus = 1.0 + 0.14 * max(0, channels_active - 1)
        sc = (b_v + p_v + f_v + t_v) * consensus
        if kid in suppress_kbs:
            sc *= 0.12

        if sc > 0:
            scores[kid] = sc
            if ppr_reasons.get(kid) and source_kind == "session" and b_v > 0:
                reasons[kid] = ppr_reasons[kid]
            else:
                reasons[kid] = bm_reasons.get(kid) or ppr_reasons.get(kid) or ft_reasons.get(kid) or "语料主题高相关"

    pos_sorted = sorted(
        [(kid, sc) for kid, sc in scores.items() if sc > 0],
        key=lambda x: (-x[1], int(kb_by_id[x[0]].get("doc_count") or 0)),
    )
    if not pos_sorted:
        return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}

    top1_score = pos_sorted[0][1]
    min_abs = 1.2 if is_search else 3.4
    min_rel = top1_score * (0.18 if is_search else 0.28)
    filtered = [(kid, sc) for kid, sc in pos_sorted if sc >= min_abs and sc >= min_rel][:limit]

    if not filtered:
        return {"query": q_clean, "source": "none", "context_label": "", "recommendations": []}

    recs = []
    for kid, sc in filtered:
        k = kb_by_id[kid]
        recs.append({
            "id": kid,
            "name": k["name"],
            "description": k.get("description") or "",
            "doc_count": k["doc_count"],
            "chunk_count": k["chunk_count"],
            "score": round(sc, 2),
            "reason": reasons.get(kid) or f"收录 {k['doc_count']} 篇资料",
            "matched_terms": matched_map.get(kid, []),
        })
    return {
        "query": q_clean,
        "source": source_kind,
        "context_label": context_label,
        "recommendations": recs,
    }
