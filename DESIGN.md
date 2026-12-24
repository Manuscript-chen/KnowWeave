---
name: KnowWeave (知络)
description: Thin-line paper-and-ink study workbench with restrained geometric motion, zero-build CSS @layer architecture, and separate desktop/mobile ergonomics across 7 primary destinations.
colors:
  amber-accent: "#9A521E"
  amber-accent-dark: "#DFA05B"
  indigo-accent: "#3B52A4"
  indigo-accent-dark: "#8BA1F2"
  paper-bg: "#F5F0E6"
  paper-elevated: "#FDFBF7"
  paper-subtle: "#ECE5D7"
  ink-primary: "#201B15"
  ink-secondary: "#584D41"
  ink-muted: "#685C4E"
  hairline: "#E1D9C8"
  hairline-strong: "#CCC0AA"
  obsidian-paper: "#15120F"
  obsidian-elevated: "#201C17"
  obsidian-subtle: "#29231D"
  ink-light: "#F0EAE0"
  ink-light-secondary: "#C5B9A9"
  ink-light-muted: "#AA9E8D"
  status-ok: "#3E7256"
  status-warn: "#925B20"
  status-err: "#B0493F"
  status-idea: "#70558A"
  emerald-accent: "#1F6E54"
  cyan-accent: "#186980"
  violet-accent: "#6B469B"
  rose-accent: "#A83E4B"
  graphite-accent: "#33302C"
typography:
  display:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "25px"
    fontWeight: 650
    lineHeight: 1.26
    letterSpacing: "-0.022em"
  headline:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "20px"
    fontWeight: 600
    lineHeight: 1.32
    letterSpacing: "-0.018em"
  title:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "16.5px"
    fontWeight: 600
    lineHeight: 1.38
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.72
    letterSpacing: "0em"
  label:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0.01em"
  mono:
    fontFamily: "JetBrains Mono, Cascadia Code, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0.02em"
rounded:
  sm: "6px"
  compact: "8px"
  md: "10px"
  card: "12px"
  lg: "16px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.amber-accent}"
    textColor: "{colors.paper-elevated}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "0 15px"
    height: "34px"
  button-secondary:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "0 15px"
    height: "34px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink-secondary}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "34px"
  card-surface:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.card}"
    padding: "18px 20px"
  input-field:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "35px"
  chip-neutral:
    backgroundColor: "{colors.paper-subtle}"
    textColor: "{colors.ink-secondary}"
    typography: "{typography.mono}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
  nav-item-active:
    backgroundColor: "color-mix(in srgb, var(--accent) 12%, transparent)"
    textColor: "{colors.amber-accent}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    height: "34px"
    padding: "0 10px 0 8px"
  function-ball:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.pill}"
    size: "44px idle core / 52px expanded petals (opt-in via interaction.floating_ball, default off on mobile)"
  mobile-menu-trigger:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.pill}"
    size: "40x40px circular button inside unified 48px mobile topbar"
---

# Design System: KnowWeave (知络)

## Overview

**Core Visual Direction: "The Draftsman's Study Paper"**

KnowWeave is an offline-capable, public-facing bilingual (`zh-CN` / `en`) personal study workbench built around ruler-clean hairlines, archival paper surfaces, and quiet ink typography. Every screen behaves like a well-kept notebook on a calm desk: structural clarity comes from crisp 1px dividers, measured whitespace, and single-stroke geometry rather than heavy cards, glowing panels, or decorative glass blur.

Desktop and mobile are intentionally designed as distinct ergonomic instruments rather than stretched copies of one another. On desktop, a single persistent grouped sidebar anchors seven aligned primary destinations (`今日`, `对话`, `笔记`, `知识网`, `练习`, `网课`, `设置`) beside a generous 780px reading column and draggable side inspectors. On mobile (`<= 860px`), primary navigation follows **Scheme 2**: every primary page shares a unified `48px` topbar with a top-left `40×40px` circular `≡` menu button (`.kw-mob-menu-btn`) that slides out the shared navigation drawer (`#sidebar.mob-open`, housing all 7 matched `#mainNav` destinations, recent chats, new/incognito chat controls, and theme switch). The radial floating ball is an opt-in enhancement (`interaction.floating_ball`, default `false` on mobile, strictly `pointer-events: none; visibility: hidden;` when off), and legacy `#mobileTabbar` markup remains deleted.

Visual restraint is a hard product invariant. KnowWeave explicitly rejects glassmorphism (`backdrop-filter`), nested double-border cards ("card-inside-card"), multiple competing solid primary buttons on one screen, developer jargon in learner UI, neon glows, particle fields, 3D heroes, photographic backgrounds, bottom tab bars or floating docks on mobile, and colorful system emojis—replacing every icon with uniform 1.5px mathematical line art.

