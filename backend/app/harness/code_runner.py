"""Harness 通用代码与文件工作区 + 本机环境自动检测与多语言安全沙箱检验引擎。

提供三项核心能力：
1. 本机编译器与运行时自动探测（detect_installed_runtimes）：自动扫描 PATH 与常见 Windows/Unix 工具链目录，检测 Python、C++、C、Java、JavaScript、TypeScript、C#、SQL、Rust、Go、Bash、PowerShell、Batch、Lua、PHP、Ruby 等可用环境与版本号。
2. 用户练习代码工作区（data_dir/workspace）：支持 AI 与用户共同查看、新建、修改代码文件并生成 Diff 对比，同时兼容读取当前会话上传的附件与笔记库。
3. 多语言代码预检与运行沙箱（run_code_sandbox）：支持语法静态诊断、编译运行、标准输入（STDIN）与多组测试用例比对，供 AI 自我验证及用户在代码练习或代码题提交前先行检验。
"""
from __future__ import annotations

import ast
import difflib
import glob
import json
import os
import platform
import posixpath
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from ..errors import DomainPermissionError

from .. import config

CODE_EXT_LANG: dict[str, str] = {
    ".py": "python",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
    ".c": "c",
    ".h": "c",
    ".java": "java",
    ".js": "javascript",
    ".mjs": "javascript",
    ".ts": "typescript",
    ".cs": "csharp",
    ".sql": "sql",
    ".rs": "rust",
    ".go": "go",
    ".sh": "bash",
    ".ps1": "powershell",
    ".bat": "batch",
    ".cmd": "batch",
    ".lua": "lua",
    ".php": "php",
    ".rb": "ruby",
    ".md": "markdown",
    ".txt": "text",
}

LANG_ALIASES: dict[str, str] = {
    "py": "python",
    "python3": "python",
    "c++": "cpp",
    "c++17": "cpp",
    "c++20": "cpp",
    "cxx": "cpp",
    "g++": "cpp",
    "gcc": "c",
    "c11": "c",
    "js": "javascript",
    "node": "javascript",
    "nodejs": "javascript",
    "ts": "typescript",
    "c#": "csharp",
    "cs": "csharp",
    "dotnet": "csharp",
    "sqlite": "sql",
    "sqlite3": "sql",
    "mysql": "sql",
    "postgresql": "sql",
    "rs": "rust",
    "golang": "go",
    "shell": "bash",
    "sh": "bash",
    "ps": "powershell",
    "ps1": "powershell",
    "pwsh": "powershell",
    "bat": "batch",
    "cmd": "batch",
}

LANGUAGE_CATALOG: list[dict[str, Any]] = [
    {
        "id": "python",
        "label": "Python 3",
        "short": "PY",
        "ext": ".py",
        "hljs": "python",
        "starter_code": 'import sys\n\ndef solve():\n    data = sys.stdin.read().strip()\n    print("输入内容:", data or "(空)")\n\nif __name__ == "__main__":\n    solve()\n',
    },
    {
        "id": "cpp",
        "label": "C++ 17",
        "short": "C++",
        "ext": ".cpp",
        "hljs": "cpp",
        "starter_code": '#include <iostream>\n#include <vector>\nusing namespace std;\n\nint main() {\n    ios::sync_with_stdio(false);\n    cin.tie(nullptr);\n    vector<int> nums = {2, 7, 11, 15};\n    cout << "元素个数: " << nums.size() << "\\n";\n    return 0;\n}\n',
    },
    {
        "id": "c",
        "label": "C 11",
        "short": "C",
        "ext": ".c",
        "hljs": "c",
        "starter_code": '#include <stdio.h>\n\nint main(void) {\n    int n = 5;\n    printf("n = %d\\n", n);\n    return 0;\n}\n',
    },
    {
        "id": "java",
        "label": "Java",
        "short": "JAVA",
        "ext": ".java",
        "hljs": "java",
        "starter_code": 'import java.util.*;\n\npublic class Main {\n    public static void main(String[] args) {\n        Scanner sc = new Scanner(System.in);\n        String line = sc.hasNextLine() ? sc.nextLine() : "Hello KnowWeave";\n        System.out.println("Java 输出: " + line);\n    }\n}\n',
    },
    {
        "id": "javascript",
        "label": "JavaScript (Node.js)",
        "short": "JS",
        "ext": ".js",
        "hljs": "javascript",
        "starter_code": 'const fs = require("fs");\nconst input = fs.readFileSync(0, "utf8").trim();\nconsole.log("Node.js 输出:", input || "就绪");\n',
    },
    {
        "id": "typescript",
        "label": "TypeScript",
        "short": "TS",
        "ext": ".ts",
        "hljs": "typescript",
        "starter_code": 'interface Edge { to: number; weight: number }\n\nconst adj: Map<number, Edge[]> = new Map([\n  [1, [{ to: 2, weight: 3 }, { to: 3, weight: 1 }]],\n]);\nconsole.log("节点 1 邻边:", adj.get(1));\n',
    },
    {
        "id": "csharp",
        "label": "C# (.NET)",
        "short": "C#",
        "ext": ".cs",
        "hljs": "java",
        "starter_code": 'using System;\nusing System.Linq;\n\nclass Program {\n    static void Main() {\n        int[] arr = { 3, 1, 4, 1, 5 };\n        Console.WriteLine("排序结果: " + string.Join(", ", arr.OrderBy(x => x)));\n    }\n}\n',
    },
    {
        "id": "sql",
        "label": "SQL (SQLite3)",
        "short": "SQL",
        "ext": ".sql",
        "hljs": "sql",
        "starter_code": "-- 内置 students / courses / scores 示例表，可直接执行 SELECT / JOIN / 窗口函数\nSELECT s.name AS 姓名, s.major AS 专业, ROUND(AVG(sc.score), 1) AS 均分\nFROM students s\nJOIN scores sc ON sc.student_id = s.id\nGROUP BY s.id\nORDER BY 均分 DESC;\n",
    },
    {
        "id": "rust",
        "label": "Rust",
        "short": "RS",
        "ext": ".rs",
        "hljs": "rust",
        "starter_code": 'fn main() {\n    let nums = vec![1, 2, 3, 4];\n    let sum: i32 = nums.iter().sum();\n    println!("总和: {}", sum);\n}\n',
    },
    {
        "id": "go",
        "label": "Go",
        "short": "GO",
        "ext": ".go",
        "hljs": "go",
        "starter_code": 'package main\n\nimport "fmt"\n\nfunc main() {\n    fmt.Println("Hello Go")\n}\n',
    },
    {
        "id": "bash",
        "label": "Bash / Shell",
        "short": "SH",
        "ext": ".sh",
        "hljs": "bash",
        "starter_code": '#!/usr/bin/env bash\necho "Shell 环境正常: $(uname -s 2>/dev/null || echo Windows)"\n',
    },
    {
        "id": "powershell",
        "label": "PowerShell",
        "short": "PS1",
        "ext": ".ps1",
        "hljs": "bash",
        "starter_code": '$nums = 1..5\nWrite-Output ("平方序列: " + (($nums | ForEach-Object { $_ * $_ }) -join ", "))\n',
    },
    {
        "id": "batch",
        "label": "Windows Batch",
        "short": "BAT",
        "ext": ".bat",
        "hljs": "bash",
        "starter_code": "@echo off\necho Batch 脚本运行成功\n",
    },
    {
        "id": "lua",
        "label": "Lua",
        "short": "LUA",
        "ext": ".lua",
        "hljs": "javascript",
        "starter_code": 'print("Hello Lua")\n',
    },
    {
        "id": "php",
        "label": "PHP",
        "short": "PHP",
        "ext": ".php",
        "hljs": "javascript",
        "starter_code": '<?php\necho "Hello PHP\\n";\n',
    },
    {
        "id": "ruby",
        "label": "Ruby",
        "short": "RB",
        "ext": ".rb",
        "hljs": "python",
        "starter_code": 'puts "Hello Ruby"\n',
    },
]

STARTER_FILES: list[tuple[str, str]] = [
    (
        "algorithms/graph_bfs.py",
        """from collections import deque

def shortest_steps(adj: dict[int, list[int]], start: int, target: int) -> int:
    \"\"\"无权图 BFS 最短步数练习\"\"\"
    if start == target:
        return 0
    visited = {start}
    q = deque([(start, 0)])

    while q:
        u, dist = q.popleft()
        for nxt in adj.get(u, []):
            if nxt == target:
                return dist + 1
            if nxt not in visited:
                visited.add(nxt)
                q.append((nxt, dist + 1))
    return -1

if __name__ == "__main__":
    graph = {1: [2, 3], 2: [4], 3: [4, 5], 4: [6], 5: [6], 6: []}
    print("最短步数:", shortest_steps(graph, 1, 6))
""",
    ),
    (
        "algorithms/dijkstra_graph.cpp",
        """#include <iostream>
#include <vector>
#include <queue>
using namespace std;

// 带权有向图 Dijkstra 单源最短路（邻接表 + 优先队列 O((V+E) log V)）
int main() {
    const int INF = 1e9;
    int n = 5;
    vector<vector<pair<int, int>>> adj(n + 1);
    auto add_edge = [&](int u, int v, int w) { adj[u].push_back({v, w}); };
    add_edge(1, 2, 4); add_edge(1, 3, 1);
    add_edge(3, 2, 2); add_edge(2, 4, 1);
    add_edge(3, 4, 5); add_edge(4, 5, 3);

    vector<int> dist(n + 1, INF);
    priority_queue<pair<int, int>, vector<pair<int, int>>, greater<>> pq;
    dist[1] = 0;
    pq.push({0, 1});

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
    for (int i = 1; i <= n; ++i) {
        cout << "1 -> " << i << " 最短距离 = " << dist[i] << "\\n";
    }
    return 0;
}
""",
    ),
    (
        "embedded/ring_buffer.cpp",
        """#include <iostream>
#include <vector>
#include <cstdint>

// 嵌入式串口中断常用定长环形缓冲区练习
class RingBuffer {
    std::vector<uint8_t> buf_;
    size_t head_ = 0, tail_ = 0, cap_;
public:
    explicit RingBuffer(size_t cap) : buf_(cap + 1), cap_(cap + 1) {}

    bool push(uint8_t byte) {
        size_t next = (head_ + 1) % cap_;
        if (next == tail_) return false;
        buf_[head_] = byte;
        head_ = next;
        return true;
    }

    bool pop(uint8_t &out) {
        if (head_ == tail_) return false;
        out = buf_[tail_];
        tail_ = (tail_ + 1) % cap_;
        return true;
    }
};

int main() {
    RingBuffer rb(4);
    for (uint8_t x : {10, 20, 30}) rb.push(x);
    uint8_t v = 0;
    while (rb.pop(v)) {
        std::cout << int(v) << " ";
    }
    std::cout << std::endl;
    return 0;
}
""",
    ),
    (
        "database/student_scores.sql",
        """-- SQL 聚合与窗口查询练习（内置 students / courses / scores 示例表可直接运行检验）
SELECT s.name AS 姓名,
       s.major AS 专业,
       ROUND(AVG(sc.score), 1) AS 平均分,
       COUNT(sc.course_id) AS 修读门数
FROM students s
JOIN scores sc ON sc.student_id = s.id
GROUP BY s.id, s.name, s.major
HAVING AVG(sc.score) >= 80
ORDER BY 平均分 DESC;
""",
    ),
]

