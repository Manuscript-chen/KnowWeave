# 知络 KnowWeave · 离线种子内容包目录（`<= 8 MB` 主仓边界 · 2026-12-14 核验）

> **仓库边界说明（ADR-0007 / 工单 12）**：本目录仅存放主仓随附的轻量开源合法离线种子包（当前实测 `5.26 MB`，严守 `<= 8 MB` 红线）及全学段扩展目录索引 `store_catalog_index.json`（覆盖幼儿园至考研竞赛 59 个目录项）；更大规模的全学段开源扩充包拆入独立开放内容仓库按需校验拉取。所有商业题库、闭源真题仅保留合规外链，所有许可证原文存放在 `licenses/`。

以下为种子包导入格式、目录结构与离线打包工具说明（原始收集基线 2026-12-09）：

## 知络可直接用的导入格式（只读核对了笔记本项目代码）

- 题目导入：`import_questions(set_id, text, fmt)`，fmt 为 `markdown | json | csv`。
  - JSON：题目数组，或 `{"questions": [...]}`。字段：`stem`（也接受 `question`）、`qtype`、`options`（数组，CSV 用 `|` 分隔）、`answer`、`explanation`、`concepts`、`difficulty`、`source`、`source_url`。
  - 选择题答案用选项字母（A/B/C/D）。`qtype` ∈ choice, multi, judge, blank, numeric, short, proof。
  - Markdown：用 `## ` 分题；选项写成 `A. …`；`答案:` / `解析:` / `知识点:` / `难度:` 行会被识别。
- 知识库文档上传：`.md .markdown .txt .html .htm .pdf .docx .csv .json`。
- 代码里已有内置包：`FOUNDATION_QUESTION_BANKS`（5 个题库，共 24 题，其中数字逻辑与嵌入式 7 题、数据结构与算法 5 题）和 `rag/catalog.py` 的 `FOUNDATION_KBS`（4 个精选知识库，共 12 篇）。
  `backend/data/downloaded_kbs/` 里已有 Hello 算法 / OI-Wiki 的数据结构笔记；数字电路那篇只有约 1.5 KB。

## 目录

| 路径 | 内容 | 许可证 | 建议用途 |
| --- | --- | --- | --- |
| `quiz/digital-logic-zh/` | 80 道中文数字逻辑选择题（JSON + Markdown + 13 张 SVG 题图） | MIT | 学习页题库：数字电路起步题包 |
| `quiz/embedded-selfcheck-en/` | 49 道嵌入式自测问答题（英文，无官方答案） | CC BY-SA 4.0 | 嵌入式简答题 / 口头检查 |
| `quiz/embedded-zh-authored/` | 16 道原创中文题：数字电路 + STM32/总线/中断 | 原创 | 中文嵌入式起步题 |
| `quiz/ds-algo-zh-authored/` | 16 道原创中文题：数据结构与算法 | 原创 | 中文数据结构起步题 |
| `notes/digital-logic-zh-lectern/` | 中文数字逻辑学习资料 7 章 + Verilog 附录 + 术语表（约 278 条）+ 56 张配图 | MIT | 工坊知识库：数字电路 |
| `notes/embedded-en-les/` | 英文嵌入式学习路线 10 个模块 + 术语表 | CC BY-SA 4.0 | 嵌入式资料库（链接目录 + 自测） |
| `notes/wikibooks-en-wikitext/` | Wikibooks 数据结构 / 嵌入式 5 页（wikitext 源码） | CC BY-SA 4.0 | 资料库英文补充，需转 Markdown |
| `code-practice/exercism/` | Exercism 8 道编程题：binary、hexadecimal、resistor-color(duo)、hamming、linked-list、binary-search-tree、circular-buffer；多数附 canonical-data 测试用例 | MIT | 代码练习：逐页练习的题面和测试 |
| `worksheets/kuphaldt-digital-cc-by/` | Kuphaldt 数字电路练习册 5 份 PDF（逻辑门、布尔代数、二进制、触发器、计数器），带答案 | CC BY 1.0 | 资料/习题 PDF，图多 |

## 新增（2026-12-09 第二轮：经典题型 + 竞赛题 + 按需取用）

| 路径 | 内容 | 许可证 | 来源性质 |
| --- | --- | --- | --- |
| `quiz/digital-classic-kuphaldt/` | 155 道 Kuphaldt《Socratic Electronics》数电经典题（英文原题；真值表、布尔代数、逻辑门、触发器/锁存器、时序图、计数器），每题有答案，多数附教师备注；226 张 PNG 配图 | CC BY 1.0 | 导入（开放题源） |
| `quiz/competition-joi-preliminary/` | 101 道 JOI 日本信息学奥赛预选赛编程题（2006–2022，日文原题，含输入输出样例）；65 张配图；每题 source_url 指向 AtCoder 原题页 | CC BY-SA 4.0 | 导入（竞赛题） |
| `code-practice/exercism-classic/` | 34 道 Exercism 经典编程练习（进制转换、素数、栈、链表、二分查找、二叉搜索树、树遍历还原、循环队列、背包/找零 DP 等），32 道附 canonical-data 标准测试用例 | MIT | 导入（经典编程题） |

说明：JOI 与 Exercism 是编程题，没有唯一的文字答案，`answer` 写的是“编程题，见样例/测试用例”。JOI 难度按题号位置估计（a/b 较易、c/d 中等、e/f 较难），不是官方难度。
两个原创中文包（embedded-zh-authored、ds-algo-zh-authored，各 16 题）只作补充，`origin` 标为 `authored`，与导入题区分。

### 按需取用（盒子上的命令行脚本，不是 App 功能）

- 清单：`MANIFEST.json`（每个包的科目、题型、难度档、语言、许可证、路径、题数）。
- 脚本：`tools/download_pack.py`
  - `python3 tools/download_pack.py list [--subject 数电|嵌入式|数据结构|编程] [--difficulty easy|medium|hard] [--type choice|short|programming|competition|classic] [--origin imported|authored] [--lang zh|en|ja]`
  - `python3 tools/download_pack.py fetch <pack_id> [--out 目录]`：整包复制并打 zip，附 ATTRIBUTION.txt
  - `python3 tools/download_pack.py select --subject 数字电路 --type 经典 [--difficulty ...] [--limit N] [--seed S] [--format json,md,csv] [--out 目录]`：跨包按条件挑题，合成一份可导入知络的题库，配图一起复制，附 ATTRIBUTION.txt
- 难度分档：easy ≤ 0.35 < medium ≤ 0.65 < hard。
- 输出默认在 `exports/`。来源都已缓存在盒子上，脚本不联网。