**Key Characteristics (verified 2026-12-22 against live implementation):**
- **Whole-App 7-Page Visual & Intuition Constitution:** Primary content occupies `>= 75%` of the initial viewport across all 7 destinations; zero nested double borders; at most 1 solid accent primary CTA per screen; progressive disclosure hides zero-count tags, ready-state diagnostic banners, and developer controls; mobile subpages transition via horizontal push (`translateX`, `240ms var(--ease-out)`) while drawers/sheets dock full-width at bottom (`translateY`, `220ms var(--ease-out)`); all mobile form inputs enforce `font-size >= 16px`, and visual `:hover` states stay scoped inside `@media (hover: hover) and (pointer: fine)`.
- **Paper-and-Ink Surfaces, Scheme-A Recessed Stage & Zero-Build `@layer` Architecture:** Three curated token-only skins—书卷 (`atelier`, default), 纸墨 (`classic`), and 素白 (`pure`)—plus `light + atelier + amber (#9A521E)` default. Desktop pairs a borderless unified topbar and grouped sidebar on the shared `.shell` outer ground (an austere L-shaped frame) around an inset `16px`-rounded `#mainStage` paper canvas that directly hosts `#shaderBg` (`z-index: 0`), cleanly clipped without upper-left seam steps. Stylesheets are governed by `frontend/css/tokens.css` and native CSS `@layer` layering (`0` active `backdrop-filter`, `0` business `!important`).
- **Today Segmented 7:5 Bento Grid & Dynamic Scroll Edge Fades:** Today Home arranges its 8 modular cards in segmented independent `7fr : 5fr` Bento bands with crisp `9px` gaps (collapsing to a single ordered column on mobile `<= 860px`), supporting live drag-reorder, size switching, presets, and a dedicated "当前必复习 · 稳节奏" guard card. Scrollable surfaces use unified pure-CSS `mask-image` edge fades (`data-edge-fade="x"|"y"`, `38px` top fade on primary desktop scroll pages; never placed on opaque overlay shells like `#graphDrawer`) with zero glass blur.
- **Hairline & Numbered Lists:** Uniform 1px structural rules, 1.5px line icons, and fixed-length horizontal dashes paired with tabular-numeral indices (`01`, `02`, `03`) organize plans, notes, and question sets without card bloat.
- **Restrained Mathematical Motion:** A unified 4-step duration scale (120ms / 240ms / 320ms / 480ms) and 4 user-controlled motion tiers (`关闭 / 轻柔 / 标准流动 / 跟随鼠标`) keep center reading-zone shader contrast `<= 4.0%` (`~3.2%` baseline; outer accent rim peak `<= 6.2%`) and default mobile WebGL2 to static low-power frames with an explicit user opt-in toggle and automatic low-FPS fallback.
- **ChatGPT-Caliber Settings & "自定义知络" 4-Section Architecture:** Settings replace sprawling card walls with a prominent top "自定义知络" hero card, a clean 54px grouped single-row list (`icon + label + current value + ›`, pushing into dedicated subpages), and a floating solid-surface bottom "搜索设置" capsule (`0` blur). "自定义知络" unifies 4 sections: `个性与讲解风格` (with aligned `.kw-tri-seg` 3-step rails and multi-line habits), `我的记忆档案` (`MEMORY.md` persisted locally with `[阅读 | 编辑 .md]` toggle, highest manual-edit priority, zero-KV-overhead `<user_memory_archive>` injection, and floating bottom "询问或更新" capsule), `图解与事例配图` (single source of truth replacing conflicting chat switches), and `技能与扩展` (compact enabled strip + clean toggle list).
- **Streamlined 13→3 Anti-Jump Chat Composer, Borderless Visual Examples & Three-Tier Graph:** Both desktop and mobile chat composers reduce 13 cluttered toolbar buttons to **3 core groups** (left circular `+` menu/sheet + clean anti-jump input with dismissible active chips + right voice & send/stop) while preserving desktop's floating translucent-gradient `.composer-dock` and `.messages-scroll` edge fades. Stepboards compose freely alongside deep prose, RAG `[n]` citations, borderless locally cached `.kw-inline-figure` visual examples, interactive `plot` widgets (with live readouts, markers, presets, and touch scrubbing), inline expandable coding blocks, and on-demand `plan_state` trackers. Knowledge graphs render a three-tier topology (`L1 Subject Hubs → L2 Branch Tags & Concepts → L3 Note Leaves & Dashed Unresolved Ghosts`, defaulting to subject-clustered `force` with safe `fitCamera` on large mobile graphs to eliminate blank frames) with high-contrast theme-synced subject palettes.

