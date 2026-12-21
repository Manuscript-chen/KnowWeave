/* 知络 KnowWeave 内置核心插件：知识逻辑链画布 (knowledge-logic-dag)
 * 设计理念：
 * 1. 宏观极简、微观可查：未提问时画布保持纯净为空；每轮有效问答仅提炼 1 个「关键逻辑节点」，点击「详细逻辑 ▾」可原地展开本轮完整推导步骤链；
 * 2. 连线即模型上下文（Wires are the context）：点击连线可剪断/恢复上文，拖拽底部端口至另一节点顶部端口可合流多条知识支线；
 * 3. 多会话分支与关联：任意节点、子步骤或划词段落均可一键「↗ 新会话分支」，也可与任意已有会话建立双向跨会话逻辑关联并支持并排对照；
 * 4. 高清 HiDPI 圆角缩略小图 (Minimap) + ResizeObserver 零断层实时连线 + 顶部缩放栏（彻底避开右下角功能选择器）。
 */
import { api, isMobileUnconfigured } from '../api.js?v=84';
import { esc, toast, openModal, openPopover } from '../ui.js?v=84';
import { ICONS } from '../icons.js?v=84';
import { renderInlineMath } from '../markdown.js?v=84';
import { openUnderstandSynthesisModal } from '../note_understand.js?v=84';

export const LOGIC_DAG_PLUGIN_ID = 'knowledge-logic-dag';

export class KnowledgeLogicDagPlugin {
  constructor(chat) {
    this.chat = chat;
    this.splitStage = false;
    this.previewOpen = false;
    this._selectionPop = null;
    this._savePosTimer = null;
    this._cardResizeObserver = null;
    this._bindGlobalSelectionClip();
  }

  getPluginMeta() {
    const list = this.chat?.meta?.plugins || [];
    return list.find((p) => p.id === LOGIC_DAG_PLUGIN_ID) || null;
  }

  isEnabled() {
    const p = this.getPluginMeta();
    return p ? Boolean(p.enabled) : true;
  }

  getConfig() {
    const p = this.getPluginMeta();
    return {
      wires_control_context: true,
      semantic_zoom: true,
      show_minimap: true,
      selection_clip: true,
      ...(p?.config || {}),
    };
  }

  ensureCanvasState(sid) {
    const st = this.chat.slotState(sid);
    if (!st.logicCanvasState) {
      st.logicCanvasState = {
        panX: 24,
        panY: 42,
        scale: 0.94,
        localPos: new Map(),
        expandedIds: new Set(),
        selectedNodeId: null,
        fittedForSig: '',
      };
    } else if (!st.logicCanvasState.expandedIds) {
      st.logicCanvasState.expandedIds = new Set();
    }
    return st.logicCanvasState;
  }

  zoomTier(scale) {
    if (!this.getConfig().semantic_zoom) return 'full';
    if (scale < 0.54) return 'marker';
    if (scale < 0.74) return 'plaque';
    return 'full';
  }

  /* ==================== 输入框上方的「支线焦点 / 连线裁剪 / 跨会话承接」状态条 ==================== */
  renderComposerFocusBannerHTML(sid) {
    if (!this.isEnabled()) return '';
    const st = this.chat.slotState(sid);
    const dag = st.logicChain;
    if (!dag) return '';
    const focusId = dag.focus_node_id;
    const prunedCount = Number(dag.will_send?.pruned_count || 0);
    const focusNode = focusId ? (dag.nodes || []).find((n) => n.id === focusId) : null;
    const upstreamRel = (dag.related_sessions || []).find((r) => r.direction === 'upstream');
    if (!focusNode && !prunedCount && !upstreamRel) return '';

    const activeCount = dag.will_send?.active_nodes?.length || 0;
    let msgHTML = '';
    if (focusNode) {
      msgHTML = `正从关键节点 <b>${esc(focusNode.title)}</b> 展开支线追问（接入 ${activeCount} 个上游命题）`;
    } else if (prunedCount) {
      msgHTML = `逻辑链已剪除 ${prunedCount} 个支线节点（当前接入 ${activeCount} 个有效命题）`;
    } else if (upstreamRel) {
      msgHTML = `已承接源会话 <b>${esc(upstreamRel.title)}</b>（切入点：${esc(upstreamRel.via_title || '核心脉络')}）`;
    }

    return `
      <div class="ldag-composer-bar" data-ldag-bar="${esc(sid)}">
        <span class="ldag-bar-ico">${ICONS.pluginLogicDag}</span>
        <span class="ldag-bar-txt">${msgHTML}</span>
        ${
          upstreamRel
            ? `<button type="button" class="ldag-bar-btn" data-ldag-jump-sess="${esc(upstreamRel.session_id)}">查看源会话 ↖</button>`
            : ''
        }
        <button type="button" class="ldag-bar-btn" data-ldag-preview="${esc(sid)}">逻辑画布</button>
        ${
          focusNode || prunedCount
            ? `<button type="button" class="ldag-bar-btn" data-ldag-clear-focus="${esc(sid)}" title="恢复完整主线上下文">恢复全链 ×</button>`
            : ''
        }
      </div>
    `;
  }

  bindComposerBannerEvents(pane, sid) {
    pane.querySelector('[data-ldag-jump-sess]')?.addEventListener('click', (e) => {
      const targetSid = e.currentTarget.dataset.ldagJumpSess;
      if (targetSid) this.chat.selectSession(targetSid);
    });
    pane.querySelector('[data-ldag-preview]')?.addEventListener('click', () => {
      this.chat.inspectorOpen = true;
      this.chat.inspectorTab = 'logic';
      this.previewOpen = true;
      this.chat.render();
    });
    pane.querySelector('[data-ldag-clear-focus]')?.addEventListener('click', async () => {
      await this.patchDag(sid, { focus_node_id: '' }, { silent: true });
      const st = this.chat.slotState(sid);
      const prunedEdges = (st.logicChain?.edges || []).filter((e) => !e.active);
      for (const pe of prunedEdges) {
        await api.put(`/api/chat/sessions/${sid}/logic-chain`, { toggle_edge: pe.id });
      }
      st.logicChain = await api.get(`/api/chat/sessions/${sid}/logic-chain`);
      toast('已恢复完整知识逻辑链上下文', '✓');
      this.chat.render();
    });
  }

  _applyLocalDagPatch(lcRaw, payload = {}) {
    const lc = {
      ...(lcRaw || {}),
      nodes: Array.isArray(lcRaw?.nodes) ? lcRaw.nodes.map((n) => ({ ...n })) : [],
      edges: Array.isArray(lcRaw?.edges) ? lcRaw.edges.map((e) => ({ ...e })) : [],
    };
    if (payload.positions && typeof payload.positions === 'object') {
      lc.nodes.forEach((n) => {
        const xy = payload.positions[n.id];
        if (xy && Number.isFinite(xy.x) && Number.isFinite(xy.y)) {
          n.x = Math.round(xy.x);
          n.y = Math.round(xy.y);
        }
      });
    }
    if (payload.reset_layout) {
      lc.nodes.forEach((n, idx) => {
        n.x = 52;
        n.y = 32 + idx * 144;
      });
    }
    if (payload.toggle_edge) {
      const ed = lc.edges.find((e) => e.id === payload.toggle_edge);
      if (ed) ed.active = ed.active === false;
    }
    if (Object.prototype.hasOwnProperty.call(payload, 'focus_node_id')) {
      lc.focus_node_id = payload.focus_node_id || '';
    }
    if (payload.add_edge?.from && payload.add_edge?.to) {
      const exists = lc.edges.some((e) => e.from === payload.add_edge.from && e.to === payload.add_edge.to);
      if (!exists) {
        lc.edges.push({
          id: `ed_loc_${Date.now()}`,
          from: payload.add_edge.from,
          to: payload.add_edge.to,
          label: payload.add_edge.label || '合流上下文',
          wire_kind: payload.add_edge.wire_kind || 'branch',
          active: true,
        });
      }
    }
    if (payload.add_clip?.title) {
      const nid = `nd_clip_${Date.now()}`;
      const prev = lc.nodes[lc.nodes.length - 1];
      lc.nodes.push({
        id: nid,
        stage: 'clip',
        relation: payload.add_clip.relation || '知识摘录',
        title: String(payload.add_clip.title).slice(0, 40),
        summary: String(payload.add_clip.summary || payload.add_clip.quote || '').slice(0, 120),
        removable: true,
        x: 68,
        y: 36 + lc.nodes.length * 144,
      });
      if (prev) {
        lc.edges.push({
          id: `ed_clip_${Date.now()}`,
          from: prev.id,
          to: nid,
          label: '补充依据',
          wire_kind: 'reference',
          active: true,
        });
      }
    }
    if (payload.remove_clip) {
      lc.nodes = lc.nodes.filter((n) => n.id !== payload.remove_clip);
      lc.edges = lc.edges.filter((e) => e.from !== payload.remove_clip && e.to !== payload.remove_clip);
    }

    // 根据有效连线与 focus_node_id 计算活跃脉络节点集合
    const activeEdges = lc.edges.filter((e) => e.active !== false);
    const parentsMap = new Map();
    const childrenMap = new Map();
    activeEdges.forEach((e) => {
      if (!parentsMap.has(e.to)) parentsMap.set(e.to, []);
      parentsMap.get(e.to).push(e.from);
      if (!childrenMap.has(e.from)) childrenMap.set(e.from, []);
      childrenMap.get(e.from).push(e.to);
    });
    let activeIds = new Set();
    if (lc.focus_node_id && lc.nodes.some((n) => n.id === lc.focus_node_id)) {
      const q = [lc.focus_node_id];
      while (q.length) {
        const cur = q.shift();
        if (activeIds.has(cur)) continue;
        activeIds.add(cur);
        (parentsMap.get(cur) || []).forEach((p) => q.push(p));
      }
    } else if (lc.edges.length === 0) {
      lc.nodes.forEach((n) => activeIds.add(n.id));
    } else {
      const roots = lc.nodes.filter((n) => !lc.edges.some((e) => e.to === n.id)).map((n) => n.id);
      const q = roots.length ? [...roots] : lc.nodes[0] ? [lc.nodes[0].id] : [];
      while (q.length) {
        const cur = q.shift();
        if (activeIds.has(cur)) continue;
        activeIds.add(cur);
        (childrenMap.get(cur) || []).forEach((c) => q.push(c));
      }
    }
    const coreNodes = lc.nodes.filter((n) => n.stage !== 'session_branch');
    const activeNodes = coreNodes.filter((n) => activeIds.has(n.id));
    const prunedNodes = coreNodes.filter((n) => !activeIds.has(n.id));
    lc.active_lineage_ids = Array.from(activeIds);
    lc.will_send = {
      active_nodes: activeNodes,
      pruned_nodes: prunedNodes,
      pruned_count: prunedNodes.length,
    };
    return lc;
  }

  async patchDag(sid, payload, { silent = false } = {}) {
    if (!sid) return null;
    const st = this.chat.slotState(sid);
    let updated = null;
    if (String(sid).startsWith('local-') || isMobileUnconfigured()) {
      updated = this._applyLocalDagPatch(st.logicChain, payload);
      st.logicChain = updated;
      this.chat._saveLocalSessionState?.(sid);
    } else {
      try {
        updated = await api.put(`/api/chat/sessions/${sid}/logic-chain`, payload);
        st.logicChain = updated;
      } catch {
        updated = this._applyLocalDagPatch(st.logicChain, payload);
        st.logicChain = updated;
      }
    }
    if (!silent) {
      this.chat.refreshInspector();
      this._refreshBannerHost(sid);
    }
    return updated;
  }

  _refreshBannerHost(sid) {
    const slotIdx = sid === this.chat.splitSid ? 1 : 0;
    const host = document.getElementById(`ldag-banner-host-${slotIdx}`);
    if (host) {
      host.innerHTML = this.renderComposerFocusBannerHTML(sid);
      const pane = host.closest('.chat-pane');
      if (pane) this.bindComposerBannerEvents(pane, sid);
    }
  }