DEFAULT_SQL_SEED = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    major TEXT NOT NULL,
    enroll_year INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS courses (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    credit INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS scores (
    student_id INTEGER NOT NULL,
    course_id INTEGER NOT NULL,
    score REAL NOT NULL,
    PRIMARY KEY (student_id, course_id)
);
INSERT OR IGNORE INTO students VALUES
    (1, '林知微', '计算机科学与技术', 2025),
    (2, '周明远', '计算机科学与技术', 2025),
    (3, '苏清禾', '软件工程', 2024),
    (4, '陈景行', '电子与嵌入式', 2025);
INSERT OR IGNORE INTO courses VALUES
    (101, '数据结构与算法', 4),
    (102, '数据库系统原理', 4),
    (103, '数字电路基础', 3);
INSERT OR IGNORE INTO scores VALUES
    (1, 101, 93), (1, 102, 89), (1, 103, 95),
    (2, 101, 86), (2, 102, 94),
    (3, 101, 78), (3, 103, 82),
    (4, 101, 74), (4, 102, 80);
"""

_RUNTIME_CACHE: dict[str, Any] | None = None


def _extra_toolchain_dirs() -> list[str]:
    """扫描本机常见编译器安装目录，即使未写入当前进程 PATH 也能自动识别。"""
    candidates: list[str] = []
    if os.name == "nt":
        patterns = [
            r"D:\mingw64\bin",
            r"C:\mingw64\bin",
            r"C:\msys64\mingw64\bin",
            r"C:\msys64\ucrt64\bin",
            r"C:\Java\jdk-*\bin",
            r"C:\Program Files\Java\jdk-*\bin",
            r"C:\Program Files\Eclipse Adoptium\jdk-*\bin",
            r"C:\Program Files\Microsoft\jdk-*\bin",
            r"C:\Program Files\nodejs",
            r"C:\Program Files\dotnet",
            r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319",
            r"C:\Program Files\Git\bin",
            r"C:\Program Files\Go\bin",
            r"C:\Go\bin",
            str(Path.home() / ".cargo" / "bin"),
            str(Path.home() / "scoop" / "shims"),
        ]
        for pat in patterns:
            if "*" in pat:
                matches = sorted(glob.glob(pat), reverse=True)
                candidates.extend(m for m in matches if os.path.isdir(m))
            elif os.path.isdir(pat):
                candidates.append(pat)
    else:
        for p in ("/usr/local/bin", "/opt/homebrew/bin", str(Path.home() / ".cargo" / "bin"), "/usr/local/go/bin"):
            if os.path.isdir(p):
                candidates.append(p)
    return candidates


def _augmented_path() -> str:
    cur = os.environ.get("PATH", "")
    existing = {p.lower().rstrip("\\/") for p in cur.split(os.pathsep) if p}
    extras = [d for d in _extra_toolchain_dirs() if d.lower().rstrip("\\/") not in existing]
    return os.pathsep.join([cur] + extras) if extras else cur


def _find_bin(names: list[str], search_path: str, reject_substr: str = "") -> str | None:
    for name in names:
        hit = shutil.which(name, path=search_path)
        if hit and (not reject_substr or reject_substr.lower() not in hit.lower()):
            return hit
    return None


def _probe_version(cmd: list[str], search_path: str, timeout_s: float = 1.8) -> tuple[bool, str]:
    env = {
        "PATH": search_path,
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PYTHONIOENCODING": "utf-8",
    }
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
            env=env,
        )
        raw = (proc.stdout or b"") + b"\n" + (proc.stderr or b"")
        txt = raw.decode("utf-8", errors="replace").strip()
        first = next((ln.strip() for ln in txt.splitlines() if ln.strip()), "")
        return proc.returncode == 0, first[:68]
    except Exception:  # noqa: BLE001
        return False, ""


def detect_installed_runtimes(force_refresh: bool = False) -> dict[str, Any]:
    """探测本机已安装的所有编程语言编译器与运行时，并缓存结果。"""
    global _RUNTIME_CACHE
    if _RUNTIME_CACHE is not None and not force_refresh:
        return _RUNTIME_CACHE

    spath = _augmented_path()
    runtimes: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}

    node_bin = _find_bin(["node"], spath)
    node_ok, node_ver = (False, "")
    node_major = 0
    if node_bin:
        node_ok, node_ver = _probe_version([node_bin, "--version"], spath)
        m_nv = re.search(r"v?(\d+)\.", node_ver)
        if m_nv:
            node_major = int(m_nv.group(1))

    for item in LANGUAGE_CATALOG:
        lid = item["id"]
        available = False
        version = ""
        binary = ""
        extra: dict[str, Any] = {}

        if lid == "python":
            available = True
            binary = sys.executable
            version = f"Python {platform.python_version()}"

        elif lid == "cpp":
            b = _find_bin(["g++", "clang++"], spath)
            if b:
                ok, ver = _probe_version([b, "--version"], spath)
                if ok:
                    m_gv = re.search(r"(\d+\.\d+(?:\.\d+)?)\s*$", ver)
                    available, binary, version = True, b, (f"g++ {m_gv.group(1)} (MinGW-W64)" if m_gv and "mingw" in ver.lower() else ver[:42])

        elif lid == "c":
            b = _find_bin(["gcc", "clang"], spath)
            if b:
                ok, ver = _probe_version([b, "--version"], spath)
                if ok:
                    m_gv = re.search(r"(\d+\.\d+(?:\.\d+)?)\s*$", ver)
                    available, binary, version = True, b, (f"gcc {m_gv.group(1)} (MinGW-W64)" if m_gv and "mingw" in ver.lower() else ver[:42])

        elif lid == "java":
            javac_b = _find_bin(["javac"], spath)
            java_b = _find_bin(["java"], spath)
            if javac_b and java_b:
                ok, ver = _probe_version([javac_b, "-version"], spath)
                if ok:
                    available, binary, version = True, javac_b, ver.replace("javac ", "JDK ") if ver.startswith("javac ") else (ver or "JDK")
                    extra["java_bin"] = java_b

        elif lid == "javascript":
            if node_ok and node_bin:
                available, binary, version = True, node_bin, f"Node.js {node_ver}"

        elif lid == "typescript":
            tsx_b = _find_bin(["tsx", "ts-node"], spath)
            if tsx_b:
                ok, ver = _probe_version([tsx_b, "--version"], spath)
                if ok:
                    clean_tv = re.sub(r"^tsx\s+", "", ver, flags=re.I)
                    available, binary, version = True, tsx_b, f"tsx {clean_tv}"
                    extra["runner"] = "tsx"
            if not available and node_ok and node_bin and node_major >= 22:
                available = True
                binary = node_bin
                version = f"Node.js {node_ver} (原生 TypeScript)"
                extra["runner"] = "node_strip"

        elif lid == "csharp":
            csc_b = _find_bin(["csc.exe", "csc", "mcs"], spath)
            if csc_b:
                # Windows Framework csc.exe /help returns 0
                ok, ver = _probe_version([csc_b, "/help"] if os.name == "nt" else [csc_b, "--version"], spath)
                if ok or os.path.isfile(csc_b):
                    m_cs = re.search(r"Visual C#[^\n]*?([\d\.]+)", ver)
                    available = True
                    binary = csc_b
                    version = f"C# Compiler {m_cs.group(1)}" if m_cs else "Microsoft C# (.NET)"
                    extra["runner"] = "csc"

        elif lid == "sql":
            available = True
            binary = "builtin:sqlite3"
            version = f"SQLite {sqlite3.sqlite_version}"

        elif lid == "rust":
            b = _find_bin(["rustc"], spath)
            if b:
                ok, ver = _probe_version([b, "--version"], spath)
                if ok:
                    available, binary, version = True, b, ver

        elif lid == "go":
            b = _find_bin(["go"], spath)
            if b:
                ok, ver = _probe_version([b, "version"], spath)
                if ok:
                    available, binary, version = True, b, ver

        elif lid == "bash":
            git_bash = r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else ""
            b = git_bash if (git_bash and os.path.isfile(git_bash)) else _find_bin(["bash"], spath, reject_substr="system32")
            if b:
                ok, ver = _probe_version([b, "--version"], spath)
                if ok:
                    available, binary, version = True, b, ver.split("(")[0].strip() or "GNU bash"

        elif lid == "powershell":
            b = _find_bin(["pwsh", "powershell"], spath)
            if b:
                available = True
                binary = b
                version = "PowerShell Core" if "pwsh" in os.path.basename(b).lower() else "Windows PowerShell"

        elif lid == "batch":
            if os.name == "nt":
                cmd_b = os.environ.get("COMSPEC") or _find_bin(["cmd.exe", "cmd"], spath)
                if cmd_b:
                    available, binary, version = True, cmd_b, "Windows CMD"

        elif lid == "lua":
            b = _find_bin(["lua", "luajit"], spath)
            if b:
                ok, ver = _probe_version([b, "-v"], spath)
                if ok:
                    available, binary, version = True, b, ver

        elif lid == "php":
            b = _find_bin(["php"], spath)
            if b:
                ok, ver = _probe_version([b, "-v"], spath)
                if ok:
                    available, binary, version = True, b, ver.split("(")[0].strip()

        elif lid == "ruby":
            b = _find_bin(["ruby"], spath)
            if b:
                ok, ver = _probe_version([b, "-v"], spath)
                if ok:
                    available, binary, version = True, b, ver

        entry = {
            **item,
            "available": available,
            "version": version,
            "binary": binary,
            **extra,
        }
        runtimes.append(entry)
        by_id[lid] = entry

    # 已检测可用的排在前面，未安装的排在后面供用户了解
    runtimes.sort(key=lambda r: (0 if r["available"] else 1, LANGUAGE_CATALOG.index(next(x for x in LANGUAGE_CATALOG if x["id"] == r["id"]))))

    _RUNTIME_CACHE = {
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "available_count": sum(1 for r in runtimes if r["available"]),
        "total_count": len(runtimes),
        "runtimes": runtimes,
        "_by_id": by_id,
        "_search_path": spath,
    }
    return _RUNTIME_CACHE


def public_runtime_report(force_refresh: bool = False) -> dict[str, Any]:
    rep = detect_installed_runtimes(force_refresh=force_refresh)
    return {
        "platform": rep["platform"],
        "available_count": rep["available_count"],
        "total_count": rep["total_count"],
        "runtimes": [
            {
                "id": r["id"],
                "label": r["label"],
                "short": r["short"],
                "ext": r["ext"],
                "hljs": r["hljs"],
                "available": r["available"],
                "version": r["version"],
                "starter_code": r["starter_code"],
            }
            for r in rep["runtimes"]
        ],
    }


def workspace_root() -> Path:
    root = config.data_dir() / "workspace"
    root.mkdir(parents=True, exist_ok=True)
    marker = root / ".seeded_v2"
    if not marker.exists():
        for rel, body in STARTER_FILES:
            fp = root / rel
            if not fp.exists():
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_text(body, encoding="utf-8")
        marker.write_text("1", encoding="utf-8")
    return root


def _norm_ws_rel(path: str) -> str:
    from ..errors import DomainValueError
    raw = (path or "").strip().replace("\\", "/").lstrip("/")
    if not raw:
        raise DomainValueError("ERR_CODE_PATH_EMPTY")
    norm = posixpath.normpath(raw)
    if norm in ("", ".") or norm.startswith("..") or "/../" in f"/{norm}/":
        raise DomainValueError("ERR_CODE_PATH_INVALID", params={"path": path})
    root = workspace_root().resolve()
    full = (root / norm).resolve()
    if full != root and not full.is_relative_to(root):
        raise DomainValueError("ERR_CODE_PATH_OUTSIDE", params={"path": path})
    return norm


def normalize_lang(language: str, code: str = "") -> str:
    lang = (language or "").strip().lower()
    lang = LANG_ALIASES.get(lang, lang)
    valid_ids = {item["id"] for item in LANGUAGE_CATALOG}
    if lang in valid_ids:
        return lang
    return detect_lang_from_path("", code)


def detect_lang_from_path(path: str, code: str = "") -> str:
    ext = posixpath.splitext((path or "").lower())[1]
    if ext in CODE_EXT_LANG and CODE_EXT_LANG[ext] not in ("markdown", "text"):
        return CODE_EXT_LANG[ext]
    c = (code or "").strip()
    if re.search(r"^\s*#include\s*<(?:iostream|vector|string|queue|algorithm|map|set)>|\bstd::|\busing\s+namespace\s+std\b", c, re.M):
        return "cpp"
    if re.search(r"^\s*#include\s*<stdio\.h>", c, re.M):
        return "c"
    if re.search(r"\bpublic\s+class\s+\w+|\bSystem\.out\.print", c):
        return "java"
    if re.search(r"\busing\s+System\s*;|\bConsole\.Write", c):
        return "csharp"
    if re.search(r"^\s*(?:SELECT|WITH|CREATE\s+TABLE|INSERT\s+INTO|UPDATE)\b", c, re.I | re.M):
        return "sql"
    if re.search(r"\bfn\s+main\s*\(|\blet\s+mut\b|\bprintln!\s*\(", c):
        return "rust"
    if re.search(r"^\s*package\s+main\b|\bfmt\.Print", c, re.M):
        return "go"
    if re.search(r":\s*(?:number|string|boolean)\b|\binterface\s+\w+\s*\{", c):
        return "typescript"
    if re.search(r"\bconsole\.log\b|\bfunction\s+\w+|\bconst\s+\w+\s*=", c):
        return "javascript"
    return "python"


def mirror_uploaded_file(filename: str, text: str) -> str | None:
    """将用户在聊天框上传的代码或文本附件同步镜像至 workspace/uploads/，方便 AI 与代码沙箱直接读取修改。"""
    if not filename or not text.strip():
        return None
    safe_name = re.sub(r'[\\/:*?"<>|]+', "_", os.path.basename(filename)).strip("._") or "upload.txt"
    rel = f"uploads/{safe_name}"
    try:
        full = workspace_root() / _norm_ws_rel(rel)
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text[:64000], encoding="utf-8")
        return rel
    except Exception:  # noqa: BLE001
        return None


def list_user_files(session_id: str | None = None) -> dict[str, Any]:
    """汇总用户练习代码文件、当前会话上传附件与最近笔记文件。"""
    ws = workspace_root()
    practice_files: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(ws):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        rel_dir = Path(dirpath).relative_to(ws).as_posix()
        for fn in sorted(filenames):
            if fn.startswith("."):
                continue
            rel = fn if rel_dir in ("", ".") else f"{rel_dir}/{fn}"
            fp = Path(dirpath) / fn
            try:
                st = fp.stat()
                practice_files.append({
                    "path": rel,
                    "source": "workspace",
                    "language": detect_lang_from_path(rel),
                    "size": st.st_size,
                    "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
                })
            except OSError:
                continue

    attachments: list[dict[str, Any]] = []
    if session_id:
        try:
            from . import sessions
            for m in sessions.list_messages(session_id):
                for a in (m.get("meta") or {}).get("attachments") or []:
                    if isinstance(a, dict) and a.get("filename"):
                        attachments.append({
                            "filename": a["filename"],
                            "kind": a.get("kind") or "file",
                            "chars": a.get("chars") or len(a.get("text") or ""),
                        })
        except Exception:  # noqa: BLE001
            pass

    notes_summary: list[dict[str, Any]] = []
    try:
        from ..vault import store
        for n in store.list_notes():
            if n["path"].startswith(("_memories/", "_inbox/")) or store.is_private_path(n["path"]):
                continue
            notes_summary.append({"path": n["path"], "title": n.get("title") or n["path"]})
            if len(notes_summary) >= 20:
                break
    except Exception:  # noqa: BLE001
        pass

    return {
        "workspace_files": practice_files,
        "session_attachments": attachments,
        "recent_notes": notes_summary,
    }


def read_user_file(path: str, session_id: str | None = None, with_line_numbers: bool = True) -> dict[str, Any]:
    """按 会话上传附件 -> 练习工作区 -> 笔记库 顺序安全读取用户文件。"""
    from ..errors import DomainFileNotFoundError, DomainPermissionError, DomainValueError
    raw = (path or "").strip().replace("\\", "/")
    if not raw:
        raise DomainValueError("ERR_CODE_PATH_EMPTY")

    if session_id:
        try:
            from . import sessions
            base_q = posixpath.basename(raw).lower()
            for m in reversed(sessions.list_messages(session_id)):
                for a in (m.get("meta") or {}).get("attachments") or []:
                    fn = str(a.get("filename") or "")
                    if fn.lower() in (raw.lower(), base_q) and a.get("text"):
                        content = str(a["text"])
                        return _format_read_result(fn, content, "attachment", with_line_numbers)
        except Exception:  # noqa: BLE001
            pass

    clean_ws = re.sub(r"^workspace/", "", raw, flags=re.I)
    try:
        rel = _norm_ws_rel(clean_ws)
        fp = workspace_root() / rel
        if fp.is_file():
            content = fp.read_text(encoding="utf-8", errors="replace")
            return _format_read_result(rel, content, "workspace", with_line_numbers)
    except ValueError:
        pass

    try:
        from ..vault import store
        clean_note = re.sub(r"^notes?/", "", raw, flags=re.I)
        if store.is_private_path(clean_note):
            raise DomainPermissionError("ERR_PRIVATE_VAULT_ISOLATED", params={"path": clean_note})
        note = store.read_note(clean_note)
        if note:
            if store.is_private_path(note.get("path")):
                raise DomainPermissionError("ERR_PRIVATE_VAULT_ISOLATED", params={"path": str(note.get("path") or clean_note)})
            return _format_read_result(note["path"], note.get("content") or note.get("body") or "", "note", with_line_numbers)
    except PermissionError:
        raise
    except Exception:  # noqa: BLE001
        pass

    raise DomainFileNotFoundError("ERR_FILE_NOT_FOUND", params={"path": path})


def _format_read_result(path: str, content: str, source: str, with_line_numbers: bool) -> dict[str, Any]:
    lines = content.replace("\r\n", "\n").split("\n")
    numbered = "\n".join(f"{i + 1:4d} | {ln}" for i, ln in enumerate(lines[:500]))
    if len(lines) > 500:
        numbered += f"\n... (共 {len(lines)} 行，已截断显示前 500 行)"
    return {
        "path": path,
        "source": source,
        "language": detect_lang_from_path(path, content),
        "lines": len(lines),
        "content": content,
        "numbered": numbered if with_line_numbers else content,
    }


def write_workspace_file(path: str, content: str) -> dict[str, Any]:
    """在用户练习工作区新建或修改代码文件，并返回简洁的统一 Diff 摘要。"""
    clean_ws = re.sub(r"^workspace/", "", (path or "").strip(), flags=re.I)
    rel = _norm_ws_rel(clean_ws)
    fp = workspace_root() / rel
    existed = fp.is_file()
    old_text = fp.read_text(encoding="utf-8", errors="replace") if existed else ""
    new_text = (content or "").replace("\r\n", "\n")
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(new_text, encoding="utf-8")

    diff_lines = list(
        difflib.unified_diff(
            old_text.splitlines(),
            new_text.splitlines(),
            fromfile=f"a/{rel}" if existed else "/dev/null",
            tofile=f"b/{rel}",
            lineterm="",
            n=2,
        )
    )
    return {
        "path": rel,
        "created": not existed,
        "language": detect_lang_from_path(rel, new_text),
        "lines": len(new_text.splitlines()),
        "diff": "\n".join(diff_lines[:120]),
    }


def delete_workspace_file(path: str) -> dict[str, Any]:
    rel = _norm_ws_rel(path)
    fp = workspace_root() / rel
    if fp.is_file():
        fp.unlink()
    return {"ok": True, "path": rel}


def _clean_output(raw: bytes | str, limit: int = 6000) -> str:
    if isinstance(raw, bytes):
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            txt = raw.decode("gbk", errors="replace")
    else:
        txt = str(raw or "")
    txt = txt.replace("\r\n", "\n").strip()
    return txt[:limit] + ("\n... [输出过长已截断]" if len(txt) > limit else "")


def _run_subproc(cmd: list[str], cwd: str, stdin_text: str = "", timeout_s: float = 4.5, search_path: str = "") -> tuple[int, str, str, bool]:
    env = {
        "PATH": search_path or _augmented_path(),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "COMSPEC": os.environ.get("COMSPEC", ""),
        "USERPROFILE": os.environ.get("USERPROFILE", cwd),
        "HOME": os.environ.get("HOME", cwd),
        "TEMP": cwd,
        "TMP": cwd,
        "GOCACHE": os.path.join(cwd, ".gocache"),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "JAVA_TOOL_OPTIONS": "-Dfile.encoding=UTF-8",
    }
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            input=(stdin_text or "").encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
            env=env,
        )
        out_txt = _clean_output(proc.stdout)
        err_txt = _clean_output(proc.stderr)
        # 过滤 JVM 自动回显的 Picked up JAVA_TOOL_OPTIONS 提示行
        err_lines = [ln for ln in err_txt.splitlines() if not ln.startswith("Picked up JAVA_TOOL_OPTIONS:")]
        return proc.returncode, out_txt, "\n".join(err_lines).strip(), False
    except subprocess.TimeoutExpired as e:
        return -1, _clean_output(e.stdout or b""), f"运行超时（超过 {timeout_s:.1f} 秒，请检查是否存在死循环或阻塞等待输入）", True


def run_code_sandbox(
    language: str,
    code: str,
    stdin_text: str = "",
    test_cases: list[dict[str, Any]] | None = None,
    setup_sql: str = "",
) -> dict[str, Any]:
    """在隔离临时目录或内存数据库中编译、运行并检验多语言代码。"""
    t0 = time.perf_counter()
    src = (code or "").replace("\r\n", "\n").strip()
    lang = normalize_lang(language, src)
    if not src:
        return {
            "ok": False,
            "stage": "validate",
            "language": lang,
            "stdout": "",
            "stderr": "代码内容为空，请先输入代码。",
            "duration_ms": 0,
        }

    if lang == "sql":
        return _run_sql_sandbox(src, setup_sql=setup_sql, t0=t0)

    rt_report = detect_installed_runtimes()
    rt = rt_report["_by_id"].get(lang)
    spath = rt_report["_search_path"]
    if not rt or not rt.get("available"):
        label = rt["label"] if rt else lang
        return {
            "ok": False,
            "stage": "runtime_missing",
            "language": lang,
            "stdout": "",
            "stderr": f"本机尚未检测到 {label} 编译/运行环境。请安装对应工具链后点击「重新检测环境」。",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }

    import hashlib
    bin_cache_root = Path(tempfile.gettempdir()) / "knowweave_bin_cache_v1"
    bin_cache_root.mkdir(parents=True, exist_ok=True)
    cache_hit = False

    with tempfile.TemporaryDirectory(prefix="kw_code_") as tmpdir:
        exec_cmd: list[str] = []
        binary = rt["binary"]
        src_digest = hashlib.sha256(f"{lang}|{binary}|{src}".encode("utf-8", "ignore")).hexdigest()[:22]

        if lang == "python":
            try:
                ast.parse(src, filename="main.py")
            except SyntaxError as e:
                ms = int((time.perf_counter() - t0) * 1000)
                err_msg = f"第 {e.lineno} 行语法错误：{e.msg}\n  {e.text.strip() if e.text else ''}"
                return {"ok": False, "stage": "syntax", "language": lang, "stdout": "", "stderr": err_msg.strip(), "duration_ms": ms}
            src_path = Path(tmpdir) / "main.py"
            src_path.write_text(src, encoding="utf-8")
            exec_cmd = [binary, "-I", "-B", str(src_path)]

        elif lang in ("cpp", "c"):
            ext = ".cpp" if lang == "cpp" else ".c"
            bin_ext = ".exe" if os.name == "nt" else ".out"
            cached_bin = bin_cache_root / f"{lang}_{src_digest}{bin_ext}"
            if cached_bin.is_file() and cached_bin.stat().st_size > 0:
                cache_hit = True
                exec_cmd = [str(cached_bin)]
            else:
                src_path = Path(tmpdir) / f"main{ext}"
                src_path.write_text(src, encoding="utf-8")
                std_flag = "-std=c++17" if lang == "cpp" else "-std=c11"
                rc, out, err, timed_out = _run_subproc(
                    [binary, std_flag, "-O2", "-Wall", str(src_path), "-o", str(cached_bin)],
                    cwd=tmpdir,
                    timeout_s=8.0,
                    search_path=spath,
                )
                if rc != 0 or not cached_bin.exists():
                    clean_err = err.replace(tmpdir + os.sep, "").replace(tmpdir + "/", "")
                    return {
                        "ok": False,
                        "stage": "compile",
                        "language": lang,
                        "stdout": out,
                        "stderr": clean_err or "编译失败",
                        "timed_out": timed_out,
                        "duration_ms": int((time.perf_counter() - t0) * 1000),
                    }
                exec_cmd = [str(cached_bin)]

        elif lang == "java":
            m_cls = re.search(r"\bpublic\s+class\s+([A-Za-z_]\w*)", src) or re.search(r"\bclass\s+([A-Za-z_]\w*)", src)
            cls_name = m_cls.group(1) if m_cls else "Main"
            j_cache_dir = bin_cache_root / f"java_{cls_name}_{src_digest}"
            cls_file = j_cache_dir / f"{cls_name}.class"
            if cls_file.is_file():
                cache_hit = True
            else:
                j_cache_dir.mkdir(parents=True, exist_ok=True)
                src_path = j_cache_dir / f"{cls_name}.java"
                src_path.write_text(src, encoding="utf-8")
                rc, out, err, timed_out = _run_subproc(
                    [binary, "-encoding", "UTF-8", str(src_path)],
                    cwd=str(j_cache_dir),
                    timeout_s=8.0,
                    search_path=spath,
                )
                if rc != 0:
                    clean_err = err.replace(str(j_cache_dir) + os.sep, "").replace(str(j_cache_dir) + "/", "")
                    return {
                        "ok": False,
                        "stage": "compile",
                        "language": lang,
                        "stdout": out,
                        "stderr": clean_err or "Java 编译失败",
                        "timed_out": timed_out,
                        "duration_ms": int((time.perf_counter() - t0) * 1000),
                    }
            java_bin = rt.get("java_bin") or "java"
            exec_cmd = [java_bin, "-XX:+TieredCompilation", "-XX:TieredStopAtLevel=1", "-Dfile.encoding=UTF-8", "-cp", str(j_cache_dir), cls_name]

        elif lang == "javascript":
            src_path = Path(tmpdir) / "main.js"
            src_path.write_text(src, encoding="utf-8")
            exec_cmd = [binary, str(src_path)]

        elif lang == "typescript":
            src_path = Path(tmpdir) / "main.ts"
            src_path.write_text(src, encoding="utf-8")
            if rt.get("runner") == "node_strip":
                exec_cmd = [binary, "--no-warnings", "--experimental-strip-types", str(src_path)]
            else:
                exec_cmd = [binary, str(src_path)]

        elif lang == "csharp":
            cached_cs_bin = bin_cache_root / f"cs_{src_digest}.exe"
            if cached_cs_bin.is_file() and cached_cs_bin.stat().st_size > 0:
                cache_hit = True
                exec_cmd = [str(cached_cs_bin)]
            else:
                src_path = Path(tmpdir) / "Program.cs"
                src_path.write_bytes(b"\xef\xbb\xbf" + src.encode("utf-8"))
                rc, out, err, timed_out = _run_subproc(
                    [binary, "/nologo", f"/out:{cached_cs_bin}", str(src_path)],
                    cwd=tmpdir,
                    timeout_s=7.0,
                    search_path=spath,
                )
                if rc != 0 or not cached_cs_bin.exists():
                    clean_err = (err or out).replace(tmpdir + os.sep, "").replace(tmpdir + "/", "")
                    return {
                        "ok": False,
                        "stage": "compile",
                        "language": lang,
                        "stdout": "",
                        "stderr": clean_err or "C# 编译失败",
                        "timed_out": timed_out,
                        "duration_ms": int((time.perf_counter() - t0) * 1000),
                    }
                exec_cmd = [str(cached_cs_bin)]

        elif lang == "rust":
            src_path = Path(tmpdir) / "main.rs"
            bin_path = Path(tmpdir) / ("main.exe" if os.name == "nt" else "main.out")
            src_path.write_text(src, encoding="utf-8")
            rc, out, err, timed_out = _run_subproc(
                [binary, str(src_path), "-o", str(bin_path)],
                cwd=tmpdir,
                timeout_s=9.0,
                search_path=spath,
            )
            if rc != 0 or not bin_path.exists():
                return {
                    "ok": False,
                    "stage": "compile",
                    "language": lang,
                    "stdout": out,
                    "stderr": err.replace(tmpdir + os.sep, ""),
                    "timed_out": timed_out,
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                }
            exec_cmd = [str(bin_path)]

        elif lang == "go":
            src_path = Path(tmpdir) / "main.go"
            src_path.write_text(src, encoding="utf-8")
            exec_cmd = [binary, "run", str(src_path)]

        elif lang == "bash":
            src_path = Path(tmpdir) / "main.sh"
            src_path.write_text(src, encoding="utf-8", newline="\n")
            exec_cmd = [binary, str(src_path)]

        elif lang == "powershell":
            src_path = Path(tmpdir) / "main.ps1"
            src_path.write_bytes(b"\xef\xbb\xbf" + src.encode("utf-8"))
            exec_cmd = [binary, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(src_path)]

        elif lang == "batch":
            src_path = Path(tmpdir) / "main.bat"
            src_path.write_text("@chcp 65001 >nul\r\n" + src.replace("\n", "\r\n"), encoding="utf-8")
            exec_cmd = [binary, "/c", str(src_path)]

        elif lang in ("lua", "php", "ruby"):
            ext_map = {"lua": ".lua", "php": ".php", "ruby": ".rb"}
            src_path = Path(tmpdir) / f"main{ext_map[lang]}"
            src_path.write_text(src, encoding="utf-8")
            exec_cmd = [binary, str(src_path)]

        cases = [c for c in (test_cases or []) if isinstance(c, dict)]
        if cases:
            results = []
            all_passed = True
            first_err = ""
            for idx, tc in enumerate(cases[:8]):
                tc_in = str(tc.get("input") or "")
                expected = str(tc.get("expected") or "").strip()
                rc, out, err, timed_out = _run_subproc(exec_cmd, cwd=tmpdir, stdin_text=tc_in, timeout_s=4.0, search_path=spath)
                actual = out.strip()
                passed = (rc == 0) and (not timed_out) and (actual == expected if expected else True)
                if not passed:
                    all_passed = False
                    if err and not first_err:
                        first_err = err
                results.append({
                    "index": idx + 1,
                    "input": tc_in,
                    "expected": expected,
                    "actual": actual,
                    "stderr": err,
                    "passed": passed,
                })
            return {
                "ok": all_passed,
                "stage": "test",
                "language": lang,
                "runtime_version": rt.get("version") or "",
                "stdout": "\n".join(
                    f"用例 #{r['index']}: {'通过 ✓' if r['passed'] else '未通过 ✕'} | 输出: {r['actual'] or '(空)'}"
                    + (f" | 期望: {r['expected']}" if r["expected"] and not r["passed"] else "")
                    for r in results
                ),
                "stderr": first_err,
                "test_results": results,
                "cache_hit": cache_hit,
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

        rc, out, err, timed_out = _run_subproc(exec_cmd, cwd=tmpdir, stdin_text=stdin_text, timeout_s=4.5, search_path=spath)
        clean_err = err.replace(tmpdir + os.sep, "").replace(tmpdir + "/", "")
        return {
            "ok": rc == 0 and not timed_out,
            "stage": "run",
            "language": lang,
            "runtime_version": rt.get("version") or "",
            "exit_code": rc,
            "timed_out": timed_out,
            "cache_hit": cache_hit,
            "stdout": out,
            "stderr": clean_err,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }


_SQL_MAX_LENGTH = 65_536
_SQL_MAX_COLUMNS = 32
_SQL_MAX_SQL_LENGTH = 32_768
_SQL_MAX_ROWS_BYTES = 196_608
_SQL_MAX_LOCAL_STDOUT_BYTES = 65_536
_SQL_MAX_REMOTE_STDOUT_CHARS = 4096


def _harden_sql_sandbox_conn(conn: sqlite3.Connection) -> None:
    """为内存 SQL 教学沙箱配置页数/长度/列数/语句长度配额上限并挂载 Authorizer，阻断 ATTACH/DETACH/PRAGMA/load_extension 与 OOM DoS。"""
    conn.execute("PRAGMA max_page_count = 4096")
    if hasattr(conn, "setlimit"):
        if hasattr(sqlite3, "SQLITE_LIMIT_LENGTH"):
            conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _SQL_MAX_LENGTH)
        if hasattr(sqlite3, "SQLITE_LIMIT_COLUMN"):
            conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, _SQL_MAX_COLUMNS)
        if hasattr(sqlite3, "SQLITE_LIMIT_SQL_LENGTH"):
            conn.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, _SQL_MAX_SQL_LENGTH)

    def _sql_authorizer(action: int, arg1: Any, arg2: Any, db_name: Any, trigger: Any) -> int:
        if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA):
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION and str(arg2 or "").lower() == "load_extension":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    conn.set_authorizer(_sql_authorizer)


def _sanitize_sql_cell(val: Any, max_cell_bytes: int = 8192) -> Any:
    if isinstance(val, (bytes, bytearray, memoryview)):
        return f"<blob {len(val)} bytes>"
    if isinstance(val, str):
        raw = val.encode("utf-8")
        if len(raw) > max_cell_bytes:
            return raw[:max_cell_bytes].decode("utf-8", errors="ignore") + "...[truncated]"
    return val


def _collect_bounded_sql_rows(
    cur: sqlite3.Cursor,
    cols: list[str],
    *,
    max_rows: int = 50,
    max_rows_bytes: int = _SQL_MAX_ROWS_BYTES,
) -> tuple[list[dict[str, Any]], list[tuple[Any, ...]], bool]:
    rows_dicts: list[dict[str, Any]] = []
    rows_tuples: list[tuple[Any, ...]] = []
    used_bytes = 2  # JSON array brackets "[]"
    truncated = False
    for raw_row in cur.fetchmany(max_rows):
        clean_vals = tuple(_sanitize_sql_cell(v) for v in raw_row)
        row_obj = dict(zip(cols, clean_vals))
        row_bytes = len(json.dumps(row_obj, ensure_ascii=False).encode("utf-8")) + 2
        if rows_dicts and (used_bytes + row_bytes) > max_rows_bytes:
            truncated = True
            break
        if not rows_dicts and (used_bytes + row_bytes) > max_rows_bytes:
            # Iteratively shrink individual cells (accounting for JSON escaping such as \u0001 and column keys)
            per_cell = max(1, (max_rows_bytes - 256) // max(1, len(cols)))
            truncated = True
            while per_cell >= 0:
                clean_vals = tuple(_sanitize_sql_cell(v, max_cell_bytes=per_cell) for v in raw_row)
                row_obj = dict(zip(cols, clean_vals))
                row_bytes = len(json.dumps(row_obj, ensure_ascii=False).encode("utf-8")) + 2
                if (used_bytes + row_bytes) <= max_rows_bytes:
                    break
                if per_cell == 0:
                    # Even empty strings exceed budget (e.g. enormous column aliases): replace with compact placeholder
                    row_obj = {"_truncated": True}
                    clean_vals = tuple("[truncated]" for _ in cols)
                    row_bytes = len(json.dumps(row_obj, ensure_ascii=False).encode("utf-8")) + 2
                    break
                per_cell //= 2
        rows_dicts.append(row_obj)
        rows_tuples.append(clean_vals)
        used_bytes += row_bytes
    return rows_dicts, rows_tuples, truncated


def _truncate_utf8(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    suffix = "\n...[output truncated]"
    keep = max(0, max_bytes - len(suffix.encode("utf-8")))
    return raw[:keep].decode("utf-8", errors="ignore") + suffix


def _run_sql_sandbox(sql_code: str, setup_sql: str = "", t0: float = 0.0) -> dict[str, Any]:
    conn = sqlite3.connect(":memory:")
    deadline = time.perf_counter() + 2.5
    conn.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 10000)
    try:
        _harden_sql_sandbox_conn(conn)
        seed = setup_sql.strip() if setup_sql and setup_sql.strip() else DEFAULT_SQL_SEED
        conn.executescript(seed)
        statements = [s.strip() for s in sqlparse_split(sql_code) if s.strip()]
        out_blocks: list[str] = []
        last_rows: list[dict[str, Any]] = []
        cur = conn.cursor()
        for stmt in statements:
            cur.execute(stmt)
            if cur.description:
                cols = [d[0] for d in cur.description]
                last_rows, fetched, truncated = _collect_bounded_sql_rows(cur, cols, max_rows=50)
                header = " | ".join(cols)
                sep = "-+-".join("-" * max(4, len(c)) for c in cols)
                body = "\n".join(" | ".join(str(v) for v in r) for r in fetched)
                block = f"{header}\n{sep}\n{body}" if fetched else f"{header}\n(查询成功，返回 0 行)"
                if truncated:
                    block += "\n(结果已按安全配额截断)"
                out_blocks.append(block)
            else:
                out_blocks.append(f"语句执行成功（影响行数: {max(0, cur.rowcount)}）")
        conn.commit()
        return {
            "ok": True,
            "stage": "run",
            "language": "sql",
            "runtime_version": f"SQLite {sqlite3.sqlite_version}",
            "exit_code": 0,
            "stdout": _truncate_utf8("\n\n".join(out_blocks), _SQL_MAX_LOCAL_STDOUT_BYTES),
            "stderr": "",
            "sql_rows": last_rows,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    except sqlite3.Error as e:
        return {
            "ok": False,
            "stage": "sql_error",
            "language": "sql",
            "runtime_version": f"SQLite {sqlite3.sqlite_version}",
            "exit_code": 1,
            "stdout": "",
            "stderr": f"SQL 执行错误：{e}",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    finally:
        conn.close()


def sqlparse_split(sql: str) -> list[str]:
    """按分号安全切分多条 SQL 语句（忽略单双引号字符串内的分号）。"""
    parts: list[str] = []
    buf: list[str] = []
    in_sq = False
    in_dq = False
    for ch in sql:
        if ch == "'" and not in_dq:
            in_sq = not in_sq
        elif ch == '"' and not in_sq:
            in_dq = not in_dq
        if ch == ";" and not in_sq and not in_dq:
            stmt = "".join(buf).strip()
            if stmt:
                parts.append(stmt)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


# ================================================================== 配对远程终端防爆教学代码沙箱
# 仅放行具备强运行时隔离边界的教学语言（C/C++/Java/Go/Rust 等原生无容器编译语言按默认拒绝 403 处理）
REMOTE_ALLOWED_LANGUAGES: frozenset[str] = frozenset({
    "python", "javascript", "typescript", "sql",
})

_REMOTE_FORBIDDEN_COMMON_RE = re.compile(
    r"(?:"
    r"\.\.[/\\]"
    r"|secrets\.dpapi"
    r"|secrets\.json"
    r"|knowweave\.db"
    r"|(?:^|['\"`/\s\\])\.env(?:\b|['\"`/\s\\])"
    r"|\bKW_DATA\b"
    r"|\bKW_VAULT\b"
    r"|/etc/(?:passwd|shadow|hosts)"
    r"|[A-Za-z]:[/\\](?:Windows|Users|ProgramData)"
    r"|\.ssh[/\\]"
    r"|\.git[/\\]"
    r"|CryptUnprotectData"
    r"|\bwinreg\b"
    r"|\bkeyring\b"
    r")",
    re.IGNORECASE,
)

_REMOTE_PY_ALLOWED_MODULES: frozenset[str] = frozenset({
    "math", "cmath", "decimal", "fractions", "statistics", "random",
    "itertools", "functools", "collections", "heapq", "bisect", "datetime",
    "re", "json", "string", "typing", "enum", "copy",
    "operator", "time", "array", "numbers", "abc", "unicodedata",
    "textwrap", "hashlib", "base64", "io", "sys",
})

_REMOTE_PY_PRELOAD_MODULES: tuple[str, ...] = tuple(
    sorted(
        (_REMOTE_PY_ALLOWED_MODULES - {"sys", "io", "operator"})
        | {
            "_strptime",
            "collections.abc",
            "re._compiler",
            "re._parser",
            "re._constants",
            "re._casefix",
        }
    )
)

_REMOTE_PY_PURGE_MODULES: tuple[str, ...] = (
    "_winapi", "nt", "posix", "os", "os.path", "ntpath", "posixpath", "genericpath",
    "winreg", "msvcrt", "subprocess", "socket", "_socket", "ctypes", "_ctypes",
    "shutil", "primp", "_tkinter", "tkinter", "ssl", "_ssl", "http", "urllib",
    "ftplib", "smtplib", "webbrowser", "marshal", "pickle", "_pickle", "gc",
    "pathlib", "tempfile", "glob", "sqlite3", "_sqlite3", "runpy",
)

_REMOTE_PY_STRIPPED_BUILTINS: tuple[str, ...] = (
    "eval", "exec", "compile", "getattr", "setattr", "delattr",
    "globals", "locals", "vars", "breakpoint",
    "object", "type", "super", "property",
)

_REMOTE_PY_FORBIDDEN_ATTRS: frozenset[str] = frozenset({
    "__subclasses__", "__globals__", "__builtins__", "__loader__", "__spec__",
    "__import__", "__code__", "__closure__", "__mro__", "__bases__", "__dict__",
    "__defaults__", "__kwdefaults__", "__getattribute__", "__setattr__", "__delattr__",
    "__reduce__", "__reduce_ex__", "__subclasshook__",
    "__traceback__", "tb_frame", "tb_next", "f_back", "f_globals", "f_locals",
    "f_builtins", "f_code", "gi_frame", "cr_frame", "ag_frame", "__context__",
    "__cause__", "__self__", "__func__", "__class__", "_getframe", "addaudithook",
    "settrace", "setprofile", "excepthook", "unraisablehook", "modules",
    "meta_path", "path_hooks", "executable", "prefix", "base_prefix", "exec_prefix",
    "attrgetter", "methodcaller",
})

_REMOTE_PY_FORBIDDEN_CALLS: frozenset[str] = frozenset({
    "__import__", "eval", "exec", "compile", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr",
})

_JS_WS_OR_COMMENT = r"(?:\s|/\*[\s\S]*?\*/|//[^\n]*)"
_REMOTE_JS_FORBIDDEN_RE = re.compile(
    r"(?:"
    r"\b(?:child_process|worker_threads|cluster|inspector|v8|dgram|tls|net|dns|http|https|http2|vm|perf_hooks|repl|tty|trace_events|diagnostics_channel|async_hooks|wasi)\b"
    r"|['\"`]node:(?!fs['\"`])"
    rf"|\bfrom{_JS_WS_OR_COMMENT}+['\"`](?:node:)?(?!fs['\"`])"
    rf"|\bimport{_JS_WS_OR_COMMENT}+['\"`](?:node:)?(?!fs['\"`])"
    rf"|\brequire{_JS_WS_OR_COMMENT}*\({_JS_WS_OR_COMMENT}*['\"`](?:node:)?(?!fs['\"`])"
    r"|\bprocess\s*\.\s*(?:env|binding|dlopen|getBuiltinModule|kill|chdir|cwd|mainModule|exit)"
    r"|\b(?:eval|Function)\s*\("
    rf"|\bimport{_JS_WS_OR_COMMENT}*\("
    r"|\b(?:fetch|XMLHttpRequest|WebSocket)\b"
    r"|\bfs\s*\.\s*(?!readFileSync\s*\(\s*0\b)[A-Za-z_$]\w*"
    r"|\bfs\s*\.\s*readFileSync\s*\(\s*(?!0\s*(?:,|\)))"
    r"|\bfs\s*\["
    r")",
    re.IGNORECASE,
)

_REMOTE_SQL_FORBIDDEN_RE = re.compile(
    r"\b(?:ATTACH|DETACH|PRAGMA|LOAD_EXTENSION)\b",
    re.IGNORECASE,
)

_SANDBOX_VIOLATION_MARKER = "__KW_SANDBOX_VIOLATION__"
_NODE_PERMISSION_DENIED_MARKERS = (
    "ERR_ACCESS_DENIED",
    "Code generation from strings disallowed",
)


class RemoteSandboxViolationError(DomainPermissionError):
    """配对远程代码沙箱越权/逃逸尝试异常（API 层严格映射为 HTTP 403）。"""

    def __new__(cls, error_code: str = "ERR_REMOTE_SANDBOX_VIOLATION", *args, **kwargs):
        return DomainPermissionError.__new__(cls, error_code, *args, **kwargs)

    def __init__(
        self,
        error_code: str,
        *,
        reason_code: str = "sandbox_escape_blocked",
        params: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        code = error_code if str(error_code).startswith("ERR_") else "ERR_REMOTE_SANDBOX_VIOLATION"
        super().__init__(code, status_code=403, params=params, detail=detail or error_code)
        self.reason_code = reason_code


def _validate_remote_source(lang: str, src: str, setup_sql: str = "") -> None:
    if lang not in REMOTE_ALLOWED_LANGUAGES:
        raise RemoteSandboxViolationError(
            "ERR_REMOTE_SANDBOX_LANG_DISALLOWED",
            reason_code="disallowed_language",
            params={"lang": lang},
        )
    combined = f"{src}\n{setup_sql}" if setup_sql else src
    if _REMOTE_FORBIDDEN_COMMON_RE.search(combined):
        raise RemoteSandboxViolationError(
            "ERR_REMOTE_SANDBOX_HOST_BLOCKED",
            reason_code="host_path_or_secret_blocked",
        )
    # 动态检查是否直接拼入了真实宿主机数据/笔记库目录路径
    for host_root in (config.data_dir(), config.vault_dir()):
        raw_p = str(host_root.resolve())
        posix_p = raw_p.replace("\\", "/")
        if raw_p and (raw_p.lower() in combined.lower() or posix_p.lower() in combined.lower()):
            raise RemoteSandboxViolationError(
                "ERR_REMOTE_SANDBOX_HOST_ROOT_BLOCKED",
                reason_code="host_root_blocked",
            )

    if lang == "python":
        try:
            tree = ast.parse(src, filename="main.py")
        except SyntaxError:
            return
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = (alias.name or "").split(".", 1)[0]
                    if top not in _REMOTE_PY_ALLOWED_MODULES:
                        raise RemoteSandboxViolationError(
                            "ERR_REMOTE_SANDBOX_IMPORT_FORBIDDEN",
                            reason_code="forbidden_import",
                            params={"module": top},
                        )
            elif isinstance(node, ast.ImportFrom):
                if node.level and node.level > 0:
                    raise RemoteSandboxViolationError(
                        "ERR_REMOTE_SANDBOX_REL_IMPORT_FORBIDDEN",
                        reason_code="forbidden_import",
                    )
                top = (node.module or "").split(".", 1)[0]
                if top not in _REMOTE_PY_ALLOWED_MODULES:
                    raise RemoteSandboxViolationError(
                        "ERR_REMOTE_SANDBOX_IMPORT_FORBIDDEN",
                        reason_code="forbidden_import",
                        params={"module": top},
                    )
            elif isinstance(node, ast.Attribute):
                if node.attr in _REMOTE_PY_FORBIDDEN_ATTRS:
                    raise RemoteSandboxViolationError(
                        "ERR_REMOTE_SANDBOX_ATTR_FORBIDDEN",
                        reason_code="forbidden_attr",
                        params={"attr": node.attr},
                    )
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in _REMOTE_PY_FORBIDDEN_CALLS:
                    raise RemoteSandboxViolationError(
                        "ERR_REMOTE_SANDBOX_BUILTIN_FORBIDDEN",
                        reason_code="forbidden_builtin",
                        params={"builtin": node.func.id},
                    )
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                if node.id in _REMOTE_PY_FORBIDDEN_CALLS:
                    raise RemoteSandboxViolationError(
                        "ERR_REMOTE_SANDBOX_BUILTIN_FORBIDDEN",
                        reason_code="forbidden_builtin",
                        params={"builtin": node.id},
                    )
                if node.id in ("__builtins__", "__loader__", "__spec__"):
                    raise RemoteSandboxViolationError(
                        "ERR_REMOTE_SANDBOX_ATTR_FORBIDDEN",
                        reason_code="forbidden_attr",
                        params={"attr": node.id},
                    )
    elif lang in ("javascript", "typescript"):
        if _REMOTE_JS_FORBIDDEN_RE.search(src):
            raise RemoteSandboxViolationError(
                "ERR_REMOTE_SANDBOX_JS_API_FORBIDDEN",
                reason_code="forbidden_js_api",
            )
    elif lang == "sql":
        if _REMOTE_SQL_FORBIDDEN_RE.search(combined):
            raise RemoteSandboxViolationError(
                "ERR_REMOTE_SANDBOX_SQL_FORBIDDEN",
                reason_code="forbidden_sql_op",
            )


def _collect_requested_py_imports(src: str) -> list[str]:
    needed: set[str] = set()
    try:
        tree = ast.parse(src, filename="main.py")
    except SyntaxError:
        return []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = (alias.name or "").strip()
                top = name.split(".", 1)[0]
                if top in _REMOTE_PY_ALLOWED_MODULES and top not in ("sys", "io", "operator"):
                    needed.add(name)
                    if top in ("datetime", "time"):
                        needed.add("_strptime")
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            name = node.module.strip()
            top = name.split(".", 1)[0]
            if top in _REMOTE_PY_ALLOWED_MODULES and top not in ("sys", "io", "operator"):
                needed.add(name)
                if top in ("datetime", "time"):
                    needed.add("_strptime")
    return sorted(needed)


def _write_remote_python_wrapper(launcher_dir: str, src: str) -> Path:
    user_file = Path(launcher_dir) / "main.py"
    user_file.write_text(src, encoding="utf-8")
    allowed_mods_repr = repr(sorted(_REMOTE_PY_ALLOWED_MODULES))
    preload_mods = sorted(set(_REMOTE_PY_PRELOAD_MODULES) | set(_collect_requested_py_imports(src)))
    preload_mods_repr = repr(preload_mods)
    purge_mods_repr = repr(list(_REMOTE_PY_PURGE_MODULES))
    stripped_bi_repr = repr(list(_REMOTE_PY_STRIPPED_BUILTINS))
    wrapper_code = f'''def _make_audit(
    compiled,
    user_src_real,
    stdlib_roots,
    allowed_mods,
    marker,
    stderr_write,
    stderr_flush,
    realpath,
    abspath,
    fsdecode,
    sep,
    is_nt,
    write_flags_mask,
):
    def _norm(p: str) -> str:
        return p.lower() if is_nt else p

    user_src_norm = _norm(user_src_real)
    stdlib_norms = tuple(_norm(sr) for sr in stdlib_roots if sr)
    allowed_exact = frozenset({{
        "builtins.id",
        "builtins.input",
        "builtins.input/result",
        "array.__new__",
        "cpython.PyInterpreterState_Clear",
    }})

    def _is_site_pkg(p_norm: str) -> bool:
        return (
            (sep + "site-packages") in p_norm
            or (sep + "dist-packages") in p_norm
            or (sep + ".venv" + sep) in p_norm
        )

    def _is_under_stdlib(path_real: str) -> bool:
        p_norm = _norm(path_real)
        if _is_site_pkg(p_norm):
            return False
        for r_norm in stdlib_norms:
            if p_norm == r_norm or p_norm.startswith(r_norm + sep):
                return True
        return False

    def _deny(reason: str) -> None:
        stderr_write(f"{{marker}}: {{reason}}\\n")
        stderr_flush()
        raise PermissionError(f"{{marker}}: {{reason}}")

    def _kw_audit(event: str, args) -> None:
        if event == "exec":
            if not (args and args[0] is compiled):
                _deny("blocked dynamic exec")
            return
        if event == "import":
            if not args:
                _deny("blocked empty import")
            mod_name = str(args[0] or "")
            top = mod_name.split(".", 1)[0]
            mod_file = str(args[1] or "") if len(args) > 1 and args[1] else ""
            if mod_file and _is_site_pkg(_norm(mod_file)):
                _deny(f"blocked site-packages import {{mod_name}}")
            if top not in allowed_mods and top != "_strptime":
                _deny(f"blocked import {{top}}")
            return
        if event == "open":
            if not args:
                _deny("blocked empty open")
            target = args[0]
            mode = str(args[1] if len(args) > 1 and args[1] is not None else "r")
            flags = args[2] if len(args) > 2 else 0
            if isinstance(target, int):
                if target in (0, 1, 2):
                    return
                _deny(f"blocked raw fd open {{target}}")
            if any(ch in mode for ch in ("w", "a", "x", "+")):
                _deny("blocked write-mode file open")
            if isinstance(flags, int) and (flags & write_flags_mask):
                _deny("blocked write-flag file open")
            try:
                raw_path = fsdecode(target)
            except Exception:
                _deny("blocked non-decodable path")
            real_p = realpath(abspath(raw_path))
            if _norm(real_p) == user_src_norm or _is_under_stdlib(real_p):
                return
            _deny("blocked file open outside stdlib")
            return
        if event == "sys.setrecursionlimit":
            if args and isinstance(args[0], int) and 50 <= args[0] <= 500:
                return
            _deny("blocked recursion limit outside [50, 500]")
            return
        if event in allowed_exact:
            return
        _deny(f"blocked event {{event}}")

    return _kw_audit, _deny


def _make_safe_shims(_real_setrec, _real_getrec, _real_exit, _deny_fn):
    def _safe_setrec(limit):
        lim = int(limit)
        if lim < 50 or lim > 500:
            _deny_fn("blocked recursion limit outside [50, 500]")
        _real_setrec(lim)

    def _safe_getrec():
        return _real_getrec()

    def _safe_exit(code=0):
        _real_exit(code)

    def _blocked_io_open(*_a, **_kw):
        _deny_fn("blocked io.open / io.FileIO")

    def _blocked_op_reflect(*_a, **_kw):
        _deny_fn("blocked operator reflection helper")

    return _safe_setrec, _safe_getrec, _safe_exit, _blocked_io_open, _blocked_op_reflect


def _boot():
    import builtins as _bi
    import io as _io
    import operator as _operator
    import os as _os
    import sys as _sys
    import types as _types

    allowed_mods = frozenset({allowed_mods_repr})
    preload_mods = {preload_mods_repr}
    purge_mods = {purge_mods_repr}
    stripped_bi = {stripped_bi_repr}
    sep = _os.sep
    is_nt = _os.name == "nt"

    def _is_site_path(p: str) -> bool:
        pn = p.lower() if is_nt else p
        return (
            "site-packages" in pn
            or "dist-packages" in pn
            or (sep + ".venv") in pn
            or pn.endswith(".venv")
        )

    # Strip all site-packages / venv paths before preloading allowlisted stdlib modules
    _sys.path[:] = [p for p in _sys.path if p and not _is_site_path(_os.path.realpath(p))]

    user_src_real = _os.path.realpath({str(user_file)!r})
    stdlib_roots = tuple(
        _os.path.realpath(p)
        for p in (
            getattr(_sys, "base_prefix", ""),
            getattr(_sys, "base_exec_prefix", ""),
        )
        if p
    )
    write_flags_mask = (
        getattr(_os, "O_WRONLY", 1)
        | getattr(_os, "O_RDWR", 2)
        | getattr(_os, "O_CREAT", 0)
        | getattr(_os, "O_TRUNC", 0)
        | getattr(_os, "O_APPEND", 0)
    )
    with open(user_src_real, "r", encoding="utf-8") as fh:
        code_str = fh.read()
    code_obj = compile(code_str, "main.py", "exec")
    _stderr_write = _sys.stderr.write
    _stderr_flush = _sys.stderr.flush
    _sys_exit = _sys.exit
    audit_fn, deny_fn = _make_audit(
        code_obj,
        user_src_real,
        stdlib_roots,
        allowed_mods,
        {_SANDBOX_VIOLATION_MARKER!r},
        _stderr_write,
        _stderr_flush,
        _os.path.realpath,
        _os.path.abspath,
        _os.fsdecode,
        sep,
        is_nt,
        write_flags_mask,
    )

    real_import = _bi.__import__
    preloaded = {{}}
    for _mname in preload_mods:
        try:
            preloaded[_mname] = real_import(_mname, None, None, (), 0)
        except Exception:
            pass

    _safe_setrec, _safe_getrec, _safe_exit, _blocked_io_open, _blocked_op_reflect = _make_safe_shims(
        _sys.setrecursionlimit,
        _sys.getrecursionlimit,
        _sys.exit,
        deny_fn,
    )

    safe_sys = _types.SimpleNamespace(
        stdin=_sys.stdin,
        stdout=_sys.stdout,
        stderr=_sys.stderr,
        maxsize=_sys.maxsize,
        version=_sys.version,
        version_info=_sys.version_info,
        float_info=_sys.float_info,
        int_info=_sys.int_info,
        byteorder=_sys.byteorder,
        platform=_sys.platform,
        argv=["main.py"],
        getrecursionlimit=_safe_getrec,
        setrecursionlimit=_safe_setrec,
        exit=_safe_exit,
    )

    safe_io = _types.SimpleNamespace(
        StringIO=_io.StringIO,
        BytesIO=_io.BytesIO,
        UnsupportedOperation=_io.UnsupportedOperation,
        open=_blocked_io_open,
        FileIO=_blocked_io_open,
        open_code=_blocked_io_open,
    )

    _op_ns = {{
        k: v for k, v in vars(_operator).items()
        if not k.startswith("_") and k not in ("attrgetter", "methodcaller")
    }}
    _op_ns["attrgetter"] = _blocked_op_reflect
    _op_ns["methodcaller"] = _blocked_op_reflect
    safe_operator = _types.SimpleNamespace(**_op_ns)

    def _make_import_guards(
        _allowed_mods,
        _preloaded,
        _safe_sys,
        _safe_io,
        _safe_operator,
        _real_import,
        _deny_fn,
    ):
        def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
            if level and level != 0:
                _deny_fn("blocked relative import")
            mod_name = str(name or "").strip()
            top = mod_name.split(".", 1)[0]
            if mod_name == "_strptime" and "_strptime" in _preloaded:
                return _preloaded["_strptime"]
            if top not in _allowed_mods:
                _deny_fn(f"blocked import {{top}}")
            if top == "sys":
                if mod_name != "sys":
                    _deny_fn(f"blocked import {{mod_name}}")
                return _safe_sys
            if top == "io":
                if mod_name != "io":
                    _deny_fn(f"blocked import {{mod_name}}")
                return _safe_io
            if top == "operator":
                if mod_name != "operator":
                    _deny_fn(f"blocked import {{mod_name}}")
                return _safe_operator
            if mod_name in _preloaded and not fromlist:
                return _preloaded[mod_name]
            return _real_import(mod_name, globals, locals, fromlist, 0)

        class _AllowlistMetaPathFinder:
            def find_spec(self, fullname, path=None, target=None):
                top = str(fullname or "").split(".", 1)[0]
                if top not in _allowed_mods and top != "_strptime":
                    _deny_fn(f"blocked meta_path import {{top}}")
                return None

        return _safe_import, _AllowlistMetaPathFinder()

    safe_import_fn, meta_finder = _make_import_guards(
        allowed_mods,
        preloaded,
        safe_sys,
        safe_io,
        safe_operator,
        real_import,
        deny_fn,
    )

    safe_bi = dict(vars(_bi))
    for _bn in stripped_bi:
        safe_bi.pop(_bn, None)
    safe_bi["__import__"] = safe_import_fn

    exec_fn = _bi.exec
    _type_fn = _bi.type
    _str_fn = _bi.str
    _isinstance_fn = _bi.isinstance
    _SystemExit = _bi.SystemExit
    _sys.setrecursionlimit(500)
    if hasattr(_sys, "set_int_max_str_digits"):
        _sys.set_int_max_str_digits(4300)
    for _pm in purge_mods:
        _sys.modules.pop(_pm, None)
    _sys.meta_path.insert(0, meta_finder)
    _sys.addaudithook(audit_fn)
    ns = {{"__name__": "__main__", "__file__": "main.py", "__builtins__": safe_bi}}
    del _bi, _io, _operator, _op_ns, _os, _sys, _types, fh, code_str, user_src_real, stdlib_roots, write_flags_mask, audit_fn, deny_fn, safe_bi, preloaded, preload_mods, purge_mods, stripped_bi, safe_import_fn, meta_finder, safe_sys, safe_io, safe_operator, real_import, allowed_mods, _safe_setrec, _safe_getrec, _safe_exit, _blocked_io_open, _blocked_op_reflect
    globals().clear()
    try:
        exec_fn(code_obj, ns, ns)
    except BaseException as _exc:
        if _isinstance_fn(_exc, _SystemExit):
            raise
        _ename = _type_fn(_exc).__name__
        _emsg = _str_fn(_exc)
        _stderr_write(f"{{_ename}}: {{_emsg}}\\n" if _emsg else f"{{_ename}}\\n")
        _stderr_flush()
        _sys_exit(1)


_boot()
'''
    wrapper_path = Path(launcher_dir) / "_kw_py_sandbox.py"
    wrapper_path.write_text(wrapper_code, encoding="utf-8")
    return wrapper_path


def _write_remote_node_sandbox_files(launcher_dir: str, src: str, ext: str) -> tuple[Path, Path]:
    src_path = Path(launcher_dir) / f"main{ext}"
    src_path.write_text(src, encoding="utf-8")
    exact_main_json = json.dumps(str(src_path.resolve()))
    guard_code = f'''"use strict";
const Module = require("module");
const realFs = require("fs");
const realPath = require("path");
const MARKER = {_SANDBOX_VIOLATION_MARKER!r};
const EXACT_MAIN_PATH = realPath.resolve({exact_main_json});
const IS_WIN = process.platform === "win32";
const normPath = (p) => {{
  const resolved = realPath.resolve(String(p || ""));
  return IS_WIN ? resolved.toLowerCase() : resolved;
}};
const EXACT_MAIN_NORM = normPath(EXACT_MAIN_PATH);

function deny(msg) {{
  process.stderr.write(MARKER + ": " + msg + "\\n");
  process.exit(43);
}}

let stdinCache = null;
const safeFs = Object.freeze({{
  readFileSync(fd, enc) {{
    if (fd !== 0) deny("fs.readFileSync only permits fd 0 (stdin)");
    if (stdinCache === null) stdinCache = realFs.readFileSync(0);
    return enc ? stdinCache.toString(typeof enc === "string" ? enc : (enc.encoding || "utf8")) : stdinCache;
  }},
}});

const allowedModules = new Set(["fs"]);
const blockedModules = new Set([
  "child_process", "worker_threads", "cluster", "net", "http", "https", "http2",
  "dgram", "dns", "dns/promises", "tls", "vm", "os", "tty",
  "inspector", "inspector/promises", "v8", "repl", "perf_hooks",
  "module", "fs/promises", "async_hooks", "diagnostics_channel",
  "trace_events", "wasi", "readline", "readline/promises",
]);

function patchProtoMethods(proto, label, methods) {{
  if (!proto) return;
  for (const fn of methods) {{
    if (typeof proto[fn] === "function") {{
      try {{
        proto[fn] = () => deny("blocked " + label + "." + fn);
      }} catch {{}}
    }}
  }}
}}

const netBlockedFns = [
  "connect", "createConnection", "request", "get", "createSocket",
  "lookup", "lookupService", "resolve", "resolve4", "resolve6",
  "resolveAny", "resolveCaa", "resolveCname", "resolveMx", "resolveNaptr",
  "resolveNs", "resolvePtr", "resolveSoa", "resolveSrv", "resolveTxt",
  "reverse", "setServers", "createServer", "createSecureServer",
];
for (const modName of ["net", "tls", "http", "https", "http2", "dgram", "dns", "dns/promises"]) {{
  try {{
    const m = require(modName);
    for (const fn of netBlockedFns) {{
      if (typeof m[fn] === "function") {{
        try {{
          m[fn] = () => deny("blocked network API " + modName + "." + fn);
        }} catch {{}}
      }}
    }}
    if (modName === "net" && m.Socket && m.Socket.prototype) {{
      patchProtoMethods(m.Socket.prototype, "net.Socket.prototype", ["connect"]);
    }}
    if (modName === "dgram" && m.Socket && m.Socket.prototype) {{
      patchProtoMethods(m.Socket.prototype, "dgram.Socket.prototype", ["bind", "send", "connect"]);
    }}
    if (modName === "http" && m.ClientRequest && m.ClientRequest.prototype) {{
      patchProtoMethods(m.ClientRequest.prototype, "http.ClientRequest.prototype", ["end", "write", "flushHeaders"]);
    }}
    if (modName === "tls" && m.TLSSocket && m.TLSSocket.prototype) {{
      patchProtoMethods(m.TLSSocket.prototype, "tls.TLSSocket.prototype", ["connect", "renegotiate"]);
    }}
    if ((modName === "dns" || modName === "dns/promises") && m.Resolver && m.Resolver.prototype) {{
      patchProtoMethods(m.Resolver.prototype, modName + ".Resolver.prototype", [
        "resolve", "resolve4", "resolve6", "resolveAny", "resolveCname",
        "resolveMx", "resolveNaptr", "resolveNs", "resolvePtr", "resolveSoa",
        "resolveSrv", "resolveTxt", "reverse", "setServers",
      ]);
    }}
  }} catch {{}}
}}
for (const modName of ["fs/promises", "os"]) {{
  try {{
    const m = require(modName);
    for (const k of Object.keys(m)) {{
      if (typeof m[k] === "function") {{
        try {{
          m[k] = () => deny("blocked API " + modName + "." + k);
        }} catch {{}}
      }}
    }}
  }} catch {{}}
}}

const origLoad = Module._load;
let mainLoaded = false;
function kwGuardedLoad(request, parent, isMain) {{
  if (isMain && !mainLoaded && parent == null && typeof request === "string") {{
    let reqNorm = "";
    try {{ reqNorm = normPath(request); }} catch {{ reqNorm = ""; }}
    if (reqNorm === EXACT_MAIN_NORM) {{
      mainLoaded = true;
      return origLoad.apply(this, arguments);
    }}
  }}
  const norm = String(request || "").replace(/^node:/, "");
  if (norm === "fs") return safeFs;
  if (blockedModules.has(norm) || norm.startsWith("internal/") || !allowedModules.has(norm)) {{
    deny("blocked module " + norm);
  }}
  return origLoad.apply(this, arguments);
}}
Object.defineProperty(Module, "_load", {{
  value: kwGuardedLoad,
  writable: false,
  configurable: false,
}});

const SAFE_FS_SYM = Symbol.for("__kw_safe_fs__");
Object.defineProperty(globalThis, SAFE_FS_SYM, {{
  value: safeFs,
  enumerable: false,
  writable: false,
  configurable: false,
}});

if (typeof Module.registerHooks !== "function") {{
  deny("Module.registerHooks unavailable; fail-closed");
}}
try {{
  Module.registerHooks({{
    resolve(specifier, context, nextResolve) {{
      if (!context || !context.parentURL) {{
        return nextResolve(specifier, context);
      }}
      const norm = String(specifier || "").replace(/^node:/, "");
      if (norm === "fs") {{
        return {{ url: "kw-safe-fs:fs", format: "module", shortCircuit: true }};
      }}
      if (blockedModules.has(norm) || norm.startsWith("internal/") || !allowedModules.has(norm)) {{
        deny("blocked ESM import " + norm);
      }}
      return nextResolve(specifier, context);
    }},
    load(url, context, nextLoad) {{
      if (url === "kw-safe-fs:fs") {{
        return {{
          format: "module",
          shortCircuit: true,
          source: "const _sfs = globalThis[Symbol.for('__kw_safe_fs__')]; export const readFileSync = _sfs.readFileSync; export default _sfs;",
        }};
      }}
      return nextLoad(url, context);
    }},
  }});
}} catch (err) {{
  deny("Module.registerHooks failed: " + (err && err.message ? err.message : String(err)));
}}
Object.defineProperty(Module, "registerHooks", {{
  value: () => deny("blocked Module.registerHooks"),
  writable: false,
  configurable: false,
}});
if ("register" in Module) {{
  try {{
    Object.defineProperty(Module, "register", {{
      value: () => deny("blocked Module.register"),
      writable: false,
      configurable: false,
    }});
  }} catch {{}}
}}

for (const g of ["fetch", "WebSocket", "XMLHttpRequest"]) {{
  try {{ delete globalThis[g]; }} catch {{}}
}}
for (const k of Object.keys(process.env)) {{
  try {{ delete process.env[k]; }} catch {{}}
}}
for (const pfn of ["getBuiltinModule", "binding", "dlopen", "kill", "chdir"]) {{
  try {{
    Object.defineProperty(process, pfn, {{
      value: () => deny("blocked process." + pfn),
      writable: false,
      configurable: false,
    }});
  }} catch {{}}
}}
'''
    guard_path = Path(launcher_dir) / "_kw_node_guard.cjs"
    guard_path.write_text(guard_code, encoding="utf-8")
    return guard_path, src_path


def _parse_node_major(version_str: str) -> int:
    m = re.search(r"v?(\d+)\.", str(version_str or ""))
    return int(m.group(1)) if m else 0


def _run_remote_subproc(
    cmd: list[str],
    cwd: str,
    stdin_text: str = "",
    timeout_s: float = 2.5,
    search_path: str = "",
) -> tuple[int, str, str, bool]:
    """远程防爆沙箱专用子进程执行：彻底剥离 KW_DATA / KW_VAULT / 宿主用户目录与敏感环境变量，并限制输出上限。"""
    env = {
        "PATH": search_path or _augmented_path(),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "USERPROFILE": cwd,
        "HOME": cwd,
        "TEMP": cwd,
        "TMP": cwd,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "PYTHONNOUSERSITE": "1",
        "KW_SANDBOX": "1",
    }
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            input=(stdin_text or "").encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
            env=env,
        )
        out_txt = _clean_output(proc.stdout, limit=4096)
        err_txt = _clean_output(proc.stderr, limit=4096)
        clean_err = err_txt.strip()
        if (
            _SANDBOX_VIOLATION_MARKER in clean_err
            or _SANDBOX_VIOLATION_MARKER in out_txt
            or any(mk in clean_err for mk in _NODE_PERMISSION_DENIED_MARKERS)
        ):
            raise RemoteSandboxViolationError(
                "ERR_REMOTE_SANDBOX_VIOLATION",
                reason_code="runtime_sandbox_violation",
            )
        return proc.returncode, out_txt, clean_err, False
    except subprocess.TimeoutExpired as e:
        return -1, _clean_output(e.stdout or b"", limit=4096), f"远程沙箱运行超时（超过 {timeout_s:.1f} 秒，已强制终止）", True


def _run_remote_sql_sandbox(sql_code: str, setup_sql: str = "", t0: float = 0.0) -> dict[str, Any]:
    conn = sqlite3.connect(":memory:")
    deadline = time.perf_counter() + 2.0
    conn.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 10000)
    try:
        _harden_sql_sandbox_conn(conn)
        seed = setup_sql.strip() if setup_sql and setup_sql.strip() else DEFAULT_SQL_SEED
        conn.executescript(seed)
        statements = [s.strip() for s in sqlparse_split(sql_code) if s.strip()]
        out_blocks: list[str] = []
        last_rows: list[dict[str, Any]] = []
        cur = conn.cursor()
        for stmt in statements:
            cur.execute(stmt)
            if cur.description:
                cols = [d[0] for d in cur.description]
                last_rows, fetched, truncated = _collect_bounded_sql_rows(cur, cols, max_rows=50)
                header = " | ".join(cols)
                sep = "-+-".join("-" * max(4, len(c)) for c in cols)
                body = "\n".join(" | ".join(str(v) for v in r) for r in fetched)
                block = f"{header}\n{sep}\n{body}" if fetched else f"{header}\n(查询成功，返回 0 行)"
                if truncated:
                    block += "\n(结果已按安全配额截断)"
                out_blocks.append(block)
            else:
                out_blocks.append(f"语句执行成功（影响行数: {max(0, cur.rowcount)}）")
        conn.commit()
        return {
            "ok": True,
            "stage": "run",
            "language": "sql",
            "runtime_version": f"SQLite {sqlite3.sqlite_version}",
            "sandbox_mode": "remote_hardened",
            "exit_code": 0,
            "stdout": _truncate_utf8("\n\n".join(out_blocks)[:_SQL_MAX_REMOTE_STDOUT_CHARS], _SQL_MAX_REMOTE_STDOUT_CHARS),
            "stderr": "",
            "sql_rows": last_rows,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    except sqlite3.DatabaseError as e:
        msg = str(e)
        if "not authorized" in msg.lower():
            raise RemoteSandboxViolationError(
                "ERR_REMOTE_SANDBOX_SQL_DENIED",
                reason_code="sql_authorizer_denied",
                params={"reason": msg},
            ) from None
        return {
            "ok": False,
            "stage": "sql_error",
            "language": "sql",
            "runtime_version": f"SQLite {sqlite3.sqlite_version}",
            "sandbox_mode": "remote_hardened",
            "exit_code": 1,
            "stdout": "",
            "stderr": f"SQL 执行错误：{msg}",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    finally:
        conn.close()


def _strip_sandbox_dirs(text: str, *dirs: str) -> str:
    out = text
    for d in dirs:
        if d:
            out = out.replace(d + os.sep, "").replace(d + "/", "")
    return out


def run_remote_code_sandbox(
    language: str,
    code: str,
    stdin_text: str = "",
    test_cases: list[dict[str, Any]] | None = None,
    setup_sql: str = "",
) -> dict[str, Any]:
    """配对远程终端专用防爆教学代码沙箱：
    - 仅放行具备强运行时隔离的教学语言白名单（Python / JavaScript / TypeScript / SQL）；
    - Python 使用不可撤销闭包 sys.addaudithook + 独立启动器目录 + 零写入权限；
    - JS/TS 使用 Node C++ `--permission` + `--disallow-code-generation-from-strings` + 预载模块网络拦截守卫；
    - SQL 使用纯内存 SQLite + Authorizer；
    - 任何逃逸/越权尝试一律抛出 RemoteSandboxViolationError（由 API 映射为 HTTP 403）。
    """
    t0 = time.perf_counter()
    raw_lang = (language or "").strip().lower()
    raw_lang = LANG_ALIASES.get(raw_lang, raw_lang)
    src = (code or "").replace("\r\n", "\n").strip()
    lang = raw_lang if raw_lang else detect_lang_from_path("", src)

    _validate_remote_source(lang, src, setup_sql=setup_sql)

    if not src:
        return {
            "ok": False,
            "stage": "validate",
            "language": lang,
            "sandbox_mode": "remote_hardened",
            "stdout": "",
            "stderr": "代码内容为空，请先输入代码。",
            "duration_ms": 0,
        }

    if lang == "sql":
        return _run_remote_sql_sandbox(src, setup_sql=setup_sql, t0=t0)

    rt_report = detect_installed_runtimes()
    rt = rt_report["_by_id"].get("javascript" if lang == "typescript" else lang)
    spath = rt_report["_search_path"]
    if not rt or not rt.get("available"):
        label = rt["label"] if rt else lang
        return {
            "ok": False,
            "stage": "runtime_missing",
            "language": lang,
            "sandbox_mode": "remote_hardened",
            "stdout": "",
            "stderr": f"宿主机尚未检测到 {label} 安全沙箱运行环境。",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }

    with tempfile.TemporaryDirectory(prefix="kw_remote_lnch_") as launcher_dir:
        binary = rt["binary"]
        exec_cmd: list[str] = []
        runtime_ver = rt.get("version") or ""

        if lang == "python":
            try:
                ast.parse(src, filename="main.py")
            except SyntaxError as e:
                ms = int((time.perf_counter() - t0) * 1000)
                err_msg = f"第 {e.lineno} 行语法错误：{e.msg}\n  {e.text.strip() if e.text else ''}"
                return {
                    "ok": False,
                    "stage": "syntax",
                    "language": lang,
                    "sandbox_mode": "remote_hardened",
                    "stdout": "",
                    "stderr": err_msg.strip(),
                    "duration_ms": ms,
                }
            wrapper = _write_remote_python_wrapper(launcher_dir, src)
            exec_cmd = [binary, "-I", "-B", str(wrapper)]

        elif lang in ("javascript", "typescript"):
            node_major = _parse_node_major(runtime_ver)
            if node_major < 22:
                raise RemoteSandboxViolationError(
                    "ERR_REMOTE_SANDBOX_NODE_UNSAFE",
                    reason_code="unsafe_node_version",
                    params={"version": runtime_ver or "unknown"},
                )
            ext = ".ts" if lang == "typescript" else ".js"
            guard_path, src_path = _write_remote_node_sandbox_files(launcher_dir, src, ext)
            exec_cmd = [
                binary,
                "--permission",
                "--disallow-code-generation-from-strings",
                *(["--experimental-strip-types", "--no-warnings"] if lang == "typescript" else []),
                f"--allow-fs-read={guard_path}",
                f"--allow-fs-read={src_path}",
                "--require",
                str(guard_path),
                str(src_path),
            ]
            if lang == "typescript":
                runtime_ver = f"{runtime_ver} (原生 TypeScript)"

        cases = [c for c in (test_cases or []) if isinstance(c, dict)]
        if cases:
            results = []
            all_passed = True
            first_err = ""
            for idx, tc in enumerate(cases[:8]):
                tc_in = str(tc.get("input") or "")[:4000]
                expected = str(tc.get("expected") or "").strip()
                with tempfile.TemporaryDirectory(prefix="kw_remote_case_") as case_cwd:
                    rc, out, err, timed_out = _run_remote_subproc(
                        exec_cmd, cwd=case_cwd, stdin_text=tc_in, timeout_s=2.5, search_path=spath
                    )
                    clean_err = _strip_sandbox_dirs(err, case_cwd, launcher_dir)
                actual = out.strip()
                passed = (rc == 0) and (not timed_out) and (actual == expected if expected else True)
                if not passed:
                    all_passed = False
                    if clean_err and not first_err:
                        first_err = clean_err
                results.append({
                    "index": idx + 1,
                    "input": tc_in,
                    "expected": expected,
                    "actual": actual,
                    "stderr": clean_err,
                    "passed": passed,
                })
            return {
                "ok": all_passed,
                "stage": "test",
                "language": lang,
                "runtime_version": runtime_ver,
                "sandbox_mode": "remote_hardened",
                "stdout": "\n".join(
                    f"用例 #{r['index']}: {'通过 ✓' if r['passed'] else '未通过 ✕'} | 输出: {r['actual'] or '(空)'}"
                    + (f" | 期望: {r['expected']}" if r["expected"] and not r["passed"] else "")
                    for r in results
                ),
                "stderr": first_err,
                "test_results": results,
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

        with tempfile.TemporaryDirectory(prefix="kw_remote_sb_") as work_dir:
            rc, out, err, timed_out = _run_remote_subproc(
                exec_cmd, cwd=work_dir, stdin_text=stdin_text, timeout_s=2.5, search_path=spath
            )
            clean_out = _strip_sandbox_dirs(out, work_dir, launcher_dir)
            clean_err = _strip_sandbox_dirs(err, work_dir, launcher_dir)
        return {
            "ok": rc == 0 and not timed_out,
            "stage": "run",
            "language": lang,
            "runtime_version": runtime_ver,
            "sandbox_mode": "remote_hardened",
            "exit_code": rc,
            "timed_out": timed_out,
            "stdout": clean_out,
            "stderr": clean_err,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