## Colors

KnowWeave pairs warm archival paper neutrals (and deep ink-slate dark equivalents) with a single interchangeable accent selected from seven high-contrast palettes—every combination verified at `>= 4.5:1` text contrast across all three skins in both light and dark modes. Mobile replaces native `<input type="color">` pickers with a custom tactile HSV palette sheet.

### Primary
- **Amber Ink** (`amber-accent` `#9A521E` in light, `amber-accent-dark` `#DFA05B` in dark): Default primary action fill paired with `atelier` (书卷), active short-dash indicator, progress ring fill, and focused knowledge-graph branch trace. Swap freely with six peer mineral-ink accents—黛青 (`indigo` `#3B52A4`), 松绿 (`emerald` `#1F6E54`), 青瓷 (`cyan` `#186980`), 绛紫 (`violet` `#6E42A8`), 丹红 (`rose` `#B83B33`), and 石墨 (`graphite` `#434A54`)—or pick from six curated light/dark presets (`COLOR_MOOD_PRESETS`) without touching any layout token.

### Neutral
- **Archival Paper** (`paper-bg`) / **Obsidian Paper** (`obsidian-paper`): Primary application canvas and desktop sidebar ground.
- **Crisp Sheet** (`paper-elevated`) / **Slate Sheet** (`obsidian-elevated`): Elevated cards, floating popovers, modals, and mobile bottom sheets.
- **Muted Wash** (`paper-subtle`) / **Deep Wash** (`obsidian-subtle`): Quiet recessed fills for chips, code spans, and secondary insight bars.
- **Carbon Ink** (`ink-primary`), **Graphite Ink** (`ink-secondary`), and **Pencil Gray** (`ink-muted`) — paired with **Chalk Ink** (`ink-light`), **Silver Ink** (`ink-light-secondary`), and **Muted Slate** (`ink-light-muted`) in dark mode: Three-tier typographic hierarchy ensuring `>= 4.6:1` contrast even on tertiary metadata and completed strikethrough items.
- **Rule Line** (`hairline`) and **Control Line** (`hairline-strong`): 1px dividers separating list rows, sidebar groups, and resting borders.

### Semantic Status
- **Jade Mastery** (`status-ok`), **Ochre Review** (`status-warn`), **Vermilion Mistake** (`status-err`), and **Iris Connection** (`status-idea`): Used strictly inside 5.5px status dots, 16px linear Status Marks, and mastery indicators—never as saturated full-bleed card backgrounds.

### Named Rules
**The Accent-Only Theme Rule.** Switching between the seven color palettes changes only accent tokens (`--accent`, `--accent-text`, `--accent-soft`, `--accent-ink`). Layouts, radii, shadows, and surface warmth remain invariant, and glowing cards are prohibited.

**The Single Solid CTA Rule.** Each visible view permits at most one solid `--accent`-filled primary button. Secondary controls use elevated paper fills with 1px `--line` strokes or borderless ghost styling, keeping accent area `<= 10%` of the viewport.

**The Skin-As-Token-Set Rule.** The three skins (`classic`, `pure`, `atelier`) must all be completely populated across light/dark layers, overriding only ground/surface/ink/line/status color tokens and body serif family without changing column widths, border radii, or accent hues.

## Typography

**Display & UI Font:** Inter paired with HarmonyOS Sans SC, PingFang SC, and Noto Sans CJK SC (system sans-serif fallback).
**Reading Serif (Optional / 书卷 Skin):** Source Han Serif SC, Noto Serif SC, and Songti SC with Georgia fallback.
**Code & Tabular Font:** JetBrains Mono with Cascadia Code and Consolas fallback.

**Character:** Clean geometric Latin proportions harmonized with high-legibility Chinese humanist sans-serifs, with native `text-autospace: normal` inserting subtle `1/8 em` breathing room at CJK–Latin/numeral script boundaries (explicitly disabled via `text-autospace: no-autospace` inside `pre`, `code`, `.mono`, and `.vault-source`). Monospace is reserved for two-digit list indices, code blocks, timestamps, and live progress counters using `font-variant-numeric: tabular-nums`. Dark surfaces apply optical halation compensation (`--reading-lh: 1.76`, `--reading-ls: 0.005em`) so light-on-dark CJK strokes remain airy. Both body font size and math formula scale respond smoothly across desktop and mobile.

