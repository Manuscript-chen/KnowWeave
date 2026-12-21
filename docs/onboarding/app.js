/* 知络 KnowWeave · 零基础项目架构可视化与源码闯关学习站交互脚本
 * 零外部 CDN、零 ES Module / fetch 依赖，双击 docs/onboarding/index.html（file://）即可完整交互。
 */
(function () {
  'use strict';

  var DATA = window.ONBOARDING_DATA;
  if (!DATA) return;

  // ==================== 安全本地存储（兼容 file:// 隐私限制） ====================
  var memStore = {};
  function storeGet(key, fallback) {
    try {
      var raw = window.localStorage.getItem(key);
      return raw === null ? fallback : raw;
    } catch (_e) {
      return Object.prototype.hasOwnProperty.call(memStore, key) ? memStore[key] : fallback;
    }
  }
  function storeSet(key, val) {
    memStore[key] = val;
    try {
      window.localStorage.setItem(key, val);
    } catch (_e) {
      // file:// 受限时优雅回退内存态，不抛异常
    }
  }
  function storeGetJson(key, fallback) {
    try {
      var raw = storeGet(key, '');
      return raw ? JSON.parse(raw) : fallback;
    } catch (_e) {
      return fallback;
    }
  }
  function storeSetJson(key, obj) {
    try {
      storeSet(key, JSON.stringify(obj));
    } catch (_e) {}
  }

  // ==================== 全局应用状态 ====================
  var state = {
    tab: 'structure',
    theme: storeGet('kw_ob_theme', 'light'),
    dirPriority: 'all',
    selectedDirId: DATA.structure.directories[0].id,
    dayOneDone: storeGetJson('kw_ob_day1_v1', {}),
    archLayer: 'l1',
    l1Selected: 'domains',
    l2ScenarioId: DATA.architecture.l2[0].id,
    l2StepIndex: 0,
    l2AutoTimer: null,
    l3ModuleId: DATA.architecture.l3[0].id,
    l3BlockId: DATA.architecture.l3[0].blocks[0].id,
    challengeLevel: 'all',
    doneMap: storeGetJson('kw_ob_done_v1', {}),
    draftMap: storeGetJson('kw_ob_drafts_v1', {}),
    glossaryCat: 'all',
    glossaryQuery: '',
    activePopoverTerm: null,
  };

  var GLOSSARY_BY_ID = {};
  DATA.glossary.forEach(function (g) {
    GLOSSARY_BY_ID[g.id] = g;
  });

  // 正文自动首次出现识别词表（按词长降序，防止短词截断长词）
  var AUTO_TERM_PATTERNS = [
    { kw: '双证据评估', id: 'dual-evidence' },
    { kw: '默认拒绝原则', id: 'fail-closed' },
    { kw: 'Fail-Closed', id: 'fail-closed' },
    { kw: 'Frontmatter', id: 'markdown-fm' },
    { kw: 'frontmatter', id: 'markdown-fm' },
    { kw: '自动化测试', id: 'pytest' },
    { kw: '草稿箱把关', id: 'staging-drafts' },
    { kw: '英文错误码', id: 'error-code' },
    { kw: 'SSRF 攻击', id: 'ssrf' },
    { kw: '.gitignore', id: 'gitignore' },
    { kw: 'Markdown', id: 'markdown-fm' },
    { kw: '原子写入', id: 'atomic-write' },
    { kw: '路径穿越', id: 'path-traversal' },
    { kw: '回环地址', id: 'loopback' },
    { kw: '虚拟环境', id: 'venv' },
    { kw: '环境变量', id: 'env-var' },
    { kw: '全文索引', id: 'fts' },
    { kw: '边界坑点', id: 'edge-case' },
    { kw: 'SQLite', id: 'sqlite' },
    { kw: 'pytest', id: 'pytest' },
    { kw: '草稿箱', id: 'staging-drafts' },
    { kw: '错误码', id: 'error-code' },
    { kw: '纯函数', id: 'pure-function' },
    { kw: '双证据', id: 'dual-evidence' },
    { kw: 'CORS', id: 'cors' },
    { kw: 'SSRF', id: 'ssrf' },
    { kw: 'FSRS', id: 'fsrs' },
    { kw: 'FTS5', id: 'fts' },
    { kw: 'JSON', id: 'http-json' },
    { kw: 'HTTP', id: 'http-json' },
    { kw: 'WAL', id: 'sqlite' },
    { kw: 'SSE', id: 'sse' },
    { kw: 'API', id: 'api' },
    { kw: '双链', id: 'wikilink' },
    { kw: '路由', id: 'route' },
    { kw: '前端', id: 'frontend' },
    { kw: '后端', id: 'backend' },
  ];

  // ==================== 工具函数 ====================
  function escHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function makeTermChip(termId, label) {
    var g = GLOSSARY_BY_ID[termId];
    if (!g) return escHtml(label);
    return (
      '<button type="button" class="glossary-term" data-term="' +
      escHtml(termId) +
      '" title="点击或悬停查看「' +
      escHtml(g.term) +
      '」大白话解释">' +
      escHtml(label) +
      '</button>'
    );
  }

  /**
   * 富文本安全渲染：
   * - 解析显式 {{term:id|标签}}
   * - 解析 `行内代码` 与 **加粗**
   * - 在纯文本段中为作用域内首次出现的技术名词自动挂接可点击/悬停的词条按钮
   */
  function renderRich(text, seenTerms) {
    var src = String(text == null ? '' : text);
    var seen = seenTerms || {};
    var tokens = [];
    var re = /(\{\{term:([a-z0-9-]+)\|([^}]+)\}\}|`([^`]+)`|\*\*([^*]+)\*\*)/g;
    var last = 0;
    var m;
    while ((m = re.exec(src)) !== null) {
      if (m.index > last) {
        tokens.push({ type: 'text', val: src.slice(last, m.index) });
      }
      if (m[2] && m[3]) {
        seen[m[2]] = true;
        tokens.push({ type: 'term', id: m[2], label: m[3] });
      } else if (m[4] !== undefined) {
        tokens.push({ type: 'code', val: m[4] });
      } else if (m[5] !== undefined) {
        tokens.push({ type: 'bold', val: m[5] });
      }
      last = re.lastIndex;
    }
    if (last < src.length) {
      tokens.push({ type: 'text', val: src.slice(last) });
    }

    function autoAnnotatePlain(plain) {
      var escaped = escHtml(plain);
      for (var i = 0; i < AUTO_TERM_PATTERNS.length; i++) {
        var entry = AUTO_TERM_PATTERNS[i];
        if (seen[entry.id]) continue;
        var kw = entry.kw;
        var idx = escaped.indexOf(kw);
        if (idx === -1) continue;
        // 避免英文缩写截断英文单词（例如把 APIs 或 HTTPException 中途劈开）
        var isAscii = /^[A-Za-z0-9.-]+$/.test(kw);
        if (isAscii) {
          var beforeCh = idx > 0 ? escaped.charAt(idx - 1) : '';
          var afterCh = idx + kw.length < escaped.length ? escaped.charAt(idx + kw.length) : '';
          if (/[A-Za-z0-9_]/.test(beforeCh) || /[A-Za-z0-9_]/.test(afterCh)) continue;
        }
        // 避免替换已经生成的 HTML 标签内部
        var prefix = escaped.slice(0, idx);
        var openTags = (prefix.match(/<button\b/g) || []).length;
        var closeTags = (prefix.match(/<\/button>/g) || []).length;
        if (openTags > closeTags) continue;

        seen[entry.id] = true;
        var chip = makeTermChip(entry.id, kw);
        escaped = prefix + chip + escaped.slice(idx + kw.length);
      }
      return escaped;
    }

    return tokens
      .map(function (tk) {
        if (tk.type === 'term') return makeTermChip(tk.id, tk.label);
        if (tk.type === 'code') return '<code>' + escHtml(tk.val) + '</code>';
        if (tk.type === 'bold') return '<strong>' + autoAnnotatePlain(tk.val) + '</strong>';
        return autoAnnotatePlain(tk.val);
      })
      .join('');
  }

  // 轻量零依赖 Python 单行语法高亮
  var PY_KEYWORDS = {
    def: 1, async: 1, await: 1, return: 1, if: 1, elif: 1, else: 1, for: 1,
    in: 1, while: 1, try: 1, except: 1, finally: 1, with: 1, as: 1, raise: 1,
    from: 1, import: 1, pass: 1, continue: 1, break: 1, and: 1, or: 1, not: 1,
    is: 1, None: 1, True: 1, False: 1, class: 1, lambda: 1, yield: 1,
  };

  function highlightPythonLine(line) {
    if (!line) return '&nbsp;';
    var trimmed = line.trim();
    if (trimmed.indexOf('"""') === 0 || trimmed.indexOf("'''") === 0) {
      return '<span class="py-str">' + escHtml(line) + '</span>';
    }
    var out = '';
    var i = 0;
    var n = line.length;
    while (i < n) {
      var ch = line[i];
      if (ch === '#') {
        out += '<span class="py-cmt">' + escHtml(line.slice(i)) + '</span>';
        break;
      }
      if (ch === '"' || ch === "'") {
        var q = ch;
        var j = i + 1;
        // 处理三引号
        if (line.slice(i, i + 3) === q + q + q) {
          var closeTriple = line.indexOf(q + q + q, i + 3);
          j = closeTriple === -1 ? n : closeTriple + 3;
        } else {
          while (j < n) {
            if (line[j] === '\\' && j + 1 < n) {
              j += 2;
              continue;
            }
            if (line[j] === q) {
              j += 1;
              break;
            }
            j += 1;
          }
        }
        out += '<span class="py-str">' + escHtml(line.slice(i, j)) + '</span>';
        i = j;
        continue;
      }
      // f-string / r-string / b-string
      if ((ch === 'f' || ch === 'r' || ch === 'b') && i + 1 < n && (line[i + 1] === '"' || line[i + 1] === "'")) {
        var prevOk = i === 0 || !/[A-Za-z0-9_]/.test(line[i - 1]);
        if (prevOk) {
          var qq = line[i + 1];
          var jj = i + 2;
          while (jj < n) {
            if (line[jj] === '\\' && jj + 1 < n) {
              jj += 2;
              continue;
            }
            if (line[jj] === qq) {
              jj += 1;
              break;
            }
            jj += 1;
          }
          out += '<span class="py-str">' + escHtml(line.slice(i, jj)) + '</span>';
          i = jj;
          continue;
        }
      }
      if (/[0-9]/.test(ch) && (i === 0 || !/[A-Za-z0-9_]/.test(line[i - 1]))) {
        var kn = i;
        while (kn < n && /[0-9._]/.test(line[kn])) kn++;
        out += '<span class="py-num">' + escHtml(line.slice(i, kn)) + '</span>';
        i = kn;
        continue;
      }
      if (/[A-Za-z_]/.test(ch)) {
        var kwEnd = i;
        while (kwEnd < n && /[A-Za-z0-9_]/.test(line[kwEnd])) kwEnd++;
        var word = line.slice(i, kwEnd);
        if (PY_KEYWORDS[word]) {
          out += '<span class="py-kw">' + escHtml(word) + '</span>';
        } else if (kwEnd < n && line[kwEnd] === '(') {
          out += '<span class="py-fn">' + escHtml(word) + '</span>';
        } else {
          out += escHtml(word);
        }
        i = kwEnd;
        continue;
      }
      out += escHtml(ch);
      i++;
    }
    return out;
  }

  var toastTimer = null;
  function showToast(msg) {
    var el = document.getElementById('toast');
    if (!el) return;
    el.textContent = msg;
    el.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      el.hidden = true;
    }, 2200);
  }

  function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      navigator.clipboard.writeText(text).then(
        function () {
          showToast('已复制隔离测试命令到剪贴板');
        },
        function () {
          fallbackCopy(text);
        }
      );
    } else {
      fallbackCopy(text);
    }
  }

  function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try {
      document.execCommand('copy');
      showToast('已复制隔离测试命令到剪贴板');
    } catch (_e) {
      showToast('请手动选中并复制上方命令');
    }
    document.body.removeChild(ta);
  }

  // ==================== 主题与全局进度 ====================
  function applyTheme(theme) {
    state.theme = theme === 'dark' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', state.theme);
    var lbl = document.getElementById('themeToggleLabel');
    if (lbl) lbl.textContent = state.theme === 'dark' ? '墨石深色' : '纸墨浅色';
    storeSet('kw_ob_theme', state.theme);
  }

  function updateGlobalProgress() {
    var total = DATA.challenges.length;
    var doneCount = 0;
    DATA.challenges.forEach(function (c) {
      if (state.doneMap[c.id]) doneCount++;
    });
    var textEl = document.getElementById('globalProgressText');
    var badgeEl = document.getElementById('navChallengeBadge');
    var dotEl = document.getElementById('progressDot');
    if (textEl) textEl.textContent = '已通关 ' + doneCount + ' / ' + total;
    if (badgeEl) badgeEl.textContent = doneCount + '/' + total;
    if (dotEl) dotEl.classList.toggle('done', doneCount === total);
  }

  // ==================== 顶层 4 板块切换 ====================
  function switchTab(tabName) {
    if (state.l2AutoTimer) {
      clearInterval(state.l2AutoTimer);
      state.l2AutoTimer = null;
      var ab = document.getElementById('l2AutoBtn');
      if (ab) ab.textContent = '自动演示';
    }
    hideTermPopover();
    state.tab = tabName;
    document.querySelectorAll('.tab-btn').forEach(function (btn) {
      var active = btn.getAttribute('data-tab') === tabName;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    document.querySelectorAll('.tab-panel').forEach(function (panel) {
      var active = panel.getAttribute('data-panel') === tabName;
      panel.classList.toggle('active', active);
      panel.hidden = !active;
    });
  }

  // ==================== 板块 1：建库与目录分区 ====================
  function renderSectionStructure() {
    var seen = {};
    var introEl = document.getElementById('structureIntro');
    if (introEl) introEl.innerHTML = renderRich(DATA.structure.intro, seen);

    var analogyGrid = document.getElementById('analogyGrid');
    if (analogyGrid) {
      analogyGrid.innerHTML = DATA.structure.analogies
        .map(function (a) {
          return (
            '<article class="analogy-card">' +
            '<div class="analogy-top">' +
            '<span class="analogy-role">' + escHtml(a.role) + '</span>' +
            '<span class="analogy-room">' + escHtml(a.room) + '</span>' +
            '</div>' +
            '<p>' + renderRich(a.desc, seen) + '</p>' +
            '<div class="analogy-map"><strong>本仓库对应：</strong><code>' + escHtml(a.repo) + '</code></div>' +
            '</article>'
          );
        })
        .join('');
    }

    renderDirBrowser();
    renderDayOneAndRoadmap(seen);
  }

  function renderDirBrowser() {
    var listEl = document.getElementById('dirList');
    var detailEl = document.getElementById('dirDetail');
    if (!listEl || !detailEl) return;

    var dirs = DATA.structure.directories.filter(function (d) {
      return state.dirPriority === 'all' || d.priority === state.dirPriority;
    });
    if (dirs.length && !dirs.some(function (d) { return d.id === state.selectedDirId; })) {
      state.selectedDirId = dirs[0].id;
    }

    listEl.innerHTML = dirs
      .map(function (d) {
        var active = d.id === state.selectedDirId ? ' active' : '';
        return (
          '<button type="button" class="dir-item' + active + '" data-dir-id="' + escHtml(d.id) + '">' +
          '<div class="dir-item-row">' +
          '<span class="dir-path">' + escHtml(d.path) + '</span>' +
          '<span class="badge badge-' + escHtml(d.priority) + '">' + escHtml(d.priorityLabel) + '</span>' +
          '</div>' +
          '<span class="dir-generic">' + escHtml(d.generic) + '</span>' +
          '</button>'
        );
      })
      .join('');

    var cur = dirs.find(function (d) { return d.id === state.selectedDirId; }) || DATA.structure.directories[0];
    var localSeen = {};
    var filesHtml = cur.files
      .map(function (f) {
        return (
          '<li>' +
          '<span class="file-mini-name">' + escHtml(f.name) + '</span>' +
          '<span class="file-mini-note">' + renderRich(f.note, localSeen) + '</span>' +
          '</li>'
        );
      })
      .join('');

    var jumpsHtml = (cur.jumps || [])
      .map(function (j, idx) {
        return (
          '<button type="button" class="btn-secondary dir-jump-btn" data-dir-id="' +
          escHtml(cur.id) +
          '" data-jump-idx="' +
          idx +
          '">' +
          escHtml(j.label) +
          ' →</button>'
        );
      })
      .join('');

    detailEl.innerHTML =
      '<div class="dir-detail-head">' +
      '<div>' +
      '<h3 class="dir-detail-path">' + escHtml(cur.path) + '</h3>' +
      '<div class="dir-detail-sub">对应通用项目分区：' + escHtml(cur.generic) + '</div>' +
      '</div>' +
      '<span class="badge badge-' + escHtml(cur.priority) + '">零基础优先级：' + escHtml(cur.priorityLabel) + '</span>' +
      '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">它的唯一职责</div>' +
      '<p class="detail-text">' + renderRich(cur.responsibility, localSeen) + '</p>' +
      '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">为什么必须独立存在（混在一起会怎样？）</div>' +
      '<div class="why-box">' + renderRich(cur.whySeparate, localSeen) + '</div>' +
      '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">本仓库真实代表文件</div>' +
      '<ul class="file-mini-list">' + filesHtml + '</ul>' +
      '</div>' +
      (jumpsHtml ? '<div class="jump-row">' + jumpsHtml + '</div>' : '');
  }

  function renderDayOneAndRoadmap(seen) {
    var d1El = document.getElementById('dayOneCard');
    if (d1El) {
      var doneCnt = DATA.structure.dayOneFiles.filter(function (x) { return !!state.dayOneDone[x.id]; }).length;
      d1El.innerHTML =
        '<div class="day1-head">' +
        '<h3>第 1 天先看这 5 个真实文件（按顺序打勾）</h3>' +
        '<span class="badge badge-ok mono-num">已完成 ' + doneCnt + ' / ' + DATA.structure.dayOneFiles.length + '</span>' +
        '</div>' +
        '<ul class="day1-list">' +
        DATA.structure.dayOneFiles
          .map(function (item, i) {
            var checked = !!state.dayOneDone[item.id];
            return (
              '<li class="day1-row' + (checked ? ' checked' : '') + '">' +
              '<label class="day1-left">' +
              '<input type="checkbox" class="day1-check" data-day1-id="' + escHtml(item.id) + '"' + (checked ? ' checked' : '') + '>' +
              '<span class="idx-tag">0' + (i + 1) + '</span>' +
              '<div>' +
              '<div class="day1-file">' + escHtml(item.file) + '</div>' +
              '<div class="day1-why">' + renderRich(item.why, seen) + '</div>' +
              '</div>' +
              '</label>' +
              '<button type="button" class="btn-secondary day1-action-btn" data-day1-idx="' + i + '">' +
              escHtml(item.action.label) + ' →</button>' +
              '</li>'
            );
          })
          .join('') +
        '</ul>';
    }

    var rmEl = document.getElementById('roadmapGrid');
    if (rmEl) {
      rmEl.innerHTML = DATA.structure.roadmap
        .map(function (st) {
          return (
            '<article class="stage-card">' +
            '<div class="stage-head">' +
            '<span class="stage-step">' + escHtml(st.stage) + '</span>' +
            '<span class="stage-time">' + escHtml(st.time) + '</span>' +
            '</div>' +
            '<h3>' + escHtml(st.title) + '</h3>' +
            '<p class="stage-goal">' + renderRich(st.goal, seen) + '</p>' +
            '<ul class="stage-files">' +
            st.files.map(function (f) { return '<li><code>' + escHtml(f) + '</code></li>'; }).join('') +
            '</ul>' +
            '<div class="stage-outcome">' + escHtml(st.outcome) + '</div>' +
            '</article>'
          );
        })
        .join('');
    }
  }

  // ==================== 板块 2：三层交互式架构可视化 ====================
  function switchArchLayer(layer) {
    if (state.l2AutoTimer) {
      clearInterval(state.l2AutoTimer);
      state.l2AutoTimer = null;
      var ab = document.getElementById('l2AutoBtn');
      if (ab) ab.textContent = '自动演示';
    }
    state.archLayer = layer;
    document.querySelectorAll('.subtab-btn').forEach(function (b) {
      var active = b.getAttribute('data-arch') === layer;
      b.classList.toggle('active', active);
      b.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    ['l1', 'l2', 'l3'].forEach(function (k) {
      var pane = document.getElementById('arch-pane-' + k);
      if (pane) {
        pane.classList.toggle('active', k === layer);
        pane.hidden = k !== layer;
      }
    });
  }

  function renderL1() {
    var host = document.getElementById('l1DiagramHost');
    var insp = document.getElementById('l1Inspector');
    if (!host || !insp) return;

    var nodes = DATA.architecture.l1.nodes;
    var arrows = [
      { x1: 360, y1: 84, x2: 360, y2: 112, label: '界面宿主承载' },
      { x1: 360, y1: 192, x2: 360, y2: 220, label: 'HTTP JSON / SSE 请求与响应' },
      { x1: 186, y1: 292, x2: 186, y2: 320, label: '分派业务处理' },
      { x1: 534, y1: 292, x2: 534, y2: 320, label: '配置 / 预算 / 诊断' },
      { x1: 348, y1: 382, x2: 368, y2: 382, label: '' },
      { x1: 186, y1: 440, x2: 186, y2: 468, label: '原子写 .md + 索引更新' },
      { x1: 534, y1: 440, x2: 534, y2: 468, label: '配置与同步快照读写' },
    ];

    var svgParts = [
      '<svg viewBox="0 0 720 564" role="img" aria-label="KnowWeave L1 宏观五层架构鸟瞰图">',
      '<defs>',
      '<marker id="kwArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">',
      '<path d="M 1 1 L 9 5 L 1 9 z" fill="var(--line-strong)"></path>',
      '</marker>',
      '</defs>',
    ];

    arrows.forEach(function (a) {
      svgParts.push(
        '<line class="svg-arrow" x1="' + a.x1 + '" y1="' + a.y1 + '" x2="' + a.x2 + '" y2="' + a.y2 + '" marker-end="url(#kwArrow)"></line>'
      );
      if (a.label) {
        var lx = a.x1 === 360 ? a.x1 + 10 : a.x1 + 10;
        var ly = (a.y1 + a.y2) / 2 + 4;
        svgParts.push('<text class="svg-arrow-label" x="' + lx + '" y="' + ly + '">' + escHtml(a.label) + '</text>');
      }
    });

    // 业务引擎 <-> 安全底座横向双向虚线
    svgParts.push('<line class="svg-arrow" stroke-dasharray="3 3" x1="348" y1="382" x2="372" y2="382"></line>');

    nodes.forEach(function (n) {
      var isAct = n.id === state.l1Selected;
      var subHtml = '';
      if (n.w < 400) {
        var subParts = n.sub.split(' · ');
        var mid = Math.ceil(subParts.length / 2);
        var line1 = subParts.slice(0, mid).join(' · ');
        var line2 = subParts.slice(mid).join(' · ');
        subHtml =
          '<text class="svg-sub" x="' + (n.x + 14) + '" y="' + (n.y + 62) + '">' + escHtml(line1) + '</text>' +
          '<text class="svg-sub" x="' + (n.x + 14) + '" y="' + (n.y + 79) + '">' + escHtml(line2) + '</text>' +
          '<text class="svg-tag" x="' + (n.x + 14) + '" y="' + (n.y + 101) + '">点击查看职责与真实文件 →</text>';
      } else {
        subHtml =
          '<text class="svg-sub" x="' + (n.x + 14) + '" y="' + (n.y + 56) + '">' +
          escHtml(n.sub.length > 86 ? n.sub.slice(0, 84) + '…' : n.sub) +
          '</text>';
      }
      svgParts.push(
        '<g class="svg-node' + (isAct ? ' active' : '') + '" data-l1-id="' + escHtml(n.id) + '" tabindex="0" role="button" aria-label="' + escHtml(n.title) + '">' +
        '<rect class="svg-node-box" x="' + n.x + '" y="' + n.y + '" width="' + n.w + '" height="' + n.h + '" rx="6"></rect>' +
        '<text class="svg-tag" x="' + (n.x + 14) + '" y="' + (n.y + 19) + '">' + escHtml(n.kicker) + '</text>' +
        '<text class="svg-title" x="' + (n.x + 14) + '" y="' + (n.y + 39) + '">' + escHtml(n.title) + '</text>' +
        subHtml +
        '</g>'
      );
    });

    svgParts.push('</svg>');
    host.innerHTML = svgParts.join('');

    var cur = nodes.find(function (x) { return x.id === state.l1Selected; }) || nodes[0];
    var seen = {};
    var dirsHtml = cur.dirs
      .map(function (d) {
        return (
          '<li>' +
          '<span class="file-mini-name">' + escHtml(d.path) + '</span>' +
          '<span class="file-mini-note">' + renderRich(d.note, seen) + '</span>' +
          '</li>'
        );
      })
      .join('');

    var chBtns = (cur.challenges || [])
      .slice(0, 4)
      .map(function (cid) {
        var ch = DATA.challenges.find(function (c) { return c.id === cid; });
        if (!ch) return '';
        return (
          '<button type="button" class="btn-secondary jump-challenge-btn" data-challenge-id="' +
          escHtml(cid) +
          '">第 ' + escHtml(ch.num) + ' 关 ' + escHtml(ch.fnName) + ' →</button>'
        );
      })
      .join('');

    insp.innerHTML =
      '<div class="inspector-kicker">' + escHtml(cur.kicker) + '</div>' +
      '<h3>' + escHtml(cur.title) + '</h3>' +
      '<div class="inspector-analogy"><strong>生活比喻：</strong>' + renderRich(cur.analogy, seen) + '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">大白话说明</div>' +
      '<p class="detail-text">' + renderRich(cur.plain, seen) + '</p>' +
      '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">上下游数据交接</div>' +
      '<p class="detail-text">' + renderRich(cur.inOut, seen) + '</p>' +
      '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">仓库真实目录与文件</div>' +
      '<ul class="file-mini-list">' + dirsHtml + '</ul>' +
      '</div>' +
      (chBtns ? '<div class="detail-block"><div class="detail-label">对应源码闯关题</div><div class="jump-row">' + chBtns + '</div></div>' : '');
  }

  function renderL2() {
    var tabsHost = document.getElementById('l2ScenarioTabs');
    var svgHost = document.getElementById('l2DiagramHost');
    var detailHost = document.getElementById('l2StepDetail');
    var stepBadge = document.getElementById('l2StepBadge');
    var subEl = document.getElementById('l2ScenarioSubtitle');
    var prevBtn = document.getElementById('l2PrevBtn');
    var nextBtn = document.getElementById('l2NextBtn');
    if (!tabsHost || !svgHost || !detailHost) return;

    var scenarios = DATA.architecture.l2;
    var cur = scenarios.find(function (s) { return s.id === state.l2ScenarioId; }) || scenarios[0];
    if (state.l2StepIndex >= cur.steps.length) state.l2StepIndex = 0;

    tabsHost.innerHTML = scenarios
      .map(function (s) {
        var active = s.id === cur.id ? ' active' : '';
        return (
          '<button type="button" class="scenario-tab' + active + '" role="tab" aria-selected="' +
          (s.id === cur.id ? 'true' : 'false') +
          '" data-l2-scenario="' + escHtml(s.id) + '">' +
          escHtml(s.title) +
          '</button>'
        );
      })
      .join('');

    var step = cur.steps[state.l2StepIndex];
    if (stepBadge) stepBadge.textContent = '步骤 ' + (state.l2StepIndex + 1) + ' / ' + cur.steps.length;
    if (subEl) subEl.textContent = cur.subtitle;
    if (prevBtn) prevBtn.disabled = state.l2StepIndex === 0;
    if (nextBtn) nextBtn.disabled = state.l2StepIndex === cur.steps.length - 1;

    // 绘制 5 站水平链路图（只高亮当前经过的真实文件）
    var boxW = 166;
    var gap = 26;
    var startX = 16;
    var totalW = startX * 2 + cur.steps.length * boxW + (cur.steps.length - 1) * gap;
    var svg = [
      '<svg viewBox="0 0 ' + totalW + ' 136" role="img" aria-label="' + escHtml(cur.title) + ' 分步链路图">',
      '<defs>',
      '<marker id="kwArrowL2" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
      '<path d="M 1 1 L 9 5 L 1 9 z" fill="var(--line-strong)"></path>',
      '</marker>',
      '<marker id="kwArrowL2Act" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
      '<path d="M 1 1 L 9 5 L 1 9 z" fill="var(--accent)"></path>',
      '</marker>',
      '</defs>',
    ];

    cur.steps.forEach(function (st, idx) {
      var x = startX + idx * (boxW + gap);
      var y = 22;
      var isAct = idx === state.l2StepIndex;
      var isPast = idx < state.l2StepIndex;
      if (idx > 0) {
        var ax1 = x - gap + 3;
        var ax2 = x - 4;
        var arrowCls = isAct ? 'svg-arrow active' : 'svg-arrow';
        var mk = isAct ? 'url(#kwArrowL2Act)' : 'url(#kwArrowL2)';
        svg.push('<line class="' + arrowCls + '" x1="' + ax1 + '" y1="68" x2="' + ax2 + '" y2="68" marker-end="' + mk + '"></line>');
      }
      var cls = 'svg-node' + (isAct ? ' active' : (isPast ? '' : ' dim'));
      var shortFile = st.file.split(' + ')[0];
      if (shortFile.length > 24) shortFile = '…' + shortFile.slice(-22);
      svg.push(
        '<g class="' + cls + '" data-l2-step="' + idx + '" tabindex="0" role="button" aria-label="步骤 ' + (idx + 1) + ' ' + escHtml(st.short) + '">' +
        '<rect class="svg-node-box" x="' + x + '" y="' + y + '" width="' + boxW + '" height="92" rx="6"></rect>' +
        '<text class="svg-tag" x="' + (x + 12) + '" y="' + (y + 21) + '">STEP ' + escHtml(st.num) + (isAct ? ' · 当前高亮' : '') + '</text>' +
        '<text class="svg-title" x="' + (x + 12) + '" y="' + (y + 45) + '">' + escHtml(st.short) + '</text>' +
        '<text class="svg-sub" x="' + (x + 12) + '" y="' + (y + 70) + '">' + escHtml(shortFile) + '</text>' +
        '</g>'
      );
    });
    svg.push('</svg>');
    svgHost.innerHTML = svg.join('');

    var seen = {};
    var jumpBtn = '';
    if (step.challengeId) {
      var ch = DATA.challenges.find(function (c) { return c.id === step.challengeId; });
      if (ch) {
        jumpBtn =
          '<div class="jump-row">' +
          '<button type="button" class="btn-primary jump-challenge-btn" data-challenge-id="' +
          escHtml(ch.id) +
          '">去第 ' + escHtml(ch.num) + ' 关亲手拆解 ' + escHtml(ch.fnName) + ' →</button>' +
          '</div>';
      }
    }

    detailHost.innerHTML =
      '<div class="l2-detail-grid">' +
      '<div>' +
      '<div class="inspector-kicker">当前高亮真实文件</div>' +
      '<h3 style="margin:0 0 6px;font-size:16.5px;"><code>' + escHtml(step.file) + '</code></h3>' +
      '<div style="font-family:var(--font-mono);font-size:12.5px;color:var(--ink-3);margin-bottom:10px;">关键函数 / 入口：' + escHtml(step.fn) + '</div>' +
      '<p class="detail-text">' + renderRich(step.what, seen) + '</p>' +
      jumpBtn +
      '</div>' +
      '<div>' +
      '<div class="detail-label">这一步交接的数据包</div>' +
      '<pre class="handoff-box">' + escHtml(step.handoff) + '</pre>' +
      '</div>' +
      '</div>';
  }

  function renderL3() {
    var tabsHost = document.getElementById('l3ModuleTabs');
    var svgHost = document.getElementById('l3DiagramHost');
    var inspHost = document.getElementById('l3Inspector');
    if (!tabsHost || !svgHost || !inspHost) return;

    var mods = DATA.architecture.l3;
    var mod = mods.find(function (m) { return m.id === state.l3ModuleId; }) || mods[0];
    if (!mod.blocks.some(function (b) { return b.id === state.l3BlockId; })) {
      state.l3BlockId = mod.blocks[0].id;
    }

    tabsHost.innerHTML = mods
      .map(function (m) {
        var active = m.id === mod.id ? ' active' : '';
        return (
          '<button type="button" class="scenario-tab' + active + '" role="tab" aria-selected="' +
          (m.id === mod.id ? 'true' : 'false') +
          '" data-l3-mod="' + escHtml(m.id) + '">' +
          escHtml(m.title) + ' · <code>' + escHtml(m.file.split('/').pop()) + '</code>' +
          '</button>'
        );
      })
      .join('');

    var blockH = 74;
    var gapY = 26;
    var padTop = 18;
    var totalH = padTop * 2 + mod.blocks.length * blockH + (mod.blocks.length - 1) * gapY;
    var svg = [
      '<svg viewBox="0 0 560 ' + totalH + '" role="img" aria-label="' + escHtml(mod.title) + ' 函数积木接力图">',
      '<defs>',
      '<marker id="kwArrowL3" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
      '<path d="M 1 1 L 9 5 L 1 9 z" fill="var(--line-strong)"></path>',
      '</marker>',
      '<marker id="kwArrowL3Act" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">',
      '<path d="M 1 1 L 9 5 L 1 9 z" fill="var(--accent)"></path>',
      '</marker>',
      '</defs>',
    ];

    var activeIdx = mod.blocks.findIndex(function (b) { return b.id === state.l3BlockId; });
    mod.blocks.forEach(function (blk, idx) {
      var y = padTop + idx * (blockH + gapY);
      var isAct = blk.id === state.l3BlockId;
      if (idx > 0) {
        var ay1 = y - gapY + 2;
        var ay2 = y - 4;
        var aActive = idx === activeIdx || idx - 1 === activeIdx;
        var mk3 = aActive ? 'url(#kwArrowL3Act)' : 'url(#kwArrowL3)';
        svg.push('<line class="svg-arrow' + (aActive ? ' active' : '') + '" x1="280" y1="' + ay1 + '" x2="280" y2="' + ay2 + '" marker-end="' + mk3 + '"></line>');
        svg.push('<text class="svg-arrow-label' + (aActive ? ' active' : '') + '" x="292" y="' + ((ay1 + ay2) / 2 + 4) + '">输出结果传给下一块积木</text>');
      }
      var hasChallenge = !!blk.challengeId;
      svg.push(
        '<g class="svg-node' + (isAct ? ' active' : '') + '" data-l3-block="' + escHtml(blk.id) + '" tabindex="0" role="button" aria-label="' + escHtml(blk.name) + '">' +
        '<rect class="svg-node-box" x="20" y="' + y + '" width="520" height="' + blockH + '" rx="6"></rect>' +
        '<text class="svg-tag" x="34" y="' + (y + 20) + '">' + escHtml(blk.role) + ' · ' + escHtml(blk.lines) + '</text>' +
        '<text class="svg-title" x="34" y="' + (y + 42) + '">' + escHtml(blk.name) + '</text>' +
        '<text class="svg-sub" x="34" y="' + (y + 60) + '">输入: ' + escHtml(blk.input.length > 48 ? blk.input.slice(0, 46) + '…' : blk.input) + '</text>' +
        (hasChallenge
          ? '<text class="svg-tag" x="454" y="' + (y + 20) + '">有闯关题 →</text>'
          : '') +
        '</g>'
      );
    });
    svg.push('</svg>');
    svgHost.innerHTML = svg.join('');

    var curBlk = mod.blocks[activeIdx] || mod.blocks[0];
    var seen = {};
    var jumpHtml = '';
    if (curBlk.challengeId) {
      var ch = DATA.challenges.find(function (c) { return c.id === curBlk.challengeId; });
      if (ch) {
        jumpHtml =
          '<div class="jump-row">' +
          '<button type="button" class="btn-primary jump-challenge-btn" data-challenge-id="' +
          escHtml(ch.id) +
          '">直接跳到第 ' + escHtml(ch.num) + ' 关源码闯关 →</button>' +
          '</div>';
      }
    }

    inspHost.innerHTML =
      '<div class="inspector-kicker">模块文件：' + escHtml(mod.file) + '</div>' +
      '<h3>' + escHtml(curBlk.name) + ' <span class="badge badge-must mono-num">' + escHtml(curBlk.lines) + '</span></h3>' +
      '<p class="block-desc" style="margin-bottom:12px;">' + renderRich(mod.summary, seen) + '</p>' +
      '<div class="detail-block">' +
      '<div class="detail-label">这块积木在接力里的职责</div>' +
      '<p class="detail-text">' + renderRich(curBlk.explain, seen) + '</p>' +
      '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">输入（上游递给它什么）</div>' +
      '<div class="why-box">' + escHtml(curBlk.input) + '</div>' +
      '</div>' +
      '<div class="detail-block">' +
      '<div class="detail-label">输出（它向下游交出什么）</div>' +
      '<div class="why-box">' + escHtml(curBlk.output) + '</div>' +
      '</div>' +
      jumpHtml;
  }

  // ==================== 板块 3：12 道真实函数互动闯关题库 ====================
  function renderChallengeMap() {
    var mapEl = document.getElementById('challengeMap');
    if (!mapEl) return;
    mapEl.innerHTML = DATA.challenges
      .map(function (c) {
        var isDone = !!state.doneMap[c.id];
        var hasDraft = !!(state.draftMap[c.id] && state.draftMap[c.id].trim());
        var cls = 'map-pill' + (isDone ? ' done' : '') + (hasDraft ? ' drafted' : '');
        return (
          '<button type="button" class="' + cls + '" data-jump-card="' + escHtml(c.id) + '" title="第 ' + escHtml(c.num) + ' 关：' + escHtml(c.title) + '">' +
          '<span>' + escHtml(c.num) + '</span>' +
          '<span>' + escHtml(c.fnName.split('(')[0]) + '</span>' +
          (isDone ? '<span>✓</span>' : '') +
          '</button>'
        );
      })
      .join('');
  }

  function renderChallenges() {
    renderChallengeMap();
    var listEl = document.getElementById('challengeList');
    if (!listEl) return;

    var filtered = DATA.challenges.filter(function (c) {
      return state.challengeLevel === 'all' || String(c.level) === String(state.challengeLevel);
    });

    listEl.innerHTML = filtered
      .map(function (c) {
        var seen = {};
        var isDone = !!state.doneMap[c.id];
        var savedDraft = state.draftMap[c.id] || '';
        var levelBadgeCls = c.level === 1 ? 'badge-ok' : c.level === 2 ? 'badge-know' : c.level === 3 ? 'badge-must' : 'badge-err';

        var pitfallsHtml = c.pitfalls
          .map(function (p) {
            var pCls = 'p-' + p.key.toLowerCase();
            return (
              '<li class="pitfall-item">' +
              '<span class="pitfall-tag ' + pCls + '">坑点 ' + escHtml(p.key) + '</span>' +
              '<span>' + renderRich(p.text, seen) + '</span>' +
              '</li>'
            );
          })
          .join('');

        var codeRowsHtml = c.lines
          .map(function (row) {
            var rowCls = 'code-row';
            var pitBadge = '';
            if (row.pitfall) {
              var pk = row.pitfall.toLowerCase();
              rowCls += ' has-pitfall-' + pk;
              pitBadge = '<span class="pitfall-tag p-' + pk + ' inline-pitfall-tag">对应 坑点 ' + escHtml(row.pitfall) + '</span>';
            }
            var isMuted = !row.code.trim() || row.explain.indexOf('（空行') === 0;
            return (
              '<tr class="' + rowCls + '">' +
              '<td class="code-cell"><div class="code-line-wrap">' +
              '<span class="ln-col">' + row.ln + '</span>' +
              '<span class="src-col">' + highlightPythonLine(row.code) + '</span>' +
              '</div></td>' +
              '<td class="explain-cell' + (isMuted ? ' muted-line' : '') + '">' +
              escHtml(row.explain) + pitBadge +
              '</td>' +
              '</tr>'
            );
          })
          .join('');

        return (
          '<article class="challenge-card" id="challenge-' + escHtml(c.id) + '" data-challenge-card="' + escHtml(c.id) + '">' +
          '<header class="challenge-head">' +
          '<div class="challenge-title-wrap">' +
          '<div class="challenge-meta-row">' +
          '<span class="challenge-num">CHALLENGE ' + escHtml(c.num) + '</span>' +
          '<span class="badge ' + levelBadgeCls + '">' + escHtml(c.levelLabel) + '</span>' +
          '<span class="challenge-loc">' + escHtml(c.file) + ' · ' + escHtml(c.lineRange) + '</span>' +
          '</div>' +
          '<h2 class="challenge-fn"><code>' + escHtml(c.fnName) + '</code> — ' + escHtml(c.title) + '</h2>' +
          '</div>' +
          '<button type="button" class="done-toggle-btn' + (isDone ? ' done' : '') + '" data-toggle-done="' + escHtml(c.id) + '">' +
          (isDone ? '✓ 已标记看懂' : '标记本关已看懂') +
          '</button>' +
          '</header>' +

          '<div class="challenge-body">' +
          // 1) 需求与必要性
          '<div class="need-grid">' +
          '<div class="need-box"><h4>这个函数在干嘛？</h4><p>' + renderRich(c.what, seen) + '</p></div>' +
          '<div class="need-box"><h4>满足了什么真实用户需求？</h4><p>' + renderRich(c.userNeed, seen) + '</p></div>' +
          '</div>' +
          '<div class="fault-alert">' +
          '<strong>如果项目里没有这个函数，会出现什么真实故障？</strong>' +
          '<p>' + renderRich(c.faultIfMissing, seen) + '</p>' +
          '</div>' +
          '<div class="io-strip">' +
          '<div class="io-box"><strong>INPUT · 输入什么</strong>' + escHtml(c.inputDesc) + '</div>' +
          '<div class="io-box"><strong>OUTPUT · 输出什么</strong>' + escHtml(c.outputDesc) + '</div>' +
          '</div>' +

          // 2) 先想思路（边界坑点 + 中文草稿框）
          '<div class="think-zone">' +
          '<h3 class="think-title">先想思路：请留意这 ' + c.pitfalls.length + ' 个真实工程边界坑点</h3>' +
          '<ul class="pitfall-list">' + pitfallsHtml + '</ul>' +
          '<div class="draft-box-wrap">' +
          '<div class="draft-head">' +
          '<strong>我的中文思路草稿框（完全不用写代码，用大白话写“遇到什么情况就怎么处理”）</strong>' +
          '<span class="draft-status" data-draft-status="' + escHtml(c.id) + '">' + (savedDraft.trim() ? '已保存在本机浏览器' : '输入即自动保存') + '</span>' +
          '</div>' +
          '<textarea class="draft-textarea" data-draft-id="' + escHtml(c.id) + '" placeholder="试着用中文分 1、2、3 步写下你的方案：先检查什么？遇到坑点 A/B/C 怎么拦或兜底？最后返回什么？">' +
          escHtml(savedDraft) +
          '</textarea>' +
          '</div>' +
          '</div>' +

          // 3) 阶梯提示（默认折叠）+ 揭晓源码按钮（默认折叠）
          '<div>' +
          '<div class="reveal-bar">' +
          '<button type="button" class="btn-secondary toggle-hint-btn" data-hint-target="hint-' + escHtml(c.id) + '-0" aria-expanded="false">查看提示 1（方向提醒）</button>' +
          '<button type="button" class="btn-secondary toggle-hint-btn" data-hint-target="hint-' + escHtml(c.id) + '-1" aria-expanded="false">查看提示 2（关键拆解）</button>' +
          '<button type="button" class="btn-primary toggle-code-btn" data-code-target="code-' + escHtml(c.id) + '" aria-expanded="false">揭晓真实源码与逐行大白话对照</button>' +
          '</div>' +
          '<div class="hint-panel" id="hint-' + escHtml(c.id) + '-0" hidden><strong>提示 1 · 方向提醒</strong>' + renderRich(c.hints[0], seen) + '</div>' +
          '<div class="hint-panel" id="hint-' + escHtml(c.id) + '-1" hidden><strong>提示 2 · 关键拆解</strong>' + renderRich(c.hints[1], seen) + '</div>' +

          // 4) 左右分栏源码逐行对照（默认折叠）
          '<div class="code-reveal-panel" id="code-' + escHtml(c.id) + '" hidden>' +
          '<div class="code-reveal-bar">' +
          '<div class="code-reveal-bar-cols">' +
          '<span><strong>左栏：</strong>仓库真实源码（<code>' + escHtml(c.file) + '</code> · ' + escHtml(c.lineRange) + '）</span>' +
          '<span><strong>右栏：</strong>逐行零基础大白话翻译</span>' +
          '</div>' +
          '<div class="code-legend">' +
          '<span class="pitfall-tag p-a">坑点 A</span>' +
          '<span class="pitfall-tag p-b">坑点 B</span>' +
          '<span class="pitfall-tag p-c">坑点 C</span>' +
          '</div>' +
          '</div>' +
          '<table class="code-compare-table"><tbody>' + codeRowsHtml + '</tbody></table>' +
          '</div>' +
          '</div>' +

          // 5) 守护它的自动化测试
          '<div class="test-guard-box">' +
          '<div class="test-guard-top">' +
          '<div class="test-guard-meta"><strong>守护它的自动化测试：</strong><code>' + escHtml(c.testFile) + '</code>（' + escHtml(c.testNames) + '）</div>' +
          '</div>' +
          '<div class="cmd-row">' +
          '<code class="cmd-text">' + escHtml(c.testCmd) + '</code>' +
          '<button type="button" class="btn-secondary copy-cmd-btn" data-copy-cmd="' + escHtml(c.testCmd) + '">复制隔离测试命令</button>' +
          '</div>' +
          '</div>' +

          '</div>' +
          '</article>'
        );
      })
      .join('');
  }

  function jumpToChallenge(challengeId) {
    state.challengeLevel = 'all';
    document.querySelectorAll('#challengeLevelFilter .filter-chip').forEach(function (btn) {
      btn.classList.toggle('active', btn.getAttribute('data-level') === 'all');
    });
    renderChallenges();
    switchTab('challenges');
    var card = document.getElementById('challenge-' + challengeId);
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'start' });
      card.classList.add('flash-focus');
      setTimeout(function () {
        card.classList.remove('flash-focus');
      }, 1600);
    }
  }

  // ==================== 板块 4：零基础名词速查卡 + 正文气泡 ====================
  function renderGlossaryFilters() {
    var host = document.getElementById('glossaryCatFilter');
    if (!host) return;
    var cats = ['all'];
    DATA.glossary.forEach(function (g) {
      if (cats.indexOf(g.category) === -1) cats.push(g.category);
    });
    host.innerHTML = cats
      .map(function (cat) {
        var active = state.glossaryCat === cat ? ' active' : '';
        var label = cat === 'all' ? '全部 (' + DATA.glossary.length + ')' : cat;
        return '<button type="button" class="filter-chip' + active + '" data-gcat="' + escHtml(cat) + '">' + escHtml(label) + '</button>';
      })
      .join('');
  }

  function renderGlossaryGrid(highlightId) {
    var host = document.getElementById('glossaryGrid');
    if (!host) return;
    var q = (state.glossaryQuery || '').trim().toLowerCase();
    var items = DATA.glossary.filter(function (g) {
      if (state.glossaryCat !== 'all' && g.category !== state.glossaryCat) return false;
      if (!q) return true;
      var hay = (g.term + ' ' + g.en + ' ' + g.plain + ' ' + g.repo + ' ' + g.category).toLowerCase();
      return hay.indexOf(q) !== -1;
    });

    if (!items.length) {
      host.innerHTML = '<div class="why-box" style="grid-column:1/-1;">没有找到匹配的名词，试试清空搜索词或切换分类。</div>';
      return;
    }

    host.innerHTML = items
      .map(function (g) {
        var hl = highlightId && highlightId === g.id ? ' highlighted' : '';
        return (
          '<article class="glossary-card' + hl + '" id="glossary-card-' + escHtml(g.id) + '">' +
          '<div class="glossary-card-head">' +
          '<h3>' + escHtml(g.term) + '</h3>' +
          '<span class="badge badge-skip">' + escHtml(g.category) + '</span>' +
          '</div>' +
          '<div class="glossary-en">' + escHtml(g.en) + '</div>' +
          '<p class="glossary-plain">' + escHtml(g.plain) + '</p>' +
          '<div class="glossary-repo"><strong>在 KnowWeave 中：</strong>' + escHtml(g.repo) + '</div>' +
          '</article>'
        );
      })
      .join('');
  }

  function jumpToGlossaryTerm(termId) {
    hideTermPopover();
    state.glossaryCat = 'all';
    state.glossaryQuery = '';
    var input = document.getElementById('glossarySearchInput');
    if (input) input.value = '';
    renderGlossaryFilters();
    renderGlossaryGrid(termId);
    switchTab('glossary');
    var card = document.getElementById('glossary-card-' + termId);
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'center' });
      setTimeout(function () {
        card.classList.remove('highlighted');
      }, 2200);
    }
  }

  var popHoverTimer = null;
  function showTermPopover(termId, anchorEl) {
    var g = GLOSSARY_BY_ID[termId];
    var pop = document.getElementById('termPopover');
    if (!g || !pop || !anchorEl) return;

    state.activePopoverTerm = termId;
    document.getElementById('termPopTitle').textContent = g.term;
    document.getElementById('termPopEn').textContent = g.en;
    document.getElementById('termPopBody').textContent = g.plain;
    document.getElementById('termPopRepo').textContent = '在本仓库：' + g.repo;

    pop.hidden = false;
    pop.setAttribute('aria-hidden', 'false');

    var rect = anchorEl.getBoundingClientRect();
    var popRect = pop.getBoundingClientRect();
    var left = rect.left;
    if (left + popRect.width > window.innerWidth - 12) {
      left = window.innerWidth - popRect.width - 12;
    }
    if (left < 12) left = 12;

    var top = rect.bottom + 8;
    if (top + popRect.height > window.innerHeight - 12) {
      top = rect.top - popRect.height - 8;
    }
    if (top < 12) top = 12;

    pop.style.left = Math.round(left) + 'px';
    pop.style.top = Math.round(top) + 'px';
  }

  function hideTermPopover() {
    var pop = document.getElementById('termPopover');
    if (!pop) return;
    pop.hidden = true;
    pop.setAttribute('aria-hidden', 'true');
    state.activePopoverTerm = null;
  }

  // ==================== 事件绑定 ====================
  function bindEvents() {
    // 顶部 4 板块切换
    document.querySelectorAll('.tab-btn').forEach(function (btn) {
      btn.addEventListener('click', function () {
        switchTab(btn.getAttribute('data-tab'));
      });
    });

    // 主题切换
    var themeBtn = document.getElementById('themeToggleBtn');
    if (themeBtn) {
      themeBtn.addEventListener('click', function () {
        applyTheme(state.theme === 'dark' ? 'light' : 'dark');
      });
    }

    // 板块 1：目录优先级筛选
    var dirFilter = document.getElementById('dirPriorityFilter');
    if (dirFilter) {
      dirFilter.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-priority]');
        if (!btn) return;
        state.dirPriority = btn.getAttribute('data-priority');
        dirFilter.querySelectorAll('.filter-chip').forEach(function (c) {
          c.classList.toggle('active', c === btn);
        });
        renderDirBrowser();
      });
    }

    // 板块 1：点击目录项 & 快捷跳转 & 第 1 天勾选
    document.getElementById('panel-structure').addEventListener('click', function (e) {
      var dirBtn = e.target.closest('[data-dir-id]');
      if (dirBtn && dirBtn.classList.contains('dir-item')) {
        state.selectedDirId = dirBtn.getAttribute('data-dir-id');
        renderDirBrowser();
        return;
      }

      var jumpBtn = e.target.closest('.dir-jump-btn');
      if (jumpBtn) {
        var did = jumpBtn.getAttribute('data-dir-id');
        var jidx = Number(jumpBtn.getAttribute('data-jump-idx'));
        var dirObj = DATA.structure.directories.find(function (d) { return d.id === did; });
        var j = dirObj && dirObj.jumps && dirObj.jumps[jidx];
        if (j) handleAction(j);
        return;
      }

      var d1Act = e.target.closest('.day1-action-btn');
      if (d1Act) {
        var idx = Number(d1Act.getAttribute('data-day1-idx'));
        var item = DATA.structure.dayOneFiles[idx];
        if (item && item.action) {
          var a = item.action;
          if (a.type === 'dir') {
            state.dirPriority = 'all';
            state.selectedDirId = a.id;
            renderDirBrowser();
            document.getElementById('dirList').scrollIntoView({ behavior: 'smooth', block: 'center' });
          } else if (a.type === 'arch') {
            switchTab('architecture');
            switchArchLayer(a.layer);
            if (a.scenario) {
              state.l2ScenarioId = a.scenario;
              state.l2StepIndex = 0;
              renderL2();
            }
          } else if (a.type === 'challenge') {
            jumpToChallenge(a.id);
          }
        }
      }
    });

    document.getElementById('panel-structure').addEventListener('change', function (e) {
      var cb = e.target.closest('.day1-check');
      if (!cb) return;
      var id = cb.getAttribute('data-day1-id');
      state.dayOneDone[id] = !!cb.checked;
      storeSetJson('kw_ob_day1_v1', state.dayOneDone);
      renderDayOneAndRoadmap({});
    });

    // 板块 2：架构三层切换 & 图形点击
    document.querySelectorAll('.subtab-btn').forEach(function (b) {
      b.addEventListener('click', function () {
        switchArchLayer(b.getAttribute('data-arch'));
      });
    });

    document.getElementById('panel-architecture').addEventListener('click', function (e) {
      var l1Node = e.target.closest('[data-l1-id]');
      if (l1Node) {
        state.l1Selected = l1Node.getAttribute('data-l1-id');
        renderL1();
        return;
      }

      var l2Tab = e.target.closest('[data-l2-scenario]');
      if (l2Tab) {
        if (state.l2AutoTimer) {
          clearInterval(state.l2AutoTimer);
          state.l2AutoTimer = null;
          document.getElementById('l2AutoBtn').textContent = '自动演示';
        }
        state.l2ScenarioId = l2Tab.getAttribute('data-l2-scenario');
        state.l2StepIndex = 0;
        renderL2();
        return;
      }

      var l2Step = e.target.closest('[data-l2-step]');
      if (l2Step) {
        state.l2StepIndex = Number(l2Step.getAttribute('data-l2-step'));
        renderL2();
        return;
      }

      var l3Mod = e.target.closest('[data-l3-mod]');
      if (l3Mod) {
        state.l3ModuleId = l3Mod.getAttribute('data-l3-mod');
        var found = DATA.architecture.l3.find(function (m) { return m.id === state.l3ModuleId; });
        state.l3BlockId = found ? found.blocks[0].id : '';
        renderL3();
        return;
      }

      var l3Blk = e.target.closest('[data-l3-block]');
      if (l3Blk) {
        state.l3BlockId = l3Blk.getAttribute('data-l3-block');
        renderL3();
        return;
      }

      var chJump = e.target.closest('.jump-challenge-btn');
      if (chJump) {
        jumpToChallenge(chJump.getAttribute('data-challenge-id'));
      }
    });

    // 支持键盘回车/空格激活 SVG 节点
    document.getElementById('panel-architecture').addEventListener('keydown', function (e) {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      var node = e.target.closest('[data-l1-id],[data-l2-step],[data-l3-block]');
      if (!node) return;
      e.preventDefault();
      node.click();
    });

    // L2 控制按钮
    document.getElementById('l2PrevBtn').addEventListener('click', function () {
      if (state.l2StepIndex > 0) {
        state.l2StepIndex--;
        renderL2();
      }
    });
    document.getElementById('l2NextBtn').addEventListener('click', function () {
      var cur = DATA.architecture.l2.find(function (s) { return s.id === state.l2ScenarioId; });
      if (cur && state.l2StepIndex < cur.steps.length - 1) {
        state.l2StepIndex++;
        renderL2();
      }
    });
    document.getElementById('l2ResetBtn').addEventListener('click', function () {
      if (state.l2AutoTimer) {
        clearInterval(state.l2AutoTimer);
        state.l2AutoTimer = null;
        document.getElementById('l2AutoBtn').textContent = '自动演示';
      }
      state.l2StepIndex = 0;
      renderL2();
    });
    document.getElementById('l2AutoBtn').addEventListener('click', function () {
      var btn = document.getElementById('l2AutoBtn');
      if (state.l2AutoTimer) {
        clearInterval(state.l2AutoTimer);
        state.l2AutoTimer = null;
        btn.textContent = '自动演示';
        return;
      }
      btn.textContent = '暂停演示';
      state.l2AutoTimer = setInterval(function () {
        var cur = DATA.architecture.l2.find(function (s) { return s.id === state.l2ScenarioId; });
        if (!cur) return;
        if (state.l2StepIndex < cur.steps.length - 1) {
          state.l2StepIndex++;
          renderL2();
        } else {
          state.l2StepIndex = 0;
          renderL2();
        }
      }, 2200);
    });

    // 板块 3：难度筛选、快速跳转、草稿保存、提示折叠、源码折叠、复制命令、通关标记
    var chFilter = document.getElementById('challengeLevelFilter');
    if (chFilter) {
      chFilter.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-level]');
        if (!btn) return;
        state.challengeLevel = btn.getAttribute('data-level');
        chFilter.querySelectorAll('.filter-chip').forEach(function (c) {
          c.classList.toggle('active', c === btn);
        });
        renderChallenges();
      });
    }

    document.getElementById('panel-challenges').addEventListener('click', function (e) {
      var pill = e.target.closest('[data-jump-card]');
      if (pill) {
        jumpToChallenge(pill.getAttribute('data-jump-card'));
        return;
      }

      var doneBtn = e.target.closest('[data-toggle-done]');
      if (doneBtn) {
        var cid = doneBtn.getAttribute('data-toggle-done');
        state.doneMap[cid] = !state.doneMap[cid];
        storeSetJson('kw_ob_done_v1', state.doneMap);
        doneBtn.classList.toggle('done', !!state.doneMap[cid]);
        doneBtn.textContent = state.doneMap[cid] ? '✓ 已标记看懂' : '标记本关已看懂';
        updateGlobalProgress();
        renderChallengeMap();
        return;
      }

      var hintBtn = e.target.closest('.toggle-hint-btn');
      if (hintBtn) {
        var tid = hintBtn.getAttribute('data-hint-target');
        var panel = document.getElementById(tid);
        if (panel) {
          var nextOpen = panel.hidden;
          panel.hidden = !nextOpen;
          hintBtn.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
          var baseLabel = tid.endsWith('-0') ? '提示 1（方向提醒）' : '提示 2（关键拆解）';
          hintBtn.textContent = (nextOpen ? '收起' : '查看') + baseLabel;
        }
        return;
      }

      var codeBtn = e.target.closest('.toggle-code-btn');
      if (codeBtn) {
        var ctid = codeBtn.getAttribute('data-code-target');
        var cpanel = document.getElementById(ctid);
        if (cpanel) {
          var openNow = cpanel.hidden;
          cpanel.hidden = !openNow;
          codeBtn.setAttribute('aria-expanded', openNow ? 'true' : 'false');
          codeBtn.textContent = openNow ? '收起源码与逐行对照' : '揭晓真实源码与逐行大白话对照';
        }
        return;
      }

      var copyBtn = e.target.closest('.copy-cmd-btn');
      if (copyBtn) {
        copyText(copyBtn.getAttribute('data-copy-cmd'));
      }
    });

    document.getElementById('panel-challenges').addEventListener('input', function (e) {
      var ta = e.target.closest('[data-draft-id]');
      if (!ta) return;
      var cid = ta.getAttribute('data-draft-id');
      state.draftMap[cid] = ta.value;
      storeSetJson('kw_ob_drafts_v1', state.draftMap);
      var st = document.querySelector('[data-draft-status="' + cid + '"]');
      if (st) st.textContent = ta.value.trim() ? '已自动保存 (' + ta.value.trim().length + ' 字)' : '输入即自动保存';
      renderChallengeMap();
    });

    // 板块 4：名词速查卡搜索与分类
    var gSearch = document.getElementById('glossarySearchInput');
    if (gSearch) {
      gSearch.addEventListener('input', function () {
        state.glossaryQuery = gSearch.value;
        renderGlossaryGrid();
      });
    }
    var gCats = document.getElementById('glossaryCatFilter');
    if (gCats) {
      gCats.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-gcat]');
        if (!btn) return;
        state.glossaryCat = btn.getAttribute('data-gcat');
        renderGlossaryFilters();
        renderGlossaryGrid();
      });
    }

    // 全局正文名词芯片点击与悬停气泡
    document.addEventListener('click', function (e) {
      var termBtn = e.target.closest('.glossary-term');
      if (termBtn) {
        e.stopPropagation();
        var tid = termBtn.getAttribute('data-term');
        if (state.activePopoverTerm === tid) {
          hideTermPopover();
        } else {
          showTermPopover(tid, termBtn);
        }
        return;
      }
      if (!e.target.closest('#termPopover')) {
        hideTermPopover();
      }
    });

    document.addEventListener('mouseover', function (e) {
      var termBtn = e.target.closest('.glossary-term');
      if (!termBtn) return;
      if (popHoverTimer) clearTimeout(popHoverTimer);
      var tid = termBtn.getAttribute('data-term');
      popHoverTimer = setTimeout(function () {
        showTermPopover(tid, termBtn);
      }, 220);
    });

    document.addEventListener('mouseout', function (e) {
      var termBtn = e.target.closest('.glossary-term');
      if (termBtn && popHoverTimer) {
        clearTimeout(popHoverTimer);
        popHoverTimer = null;
      }
    });

    document.getElementById('termPopClose').addEventListener('click', hideTermPopover);
    document.getElementById('termPopJumpBtn').addEventListener('click', function () {
      if (state.activePopoverTerm) jumpToGlossaryTerm(state.activePopoverTerm);
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') hideTermPopover();
    });
  }

  function handleAction(j) {
    if (j.action === 'scroll') {
      var el = document.getElementById(j.target);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else if (j.action === 'tab') {
      switchTab(j.tab);
    } else if (j.action === 'glossary') {
      jumpToGlossaryTerm(j.term);
    } else if (j.action === 'challenge') {
      jumpToChallenge(j.id);
    } else if (j.action === 'arch') {
      switchTab('architecture');
      switchArchLayer(j.layer);
      if (j.layer === 'l1' && j.node) {
        state.l1Selected = j.node;
        renderL1();
      } else if (j.layer === 'l2' && j.scenario) {
        state.l2ScenarioId = j.scenario;
        state.l2StepIndex = 0;
        renderL2();
      } else if (j.layer === 'l3' && j.module) {
        state.l3ModuleId = j.module;
        var found = DATA.architecture.l3.find(function (m) { return m.id === j.module; });
        state.l3BlockId = found ? found.blocks[0].id : '';
        renderL3();
      }
    }
  }

  // ==================== 启动初始化 ====================
  function init() {
    applyTheme(state.theme);
    renderSectionStructure();
    renderL1();
    renderL2();
    renderL3();
    renderChallenges();
    renderGlossaryFilters();
    renderGlossaryGrid();
    updateGlobalProgress();
    bindEvents();
  }

  init();
})();