  async spawnBranchedSession(sid, { nodeId = null, stepTitle = '', messageId = null, quote = '', openSplit = false } = {}) {
    if (!sid) return;
    try {
      const res = await api.post(`/api/chat/sessions/${sid}/branch-session`, {
        node_id: nodeId,
        step_title: stepTitle || null,
        message_id: messageId,
        quote: quote || null,
      });
      const child = res?.child_session;
      if (!child?.id) return;
      // 刷新父会话逻辑链与全局会话列表
      const parentSt = this.chat.slotState(sid);
      parentSt.logicChain = await api.get(`/api/chat/sessions/${sid}/logic-chain`);
      await this.chat.refreshSessions();

      if (openSplit && window.innerWidth > 860) {
        await this.chat.openInSplit(child.id);
        toast(`已并排开启分支新会话：${child.title}`, '⑂');
      } else {
        await this.chat.selectSession(child.id);
        this.chat.inspectorOpen = true;
        this.chat.inspectorTab = 'logic';
        this.chat.render();
        const inp = document.getElementById('input-0');
        if (inp) {
          inp.placeholder = `已带上原对话脉络，接着聊聊“${stepTitle || child.topic || child.title}”…`;
          inp.focus();
        }
        toast(`已新建关联分支会话：${child.title}`, '↗');
      }
    } catch (e) {
      toast(e?.message || '创建分支会话失败', '✕');
    }
  }