### Hierarchy
- **Display** (650 weight, 25px, 1.26 line-height): Welcome greeting headlines and primary study hero titles.
- **Headline** (600 weight, 20px, 1.32 line-height): Mobile page greetings and major section headings.
- **Title** (600 weight, 16.5px, 1.38 line-height): Modal titles, card headers, and settings view titles.
- **Body** (400 weight, 15px default, user-scalable, 1.72 light / 1.76 dark line-height): AI dialogue prose, Markdown notes (`deep_logic` default, `74ch` reading column in full preview), and question stems, constrained to a 780px chat column.
- **Label** (500 weight, 13px desktop / 13.5px–14px mobile, 1.40 line-height): Navigation destinations, buttons, list item titles, and tab labels.
- **Mono / Meta** (500 weight, 12px desktop / 13px mobile, 1.40 line-height): Two-digit numbered list prefixes (`01`), duration markers (`15′`), mastery percentages, and subtle timestamps.

### Named Rules
**The Floor Legibility Rule.** No interactive text or metadata drops below 12px on desktop or 13px on mobile (`<= 860px`), and mobile text inputs stay at 16px to prevent browser focus-zoom.

**The Tabular Counter Rule.** Every numeric indicator—mastery counts, elapsed AI thinking seconds (`2.1 秒`), question-set counts, and list indices—renders with `font-variant-numeric: tabular-nums` so live updates never shift adjacent glyphs.

## Layout

KnowWeave separates desktop (`>= 861px`) and mobile (`<= 860px`) at a single structural breakpoint.

On **desktop**, `.shell` uses a unified `44px` borderless topbar above a 2-column CSS grid: a persistent grouped sidebar (`248px` expanded, `68px` icon-only collapsed, persisted in `localStorage`) sharing the outer `.shell` tray ground with the topbar to form an austere L-shaped frame around the inset `16px`-rounded `#mainStage` (`minmax(0, 1fr)`). Inside `#mainStage`, `#shaderBg` renders directly at `z-index: 0` with clean corner clipping. Today Home renders its 8 modules across segmented independent `7fr : 5fr` Bento bands (`.daily-bento-band-cols`) separated by tight `9px` gaps, automatically collapsing to `.is-single-col` if one column is empty. Chat prose and the floating translucent-gradient bottom composer dock (`.composer-dock`) cap at `780px`, with `.messages-scroll` preserving its smooth bottom edge fade; the composer itself is streamlined from 13 external controls down to **3 core groups** (left circular `+` popover menu, clean multiline input with dismissible active-mode/attachment chips, right voice + send/stop). Multi-step task plans (`plan_state`, 3+ steps) collapse cleanly at the top of active sessions without crowding single-turn chats. Right-hand inspectors (logic chain / code sandbox) sit inside `.chat-workspace` and snap cleanly to three width detents on horizontal drag: `36px` collapsed vertical strip, `360px` standard, and `50%` split.

On **mobile** (`<= 860px`), every primary page mounts a unified `48px` single-row topbar: top-left `40×40px` circular `≡` menu button (`.kw-mob-menu-btn`) + centered page title + at most 1–2 high-frequency right actions (subpages use circular `←` + centered title + confirm/`⋮`). Tapping `≡` slides out `#sidebar.mob-open` as the shared primary navigation drawer (showing all 7 `#mainNav` destinations at top, recent sessions, new/incognito chat triggers, and profile/theme footer). The radial floating ball defaults off (`interaction.floating_ball: false`) with hidden/dimmed states strictly locked to `pointer-events: none; visibility: hidden;`. Today Home Bento bands unwrap (`display: contents`) into a single ordered linear column with zero horizontal overflow. Chat drops multi-tab headers, adopts the same 3-group composer, listens to `visualViewport` to collapse auxiliary strips when the soft keyboard opens (`.is-kb-open`), and wraps Markdown tables in `.kw-table-wrap` horizontal scrollers. Mobile subpages enter via `240ms` horizontal `translateX` push transitions; Bottom Sheets—chat logic-chain inspector (`76dvh` true fixed overlay hiding `.composer-dock` while open), mini content store, graph filter/legend sheet, and opaque `#graphDrawer` (edge fade scoped only to inner `.graph-drawer-body`)—dock full-width at `bottom: 0` with `16px 16px 0 0` top corners and `220ms` `translateY` motion. All mobile editable inputs enforce `font-size: 16px`, modal footers (`.modal-foot`) stay pinned, and toasts clear the `48px` topbar + safe-area inset.

