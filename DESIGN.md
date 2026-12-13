---
name: KnowWeave (知络)
description: Thin-line paper-and-ink study workbench with restrained geometric motion, zero-build CSS @layer architecture, and separate desktop/mobile ergonomics across 7 primary destinations.
colors:
  amber-accent: "#9A521E"
  amber-accent-dark: "#DFA05B"
  indigo-accent: "#3B52A4"
  indigo-accent-dark: "#8BA1F2"
  paper-bg: "#F6F2E9"
  paper-elevated: "#FBF8F1"
  paper-subtle: "#ECE6D8"
  ink-primary: "#1C1A17"
  ink-secondary: "#57524A"
  ink-muted: "#6B655B"
  hairline: "#DDD6C7"
  hairline-strong: "#C5BCAE"
  obsidian-paper: "#161513"
  obsidian-elevated: "#1E1C19"
  obsidian-subtle: "#26231F"
  ink-light: "#ECE7DD"
  ink-light-secondary: "#AFA79B"
  ink-light-muted: "#8C8478"
  status-ok: "#1F6E54"
  status-warn: "#9B6428"
  status-err: "#B83B33"
  status-idea: "#6E42A8"
  emerald-accent: "#1F6E54"
  cyan-accent: "#186980"
  violet-accent: "#6E42A8"
  rose-accent: "#B83B33"
  graphite-accent: "#434A54"
typography:
  display:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "24px"
    fontWeight: 650
    lineHeight: 1.26
    letterSpacing: "-0.02em"
  headline:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "19px"
    fontWeight: 600
    lineHeight: 1.32
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "16px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Inter, HarmonyOS Sans SC, PingFang SC, Noto Sans CJK SC, sans-serif"
    fontSize: "14.5px"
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
  md: "10px"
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
    padding: "0 14px"
    height: "32px"
  button-secondary:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink-secondary}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "0 10px"
    height: "32px"
  card-surface:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    rounded: "{rounded.sm}"
    padding: "14px 16px"
  input-field:
    backgroundColor: "{colors.paper-elevated}"
    textColor: "{colors.ink-primary}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "36px"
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
    size: "44px idle core / 52px expanded petals (260px mobile canvas)"
---

# Design System: KnowWeave (知络)

## Overview

**Creative North Star: "The Draftsman's Study Paper"**

KnowWeave is an offline-capable, public-facing bilingual (`zh-CN` / `en`) personal study workbench built around ruler-clean hairlines, archival paper surfaces, and quiet ink typography. Every screen behaves like a well-kept notebook on a calm desk: structural clarity comes from crisp 1px dividers, measured whitespace, and single-stroke geometry rather than heavy cards, glowing panels, or decorative glass blur.

Desktop and mobile are intentionally designed as distinct ergonomic instruments rather than stretched copies of one another. On desktop, a single persistent grouped sidebar anchors seven aligned primary destinations (`今日`, `对话`, `笔记`, `知识网`, `练习`, `网课`, `设置`) beside a generous 780px reading column and draggable side inspectors. On mobile, navigation collapses cleanly to a bottom-center circular function ball (`44×44px` idle core ringed by a `1.5px` daily progress arc, expanding radially to 7 matched `52×52px` petals inside a `260×260px` canvas), keeping sheets thumb-reachable with `>= 96px + safe-area` bottom clearance and deleting legacy `#mobileTabbar` markup.

Visual restraint is a hard product invariant. KnowWeave explicitly rejects glassmorphism (`backdrop-filter`), neon glows, particle fields, 3D heroes, photographic backgrounds, bottom tab bars or floating docks on mobile, and colorful system emojis—replacing every icon with uniform 1.5px mathematical line art.

