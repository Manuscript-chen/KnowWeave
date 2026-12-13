/* 工坊子模块：跨设备同步与配对面板（Wi-Fi 局域网配对 / 二维码扫码 / 账号同步 / 云端数据库 / 备份与冲突解决） */
import { api, getApiBase, isNativeMobileShell, isMobileUnconfigured, isLoopbackUrl, discoverLanDevices, listTrustedLanPeers, isLanCircuitOpen } from './api.js?v=84';
import { esc, toast, openModal, enhanceSelects, attachFluidSegSlider } from './ui.js?v=84';
import { renderMarkdown } from './markdown.js?v=84';
import { openQrScannerModal } from './qr_scanner.js?v=84';
import {
 getSyncStatus,
 getSyncedBundle,
 setSyncMode,
 registerOrLoginAccount,
 logoutSyncAccount,
 runAccountSync,
 runCloudDbSync,
 storeSyncedBundle,
 runFullSync,
 connectAndSyncLan,
 encodeDevicePairCode,
 encodeCompactQrPairUri,
 switchToStandaloneMobileMode,
 resolveSyncConflict,
 saveLocalPreRestoreSnapshot,
 getLocalPreRestoreSnapshot,
 restoreLocalPreSnapshot,
 getLocalDeviceIdentity,
 setLocalDeviceName,
 getLanLinkPolicy,
 setLanLinkPolicy,
 getPendingOutboxCount,
 getMobileCloudSyncConfig,
 saveMobileCloudSyncConfig,
 sanitizeNoLanIp,
 sendEncryptedRemoteAction,
 hasPairedRemoteTerminal,
 getRemoteDesktopPreferences,
 patchRemoteDesktopPreferences,
 runRemoteSandboxedCodeCheck,
} from './sync_manager.js?v=84';
import { renderQrSvg } from './qr_svg.js?v=84';