Scrollable regions across both desktop and mobile apply unified pure-CSS `mask-image` edge fades via `data-edge-fade="x"|"y"` (`38px` top / `30px` bottom on desktop primary scroll pages, `32px` top / `56px` bottom on mobile; `24–42px` on horizontal rails), preserving clean transparency over Scheme-A paper motifs without `backdrop-filter` (never applied to opaque floating shells). Spacing follows a 4px rhythm (`4 / 8 / 12 / 16 / 24px`, plus `9px` Today Bento grid gaps) with density adjustment support, and vertical layering adheres to an explicit 9-step z-index scale (`base: 1`, `sticky: 20`, `sidebar: 40`, `sheet: 100`, `ball: 140`, `overlay: 180`, `modal: 220`, `popover: 280`, `toast: 340`) with zero bare elevated z-index overrides outside `@layer`.

## Elevation & Depth

Surfaces are **flat by default**. Depth between structural regions (sidebar, workspace, cards, list rows) is communicated through 1px `--line` borders and subtle tonal shifts between `--bg`, `--bg-elev`, and `--bg-subtle` rather than drop shadows. Ambient shadows appear strictly on transient floating layers—popovers, anchored mini-windows, mobile bottom sheets, modals, and top toasts—never on resting cards, and `backdrop-filter` blur is prohibited everywhere (`0` active blur rules).

### Shadow Vocabulary
- **Resting Lift** (`0 1px 2px rgba(15, 15, 20, 0.04)`): Minimal edge definition on primary action groups and sticky controls.
- **Floating Surface** (`0 12px 36px rgba(15, 15, 25, 0.11), 0 1px 3px rgba(15, 15, 25, 0.06)`): Modals, popovers, anchored desktop material mini-window (`368×488px`), floating toasts, and mobile sheets.

### Named Rules
**The Single-Border Rule.** Any content block carries at most one outer 1px border. Nested sub-sections inside a card use a 1px horizontal divider (`border-top`) or `--bg-subtle` tonal fill—never a second boxed border.

**The Zero-Glass Rule.** Decorative `backdrop-filter: blur(...)` is banned across sidebars, modals, composers, HUD bars, and backdrops. Scrims use solid semi-transparent ink or paper veils (`rgba(10, 12, 20, 0.38)` or 72% paper veil for the function ball).

## Shapes

Corners follow a **concentric curvature scale** ($R_{\text{outer}} \ge R_{\text{inner}}$) shared identically across all three skins:
- **Small (`6px`):** Status chips, compact badges, inline code spans, and blockquotes.
- **Compact (`8px`):** Compact buttons (`.btn.sm`), square toolbar `.icon-btn` controls, segmented-control buttons, and inner code/table/math containers nested inside cards.
- **Medium (`10px`):** Standard buttons, segmented-control rails, text inputs, selects, and sidebar list items.
- **Card (`12px`):** Resting cards (`.card`, `.daily-hero`, `.starter-card`, `.widget-card`), keeping outer containers rounder than the `8–10px` controls inside them.
- **Large (`16px`):** Inset `#mainStage` canvas, floating panels, modals, desktop material mini-window, chat composer dock, and mobile bottom sheets.
- **Pill (`999px`):** Function ball core, circular mobile topbar triggers, and status dots.

Line weights follow a strict **3-step stroke grammar**: `1px` for structural borders, tree trunk guides, and list dividers; `1.5px` for all geometric SVG icons (`icons.js`) and progress rings; `2px` exclusively for `:focus-visible` keyboard rings and active tab underlines.

### Named Rules
**The No-Side-Tab Rule.** Never attach a thick colored vertical bar (`border-left: 3px`) to one side of a rounded card or list row. Indicate active or semantic state with a full 1px border, a subtle `--accent-soft` tint, a 5.5px leading status dot, or a fixed-length 8px horizontal thin dash.

## Components

Every component prioritizes quiet tactile clarity: visual `:hover` feedback stays strictly inside `@media (hover: hover) and (pointer: fine)` (changing color only, never shifting or lifting elements, and never sticking on touchscreens), exit transitions run equal to or faster than entrances, and motion degrades to 120ms opacity-only under `data-motion="0"` or `prefers-reduced-motion: reduce`.

### Buttons
- **Shape & Platform-Separated Proportions:** Medium corners (`8px` radius on `.btn`, `6.5px` concentric radius on `.btn.sm`); desktop (`>= 861px`) fine-pointer controls use `30px` height (`padding: 0 11.5px`, leading-icon optical nudge `10px`), `.sm` `27px` (`0 9.5px`), `.lg` `34px` (`0 15px`), and `28×28px` toolbar `.icon-btn`; mobile (`<= 860px`) thumb controls scale separately to `33px` `.btn` (`0 12px`), `29px` `.btn.sm` (`0 9.5px`, keeping dense header strips and modal actions crisp without oversized brick buttons), `34×34px` circular topbar buttons (`.kw-mob-circle-btn`), `34px` inputs with `13px` placeholders, and unified `14px` horizontal page gutters across all 7 destinations.
- **Primary:** Solid `--accent` fill with high-contrast `--accent-ink` text; strictly one per screen.
- **Secondary / Ghost:** `--bg-elev` surface with 1px `--line` stroke (secondary) or transparent fill transitioning to `--bg-hover` on hover (ghost).
- **Focus:** `2px solid var(--accent)` outline with `2px` offset shown solely on `:focus-visible`.