**Key Characteristics (calibrated to 2026-12-13 target architecture):**
- **Paper-and-Ink Surfaces & Zero-Build `@layer` Architecture:** Three curated token-only skins—书卷 (`atelier`, default), 纸墨 (`classic`), and 素白 (`pure`)—plus `light + atelier + amber (#9A521E)` default. Stylesheets are governed by a single DTCG-structured `frontend/css/tokens.css` source and native CSS `@layer` layering (`0` active `backdrop-filter`, `0` business `!important`) without introducing bundler build steps.
- **Hairline & Numbered Lists:** Uniform 1px structural rules, 1.5px line icons, and fixed-length horizontal dashes paired with tabular-numeral indices (`01`, `02`, `03`) organize plans, notes, and question sets without card bloat.
- **Restrained Mathematical Motion:** A unified 4-step duration scale (120ms / 240ms / 320ms / 480ms) and 4 user-controlled motion tiers (`关闭 / 轻柔 / 标准流动 / 跟随鼠标`) keep center reading-zone shader contrast `<= 4.0%` (`~3.2%` baseline; outer accent rim peak `<= 6.2%`) and default mobile WebGL2 to static low-power frames with an explicit user opt-in toggle and automatic low-FPS fallback.
- **Single-Focus Actions & Dual-Layer Settings:** One solid accent primary CTA per screen. `资料商城` stays anchored inside `练习` top tabs (default full catalog + optional `{ mini: true }` contextual mini-window). All 8 retained fine appearance/interaction controls are wired cleanly across two tiers (4 daily controls at top level + 4 compact layout/audio controls in an adjacent collapsible group).
- **Rich In-Stream Synergy & Obsidian Graph Behavior:** Stepboards compose freely inside chat alongside full theoretical explanations, RAG `[n]` citations, multi-selected skills, inline expandable coding blocks, and on-demand `plan_state` multi-step progress bars. Knowledge graphs preserve Obsidian-grade physics and celebration pulses for newly created notes/concepts, hiding unlearned/unplanned nodes by default with a clear user toggle (discarding legacy dark fog filters).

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

**Character:** Clean geometric Latin proportions harmonized with high-legibility Chinese humanist sans-serifs; monospace is reserved for two-digit list indices, code blocks, timestamps, and live progress counters using `font-variant-numeric: tabular-nums`. Both body font size and math formula scale respond smoothly across desktop and mobile.

### Hierarchy
- **Display** (650 weight, 24px, 1.26 line-height): Welcome greeting headlines and primary study hero titles.
- **Headline** (600 weight, 19px, 1.32 line-height): Mobile page greetings and major section headings.
- **Title** (600 weight, 16px, 1.40 line-height): Modal titles, card headers, and settings view titles.
- **Body** (400 weight, 14.5px desktop / 15px mobile default, user-scalable, 1.72 line-height): AI dialogue prose, Markdown notes (`deep_logic` default), and question stems, constrained to a 780px reading column.
- **Label** (500 weight, 13px desktop / 14px mobile, 1.40 line-height): Navigation destinations, buttons, list item titles, and tab labels.
- **Mono / Meta** (500 weight, 12px desktop / 13px mobile, 1.40 line-height): Two-digit numbered list prefixes (`01`), duration markers (`15′`), mastery percentages, and subtle timestamps.

### Named Rules
**The Floor Legibility Rule.** No interactive text or metadata drops below 12px on desktop or 13px on mobile (`<= 860px`), and mobile text inputs stay at 16px to prevent browser focus-zoom.

**The Tabular Counter Rule.** Every numeric indicator—mastery counts, elapsed AI thinking seconds (`2.1 秒`), question-set counts, and list indices—renders with `font-variant-numeric: tabular-nums` so live updates never shift adjacent glyphs.

## Layout

KnowWeave separates desktop (`>= 861px`) and mobile (`<= 860px`) at a single structural breakpoint.

On **desktop**, `.shell` uses a 2-column CSS grid: a persistent grouped sidebar (`248px` expanded, `56px` icon-only collapsed, persisted in `localStorage`) beside `minmax(0, 1fr)` workspace stage. Chat prose and the composer dock cap at `780px`. Multi-step task plans (`plan_state`, 3+ steps) collapse cleanly at the top of active sessions without crowding single-turn chats. Right-hand inspectors (logic chain / code sandbox) sit inside `.chat-workspace` and snap cleanly to three width detents on horizontal drag: `36px` collapsed vertical strip, `360px` standard, and `50%` split.