class _StudioSyncPanel {
 async renderSync(box) {
  const status = getSyncStatus();
  const isMobShell = isNativeMobileShell();
  // 关键修正：区分「真实手机客户端」与「电脑窄屏窗口」——电脑窗口变窄时绝不隐藏配对二维码！
  const isMobView = isMobShell;
  const devIdent = getLocalDeviceIdentity();
  const lanPolicy = getLanLinkPolicy();
  const [info, serverDbCfg, bundle, preSnaps, localPreSnap, outboxInfo, prefs, mdnsResp, serverConflictsResp] = await Promise.all([
   isMobShell && isMobileUnconfigured() ? Promise.resolve(null) : api.get('/api/sync/info').catch(() => null),
   isMobShell && isMobileUnconfigured()
    ? Promise.resolve(null)
    : api.get('/api/sync/db-config').catch(() => null),
   getSyncedBundle(),
   isMobShell && isMobileUnconfigured() ? Promise.resolve([]) : api.get('/api/sync/pre-restore-snapshots').catch(() => []),
   getLocalPreRestoreSnapshot().catch(() => null),
   getPendingOutboxCount().catch(() => ({ total: 0, dirtyNotes: 0, deletedNotes: 0, cardReviews: 0 })),
   isMobShell && isMobileUnconfigured() ? Promise.resolve(null) : api.get('/api/system/preferences').catch(() => null),
   isMobShell && isMobileUnconfigured() ? Promise.resolve(null) : api.get('/api/sync/mdns/peers').catch(() => null),
   isMobShell ? Promise.resolve(null) : api.get('/api/sync/conflicts').catch(() => null),
  ]);
  const privPrefs = prefs?.privacy || {};
  const isAirgapped = Boolean(privPrefs.airgapped_offline ?? privPrefs.local_only);
  const allowLanWebdav = Boolean(privPrefs.allow_lan_services || privPrefs.allow_lan_webdav);
  const isMobileDirectCloud = isMobShell && isMobileUnconfigured();
  const dbCfg = isMobileDirectCloud
   ? getMobileCloudSyncConfig()
   : serverDbCfg || { provider: 'webdav', namespace: 'default', table_name: 'knowweave_sync' };

  const activeMode = status.mode || 'lan';
  const liveLanBase = getApiBase() && !isLoopbackUrl(getApiBase()) ? getApiBase() : '';
  const connectedLan = liveLanBase || (status.lanUrl && !isLoopbackUrl(status.lanUrl) ? status.lanUrl : '');
  const friendlyHostName = sanitizeNoLanIp(info?.server_name || 'KnowWeave-Desktop') || 'KnowWeave-Desktop';
  const mdnsInfo = info?.mdns || mdnsResp?.mdns || null;
  const mdnsPeers = Array.isArray(mdnsResp?.peers) ? mdnsResp.peers : [];
  const pcPrimaryUrl =
   (info?.mdns_url && !isLoopbackUrl(info.mdns_url) ? info.mdns_url : '') ||
   (info?.recommended_url && !isLoopbackUrl(info.recommended_url) ? info.recommended_url : '') ||
   (info?.lan_urls || []).find((u) => !isLoopbackUrl(u)) ||
   '';
  const pairPin = info?.pin || '';
  const pairPubKey = info?.pairing_public_key || '';
  const pairHostDid = info?.host_device_id || '';
  const pairKeyFp = info?.pairing_key_fingerprint || '';
  const devicePairCode = pcPrimaryUrl
   ? encodeDevicePairCode(pcPrimaryUrl, pairPin, 15, info?.lan_urls || [], friendlyHostName, {
      publicKey: pairPubKey,
      hostDeviceId: pairHostDid,
     })
   : '';
  // 优先使用服务端下发的标准化紧凑配对 URI（含 mDNS .local 主机名、X25519 公钥与 6 位 PIN，零明文内网 IP）
  const qrPayload =
   info?.pair_uri ||
   (pcPrimaryUrl
    ? encodeCompactQrPairUri(pcPrimaryUrl, pairPin, info?.lan_urls || [], friendlyHostName, {
       publicKey: pairPubKey,
       hostDeviceId: pairHostDid,
      })
    : '');
  const qrSvgHTML = qrPayload
   ? renderQrSvg(qrPayload, { pixelSize: 148, margin: 3 }) || renderQrSvg(devicePairCode, { pixelSize: 148, margin: 3 })
   : '';
  const maskEndpointLabel = (ep) => {
   const s = String(ep || '').trim();
   if (!s) return '当前服务端内置账号库';
   if (/^https?:\/\/\d+\.\d+\.\d+\.\d+/i.test(s) || isLoopbackUrl(s)) return isMobView ? '已配对电脑通道' : '本机局域网配对通道';
   try {
    return new URL(s).hostname;
   } catch {
    return '已绑定同步服务';
   }
  };

  // 构建真实可选择的设备列表（绝不暴露局域网明文 IP，仅展示可读名、端别、最近可见时间、真实连接状态）
  const discoveredList = Array.isArray(this._discoveredLanDevices) ? [...this._discoveredLanDevices] : [];
  if (isMobView && connectedLan && !discoveredList.some((d) => d.url === connectedLan)) {
   discoveredList.unshift({
    id: 'paired-pc',
    name: status.serverName || '上次连过的电脑',
    role: '已配对电脑',
    url: connectedLan,
    lastSeen: status.lastSyncAt || new Date().toISOString(),
    state: status.status === 'error' ? 'failed' : status.status === 'synced' ? 'connected' : 'pending_pair',
    failReason: sanitizeNoLanIp(status.lastError || ''),
   });
  }
  if (isMobView) {
   for (const tp of listTrustedLanPeers()) {
    if (!tp?.url || discoveredList.some((d) => d.url === tp.url)) continue;
    discoveredList.push({
     id: tp.id || `trusted-${discoveredList.length}`,
     name: tp.name || '曾配对电脑',
     role: '信任电脑',
     url: tp.url,
     lastSeen: tp.lastSeen || '',
     state: 'trusted',
     failReason: '',
    });
   }
  }
  const recentClients = Array.isArray(info?.recent_devices) ? info.recent_devices : [];
  this._lastPairedPhoneCount = recentClients.length;
  if (!isMobView) {
   for (const rc of recentClients) {
    const rid = rc.id || rc.device_name || 'phone-peer';
    if (!discoveredList.some((d) => d.id === rid)) {
     discoveredList.push({
      id: rid,
      name: sanitizeNoLanIp(rc.device_name || '知络手机端'),
      role: rc.role || '手机端',
      url: '',
      lastSeen: rc.last_seen || rc.synced_at || '',
      state: rc.state || 'connected',
      isPairedDevice: true,
      aeadPaired: Boolean(rc.aead_paired),
      failReason: '',
     });
    }
   }
  }
  for (const mp of mdnsPeers) {
   const mid = mp.device_id || mp.id;
   if (!mid || discoveredList.some((d) => d.id === mid)) continue;
   discoveredList.push({
    id: mid,
    name: sanitizeNoLanIp(mp.name || mp.device_name || '同 Wi-Fi 知络设备'),
    role: mp.role || 'mDNS 发现',
    url: isMobView ? mp.mdns_url || '' : '',
    lastSeen: mp.last_seen || '',
    state: 'pending_pair',
    isPairedDevice: false,
    aeadPaired: false,
    failReason: '',
   });
  }
  this._renderedPeerList = discoveredList;

  const safeLastErr = sanitizeNoLanIp(status.lastError || '');
  // 真实 5 态连接状态：未发现 / 发现中 / 待配对 / 已连接 / 失败（绝不假成功、不只显示设备数）
  const connPhase = this._lanDiscovering
   ? { text: isMobView ? '正在找电脑…' : '正在找手机设备…', cls: 'accent' }
   : status.status === 'error' && safeLastErr
   ? { text: `${isMobView ? '没连上：' : '连接异常：'}${safeLastErr.slice(0, 26)}`, cls: 'err' }
   : status.status === 'syncing'
   ? { text: isMobView ? '正在连电脑…' : '正在和手机同步…', cls: 'accent' }
   : (isMobView && connectedLan && status.status === 'synced') || (!isMobView && discoveredList.some((d) => d.state === 'connected' || d.state === 'paired'))
   ? {
      text: isMobView
       ? `${lanPolicy === 'live' && liveLanBase ? '实时连电脑中' : '按需同步已配对'}${status.serverName ? ` · ${status.serverName}` : ''}`
       : `已配对 ${discoveredList.length} 台手机设备（支持继续添加）`,
      cls: 'ok',
     }
   : discoveredList.length > 0
   ? { text: isMobView ? `找到 ${discoveredList.length} 台电脑，点一下就能连` : '等待手机确认连接', cls: 'accent' }
   : !isMobView && pcPrimaryUrl
   ? { text: '无线通道已就绪 · 等手机连入', cls: 'accent' }
   : { text: isMobView ? '还没连电脑' : '还没连入手机', cls: '' };
  const stBadge = connPhase;
  const serverConflicts = Array.isArray(serverConflictsResp?.conflicts) ? serverConflictsResp.conflicts : [];
  const mergedConflictsMap = new Map();
  for (const sc of serverConflicts) {
   const key = sc?.conflict_copy || sc?.id || sc?.path;
   if (key) mergedConflictsMap.set(key, sc);
  }
  for (const lc of status.conflicts || []) {
   const key = lc?.conflict_copy || lc?.id || lc?.path;
   if (key && !mergedConflictsMap.has(key)) mergedConflictsMap.set(key, lc);
  }
  const conflicts = [...mergedConflictsMap.values()];
  const remoteTermInfo = info?.remote_terminal || {
   enabled: true,
   aead_paired_count: recentClients.filter((d) => d?.aead_paired).length,
   sandbox_hardened: true,
   plaintext_keys_blocked: true,
   privileged_hard_wall_403: true,
  };
  const mobileRemoteReady = isMobView && hasPairedRemoteTerminal(connectedLan);
  const curCounts = bundle
   ? {
      notes: (bundle.notes || []).filter((n) => !n.is_memory).length,
      memory_files: (bundle.notes || []).filter((n) => n.is_memory).length,
      memories: (bundle.memories || []).length,
      kb_docs: (bundle.kb_docs || []).length,
      goals: (bundle.learn?.goals || []).length,
      plan_blocks: (bundle.learn?.plan?.blocks || []).length,
      questions: (bundle.learn?.questions || []).length,
      chat_sessions: (bundle.chat_sessions || []).length,
     }
   : status.counts || info?.counts || {};
  const syncedProf = bundle?.user_preferences?.profile || bundle?.learn?.profile || null;
  const syncedEduTag = syncedProf
   ? [syncedProf.stage, syncedProf.grade, syncedProf.major].filter(Boolean).join(' · ')
   : '';

  box.innerHTML = `
   <div class="row-between" style="margin-bottom:14px;gap:10px;flex-wrap:wrap">
    <div>
     <h2 style="margin:0">${isMobView ? '跨端按需同步' : '多设备连接与同步'}</h2>
     <div class="tiny" style="margin-top:3px">${
      isMobView
       ? '平时纯本地离线运行零断连；需要传数据时一键按需双向同步（支持局域网瞬连，或 4G/5G 手机直连云端）。'
       : '二维码常驻可扫，支持同时配对多台手机/平板或重装设备随时重扫接入（绝不同步 API 密钥）。'
     }</div>
    </div>
    <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
     ${outboxInfo.total > 0 ? `<span class="chip warn" id="syncOutboxPill">待同步本地改动 ${outboxInfo.total} 项</span>` : ''}
     <span class="chip ${stBadge.cls}" id="syncStatusPill">${esc(stBadge.text)}</span>
    </div>
   </div>

   <div class="seg" id="syncModeSeg" style="margin-bottom:14px;max-width:100%;overflow-x:auto;flex-wrap:nowrap">
    <button type="button" data-smode="lan" class="${activeMode === 'lan' ? 'on' : ''}">${isMobView ? '同 Wi-Fi 连接电脑' : '同 Wi-Fi 连接手机'}</button>
    <button type="button" data-smode="account" class="${activeMode === 'account' ? 'on' : ''}">${isMobView ? '账号同步' : '学习账号同步'}</button>
    <button type="button" data-smode="cloud_db" class="${activeMode === 'cloud_db' ? 'on' : ''}">${isMobView ? '云端数据库' : '外部云数据库'}</button>
    <button type="button" data-smode="snapshot" class="${activeMode === 'snapshot' ? 'on' : ''}">${isMobView ? '备份包' : '导出备份包'}</button>
   </div>

   ${isAirgapped ? `
    <div class="card" id="syncAirgappedBanner" style="margin-bottom:14px;border-color:var(--warn);background:var(--bg-subtle)">
     <div class="row-between" style="gap:8px;flex-wrap:wrap">
      <div>
       <b style="font-size:13.5px;color:var(--warn)">已开启纯断网模式（Airgapped Offline）</b>
       <div class="tiny" style="margin-top:3px">外部云端数据库、远程 WebDAV、联网搜索与远程资料包拉取均已在本地立即拦截，仅可使用本机离线笔记库、本地学习与便携备份包导入导出。</div>
      </div>
      <span class="chip warn">纯断网离线中</span>
     </div>
    </div>
   ` : ''}

   ${safeLastErr ? `
    <div class="card" style="margin-bottom:14px;border-color:var(--err);background:var(--err-soft)">
     <div style="font-size:13px;font-weight:600;color:var(--err)">${isMobView ? '没连上的原因：' : '失败原因：'}${esc(safeLastErr)}</div>
    </div>
   ` : ''}

   ${conflicts.length ? `
    <div class="card" id="syncConflictPanel" style="margin-bottom:14px;border-color:var(--warn)">
     <div class="row-between" style="gap:8px;flex-wrap:wrap;margin-bottom:8px">
      <b style="font-size:13.5px;color:var(--warn)">⚠ ${isMobView ? `有 ${conflicts.length} 篇笔记手机和电脑都改过` : `有 ${conflicts.length} 篇笔记电脑和手机两边都改过`}</b>
      <span class="tiny">${isMobView ? '选一种方式处理就行，两边内容都不会丢' : '选一种保留方式就行，两边的内容都不会丢'}</span>
     </div>
     <div style="display:grid;gap:10px">
      ${conflicts
       .map((c, idx) => {
        const cid = c.id || c.path || String(idx);
        return `
        <div class="card" style="padding:10px 12px;background:var(--bg-subtle);display:grid;gap:8px" data-conflict-row="${esc(cid)}">
         <div class="row-between" style="flex-wrap:wrap;gap:6px">
          <b style="font-size:12.5px">${esc(c.path || '未命名笔记')}</b>
          ${c.conflict_copy ? `<span class="tiny mono">副本：${esc(c.conflict_copy)}</span>` : ''}
         </div>
         <div class="tiny">${esc(c.reason || (isMobView ? '这篇笔记在手机和电脑上都改过，留哪一版？' : '这篇笔记在电脑和手机上都改过，你想留哪一版？'))}</div>
         <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" class="btn sm" data-cf-act="keep_local" data-cf-id="${esc(cid)}">${isMobView ? '保留当前主稿' : '保留当前主稿（清理副本）'}</button>
          <button type="button" class="btn sm" data-cf-act="use_remote" data-cf-id="${esc(cid)}">${isMobView ? '改用备份副本' : '恢复备份副本为主稿'}</button>
          <button type="button" class="btn sm primary" data-cf-act="keep_both" data-cf-id="${esc(cid)}">${isMobView ? '两版都留着' : '两版都留着（另存独立笔记）'}</button>
          <button type="button" class="btn sm ghost" data-cf-act="manual_merge" data-cf-id="${esc(cid)}">手动对比合并…</button>
         </div>
        </div>`;
       })
       .join('')}
     </div>
    </div>
   ` : ''}

   ${
    activeMode === 'lan'
     ? `<div class="grid-2" style="margin-bottom:16px">
       <div class="card" style="display:grid;gap:12px">
        <div class="row-between" style="flex-wrap:wrap;gap:6px">
         <b>${isMobView ? '配对同一 Wi-Fi 或热点下的电脑' : '连接手机与配对手机设备'}</b>
         <span class="chip ${stBadge.cls}">${esc(stBadge.text)}</span>
        </div>

        ${
         isMobView
          ? `<div style="display:grid;gap:8px">
              ${
               connectedLan
                ? `<div style="display:flex;gap:6px;flex-wrap:wrap">
                    <button type="button" class="btn primary" id="btnOneTapOnDemandSync" style="flex:1 1 200px;justify-content:center;min-height:42px;font-weight:600">
                     ↻ 立即与电脑双向传数据${outboxInfo.total > 0 ? `（含 ${outboxInfo.total} 项本地更新）` : ''}${status.hasDeviceToken ? ' · 免验证码' : ''}
                    </button>
                    <button type="button" class="btn ghost sm" id="btnVerifyAeadChannel" style="min-height:42px" title="通过 AES-256-GCM 加密信封验证电脑端远程通道连通性">验证加密通道</button>
                   </div>`
                : ''
              }
              <div style="display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px">
               <button type="button" class="btn ${connectedLan ? '' : 'primary'}" id="btnScanQrPair" style="width:100%;justify-content:center;min-height:40px;font-weight:600">
                <svg class="kw-ico" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7V4.5A1.5 1.5 0 0 1 4.5 3H7M13 3h2.5A1.5 1.5 0 0 1 17 4.5V7M17 13v2.5a1.5 1.5 0 0 1-1.5 1.5H13M7 17H4.5A1.5 1.5 0 0 1 3 15.5V13"/><rect x="6.5" y="6.5" width="7" height="7" rx="1"/></svg>
                <span>扫电脑二维码</span>
               </button>
               <button type="button" class="btn" id="btnAutoDiscoverLan" style="width:100%;justify-content:center;min-height:40px;font-weight:600">
                ◎ 找同 Wi-Fi 电脑
               </button>
              </div>
              <div class="row-between" style="padding:8px 10px;border-radius:10px;background:var(--bg-subtle);border:1px solid var(--line);gap:8px;flex-wrap:wrap">
               <div style="min-width:0;flex:1">
                <div style="font-size:12.5px;font-weight:600">${lanPolicy === 'ondemand' ? '按需瞬时同步模式（默认 · 零断连）' : '实时连电脑模式（借用电脑编译器/本地模型）'}</div>
                <div class="tiny" style="margin-top:2px">${lanPolicy === 'ondemand' ? '平时纯本地运行不连电脑，仅点同步时瞬时连接双向传数据，传完自动断开。' : '保持与电脑实时通道，离开 Wi-Fi 会自动降级本地缓存。'}</div>
               </div>
               <div class="seg" id="lanPolicySeg" style="flex:none">
                <button type="button" data-lan-policy="ondemand" class="${lanPolicy === 'ondemand' ? 'on' : ''}">按需传数据</button>
                <button type="button" data-lan-policy="live" class="${lanPolicy === 'live' ? 'on' : ''}">实时直连</button>
               </div>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
               <input class="input" id="mobDeviceNameInp" value="${esc(devIdent.deviceName)}" placeholder="本机设备名（多台手机便于区分）" style="flex:1 1 150px;height:32px;min-width:0">
               <button type="button" class="btn sm ghost" id="btnSaveMobDevName">保存设备名</button>
               <button type="button" class="btn sm" id="btnQuickClipPair">剪贴板配对</button>
              </div>
              ${
               liveLanBase && isLanCircuitOpen()
                ? `<div class="tiny" style="padding:7px 10px;border-radius:9px;background:var(--bg-subtle);border:1px solid var(--line);color:var(--ink-2)">⚡ 当前处于实时连电脑模式且连接暂时中断，建议切回「按需传数据」彻底告别断连提示。</div>`
                : ''
              }
             </div>`
          : `<button type="button" class="btn primary" id="btnAutoDiscoverLan" style="width:100%;justify-content:center;min-height:40px;font-weight:600">
              ◎ 刷新已配对的手机设备列表
             </button>`
        }
        <div id="lanDiscoverProgress" class="tiny" style="display:none;color:var(--accent)"></div>

        <!-- 可选设备列表：展示可读名称、端别、最近可见时间、真实连接状态，点击具体设备后再配对连接 -->
        <div class="card" style="padding:10px 12px;background:var(--bg-subtle);display:grid;gap:8px" id="syncDeviceListCard">
         <div class="row-between" style="gap:6px">
          <b style="font-size:12.5px">${isMobView ? '找到的电脑' : '连过这台电脑的手机设备'}</b>
          <span class="tiny">${isMobView ? '自动隐藏局域网地址' : '界面自动隐藏内网地址'}</span>
         </div>
         <div id="syncDeviceList" style="display:grid;gap:7px">
          ${
           discoveredList.length
            ? discoveredList
               .map((dev, idx) => {
                const stText =
                 dev.state === 'connected' || dev.state === 'paired'
                  ? (isMobView ? '已配对 · 按需直传' : '已授权 · 免码同步')
                  : dev.state === 'trusted'
                  ? '曾配对 · 可一键同步'
                  : dev.state === 'failed'
                  ? `没连上：${sanitizeNoLanIp(dev.failReason || '请核对 6 位验证码或同 Wi-Fi 设置')}`
                  : isMobView ? '可以连' : '等待连入';
                const stCls = dev.state === 'connected' || dev.state === 'paired' ? 'ok' : dev.state === 'failed' ? 'err' : 'accent';
                const seenStr = dev.lastSeen ? String(dev.lastSeen).slice(11, 19) : '刚刚';
                return `
                 <div class="row-between" style="padding:8px 10px;border-radius:10px;border:1px solid var(--line);background:var(--bg-elev);gap:8px;flex-wrap:wrap;min-width:0;max-width:100%;box-sizing:border-box" data-dev-idx="${idx}">
                  <div style="min-width:0;flex:1 1 180px;max-width:100%">
                   <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;max-width:100%">
                    <b style="font-size:13px;word-break:break-word">${esc(sanitizeNoLanIp(dev.name || '知络设备'))}</b>
                    <span class="chip">${esc(dev.role || (isMobView ? '电脑' : '手机设备'))}</span>
                    <span class="chip ${stCls}" style="white-space:normal;max-width:100%">${esc(stText)}</span>
                    ${dev.aeadPaired ? `<span class="chip ok mono">AES-256-GCM</span>` : ''}
                   </div>
                   <div class="tiny mono" style="margin-top:3px;word-break:break-word">标识 #${esc(String(dev.id || idx).slice(-6))} · 最近同步 ${esc(seenStr)}${dev.latencyMs != null ? ` · ${dev.latencyMs}ms` : ''}</div>
                  </div>
                  ${
                   dev.url
                    ? `<button type="button" class="btn sm ${dev.state === 'connected' ? '' : 'primary'}" data-connect-dev-idx="${idx}">${dev.state === 'connected' ? '↻ 立即双向同步' : dev.state === 'trusted' ? '↻ 一键同步 →' : dev.state === 'failed' ? '再试一次' : '连这台电脑 →'}</button>`
                    : dev.isPairedDevice
                    ? `<div style="display:flex;gap:6px;align-items:center">
                        <span class="tiny">手机端按需一键同步</span>
                        <button type="button" class="btn sm ghost danger" data-revoke-dev-id="${esc(dev.id || '')}" title="撤销此设备的免验证码同步授权（不影响其他手机）">撤销授权</button>
                       </div>`
                    : `<span class="tiny">同 Wi-Fi mDNS 已发现</span>`
                  }
                 </div>`;
               })
               .join('')
            : `<div class="tiny" style="padding:6px 2px;line-height:1.6">${
               isMobView
                ? '现在还没连上电脑。让手机和电脑连同一个 Wi-Fi 或手机热点，点上面的按钮搜一下再点选你的电脑，或者直接把电脑上的配对码贴在下面。'
                : '现在还没有手机连进来。让你的手机和这台电脑连在同一个 Wi-Fi（或手机热点），打开手机知络的 连接电脑与同步 页搜一下这台电脑，或者直接扫下面的二维码、粘贴配对码就能连上。'
              }</div>`
          }
         </div>
        </div>

        ${
         isMobView
          ? `<div>
              <div class="tiny" style="margin-bottom:5px">或者直接粘贴电脑上的 15 分钟配对码（电脑开了验证码就顺手填一下 6 位数字）</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
               <input class="input mono" id="lanIpInp" value="" placeholder="${connectedLan ? '已经连过电脑，贴新配对码可换一台' : '粘贴电脑上的 KWPAIR 配对码'}" style="flex:1 1 170px;min-width:0">
               <input class="input mono" id="lanPinInp" maxlength="6" inputmode="numeric" placeholder="6位码(选填)" style="width:110px;flex:0 0 auto">
               <button type="button" class="btn primary" id="btnConnectLanManual">连上并同步 →</button>
               <button type="button" class="btn ghost sm" id="btnPastePairUrl">直接粘贴</button>
              </div>
             </div>`
          : ''
        }

        ${
         !isMobView && (qrSvgHTML || devicePairCode)
          ? `<div class="card" id="pcPermanentQrCard" style="padding:12px;background:var(--bg-subtle);display:flex;gap:14px;align-items:center;flex-wrap:wrap">
              <div id="pcPairQrSvgWrap" style="flex:none">${qrSvgHTML || `<div class="tiny mono" style="padding:12px;border:1px dashed var(--line);border-radius:10px">二维码渲染兜底：请复制右侧配对码</div>`}</div>
              <div style="flex:1;min-width:170px;display:grid;gap:6px">
               <div class="row-between" style="flex-wrap:wrap;gap:6px">
                <span class="tiny" style="font-weight:600;color:var(--ink)" id="syncFriendlyHostName">本机名称：${esc(friendlyHostName)} · 默认配对就绪</span>
                ${pairPin ? `<span class="chip accent mono" id="syncPairPinChip">新设备验证码 ${esc(pairPin)}</span>` : ''}
               </div>
               <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
                <span class="chip ok" id="syncMdnsBadge">同 Wi-Fi mDNS 自动发现（${esc(mdnsInfo?.status === 'advertising' ? '广播中' : '就绪')}）</span>
                <span class="chip mono" id="syncAeadBadge">${esc(info?.aead_cipher || 'AES-256-GCM')} · ${esc(info?.relay_protocol_version || 'relay_protocol_v1')}</span>
                ${pairKeyFp ? `<span class="tiny mono" id="syncKeyFingerprint">指纹 ${esc(pairKeyFp)}</span>` : ''}
               </div>
               <div style="font-size:13px;color:var(--ink-2);line-height:1.55">开箱即处于安全配对态，无需数据线。首次扫码即完成 <b>X25519 密钥协商</b> 并签发持久设备令牌，后续同步与远控全部经 <b>AES-256-GCM</b> 防重放加密信封封装，界面与日志零明文内网地址暴露。</div>
               <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:2px;align-items:center">
                <button type="button" class="btn sm primary" id="btnCopyPairCode" data-pair-code="${esc(devicePairCode || qrPayload)}">复制配对码发给手机</button>
                <button type="button" class="btn sm ghost" id="btnRotatePairPin">↻ 刷新验证码</button>
                <label class="switch" style="font-size:12px;margin-left:4px" title="开启后首次配对的新手机需核对 6 位验证码（已授权手机持持久令牌不受影响）">
                 <input type="checkbox" id="chkRequirePin" ${info?.pin_required ? 'checked' : ''}>
                 <span class="track"></span>
                 <span>新设备要求验证码</span>
                </label>
               </div>
              </div>
             </div>`
          : ''
        }

        <div class="card" id="syncRemoteTerminalCard" style="padding:10px 12px;background:var(--bg-subtle);display:grid;gap:8px">
         <div class="row-between" style="flex-wrap:wrap;gap:6px">
          <b style="font-size:12.5px">配对远程终端（Paired Remote Terminal）</b>
          <span class="chip ${(!isMobView && remoteTermInfo.aead_paired_count > 0) || mobileRemoteReady ? 'ok' : 'accent'}" id="syncRemoteTerminalStatus">
           ${
            isMobView
             ? mobileRemoteReady
               ? 'AEAD 远控已就绪'
               : '待扫码配对激活'
             : remoteTermInfo.aead_paired_count > 0
             ? `已接入 ${remoteTermInfo.aead_paired_count} 台加密终端`
             : '配对就绪 · 零未授权访问'
           }
          </span>
         </div>
         <div style="display:flex;gap:6px;flex-wrap:wrap">
          <span class="chip ok">白名单调参（外观/时长/切日）</span>
          <span class="chip ok">防爆代码沙箱代跑</span>
          <span class="chip mono">403 禁明文密钥/抹库/覆库/MCP/越界文件</span>
         </div>
         <div class="tiny" style="line-height:1.55">
          ${
           isMobView
            ? '仅通过 AES-256-GCM 加密信封执行白名单偏好调节与隔离防爆沙箱教学代码检验，绝不接触电脑明文 API 密钥、整库覆盖或宿主机命令。'
            : '离线双端做题、闪卡与行为事件自动无损取并集，手标掌握度按最新操作时间戳收敛，笔记并发修改自动留存同目录 .conflict 副本（零检索索引污染）；配对终端仅限白名单调参与防爆沙箱代跑，越权操作 100% 返回 403。'
          }
         </div>
         ${
          mobileRemoteReady
           ? `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
               <button type="button" class="btn sm" id="btnRemoteReadPrefs">读取电脑白名单设置</button>
               <button type="button" class="btn sm" id="btnRemoteToggleTheme">切换电脑深浅主题</button>
               <button type="button" class="btn sm primary" id="btnRemoteSandboxTest">▷ 远程沙箱试跑 Python</button>
              </div>
              <div class="tiny mono" id="remoteTerminalOut" style="display:none;padding:6px 8px;border-radius:8px;background:var(--bg-elev);border:1px solid var(--line);white-space:pre-wrap"></div>`
           : ''
         }
        </div>

        <div class="tiny" style="line-height:1.65;padding:10px 12px;border-radius:10px;background:var(--bg-subtle)">
         ${
          isMobView
           ? `<b>手机使用小贴士：</b><br>
         1. <b>不连电脑也能直接聊天</b>：去 <button type="button" class="btn sm ghost" id="btnSyncGoDirectModels" style="height:22px;padding:0 7px;display:inline-flex">手机模型设置 →</button> 填好密钥或连本机离线模型，随时都能问；<br>
         2. 想把电脑里的笔记、PDF 资料同步到手机，或者借电脑跑多语言代码时，连同一个 Wi-Fi 点上面找电脑就行；<br>
         3. 如果手机或电脑开了代理工具，记得先关掉或放行局域网。`
           : `<b>这台电脑怎么连手机同步：</b><br>
         1. 让手机和这台电脑连在同一个 Wi-Fi（或电脑连手机热点），在手机知络里搜一下这台电脑，或者扫上方二维码就能连上；<br>
         2. 连上以后，这台电脑上的笔记、PDF 资料库、记忆和题库都能双向同步到手机，手机也能借这台电脑的编译器跑多语言代码（两边各自的模型密钥只存在本机，绝不同步外发）；<br>
         3. 要是手机搜不到这台电脑，看看电脑防火墙或代理软件有没有拦住局域网，或者直接复制上方配对码发到手机粘贴。`
         }
        </div>
       </div>

       <div class="card" style="display:grid;gap:12px;align-content:start">
        <div class="row-between" style="flex-wrap:wrap;gap:6px">
         <b>${isMobView ? '同步到手机里的资料（点卡片直接看）' : '这台电脑可同步给手机的内容（点卡片直接看）'}</b>
         ${status.lastSyncAt ? `<span class="tiny mono">同步于 ${esc(status.lastSyncAt.slice(11, 19))}</span>` : ''}
        </div>
        <div class="grid-2" style="gap:10px">
         <button type="button" class="card" data-jump-synced="notes" style="padding:12px 14px;background:var(--bg-subtle);text-align:left;cursor:pointer">
          <div class="tiny">笔记文档</div>
          <b style="font-size:18px;color:var(--accent)">${curCounts.notes ?? 0} 篇</b>
          <div class="tiny" style="margin-top:2px">打开笔记库 →</div>
         </button>
         <button type="button" class="card" data-jump-synced="memories" style="padding:12px 14px;background:var(--bg-subtle);text-align:left;cursor:pointer">
          <div class="tiny">学习记忆</div>
          <b style="font-size:18px">${(curCounts.memory_files ?? 0) + (curCounts.memories ?? curCounts.memory_items ?? 0)} 条</b>
          <div class="tiny" style="margin-top:2px">筛选记忆 →</div>
         </button>
         <button type="button" class="card" data-jump-synced="kb" style="padding:12px 14px;background:var(--bg-subtle);text-align:left;cursor:pointer">
          <div class="tiny">知识库资料</div>
          <b style="font-size:18px">${curCounts.kb_docs ?? 0} 份</b>
          <div class="tiny" style="margin-top:2px">浏览资料 →</div>
         </button>
         <button type="button" class="card" data-jump-synced="learn" style="padding:12px 14px;background:var(--bg-subtle);text-align:left;cursor:pointer">
          <div class="tiny">计划、目标与题库</div>
          <b style="font-size:18px">${(curCounts.plan_blocks ?? 0) + (curCounts.goals ?? 0) + (curCounts.questions ?? curCounts.question_sets ?? 0)} 项</b>
          <div class="tiny" style="margin-top:2px">打开学习计划与题库 →</div>
         </button>
         <button type="button" class="card" data-jump-synced="chats" style="padding:12px 14px;background:var(--bg-subtle);text-align:left;cursor:pointer">
          <div class="tiny">对话记录</div>
          <b style="font-size:18px">${curCounts.chat_sessions ?? 0} 段</b>
          <div class="tiny" style="margin-top:2px">前往对话继续追问 →</div>
         </button>
         <button type="button" class="card" data-jump-synced="prefs" style="padding:12px 14px;background:var(--bg-subtle);text-align:left;cursor:pointer">
          <div class="tiny">学段与专业设置</div>
          <b style="font-size:14px;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(syncedEduTag || '未设置')}</b>
          <div class="tiny" style="margin-top:2px">${syncedProf?.daily_minutes ? `每日 ${syncedProf.daily_minutes} 分钟` : '点击查看/修改 →'}</div>
         </button>
        </div>
        <div class="tiny" style="line-height:1.6">${
         isMobView
          ? '同步好以后，电脑上的对话记录、学习计划、学段与专业设置、笔记、参考资料、记忆和题库都会完整存进手机里，没网也能随时看；手机上的改动下次点同步自动双向合回电脑。'
          : '同步完成后，电脑上的对话记录、学习计划、学段与专业设置、笔记、参考资料、记忆和题库都会完整同步到手机离线库，手机端的聊天、打卡、专业调整和笔记编辑下次同步时自动双向合回电脑。'
        }</div>
       </div>
      </div>`
     : activeMode === 'account'
     ? `<div class="grid-2" style="margin-bottom:16px">
       <div class="card">
        <div class="row-between" style="margin-bottom:12px;flex-wrap:wrap;gap:6px">
         <b>${status.username ? `当前已登录学习账号：${esc(status.username)}` : '登录或注册学习同步账号'}</b>
         ${status.username ? `<button type="button" class="btn sm ghost danger" id="btnAccLogout">退出账号</button>` : `<span class="tiny">PBKDF2 加密存储</span>`}
        </div>
        ${
         status.username
          ? `<div style="display:grid;gap:12px">
            <div class="card" style="padding:12px 14px;background:var(--bg-subtle)">
             <div class="row-between">
              <span class="tiny">绑定账号数据库版本</span>
              <b class="mono">Revision #${esc(String(status.revision || 1))}</b>
             </div>
             <div class="row-between" style="margin-top:6px">
              <span class="tiny">最近同步时间</span>
              <span class="tiny mono">${esc(status.lastSyncAt ? status.lastSyncAt.slice(0, 19).replace('T', ' ') : '刚刚登录')}</span>
             </div>
             <div class="row-between" style="margin-top:6px">
              <span class="tiny">账号同步服务端</span>
              <span class="tiny mono" style="word-break:break-all">${esc(maskEndpointLabel(status.accountEndpoint))}</span>
             </div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
             <button type="button" class="btn primary" id="btnAccSyncNow">↻ 立即双向同步账号数据</button>
            </div>
           </div>`
          : `<div style="display:grid;gap:10px">
            <div>
             <div class="tiny" style="margin-bottom:4px">${isMobView ? '账号同步服务地址（已配对电脑可留空，也可填设备配对码或云端域名）' : '账号同步服务地址（用这台电脑本机服务就留空，也能填远程服务器域名）'}</div>
             <input class="input mono" id="accEndpointInp" value="" placeholder="${isMobView ? '粘贴电脑配对码或填 https://你的同步域名' : '用这台电脑本机服务留空即可，或填远程域名'}">
            </div>
            <div class="grid-2" style="gap:10px">
             <div>
              <div class="tiny" style="margin-bottom:4px">学习账号（用户名或邮箱）</div>
              <input class="input" id="accUserInp" placeholder="例如：lin_study">
             </div>
             <div>
              <div class="tiny" style="margin-bottom:4px">登录密码（至少 6 位）</div>
              <input class="input" type="password" id="accPwdInp" placeholder="输入账号密码">
             </div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:2px">
             <button type="button" class="btn primary" id="btnAccLogin">登录并同步 →</button>
             <button type="button" class="btn" id="btnAccRegister">注册新账号并上传当前学习库</button>
            </div>
           </div>`
        }
       </div>

       <div class="card">
        <b style="display:block;margin-bottom:12px">当前学习库概览</b>
        <div class="grid-2" style="gap:10px">
         <div class="card" style="padding:12px 14px;background:var(--bg-subtle)"><div class="tiny">笔记文档</div><b style="font-size:18px">${curCounts.notes ?? 0} 篇</b></div>
         <div class="card" style="padding:12px 14px;background:var(--bg-subtle)"><div class="tiny">学习记忆</div><b style="font-size:18px">${(curCounts.memory_files ?? 0) + (curCounts.memories ?? curCounts.memory_items ?? 0)} 条</b></div>
         <div class="card" style="padding:12px 14px;background:var(--bg-subtle)"><div class="tiny">知识库资料</div><b style="font-size:18px">${curCounts.kb_docs ?? 0} 份</b></div>
         <div class="card" style="padding:12px 14px;background:var(--bg-subtle)"><div class="tiny">目标与题库</div><b style="font-size:18px">${(curCounts.goals ?? 0) + (curCounts.questions ?? curCounts.question_sets ?? 0)} 项</b></div>
        </div>
        <div class="tiny" style="margin-top:12px">不同设备登录同一账号后点击双向同步即可合并，离线冲突自动生成备份副本。</div>
       </div>
      </div>`
     : activeMode === 'cloud_db'
     ? `<div class="grid-2" style="margin-bottom:16px">
       <div class="card">
        <div class="row-between" style="margin-bottom:12px;gap:6px;flex-wrap:wrap">
         <b>${isMobileDirectCloud ? '手机 4G/5G 直连云端按需同步' : '外部云存储 / 云数据库直连配置'}</b>
         <span class="chip ok">${isMobileDirectCloud ? '脱离局域网 · 无需电脑在线' : '跨公网双向同步'}</span>
        </div>
        <div style="display:grid;gap:10px">
         <div class="grid-2" style="gap:10px">
          <div>
           <div class="tiny" style="margin-bottom:4px">云同步类型</div>
           <select class="input" id="cdbProvider">
            <option value="webdav" ${dbCfg.provider === 'webdav' ? 'selected' : ''}>WebDAV（坚果云 / Nextcloud / NAS，推荐）</option>
            <option value="supabase" ${dbCfg.provider === 'supabase' ? 'selected' : ''}>Supabase (PostgreSQL REST)</option>
            <option value="turso" ${dbCfg.provider === 'turso' ? 'selected' : ''}>Turso / LibSQL 云端 SQLite</option>
            <option value="rest_kv" ${dbCfg.provider === 'rest_kv' ? 'selected' : ''}>自定义 REST JSON 接口</option>
           </select>
          </div>
          <div>
           <div class="tiny" style="margin-bottom:4px">同步空间名（电脑与手机填相同值）</div>
           <input class="input mono" id="cdbNamespace" value="${esc(dbCfg.namespace || 'default')}" placeholder="例如：my_study_space">
          </div>
         </div>
         <div>
          <div class="tiny" style="margin-bottom:4px">云端连接地址（Endpoint URL）</div>
          <input class="input mono" id="cdbUrl" value="${esc(dbCfg.endpoint_url || '')}" placeholder="例如 https://dav.jianguoyun.com/dav/knowweave 或 https://xxxx.supabase.co">
         </div>
         <div class="grid-2" style="gap:10px">
          <div>
           <div class="tiny" style="margin-bottom:4px">WebDAV 账号 / 数据表名</div>
           <input class="input mono" id="cdbTableOrUser" value="${esc(dbCfg.provider === 'webdav' ? (dbCfg.username || '') : (dbCfg.table_name || 'knowweave_sync'))}" placeholder="WebDAV 填邮箱账号，数据库填表名">
          </div>
          <div>
           <div class="tiny" style="margin-bottom:4px">应用密码 / Token（本机加密存储）</div>
           <input class="input mono" type="password" id="cdbSecret" placeholder="${dbCfg.has_secret ? '已加密保存（不改请留空）' : '填入应用密码 / API Token'}">
          </div>
         </div>
         <label class="switch" style="padding:8px 10px;border-radius:10px;background:var(--bg-subtle);border:1px solid var(--line);display:flex;align-items:flex-start;gap:10px;cursor:pointer">
          <input type="checkbox" id="chkAllowLanWebdav" ${allowLanWebdav ? 'checked' : ''} ${isMobileDirectCloud ? 'disabled' : ''}>
          <span class="track" style="flex:none;margin-top:2px"></span>
          <span style="min-width:0">
           <span style="display:block;font-size:12.5px;font-weight:600">允许连接局域网服务（如家庭 NAS WebDAV）</span>
           <span class="tiny" style="display:block;margin-top:2px">默认严格拦截内网地址；仅勾选后放行受控私网服务，仍永久拦截云元数据链路地址与非 HTTP 协议。</span>
          </span>
         </label>
          <div style="padding:8px 10px;border-radius:10px;background:var(--bg-subtle);border:1px solid var(--line);display:grid;gap:8px">
           <label class="switch" style="display:flex;align-items:flex-start;gap:10px;cursor:pointer">
            <input type="checkbox" id="chkCloudEncryptEnvelope" ${dbCfg.encrypt_envelope ? 'checked' : ''}>
            <span class="track" style="flex:none;margin-top:2px"></span>
            <span style="min-width:0">
             <span style="display:block;font-size:12.5px;font-weight:600">启用云端 AEAD 端到端加密信封（AES-256-GCM · relay_protocol_v1）</span>
             <span class="tiny" style="display:block;margin-top:2px">推送至 WebDAV / 私有云盘前先经本地端到端密封，第三方存储仅见密文，篡改任一字节立即拒绝导入。</span>
            </span>
           </label>
           <input class="input mono" type="password" id="cdbE2ePassphrase" placeholder="${dbCfg.has_e2e_passphrase ? '端到端加密口令已安全保存（不改请留空）' : '设置至少 6 位端到端加密口令（开启加密信封时必填）'}">
          </div>
         <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:4px">
          <button type="button" class="btn" id="btnSaveCdbCfg">保存云端配置</button>
          <button type="button" class="btn primary" id="btnRunCdbBoth" ${isAirgapped ? 'disabled title="纯断网模式下已禁用外部同步"' : ''}>↻ 立即双向同步${outboxInfo.total > 0 ? ` (${outboxInfo.total})` : ''}</button>
          <button type="button" class="btn ghost sm" id="btnRunCdbPush" ${isAirgapped ? 'disabled' : ''}>仅推送上云</button>
          <button type="button" class="btn ghost sm" id="btnRunCdbPull" ${isAirgapped ? 'disabled' : ''}>仅从云拉取</button>
         </div>
        </div>
       </div>

       <div class="card">
        <b style="display:block;margin-bottom:10px">跨公网按需双向同步说明</b>
        <div style="display:grid;gap:8px;font-size:13px;color:var(--ink-2);line-height:1.6">
         <div><b>不受局域网限制</b>：电脑和手机分别填入同一个云端地址与空间名，平时各自离线运行，需要时点一次「立即双向同步」即可在 4G/5G 下双向合并笔记、删除记录、闪卡复习、学习规则与对话。</div>
         <div><b>WebDAV（最省心）</b>：支持坚果云、Nextcloud、群晖 NAS，免建表直接读写 <code class="mono">&lt;空间名&gt;.kwdb.json</code>。</div>
         <div><b>Turso / Supabase</b>：支持免费云数据库，凭证仅保存在各设备本地加密存储。</div>
        </div>
        <div class="divider"></div>
        <div class="tiny mono">上次同步：${esc((dbCfg.last_db_sync_at || status.lastSyncAt) ? String(dbCfg.last_db_sync_at || status.lastSyncAt).slice(0, 19).replace('T', ' ') : '尚未执行')}</div>
       </div>
      </div>`
     : `<div class="card" style="margin-bottom:16px;display:grid;gap:12px">
       <div class="row-between" style="flex-wrap:wrap;gap:10px">
        <div>
         <b>便携学习备份包（.kwdb.json）</b>
         <div class="tiny" style="margin-top:4px">导入恢复前系统会自动存一份导入前备份，误导入可以随时恢复；里面不含任何 API 密钥或密码。</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
         <button type="button" class="btn primary" id="btnExportKwdb">导出完整备份包</button>
         <input type="file" id="kwdbFileInp" accept=".json,.kwdb.json" style="display:none">
         <button type="button" class="btn" id="btnImportKwdb">导入并合并备份包</button>
        </div>
       </div>
       ${
        (preSnaps && preSnaps.length) || localPreSnap
         ? `<div style="border-top:1px solid var(--line);padding-top:10px;display:grid;gap:6px">
             <div class="tiny" style="font-weight:600">导入前自动备份（误导入可随时恢复）</div>
             ${(preSnaps || [])
              .map(
               (sp) => `<div class="row-between" style="padding:7px 10px;border-radius:10px;background:var(--bg-subtle);gap:8px;flex-wrap:wrap">
                 <span class="tiny mono">导入前备份 · ${esc(String(sp.created || '').slice(0, 19).replace('T', ' '))}（笔记 ${sp.counts?.notes ?? 0} 篇）</span>
                 <button type="button" class="btn sm" data-restore-pre-snap="${esc(sp.id)}">↶ 恢复到这版</button>
                </div>`
              )
              .join('')}
             ${
              localPreSnap
               ? `<div class="row-between" style="padding:7px 10px;border-radius:10px;background:var(--bg-subtle);gap:8px;flex-wrap:wrap">
                   <span class="tiny mono">${isMobView ? '手机导入前备份' : '本机导入前备份'} · ${esc(String(localPreSnap.created || '').slice(0, 19).replace('T', ' '))}</span>
                   <button type="button" class="btn sm" id="btnRestoreLocalPreSnap">↶ 恢复到这版</button>
                  </div>`
               : ''
             }
            </div>`
         : ''
       }
      </div>`
   }

   <div class="card" id="syncedBrowserCard">
    <div style="display:grid;gap:10px;margin-bottom:12px">
     <div class="row-between" style="flex-wrap:wrap;gap:8px">
      <b>${
       isMobView
        ? `手机里的同步内容（${bundle ? '已存在手机里，没网也能看' : '连电脑同步后就能在这里翻看'}）`
        : `这台电脑的同步内容预览（${bundle ? '已载入本机快照 · 手机同步后就能离线翻看' : '点右侧载入后即可预览本机待同步内容'}）`
      }</b>
      <button type="button" class="btn sm" id="btnRefreshLocalCache">↻ ${isMobView ? '跟电脑同步一下' : '载入本机最新数据'}</button>
     </div>
     <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;width:100%">
      <input class="input" id="syncFileSearch" style="flex:1 1 150px;min-width:0;max-width:100%;height:32px;padding:0 10px" placeholder="搜索笔记、资料、记忆或题目…">
     </div>
     <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center">
      <button type="button" class="btn sm primary sync-cat-btn" data-cat="all">全部</button>
      <button type="button" class="btn sm ghost sync-cat-btn" data-cat="notes">笔记库 (${curCounts.notes ?? 0})</button>
      <button type="button" class="btn sm ghost sync-cat-btn" data-cat="memories">记忆 (${(curCounts.memory_files ?? 0) + (curCounts.memories ?? curCounts.memory_items ?? 0)})</button>
      <button type="button" class="btn sm ghost sync-cat-btn" data-cat="kb">资料库 (${curCounts.kb_docs ?? 0})</button>
      <button type="button" class="btn sm ghost sync-cat-btn" data-cat="chats">对话 (${curCounts.chat_sessions ?? 0})</button>
      <button type="button" class="btn sm ghost sync-cat-btn" data-cat="learn">计划与题库 (${(curCounts.plan_blocks ?? 0) + (curCounts.goals ?? 0) + (curCounts.questions ?? curCounts.question_sets ?? 0)})</button>
     </div>
    </div>
    <div id="syncFilesList" style="display:grid;gap:8px;max-height:440px;overflow:auto"></div>
   </div>
  `;

  enhanceSelects(box);
  attachFluidSegSlider(box.querySelector('#syncModeSeg'));
  attachFluidSegSlider(box.querySelector('#lanPolicySeg'));

  box.querySelector('#syncModeSeg')?.addEventListener('click', (e) => {
   const b = e.target.closest('[data-smode]');
   if (!b) return;
   setSyncMode(b.dataset.smode);
   this.renderSync(box);
  });

  // 手机端：扫描电脑端配对二维码（支持实时相机扫码 + 相册/拍照识别）
  box.querySelector('#btnScanQrPair')?.addEventListener('click', () => {
   openQrScannerModal({
    onScanned: async (code) => {
     this._lastScannedPairCode = code;
     const ipInp = box.querySelector('#lanIpInp');
     if (ipInp) ipInp.value = code;
     const pinVal = box.querySelector('#lanPinInp')?.value?.trim() || '';
     toast('已识别配对二维码，正在连接电脑并同步…', '◎', 2600);
     try {
      const res = await connectAndSyncLan(code, { pin: pinVal });
      const c = res.counts || {};
      toast(`扫码同步成功！对话 ${c.chat_sessions ?? 0} 段 · 笔记 ${c.notes ?? 0} 篇 · 计划 ${c.plan_blocks ?? 0} 项 · 资料 ${c.kb_docs ?? 0} 份`, '✓', 4200);
      await this.renderSync(box);
     } catch (e) {
      toast(e.message || '扫码没连上，看看是不是同一个 Wi-Fi，或核对一下 6 位验证码', '✕', 4600);
      await this.renderSync(box);
      const retryInp = box.querySelector('#lanIpInp');
      if (retryInp && !retryInp.value) retryInp.value = code;
     }
    },
    onFallbackManual: () => {
     const inp = box.querySelector('#lanIpInp');
     inp?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
     inp?.focus();
    },
   });
  });

  // 同 Wi-Fi 设备发现（展示真实设备列表与状态，支持多设备自选连接；失败清晰给出原因）
  const progEl = box.querySelector('#lanDiscoverProgress');
  box.querySelector('#btnAutoDiscoverLan')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   if (!isMobView) {
    btn.disabled = true;
    await this.renderSync(box);
    toast('已刷新无线通道与手机设备列表', '✓');
    return;
   }
   btn.disabled = true;
   this._lanDiscovering = true;
   if (progEl) {
    progEl.style.display = 'block';
    progEl.textContent = '正在同一 Wi-Fi 下找电脑…';
   }
   try {
    const devs = await discoverLanDevices({
     onProgress: (msg) => {
      if (progEl) progEl.textContent = msg;
     },
    });
    this._lanDiscovering = false;
    this._discoveredLanDevices = devs;
    if (!devs.length) {
     toast('没找到电脑：看看手机和电脑是不是连着同一个 Wi-Fi 或热点、电脑上的知络有没有打开，顺便关掉会拦局域网的代理', '△', 5000);
     await this.renderSync(box);
     return;
    }
    if (devs.length === 1) {
     // 仅发现 1 台时尝试直接配对连接；若需 PIN 或超时则诚实报告失败原因并留在设备列表中供填 PIN 重试
     const pinVal = box.querySelector('#lanPinInp')?.value?.trim() || '';
     try {
      const res = await connectAndSyncLan(devs[0].url, { pin: pinVal });
      devs[0].state = 'connected';
      devs[0].failReason = '';
      const c = res.counts || {};
      toast(`连上电脑 ${devs[0].name} 了，已同步对话 ${c.chat_sessions ?? 0} 段、笔记 ${c.notes ?? 0} 篇、计划 ${c.plan_blocks ?? 0} 项`, '✓', 4200);
     } catch (connErr) {
      devs[0].state = 'failed';
      devs[0].failReason = connErr?.message || '没通过验证，看看 6 位数字码或网络权限';
      toast(`找到电脑 ${devs[0].name} 了，但还没连上：${devs[0].failReason}`, '△', 5000);
     }
    } else {
     toast(`找到了 ${devs.length} 台电脑，点列表里你要连的那台就行`, '◎', 4000);
    }
    await this.renderSync(box);
   } catch (e) {
    this._lanDiscovering = false;
    toast(`找电脑没成功：${e?.message || '网络超时或没给局域网权限'}`, '✕', 4500);
    btn.disabled = false;
    await this.renderSync(box);
   }
  });

  box.querySelectorAll('[data-connect-dev-idx]').forEach((devBtn) => {
   devBtn.addEventListener('click', async () => {
    const idx = Number(devBtn.dataset.connectDevIdx);
    const targetPeer = (this._renderedPeerList || [])[idx];
    const url = targetPeer?.url || '';
    const name = sanitizeNoLanIp(targetPeer?.name || '这台电脑');
    if (!url) return;
    const pinVal = box.querySelector('#lanPinInp')?.value?.trim() || '';
    devBtn.disabled = true;
    devBtn.textContent = '正在连…';
    try {
     const res = await connectAndSyncLan(url, { pin: pinVal });
     const hit = (this._discoveredLanDevices || []).find((d) => d.url === url);
     if (hit) { hit.state = 'connected'; hit.failReason = ''; hit.lastSeen = new Date().toISOString(); }
     const c = res.counts || {};
     toast(`连上 ${name} 了，已同步对话 ${c.chat_sessions ?? 0} 段、笔记 ${c.notes ?? 0} 篇、计划 ${c.plan_blocks ?? 0} 项`, '✓', 4000);
     await this.renderSync(box);
    } catch (e) {
     const hit = (this._discoveredLanDevices || []).find((d) => d.url === url);
     if (hit) { hit.state = 'failed'; hit.failReason = sanitizeNoLanIp(e?.message || '配对码不对或超时了'); }
     toast(`没连上 ${name}：${sanitizeNoLanIp(e?.message || '配对码不对或超时了')}`, '✕', 4800);
     await this.renderSync(box);
    }
   });
  });

  box.querySelector('#btnVerifyAeadChannel')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   try {
    const opened = await sendEncryptedRemoteAction('ping', {}, { targetUrl: connectedLan });
    const hostLabel = sanitizeNoLanIp(opened?.result?.server_name || '已配对电脑');
    toast(`AES-256-GCM 加密通道验签通过 · ${hostLabel}`, '✓', 3200);
   } catch (e) {
    toast(sanitizeNoLanIp(e?.message || '加密通道验签未通过，请重新扫码配对'), '✕', 4200);
   } finally {
    btn.disabled = false;
   }
  });

  const remoteOutEl = box.querySelector('#remoteTerminalOut');
  const showRemoteOut = (txt) => {
   if (!remoteOutEl) return;
   remoteOutEl.style.display = 'block';
   remoteOutEl.textContent = sanitizeNoLanIp(txt);
  };
  box.querySelector('#btnRemoteReadPrefs')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   try {
    const r = await getRemoteDesktopPreferences({ targetUrl: connectedLan });
    const p = r?.preferences || {};
    const theme = p?.appearance?.theme || 'auto';
    const dm = p?.profile?.daily_minutes ?? 60;
    const rh = p?.sprint_config?.rollover_hour ?? 0;
    showRemoteOut(`白名单偏好 · 主题=${theme} · 每日=${dm}分钟 · 切日=${rh}:00`);
    toast('已通过加密信封读取电脑白名单设置', '✓', 2600);
   } catch (e) {
    toast(sanitizeNoLanIp(e?.message || '读取失败'), '✕', 3600);
   } finally {
    btn.disabled = false;
   }
  });
  box.querySelector('#btnRemoteToggleTheme')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   try {
    const cur = await getRemoteDesktopPreferences({ targetUrl: connectedLan });
    const nextTheme = cur?.preferences?.appearance?.theme === 'dark' ? 'light' : 'dark';
    const r = await patchRemoteDesktopPreferences({ appearance: { theme: nextTheme } }, { targetUrl: connectedLan });
    showRemoteOut(`已远程调整电脑外观主题 → ${r?.preferences?.appearance?.theme || nextTheme}`);
    toast(`已远程切换电脑主题为 ${nextTheme}`, '✓', 2600);
   } catch (e) {
    toast(sanitizeNoLanIp(e?.message || '远控调参失败'), '✕', 3600);
   } finally {
    btn.disabled = false;
   }
  });
  box.querySelector('#btnRemoteSandboxTest')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   try {
    const r = await runRemoteSandboxedCodeCheck(
     { language: 'python', code: 'print("KnowWeave Remote Sandbox OK:", sum(range(1, 11)))', stdin: '' },
     { targetUrl: connectedLan }
    );
    showRemoteOut(`${r?.ok ? '✓ 通过' : '✕ 失败'} (${r?.duration_ms ?? 0}ms): ${String(r?.stdout || r?.stderr || '').trim()}`);
    toast(r?.ok ? '电脑防爆沙箱代跑通过' : '电脑防爆沙箱返回异常', r?.ok ? '✓' : '△', 3200);
   } catch (e) {
    showRemoteOut(`✕ 拦截/失败: ${e?.message || '远控沙箱异常'}`);
    toast(sanitizeNoLanIp(e?.message || '远程沙箱请求失败'), '✕', 3800);
   } finally {
    btn.disabled = false;
   }
  });

  box.querySelector('#btnConnectLanManual')?.addEventListener('click', async (ev) => {
   const val = box.querySelector('#lanIpInp')?.value?.trim() || '';
   const pinVal = box.querySelector('#lanPinInp')?.value?.trim() || '';
   const btn = ev.currentTarget;
   btn.disabled = true;
   btn.textContent = '正在连电脑…';
   try {
    const res = await connectAndSyncLan(val, { pin: pinVal });
    const c = res.counts || {};
    toast(`同步好了！对话 ${c.chat_sessions ?? 0} 段 · 笔记 ${c.notes ?? 0} 篇 · 计划 ${c.plan_blocks ?? 0} 项 · 资料 ${c.kb_docs ?? 0} 份`, '✓', 4000);
    await this.renderSync(box);
   } catch (e) {
    toast(e.message || '没连上电脑', '✕', 4500);
    btn.disabled = false;
    btn.textContent = '连上并同步 →';
    await this.renderSync(box);
   }
  });

  box.querySelector('#btnOneTapOnDemandSync')?.addEventListener('click', async (ev) => {
   const btn = ev.currentTarget;
   btn.disabled = true;
   const origTxt = btn.textContent;
   btn.textContent = '↻ 正在按需连接并双向传数据…';
   try {
    const res = await connectAndSyncLan(connectedLan);
    const c = res.counts || {};
    toast(`双向同步完成（已断开以节省电量）：笔记 ${c.notes ?? 0} 篇 · 资料 ${c.kb_docs ?? 0} 份 · 对话 ${c.chat_sessions ?? 0} 段`, '✓', 3800);
   } catch (e) {
    toast(e?.message || '本次按需同步未连通，不影响本地离线使用', '△', 4600);
   } finally {
    btn.disabled = false;
    btn.textContent = origTxt;
    await this.renderSync(box);
   }
  });

  box.querySelector('#lanPolicySeg')?.addEventListener('click', async (ev) => {
   const b = ev.target.closest('[data-lan-policy]');
   if (!b) return;
   const next = setLanLinkPolicy(b.dataset.lanPolicy);
   await this.app.chat?.refreshMeta?.().catch(() => {});
   toast(next === 'ondemand' ? '已切到「按需传数据」模式：平时纯本地运行，告别断连' : '已切到「实时直连」模式：可调用电脑端编译器与本地模型', '✓', 3200);
   await this.renderSync(box);
  });

  box.querySelector('#btnSaveMobDevName')?.addEventListener('click', async () => {
   const val = box.querySelector('#mobDeviceNameInp')?.value?.trim() || '';
   if (!val) {
    toast('请填写设备名称', '△');
    return;
   }
   setLocalDeviceName(val);
   toast(`本机设备名已更新为「${val}」，下次同步自动更新到电脑`, '✓');
  });

  box.querySelectorAll('[data-revoke-dev-id]').forEach((revBtn) => {
   revBtn.addEventListener('click', async () => {
    const did = revBtn.dataset.revokeDevId;
    if (!did) return;
    try {
     await api.post(`/api/sync/devices/${encodeURIComponent(did)}/revoke`, {});
     toast('已撤销该设备的免验证码同步授权（其他手机不受影响）', '✓');
     await this.renderSync(box);
    } catch (e) {
     toast(e?.message || '撤销失败', '✕');
    }
   });
  });

  box.querySelector('#btnRotatePairPin')?.addEventListener('click', async () => {
   try {
    await api.post('/api/sync/rotate-pin', {});
    toast('已换好新的 6 位验证码和配对码（15 分钟内有效）', '✓');
    await this.renderSync(box);
   } catch (e) {
    toast(e.message || '刷新失败', '✕');
   }
  });

  box.querySelector('#chkRequirePin')?.addEventListener('change', async (ev) => {
   try {
    await api.post('/api/sync/pin-policy', { required: Boolean(ev.target.checked) });
    toast(ev.target.checked ? '已开启 6 位验证码验证' : '已关闭 6 位验证码验证（配对码仍会自动验证）', '✓');
   } catch {}
  });

  // 4-way 同步冲突解决器
  box.querySelectorAll('[data-cf-act]').forEach((btn) => {
   btn.onclick = async () => {
    const cid = btn.dataset.cfId;
    const strategy = btn.dataset.cfAct;
    const target = conflicts.find((c, i) => (c.id || c.path || String(i)) === cid);
    if (!target) return;
    if (strategy === 'manual_merge') {
     const defaultMerged = `${target.local_content || ''}\n\n---\n<!-- 以下为对端版本内容，请整合后保存 -->\n${target.remote_content || ''}`.trim();
     openModal({
      title: `手动合并冲突 · ${target.path || ''}`,
      width: 660,
      bodyHTML: `
       <div style="display:grid;gap:8px">
        <div class="tiny">请编辑下方最终保留内容，确认后将覆盖主笔记并标记该冲突已解决：</div>
        <textarea class="textarea mono" id="cfManualMergeArea" rows="13">${esc(defaultMerged)}</textarea>
       </div>`,
      footHTML: `<button type="button" class="btn primary" id="btnCfConfirmMerge">保存合并结果 →</button>`,
      onMount: (mRoot, close) => {
       mRoot.querySelector('#btnCfConfirmMerge').onclick = async () => {
        const mergedTxt = mRoot.querySelector('#cfManualMergeArea')?.value || '';
        if (!mergedTxt.trim()) {
         toast('合并内容不能为空', '△');
         return;
        }
        await resolveSyncConflict(target, 'manual_merge', mergedTxt);
        close();
        toast('已保存手动合并结果', '✓');
        await this.renderSync(box);
       };
      },
     });
     return;
    }
    await resolveSyncConflict(target, strategy);
    const labelMap = isMobView
     ? { keep_local: '保留当前主稿', use_remote: '改用备份副本', keep_both: '两版都留着' }
     : { keep_local: '保留当前主稿（清理副本）', use_remote: '恢复备份副本为主稿', keep_both: '两版都留着（另存独立笔记）' };
    toast(`已按 ${labelMap[strategy] || strategy} 处理好冲突`, '✓');
    await this.renderSync(box);
   };
  });

  box.querySelectorAll('[data-restore-pre-snap]').forEach((btn) => {
   btn.onclick = async () => {
    const snapId = btn.dataset.restorePreSnap;
    try {
     const res = await api.post(`/api/sync/restore-pre-snapshot/${encodeURIComponent(snapId)}`, {});
     if (res.bundle) await storeSyncedBundle(res.bundle, { mode: 'snapshot' });
     toast('已恢复到导入前的备份', '✓');
     await this.renderSync(box);
    } catch (e) {
     toast(`恢复失败：${e.message}`, '✕');
    }
   };
  });
  box.querySelector('#btnRestoreLocalPreSnap')?.addEventListener('click', async () => {
   try {
    await restoreLocalPreSnapshot();
    toast(isMobView ? '已恢复到手机导入前备份' : '已恢复到本机导入前备份', '✓');
    await this.renderSync(box);
   } catch (e) {
    toast(e.message || '恢复失败', '✕');
   }
  });

  const handleClipboardPair = async () => {
   try {
    const clip = await navigator.clipboard.readText();
    if (clip && clip.trim()) {
     const inp = box.querySelector('#lanIpInp');
     if (inp) inp.value = clip.trim();
     box.querySelector('#btnConnectLanManual')?.click();
    } else {
     toast('剪贴板是空的，先去电脑上复制一下配对码吧', '△');
    }
   } catch {
    toast('长按下方输入框直接粘贴电脑配对码就行', '◎');
    box.querySelector('#lanIpInp')?.focus();
   }
  };
  box.querySelector('#btnPastePairUrl')?.addEventListener('click', handleClipboardPair);
  box.querySelector('#btnQuickClipPair')?.addEventListener('click', handleClipboardPair);
  box.querySelector('#btnSwitchStandaloneMob')?.addEventListener('click', async () => {
   switchToStandaloneMobileMode();
   await this.app.chat?.refreshMeta?.().catch(() => {});
   toast('已切回手机独立模式：对话直连零中转，已同步资料继续离线可用', '✓', 3400);
   await this.renderSync(box);
  });

  box.querySelector('#btnCopyPairCode')?.addEventListener('click', (ev) => {
   const code = ev.currentTarget.dataset.pairCode;
   navigator.clipboard?.writeText(code);
   toast('已复制配对码，发到手机知络粘贴就能和这台电脑同步', '✓');
  });
  box.querySelector('#btnSyncGoDirectModels')?.addEventListener('click', () => this.show('models'));

  box.querySelectorAll('[data-jump-synced]').forEach((tile) => {
   tile.onclick = () => {
    const kind = tile.dataset.jumpSynced;
    if (kind === 'notes' && (curCounts.notes ?? 0) > 0) {
     this.app.switchView('notes');
     return;
    }
    if (kind === 'learn' && ((curCounts.plan_blocks ?? 0) + (curCounts.goals ?? 0) + (curCounts.questions ?? 0)) > 0) {
     this.app.switchView('learn');
     return;
    }
    if (kind === 'chats' && (curCounts.chat_sessions ?? 0) > 0) {
     this.app.chat?.setHomeMode?.('chat');
     this.app.switchView('chat');
     return;
    }
    if (kind === 'prefs') {
     this.show('prefs');
     return;
    }
    const catBtn = box.querySelector(`.sync-cat-btn[data-cat="${kind}"]`);
    catBtn?.click();
    box.querySelector('#syncedBrowserCard')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
   };
  });

  const handleAccountAuth = async (action) => {
   const username = box.querySelector('#accUserInp')?.value?.trim() || '';
   const password = box.querySelector('#accPwdInp')?.value || '';
   const endpoint = box.querySelector('#accEndpointInp')?.value?.trim() || '';
   if (!username || !password) {
    toast('请填写学习账号与密码', '△');
    return;
   }
   try {
    await registerOrLoginAccount({ action, username, password, endpoint });
    const syncRes = await runAccountSync();
    const c = getSyncStatus().counts || {};
    toast(`${action === 'register' ? '账号注册并同步成功' : '账号登录并同步完成'}（v${syncRes.revision} · 笔记 ${c.notes ?? 0} 篇 · 资料 ${c.kb_docs ?? 0} 份）`, '✓', 3500);
    await this.renderSync(box);
   } catch (e) {
    toast(e.message || '账号操作失败', '✕', 3800);
    await this.renderSync(box);
   }
  };

  box.querySelector('#btnAccLogin')?.addEventListener('click', () => handleAccountAuth('login'));
  box.querySelector('#btnAccRegister')?.addEventListener('click', () => handleAccountAuth('register'));
  box.querySelector('#btnAccLogout')?.addEventListener('click', () => {
   logoutSyncAccount();
   toast('已退出当前学习同步账号', '◎');
   this.renderSync(box);
  });
  box.querySelector('#btnAccSyncNow')?.addEventListener('click', async () => {
   try {
    const res = await runAccountSync();
    const c = getSyncStatus().counts || {};
    toast(`账号双向同步完成（版本 #${res.revision} · 笔记 ${c.notes ?? 0} 篇 · 资料 ${c.kb_docs ?? 0} 份）`, '✓', 3500);
   } catch (e) {
    toast(`同步失败：${e.message}`, '✕', 3800);
   }
   await this.renderSync(box);
  });

  box.querySelector('#chkAllowLanWebdav')?.addEventListener('change', async (ev) => {
   if (isMobileDirectCloud) return;
   const allowLan = Boolean(ev.target.checked);
   try {
    await api.put('/api/system/preferences', {
     privacy: { allow_lan_services: allowLan, allow_lan_webdav: allowLan },
    });
    toast(allowLan ? '已允许连接受控局域网服务（如 NAS WebDAV）' : '已关闭局域网服务放行（仅允许公网地址）', '✓');
   } catch (e) {
    ev.target.checked = !allowLan;
    toast(e?.message || '更新局域网放行策略失败', '✕');
   }
  });

  const saveCloudCfg = async () => {
   const provider = box.querySelector('#cdbProvider')?.value || 'webdav';
   const toru = box.querySelector('#cdbTableOrUser')?.value?.trim() || '';
   const secretVal = box.querySelector('#cdbSecret')?.value?.trim() || '';
   const encEnv = Boolean(box.querySelector('#chkCloudEncryptEnvelope')?.checked);
   const e2ePass = box.querySelector('#cdbE2ePassphrase')?.value?.trim() || '';
   const payload = {
    provider,
    endpoint_url: box.querySelector('#cdbUrl')?.value?.trim() || '',
    namespace: box.querySelector('#cdbNamespace')?.value?.trim() || 'default',
    table_name: provider === 'webdav' ? 'knowweave_sync' : (toru || 'knowweave_sync'),
    username: provider === 'webdav' ? toru : '',
    encrypt_envelope: encEnv,
    ...(secretVal ? { secret: secretVal } : {}),
    ...(e2ePass ? { e2e_passphrase: e2ePass } : {}),
   };
   if (isMobileDirectCloud) {
    saveMobileCloudSyncConfig(payload);
    return;
   }
   await api.put('/api/sync/db-config', payload);
  };

  box.querySelector('#btnSaveCdbCfg')?.addEventListener('click', async () => {
   try {
    await saveCloudCfg();
    toast(isMobileDirectCloud ? '手机直连云同步配置已加密保存' : '外部云数据库连接配置已保存', '✓');
    await this.renderSync(box);
   } catch (e) {
    toast(e?.message || '保存配置失败', '✕');
   }
  });

  const triggerCdbSync = async (dir) => {
   if (isAirgapped) {
    toast('当前处于纯断网模式，已拦截外部云同步请求', '△', 3500);
    return;
   }
   try {
    await saveCloudCfg();
    toast(isMobileDirectCloud ? '正在通过手机直连云端执行双向同步…' : '正在连接外部云数据库执行数据同步…', '◎');
    await runCloudDbSync(dir);
    toast('云端双向同步已完成', '✓');
   } catch (e) {
    toast(`云同步失败：${e.message}`, '✕', 4500);
   }
   await this.renderSync(box);
  };
  box.querySelector('#btnRunCdbBoth')?.addEventListener('click', () => triggerCdbSync('both'));
  box.querySelector('#btnRunCdbPush')?.addEventListener('click', () => triggerCdbSync('push'));
  box.querySelector('#btnRunCdbPull')?.addEventListener('click', () => triggerCdbSync('pull'));

  box.querySelector('#btnExportKwdb')?.addEventListener('click', async () => {
   let snap;
   if (isMobileUnconfigured()) {
    const b = (await getSyncedBundle()) || {};
    snap = { format: 'knowweave-db-snapshot-v3', exported_at: new Date().toISOString(), bundle: b };
   } else {
    snap = await api.get('/api/sync/export-db');
   }
   const blob = new Blob([JSON.stringify(snap, null, 2)], { type: 'application/json' });
   const a = document.createElement('a');
   a.href = URL.createObjectURL(blob);
   a.download = `knowweave-study-${new Date().toISOString().slice(0, 10)}.kwdb.json`;
   a.click();
   toast('已导出便携学习数据库快照包（不含任何密钥）', '✓');
  });

  const kwdbFileInp = box.querySelector('#kwdbFileInp');
  box.querySelector('#btnImportKwdb')?.addEventListener('click', () => kwdbFileInp?.click());
  kwdbFileInp?.addEventListener('change', async () => {
   const f = kwdbFileInp.files?.[0];
   if (!f) return;
   try {
    await saveLocalPreRestoreSnapshot('_pre_restore');
    const txt = await f.text();
    const parsed = JSON.parse(txt);
    if (isMobileUnconfigured()) {
     const incoming = parsed.bundle || parsed;
     await storeSyncedBundle(incoming, { mode: 'snapshot' });
     toast('已导入备份包，并自动留了一份导入前备份', '✓');
    } else {
     const res = await api.post('/api/sync/import-db', parsed);
     if (res.bundle) await storeSyncedBundle(res.bundle, { mode: 'snapshot' });
     toast(`备份包已合并（已留好导入前备份）：笔记 ${res.counts?.notes ?? 0} 篇`, '✓');
    }
    await this.renderSync(box);
   } catch (e) {
    toast(`导入失败：${e.message}`, '✕');
   }
   kwdbFileInp.value = '';
  });

  box.querySelector('#btnRefreshLocalCache')?.addEventListener('click', async () => {
   try {
    await runFullSync();
    toast(isMobView ? '已把电脑上的最新资料同步到手机' : '已载入这台电脑的最新学习库数据', '✓');
    await this.renderSync(box);
   } catch (e) {
    toast(e.message || '刷新失败', '✕');
   }
  });

  // 已同步文件分类渲染与打开阅读弹窗
  let curCat = 'all';
  const renderBundleItems = () => {
   const listEl = box.querySelector('#syncFilesList');
   if (!listEl) return;
   if (!bundle) {
    listEl.innerHTML = `<div class="empty-state" style="padding:26px">${
     isMobView
      ? '还没从电脑同步过资料。点上面找同一 Wi-Fi 下的电脑，或者贴入电脑上的配对码，就能把笔记和题库存到手机里。'
      : '还没有载入这台电脑的同步预览快照。点右上方的“载入本机最新数据”，就能在这里集中翻看这台电脑准备同步给手机的笔记、参考资料、记忆和题库。'
    }</div>`;
    return;
   }
   const q = (box.querySelector('#syncFileSearch')?.value || '').trim().toLowerCase();
   const items = [];
   for (const n of bundle.notes || []) {
    items.push({
     cat: n.is_memory ? 'memories' : 'notes',
     badge: n.is_memory ? '记忆文件' : `笔记 · ${n.folder || '根目录'}`,
     title: n.title || n.path,
     sub: `${n.path} · ${(n.updated || '').slice(0, 16).replace('T', ' ')}`,
     content: n.content || n.body || '',
     isMarkdown: true,
     notePath: n.is_memory ? '' : n.path,
    });
   }
   for (const m of bundle.memories || []) {
    items.push({
     cat: 'memories',
     badge: `结构化记忆 · ${m.strategy || 'v1'}/${m.kind || 'fact'}`,
     title: m.key || m.kind || '记忆条目',
     sub: (m.updated || '').slice(0, 16).replace('T', ' '),
     content: `**类型**：${m.kind || ''}（${m.strategy || ''}）\n\n**主题键**：${m.key || '-'}\n\n${m.content || ''}`,
     isMarkdown: true,
    });
   }
   for (const d of bundle.kb_docs || []) {
    items.push({
     cat: 'kb',
     badge: `知识库 · ${d.kb_name || '默认库'}`,
     title: d.title || '未命名资料',
     sub: `${d.chars || 0} 字 · ${(d.added || '').slice(0, 16).replace('T', ' ')}`,
     content: d.text || '（该文档暂无正文分块）',
     isMarkdown: false,
    });
   }
   for (const cs of bundle.chat_sessions || []) {
    const msgs = Array.isArray(cs.messages) ? cs.messages : [];
    items.push({
     cat: 'chats',
     badge: `对话 · ${msgs.length} 条消息`,
     title: cs.title || '同步对话',
     sub: `${(cs.updated || cs.created || '').slice(0, 16).replace('T', ' ')}${cs.topic ? ` · ${cs.topic}` : ''}`,
     content: msgs.length
      ? msgs.map((m) => `**${m.role === 'user' ? '我' : 'AI 导师'}**：\n\n${m.content || ''}`).join('\n\n---\n\n')
      : cs.summary || '（该会话暂无消息正文）',
     isMarkdown: true,
    });
   }
   for (const g of bundle.learn?.goals || []) {
    items.push({
     cat: 'learn',
     badge: `学习目标 · ${g.subject || ''}`,
     title: g.title || '学习目标',
     sub: `${g.hours || 20}h · 目标日期 ${g.deadline || '未设'}`,
     content: `### ${g.title || ''}\n\n- 学科：${g.subject || '综合'}\n- 预计投入：${g.hours || 20} 小时\n- 核心概念：${(g.concepts || []).join('、') || '暂无'}\n- 截止日期：${g.deadline || '未设'}`,
     isMarkdown: true,
    });
   }
   for (const qItem of bundle.learn?.questions || []) {
    items.push({
     cat: 'learn',
     badge: `题库 · ${qItem.type || '题目'}`,
     title: qItem.topic || qItem.stem?.slice(0, 36) || '练习题',
     sub: qItem.source || '题库同步',
     content: `**题干**：\n${qItem.stem || ''}\n\n**参考答案**：${qItem.answer || '略'}\n\n**解析**：\n${qItem.explanation || '暂无'}`,
     isMarkdown: true,
    });
   }

   const filtered = items.filter((it) => {
    if (curCat !== 'all' && it.cat !== curCat) return false;
    if (!q) return true;
    return (`${it.title} ${it.sub} ${it.content}`).toLowerCase().includes(q);
   });

   if (!filtered.length) {
    listEl.innerHTML = `<div class="empty-state" style="padding:20px">当前筛选条件下没有匹配的同步文件。</div>`;
    return;
   }

   listEl.innerHTML = filtered.slice(0, 120).map((it, idx) => `
    <div class="card sync-item-row" data-idx="${idx}" style="padding:10px 12px;cursor:pointer;display:flex;justify-content:space-between;align-items:center;gap:10px">
     <div style="min-width:0">
      <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
       <span class="tag">${esc(it.badge)}</span>
       <strong style="font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(it.title)}</strong>
      </div>
      <div class="tiny mono" style="margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(it.sub)}</div>
     </div>
     <button type="button" class="btn sm ghost" style="flex:0 0 auto">打开阅读 →</button>
    </div>
   `).join('');

   listEl.querySelectorAll('.sync-item-row').forEach((row) => {
    row.onclick = () => {
     const it = filtered[Number(row.dataset.idx)];
     if (!it) return;
     openModal({
      title: `${it.title}（${it.badge}）`,
      width: 720,
      bodyHTML: `<div class="md-body" id="syncPreviewBody" style="max-height:62vh;overflow:auto;line-height:1.75">${it.isMarkdown ? renderMarkdown(String(it.content || '').replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n?/, '')) : `<pre style="white-space:pre-wrap;font-family:var(--font-sans);margin:0">${esc(it.content)}</pre>`}</div>`,
      footHTML: `
       <button type="button" class="btn ghost" id="btnCopySyncedTxt">复制全文</button>
       ${it.notePath ? `<button type="button" class="btn" id="btnOpenSyncedInVault">在笔记库打开编辑 →</button>` : ''}
       ${it.cat === 'learn' ? `<button type="button" class="btn" id="btnOpenSyncedInLearn">前往题库练习 →</button>` : ''}
       <button type="button" class="btn primary" id="btnCloseSyncedPrev">关闭</button>
      `,
      onMount: (mRoot, close) => {
       mRoot.querySelector('#btnCopySyncedTxt').onclick = () => {
        navigator.clipboard?.writeText(it.content || '');
        toast('已复制同步文件全文', '✓');
       };
       mRoot.querySelector('#btnOpenSyncedInVault')?.addEventListener('click', () => {
        close();
        this.app.openNoteByPath(it.notePath);
       });
       mRoot.querySelector('#btnOpenSyncedInLearn')?.addEventListener('click', () => {
        close();
        this.app.switchView('learn');
       });
       mRoot.querySelector('#btnCloseSyncedPrev').onclick = close;
      },
     });
    };
   });
  };

  box.querySelectorAll('.sync-cat-btn').forEach((b) => {
   b.onclick = () => {
    curCat = b.dataset.cat;
    box.querySelectorAll('.sync-cat-btn').forEach((x) => {
     x.classList.toggle('primary', x.dataset.cat === curCat);
     x.classList.toggle('ghost', x.dataset.cat !== curCat);
    });
    renderBundleItems();
   };
  });
  box.querySelector('#syncFileSearch')?.addEventListener('input', renderBundleItems);
  renderBundleItems();
 }

}

export function attachStudioSyncPanel(proto) {
 for (const key of Object.getOwnPropertyNames(_StudioSyncPanel.prototype)) {
  if (key !== 'constructor') proto[key] = _StudioSyncPanel.prototype[key];
 }
}