### Numbered Thin-Line Lists & Spring Check
- **Structure:** Compact rows separated by 1px `--line` dividers—never wrapped in per-row rounded cards. Each row leads with a fixed 8×1px horizontal dash, a two-digit tabular index (`01`), and content; active state turns only the dash and index to `--accent` without extending the dash or shifting text.
- **Spring Check (Today Plan):** 18×18px square (`4px` radius, `1.25px` border) that fills from center (`120ms`), draws a checkmark (`200ms`), and sweeps a delayed strikethrough while shifting completed text to `--ink-3` (never lowering opacity). Mobile row height `>= 44px`.

### Status Mark
- **Structure:** Reusable 18×18px single-stroke SVG ring (`1.35px`–`1.45px` stroke) encoding three states: dashed neutral ring (pending), rotating `--accent` arc (running, animated only while live work executes), and solid ring with `--ok` checkmark (done). Used across material downloads, today plan rows, multi-step `plan_state` trackers, and AI tool execution steps.

### AI Thought Line
- **Structure:** Replaces boxed thinking bubbles with a single quiet line: while streaming, a slow `2.4s` breathing dot beside `思考中 · 2.1 秒`; on settle, folds over `350ms` (`grid-template-rows`) into `思考 3.5 秒 · N 步`. Expanding reveals steps tethered to a 1px vertical left hairline.

### Cards & Floating Mini-Windows
- **Cards:** `6px` radius, `--bg-elev` surface, 1px `--line` border, flat at rest; card-to-modal expansion uses a `320ms` `--ease-out` FLIP transform (`220ms` reverse on close).
- **Content Store (`资料商城` inside `练习`):** Streamlined single-row category tabs plus a filter drawer (eliminating stacked multi-row filter walls) and hairline `.kw-spinner-ring` loaders (replacing ambiguous `◌` glyphs), paired with an anchored `368×488px` desktop mini-window or full-width edge-to-edge mobile Bottom Sheet (`bottom: 0`, `border-radius: 16px 16px 0 0`) with compact `44px`/`52px` file rows, `24px` scroll fades, single-row `240ms` accordion expansion, and keyboard `ArrowUp/Down/Enter/Esc` navigation.

### Inline Borderless Visual Example (`.kw-inline-figure`) & Interactive `plot` Controls
- **Borderless Inline Visual Example (`.kw-inline-figure`):** Replaces boxed figure cards with zero outer border and transparent `.kw-inline-figure-media` surface (`border: 0`, `background: transparent`), retaining only `6px` image corners (`max-height: 340px`, `object-fit: contain`, `zoom-in` lightbox preview) and a subtle top-right floating "存笔记" action button (hover/focus reveal on desktop, quiet persistent visibility on touch). The footer `.kw-inline-figure-cap` wraps naturally (`flex-wrap: wrap`, `white-space: normal`, `overflow: visible`) so inline KaTeX formula captions and the verified `https://` source link never clip on `390px` viewports. Strictly permits `/api/media/visual-cache/<hex>` local cache paths only.
- **Upgraded Interactive `plot`:** Pairs parameter sliders (`params`) with live `tabular-nums` value readouts, a one-click reset control, optional `presets` comparison capsules, optional key-point `markers` rendered directly on curves during slider updates, and pointer/touch crosshair guides (`touch-action: pan-y`) showing live `(x, y)` coordinates in the upper-right canvas corner without changing plot height.

### Desktop Download Queue & Warm-Paper Update Transfer Card
- **Store Download Queue (`.kw-dl-queue-panel` & `.kw-dl-card-prog`):** On desktop connected mode, the store header adds a restrained `#btnStoreDownloadQueue` capsule (`下载任务` when idle; active count + live `tabular-nums` speed when running) opening an anchored `400px` wide popover panel (`max-height: 460px`, `--z-popover`, `--bg-elev`, `1px solid var(--line)`, `0` blur) for active, completed, failed, and cancelled jobs with cancel, retry, jump-to-use, and clear-finished actions. Downloading cards replace indeterminate placeholders with a compact 3-row `.kw-dl-card-prog` block (stage + mirror badge + `pct%`, 6px determinate bar, bytes/speed/ETA + inline cancel).
- **About Page Update Transfer Card (`.kw-update-transfer-card`):** Warm-paper flat transfer card displaying live phase (`downloading` / `verifying` / `preparing` / `done`), determinate progress rail, `tabular-nums` percentage/speed/ETA, mirror badge, cancel/retry controls, and—on completion—a subtle `--ok`-tinted confirmation state with a 12-char monospace `SHA-256` digest.