On **mobile**, the sidebar becomes an off-canvas session drawer (hiding the desktop nav list and auto-tucking the function ball while open). All primary view switching happens through the bottom-center circular function ball (`44×44px` idle core, `52×52px` expanded radial petals inside a `260×260px` canvas). Every mobile bottom sheet—material mini-window (`<= 64dvh`), knowledge-graph node drawer (`<= 72dvh`), and draggable chat inspector (`48px` bar / `56dvh` half / fullscreen)—floats with `bottom: calc(96px + env(safe-area-inset-bottom))` and `10px` side margins (scroll pages keep `>= 84px + safe-area` clearance) so the function ball always remains unobstructed.

Spacing follows a 4px rhythm (`4 / 8 / 12 / 16 / 24px`) with density adjustment support, and vertical layering adheres to an explicit 9-step z-index scale (`base: 1`, `sticky: 20`, `sidebar: 40`, `sheet: 100`, `ball: 140`, `overlay: 180`, `modal: 220`, `popover: 280`, `toast: 340`) with zero bare elevated z-index overrides outside `@layer`.

## Elevation & Depth

Surfaces are **flat by default**. Depth between structural regions (sidebar, workspace, cards, list rows) is communicated through 1px `--line` borders and subtle tonal shifts between `--bg`, `--bg-elev`, and `--bg-subtle` rather than drop shadows. Ambient shadows appear strictly on transient floating layers—popovers, anchored mini-windows, mobile bottom sheets, modals, and top toasts—never on resting cards, and `backdrop-filter` blur is prohibited everywhere (`0` active blur rules).

### Shadow Vocabulary
- **Resting Lift** (`0 1px 2px rgba(15, 15, 20, 0.04)`): Minimal edge definition on primary action groups and sticky controls.
- **Floating Surface** (`0 12px 36px rgba(15, 15, 25, 0.11), 0 1px 3px rgba(15, 15, 25, 0.06)`): Modals, popovers, anchored desktop material mini-window (`368×488px`), floating toasts, and mobile sheets.

### Named Rules
**The Single-Border Rule.** Any content block carries at most one outer 1px border. Nested sub-sections inside a card use a 1px horizontal divider (`border-top`) or `--bg-subtle` tonal fill—never a second boxed border.

**The Zero-Glass Rule.** Decorative `backdrop-filter: blur(...)` is banned across sidebars, modals, composers, HUD bars, and backdrops. Scrims use solid semi-transparent ink or paper veils (`rgba(10, 12, 20, 0.38)` or 72% paper veil for the function ball).

## Shapes

Corners follow a strict **4-step radius scale** shared identically across all three skins:
- **Small (`6px`):** Cards, status chips, compact badges, table wrappers, and code blocks.
- **Medium (`10px`):** Buttons, segmented controls, text inputs, selects, and sidebar list items.
- **Large (`16px`):** Floating panels, modals, desktop material mini-window, chat composer dock, and mobile bottom sheets.
- **Pill (`999px`):** Function ball core, circular icon controls, and status dots.

Line weights follow a strict **3-step stroke grammar**: `1px` for structural borders, tree trunk guides, and list dividers; `1.5px` for all geometric SVG icons (`icons.js`) and progress rings; `2px` exclusively for `:focus-visible` keyboard rings and active tab underlines.

### Named Rules
**The No-Side-Tab Rule.** Never attach a thick colored vertical bar (`border-left: 3px`) to one side of a rounded card or list row. Indicate active or semantic state with a full 1px border, a subtle `--accent-soft` tint, a 5.5px leading status dot, or a fixed-length 8px horizontal thin dash.

## Components

Every component prioritizes quiet tactile clarity: hover changes color only (never shifting or lifting the element itself), exit transitions run equal to or faster than entrances, and motion degrades to 120ms opacity-only under `data-motion="0"` or `prefers-reduced-motion: reduce`.

### Buttons
- **Shape:** Medium corners (`10px` radius); height `32px` desktop (`.sm` `28px`, `.lg` `36px`; mobile `>= 38px`, compact `.sm` `>= 36px`, with transparent touch-target expansion to `44×44px` on high-frequency mobile controls).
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
- **Content Store (`资料商城` inside `练习`):** Full card catalog view by default in `练习` top tabs (covering K–12 through grad/competition open packs & reference shelves), paired with an anchored `368×488px` desktop mini-window or `<= 64dvh` mobile sheet (`bottom >= 96px`) with compact `44px`/`52px` file rows, `24px` scroll fades, single-row `240ms` accordion expansion, and keyboard `ArrowUp/Down/Enter/Esc` navigation.

