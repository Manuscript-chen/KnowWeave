# Notes vault

The `笔记` workbench provides an Obsidian-compatible local Markdown vault with folder tree browsing, note creation, live split Markdown/KaTeX editing, explicit save with disk persistence, and hybrid search.

## Sub-features

- `notes-open` opens the vault view and loads existing Markdown notes from disk.
- `notes-create` creates a new note via modal into the selected folder and writes a `.md` file to `KW_VAULT`.
- `notes-edit-save` edits Markdown source in `#noteSourceArea`, previews live in `#noteLivePreview`, and persists on `#btnSaveNote`.
- `notes-persist` retains saved note content after reloading the browser and reading back via API and disk.
- `notes-search` runs hybrid search via `#vaultSearchInp` and opens a matching result.

## How to get to it (user POV)

- Click `笔记` (`#mainNav button[data-view="notes"]`) in the desktop sidebar.
- Press `Ctrl+K` and choose `打开笔记`.
- Navigate directly to `/?view=notes`.
- On mobile (`<= 860px`), open `#spiroCoreHit` and tap `[data-dial-id="nav_notes"]`.

## Driving it with kw_verify

Preconditions:

- Isolated instance launched with `--seed-demo` (`onboarded: true`) and healthy per `kw_verify.py doctor`.
- No note titled `验证信号采样` exists yet in `KW_VAULT`.

- **Open notes vault.** Run `goto "/?lang=zh-CN"`, click `#mainNav button[data-view="notes"]`, and `wait_visible "#btnNewNote"`. The vault file tree lists seeded notes such as `傅里叶级数`.
- **Create a new note.** Click `#btnNewNote`, `wait_visible "#newNoteTitle"`, fill `#newNoteTitle` with `"验证信号采样"`, fill `#newNoteFolder` with `"数学"`, capture `notes-create-modal` screenshot, and click `#confirmCreateNote`. Wait for `#modalRoot` hidden and `#noteSourceArea` visible.
- **Edit and save Markdown content.** Fill `#noteSourceArea` with `"# 验证信号采样\n\n奈奎斯特采样定理：$f_s \\ge 2 f_{max}$，关联 [[傅里叶级数]]。\n"`, assert `#btnSaveNote` shows dirty dot (`保存 •`), click `#btnSaveNote`, and run `wait_not_text` `"•"` on `#btnSaveNote` so the async save finishes cleanly.
- **Verify live preview.** Assert `#noteLivePreview` contains `"奈奎斯特采样定理"` and `"傅里叶级数"`.
- **Confirm disk and API side effects.** Run `vault_check` on `rel_path: "数学/验证信号采样.md"` containing `"奈奎斯特采样定理"`, and `api_check` on `/api/notes/list` containing `"验证信号采样"`.
- **Search and reopen after reload.** Run `reload`, click `#mainNav button[data-view="notes"]`, wait for `#vaultSearchInp`, fill `#vaultSearchInp` with `"奈奎斯特"`, press `Enter` on `#vaultSearchInp`, wait for `#vaultSearchResults` to contain `"验证信号采样"`, click `#vaultSearchResults [data-res-path="数学/验证信号采样.md"]`, and run `wait_value` on `#noteSourceArea` (`value: "奈奎斯特采样定理"`, `contains: true`) so the async note load completes.
- **Proof.** Capture `notes-saved.aria.txt`, `notes-saved.png`, and `notes-search.png`.

## Gotchas

- `#vaultSearchInp` executes hybrid search on `Enter` (`keydown`), not on `input`; always send `press` `Enter` after `fill`.
- When `profile.major` is empty (the default after `--seed-demo`), `#newNoteFolder` defaults to `学习笔记`. Set `#newNoteFolder` explicitly in your journey if you assert a specific folder path.
- Unsaved editor changes are cached in `sessionStorage` (`kw_note_unsaved_v1`). A reload without clicking `#btnSaveNote` may still show the dirty draft in the textarea while the file on disk is unchanged—always verify persistence via `vault_check` or `api_check`.
- On mobile (`<= 860px`), the vault defaults to `preview` mode (`notes_view.js`) and the file tree is inside a drawer opened via `#btnMobileVaultTree`.