### ChatGPT-Caliber Settings, "自定义知络" 4-Section Architecture & Anti-Jump Composer / Guard Banner
- **Settings Index (54px Single-Row List + Bottom Search):** Leads with a soft rounded "自定义知络" hero card, followed by grouped `54px`-tall hairline rows (`20px` icon + label + current value + `›`) that push into focused subpages (appearance, fonts, motion, button feel + optional `floating_ball` toggle, Home Bento layout, models, sync, privacy, and isolated developer "高级选项"), anchored above a floating solid-surface "搜索设置" capsule (`font-size: 16px`, `0` blur).
- **"自定义知络" 4 Sections:**
  1. **个性与讲解风格:** Base tone select + 4 strictly aligned 3-step segmented tracks (`.kw-tri-seg` inside a fixed grid: `更少 / 默认 / 更多` for `语气温度`, `引导深度`, `标题和列表`, `事例图与类比`) + 4000-char custom instructions `<textarea>` with live counter and quick example chips + collapsible multi-line subject habits (rendering only populated subjects, zero empty tag walls).
  2. **我的学习画像 / 我的记忆档案 (`MEMORY.md`):** Borderless editorial-prose layout backed by a real local editable `MEMORY.md` file with a `[阅读 | 编辑 .md]` mode switch (`PUT /api/learn/profile-summary/markdown`; user manual edits hold highest priority and are never overwritten on refresh, injecting live into T1 tutoring via dynamic `<user_memory_archive>` with zero KV-cache overhead), top `⋮` overflow menu housing saved-memory / chat-history switches and raw memory management, and a floating bottom "询问或更新" capsule with inline update receipt.
  3. **图解与事例配图:** Single source of truth governing diagram richness (`精简文字 / 按需配图 / 每讲必配`), Stepboard toggle, and real visual example cards—replacing conflicting chat toolbar buttons.
  4. **技能与扩展:** Compact horizontal strip of active skill icons, clean single-row toggle list without code-block walls, and bottom search capsule.
- **Anti-Jump 13→3 Chat Composer, Atomic Tutor Mark & Guard Banners (`.kw-incognito-bar` / `.kw-guard-banner.is-warn`):** Both desktop and mobile composers present 3 core groups (`+` action menu/sheet, clean input with dismissible active chips, voice + send/stop) while preserving desktop's floating translucent-gradient `.composer-dock`. Textareas grow monotonically without height bounce during typing or IME composition (mobile adopts a generous two-row composer with initial `<textarea>` height `>= 44px` spanning ~93% width). Assistant messages display the 3-ellipse atomic tutor mark (`ICONS.tutorMark`) and retain Fourier epicycle motion (`mountEpicycleSpinner`) even at `bgMotion=0`. Incognito sessions show a restrained hairline `.kw-incognito-bar` banner; storage persistence warnings (`.kw-guard-banner.is-warn`) dock cleanly beneath the mobile topbar (`top: calc(var(--kw-safe-top) + var(--mob-topbar-h) + 8px)`), automatically hide with `pointer-events: none` whenever `#view-chat.active`, `#sidebar.mob-open`, or modals are active, and persist a 7-day dismissal timestamp on close.

### Navigation
- **Desktop Unified Grouped Sidebar:** `248px` expanded / `68px` collapsed (`localStorage` persisted), permanently visible across all views within the L-shaped `.shell` outer tray. Top group holds **seven labeled destinations** (`今日`, `对话`, `笔记`, `知识网`, `练习`, `网课`, `设置`) with fixed 8px dash indicators; below a 1px divider sit new-chat (with mode menu including temporary incognito chat), search, collapsible `置顶` / `会话` groups, and the profile footer (quick skin/theme switches sit cleanly in the unified topbar).
- **Mobile Unified Navigation Drawer (Scheme 2 Default) & Optional Function Ball:** All 7 primary pages display a `40×40px` circular `≡` trigger (`.kw-mob-menu-btn`) at the left of a unified `48px` topbar, sliding open `#sidebar.mob-open` with all **7 matched `#mainNav` destinations** prominently pinned above recent sessions, new/incognito chat triggers, and the theme/profile footer. The radial function ball (`44×44px` idle core / `52×52px` petals) remains available strictly as an opt-in setting (`interaction.floating_ball`, default `false`); whenever off or hidden, `#spiroCoreHit` and its container enforce `pointer-events: none; visibility: hidden;` so zero bottom clicks are intercepted.

