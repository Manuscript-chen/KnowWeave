"""笔记库内核（Obsidian 兼容）。

- ``parser``：Markdown / YAML frontmatter / 双链 / 嵌入 / 块引用 / 标签解析（纯函数，无 I/O）。
- ``store``：基于文件系统的笔记库读写 + SQLite 索引（notes / note_links / notes_fts / note_embeddings）。

Markdown 文件是"真相来源"，数据库索引可随时由 ``store.scan(full=True)`` 重建。
"""

__all__ = ["parser", "store"]