  /* ==================== 右侧 / 分屏 2D 知识逻辑链画布渲染 ==================== */
  renderCanvasHTML(sid) {
    if (!this.isEnabled()) {
      return `
        <div style="padding:16px">
          <div class="card" style="padding:18px;text-align:center">
            <div style="font-weight:600;margin-bottom:6px">知识逻辑链画布插件当前已停用</div>
            <div class="tiny" style="margin-bottom:12px">前往工坊插件中心开启后，即可使用关键逻辑提炼与跨会话关联画布。</div>
            <button type="button" class="btn sm primary" id="btnEnableLogicDagNow">立即启用插件</button>
          </div>
        </div>
      `;
    }

    const s = this.chat.getSession(sid);
    const st = this.chat.slotState(sid);
    const lc = st.logicChain || { nodes: [], edges: [], related_sessions: [] };
    const nodes = lc.nodes || [];
    const relatedSessions = lc.related_sessions || [];
    const cState = this.ensureCanvasState(sid);
    const cfg = this.getConfig();
    const tier = this.zoomTier(cState.scale);
    const focusId = lc.focus_node_id || null;
    const activeSet = new Set(lc.active_lineage_ids || nodes.map((n) => n.id));
    const coreNodeCount = nodes.filter((n) => n.stage !== 'session_branch').length;
    const activeCount = lc.will_send?.active_nodes?.length ?? coreNodeCount;
    const prunedCount = lc.will_send?.pruned_count ?? 0;
    const topicClean = String(lc.topic || s?.title || '知识逻辑链').replace(/[「」『』]/g, '');

    const stageClsMap = {
      session_origin: 'is-origin',
      session_branch: 'is-portal',
      prereq: 'is-prereq',
      core: 'is-core',
      derive: 'is-derive',
      clip: 'is-clip',
      verify: 'is-verify',
      quiz: 'is-quiz',
    };

    const nodesHTML = nodes
      .map((nd, idx) => {
        const nid = nd.id || `nd_${idx}`;
        const local = cState.localPos.get(nid);
        const px = Math.round(local ? local.x : Number(nd.x ?? 44));
        const py = Math.round(local ? local.y : Number(nd.y ?? 28 + idx * 188));
        const cls = stageClsMap[nd.stage] || 'is-derive';
        const isPortal = nd.stage === 'session_branch';
        const isOrigin = nd.stage === 'session_origin';
        const inCtx = isPortal ? true : activeSet.has(nid);
        const isFocus = focusId === nid;
        const isSelected = cState.selectedNodeId === nid;
        const isExpanded = cState.expandedIds.has(nid);
        const details = Array.isArray(nd.detail_steps) ? nd.detail_steps : [];
        const isCross = Boolean(nd.target_session_id && nd.target_session_id !== sid);
        const jumpHint = isOrigin ? '源会话 ↖' : isPortal ? '打开会话 ↗' : isCross ? '跨会话 ↗' : nd.message_id ? '定位对话 ↵' : '';

        const detailHTML =
          details.length && isExpanded
            ? `<div class="ldag-detail-chain" data-detail-box="${esc(nid)}">
                 <div class="ldag-detail-head">
                   <span>本轮内部详细逻辑链 (${details.length} 步)</span>
                   <span class="tiny">点步骤定位 · 点 ↗ 分支新会话</span>
                 </div>
                 <div class="ldag-detail-list">
                   ${details
                     .map(
                       (ds, dIdx) => `
                       <div class="ldag-detail-step" data-dstep-idx="${dIdx}" data-dstep-node="${esc(nid)}">
                         <div class="ldag-dstep-rail">
                           <span class="ldag-dstep-dot"></span>
                           ${dIdx < details.length - 1 ? '<i class="ldag-dstep-line"></i>' : ''}
                         </div>
                         <div class="ldag-dstep-main">
                           <div class="ldag-dstep-top">
                             <span class="ldag-dstep-badge">${esc(ds.badge || `步骤 ${dIdx + 1}`)}</span>
                             <b class="ldag-dstep-title">${renderInlineMath(ds.title || '')}</b>
                             <button type="button" class="ldag-dstep-fork" data-fork-step="${dIdx}" data-fork-node="${esc(
                               nid
                             )}" title="从此详细步骤衍生关联新会话（按住 Shift 并排双栏打开）">↗</button>
                           </div>
                           ${
                             ds.raw_summary || ds.summary
                               ? `<div class="ldag-dstep-sum">${renderInlineMath(ds.raw_summary || ds.summary)}</div>`
                               : ''
                           }
                         </div>
                       </div>`
                     )
                     .join('')}
                 </div>
               </div>`
            : '';

        return `
          <div class="logic-cnode ${cls} ${inCtx ? 'in-ctx' : 'out-ctx'} ${isFocus ? 'is-focus' : ''} ${
          isSelected ? 'is-active' : ''
        } ${isExpanded ? 'is-expanded' : ''}"
               data-cnode-id="${esc(nid)}"
               data-x="${px}"
               data-y="${py}"
               style="left:0;top:0;transform:translate3d(${px}px,${py}px,0)">
            <span class="ldag-port ldag-port-in" data-port-in="${esc(nid)}" title="拖入连线合流上下文"></span>
            <div class="logic-cnode-top">
              <span class="logic-cnode-badge">${esc(nd.relation || '关键逻辑')}</span>
              ${!inCtx ? `<span class="ldag-pruned-tag">已断线</span>` : ''}
              ${jumpHint ? `<span class="logic-cnode-jump">${jumpHint}</span>` : ''}
              ${
                nd.removable
                  ? `<button type="button" class="ldag-del-clip" data-del-clip="${esc(nid)}" title="移除摘录节点">×</button>`
                  : ''
              }
            </div>
            <div class="logic-cnode-title">
              <span class="ldag-step-no mono">${String(idx + 1).padStart(2, '0')}</span>${renderInlineMath(nd.title)}
            </div>
            ${nd.summary ? `<div class="logic-cnode-sub">${renderInlineMath(nd.summary)}</div>` : ''}
            ${detailHTML}
            <!-- 节点内置三项核心动作：逻辑链（原地展开内部步骤链，点击直达对应知识点出现位置） · 参考资料 · 理解梳理 -->
            <div class="logic-cnode-foot">
              ${
                !isPortal
                  ? `${
                      details.length
                        ? `<button type="button" class="logic-cnode-mini-btn ${isExpanded ? 'is-on' : ''}" data-cnode-detail="${esc(
                            nid
                          )}" title="展开本节点内部逻辑推导链，点击任意子步骤直接定位到对话中该知识点出现位置">
                             <span>${isExpanded ? '收起链' : `逻辑链(${details.length})`}</span>
                             <svg class="kw-fold-chev ${isExpanded ? 'is-open' : ''}" viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg>
                           </button>`
                        : ''
                    }
                     <button type="button" class="logic-cnode-mini-btn" data-cnode-refs="${esc(
                       nid
                     )}" title="查看知识库参考资料、出处与关联概念">
                       参考资料
                     </button>
                     <button type="button" class="logic-cnode-mini-btn is-fork" data-cnode-understand-branch="${esc(
                       nid
                     )}" title="总结当前节点以上上下文并打开独立新对话继续理解梳理">
                       理解梳理
                     </button>`
                  : `<button type="button" class="logic-cnode-mini-btn is-fork" data-open-split-sess="${esc(
                      nd.target_session_id || ''
                    )}" title="打开关联会话">
                       <span class="hide-on-mobile">⊞ 多栏对照</span>
                       <span class="mobile-only-inline">打开会话 ↗</span>
                     </button>`
              }
            </div>
            ${
              !isPortal
                ? `<span class="ldag-port ldag-port-out" data-port-out="${esc(nid)}" title="按住拖出连线，将此节点知识合流至另一节点"></span>`
                : ''
            }
          </div>
        `;
      })
      .join('');

    const relatedBarHTML = relatedSessions.length
      ? `<div class="ldag-related-strip" data-edge-fade="x">
           <span class="tiny" style="flex-shrink:0">多会话关联：</span>
           ${relatedSessions
             .map(
               (rs) => `
               <span class="ldag-rel-pill ${rs.direction === 'upstream' ? 'is-up' : 'is-down'}">
                 <button type="button" class="ldag-rel-jump" data-rel-jump="${esc(rs.session_id)}" title="点击切换至关联会话（按住 Shift 并排双栏打开）">
                   ${rs.direction === 'upstream' ? '↖ 源' : rs.direction === 'peer' ? '⇄ 关联' : '↗ 分支'} · ${esc(rs.title)}
                 </button>
                 <button type="button" class="ldag-rel-unlink" data-rel-unlink="${esc(rs.session_id)}" title="解除会话关联">×</button>
               </span>`
             )
             .join('')}
         </div>`
      : '';

    const activeNodesList = lc.will_send?.active_nodes || [];
    const prunedNodesList = lc.will_send?.pruned_nodes || [];
    const previewDrawerHTML = `
      <div class="ldag-lineage-shell ${this.previewOpen ? 'is-open' : ''}" id="ldagLineageShell">
        <div class="ldag-lineage-inner">
          <div class="ldag-lineage-card">
            <div class="ldag-lineage-head">
              <div class="ldag-lineage-title-wrap">
                <span class="ldag-lineage-title">下一问活跃逻辑脉络</span>
                <span class="ldag-lineage-count kw-num">${activeCount} 步连入</span>
              </div>
              <button type="button" class="ldag-lineage-close" id="btnCloseLdagPreview" title="收起脉络抽屉">
                ${ICONS.close}
              </button>
            </div>
            <div class="ldag-lineage-hint">
              点击条目平滑聚焦节点 · 点击画布连线可剪断支线 · 拖拽节点底端圆环合流路径
            </div>
            ${
              activeNodesList.length
                ? `<div class="ldag-lineage-timeline">
                     <div class="ldag-lineage-rail" aria-hidden="true"><i class="ldag-rail-pulse"></i></div>
                     ${activeNodesList
                       .map((an, i) => {
                         const stg = an.stage || 'derive';
                         const tone =
                           stg === 'core' || stg === 'prereq'
                             ? 'tone-ok'
                             : stg === 'session_origin'
                             ? 'tone-origin'
                             : stg === 'verify' || stg === 'quiz'
                             ? 'tone-idea'
                             : 'tone-accent';
                         return `
                           <button type="button" class="ldag-lineage-step ${tone}" data-lineage-jump="${esc(an.id)}" style="--step-i:${i}">
                             <span class="ldag-lstep-idx mono kw-num">${String(i + 1).padStart(2, '0')}</span>
                             <span class="ldag-lstep-tag">${esc(an.relation || an.stage)}</span>
                             <span class="ldag-lstep-name">${renderInlineMath(an.title || '')}</span>
                             <span class="ldag-lstep-go">聚焦 →</span>
                           </button>`;
                       })
                       .join('')}
                   </div>`
                : `<div class="ldag-lineage-empty">发出第一条提问后，有效逻辑脉络将在此实时流动呈现</div>`
            }
            ${
              prunedCount
                ? `<div class="ldag-lineage-pruned">
                     <span class="ldag-pruned-pill">已断线隔离 ${prunedCount}</span>
                     <span class="ldag-pruned-names">${prunedNodesList.map((x) => renderInlineMath(x.title || '')).join(' · ')}</span>
                   </div>`
                : ''
            }
          </div>
        </div>
      </div>
    `;

    const emptyCanvasHTML = !nodes.length
      ? `<div class="ldag-empty-overlay is-compact">
           <div class="ldag-empty-card is-compact">
             <div class="ldag-empty-title">还没有逻辑节点（已自动收窄）</div>
             <div class="ldag-empty-sub">
               发出第一条提问后，这里会跟着对话提炼出关键逻辑卡；每张卡都能查参考资料或单开梳理。
             </div>
             <div class="ldag-empty-acts">
               <button type="button" class="btn sm" id="btnEmptyAddNode">+ 手动加节点</button>
               <button type="button" class="btn sm" id="btnEmptyLinkSess">⇄ 关联其他对话</button>
             </div>
           </div>
         </div>`
      : '';

    return `
      <div class="logic-canvas-shell">
        <div class="logic-canvas-topbar">
          <div class="ldag-topbar-row1">
            <div class="logic-canvas-topic" title="${esc(topicClean)}">${esc(topicClean)}</div>
            <button type="button" class="ldag-ctx-pill ${prunedCount || focusId ? 'is-edited' : ''} ${
              this.previewOpen ? 'is-open' : ''
            }" id="btnToggleLdagPreview" aria-expanded="${this.previewOpen ? 'true' : 'false'}" title="展开或收起即将注入下一问的活跃知识脉络">
              <span class="kw-num">脉络 ${activeCount}/${coreNodeCount}${focusId ? ' · 聚焦' : prunedCount ? ` · 剪 ${prunedCount}` : ''}</span>
              <span class="ldag-pill-chev"><svg class="kw-fold-chev ${this.previewOpen ? 'is-open' : ''}" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.2L6 7.8l3.5-3.6"/></svg></span>
            </button>
            <button type="button" class="icon-btn ldag-cfg-btn" id="btnLogicDagPluginCfg" title="知识逻辑链画布设置">${
              ICONS.tune
            }</button>
          </div>
          <div class="ldag-topbar-actions" data-edge-fade="x">
            <button type="button" class="ldag-act-pill" id="btnLogicOpenMemory" title="查看本场结构化记忆状态并跳转设置管理">记忆</button>
            <button type="button" class="ldag-act-pill" id="btnLinkSessionTop" title="与已有会话建立多会话逻辑关联或衍生新会话">⇄ 关联</button>
            <button type="button" class="ldag-act-pill" id="btnAddClipManual" title="手动添加知识假设或摘录节点">+ 节点</button>
            <button type="button" class="ldag-act-pill" id="btnTidyLogicDag" title="自动对齐排布并居中">排布</button>
            <button type="button" class="ldag-act-pill hide-on-mobile ${this.splitStage ? 'is-on' : ''}" id="btnToggleDagSplitStage" title="切换 50:50 宽幅并排大画布">${
              this.splitStage ? '收窄画布' : '大画布'
            }</button>
          </div>
          <!-- 图例与缩放条收口在顶栏独立一行，绝不浮在画布节点上方造成遮挡 -->
          <div class="ldag-topbar-meta-row">
            <div class="ldag-legend-inline">
              <span><i class="w-ind main"></i>主线</span>
              <span><i class="w-ind branch"></i>支线</span>
              <span><i class="w-ind ver"></i>跨会话</span>
              <span class="hide-on-mobile">· 点线断连</span>
            </div>
            <div class="logic-canvas-hud is-inline-hud" title="缩放与居中控制">
              <button type="button" data-lc-zoom="-0.14" title="缩小视图">−</button>
              <button type="button" class="mono" data-lc-fit="1" id="lcScaleReadout" title="点击自适应居中">${Math.round(
                cState.scale * 100
              )}%</button>
              <button type="button" data-lc-zoom="0.14" title="放大视图">+</button>
            </div>
          </div>
        </div>

        ${relatedBarHTML}
        ${previewDrawerHTML}

        <div class="logic-canvas-viewport" id="logicCanvasVp">
          <div class="logic-canvas-stage" id="logicCanvasStage" data-zoom-tier="${tier}" style="transform:translate3d(${cState.panX}px,${cState.panY}px,0) scale(${cState.scale})">
            <svg class="logic-edges-svg" id="logicEdgesSvg" width="4000" height="4000" overflow="visible">
              <defs>
                <marker id="ldagArrowMain" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.8" markerHeight="5.8" orient="auto-start-reverse">
                  <path d="M 1 1.6 L 9 5 L 1 8.4 z" fill="var(--accent)" />
                </marker>
                <marker id="ldagArrowBranch" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.8" markerHeight="5.8" orient="auto-start-reverse">
                  <path d="M 1 1.6 L 9 5 L 1 8.4 z" fill="var(--warn)" />
                </marker>
                <marker id="ldagArrowRef" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.8" markerHeight="5.8" orient="auto-start-reverse">
                  <path d="M 1 1.6 L 9 5 L 1 8.4 z" fill="var(--ok)" />
                </marker>
                <marker id="ldagArrowPortal" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.8" markerHeight="5.8" orient="auto-start-reverse">
                  <path d="M 1 1.6 L 9 5 L 1 8.4 z" fill="var(--idea, #8b5cf6)" />
                </marker>
                <marker id="ldagArrowMuted" viewBox="0 0 10 10" refX="8.8" refY="5" markerWidth="5.4" markerHeight="5.4" orient="auto-start-reverse">
                  <path d="M 1 1.6 L 9 5 L 1 8.4 z" fill="var(--ink-3)" />
                </marker>
              </defs>
              <g id="logicEdgesGroup"></g>
              <path id="logicTempWire" class="ldag-temp-wire" d="" style="display:none" />
            </svg>
            ${nodesHTML}
          </div>

          ${emptyCanvasHTML}

          ${
            cfg.show_minimap && nodes.length && (window.innerWidth || 1280) > 860
              ? this.minimapCollapsed
                ? `<button type="button" class="ldag-minimap-pill" id="btnExpandMinimap" title="展开缩略导航图">⊡ 概览</button>`
                : `<div class="ldag-minimap-wrap" title="缩略导航图（点击或拖动快速平移视口）">
                     <div class="ldag-minimap-bar">
                       <span>概览</span>
                       <button type="button" id="btnCollapseMinimap" title="收起缩略小图">−</button>
                     </div>
                     <canvas class="ldag-minimap" id="logicMinimap"></canvas>
                   </div>`
              : ''
          }
        </div>
      </div>
    `;
  }

  /* ==================== 画布交互绑定：ResizeObserver 实时零断层连线、展开子链、跨会话分支 ==================== */
  bindCanvasEvents(el, sid) {
    if (this._cardResizeObserver) {
      this._cardResizeObserver.disconnect();
      this._cardResizeObserver = null;
    }

    el.querySelector('#btnEnableLogicDagNow')?.addEventListener('click', async () => {
      await api.put(`/api/harness/plugins/${LOGIC_DAG_PLUGIN_ID}/toggle`, { enabled: true });
      await this.chat.refreshMeta();
      this.chat.render();
      toast('已启用知识逻辑链画布插件', '✓');
    });

    const vp = el.querySelector('#logicCanvasVp');
    const stage = el.querySelector('#logicCanvasStage');
    const edgesGroup = el.querySelector('#logicEdgesGroup');
    const tempWire = el.querySelector('#logicTempWire');
    const scaleReadout = el.querySelector('#lcScaleReadout');
    const minimap = el.querySelector('#logicMinimap');
    if (!vp || !stage || !edgesGroup || !sid) return;

    const st = this.chat.slotState(sid);
    const lc = st.logicChain || { nodes: [], edges: [] };
    const nodes = lc.nodes || [];
    const edges = lc.edges || [];
    const activeSet = new Set(lc.active_lineage_ids || nodes.map((n) => n.id));
    const nodeById = new Map(nodes.map((n, i) => [n.id || `nd_${i}`, n]));
    const cState = this.ensureCanvasState(sid);

    const lineageShell = el.querySelector('#ldagLineageShell');
    const previewToggleBtn = el.querySelector('#btnToggleLdagPreview');
    const setPreviewOpenSmooth = (nextOpen) => {
      this.previewOpen = Boolean(nextOpen);
      lineageShell?.classList.toggle('is-open', this.previewOpen);
      previewToggleBtn?.classList.toggle('is-open', this.previewOpen);
      previewToggleBtn?.setAttribute('aria-expanded', this.previewOpen ? 'true' : 'false');
      previewToggleBtn?.querySelector('.kw-fold-chev')?.classList.toggle('is-open', this.previewOpen);
    };
    previewToggleBtn?.addEventListener('click', () => setPreviewOpenSmooth(!this.previewOpen));
    el.querySelector('#btnCloseLdagPreview')?.addEventListener('click', () => setPreviewOpenSmooth(false));
    el.querySelector('#btnToggleDagSplitStage')?.addEventListener('click', () => {
      this.splitStage = !this.splitStage;
      const ws = this.chat.root.querySelector('.chat-workspace');
      ws?.classList.toggle('dag-split-stage', this.splitStage);
      this.chat.refreshInspector();
    });
    el.querySelector('#btnLogicDagPluginCfg')?.addEventListener('click', () => this.openPluginSettingsModal(sid));
    // 记忆入口（定稿：记忆放进逻辑链与设置管理，不占对话顶栏闲置键；已按定稿移除逻辑链顶栏「存入笔记」按钮）
    el.querySelector('#btnLogicOpenMemory')?.addEventListener('click', () => {
      const ctx = st.context || {};
      const memItems = ctx.memory?.items || [];
      const protectedItems = ctx.protected || [];
      openModal({
        title: '本场结构化记忆与学习背景',
        width: 520,
        bodyHTML: `
          <div style="display:grid;gap:10px">
            <div class="tiny" style="line-height:1.6">
              知络只会把精炼的学习状态和命中的资料片段带给模型，不会把整篇长笔记硬塞进对话里。一个知识点在对话里聊透，并且写进关联笔记后，才算真正掌握。
            </div>
            <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
              <b style="font-size:13px">本场命中的记忆与保底背景 (${memItems.length + protectedItems.length})</b>
              <div style="display:grid;gap:5px;margin-top:7px">
                ${
                  protectedItems.length || memItems.length
                    ? [
                        ...protectedItems.map((p) => `<div class="tiny">· ${esc(p.title || p.kind || '学习背景')}</div>`),
                        ...memItems.slice(0, 8).map((m) => `<div class="tiny">· ${esc(typeof m === 'string' ? m : m.text || m.summary || m.title || '')}</div>`),
                      ].join('')
                    : `<div class="tiny">本场尚未产生跨轮记忆命中，发出提问后自动按需检索。</div>`
                }
              </div>
            </div>
          </div>`,
        footHTML: `<button type="button" class="btn sm" id="btnCloseLogicMem">关闭</button>
          <button type="button" class="btn sm primary" id="btnGoSettingsMemLab">前往设置管理记忆策略 →</button>`,
        onMount: (mRoot, close) => {
          mRoot.querySelector('#btnCloseLogicMem').onclick = close;
          mRoot.querySelector('#btnGoSettingsMemLab').onclick = () => {
            close();
            this.chat.app.switchView('studio', 'memlab');
          };
        },
      });
    });
    el.querySelector('#btnCollapseMinimap')?.addEventListener('click', (e) => {
      e.stopPropagation();
      this.minimapCollapsed = true;
      this.chat.refreshInspector();
    });
    el.querySelector('#btnExpandMinimap')?.addEventListener('click', (e) => {
      e.stopPropagation();
      this.minimapCollapsed = false;
      this.chat.refreshInspector();
    });
    el.querySelector('#btnAddClipManual')?.addEventListener('click', () => this.openManualAddNodeModal(sid));
    el.querySelector('#btnEmptyAddNode')?.addEventListener('click', () => this.openManualAddNodeModal(sid));
    el.querySelector('#btnLinkSessionTop')?.addEventListener('click', (e) => this.openLinkSessionPopoverOrModal(sid, e.currentTarget));
    el.querySelector('#btnEmptyLinkSess')?.addEventListener('click', (e) => this.openLinkSessionPopoverOrModal(sid, e.currentTarget));

    // 多会话关联胶囊点击跳转 / 解除关联
    el.querySelectorAll('[data-rel-jump]').forEach((btn) => {
      btn.addEventListener('click', async (ev) => {
        const targetSid = btn.dataset.relJump;
        if (!targetSid) return;
        if (ev.shiftKey && window.innerWidth > 860) {
          await this.chat.openInSplit(targetSid);
        } else {
          await this.chat.selectSession(targetSid);
        }
      });
    });
    el.querySelectorAll('[data-rel-unlink]').forEach((btn) => {
      btn.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        const otherSid = btn.dataset.relUnlink;
        if (!otherSid) return;
        st.logicChain = await api.del(`/api/chat/sessions/${sid}/link-session/${otherSid}`);
        this.chat.refreshInspector();
        this._refreshBannerHost(sid);
        toast('已解除该跨会话关联', '✓');
      });
    });

    const boxSizeCache = new Map();
    const getNodeXY = (ce) => {
      const nid = ce.dataset.cnodeId;
      const loc = nid ? cState.localPos.get(nid) : null;
      if (loc) return loc;
      return { x: Number(ce.dataset.x || 0), y: Number(ce.dataset.y || 0) };
    };
    const setNodeXY = (ce, nx, ny) => {
      const nid = ce.dataset.cnodeId;
      ce.dataset.x = String(nx);
      ce.dataset.y = String(ny);
      ce.style.transform = `translate3d(${nx}px, ${ny}px, 0)`;
      if (nid) cState.localPos.set(nid, { x: nx, y: ny });
    };
    const syncAllCardSizes = () => {
      stage.querySelectorAll('.logic-cnode[data-cnode-id]').forEach((ce) => {
        boxSizeCache.set(ce.dataset.cnodeId, {
          w: ce.offsetWidth || 228,
          h: ce.offsetHeight || 86,
        });
      });
    };
    const resolveSameColumnOverlaps = () => {
      if (!cState.manualDraggedIds) cState.manualDraggedIds = new Set();
      const entries = Array.from(stage.querySelectorAll('.logic-cnode[data-cnode-id]'))
        .map((ce) => {
          const nid = ce.dataset.cnodeId;
          const xy = getNodeXY(ce);
          const sz = boxSizeCache.get(nid) || { w: ce.offsetWidth || 228, h: ce.offsetHeight || 86 };
          return { ce, nid, x: xy.x, y: xy.y, w: sz.w, h: sz.h };
        })
        .sort((a, b) => a.y - b.y || a.x - b.x);
      let moved = false;
      for (let i = 0; i < entries.length; i++) {
        const a = entries[i];
        for (let j = i + 1; j < entries.length; j++) {
          const b = entries[j];
          if (cState.manualDraggedIds.has(b.nid)) continue;
          if (Math.abs(a.x - b.x) < Math.max(a.w, b.w) * 0.85 && b.y < a.y + a.h + 24) {
            b.y = Math.round(a.y + a.h + 24);
            setNodeXY(b.ce, b.x, b.y);
            moved = true;
          }
        }
      }
      return moved;
    };
    syncAllCardSizes();
    resolveSameColumnOverlaps();

    const getCardMetrics = () => {
      const map = new Map();
      stage.querySelectorAll('.logic-cnode[data-cnode-id]').forEach((ce) => {
        const nid = ce.dataset.cnodeId;
        const xy = getNodeXY(ce);
        let sz = boxSizeCache.get(nid);
        if (!sz) {
          sz = { w: ce.offsetWidth || 228, h: ce.offsetHeight || 86 };
          boxSizeCache.set(nid, sz);
        }
        map.set(nid, {
          x: xy.x,
          y: xy.y,
          w: sz.w,
          h: sz.h,
        });
      });
      return map;
    };

    /* ==================== 建筑线稿风精致微缩卡片导航小图 ==================== */
    const CSS_MW = 132;
    const CSS_MH = 78;
    const drawMinimap = (cardMap) => {
      if (!minimap) return;
      const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
      const targetW = Math.round(CSS_MW * dpr);
      const targetH = Math.round(CSS_MH * dpr);
      if (minimap.width !== targetW || minimap.height !== targetH) {
        minimap.width = targetW;
        minimap.height = targetH;
        minimap.style.width = `${CSS_MW}px`;
        minimap.style.height = `${CSS_MH}px`;
      }
      const ctx = minimap.getContext('2d');
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, CSS_MW, CSS_MH);
      if (!cardMap.size) return;

      const isDark = document.documentElement.dataset.theme === 'dark';
      const cs = getComputedStyle(document.documentElement);
      const colAccent = cs.getPropertyValue('--accent').trim() || '#5b68f6';
      const colOk = cs.getPropertyValue('--ok').trim() || '#10b981';
      const colWarn = cs.getPropertyValue('--warn').trim() || '#f59e0b';
      const colIdea = cs.getPropertyValue('--idea').trim() || '#8b5cf6';
      const colMuted = cs.getPropertyValue('--ink-3').trim() || '#888';

      // 0. 极淡微缩点阵底纹（与主画布呼吸统一）
      ctx.fillStyle = isDark ? 'rgba(255,255,255,0.07)' : 'rgba(20,24,40,0.08)';
      for (let gx = 8; gx < CSS_MW; gx += 11) {
        for (let gy = 7; gy < CSS_MH; gy += 11) {
          ctx.fillRect(gx, gy, 1, 1);
        }
      }

      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      cardMap.forEach((r) => {
        minX = Math.min(minX, r.x);
        minY = Math.min(minY, r.y);
        maxX = Math.max(maxX, r.x + r.w);
        maxY = Math.max(maxY, r.y + r.h);
      });
      const pad = 90;
      minX -= pad; minY -= pad; maxX += pad; maxY += pad;
      const spanW = Math.max(520, maxX - minX);
      const spanH = Math.max(380, maxY - minY);
      // 严格限制最大缩略比例 <= 0.165，让 1~3 个节点也始终呈现精致微缩卡片，绝不膨胀成笨重色砖
      const s = Math.min(0.165, (CSS_MW - 18) / spanW, (CSS_MH - 16) / spanH);
      const ox = (CSS_MW - (maxX - minX) * s) * 0.5 - minX * s;
      const oy = (CSS_MH - (maxY - minY) * s) * 0.5 - minY * s;
      minimap._proj = { s, ox, oy };

      const roundRectPath = (x, y, w, h, r) => {
        const rr = Math.min(r, w * 0.5, h * 0.5);
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x, y, w, h, rr);
        else ctx.rect(x, y, w, h);
      };

      // 1. 纤细贝塞尔微缩连线
      ctx.lineWidth = 1.15;
      ctx.lineCap = 'round';
      for (const ed of edges) {
        const a = cardMap.get(ed.from);
        const b = cardMap.get(ed.to);
        if (!a || !b) continue;
        const x1 = ox + (a.x + a.w * 0.5) * s;
        const y1 = oy + (a.y + a.h) * s;
        const x2 = ox + (b.x + b.w * 0.5) * s;
        const y2 = oy + b.y * s;
        const midY = (y1 + y2) * 0.5;
        ctx.strokeStyle =
          ed.active === false ? colMuted : ed.wire_kind === 'portal' ? colIdea : ed.wire_kind === 'branch' ? colWarn : colAccent;
        ctx.globalAlpha = ed.active !== false ? 0.62 : 0.22;
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.bezierCurveTo(x1, midY, x2, midY, x2, y2);
        ctx.stroke();
      }

      // 2. 精致微缩白/墨卡片（带左侧色彩竖条与微缩文字横线）
      cardMap.forEach((r, id) => {
        const nd = nodeById.get(id);
        const rx = ox + r.x * s;
        const ry = oy + r.y * s;
        const rw = Math.max(18, r.w * s);
        const rh = Math.max(8, r.h * s);
        const isPortal = nd?.stage === 'session_branch' || nd?.stage === 'session_origin';
        const barCol =
          lc.focus_node_id === id
            ? colWarn
            : nd?.stage === 'session_origin'
            ? colOk
            : isPortal
            ? colIdea
            : activeSet.has(id)
            ? colAccent
            : colMuted;

        ctx.globalAlpha = activeSet.has(id) || isPortal ? 0.96 : 0.42;
        roundRectPath(rx, ry, rw, rh, 3.2);
        ctx.fillStyle = isDark ? 'rgba(38, 44, 62, 0.96)' : 'rgba(255, 255, 255, 0.96)';
        ctx.fill();
        ctx.lineWidth = 0.85;
        ctx.strokeStyle = isDark ? 'rgba(160, 174, 210, 0.28)' : 'rgba(91, 104, 246, 0.28)';
        ctx.stroke();

        // 左侧微缩色标竖条
        roundRectPath(rx + 1.8, ry + 1.8, 2.2, Math.max(3, rh - 3.6), 1.1);
        ctx.fillStyle = barCol;
        ctx.fill();

        // 内部两道微缩标题纹理线
        if (rw >= 20 && rh >= 8) {
          ctx.fillStyle = isDark ? 'rgba(220, 228, 245, 0.48)' : 'rgba(30, 41, 59, 0.36)';
          roundRectPath(rx + 6, ry + 2.8, Math.min(rw - 9, rw * 0.56), 1.5, 0.7);
          ctx.fill();
          if (rh >= 11) {
            ctx.fillStyle = isDark ? 'rgba(160, 174, 205, 0.26)' : 'rgba(100, 116, 139, 0.22)';
            roundRectPath(rx + 6, ry + 5.8, Math.min(rw - 11, rw * 0.38), 1.2, 0.6);
            ctx.fill();
          }
        }
      });

      // 3. 轻盈内缩取景镜头框（柔和虚线微光，绝不贴边形成生硬绿框）
      const vw = vp.clientWidth || 340;
      const vh = vp.clientHeight || 420;
      const rawLx = ox + (-cState.panX / cState.scale) * s;
      const rawLy = oy + (-cState.panY / cState.scale) * s;
      const rawLw = (vw / cState.scale) * s;
      const rawLh = (vh / cState.scale) * s;
      const lx = Math.max(4, Math.min(CSS_MW - 18, rawLx));
      const ly = Math.max(4, Math.min(CSS_MH - 14, rawLy));
      const lw = Math.max(16, Math.min(CSS_MW - lx - 4, rawLw - Math.max(0, 4 - rawLx)));
      const lh = Math.max(12, Math.min(CSS_MH - ly - 4, rawLh - Math.max(0, 4 - rawLy)));

      roundRectPath(lx, ly, lw, lh, 6);
      ctx.globalAlpha = 1;
      ctx.fillStyle = isDark ? 'rgba(124, 140, 255, 0.06)' : 'rgba(91, 104, 246, 0.045)';
      ctx.fill();
      ctx.setLineDash([3, 2.5]);
      ctx.strokeStyle = isDark ? 'rgba(148, 163, 255, 0.5)' : 'rgba(91, 104, 246, 0.42)';
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.setLineDash([]);
    };

    const buildBezierD = (a, b) => {
      const sameRow = Math.abs(a.y + a.h * 0.5 - (b.y + b.h * 0.5)) < Math.max(a.h, b.h) * 0.65;
      let x1, y1, x2, y2, c1x, c1y, c2x, c2y;
      if (sameRow && b.x > a.x + a.w + 14) {
        x1 = a.x + a.w;
        y1 = a.y + a.h * 0.5;
        x2 = b.x - 1;
        y2 = b.y + b.h * 0.5;
        const dx = Math.max(28, (x2 - x1) * 0.46);
        c1x = x1 + dx; c1y = y1; c2x = x2 - dx; c2y = y2;
      } else if (sameRow && a.x > b.x + b.w + 14) {
        x1 = a.x;
        y1 = a.y + a.h * 0.5;
        x2 = b.x + b.w + 1;
        y2 = b.y + b.h * 0.5;
        const dx = Math.max(28, (x1 - x2) * 0.46);
        c1x = x1 - dx; c1y = y1; c2x = x2 + dx; c2y = y2;
      } else {
        x1 = a.x + a.w * 0.5;
        y1 = a.y + a.h;
        x2 = b.x + b.w * 0.5;
        y2 = b.y - 1;
        const dy = Math.max(28, Math.abs(y2 - y1) * 0.48);
        c1x = x1; c1y = y1 + dy; c2x = x2; c2y = y2 - dy;
      }
      return {
        d: `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${c1x.toFixed(1)} ${c1y.toFixed(1)}, ${c2x.toFixed(1)} ${c2y.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`,
        mx: (x1 + x2) * 0.5,
        my: (y1 + y2) * 0.5,
      };
    };

    let _lastMinimapTs = 0;
    const SVG_NS = 'http://www.w3.org/2000/svg';
    const edgeDomMap = new Map();
    const attachEdgeClick = (grp, eid) => {
      grp.addEventListener('click', async (ev) => {
        ev.stopPropagation();
        const targetEdge = edges.find((x) => x.id === eid);
        if (targetEdge?.wire_kind === 'portal') {
          const portalNode = nodeById.get(targetEdge.to);
          if (portalNode?.target_session_id) {
            await this.chat.selectSession(portalNode.target_session_id);
          }
          return;
        }
        const willPrune = targetEdge?.active !== false;
        await this.patchDag(sid, { toggle_edge: eid });
        toast(
          willPrune ? '已剪断该上下文连线（对应上游已从下一问排除，节点保留）' : '已恢复该上下文连线',
          willPrune ? '✂' : '✓'
        );
      });
    };

    const redrawEdges = ({ fast = false } = {}) => {
      const cardMap = getCardMetrics();
      const markerMap = {
        main: 'url(#ldagArrowMain)',
        branch: 'url(#ldagArrowBranch)',
        reference: 'url(#ldagArrowRef)',
        portal: 'url(#ldagArrowPortal)',
      };
      const seenIds = new Set();
      for (const ed of edges) {
        const a = cardMap.get(ed.from);
        const b = cardMap.get(ed.to);
        if (!a || !b) continue;
        seenIds.add(ed.id);
        const { d, mx, my } = buildBezierD(a, b);
        const isAct = ed.active !== false;
        const isPortalEdge = ed.wire_kind === 'portal';
        const inLineage = isAct && (isPortalEdge || (activeSet.has(ed.from) && activeSet.has(ed.to)));
        const wk = ed.wire_kind || 'main';
        const marker = isAct ? markerMap[wk] || markerMap.main : 'url(#ldagArrowMuted)';
        const lbl = isAct ? ed.label || '' : '已断线 · 点击恢复';
        const clsName = `ldag-edge-grp ${isAct ? `wk-${wk}` : 'is-pruned'} ${inLineage ? 'is-lineage' : ''}`;

        let entry = edgeDomMap.get(ed.id);
        if (!entry) {
          const grp = document.createElementNS(SVG_NS, 'g');
          grp.dataset.edgeId = ed.id;
          const hit = document.createElementNS(SVG_NS, 'path');
          hit.setAttribute('class', 'ldag-edge-hit');
          const main = document.createElementNS(SVG_NS, 'path');
          main.setAttribute('class', 'logic-edge-path');
          const txt = document.createElementNS(SVG_NS, 'text');
          txt.setAttribute('class', 'logic-edge-lbl');
          txt.setAttribute('text-anchor', 'middle');
          grp.appendChild(hit);
          grp.appendChild(main);
          grp.appendChild(txt);
          attachEdgeClick(grp, ed.id);
          edgesGroup.appendChild(grp);
          entry = { grp, hit, main, txt };
          edgeDomMap.set(ed.id, entry);
        }
        entry.grp.setAttribute('class', clsName);
        entry.hit.setAttribute('d', d);
        entry.main.setAttribute('d', d);
        entry.main.setAttribute('marker-end', marker);
        if (lbl) {
          entry.txt.textContent = lbl;
          entry.txt.setAttribute('x', mx.toFixed(1));
          entry.txt.setAttribute('y', (my - 3).toFixed(1));
          entry.txt.style.display = '';
        } else {
          entry.txt.style.display = 'none';
        }
      }
      for (const [oldId, entry] of edgeDomMap.entries()) {
        if (!seenIds.has(oldId)) {
          entry.grp.remove();
          edgeDomMap.delete(oldId);
        }
      }
      const now = performance.now();
      if (!fast || now - _lastMinimapTs > 110) {
        _lastMinimapTs = now;
        drawMinimap(cardMap);
      }
    };

    let _lastGridStep = 0;
    const applyTransform = ({ fast = false } = {}) => {
      const prevTier = stage.dataset.zoomTier;
      const nextTier = this.zoomTier(cState.scale);
      stage.style.transform = `translate3d(${cState.panX.toFixed(1)}px, ${cState.panY.toFixed(1)}px, 0) scale(${cState.scale.toFixed(3)})`;
      stage.dataset.zoomTier = nextTier;
      const gridStep = Math.max(12, Math.round(22 * cState.scale));
      if (gridStep !== _lastGridStep) {
        _lastGridStep = gridStep;
        vp.style.backgroundSize = `${gridStep}px ${gridStep}px`;
      }
      if (!fast || (window.innerWidth || 1280) > 860) {
        vp.style.backgroundPosition = `${Math.round(cState.panX)}px ${Math.round(cState.panY)}px`;
      }
      if (scaleReadout) scaleReadout.textContent = `${Math.round(cState.scale * 100)}%`;
      if (prevTier !== nextTier) {
        syncAllCardSizes();
        redrawEdges();
      } else {
        const now = performance.now();
        if (!fast || now - _lastMinimapTs > 110) {
          _lastMinimapTs = now;
          drawMinimap(getCardMetrics());
        }
      }
    };

    // 点击脉络抽屉中的步骤：平滑缓动平移画布聚焦到对应节点卡片并触发呼吸高光环
    el.querySelectorAll('[data-lineage-jump]').forEach((jumpBtn) => {
      jumpBtn.addEventListener('click', () => {
        const targetNid = jumpBtn.dataset.lineageJump;
        if (!targetNid) return;
        const cardEl = stage.querySelector(`.logic-cnode[data-cnode-id="${CSS.escape(targetNid)}"]`);
        if (!cardEl) return;
        cState.selectedNodeId = targetNid;
        stage.querySelectorAll('.logic-cnode').forEach((ce) => ce.classList.toggle('is-active', ce === cardEl));
        cardEl.classList.remove('ldag-pulse-focus');
        void cardEl.offsetWidth;
        cardEl.classList.add('ldag-pulse-focus');

        const vw = vp.clientWidth || 380;
        const vh = vp.clientHeight || 420;
        const xy = getNodeXY(cardEl);
        const sz = boxSizeCache.get(targetNid) || { w: cardEl.offsetWidth || 246, h: cardEl.offsetHeight || 96 };
        const cx = xy.x + sz.w * 0.5;
        const cy = xy.y + sz.h * 0.5;
        const startX = cState.panX;
        const startY = cState.panY;
        const endX = vw * 0.5 - cx * cState.scale;
        const endY = vh * 0.44 - cy * cState.scale;
        const t0 = performance.now();
        const dur = 320;
        const stepAnim = (now) => {
          const t = Math.min(1, (now - t0) / dur);
          const ease = 1 - Math.pow(1 - t, 3);
          cState.panX = startX + (endX - startX) * ease;
          cState.panY = startY + (endY - startY) * ease;
          applyTransform();
          if (t < 1) requestAnimationFrame(stepAnim);
        };
        requestAnimationFrame(stepAnim);

        const ndObj = nodeById.get(targetNid);
        if (ndObj?.message_id) {
          this.chat.jumpToLogicNodeDialogue(sid, ndObj);
        }
      });
    });

    // 监听所有节点卡片实际渲染尺寸变化，经单帧 rAF 合并避免连续重排闪屏
    if (typeof ResizeObserver !== 'undefined') {
      let roRaf = 0;
      this._cardResizeObserver = new ResizeObserver((entries) => {
        if (!stage.isConnected) {
          this._cardResizeObserver?.disconnect();
          return;
        }
        entries.forEach((ent) => {
          const ce = ent.target;
          const nid = ce?.dataset?.cnodeId;
          if (nid) {
            boxSizeCache.set(nid, {
              w: ce.offsetWidth || 228,
              h: ce.offsetHeight || 86,
            });
          }
        });
        if (!roRaf) {
          roRaf = requestAnimationFrame(() => {
            roRaf = 0;
            if (stage.isConnected) {
              resolveSameColumnOverlaps();
              redrawEdges();
            }
          });
        }
      });
      stage.querySelectorAll('.logic-cnode').forEach((ce) => this._cardResizeObserver.observe(ce));
    }

    const fitCanvas = async (resetServerPos = false) => {
      if (resetServerPos) {
        cState.localPos.clear();
        cState.manualDraggedIds?.clear();
        await this.patchDag(sid, { reset_layout: true }, { silent: true });
        this.chat.refreshInspector();
        return;
      }
      const cards = Array.from(stage.querySelectorAll('.logic-cnode'));
      if (!cards.length) return;
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      cards.forEach((ce) => {
        const xy = getNodeXY(ce);
        const sz = boxSizeCache.get(ce.dataset.cnodeId) || { w: ce.offsetWidth || 228, h: ce.offsetHeight || 86 };
        minX = Math.min(minX, xy.x);
        minY = Math.min(minY, xy.y);
        maxX = Math.max(maxX, xy.x + sz.w);
        maxY = Math.max(maxY, xy.y + sz.h);
      });
      const vw = vp.clientWidth || 340;
      const vh = vp.clientHeight || 430;
      const isCompactVp = vw <= 520 || (window.innerWidth || 1280) <= 860;
      if (isCompactVp) {
        const focusEl =
          (lc.focus_node_id && stage.querySelector(`.logic-cnode[data-cnode-id="${CSS.escape(lc.focus_node_id)}"]`)) ||
          (cState.selectedNodeId && stage.querySelector(`.logic-cnode[data-cnode-id="${CSS.escape(cState.selectedNodeId)}"]`)) ||
          cards[cards.length - 1] ||
          cards[0];
        const fxy = getNodeXY(focusEl);
        const fsz = boxSizeCache.get(focusEl.dataset.cnodeId) || { w: focusEl.offsetWidth || 244, h: focusEl.offsetHeight || 108 };
        const mobScale = Math.max(0.88, Math.min(1.0, (vw - 24) / Math.max(240, fsz.w + 16)));
        cState.scale = mobScale;
        cState.panX = Math.round((vw - fsz.w * mobScale) * 0.5 - fxy.x * mobScale);
        cState.panY = Math.round(16 - fxy.y * mobScale);
      } else {
        const contentW = Math.max(220, maxX - minX + 56);
        const contentH = Math.max(180, maxY - minY + 76);
        const fitScale = Math.max(0.76, Math.min(1.0, Math.min(vw / contentW, vh / contentH)));
        cState.scale = fitScale;
        cState.panX = Math.round((vw - (maxX - minX) * fitScale) * 0.5 - minX * fitScale);
        cState.panY = Math.max(18, Math.round((vh - (maxY - minY) * fitScale) * 0.24 - minY * fitScale));
      }
      applyTransform();
      redrawEdges();
    };

    const sig = `${sid}:${nodes.length}:${this.splitStage ? 1 : 0}`;
    // 同步首帧立即绘制连线与视口变换，消除 1 帧空 SVG 闪烁
    if (nodes.length && cState.fittedForSig !== sig) {
      cState.fittedForSig = sig;
      fitCanvas(false);
    } else {
      applyTransform();
      redrawEdges();
    }
    requestAnimationFrame(() => {
      if (!stage.isConnected) return;
      applyTransform();
      redrawEdges();
    });

    // 1. 端口拖拽连线
    stage.querySelectorAll('[data-port-out]').forEach((outPort) => {
      outPort.addEventListener('pointerdown', (e) => {
        e.stopPropagation();
        e.preventDefault();
        const fromId = outPort.dataset.portOut;
        const cardMap = getCardMetrics();
        const srcBox = cardMap.get(fromId);
        if (!srcBox || !tempWire) return;
        const x1 = srcBox.x + srcBox.w * 0.5;
        const y1 = srcBox.y + srcBox.h;
        stage.classList.add('is-wiring');
        tempWire.style.display = 'block';
        outPort.setPointerCapture?.(e.pointerId);

        const toWorld = (clientX, clientY) => {
          const r = vp.getBoundingClientRect();
          return {
            x: (clientX - r.left - cState.panX) / cState.scale,
            y: (clientY - r.top - cState.panY) / cState.scale,
          };
        };

        const onWireMove = (me) => {
          const pt = toWorld(me.clientX, me.clientY);
          const dy = Math.max(28, Math.abs(pt.y - y1) * 0.45);
          tempWire.setAttribute('d', `M ${x1} ${y1} C ${x1} ${y1 + dy}, ${pt.x} ${pt.y - dy}, ${pt.x} ${pt.y}`);
        };

        const onWireUp = async (ue) => {
          outPort.releasePointerCapture?.(ue.pointerId);
          outPort.removeEventListener('pointermove', onWireMove);
          outPort.removeEventListener('pointerup', onWireUp);
          outPort.removeEventListener('pointercancel', onWireUp);
          stage.classList.remove('is-wiring');
          tempWire.style.display = 'none';
          const dropTarget = document.elementFromPoint(ue.clientX, ue.clientY);
          const destCard = dropTarget?.closest?.('.logic-cnode[data-cnode-id]');
          const toId = destCard?.dataset?.cnodeId;
          if (toId && toId !== fromId) {
            await this.patchDag(sid, {
              add_edge: { from: fromId, to: toId, label: '合流上下文', wire_kind: 'branch' },
            });
            toast('已连接知识路径：两条支线将共同汇入后续上下文', '⑂');
          }
        };

        outPort.addEventListener('pointermove', onWireMove);
        outPort.addEventListener('pointerup', onWireUp);
        outPort.addEventListener('pointercancel', onWireUp);
      });
    });

    // 2. 节点自由拖拽摆位 + 轻点定位原对话段落（或跨会话直达）
    stage.querySelectorAll('.logic-cnode[data-cnode-id]').forEach((cardEl) => {
      cardEl.addEventListener('pointerdown', (e) => {
        if (
          e.target.closest('.logic-cnode-mini-btn') ||
          e.target.closest('.ldag-port') ||
          e.target.closest('.ldag-del-clip') ||
          e.target.closest('.ldag-detail-chain')
        ) {
          return;
        }
        e.stopPropagation();
        const nid = cardEl.dataset.cnodeId;
        const startX = e.clientX;
        const startY = e.clientY;
        const origXY = getNodeXY(cardEl);
        const origX = origXY.x;
        const origY = origXY.y;
        let dragged = false;
        let rafDrag = 0;
        let pendingX = origX;
        let pendingY = origY;
        cardEl.setPointerCapture?.(e.pointerId);

        const flushDragFrame = () => {
          rafDrag = 0;
          setNodeXY(cardEl, pendingX, pendingY);
          redrawEdges({ fast: true });
        };

        const onMove = (me) => {
          if (!dragged && Math.hypot(me.clientX - startX, me.clientY - startY) > 5) {
            dragged = true;
            cardEl.classList.add('is-dragging');
          }
          if (dragged) {
            pendingX = Math.round(origX + (me.clientX - startX) / cState.scale);
            pendingY = Math.round(origY + (me.clientY - startY) / cState.scale);
            if (!rafDrag) {
              rafDrag = requestAnimationFrame(flushDragFrame);
            }
          }
        };

        const onUp = (ue) => {
          if (rafDrag) {
            cancelAnimationFrame(rafDrag);
            rafDrag = 0;
          }
          cardEl.releasePointerCapture?.(ue.pointerId);
          cardEl.classList.remove('is-dragging');
          cardEl.removeEventListener('pointermove', onMove);
          cardEl.removeEventListener('pointerup', onUp);
          cardEl.removeEventListener('pointercancel', onUp);
          if (dragged) {
            if (!cState.manualDraggedIds) cState.manualDraggedIds = new Set();
            cState.manualDraggedIds.add(nid);
            setNodeXY(cardEl, pendingX, pendingY);
            redrawEdges({ fast: false });
            clearTimeout(this._savePosTimer);
            this._savePosTimer = setTimeout(() => {
              const posPayload = {};
              cState.localPos.forEach((xy, k) => {
                posPayload[k] = xy;
              });
              this.patchDag(sid, { positions: posPayload }, { silent: true }).catch(() => {});
            }, 380);
          } else {
            cState.selectedNodeId = nid;
            stage.querySelectorAll('.logic-cnode').forEach((c) => c.classList.toggle('is-active', c === cardEl));
            const nd = nodeById.get(nid);
            if (nd?.stage === 'session_branch' && nd.target_session_id) {
              if (ue.shiftKey && window.innerWidth > 860) {
                this.chat.openInSplit(nd.target_session_id);
              } else {
                this.chat.selectSession(nd.target_session_id);
              }
            } else {
              this.chat.jumpToLogicNodeDialogue(sid, nd);
            }
          }
        };

        cardEl.addEventListener('pointermove', onMove);
        cardEl.addEventListener('pointerup', onUp);
        cardEl.addEventListener('pointercancel', onUp);
      });
    });

    // 3. 点击「▾ 详细逻辑 (N)」原地展开本轮内部详细逻辑链（自动顺移下方同列节点，杜绝遮挡！）
    stage.querySelectorAll('[data-cnode-detail]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const nid = btn.dataset.cnodeDetail;
        const cardEl = stage.querySelector(`.logic-cnode[data-cnode-id="${CSS.escape(nid)}"]`);
        const prevH = cardEl?.offsetHeight || 92;
        const prevXY = cardEl ? getNodeXY(cardEl) : { x: 0, y: 0 };
        const prevY = prevXY.y;
        const prevX = prevXY.x;

        const expanding = !cState.expandedIds.has(nid);
        if (expanding) {
          cState.expandedIds.add(nid);
          if (cState.scale < 0.75) cState.scale = 0.88;
        } else {
          cState.expandedIds.delete(nid);
        }
        this.chat.refreshInspector();

        // 在下一帧按真实高度差顺移正下方节点，保持画布呼吸感与连线紧贴
        requestAnimationFrame(() => {
          const freshStage = document.getElementById('logicCanvasStage');
          const freshCard = freshStage?.querySelector(`.logic-cnode[data-cnode-id="${CSS.escape(nid)}"]`);
          if (!freshStage || !freshCard) return;
          const deltaH = (freshCard.offsetHeight || prevH) - prevH;
          if (Math.abs(deltaH) > 8) {
            freshStage.querySelectorAll('.logic-cnode[data-cnode-id]').forEach((otherEl) => {
              const oid = otherEl.dataset.cnodeId;
              if (oid === nid) return;
              const ox = Number(otherEl.dataset.x || 0);
              const oy = Number(otherEl.dataset.y || 0);
              if (oy > prevY + 20 && Math.abs(ox - prevX) < 160) {
                const nextY = Math.max(20, oy + deltaH);
                otherEl.dataset.y = String(nextY);
                otherEl.style.transform = `translate3d(${ox}px, ${nextY}px, 0)`;
                cState.localPos.set(oid, { x: ox, y: nextY });
              }
            });
          }
        });
      });
    });

    // 详细逻辑链内部子步骤：点击精准定位对应小节 / 代码块 / 随堂测验；点击 ↗ 从该子步骤衍生新会话
    stage.querySelectorAll('[data-dstep-idx]').forEach((stepEl) => {
      stepEl.addEventListener('click', (e) => {
        if (e.target.closest('[data-fork-step]')) return;
        e.stopPropagation();
        const nid = stepEl.dataset.dstepNode;
        const idx = Number(stepEl.dataset.dstepIdx || 0);
        const nd = nodeById.get(nid);
        const step = nd?.detail_steps?.[idx];
        if (!step) return;
        if (step.concept_id && !step.message_id) {
          this.chat.app.switchView('graph', step.concept_id);
          return;
        }
        this.chat.jumpToLogicNodeDialogue(sid, {
          ...nd,
          message_id: step.message_id || nd?.message_id,
          anchor_text: step.anchor_text || step.title,
          anchor_kind: step.anchor_kind || '',
        });
      });
    });

    stage.querySelectorAll('[data-fork-step]').forEach((forkBtn) => {
      forkBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const nid = forkBtn.dataset.forkNode;
        const idx = Number(forkBtn.dataset.forkStep || 0);
        const nd = nodeById.get(nid);
        const step = nd?.detail_steps?.[idx];
        this.spawnBranchedSession(sid, {
          nodeId: nid,
          stepTitle: step?.title || nd?.title || '',
          messageId: step?.message_id || nd?.message_id || null,
          quote: step?.summary || '',
          openSplit: e.shiftKey,
        });
      });
    });

    // 3b. 合并后的节点「理解梳理」：总结当前节点以上的全部上下文，并打开一个独立的新对话（绝不开多栏）
    stage.querySelectorAll('[data-cnode-understand-branch]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const nid = btn.dataset.cnodeUnderstandBranch;
        const nd = nodeById.get(nid);
        if (!nd) return;
        const activeEdges = edges.filter((ed) => ed.active !== false);
        const parentsOf = new Map();
        activeEdges.forEach((ed) => {
          if (!parentsOf.has(ed.to)) parentsOf.set(ed.to, []);
          parentsOf.get(ed.to).push(ed.from);
        });
        const upstreamIds = new Set();
        const q = [nid];
        while (q.length) {
          const cur = q.shift();
          if (upstreamIds.has(cur)) continue;
          upstreamIds.add(cur);
          (parentsOf.get(cur) || []).forEach((p) => q.push(p));
        }
        const orderedUpstream = nodes.filter((n) => upstreamIds.has(n.id));
        const msgMap = new Map((st.messages || []).map((m) => [String(m.id), m]));
        const summaryLines = orderedUpstream.map((n, i) => {
          const linkedMsg = n.message_id ? msgMap.get(String(n.message_id)) : null;
          const excerpt = n.summary || String(linkedMsg?.content || '').replace(/[\r\n#>*`]+/g, ' ').trim().slice(0, 140);
          return `${i + 1}. **${n.title || '关键节点'}**：${excerpt || '核心推演步骤'}`;
        });
        const upstreamSummaryMd = [
          `# ${nd.title || '节点'} · 前置脉络总结`,
          '',
          `> 已带上原对话《${this.chat.getSession(sid)?.title || '当前对话'}》里这一步之前的 ${orderedUpstream.length} 步关键脉络，你可以直接追问细节，或者点顶部“总结入库”存成 Markdown 笔记。`,
          '',
          '## 当前节点以上核心脉络',
          ...summaryLines,
        ].join('\n');

        await this.chat.startSessionWithSummaryContext({
          title: `理解梳理 · ${nd.title || '知识点'}`,
          summaryMarkdown: upstreamSummaryMd,
          sourceSessionId: sid,
          focusTopic: nd.title || '',
        });
      });
    });

    // 3c. 合并后的节点「参考资料」（原大纲 + 资料/图谱合并为一）：展示已有知识库里的资料、出处与关联脉络
    stage.querySelectorAll('[data-cnode-refs]').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const nid = btn.dataset.cnodeRefs;
        const nd = nodeById.get(nid);
        if (!nd) return;
        const allSrc = [];
        for (const m of st.messages || []) {
          for (const src of m.meta?.sources || []) {
            if (!allSrc.some((x) => x.ref === src.ref && x.title === src.title)) allSrc.push(src);
          }
        }
        const kbList = Array.isArray(this.chat.meta?.kbs) ? this.chat.meta.kbs : [];
        let kbHits = [];
        if (!isMobileUnconfigured() && nd.title) {
          try {
            const searchRes = await api.post('/api/kb/search', { query: nd.title, k: 6, include_notes: true }).catch(() => null);
            kbHits = Array.isArray(searchRes) ? searchRes : searchRes?.items || searchRes?.results || [];
          } catch {}
        }
        const details = Array.isArray(nd.detail_steps) ? nd.detail_steps : [];
        openModal({
          title: `参考资料 · ${esc(nd.title || '')}`,
          width: 520,
          bodyHTML: `
            <div style="display:grid;gap:11px">
              <div class="tiny" style="color:var(--ink-2)">当前节点：<b>${esc(nd.title || '未命名节点')}</b>${nd.summary ? ` — ${esc(nd.summary)}` : ''}</div>
              ${
                kbHits.length
                  ? `<div>
                      <div class="tiny" style="font-weight:600;margin-bottom:5px">知识库命中片段 (${kbHits.length})</div>
                      <div style="display:grid;gap:6px">
                        ${kbHits
                          .slice(0, 5)
                          .map(
                            (h) => `<div class="card" style="padding:8px 10px;background:var(--bg-subtle)">
                              <div style="font-size:12.5px;font-weight:600">${esc(h.title || h.doc_title || h.kb_name || '知识库资料')}</div>
                              <div class="tiny" style="margin-top:3px;line-height:1.5">${esc(String(h.text || h.snippet || h.content || '').slice(0, 150))}</div>
                            </div>`
                          )
                          .join('')}
                      </div>
                    </div>`
                  : ''
              }
              ${
                allSrc.length
                  ? `<div>
                      <div class="tiny" style="font-weight:600;margin-bottom:5px">本场引用出处 (${allSrc.length})</div>
                      <div style="display:grid;gap:6px">
                        ${allSrc
                          .slice(0, 6)
                          .map(
                            (src) => `<div class="card" style="padding:8px 10px;background:var(--bg-subtle)">
                              <div style="font-size:12.5px;font-weight:600">${esc(src.title || src.ref || '参考资料')}</div>
                              ${src.text ? `<div class="tiny" style="margin-top:3px">${esc(String(src.text).slice(0, 120))}</div>` : ''}
                            </div>`
                          )
                          .join('')}
                      </div>
                    </div>`
                  : ''
              }
              <div>
                <div class="tiny" style="font-weight:600;margin-bottom:5px">已有知识库 (${kbList.length})</div>
                ${
                  kbList.length
                    ? `<div style="display:grid;gap:6px">
                        ${kbList
                          .slice(0, 8)
                          .map(
                            (kb) => `<div class="card" style="padding:8px 10px;background:var(--bg-subtle);display:flex;align-items:center;justify-content:space-between;gap:8px">
                              <div style="min-width:0">
                                <div style="font-size:12.5px;font-weight:600">${esc(kb.name || kb.title || '资料库')}</div>
                                <div class="tiny">${esc(kb.subject || '通用资料')} · ${kb.doc_count ?? kb.chunks ?? 0} 份片段</div>
                              </div>
                              <span class="chip">知识库</span>
                            </div>`
                          )
                          .join('')}
                      </div>`
                    : `<div class="tiny" style="padding:10px 12px;border-radius:10px;background:var(--bg-subtle)">知识库里还没有上传资料，可以去“设置与工坊 → 我的参考资料库”导入讲义或教材。</div>`
                }
              </div>
              ${
                details.length
                  ? `<details class="card" style="padding:8px 10px;background:var(--bg-subtle)" open>
                      <summary class="tiny" style="cursor:pointer;font-weight:600">本节点内部逻辑链 (${details.length} 步 · 点击直达知识点出现位置)</summary>
                      <div style="display:grid;gap:5px;margin-top:7px">
                        ${details
                          .map(
                            (ds, i) => `<button type="button" class="btn sm ghost" data-modal-dstep="${i}" style="justify-content:flex-start;height:auto;padding:5px 8px;text-align:left;white-space:normal">
                              <span class="chip" style="margin-right:4px">${esc(ds.badge || `步骤 ${i + 1}`)}</span>
                              <span style="flex:1;min-width:0"><b>${esc(ds.title || '')}</b>${ds.summary ? ` <span class="tiny">· ${esc(ds.summary)}</span>` : ''}</span>
                              <span class="tiny" style="color:var(--accent)">定位 ↵</span>
                            </button>`
                          )
                          .join('')}
                      </div>
                    </details>`
                  : ''
              }
            </div>`,
          footHTML: `<button type="button" class="btn sm" id="btnCloseNodeSrc">关闭</button>
            <button type="button" class="btn sm" id="btnNodeOpenKbSettings">管理知识库</button>
            <button type="button" class="btn sm primary" id="btnJumpNodeToGraph">在知识脉络定位 →</button>`,
          onMount: (mRoot, close) => {
            mRoot.querySelector('#btnCloseNodeSrc').onclick = close;
            mRoot.querySelector('#btnNodeOpenKbSettings').onclick = () => {
              close();
              this.chat.app.switchView('studio', 'kb');
            };
            mRoot.querySelector('#btnJumpNodeToGraph').onclick = () => {
              close();
              this.chat.app.switchView('graph', nd.title || '');
            };
            mRoot.querySelectorAll('[data-modal-dstep]').forEach((sb) => {
              sb.onclick = () => {
                const step = details[Number(sb.dataset.modalDstep || 0)];
                close();
                if (!step) return;
                if (step.concept_id && !step.message_id) {
                  this.chat.app.switchView('graph', step.concept_id);
                  return;
                }
                this.chat.jumpToLogicNodeDialogue(sid, {
                  ...nd,
                  message_id: step.message_id || nd?.message_id,
                  anchor_text: step.anchor_text || step.title,
                  anchor_kind: step.anchor_kind || '',
                });
              };
            });
          },
        });
      });
    });

    // 4. 空白画布平移 + 滚轮缩放 + Minimap 拖拽/点击定位
    vp.addEventListener('pointerdown', (e) => {
      if (
        e.target.closest('.logic-cnode') ||
        e.target.closest('.logic-canvas-hud') ||
        e.target.closest('.ldag-minimap-wrap') ||
        e.target.closest('.ldag-empty-card') ||
        e.target.closest('.ldag-edge-grp')
      ) {
        return;
      }
      const sx = e.clientX;
      const sy = e.clientY;
      const ox = cState.panX;
      const oy = cState.panY;
      vp.classList.add('is-panning');
      vp.setPointerCapture?.(e.pointerId);

      let rafPan = 0;
      const onPan = (me) => {
        cState.panX = ox + (me.clientX - sx);
        cState.panY = oy + (me.clientY - sy);
        if (!rafPan) {
          rafPan = requestAnimationFrame(() => {
            rafPan = 0;
            applyTransform({ fast: true });
          });
        }
      };
      const onEnd = (ue) => {
        if (rafPan) {
          cancelAnimationFrame(rafPan);
          rafPan = 0;
        }
        vp.releasePointerCapture?.(ue.pointerId);
        vp.classList.remove('is-panning');
        vp.removeEventListener('pointermove', onPan);
        vp.removeEventListener('pointerup', onEnd);
        vp.removeEventListener('pointercancel', onEnd);
        applyTransform({ fast: false });
      };
      vp.addEventListener('pointermove', onPan);
      vp.addEventListener('pointerup', onEnd);
      vp.addEventListener('pointercancel', onEnd);
    });

    vp.addEventListener(
      'wheel',
      (e) => {
        e.preventDefault();
        const rect = vp.getBoundingClientRect();
        const mx = e.clientX - rect.left;
        const my = e.clientY - rect.top;
        const prev = cState.scale;
        const next = Math.max(0.45, Math.min(1.65, prev * (e.deltaY < 0 ? 1.1 : 0.91)));
        cState.panX = mx - ((mx - cState.panX) / prev) * next;
        cState.panY = my - ((my - cState.panY) / prev) * next;
        cState.scale = next;
        applyTransform();
      },
      { passive: false }
    );

    if (minimap) {
      const panFromMinimap = (clientX, clientY) => {
        const proj = minimap._proj;
        if (!proj) return;
        const rect = minimap.getBoundingClientRect();
        const wx = (clientX - rect.left - proj.ox) / proj.s;
        const wy = (clientY - rect.top - proj.oy) / proj.s;
        const vw = vp.clientWidth || 340;
        const vh = vp.clientHeight || 420;
        cState.panX = vw * 0.5 - wx * cState.scale;
        cState.panY = vh * 0.5 - wy * cState.scale;
        applyTransform();
      };
      minimap.addEventListener('pointerdown', (e) => {
        e.stopPropagation();
        panFromMinimap(e.clientX, e.clientY);
        minimap.setPointerCapture?.(e.pointerId);
        const onMove = (me) => panFromMinimap(me.clientX, me.clientY);
        const onUp = (ue) => {
          minimap.releasePointerCapture?.(ue.pointerId);
          minimap.removeEventListener('pointermove', onMove);
          minimap.removeEventListener('pointerup', onUp);
        };
        minimap.addEventListener('pointermove', onMove);
        minimap.addEventListener('pointerup', onUp);
      });
    }

    el.querySelectorAll('[data-lc-zoom]').forEach((zb) => {
      zb.onclick = () => {
        const delta = Number(zb.dataset.lcZoom || 0);
        const vw = vp.clientWidth || 340;
        const vh = vp.clientHeight || 420;
        const prev = cState.scale;
        const next = Math.max(0.45, Math.min(1.65, prev + delta));
        cState.panX = vw * 0.5 - ((vw * 0.5 - cState.panX) / prev) * next;
        cState.panY = vh * 0.5 - ((vh * 0.5 - cState.panY) / prev) * next;
        cState.scale = next;
        applyTransform();
      };
    });
    el.querySelector('[data-lc-fit]')?.addEventListener('click', () => fitCanvas(false));
    el.querySelector('#btnTidyLogicDag')?.addEventListener('click', async () => {
      await fitCanvas(true);
      toast('已按知识拓扑重新对齐排布', '✓');
    });

    // 5. 节点操作：本页支线追问 / 新建关联分支会话 / 并排对照 / 删除摘录节点
    stage.querySelectorAll('[data-cnode-branch]').forEach((btn) => {
      btn.onclick = async (e) => {
        e.stopPropagation();
        const nid = btn.dataset.cnodeBranch;
        const nextFocus = lc.focus_node_id === nid ? '' : nid;
        await this.patchDag(sid, { focus_node_id: nextFocus });
        if (nextFocus) {
          const nd = nodeById.get(nid);
          const slotIdx = sid === this.chat.splitSid ? 1 : 0;
          const inp = document.getElementById(`input-${slotIdx}`);
          if (inp) {
            inp.placeholder = `正顺着“${nd?.title || '当前节点'}”展开本页支线追问（只带它连线上游的前文）…`;
            inp.focus();
          }
          toast(`已锁定支线起点：${nd?.title || ''}`, '⑂');
        } else {
          toast('已恢复全主线上下文', '✓');
        }
      };
    });

    stage.querySelectorAll('[data-cnode-fork-session]').forEach((btn) => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const nid = btn.dataset.cnodeForkSession;
        const nd = nodeById.get(nid);
        this.spawnBranchedSession(sid, {
          nodeId: nid,
          stepTitle: nd?.title || '',
          messageId: nd?.message_id || null,
          quote: nd?.quote || nd?.summary || '',
          openSplit: e.shiftKey,
        });
      };
    });

    stage.querySelectorAll('[data-open-split-sess]').forEach((btn) => {
      btn.onclick = async (e) => {
        e.stopPropagation();
        const targetSid = btn.dataset.openSplitSess;
        if (!targetSid) return;
        if (window.innerWidth > 860) {
          await this.chat.openInSplit(targetSid);
        } else {
          await this.chat.selectSession(targetSid);
        }
      };
    });

    stage.querySelectorAll('[data-del-clip]').forEach((btn) => {
      btn.onclick = async (e) => {
        e.stopPropagation();
        await this.patchDag(sid, { remove_clip: btn.dataset.delClip });
        toast('已移除摘录节点', '✓');
      };
    });
  }

  /* ==================== 多会话关联浮动选择器 ==================== */
  openLinkSessionPopoverOrModal(sid, anchorBtn) {
    const others = (this.chat.sessions || []).filter((s) => s.id !== sid && !s.archived);
    const st = this.chat.slotState(sid);
    const alreadyIds = new Set((st.logicChain?.related_sessions || []).map((r) => r.session_id));

    const opts = others.slice(0, 24).map((os) => ({
      value: os.id,
      sym: alreadyIds.has(os.id) ? '⇄' : '○',
      label: os.title || '未命名会话',
      badge: alreadyIds.has(os.id) ? '已关联' : '',
      sub: alreadyIds.has(os.id) ? '点击跳转至该关联会话' : '点击与当前会话建立双向知识逻辑关联',
    }));

    openPopover(
      anchorBtn,
      opts,
      null,
      async (pickedSid) => {
        if (alreadyIds.has(pickedSid)) {
          await this.chat.selectSession(pickedSid);
          return;
        }
        try {
          st.logicChain = await api.post(`/api/chat/sessions/${sid}/link-session`, {
            target_session_id: pickedSid,
            from_node_id: st.logicChain?.focus_node_id || null,
          });
          this.chat.refreshInspector();
          this._refreshBannerHost(sid);
          toast('已建立双向跨会话逻辑关联', '⇄');
        } catch (e) {
          toast(e?.message || '关联会话失败', '✕');
        }
      },
      {
        headerTitle: '建立多会话知识关联（双向承接上下文）',
        width: 300,
        footerAction: {
          label: '↗ 从当前焦点直接衍生新分支会话',
          onClick: () => {
            const focusId = st.logicChain?.focus_node_id || null;
            this.spawnBranchedSession(sid, { nodeId: focusId });
          },
        },
      }
    );
  }

  /* ==================== 选中对话段落 -> 浮动「⊕ 摘入逻辑链 / ⑂ 本页追问 / ↗ 分支新会话」 ==================== */
  _bindGlobalSelectionClip() {
    if (typeof document === 'undefined' || window.__kwLogicDagSelBound) return;
    window.__kwLogicDagSelBound = true;

    const removePop = () => {
      if (this._selectionPop) {
        this._selectionPop.remove();
        this._selectionPop = null;
      }
    };

    document.addEventListener('pointerdown', (e) => {
      if (this._selectionPop && !this._selectionPop.contains(e.target)) {
        removePop();
      }
    });

    document.addEventListener('mouseup', () => {
      setTimeout(() => {
        if (!this.isEnabled() || !this.getConfig().selection_clip) return;
        const sel = window.getSelection?.();
        const text = (sel?.toString() || '').trim();
        if (text.length < 4 || text.length > 260) {
          removePop();
          return;
        }
        const anchorEl = sel.anchorNode?.nodeType === 1 ? sel.anchorNode : sel.anchorNode?.parentElement;
        const ansEl = anchorEl?.closest?.('.msg-ai-answer');
        const msgRow = ansEl?.closest?.('.msg-row.ai[data-mid]');
        const paneEl = msgRow?.closest?.('.chat-pane[data-pane-sid]');
        if (!ansEl || !msgRow || !paneEl) return;

        const sid = paneEl.dataset.paneSid;
        const mid = msgRow.dataset.mid;
        const range = sel.rangeCount ? sel.getRangeAt(0) : null;
        const rect = range?.getBoundingClientRect();
        if (!rect || (!rect.width && !rect.height)) return;

        removePop();
        const pop = document.createElement('div');
        pop.className = 'ldag-sel-floating';
        pop.innerHTML = `
          <button type="button" data-sel-act="clip">⊕ 摘入逻辑链</button>
          <span class="sep"></span>
          <button type="button" data-sel-act="branch">⑂ 本页追问</button>
          <span class="sep"></span>
          <button type="button" data-sel-act="new_session" title="继承当前逻辑脉络新建关联会话（Shift 点击并排双栏打开）">↗ 分支新会话</button>
        `;
        document.body.appendChild(pop);
        this._selectionPop = pop;

        const pw = pop.offsetWidth || 290;
        const left = Math.max(10, Math.min(window.innerWidth - pw - 10, rect.left + rect.width * 0.5 - pw * 0.5));
        const top = Math.max(10, rect.top - 42);
        pop.style.left = `${Math.round(left)}px`;
        pop.style.top = `${Math.round(top)}px`;

        pop.querySelectorAll('[data-sel-act]').forEach((b) => {
          b.onclick = async (ev) => {
            ev.preventDefault();
            ev.stopPropagation();
            const act = b.dataset.selAct;
            const cleanQuote = text.replace(/\s+/g, ' ').trim();
            const shortTitle = cleanQuote.split(/[，,。：:；;]/)[0].slice(0, 24) || cleanQuote.slice(0, 24);
            removePop();
            sel.removeAllRanges?.();

            if (act === 'new_session') {
              await this.spawnBranchedSession(sid, {
                stepTitle: shortTitle,
                messageId: mid,
                quote: cleanQuote,
                openSplit: ev.shiftKey,
              });
              return;
            }

            const isBranch = act === 'branch';
            this.chat.inspectorOpen = true;
            this.chat.inspectorTab = 'logic';
            await this.patchDag(
              sid,
              {
                add_clip: {
                  title: shortTitle,
                  summary: cleanQuote,
                  quote: cleanQuote,
                  message_id: mid,
                  set_focus: isBranch,
                },
              },
              { silent: true }
            );
            this.chat.render();
            if (isBranch) {
              const slotIdx = sid === this.chat.splitSid ? 1 : 0;
              const inp = document.getElementById(`input-${slotIdx}`);
              if (inp) {
                inp.placeholder = `围绕摘录段落“${shortTitle}”展开本页支线追问…`;
                inp.focus();
              }
              toast('已摘入逻辑链并锁定为下一问支线起点', '⑂');
            } else {
              toast('已将该段落摘为关键逻辑支线节点', '⊕');
            }
          };
        });
      }, 20);
    });
  }

  openManualAddNodeModal(sid) {
    const st = this.chat.slotState(sid);
    const nodes = (st.logicChain?.nodes || []).filter((n) => n.stage !== 'session_branch');
    openModal({
      title: '在知识逻辑链画布上新增节点',
      width: 460,
      bodyHTML: `
        <div style="display:grid;gap:12px">
          <div>
            <div class="tiny" style="margin-bottom:5px">关键命题 / 思考假设标题</div>
            <input class="input" id="ldagNewTitle" placeholder="例如：稀疏图下 Dijkstra 为何优先选邻接表 + 堆">
          </div>
          <div>
            <div class="tiny" style="margin-bottom:5px">核心结论或补充背景（将随连线注入上下文）</div>
            <textarea class="textarea" id="ldagNewSum" rows="3" placeholder="输入你希望补充到逻辑链中的已知条件、定理或待验证假设…"></textarea>
          </div>
          ${
            nodes.length
              ? `<div>
                   <div class="tiny" style="margin-bottom:5px">接入上游父节点</div>
                   <select class="select" id="ldagNewParent">
                     ${nodes
                       .map((n, i) => `<option value="${esc(n.id)}" ${i === nodes.length - 1 ? 'selected' : ''}>${esc(n.title)}</option>`)
                       .join('')}
                   </select>
                 </div>`
              : ''
          }
        </div>
      `,
      footHTML: `<button type="button" class="btn primary" id="btnConfirmLdagNode">添加并连入画布 →</button>`,
      onMount: (mRoot, close) => {
        mRoot.querySelector('#ldagNewTitle')?.focus();
        mRoot.querySelector('#btnConfirmLdagNode').onclick = async () => {
          const title = mRoot.querySelector('#ldagNewTitle').value.trim();
          const summary = mRoot.querySelector('#ldagNewSum').value.trim();
          const parentId = mRoot.querySelector('#ldagNewParent')?.value || null;
          if (!title) {
            toast('请先填写节点标题', '△');
            return;
          }
          await this.patchDag(sid, {
            add_clip: { title, summary: summary || title, quote: summary, parent_id: parentId, set_focus: true },
          });
          close();
          toast('已添加关键逻辑节点并设为追问焦点', '✓');
        };
      },
    });
  }

  buildNoteLogicDagBlock(sid) {
    const s = this.chat.getSession(sid);
    const st = this.chat.slotState(sid);
    const lc = st.logicChain || { nodes: [], edges: [] };
    const topic = String(lc.topic || s?.title || '知识逻辑链').replace(/[「」『』]/g, '').trim();
    const payload = {
      topic,
      session_id: sid,
      session_title: s?.title || topic,
      nodes: (lc.nodes || []).map((n) => ({
        id: n.id,
        stage: n.stage,
        relation: n.relation,
        title: n.title,
        summary: n.summary,
        in_context: n.in_context !== false,
        target_session_id: n.target_session_id || null,
        detail_steps: (n.detail_steps || []).map((ds) => ({
          badge: ds.badge,
          title: ds.title,
          summary: ds.raw_summary || ds.summary || '',
        })),
      })),
      edges: (lc.edges || []).map((e) => ({
        from: e.from,
        to: e.to,
        label: e.label,
        wire_kind: e.wire_kind,
        active: e.active !== false,
      })),
    };
    const outlineMd = (payload.nodes || [])
      .filter((n) => n.stage !== 'session_branch')
      .map((n, idx) => {
        const subLines = (n.detail_steps || [])
          .map((ds) => `  - **${ds.badge} · ${ds.title}**${ds.summary ? `：${ds.summary}` : ''}`)
          .join('\n');
        return `### ${String(idx + 1).padStart(2, '0')}. ${n.title}\n- 核心概要：${n.summary || n.relation}${subLines ? `\n${subLines}` : ''}`;
      })
      .join('\n\n');

    return {
      topic,
      fencedBlock: '```logicdag\n' + JSON.stringify(payload) + '\n```',
      fullMarkdown: `> 源自对话《${s?.title || topic}》的知识逻辑链图谱（点击下方图谱卡片可原地展开内部详细推导步骤，或一键跳回对话继续深挖）。\n\n\`\`\`logicdag\n${JSON.stringify(
        payload
      )}\n\`\`\`\n\n## 结构化逻辑大纲\n\n${outlineMd}\n`,
    };
  }

  async openSaveToNoteModal(sid) {
    const built = this.buildNoteLogicDagBlock(sid);
    let existingNotes = [];
    try {
      existingNotes = (await api.get('/api/notes/list')) || [];
    } catch {}

    openModal({
      title: '将交互式知识逻辑链存入笔记库',
      width: 490,
      bodyHTML: `
        <div style="display:grid;gap:12px">
          <div class="tiny" style="line-height:1.6">
            知识逻辑链将以知络特色交互图谱（<code>\`\`\`logicdag</code>）形式嵌入笔记，在笔记阅读页中同样支持点击卡片展开详细推导链与公式，并可随时一键回到对话追问。
          </div>
          <div class="seg" id="ldagNoteTargetSeg" style="justify-self:start">
            <button type="button" data-nt="new" class="on">新建专属逻辑链笔记</button>
            ${existingNotes.length ? `<button type="button" data-nt="append">嵌入已有笔记</button>` : ''}
          </div>
          <div id="ldagNewNoteFields" style="display:grid;gap:10px">
            <div>
              <div class="tiny" style="margin-bottom:4px">笔记标题</div>
              <input class="input" id="ldagNoteTitle" value="${esc(`逻辑链 · ${built.topic}`)}">
            </div>
            <div>
              <div class="tiny" style="margin-bottom:4px">收纳文件夹</div>
              <input class="input" id="ldagNoteFolder" value="知识逻辑链" placeholder="如：知识逻辑链 或 数据结构">
            </div>
          </div>
          ${
            existingNotes.length
              ? `<div id="ldagAppendNoteFields" style="display:none">
                   <div class="tiny" style="margin-bottom:4px">选择要嵌入逻辑链图谱的笔记</div>
                   <select class="select" id="ldagExistNoteSel">
                     ${existingNotes
                       .slice(0, 60)
                       .map((n) => `<option value="${esc(n.path)}">${esc(n.title || n.path)} (${esc(n.path)})</option>`)
                       .join('')}
                   </select>
                 </div>`
              : ''
          }
        </div>
      `,
      footHTML: `<button type="button" class="btn primary" id="btnConfirmSaveDagNote">存入并打开笔记 →</button>`,
      onMount: (mRoot, close) => {
        let mode = 'new';
        mRoot.querySelector('#ldagNoteTargetSeg')?.addEventListener('click', (e) => {
          const b = e.target.closest('[data-nt]');
          if (!b) return;
          mode = b.dataset.nt;
          mRoot.querySelectorAll('#ldagNoteTargetSeg button').forEach((x) => x.classList.toggle('on', x === b));
          const nf = mRoot.querySelector('#ldagNewNoteFields');
          const af = mRoot.querySelector('#ldagAppendNoteFields');
          if (nf) nf.style.display = mode === 'new' ? 'grid' : 'none';
          if (af) af.style.display = mode === 'append' ? 'block' : 'none';
        });

        mRoot.querySelector('#btnConfirmSaveDagNote').onclick = async () => {
          try {
            let targetPath = '';
            if (mode === 'new') {
              const title = mRoot.querySelector('#ldagNoteTitle')?.value?.trim() || `逻辑链 · ${built.topic}`;
              const folder = mRoot.querySelector('#ldagNoteFolder')?.value?.trim() || '知识逻辑链';
              const created = await api.post('/api/notes/create', {
                title,
                folder,
                body: built.fullMarkdown,
              });
              targetPath = created.path;
            } else {
              const pickPath = mRoot.querySelector('#ldagExistNoteSel')?.value;
              if (!pickPath) return;
              const cur = await api.get(`/api/notes/read?path=${encodeURIComponent(pickPath)}`);
              const nextContent = `${(cur.content || '').trimEnd()}\n\n## 知识逻辑链 · ${built.topic}\n\n${built.fencedBlock}\n`;
              const saved = await api.put('/api/notes/write', { path: pickPath, content: nextContent });
              targetPath = saved.path;
            }
            close();
            toast('已将交互式知识逻辑链存入笔记库', '✓');
            if (targetPath) {
              this.chat.app.openNoteByPath(targetPath);
            }
          } catch (err) {
            toast(err?.message || '存入笔记失败', '✕');
          }
        };
      },
    });
  }

  openPluginSettingsModal(sid) {
    const cfg = this.getConfig();
    const items = [
      ['wires_control_context', '用连线控制带入哪些上文（剪断连线就不再带那一段）'],
      ['semantic_zoom', '缩放时自动切换卡片详略（完整卡片 / 简明结论 / 小标签）'],
      ['show_minimap', '画布左下角显示缩略导航小地图'],
      ['selection_clip', '划选回答里的文字时，弹出摘入逻辑链或开分支的快捷条'],
    ];
    openModal({
      title: '知识逻辑链画布设置',
      width: 500,
      bodyHTML: `
        <div style="display:grid;gap:10px">
          <div class="tiny" style="line-height:1.6">
            画布默认保持清爽，每轮问答只提炼 1 张关键逻辑卡；点卡片能展开本轮详细步骤，也可以随时顺着某一步分出新对话。
          </div>
          ${items
            .map(
              ([k, lbl]) => `<label class="row-between card" style="padding:11px 14px;cursor:pointer">
                <span style="font-size:13px">${esc(lbl)}</span>
                <input type="checkbox" data-ldag-opt="${k}" ${cfg[k] ? 'checked' : ''}>
              </label>`
            )
            .join('')}
        </div>
      `,
      footHTML: `<button type="button" class="btn primary" id="btnSaveLdagOpts">保存配置</button>`,
      onMount: (mRoot, close) => {
        mRoot.querySelector('#btnSaveLdagOpts').onclick = async () => {
          const nextCfg = { ...cfg };
          mRoot.querySelectorAll('[data-ldag-opt]').forEach((cb) => {
            nextCfg[cb.dataset.ldagOpt] = cb.checked;
          });
          await api.put(`/api/harness/plugins/${LOGIC_DAG_PLUGIN_ID}`, { config: nextCfg });
          await this.chat.refreshMeta();
          await this.patchDag(sid, {}, { silent: true }).catch(() => {});
          close();
          this.chat.refreshInspector();
          toast('知识逻辑链配置已生效', '✓');
        };
      },
    });
  }
}