### Dynamic Geometric Background
- **Primary Motif (Scheme A Inside `#mainStage`):** WebGL2 circle-inversion flow grid (`圆反演流线网格`) mounted inside `#mainStage` (`z-index: 0`) and clipped cleanly by the stage's `16px` corners so the outer L-shaped frame stays serene. Contrast over reading zones stays capped at `<= 4%` (`~3.2%` baseline) via radial center attenuation. Four tiers: `关闭` (static), `轻柔` (`0.48×` desktop slow flow; static default on mobile), `标准流动` (`1.05×` desktop; opt-in toggle on mobile with auto-throttle fallback), `跟随鼠标` (desktop pointer; hidden on touch-only mobile & static textures). Pauses when hidden, hides in focus mode, and forces tier 0 under `prefers-reduced-motion`. Empty welcome states layer sparse monochrome ink/paper star dots (28 desktop with rare `6–10s` monochrome streak; 14 static mobile).

## Do's and Don'ts

### Do:
- **Do** keep all **7 destination names** identical across desktop sidebar, mobile unified navigation drawer (`#sidebar.mob-open` via `.kw-mob-menu-btn`), optional floating ball, page headers, and Command Palette: `今日`, `对话`, `笔记`, `知识网`, `练习`, `网课`, `设置`, with `资料商城` housed inside `练习` (top tab + contextual mini-window).
- **Do** uphold the 7-page visual constitution: keep `>= 75%` first-screen primary content, use unified `48px` mobile topbars with `40×40px` circular `≡` triggers, dock mobile Bottom Sheets full-width at `bottom: 0`, enforce `font-size >= 16px` on mobile inputs, and wrap `:hover` rules in `@media (hover: hover) and (pointer: fine)`.
- **Do** use unified CSS motion tokens (`--dur-micro` 120ms, `--dur-comp` 240ms, `--dur-layout` 320ms, `--dur-story` 480ms, `--ease-out`, `--ease-in-out`, `--stagger` 30ms), `240ms` horizontal `translateX` subpage pushes, and `220ms` `translateY` Bottom Sheets, animating only `transform` and `opacity`.
- **Do** ensure every text/background pairing across all 7 accents × 3 skins × light/dark meets `>= 4.5:1` WCAG AA contrast, using `--accent-text` when accent text sits on `--bg-subtle`.
- **Do** use uniform 1.5px single-stroke SVG icons from `frontend/js/icons.js`, custom mobile HSV color sheets, and `tabular-nums` for all counters and numbered indices.
- **Do** preserve desktop's floating translucent-gradient bottom chat composer dock (`.composer-dock`), `.messages-scroll` edge fades, Scheme-A `#shaderBg` inside `#mainStage` with the L-shaped frame, `9px` Today Bento grid spacing, and `data-edge-fade` pure-CSS scroll fades without adding `backdrop-filter` or business `!important`.

### Don't:
- **Don't** keep or add any bottom tab bar (`#mobileTabbar`) or floating dock on mobile, and never leave `pointer-events: auto` on hidden optional floating-ball controls (`interaction.floating_ball` defaults to `false`).
- **Don't** stack nested card-inside-card double borders, place more than one solid primary accent CTA on a single screen, apply `mask-image` to opaque floating drawer shells (like `#graphDrawer`), or expose raw developer jargon in learner-facing UI.
- **Don't** apply `backdrop-filter` glass blur, gradient glow buttons, colored neon shadows, 3D heroes, particle bursts, or photographic backgrounds.
- **Don't** load unverified external `http(s)` image URLs inside `.kw-inline-figure`—only `/api/media/visual-cache/<hex>` local cache paths are permitted.
- **Don't** place thick single-side accent borders (`border-left: 3px`) on rounded boxes, or wrap compact list rows inside individual rounded cards.
- **Don't** alter layout, radii, column widths, or shadows when switching color palettes or skins, and never elongate hover dashes or shift hovered elements' position.
- **Don't** use colorful system emojis in UI chrome, or exceed `4%` luminance contrast on animated backgrounds over study text.
- **Don't** style non-clickable metadata (question types, counters, static tags, preview samples) as pill capsules (`999px`) or fake `pointer-events: none` buttons; every button-like surface must perform a real action with clear tactile press feedback.
- **Don't** place status dots (`5px` circles or `●`) on static categories, note titles, or counts—reserve dots strictly for genuine live/connection/mastery status.
- **Don't** show a "跟随鼠标" motion toggle for static/non-interactive backgrounds (such as `纯色静谧`) or on touch-only mobile viewports.