### Navigation
- **Desktop Unified Grouped Sidebar:** `248px` expanded / `56px` collapsed (`localStorage` persisted), permanently visible across all views. Top group holds **seven labeled destinations** (`今日`, `对话`, `笔记`, `知识网`, `练习`, `网课`, `设置`) with fixed 8px dash indicators; below a 1px divider sit new-chat, search, collapsible `置顶` / `会话` groups, and the profile/skin/theme footer.
- **Mobile Function Ball:** Bottom-center circular function ball (`44×44px` idle core, `52×52px` expanded radial petals, `260×260px` mobile / `320×320px` desktop local canvas) displaying the current view's geometric icon ringed by a `1.5px` clockwise daily progress arc (`kw:plan-progress`). Tapping pops all **7 matched destinations** radially clockwise from center (`<= 292ms`, ~2% spring overshoot) over a 72% paper veil; collapsing retracts in reverse (`~230ms`).

### Dynamic Geometric Background
- **Primary Motif:** WebGL2 circle-inversion flow grid (`圆反演流线网格`), capped at `<= 4%` contrast over text zones (`~3.2%` baseline) via radial center attenuation. Four tiers: `关闭` (static), `轻柔` (`0.48×` desktop slow flow; static default on mobile), `标准流动` (`1.05×` desktop; opt-in toggle on mobile with auto-throttle fallback), `跟随鼠标` (desktop pointer; hidden on touch-only mobile & static textures). Pauses when hidden, hides in focus mode, and forces tier 0 under `prefers-reduced-motion`. Empty welcome states layer sparse monochrome ink/paper star dots (28 desktop with rare `6–10s` monochrome streak; 14 static mobile).

## Do's and Don'ts

### Do:
- **Do** keep all **7 destination names** identical across desktop sidebar, mobile function ball, page headers, and Command Palette: `今日`, `对话`, `笔记`, `知识网`, `练习`, `网课`, `设置`, with `资料商城` housed inside `练习` (top tab + contextual mini-window).
- **Do** leave at least `96px + env(safe-area-inset-bottom)` bottom clearance on every mobile bottom sheet and drawer so the function ball remains unobstructed and tappable.
- **Do** use unified CSS motion tokens (`--dur-micro` 120ms, `--dur-comp` 240ms, `--dur-layout` 320ms, `--dur-story` 480ms, `--ease-out`, `--ease-in-out`, `--stagger` 30ms) and animate only `transform` and `opacity` with delta-time frame normalization.
- **Do** ensure every text/background pairing across all 7 accents × 3 skins × light/dark meets `>= 4.5:1` WCAG AA contrast, using `--accent-text` when accent text sits on `--bg-subtle`.
- **Do** use uniform 1.5px single-stroke SVG icons from `frontend/js/icons.js`, custom mobile HSV color sheets, and `tabular-nums` for all counters and numbered indices.

### Don't:
- **Don't** keep or add any bottom tab bar (`#mobileTabbar`) or floating dock on mobile—the bottom-center circular function ball is the sole mobile primary navigation.
- **Don't** apply `backdrop-filter` glass blur, gradient glow buttons, colored neon shadows, 3D heroes, particle bursts, or photographic backgrounds.
- **Don't** place thick single-side accent borders (`border-left: 3px`) on rounded boxes, or wrap compact list rows inside individual rounded cards.
- **Don't** alter layout, radii, column widths, or shadows when switching color palettes or skins, and never elongate hover dashes or shift hovered elements' position.
- **Don't** use colorful system emojis in UI chrome, or exceed `4%` luminance contrast on animated backgrounds over study text.
- **Don't** style non-clickable metadata (question types, counters, static tags, preview samples) as pill capsules (`999px`) or fake `pointer-events: none` buttons; every button-like surface must perform a real action with clear tactile press feedback.
- **Don't** place status dots (`5px` circles or `●`) on static categories, note titles, or counts—reserve dots strictly for genuine live/connection/mastery status.
- **Don't** show a "跟随鼠标" motion toggle for static/non-interactive backgrounds (such as `纯色静谧`) or on touch-only mobile viewports.
