/* 知络 KnowWeave · P2 音视频网课学习工作台 + 语音识别听写 (ASR) + 费曼口语复述模式
 *
 * 原创实现（借鉴 CoursePilot MIT 产品闭环思路）：
 * - 导入本地音视频（.mp4/.webm/.mp3/.m4a/.wav）与 .srt/.vtt 字幕，或粘贴时间轴讲稿/网页链接；
 * - 播放器点击字幕/章节/笔记/问答中的 [mm:ss] 徽章实时跳转；按 N 键自动暂停并插入时间戳笔记；一键截当前帧做课件摘录；
 * - 一键生成章节概览、带 [mm:ss] 跳转的结构化笔记、Mermaid 脑图，并把练习题送入 P1-3 待确认草稿箱；
 * - 语音听写优先本机 Web Speech API，回退本地 Whisper 桥接（带课程热词），绝不上传第三方未知服务器；
 * - 费曼口语复述对照原课程/笔记给出三栏反馈：已讲清 / 遗漏要点（一键建复习卡草稿）/ 讲错处（仅启发式追问，不直出答案）。
 */
import { api, getApiBase, isDesktopConnected, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { formatApiError, getUiLang } from './i18n.js?v=84';
import { ICONS } from './icons.js?v=84';
import { esc, toast, openModal, enhanceSelects, animateTabStageSwap } from './ui.js?v=84';
import { renderMarkdown, hydrateInteractiveBlocks } from './markdown.js?v=84';
import { getSyncedBundle } from './sync_manager.js?v=84';
import { hasConfiguredDirectModel, completeDirectJsonTurn } from './mobile_direct_llm.js?v=84';

function fmtTs(sec) {
  const s = Math.max(0, Math.floor(Number(sec || 0)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = s % 60;
  const pad = (n) => String(n).padStart(2, '0');
  return h ? `${pad(h)}:${pad(m)}:${pad(ss)}` : `${pad(m)}:${pad(ss)}`;
}

function parseTsToSec(str) {
  const parts = String(str || '').trim().split(':').map((x) => Number(x) || 0);
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  return parts[0] || 0;
}

const _TS_RE = /\[(\d{1,2}:\d{2}(?::\d{2})?)\]/g;
const _TS_SKIP_SELECTOR = 'button, code, pre, script, style, a, textarea';

export function linkifyTimestampsInDOM(rootEl) {
  if (!rootEl || typeof document === 'undefined') return;
  const walker = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT);
  const targets = [];
  let node;
  while ((node = walker.nextNode())) {
    const val = node.nodeValue || '';
    if (!val.includes('[')) continue;
    const parentEl = node.parentElement;
    if (parentEl && parentEl.closest(_TS_SKIP_SELECTOR)) continue;
    _TS_RE.lastIndex = 0;
    if (_TS_RE.test(val)) targets.push(node);
  }
  for (const tn of targets) {
    const val = tn.nodeValue || '';
    const parent = tn.parentNode;
    if (!parent) continue;
    const frag = document.createDocumentFragment();
    let lastIdx = 0;
    _TS_RE.lastIndex = 0;
    let m;
    while ((m = _TS_RE.exec(val)) !== null) {
      if (m.index > lastIdx) {
        frag.appendChild(document.createTextNode(val.slice(lastIdx, m.index)));
      }
      const ts = m[1];
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'media-ts-chip mono';
      btn.dataset.jumpSec = String(parseTsToSec(ts));
      btn.title = `点击跳到 ${ts}`;
      btn.textContent = ts;
      frag.appendChild(btn);
      lastIdx = m.index + m[0].length;
    }
    if (lastIdx < val.length) {
      frag.appendChild(document.createTextNode(val.slice(lastIdx)));
    }
    parent.replaceChild(frag, tn);
  }
}

/* ==================== P2-2 通用语音识别听写引擎 (Web Speech + 本地 ASR 桥接) ==================== */
let _activeVoiceController = null;

export function toggleLiveVoiceDictation({ buttonEl, targetInputEl, hotwords = '', lang = '', onTranscript } = {}) {
  if (_activeVoiceController) {
    _activeVoiceController.stop();
    _activeVoiceController = null;
    return;
  }

  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  const setListeningUI = (on) => {
    if (buttonEl) {
      buttonEl.classList.toggle('is-listening', on);
      buttonEl.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  };

  if (SpeechRec) {
    try {
      const rec = new SpeechRec();
      const uiL = getUiLang();
      const chosenLang = String(lang || '').trim();
      rec.lang = chosenLang || (uiL === 'en' ? 'en-US' : uiL === 'ja' ? 'ja-JP' : 'zh-CN');
      rec.continuous = true;
      rec.interimResults = true;
      const baseText = targetInputEl ? targetInputEl.value : '';
      let finalAccum = '';

      rec.onstart = () => {
        setListeningUI(true);
        toast('正在聆听语音（再次点击停止）…', '✓', 2200);
      };
      rec.onresult = (ev) => {
        let interim = '';
        for (let i = ev.resultIndex; i < ev.results.length; i++) {
          const txt = ev.results[i][0]?.transcript || '';
          if (ev.results[i].isFinal) finalAccum += txt;
          else interim += txt;
        }
        const combined = `${baseText}${baseText && !baseText.endsWith(' ') ? ' ' : ''}${finalAccum}${interim}`.trim();
        if (targetInputEl) {
          targetInputEl.value = combined;
          targetInputEl.dispatchEvent(new Event('input', { bubbles: true }));
        }
        onTranscript?.(combined);
      };
      rec.onerror = (ev) => {
        setListeningUI(false);
        _activeVoiceController = null;
        if (ev?.error !== 'aborted') {
          toast(`语音识别中断（${ev?.error || '权限未开启'}），可检查麦克风权限或改用文字输入`, '△', 3200);
        }
      };
      rec.onend = () => {
        setListeningUI(false);
        _activeVoiceController = null;
      };
      _activeVoiceController = {
        stop: () => {
          try {
            rec.stop();
          } catch {}
          setListeningUI(false);
        },
      };
      rec.start();
      return;
    } catch {}
  }

  // 回退：MediaRecorder 录制音频发往本机 /api/media/asr（仅本机或配对电脑，绝不发第三方未知服务）
  if (navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined') {
    navigator.mediaDevices
      .getUserMedia({ audio: true })
      .then((stream) => {
        const mr = new MediaRecorder(stream);
        const chunks = [];
        mr.ondataavailable = (e) => {
          if (e.data && e.data.size > 0) chunks.push(e.data);
        };
        mr.onstop = async () => {
          stream.getTracks().forEach((t) => t.stop());
          setListeningUI(false);
          _activeVoiceController = null;
          const blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
          if (isMobileUnconfigured()) {
            toast('手机离线暂不支持本地语音转文字，直接点手机键盘上的麦克风语音输入，或者连上电脑用语音识别吧', '△', 3800);
            return;
          }
          try {
            const fd = new FormData();
            fd.append('audio', blob, 'voice.webm');
            fd.append('hotwords', String(hotwords || '').slice(0, 180));
            const asrLang = String(lang || '').trim() || getUiLang() || 'auto';
            fd.append('language', asrLang);
            const base = getApiBase() || '';
            const r = await fetch(`${base}/api/media/asr`, { method: 'POST', body: fd });
            const data = await r.json().catch(() => ({}));
            if (data.ok && data.text) {
              const prev = targetInputEl ? targetInputEl.value : '';
              const next = `${prev}${prev ? ' ' : ''}${data.text}`.trim();
              if (targetInputEl) {
                targetInputEl.value = next;
                targetInputEl.dispatchEvent(new Event('input', { bubbles: true }));
              }
              onTranscript?.(next);
              toast('本地语音转写完成', '✓');
            } else {
              const asrErr = formatApiError(data, getUiLang());
              toast(asrErr || '未识别到有效语音内容', '△', 4000);
            }
          } catch (err) {
            toast(`本地 ASR 请求失败：${err.message}`, '△');
          }
        };
        mr.start();
        setListeningUI(true);
        toast('正在录音（再次点击结束并转写）…', '✓', 2400);
        _activeVoiceController = {
          stop: () => {
            try {
              mr.stop();
            } catch {}
          },
        };
      })
      .catch(() => {
        toast('未能访问麦克风，请授予麦克风权限或直接使用键盘/系统语音输入', '△', 3600);
      });
    return;
  }

  toast('当前运行环境暂不支持语音采集，请使用系统输入法语音或文字输入', '△', 3400);
}

/* ==================== P2-2 费曼口语复述自测工作台弹窗 ==================== */
export function openFeynmanOralRecallModal({ app, topic = '当前知识点', referenceText = '', hotwords = '', lessonId = '', conceptTags = [] } = {}) {
  openModal({
    title: `费曼口语复述校验 · ${esc(topic)}`,
    width: 660,
    bodyHTML: `
      <div style="display:grid;gap:12px">
        <div class="tiny" style="line-height:1.6">
          试着合上笔记，用你自己的话把 <b>${esc(topic)}</b> 讲给刚入门的朋友听（点下方按钮语音口述，或者直接打字都行）。讲完后会对照原课帮你分三栏看看：<b>已经讲清楚的</b>、<b>漏掉的要点（可一键存为复习卡草稿）</b>、<b>理解有偏差的地方（只用追问点拨，不直接塞答案）</b>。
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
          <button type="button" class="btn sm voice-btn" id="btnFeynmanVoice">语音口述</button>
          <span class="tiny">仅走本机语音识别</span>
        </div>
        <textarea class="textarea" id="feynmanSpeechArea" rows="5" placeholder="开口讲述你的理解，语音文字会实时出现在这里，也可以直接打字补充…"></textarea>
        <div style="display:flex;justify-content:flex-end;gap:8px">
          <button type="button" class="btn primary" id="btnRunFeynmanEval">对照原文体检复述 →</button>
        </div>
        <div id="feynmanEvalOut" class="kw-u-grid hidden"></div>
      </div>
    `,
    onMount: (mRoot, close) => {
      const speechInp = mRoot.querySelector('#feynmanSpeechArea');
      const voiceBtn = mRoot.querySelector('#btnFeynmanVoice');
      const outEl = mRoot.querySelector('#feynmanEvalOut');

      voiceBtn?.addEventListener('click', () => {
        toggleLiveVoiceDictation({
          buttonEl: voiceBtn,
          targetInputEl: speechInp,
          hotwords: hotwords || topic,
        });
      });

      mRoot.querySelector('#btnRunFeynmanEval')?.addEventListener('click', async (ev) => {
        const userSpeech = (speechInp?.value || '').trim();
        if (!userSpeech) {
          toast('请先口述或输入你的复述内容', '△');
          return;
        }
        const btn = ev.currentTarget;
        btn.disabled = true;
        btn.textContent = '正在对照原文体检…';
        let res = null;
        try {
          if (!isMobileUnconfigured()) {
            res = await api.post('/api/media/feynman-evaluate', {
              topic,
              reference_text: referenceText || '',
              user_speech: userSpeech,
              lesson_id: lessonId || '',
              concept_tags: Array.isArray(conceptTags) ? conceptTags : [],
            });
          }
        } catch {}

        if (!res) {
          // 手机完全离线时本地启发式三栏体检兜底
          const refSents = String(referenceText || '')
            .split(/[。！？\n]+/)
            .map((x) => x.trim())
            .filter((x) => x.length >= 8)
            .slice(0, 6);
          const missed = refSents
            .filter((s) => !userSpeech.includes(s.slice(0, 4)))
            .slice(0, 3)
            .map((s) => ({
              point: s.slice(0, 70),
              card_question: `围绕 ${topic}，${s.slice(0, 26)}… 背后的关键机制是什么？`,
              card_hint: s.slice(0, 120),
            }));
          res = {
            score_hint: isNativeMobileShell() || (window.innerWidth || 1280) <= 860
              ? '已在手机离线完成关键词对照检查（连上电脑或配好手机直连模型，还能追问得更细）。'
              : '已完成本地关键词对照检查（配好大模型后能获得更细致的追问点拨）。',
            covered: [`已完成对 ${topic} 的自主口语复述（${userSpeech.length} 字）。`],
            missed,
            misconceptions: [
              {
                claim: '前提条件或反例边界可再收紧',
                follow_up_question: `如果把 ${topic} 里的一个核心前提去掉，你刚才讲的结论还成立吗？试着举个小反例看看。`,
              },
            ],
          };
        }

        btn.disabled = false;
        btn.textContent = '对照原文体检复述 →';
        outEl.classList.remove('hidden');
        outEl.style.gap = '10px';
        outEl.innerHTML = `
          ${res.score_hint ? `<div class="tiny" style="color:var(--accent-text);font-weight:500">${esc(res.score_hint)}</div>` : ''}
          ${
            Array.isArray(res.mastery_updates) && res.mastery_updates.length
              ? `<div class="media-feynman-mastery-banner">已记入主动复述验证证据：${res.mastery_updates
                  .map((u) => `#${esc(u.name)} (${Math.round(Number(u.mastery || 0) * 100)}%)`)
                  .join(' · ')}</div>`
              : ''
          }
          <div class="feynman-grid">
            <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
              <div style="font-size:12.5px;font-weight:600;color:var(--ok);margin-bottom:6px">已讲清 (${(res.covered || []).length})</div>
              <ul style="margin:0;padding-left:16px;font-size:12.5px;line-height:1.6">
                ${(res.covered || []).map((c) => `<li>${esc(c)}</li>`).join('') || '<li>可再展开核心定义</li>'}
              </ul>
            </div>

            <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
              <div style="font-size:12.5px;font-weight:600;color:var(--warn);margin-bottom:6px">遗漏要点 (${(res.missed || []).length})</div>
              <div style="display:grid;gap:6px">
                ${(res.missed || [])
                  .map(
                    (m, idx) => `<div style="font-size:12.5px;line-height:1.5;display:flex;justify-content:space-between;gap:6px;align-items:flex-start">
                      <span>${esc(m.point || m)}</span>
                      <button type="button" class="btn sm ghost" data-fn-draft="${idx}" style="flex:none">+ 入草稿卡</button>
                    </div>`
                  )
                  .join('') || '<div class="tiny">核心要点已基本覆盖</div>'}
              </div>
            </div>

            <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
              <div style="font-size:12.5px;font-weight:600;color:var(--err);margin-bottom:6px">需纠偏处（引导追问，不直出答案）</div>
              <div style="display:grid;gap:8px">
                ${(res.misconceptions || [])
                  .map(
                    (mc, idx) => `<div style="font-size:12.5px;line-height:1.55">
                      <div><b>待核对：</b>${esc(mc.claim || '')}</div>
                      <div style="color:var(--accent);margin-top:3px"><b>追问：</b>${esc(mc.follow_up_question || '')}</div>
                      <button type="button" class="btn sm" style="margin-top:5px" data-fn-chase="${idx}">进入费曼追问对话 →</button>
                    </div>`
                  )
                  .join('') || '<div class="tiny">未发现明显概念性偏差</div>'}
              </div>
            </div>
          </div>
        `;

        outEl.querySelectorAll('[data-fn-draft]').forEach((b) => {
          b.onclick = async () => {
            const m = (res.missed || [])[Number(b.dataset.fnDraft)];
            if (!m) return;
            const draftItem = {
              kind: 'card',
              title: String(m.card_question || m.point || topic).slice(0, 64),
              payload: { front: m.card_question || `请复述：${m.point}`, back: m.card_hint || '' },
              source_type: 'feynman',
              source_ref: topic,
            };
            try {
              await api.post('/api/learn/drafts', { items: [draftItem] });
            } catch {
              try {
                const prev = JSON.parse(localStorage.getItem('kw_study_drafts_v1') || '[]');
                prev.unshift({ id: `ldr_${Date.now().toString(36)}`, status: 'pending', created: new Date().toISOString(), ...draftItem });
                localStorage.setItem('kw_study_drafts_v1', JSON.stringify(prev));
              } catch {}
            }
            b.disabled = true;
            b.textContent = '已入草稿';
            toast('遗漏要点已加入待确认复习卡草稿箱', '✓');
          };
        });

        outEl.querySelectorAll('[data-fn-chase]').forEach((b) => {
          b.onclick = () => {
            const mc = (res.misconceptions || [])[Number(b.dataset.fnChase)];
            if (!mc) return;
            close();
            app?.chat?.createNewSession(
              'feynman',
              `我刚才在用费曼法复述 ${topic} 时说了：\n${userSpeech}\n\n其中“${mc.claim}”可能有偏差。请先别直接告诉我标准答案，顺着这个问题一步步引导我自己想明白：${mc.follow_up_question}`,
              `费曼追问 · ${topic}`
            );
          };
        });
      });
    },
  });
}

/* ==================== P2-1 音视频网课学习工作台控制器 ==================== */
export class MediaController {
  constructor(app) {
    this.app = app;
    this.root = document.getElementById('view-media');
    this.lessons = [];
    this.activeId = '';
    this.activeLesson = null;
    this.panelTab = 'transcript'; // transcript | notes | qa
    this.caps = null;
    this.qaHistory = [];
    this.activeSec = 0;
    this.splitCompanionOpen = false;
    this._splitRunning = false;
    this._splitRate = 1.0;
    this._splitTimer = null;
    this._splitCustomUrl = '';
    this._captureAudioController = null;
    this._lastStagedSummary = null;
    this._keyHandler = null;
    this._tagRegistry = [];
    this._lastSavedPlaybackSec = -1;
  }

  isDesktopProcessingUnavailable() {
    return Boolean(isMobileUnconfigured() || this.offline || this.caps?.desktop_processing_ready === false);
  }

  _isSafeHttpUrl(url) {
    const raw = String(url || '').trim();
    if (!raw) return false;
    try {
      const u = new URL(raw);
      if (u.protocol !== 'http:' && u.protocol !== 'https:') return false;
      if (typeof window !== 'undefined' && window.location && u.origin === window.location.origin) {
        return false;
      }
      const host = String(u.hostname || '')
        .toLowerCase()
        .replace(/^\[|\]$/g, '')
        .replace(/\.+$/, '');
      if (!host) return false;
      if (
        host === 'localhost' ||
        host.endsWith('.localhost') ||
        host === '0.0.0.0' ||
        host.startsWith('0.') ||
        host === '127.0.0.1' ||
        host.startsWith('127.') ||
        host === '::' ||
        host === '::1' ||
        /^[0:]+$/.test(host) ||
        /^[0:]+1$/.test(host) ||
        host.startsWith('::ffff:') ||
        /^(?:0*:){0,5}ffff:/i.test(host) ||
        /^::(?:[0-9a-f]{1,4}:[0-9a-f]{1,4}|(?:\d{1,3}\.){3}\d{1,3})$/i.test(host) ||
        /^10\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(host) ||
        /^100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}$/.test(host) ||
        /^172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}$/.test(host) ||
        /^192\.168\.\d{1,3}\.\d{1,3}$/.test(host) ||
        /^169\.254\.\d{1,3}\.\d{1,3}$/.test(host) ||
        /^fe[89ab][0-9a-f]:/i.test(host) ||
        /^f[cd][0-9a-f]{2}:/i.test(host)
      ) {
        return false;
      }
      return true;
    } catch {
      return false;
    }
  }

  _stopSplitStopwatch() {
    if (this._splitTimer) {
      clearInterval(this._splitTimer);
      this._splitTimer = null;
    }
    this._splitRunning = false;
  }

  _stopTabAudioCapture() {
    if (this._captureAudioController) {
      try {
        this._captureAudioController.stop();
      } catch {}
      this._captureAudioController = null;
    }
  }

  _persistPlaybackProgress(force = false) {
    const L = this.activeLesson;
    if (!L || this.offline || this.isDesktopProcessingUnavailable()) return;
    const sec = Math.max(0, Math.round(Number(this.activeSec || 0)));
    if (!force && Math.abs(sec - (this._lastSavedPlaybackSec || 0)) < 15) return;
    this._lastSavedPlaybackSec = sec;
    L.playback_sec = sec;
    api.patch(`/api/media/lessons/${encodeURIComponent(L.id)}/meta`, { playback_sec: sec }).catch(() => {});
  }

  hide() {
    if (this._keyHandler) {
      window.removeEventListener('keydown', this._keyHandler);
      this._keyHandler = null;
    }
    this._persistPlaybackProgress(true);
    this._stopSplitStopwatch();
    this._stopTabAudioCapture();
  }

  async show(focusLessonId = null) {
    const seq = (this._showSeq = (this._showSeq || 0) + 1);
    this.hide();
    try {
      const [caps, list, tagReg] = await Promise.all([
        api.get('/api/media/capabilities').catch(() => null),
        api.get('/api/media/lessons'),
        api.get('/api/graph/tags').catch(() => ({ tags: [] })),
      ]);
      if (seq !== this._showSeq) return;
      this.offline = false;
      this.caps = caps;
      this.lessons = Array.isArray(list) ? list : [];
      this._tagRegistry = Array.isArray(tagReg?.tags) ? tagReg.tags : [];
    } catch {
      this.offline = true;
      const bundle = await getSyncedBundle().catch(() => null);
      if (seq !== this._showSeq) return;
      this.lessons = Array.isArray(bundle?.media_lessons) ? bundle.media_lessons : [];
      this.caps = {
        ffmpeg: false,
        whisper: false,
        yt_dlp: false,
        local_asr: false,
        desktop_processing_ready: false,
        range_streaming: false,
        public_subtitle_extract: false,
        split_screen_companion: true,
        note: isNativeMobileShell() || (window.innerWidth || 1280) <= 860
          ? '手机尚未配对电脑：可浏览已同步的网课字幕与笔记，配对电脑后即可导入与处理本地音视频。'
          : '本机后台服务暂未响应：当前可浏览已缓存的网课字幕、时间戳笔记与脑图，服务恢复后即可导入本机音视频。',
      };
    }

    const pickId = focusLessonId || this.activeId || this.lessons[0]?.id || '';
    if (pickId) {
      const changed = pickId !== this.activeId;
      this.activeId = pickId;
      this.activeLesson = this.lessons.find((x) => x.id === pickId) || null;
      if (!this.offline && this.activeId) {
        const fetched = await api.get(`/api/media/lessons/${encodeURIComponent(this.activeId)}`).catch(() => this.activeLesson);
        if (seq !== this._showSeq) return;
        this.activeLesson = fetched;
      }
      if (changed) {
        this.activeSec = Math.max(0, Number(this.activeLesson?.playback_sec || 0));
        this._lastSavedPlaybackSec = Math.round(this.activeSec);
        this.qaHistory = Array.isArray(this.activeLesson?.qa_history) ? [...this.activeLesson.qa_history] : [];
        this._lastStagedSummary = null;
        this._splitCustomUrl = '';
        this.splitCompanionOpen = this.activeLesson?.source_type === 'split_companion';
      } else if (Array.isArray(this.activeLesson?.qa_history)) {
        this.qaHistory = [...this.activeLesson.qa_history];
      }
    } else {
      this.activeLesson = null;
      this.qaHistory = [];
      this.splitCompanionOpen = false;
    }
    if (seq !== this._showSeq) return;
    if (this.app?.currentView && this.app.currentView !== 'media') return;
    this.render();
  }

  _updateActiveTimestampUI(sec) {
    const clean = Math.max(0, Number(sec) || 0);
    this.activeSec = clean;
    const ts = fmtTs(clean);
    const lbl = this.root?.querySelector('#mediaActiveTsLbl');
    if (lbl) lbl.textContent = ts;
    const splitTsInp = this.root?.querySelector('#splitCueTsInp');
    if (splitTsInp && document.activeElement !== splitTsInp) {
      splitTsInp.value = ts;
    }
    this.root?.querySelectorAll('.media-seg-row[data-jump-sec]').forEach((row) => {
      const rowSec = Number(row.dataset.jumpSec || 0);
      row.classList.toggle('is-active-cue', Math.abs(rowSec - clean) <= 1.5);
    });
  }

  _seekPlayer(sec) {
    const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
    const cleanSec = Math.max(0, Number(sec) || 0);
    this._updateActiveTimestampUI(cleanSec);
    const player = this.root?.querySelector('#mediaPlayerEl');
    if (player && Number.isFinite(cleanSec)) {
      player.currentTime = cleanSec;
      player.play?.().catch(() => {});
      toast(isMob ? `已跳到 ${fmtTs(cleanSec)}` : `已跳转至 [${fmtTs(cleanSec)}]`, '✓', 1500);
    } else {
      toast(
        isMob
          ? `已定位到 ${fmtTs(cleanSec)}（可点击卡点提问）`
          : `已定位进度 [${fmtTs(cleanSec)}]`,
        '✓',
        1800
      );
    }
  }

  _desktopBtnAttrs(desktopUnavailable, normalTitle = '') {
    const hint = '需先配对电脑端处理音视频导入与转写（前往“设置 → 同步与状态”扫码配对）';
    const titleVal = desktopUnavailable ? hint : normalTitle;
    const titleAttr = titleVal ? ` title="${esc(titleVal)}"` : '';
    return desktopUnavailable
      ? `data-desktop-required="1" disabled aria-disabled="true"${titleAttr}`
      : `data-desktop-required="1"${titleAttr}`;
  }

  _requireDesktopPaired() {
    if (!this.isDesktopProcessingUnavailable()) return true;
    toast('手机未配对电脑：请先在“设置 → 同步与状态”配对电脑端处理', '△', 3600);
    return false;
  }

  _renderCapabilitiesStrip() {
    return '';
  }

  _buildRightPanelHTML(L, desktopUnavailable) {
    const rightActionHTML =
      this.panelTab === 'transcript'
        ? `<button type="button" class="btn sm ghost" id="btnUploadSubtitle" ${this._desktopBtnAttrs(desktopUnavailable, '为本课补传或替换 .srt/.vtt 字幕')}>+ 补传字幕</button>`
        : this.panelTab === 'qa' && this.qaHistory.length
        ? `<button type="button" class="btn sm ghost danger" id="btnClearMediaQa" ${this._desktopBtnAttrs(desktopUnavailable)}>清空问答</button>`
        : '';

    return `
      <div class="media-work-head">
        <div class="kw-underline-tabs" id="mediaWorkTabSeg">
          <button type="button" class="kw-utab ${this.panelTab === 'transcript' ? 'on' : ''}" data-mtab="transcript">逐字字幕 <span class="kw-utab-cnt">${(L.transcript || []).length}</span></button>
          <button type="button" class="kw-utab ${this.panelTab === 'notes' ? 'on' : ''}" data-mtab="notes">随堂笔记与脑图</button>
          <button type="button" class="kw-utab ${this.panelTab === 'qa' ? 'on' : ''}" data-mtab="qa">卡点问答 <span class="kw-utab-cnt">${this.qaHistory.length}</span></button>
        </div>
        ${rightActionHTML ? `<div class="media-work-head-acts">${rightActionHTML}</div>` : ''}
      </div>

      ${
        this.panelTab === 'transcript'
          ? `<div id="mediaTranscriptList" data-edge-fade="y" style="display:grid;gap:6px;max-height:540px;overflow:auto">
              ${
                (L.transcript || []).length
                  ? L.transcript
                      .map(
                        (seg) => `<div class="media-seg-row ${Math.abs(Number(seg.start || 0) - this.activeSec) <= 1.5 ? 'is-active-cue' : ''}" data-jump-sec="${Number(seg.start || 0)}">
                          <span class="media-ts-chip mono">${esc(seg.ts || fmtTs(seg.start))}</span>
                          <span style="font-size:13px;line-height:1.55;flex:1">${esc(seg.text || '')}</span>
                          <button type="button" class="btn sm ghost media-cue-stuck-btn" data-stuck-sec="${Number(seg.start || 0)}" data-stuck-text="${esc(String(seg.text || '').slice(0, 48))}" ${this._desktopBtnAttrs(desktopUnavailable && !hasConfiguredDirectModel(), `将 ${seg.ts || fmtTs(seg.start)} 填入卡点提问框`)}>卡点</button>
                        </div>`
                      )
                      .join('')
                  : `<div class="tiny" style="padding:18px;text-align:center">暂无字幕，可点击右上角补传字幕或开启实时听写。</div>`
              }
            </div>`
          : this.panelTab === 'notes'
          ? `<div style="display:grid;gap:12px">
              <div class="prose" id="mediaNotesRender" data-linkify-ts="1">${renderMarkdown(L.notes_markdown || '')}</div>
              ${
                L.mindmap_mermaid
                  ? `<div>
                      <div class="tiny" style="margin-bottom:6px;font-weight:600">课程知识脑图</div>
                      <div id="mediaMindmapRender">${renderMarkdown(`\`\`\`mermaid\n${L.mindmap_mermaid}\n\`\`\``)}</div>
                    </div>`
                  : ''
              }
            </div>`
          : `<div style="display:grid;gap:10px">
              <div class="tiny">当前时间点 <span class="media-ts-chip mono">[${esc(fmtTs(this.activeSec))}]</span></div>
              <div class="media-qa-input-row">
                <input class="input" id="mediaQaInp" value="${esc(this._qaDraftText || '')}" placeholder="写下卡壳的地方，或点字幕右侧「卡点」填入时间戳…" style="flex:1;min-width:160px" ${this._qaGenerating ? 'disabled' : ''}>
                <button type="button" class="btn sm voice-btn" id="btnMediaQaVoice" title="语音提问" ${this._qaGenerating ? 'disabled' : ''}>语音</button>
                <button type="button" class="btn sm accent" id="btnMediaQaSend" ${this._qaGenerating ? 'disabled' : this._desktopBtnAttrs(desktopUnavailable && !hasConfiguredDirectModel())}>${this._qaGenerating ? '精讲中…' : '卡点精讲'}</button>
              </div>
              <div id="mediaQaList" data-edge-fade="y" style="display:grid;gap:8px;max-height:460px;overflow:auto">
                ${
                  this._qaGenerating
                    ? `<div class="card media-qa-card" style="padding:10px 12px;background:var(--bg-subtle);border-color:var(--accent)">
                        <div class="tiny" style="color:var(--accent);font-weight:600">正在结合 [${esc(fmtTs(this.activeSec))}] 前后讲稿生成卡点精讲…</div>
                      </div>`
                    : ''
                }
                ${this.qaHistory
                  .map(
                    (qa) => {
                      const cleanMeta = String(qa.meta || '').replace(/\s*·?\s*模板\s*T\d+\b/gi, '').trim();
                      return `<div class="card media-qa-card" style="padding:10px 12px;background:var(--bg-subtle)">
                      <div class="row-between" style="gap:6px;margin-bottom:6px;flex-wrap:wrap">
                        <div style="font-size:13px;font-weight:600">问：${esc(qa.q)}</div>
                        ${
                          cleanMeta
                            ? `<span class="tiny mono media-qa-meta">${esc(cleanMeta)}</span>`
                            : ''
                        }
                      </div>
                      <div class="prose" data-linkify-ts="1" style="font-size:13px">${renderMarkdown(qa.a || '')}</div>
                    </div>`;
                    }
                  )
                  .join('') || (this._qaGenerating ? '' : `<div class="tiny" style="padding:12px">点击播放器“卡点提问”或字幕右侧“卡点”，即可围绕当前片段精讲。</div>`)}
              </div>
            </div>`
      }
    `;
  }

  _linkifyMountedTimestamps(scopeEl) {
    if (!scopeEl) return;
    scopeEl.querySelectorAll('[data-linkify-ts]').forEach((el) => {
      linkifyTimestampsInDOM(el);
    });
  }

  _renderRightPanel(tabDir = 0) {
    const L = this.activeLesson;
    const workCol = this.root?.querySelector('#mediaWorkCol');
    if (!L || !workCol) {
      this.render();
      return;
    }
    workCol.innerHTML = this._buildRightPanelHTML(L, this.isDesktopProcessingUnavailable());
    enhanceSelects(workCol);
    hydrateInteractiveBlocks(workCol, { onOpenNote: (t) => this.app.openNoteByTitle(t) });
    this._linkifyMountedTimestamps(workCol);
    this._bindRightPanelEvents(workCol, L);
    if (tabDir) {
      const pane = workCol.querySelector('.media-work-head')?.nextElementSibling;
      if (pane) animateTabStageSwap(pane, tabDir);
    }
  }

  _bindRightPanelEvents(scopeEl, L) {
    const MEDIA_TAB_ORDER = ['transcript', 'notes', 'qa'];
    scopeEl.querySelector('#mediaWorkTabSeg')?.addEventListener('click', (e) => {
      const b = e.target.closest('[data-mtab]');
      if (!b || b.dataset.mtab === this.panelTab) return;
      const prevIdx = MEDIA_TAB_ORDER.indexOf(this.panelTab);
      const nextIdx = MEDIA_TAB_ORDER.indexOf(b.dataset.mtab);
      const dir = prevIdx >= 0 && nextIdx >= 0 ? (nextIdx > prevIdx ? 1 : -1) : 1;
      this.panelTab = b.dataset.mtab;
      this._renderRightPanel(dir);
    });
    scopeEl.querySelectorAll('[data-jump-sec]').forEach((el) => {
      el.addEventListener('click', (e) => {
        if (e.target.closest('[data-stuck-sec]')) return;
        this._seekPlayer(Number(el.dataset.jumpSec || 0));
      });
    });
    scopeEl.querySelectorAll('[data-stuck-sec]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const targetSec = Math.max(0, Number(btn.dataset.stuckSec || 0));
        const cueText = String(btn.dataset.stuckText || '').trim();
        this._seekPlayer(targetSec);
        this._updateActiveTimestampUI(targetSec);
        const tsLbl = fmtTs(targetSec);
        this._qaDraftText = cueText
          ? `围绕 [${tsLbl}]「${cueText.slice(0, 26)}${cueText.length > 26 ? '…' : ''}」，这里没太听懂：`
          : `围绕 [${tsLbl}] 这段讲稿，请帮我讲清关键推导和易错点：`;
        this.panelTab = 'qa';
        this._renderRightPanel(1);
        requestAnimationFrame(() => {
          const inp = this.root?.querySelector('#mediaQaInp');
          if (inp) {
            inp.focus();
            const len = inp.value.length;
            try {
              inp.setSelectionRange(len, len);
            } catch {}
          }
        });
      });
    });

    scopeEl.querySelector('#btnUploadSubtitle')?.addEventListener('click', () => {
      if (!this._requireDesktopPaired()) return;
      this.openSubtitleAttachModal(L);
    });
    scopeEl.querySelector('#btnClearMediaQa')?.addEventListener('click', async () => {
      if (!this._requireDesktopPaired()) return;
      try {
        await api.del(`/api/media/lessons/${encodeURIComponent(L.id)}/qa`);
        this.qaHistory = [];
        L.qa_history = [];
        toast('已清空本课问答记录', '×');
        this._renderRightPanel();
      } catch (e) {
        toast(e.message || '清空失败', '✕');
      }
    });
    const qaInp = scopeEl.querySelector('#mediaQaInp');
    const qaVoiceBtn = scopeEl.querySelector('#btnMediaQaVoice');
    qaVoiceBtn?.addEventListener('click', () => {
      toggleLiveVoiceDictation({ buttonEl: qaVoiceBtn, targetInputEl: qaInp, hotwords: L.title });
    });

    const sendQa = async () => {
      if (this._qaGenerating) return;
      const q = (qaInp?.value || '').trim();
      this._qaDraftText = '';
      if (qaInp) qaInp.value = '';
      await this._runStuckPointAsk({ sec: null, question: q, stuckPoint: true });
    };
    qaInp?.addEventListener('input', () => {
      this._qaDraftText = qaInp.value || '';
    });
    scopeEl.querySelector('#btnMediaQaSend')?.addEventListener('click', sendQa);
    qaInp?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        sendQa();
      }
    });
  }

  render() {
    const L = this.activeLesson;
    const prevScrollTop = this.root.querySelector('.scroll-page')?.scrollTop || 0;
    const isNativeShell = isNativeMobileShell() || Boolean(typeof window !== 'undefined' && window.KnowWeaveNative);
    const isMob = isNativeShell || (window.innerWidth || 1280) <= 860;
    const desktopUnavailable = this.isDesktopProcessingUnavailable();
    const base = getApiBase() || '';
    const streamSrc = L && L.has_media_file && !this.offline ? `${base}/api/media/stream/${encodeURIComponent(L.id)}` : '';
    const effectiveUrl = (this._splitCustomUrl || L?.source_url || '').trim();
    const hasSafeUrl = this._isSafeHttpUrl(effectiveUrl);

    this.root.innerHTML = `
      <div class="kw-page-topbar kw-media-topbar">
        <div class="kw-page-topbar-left" data-edge-fade="x">
          <button type="button" class="icon-btn mobile-bar kw-mob-menu-btn kw-mob-circle-btn" id="btnMediaMobNav" data-open-mob-nav="1" title="打开导航菜单" aria-label="打开导航菜单">${ICONS.menu}</button>
          <span class="kw-page-title">网课伴学</span>
          ${
            this.lessons.length
              ? `<div class="kw-underline-tabs hide-on-mobile" role="tablist">
                  ${this.lessons
                    .map(
                      (item) => `<button type="button" class="kw-utab ${item.id === L?.id ? 'on' : ''}" data-pick-lesson="${esc(item.id)}">${esc(item.title)}</button>`
                    )
                    .join('')}
                </div>`
              : ''
          }
        </div>
        <div class="kw-page-topbar-right">
          <button type="button" class="btn sm ${L ? '' : 'primary'}" id="btnMediaImportModal" ${this._desktopBtnAttrs(desktopUnavailable)}>${ICONS.plus}<span>${isMob ? (desktopUnavailable ? '配对' : '导入') : '导入课程'}</span></button>
        </div>
      </div>
      ${
        this.lessons.length
          ? `<div class="kw-media-mob-lessons mobile-bar" data-edge-fade="x" role="tablist">
              ${this.lessons
                .map(
                  (item) => `<button type="button" class="kw-utab ${item.id === L?.id ? 'on' : ''}" data-pick-lesson="${esc(item.id)}">${esc(item.title)}</button>`
                )
                .join('')}
            </div>`
          : ''
      }

      <div class="scroll-page kw-media-page" id="mediaDropZone" data-edge-fade="y">
        <div class="page-wrap" style="max-width:1240px">
          ${
            desktopUnavailable
              ? `<div class="card media-pair-banner" id="mediaUnpairedBanner">
                  <div class="media-pair-banner-text">
                    <b>手机尚未配对电脑端</b>
                    <div class="tiny">依赖电脑处理的本地音视频导入、流式播放与 AI 提炼已暂时灰置；你仍可浏览已同步的课程字幕与笔记，配对同一网络电脑后即可启用完整导入能力。</div>
                  </div>
                  <button type="button" class="btn sm" id="btnMediaGoPair">去配对电脑 →</button>
                </div>`
              : ''
          }
          ${this._renderCapabilitiesStrip()}
          ${
            !L
              ? `<div class="card media-empty-drop kw-media-empty-card">
                  <h2 class="kw-media-empty-title">边看网课，边记笔记与提问</h2>
                  <div class="kw-media-flow-steps">
                    <div class="kw-media-step">
                      <span class="kw-media-step-num mono">01</span>
                      <div class="kw-media-step-txt"><b>导入课程</b><span class="tiny">本地音视频、字幕或网课链接</span></div>
                    </div>
                    <div class="kw-media-step">
                      <span class="kw-media-step-num mono">02</span>
                      <div class="kw-media-step-txt"><b>边看边记</b><span class="tiny">点击字幕跳秒，随手记时间戳笔记</span></div>
                    </div>
                    <div class="kw-media-step">
                      <span class="kw-media-step-num mono">03</span>
                      <div class="kw-media-step-txt"><b>卡点伴学</b><span class="tiny">随时针对当前片段提问或口语复述</span></div>
                    </div>
                  </div>
                  <div class="kw-media-empty-acts">
                    <button type="button" class="btn primary" id="btnMediaEmptyImport" ${this._desktopBtnAttrs(desktopUnavailable)}>+ 导入第一堂课</button>
                    <button type="button" class="btn" id="btnMediaTrySample" ${this._desktopBtnAttrs(desktopUnavailable)}>体验示例课</button>
                  </div>
                </div>`
              : `<div class="media-layout">
                  <!-- 左：播放器 / 分屏伴学 + 对称操作栅格 + 章节/截帧 -->
                  <div class="media-player-col">
                    <div class="card media-player-card">
                      <div class="media-card-head">
                        <div class="media-card-title-wrap">
                          <b class="media-card-title">${esc(L.title)}</b>
                          ${L.progress_pct > 0 ? `<span class="chip mono">${L.progress_pct}%</span>` : ''}
                        </div>
                        <div class="media-card-head-acts">
                          ${L.notes_path ? `<button type="button" class="btn sm" id="btnOpenLessonVaultNote" title="打开已批准入库的正式课程笔记">打开笔记</button>` : ''}
                          <button type="button" class="btn sm accent" id="btnGenLessonPack" ${this._desktopBtnAttrs(desktopUnavailable)}>提炼入草稿箱</button>
                          <button type="button" class="btn sm ghost danger" id="btnDelLesson" ${this._desktopBtnAttrs(desktopUnavailable)}>删除</button>
                        </div>
                      </div>
                      <div class="media-tag-bar" id="mediaTagBar">
                        <span class="tiny" style="flex:none">知识 #Tag：</span>
                        ${(L.tags || [])
                          .map(
                            (tg) => `<span class="kw-note-tag-chip"><span>#${esc(tg)}</span><button type="button" class="kw-note-tag-rm" data-remove-lesson-tag="${esc(tg)}" title="移除标签 #${esc(tg)}" aria-label="移除标签 #${esc(tg)}">×</button></span>`
                          )
                          .join('')}
                        <input type="text" class="input kw-note-tag-input" id="mediaTagInput" list="kwMediaTagDatalist" placeholder="+ 绑定或造新 #Tag（回车）" autocomplete="off" aria-label="绑定课程知识点 Tag" ${this._desktopBtnAttrs(desktopUnavailable)}>
                        <datalist id="kwMediaTagDatalist">
                          ${(this._tagRegistry || []).slice(0, 60).map((t) => `<option value="${esc(t.tag || t.name || '')}"></option>`).join('')}
                        </datalist>
                      </div>
                      ${
                        this._lastStagedSummary
                          ? `<div class="media-draft-banner" id="mediaDraftStagedBanner">
                              <span>已将 <b>${this._lastStagedSummary.notes}</b> 篇随堂笔记与 <b>${this._lastStagedSummary.questions}</b> 道随堂题送入草稿箱待本人审核（批准前不会写入正式笔记库或题库）。</span>
                              <button type="button" class="btn sm accent" id="btnOpenMediaDraftsBox">前往草稿箱审核 →</button>
                            </div>`
                          : ''
                      }
                      ${
                        streamSrc && !this.splitCompanionOpen
                          ? L.source_type === 'local_audio'
                            ? `<audio id="mediaPlayerEl" class="media-audio-el" controls src="${esc(streamSrc)}"></audio>`
                            : `<video id="mediaPlayerEl" class="media-video-el" controls playsinline src="${esc(streamSrc)}"></video>`
                          : this.splitCompanionOpen
                          ? `<div class="media-split-box" id="mediaSplitCompanionBox">
                              <div class="media-split-head">
                                <span class="tiny" style="font-weight:600">合规分屏伴学工作台</span>
                                <div class="media-split-url-row">
                                  <input class="input" id="splitCompanionUrlInp" placeholder="输入受保护课程原网页 https://..." value="${esc(effectiveUrl)}" style="flex:1;min-width:140px;font-size:12.5px">
                                  <button type="button" class="btn sm" id="btnSplitLoadUrl">载入分屏</button>
                                  ${hasSafeUrl ? `<a class="btn sm ghost" id="btnSplitOpenExternal" href="${esc(effectiveUrl)}" target="_blank" rel="noopener noreferrer">新窗口打开 ↗</a>` : ''}
                                </div>
                              </div>
                              ${
                                hasSafeUrl
                                  ? isNativeShell
                                    ? `<div class="media-split-frame-wrap" id="mediaSplitNativeExternalCard">
                                        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:12px;border:1px solid var(--line);border-radius:var(--radius-sm);background:var(--bg-elev)">
                                          <div style="min-width:0;flex:1">
                                            <div style="font-size:13px;font-weight:600">${getUiLang() === 'en' ? 'Isolated Mode: Open Course in System Browser' : '安全隔离：请在系统浏览器打开课程网页'}</div>
                                            <div class="tiny" style="margin-top:3px">${getUiLang() === 'en' ? 'Third-party web embeds are disabled in the native mobile shell to isolate device credentials; open externally while keeping live dictation and timestamp notes here.' : '移动端原生壳禁用页内第三方网页嵌入以隔离本机密钥桥接；点右侧按钮可在系统浏览器并排观看，同时在此继续实时听写与时间戳记笔记。'}</div>
                                          </div>
                                          <a class="btn sm" id="btnSplitOpenExternalNative" href="${esc(effectiveUrl)}" target="_blank" rel="noopener noreferrer">${getUiLang() === 'en' ? 'Open in Browser ↗' : '系统浏览器打开 ↗'}</a>
                                        </div>
                                      </div>`
                                    : `<div class="media-split-frame-wrap">
                                        <iframe id="mediaSplitWebFrame" class="media-split-iframe" src="${esc(effectiveUrl)}" sandbox="allow-scripts allow-same-origin allow-forms allow-popups" referrerpolicy="no-referrer" title="原网页分屏伴学"></iframe>
                                        <div class="tiny media-split-hint">若原商业网课通过 X-Frame-Options 禁止页内嵌入，请点右上“新窗口打开 ↗”并排播放，并同步下方倍速与时间戳（零破解、零盗源）。</div>
                                      </div>`
                                  : `<div class="tiny media-split-placeholder">${
                                      isNativeShell
                                        ? getUiLang() === 'en'
                                          ? 'Enter a course webpage URL to open safely in your system browser while taking live dictation and timestamped notes here.'
                                          : '填入商业或公开课程网页地址后可通过系统浏览器安全并排观看；同时可使用下方倍速计时器与实时听写/手动速记，持续积累带时间戳讲稿。'
                                        : '填入商业或公开课程网页地址即可在内置分屏中对照观看；同时可使用下方倍速计时器、标签页音频捕获或实时听写，持续积累带时间戳讲稿。'
                                    }</div>`
                              }
                              <div class="media-live-dictation" id="mediaLiveDictationPanel">
                                <div class="media-live-dictation-bar">
                                  <button type="button" class="btn sm ${this._splitRunning ? 'accent' : ''}" id="btnSplitTimerToggle">${this._splitRunning ? '暂停计时' : '开始伴学计时'}</button>
                                  <button type="button" class="btn sm ghost mono" id="btnSplitBack15" title="时间戳回退 15 秒">-15s</button>
                                  <input class="input mono" id="splitCueTsInp" value="${esc(fmtTs(this.activeSec))}" aria-label="当前时间戳" style="width:78px;text-align:center">
                                  <button type="button" class="btn sm ghost mono" id="btnSplitFwd15" title="时间戳前进 15 秒">+15s</button>
                                  <select class="input mono" id="splitRateSel" aria-label="伴学计时倍速" style="width:78px;padding:0 6px">
                                    ${[0.75, 1.0, 1.25, 1.5, 2.0]
                                      .map((r) => `<option value="${r}" ${Math.abs((this._splitRate || 1.0) - r) < 0.01 ? 'selected' : ''}>${r}×</option>`)
                                      .join('')}
                                  </select>
                                </div>
                                <div class="media-split-capture-row">
                                  <button type="button" class="btn sm voice-btn" id="btnSplitLiveVoice" title="使用浏览器 Web Speech API 麦克风实时听写">麦克风实时听写</button>
                                  ${
                                    !isNativeShell && typeof navigator !== 'undefined' && navigator.mediaDevices?.getDisplayMedia
                                      ? `<button type="button" class="btn sm voice-btn" id="btnSplitCaptureAudio" ${this._desktopBtnAttrs(desktopUnavailable, '合规共享网课标签页音频，停止后送本机 Whisper 转写为文字')}>捕获课程音频</button>`
                                      : `<button type="button" class="btn sm" id="btnSplitUploadSub" ${this._desktopBtnAttrs(desktopUnavailable)}>导入外部字幕</button>`
                                  }
                                </div>
                                <div class="media-live-dictation-input">
                                  <textarea class="textarea" id="splitTranscriptInp" rows="2" placeholder="听写或音频转写文字会落在这里，也可直接手动速记讲师要点后追加至时间轴…"></textarea>
                                  <div class="media-live-dictation-foot">
                                    <button type="button" class="btn sm accent" id="btnAppendTranscriptCue" ${this._desktopBtnAttrs(desktopUnavailable)}>追加时间戳讲稿</button>
                                  </div>
                                </div>
                              </div>
                            </div>`
                          : `<div class="media-mode-banner">
                              <div style="font-size:13.5px;font-weight:600;color:var(--ink)">${L.source_url ? `在线课程：${esc(L.source_url)}` : '字幕与讲稿精学模式'}</div>
                              <div class="tiny" style="margin-top:4px">${
                                this.offline
                                  ? '已从电脑同步字幕、章节与时间戳笔记。'
                                  : isMob
                                  ? '点击下方字幕行定位进度，随时发起“卡点提问”，或开启“分屏伴学与听写”边看边记。'
                                  : '点击右侧字幕行定位进度，随时发起“卡点提问”，或开启“分屏伴学与听写”边看边记。'
                              }</div>
                            </div>`
                      }

                      ${(() => {
                        const showLocalVideoPair = Boolean(streamSrc && L.source_type !== 'local_audio' && !this.splitCompanionOpen);
                        const showLocalAudioPair = Boolean(streamSrc && L.source_type === 'local_audio' && !this.splitCompanionOpen);
                        const isThreeCols = showLocalVideoPair || showLocalAudioPair;
                        const whisperReady = Boolean(this.caps?.whisper);
                        const autoTip = whisperReady
                          ? '调用本机 ffmpeg + Whisper CLI 为本地音视频自动生成带时间戳字幕'
                          : '本机未检测到 Whisper CLI（安装 whisper 后即可一键生成时间轴字幕）';
                        return `<div class="media-action-stack">
                          <button type="button" class="btn primary" id="btnStuckPointAsk" ${this._desktopBtnAttrs(desktopUnavailable)}>卡点提问 [<span id="mediaActiveTsLbl" class="mono">${esc(fmtTs(this.activeSec))}</span>]</button>
                          <div class="media-action-grid is-cols-3">
                            <button type="button" class="btn sm" id="btnPressNNote" ${this._desktopBtnAttrs(desktopUnavailable, isMob ? '记下当前时间点笔记' : '快捷键 N：插入当前时间戳笔记')}>${isMob ? '记时间点' : '时间戳笔记 (N)'}</button>
                            <button type="button" class="btn sm ${this.splitCompanionOpen ? 'on' : ''}" id="btnToggleSplitCompanion">${this.splitCompanionOpen ? '收起分屏伴学' : '分屏伴学 / 听写'}</button>
                            <button type="button" class="btn sm" id="btnLessonFeynman">费曼口语复述</button>
                            ${showLocalVideoPair ? `<button type="button" class="btn sm" id="btnCaptureSlide">截取课件帧</button>` : ''}
                            ${showLocalAudioPair ? `<button type="button" class="btn sm" id="btnUploadSubtitleAction" ${this._desktopBtnAttrs(desktopUnavailable)}>补传字幕</button>` : ''}
                            ${isThreeCols ? `<button type="button" class="btn sm" id="btnAutoTranscribe" ${this._desktopBtnAttrs(desktopUnavailable || !whisperReady, autoTip)}>自动生成字幕</button>` : ''}
                          </div>
                        </div>`;
                      })()}

                      <div id="quickTsNoteBar" class="kw-u-flex media-quick-note-bar hidden">
                        <span class="chip accent mono" id="quickTsNoteLbl">[${esc(fmtTs(this.activeSec))}]</span>
                        <input class="input" id="quickTsNoteInp" placeholder="记下这一秒的关键理解（回车保存）…" style="flex:1">
                        <button type="button" class="btn sm accent" id="btnSaveQuickTsNote">保存</button>
                      </div>
                    </div>

                    ${
                      (L.chapters || []).length
                        ? `<div class="card" style="padding:14px 16px">
                            <div class="row-between" style="margin-bottom:8px">
                              <b style="font-size:13.5px">章节概览</b>
                              <span class="tiny mono">${(L.completed_chapters || []).length}/${L.chapters.length} 已完成</span>
                            </div>
                            <div style="display:grid;gap:6px">
                              ${L.chapters
                                .map((ch, idx) => {
                                  const isDone = (L.completed_chapters || []).includes(idx);
                                  return `<div class="media-chapter-row ${isDone ? 'is-done' : ''}">
                                    <input type="checkbox" class="media-chapter-chk" data-toggle-chapter="${idx}" ${isDone ? 'checked' : ''} aria-label="标记章节完成">
                                    <div class="media-chapter-main" data-jump-sec="${Number(ch.start || 0)}">
                                      <span class="media-ts-chip mono">${esc(ch.ts || fmtTs(ch.start))}</span>
                                      <div style="min-width:0;flex:1">
                                        <div style="font-size:13px;font-weight:600">${esc(ch.title || '')}</div>
                                        <div class="tiny">${esc(ch.summary || '')}</div>
                                      </div>
                                    </div>
                                  </div>`;
                                })
                                .join('')}
                            </div>
                          </div>`
                        : ''
                    }

                    ${
                      (L.slides || []).length
                        ? `<div class="card" style="padding:14px 16px">
                            <b style="font-size:13.5px;display:block;margin-bottom:8px">课件截帧 (${L.slides.length})</b>
                            <div class="media-slide-grid">
                              ${L.slides
                                .map(
                                  (sl) => `<div class="media-slide-card">
                                    ${sl.image_data_url ? `<img class="media-slide-thumb" src="${esc(sl.image_data_url)}" alt="${esc(sl.caption)}" data-jump-sec="${Number(sl.sec || 0)}">` : ''}
                                    <div class="media-slide-foot">
                                      <span class="tiny mono" data-jump-sec="${Number(sl.sec || 0)}" style="cursor:pointer">${esc(sl.ts)}</span>
                                      <button type="button" class="btn sm ghost" data-ask-slide="${esc(sl.id || '')}" data-ask-slide-sec="${Number(sl.sec || 0)}" ${this._desktopBtnAttrs(desktopUnavailable, '将此板书截图与前后讲稿一并发送给多模态导师精讲')}>AI 看图精讲</button>
                                    </div>
                                    <div class="tiny" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${esc(sl.caption || '')}">${esc(sl.caption || '')}</div>
                                  </div>`
                                )
                                .join('')}
                            </div>
                          </div>`
                        : ''
                    }
                  </div>

                  <!-- 右：逐字字幕 / 随堂笔记与脑图 / 卡点与课内问答 -->
                  <div class="card media-work-col" id="mediaWorkCol">
                    ${this._buildRightPanelHTML(L, desktopUnavailable)}
                  </div>
                </div>`
          }
        </div>
      </div>
    `;

    hydrateInteractiveBlocks(this.root, { onOpenNote: (t) => this.app.openNoteByTitle(t) });
    this._linkifyMountedTimestamps(this.root);
    enhanceSelects(this.root);
    if (prevScrollTop > 0) {
      const nextScroller = this.root.querySelector('.scroll-page');
      if (nextScroller) nextScroller.scrollTop = prevScrollTop;
    }
    if (!this.app?.currentView || this.app.currentView === 'media') {
      this.bindEvents();
    }
  }

  async _runStuckPointAsk({ sec = null, question = '', stuckPoint = true, slideId = '' } = {}) {
    const L = this.activeLesson;
    if (!L) return;
    const useDirectMobile = !isDesktopConnected() && hasConfiguredDirectModel();
    if (!useDirectMobile && !this._requireDesktopPaired()) return;
    const player = this.root?.querySelector('#mediaPlayerEl');
    const targetSec = sec !== null ? Math.max(0, Number(sec) || 0) : (player ? Number(player.currentTime || this.activeSec || 0) : Number(this.activeSec || 0));
    this._updateActiveTimestampUI(targetSec);
    if (player && !player.paused) player.pause();

    const cleanQ = String(question || '').trim();
    const displayQ = cleanQ || `我在 [${fmtTs(targetSec)}] 这里卡住了，请结合前后讲稿讲透`;
    this._qaGenerating = true;
    this.panelTab = 'qa';
    this._renderRightPanel();
    try {
      if (useDirectMobile) {
        const segs = (L.transcript || []).filter((s) => Math.abs(Number(s.start || 0) - targetSec) <= 45);
        const contextTxt = segs.map((s) => `[${s.ts || fmtTs(s.start)}] ${s.text || ''}`).join('\n') || String(L.notes_markdown || '').slice(0, 1500);
        const { json, text } = await completeDirectJsonTurn({
          systemPrompt: '你是知络网课伴学导师。请结合课程标题和锚点前后的字幕片段，用清晰直白、循序渐进的 Markdown 讲透学习者卡壳之处，并点出最易错的边界。严格返回 JSON：{"answer":"Markdown 精讲正文"}。',
          userPrompt: `课程：《${L.title}》\n锚点时间：[${fmtTs(targetSec)}]\n学习者提问：${displayQ}\n\n前后字幕片段：\n${contextTxt.slice(0, 3200)}`,
          maxTokens: 2000,
        });
        const ansMd = String(json?.answer || text || '').trim() || '请稍后重试卡点精讲。';
        const meta = `锚点 [${fmtTs(targetSec)}] · 携带前后 ${segs.length} 段`;
        this.qaHistory.unshift({ q: displayQ, a: ansMd, meta });
        L.qa_history = this.qaHistory;
      } else {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/ask`, {
          question: cleanQ,
          current_sec: targetSec,
          stuck_point: Boolean(stuckPoint),
          window_sec: 45,
          slide_id: String(slideId || ''),
          include_slide_images: true,
        });
        if (Array.isArray(res.qa_history)) {
          this.qaHistory = res.qa_history;
          L.qa_history = res.qa_history;
        } else {
          const winSegs = res.context_window?.segments?.length || 0;
          const visTxt = res.used_vision_slides ? ` · 识图 ${res.used_vision_slides} 帧` : '';
          const meta = `锚点 [${res.anchor_ts || fmtTs(targetSec)}] · 携带前后 ${winSegs} 段${visTxt}`;
          this.qaHistory.unshift({ q: displayQ, a: res.answer || '', meta });
        }
      }
    } catch (e) {
      toast(e.message || '卡点提问失败', '✕');
    } finally {
      this._qaGenerating = false;
      this.panelTab = 'qa';
      this._renderRightPanel();
    }
  }

  openSubtitleAttachModal(L) {
    if (!L) return;
    openModal({
      title: `为《${esc(L.title)}》补传或替换字幕`,
      width: 520,
      bodyHTML: `
        <div style="display:grid;gap:12px">
          <div class="tiny">选择 <code class="mono">.srt / .vtt</code> 字幕文件，或直接粘贴带 <code class="mono">[mm:ss]</code> 时间戳的讲稿，无需重新上传大体积音视频。</div>
          <div>
            <div class="tiny" style="margin-bottom:4px">字幕文件 .srt / .vtt（选填）</div>
            <input type="file" class="input" id="subAttachFile" accept=".srt,.vtt,.txt">
          </div>
          <div>
            <div class="tiny" style="margin-bottom:4px">或粘贴带时间戳讲稿</div>
            <textarea class="textarea mono" id="subAttachText" rows="5" placeholder="[00:00] 讲稿内容…&#10;[00:45] 下一段讲解…"></textarea>
          </div>
          <label class="tiny" style="display:inline-flex;align-items:center;gap:6px;cursor:pointer">
            <input type="checkbox" id="subAttachMerge" checked>
            <span>合并到现有字幕时间轴（不勾选则覆盖原字幕）</span>
          </label>
        </div>
      `,
      footHTML: `<button type="button" class="btn primary" id="btnDoAttachSub">保存字幕 →</button>`,
      onMount: (mRoot, close) => {
        mRoot.querySelector('#btnDoAttachSub')?.addEventListener('click', async (ev) => {
          const btn = ev.currentTarget;
          const sf = mRoot.querySelector('#subAttachFile')?.files?.[0];
          const txt = mRoot.querySelector('#subAttachText')?.value?.trim() || '';
          if (!sf && !txt) {
            toast('请选择字幕文件或粘贴讲稿文本', '△');
            return;
          }
          btn.disabled = true;
          btn.textContent = '导入字幕中…';
          try {
            const fd = new FormData();
            if (sf) fd.append('subtitle_file', sf);
            if (txt) fd.append('transcript_text', txt);
            fd.append('merge', mRoot.querySelector('#subAttachMerge')?.checked ? 'true' : 'false');
            const base = getApiBase() || '';
            const res = await fetch(`${base}/api/media/lessons/${encodeURIComponent(L.id)}/subtitle`, { method: 'POST', body: fd });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(formatApiError(data, getUiLang()) || '补传字幕失败');
            close();
            toast(`已导入 ${data.cues_count || 0} 条时间轴字幕`, '✓');
            this.panelTab = 'transcript';
            await this.show(L.id);
          } catch (err) {
            toast(err.message || '补传字幕失败', '✕');
            btn.disabled = false;
            btn.textContent = '保存字幕 →';
          }
        });
      },
    });
  }

  async _toggleTabAudioCapture(buttonEl, targetInputEl, hotwords = '') {
    if (this._captureAudioController) {
      this._captureAudioController.stop();
      this._captureAudioController = null;
      return;
    }
    if (!this._requireDesktopPaired()) return;
    if (!navigator.mediaDevices?.getDisplayMedia || typeof MediaRecorder === 'undefined') {
      toast('当前浏览器不支持标签页音频共享捕获，请改用麦克风实时听写', '△', 3600);
      return;
    }
    try {
      const displayStream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
      const audioTracks = displayStream.getAudioTracks();
      displayStream.getVideoTracks().forEach((t) => t.stop());
      if (!audioTracks.length) {
        toast('未检测到共享音频轨：请在浏览器共享弹窗中勾选“共享标签页音频”', '△', 4200);
        return;
      }
      const audioStream = new MediaStream(audioTracks);
      const mr = new MediaRecorder(audioStream);
      const chunks = [];
      mr.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunks.push(e.data);
      };
      const setUI = (on) => {
        if (buttonEl) {
          buttonEl.classList.toggle('is-listening', on);
          buttonEl.textContent = on ? '停止并转写音频' : '捕获课程音频';
        }
      };
      mr.onstop = async () => {
        audioTracks.forEach((t) => t.stop());
        setUI(false);
        this._captureAudioController = null;
        const blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
        if (!blob.size) return;
        try {
          const fd = new FormData();
          fd.append('audio', blob, 'tab_audio.webm');
          fd.append('hotwords', String(hotwords || '').slice(0, 180));
          fd.append('language', getUiLang() || 'auto');
          const base = getApiBase() || '';
          const r = await fetch(`${base}/api/media/asr`, { method: 'POST', body: fd });
          const data = await r.json().catch(() => ({}));
          if (data.ok && data.text) {
            const prev = targetInputEl ? targetInputEl.value : '';
            const next = `${prev}${prev ? ' ' : ''}${data.text}`.trim();
            if (targetInputEl) {
              targetInputEl.value = next;
              targetInputEl.dispatchEvent(new Event('input', { bubbles: true }));
            }
            toast('课程音频转写完成，请核对后追加至时间轴', '✓', 3200);
          } else {
            toast(formatApiError(data, getUiLang()) || '未识别到有效课程音频内容', '△', 4200);
          }
        } catch (err) {
          toast(`音频转写失败：${err.message}`, '✕');
        }
      };
      audioTracks[0].onended = () => {
        if (mr.state !== 'inactive') {
          try {
            mr.stop();
          } catch {}
        }
      };
      mr.start();
      setUI(true);
      toast('正在捕获所选标签页音频（再次点击停止并送本机 Whisper 转写）…', '✓', 3200);
      this._captureAudioController = {
        stop: () => {
          if (mr.state !== 'inactive') {
            try {
              mr.stop();
            } catch {}
          }
        },
      };
    } catch {
      toast('已取消或未授权标签页音频捕获', '△');
    }
  }

  openImportModal(prefillFiles = null) {
    const desktopUnavailable = this.isDesktopProcessingUnavailable();
    openModal({
      title: '导入课程',
      width: 540,
      backdropClass: 'is-mob-dialog-backdrop',
      boxClass: 'is-mob-dialog',
      bodyHTML: `
        <div style="display:grid;gap:14px">
          <div class="kw-underline-tabs" id="mediaImportModeTabs" style="border-bottom:1px solid var(--line)">
            <button type="button" class="kw-utab on" data-imode="local">本地音视频</button>
            <button type="button" class="kw-utab" data-imode="url">网课链接</button>
          </div>

          <div id="mediaImportLocalPane" class="kw-u-grid" style="gap:12px">
            <div>
              <div class="tiny" style="margin-bottom:5px;color:var(--ink-2)">课程名称</div>
              <input class="input" id="miTitle" placeholder="例如：STM32 定时器与 PWM">
            </div>
            <div class="kw-file-drop-grid">
              <label class="kw-file-drop" for="miMediaFile" id="miMediaDropLbl">
                <input type="file" class="kw-sr-file" id="miMediaFile" accept=".mp4,.webm,.mp3,.m4a,.wav,.ogg,.mov">
                <span class="kw-file-drop-ico" aria-hidden="true">${ICONS.navMedia}</span>
                <span class="kw-file-drop-title" id="miMediaFileName">选择视频或音频</span>
                <span class="kw-file-drop-sub">MP4 / MP3 / WAV · 选填</span>
              </label>
              <label class="kw-file-drop" for="miSubFile" id="miSubDropLbl">
                <input type="file" class="kw-sr-file" id="miSubFile" accept=".srt,.vtt,.txt">
                <span class="kw-file-drop-ico" aria-hidden="true">${ICONS.navNotes}</span>
                <span class="kw-file-drop-title" id="miSubFileName">选择字幕文件</span>
                <span class="kw-file-drop-sub">SRT / VTT · 选填</span>
              </label>
            </div>
            <div>
              <div class="tiny" style="margin-bottom:5px;color:var(--ink-2)">粘贴带时间讲稿（选填）</div>
              <textarea class="textarea mono" id="miTranscript" rows="3" placeholder="[00:15] 本节核心结论…&#10;[01:20] 关键公式与例题…"></textarea>
            </div>
          </div>

          <div id="mediaImportUrlPane" class="kw-u-grid hidden" style="gap:12px">
            <div>
              <div class="tiny" style="margin-bottom:5px;color:var(--ink-2)">课程链接</div>
              <input class="input" id="miCourseUrl" placeholder="粘贴公开课或网课网址 https://...">
            </div>
            <div>
              <div class="tiny" style="margin-bottom:5px;color:var(--ink-2)">课程名称（选填）</div>
              <input class="input" id="miCourseUrlTitle" placeholder="留空将自动识别网页标题">
            </div>
            <div>
              <div class="tiny" style="margin-bottom:5px;color:var(--ink-2)">伴学模式</div>
              <select class="input" id="miCourseUrlMode">
                <option value="auto">自动识别（公开课提字幕，站内课分屏伴学）</option>
                <option value="split_companion">分屏伴学 + 实时听写</option>
              </select>
            </div>
          </div>
        </div>
      `,
      footHTML: `
        <button type="button" class="btn primary" id="btnDoMediaUpload" data-desktop-required="1" ${desktopUnavailable ? 'disabled aria-disabled="true"' : ''}>开始导入 →</button>
        <button type="button" class="btn primary hidden" id="btnDoMediaUrlImport" data-desktop-required="1" ${desktopUnavailable ? 'disabled aria-disabled="true"' : ''}>导入链接 →</button>
      `,
      onMount: (mRoot, close) => {
        enhanceSelects(mRoot);
        const localPane = mRoot.querySelector('#mediaImportLocalPane');
        const urlPane = mRoot.querySelector('#mediaImportUrlPane');
        const btnLocal = mRoot.querySelector('#btnDoMediaUpload');
        const btnUrl = mRoot.querySelector('#btnDoMediaUrlImport');
        const mfInp = mRoot.querySelector('#miMediaFile');
        const sfInp = mRoot.querySelector('#miSubFile');
        const mfLbl = mRoot.querySelector('#miMediaDropLbl');
        const sfLbl = mRoot.querySelector('#miSubDropLbl');
        const mfName = mRoot.querySelector('#miMediaFileName');
        const sfName = mRoot.querySelector('#miSubFileName');

        const syncFileLabels = () => {
          const mf = mfInp?.files?.[0];
          if (mfName) mfName.textContent = mf ? mf.name : '选择视频或音频';
          mfLbl?.classList.toggle('is-filled', Boolean(mf));
          const sf = sfInp?.files?.[0];
          if (sfName) sfName.textContent = sf ? sf.name : '选择字幕文件';
          sfLbl?.classList.toggle('is-filled', Boolean(sf));
        };
        mfInp?.addEventListener('change', syncFileLabels);
        sfInp?.addEventListener('change', syncFileLabels);

        mRoot.querySelector('#mediaImportModeTabs')?.addEventListener('click', (ev) => {
          const tab = ev.target.closest('[data-imode]');
          if (!tab) return;
          const mode = tab.dataset.imode;
          mRoot.querySelectorAll('#mediaImportModeTabs .kw-utab').forEach((b) => b.classList.toggle('on', b === tab));
          localPane?.classList.toggle('hidden', mode !== 'local');
          urlPane?.classList.toggle('hidden', mode !== 'url');
          btnLocal?.classList.toggle('hidden', mode !== 'local');
          btnUrl?.classList.toggle('hidden', mode !== 'url');
        });

        if (prefillFiles && prefillFiles.length) {
          try {
            const mediaDt = new DataTransfer();
            const subDt = new DataTransfer();
            for (const f of prefillFiles) {
              const low = String(f.name || '').toLowerCase();
              if (/\.(srt|vtt|txt)$/.test(low)) subDt.items.add(f);
              else if (/\.(mp4|webm|mp3|m4a|wav|ogg|mov)$/.test(low)) mediaDt.items.add(f);
            }
            if (mfInp && mediaDt.files.length) mfInp.files = mediaDt.files;
            if (sfInp && subDt.files.length) sfInp.files = subDt.files;
            syncFileLabels();
          } catch {}
        }

        btnLocal.onclick = async (ev) => {
          const btn = ev.currentTarget;
          btn.disabled = true;
          btn.textContent = '导入中…';
          try {
            const fd = new FormData();
            fd.append('title', mRoot.querySelector('#miTitle')?.value?.trim() || '');
            fd.append('transcript_text', mRoot.querySelector('#miTranscript')?.value?.trim() || '');
            const mf = mfInp?.files?.[0];
            const sf = sfInp?.files?.[0];
            if (mf) fd.append('media_file', mf);
            if (sf) fd.append('subtitle_file', sf);
            const base = getApiBase() || '';
            const res = await fetch(`${base}/api/media/upload`, { method: 'POST', body: fd });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(formatApiError(data, getUiLang()) || `导入失败 (${res.status})`);
            close();
            const upNotice = data.notice_code ? formatApiError(data, getUiLang()) : data.notice;
            if (upNotice) toast(upNotice, '◎', 4600);
            else toast(`已导入课程《${data.lesson?.title}》`, '✓');
            this.qaHistory = [];
            this.splitCompanionOpen = false;
            await this.show(data.lesson?.id);
          } catch (err) {
            toast(err.message || '导入失败', '✕');
            btn.disabled = false;
            btn.textContent = '开始导入 →';
          }
        };

        btnUrl.onclick = async (ev) => {
          const btn = ev.currentTarget;
          const url = mRoot.querySelector('#miCourseUrl')?.value?.trim() || '';
          if (!url) {
            toast('请先填写课程链接', '△');
            return;
          }
          btn.disabled = true;
          btn.textContent = '解析中…';
          try {
            const data = await api.post('/api/media/import-url', {
              url,
              title: mRoot.querySelector('#miCourseUrlTitle')?.value?.trim() || '',
              mode: mRoot.querySelector('#miCourseUrlMode')?.value || 'auto',
            });
            close();
            const urlNotice = data.notice_code ? formatApiError(data, getUiLang()) : data.notice;
            toast(urlNotice || `已导入课程《${data.lesson?.title}》`, '✓', 4800);
            this.qaHistory = [];
            this.splitCompanionOpen = data.companion_mode === 'split_companion';
            await this.show(data.lesson?.id);
          } catch (err) {
            toast(err.message || '链接导入失败', '✕', 4200);
            btn.disabled = false;
            btn.textContent = '导入链接 →';
          }
        };
      },
    });
  }

  bindEvents() {
    if (this._keyHandler) {
      window.removeEventListener('keydown', this._keyHandler);
      this._keyHandler = null;
    }
    this.root.querySelector('#btnMediaGoPair')?.addEventListener('click', () => {
      this.app.switchView('studio', 'sync');
    });
    this.root.querySelector('#btnMediaImportModal')?.addEventListener('click', () => {
      if (!this._requireDesktopPaired()) return;
      this.openImportModal();
    });
    this.root.querySelector('#btnMediaEmptyImport')?.addEventListener('click', () => {
      if (!this._requireDesktopPaired()) return;
      this.openImportModal();
    });

    // 本地拖放音视频或字幕直接打开预填导入窗
    const dropZone = this.root.querySelector('#mediaDropZone');
    if (dropZone && !this.isDesktopProcessingUnavailable()) {
      dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('is-drag-over');
      });
      dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('is-drag-over');
      });
      dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('is-drag-over');
        const files = Array.from(e.dataTransfer?.files || []);
        if (files.length) this.openImportModal(files);
      });
    }

    this.root.querySelector('#btnMediaTrySample')?.addEventListener('click', async (ev) => {
      if (!this._requireDesktopPaired()) return;
      const btn = ev.currentTarget;
      if (btn?.disabled) return;
      if (btn) btn.disabled = true;
      try {
        const fd = new FormData();
        fd.append('title', '示例微课 · 傅里叶变换与频域直觉');
        fd.append(
          'transcript_text',
          '[00:00] 任何周期信号都可以拆解为不同频率正弦波的线性叠加。\n[00:45] 时域卷积对应频域相乘，这是线性时不变系统分析的基石。\n[01:30] 采样定理指出采样频率须大于信号最高频率的两倍，否则会发生频谱混叠。\n[02:15] 在嵌入式 DSP 中，常用快速傅里叶变换 FFT 将复杂度从 O(N^2) 降至 O(N log N)。'
        );
        const base = getApiBase() || '';
        const res = await fetch(`${base}/api/media/upload`, { method: 'POST', body: fd });
        const data = await res.json();
        if (data?.lesson?.id) {
          toast(data.deduped ? '已打开现有的示例微课' : '示例微课已就绪（含章节、时间戳笔记与脑图，点击字幕即可定位提问）', '✓');
          this.qaHistory = [];
          await this.show(data.lesson.id);
        }
      } catch (e) {
        if (btn) btn.disabled = false;
        toast(
          e.message ||
            (isNativeMobileShell() || (window.innerWidth || 1280) <= 860
              ? '手机当前没连电脑，先连上同一 Wi-Fi 的电脑就能导入示例微课了'
              : '示例微课没导进来，看看本机后台有没有运行再试'),
          '△'
        );
      }
    });

    this.root.querySelectorAll('[data-pick-lesson]').forEach((b) => {
      b.onclick = () => {
        this._persistPlaybackProgress(true);
        this.show(b.dataset.pickLesson);
      };
    });

    const L = this.activeLesson;
    if (!L) return;

    // 左侧章节与截帧点击跳秒；右侧面板由 _bindRightPanelEvents 独立管理，避免刷新打断播放或听写
    this.root.querySelectorAll('.media-player-col [data-jump-sec]').forEach((el) => {
      el.addEventListener('click', () => this._seekPlayer(Number(el.dataset.jumpSec || 0)));
    });
    this.root.querySelectorAll('[data-ask-slide]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const sid = btn.dataset.askSlide || '';
        const sec = Number(btn.dataset.askSlideSec || 0);
        this._runStuckPointAsk({
          sec,
          slideId: sid,
          stuckPoint: true,
          question: `请结合 [${fmtTs(sec)}] 这张课件/板书截图与前后讲稿，把画面里的公式、图示和核心推导逻辑讲透。`,
        });
      });
    });
    this.root.querySelectorAll('[data-toggle-chapter]').forEach((cb) => {
      cb.addEventListener('change', async () => {
        if (!this._requireDesktopPaired()) {
          cb.checked = !cb.checked;
          return;
        }
        const idx = Number(cb.dataset.toggleChapter);
        const cur = new Set(Array.isArray(L.completed_chapters) ? L.completed_chapters : []);
        if (cb.checked) cur.add(idx);
        else cur.delete(idx);
        const nextArr = Array.from(cur).sort((a, b) => a - b);
        try {
          const res = await api.patch(`/api/media/lessons/${encodeURIComponent(L.id)}/meta`, {
            completed_chapters: nextArr,
          });
          if (res?.lesson) this.activeLesson = res.lesson;
          else L.completed_chapters = nextArr;
          this.render();
        } catch (e) {
          cb.checked = !cb.checked;
          toast(e.message || '更新章节进度失败', '✕');
        }
      });
    });

    // 课程知识 #Tag 绑定与移除
    const updateLessonTags = async (nextTags) => {
      if (!this._requireDesktopPaired()) return;
      try {
        const res = await api.patch(`/api/media/lessons/${encodeURIComponent(L.id)}/meta`, { tags: nextTags });
        if (res?.lesson) this.activeLesson = res.lesson;
        else L.tags = nextTags;
        toast('课程知识 #Tag 已同步至知识网', '✓');
        this.render();
      } catch (e) {
        toast(e.message || '更新课程标签失败', '✕');
      }
    };
    this.root.querySelector('#mediaTagInput')?.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter') return;
      e.preventDefault();
      const raw = (e.currentTarget.value || '').trim().replace(/^#+/, '').trim();
      if (!raw) return;
      const prev = Array.isArray(L.tags) ? L.tags : [];
      if (prev.some((x) => String(x).toLowerCase() === raw.toLowerCase())) {
        e.currentTarget.value = '';
        return;
      }
      e.currentTarget.value = '';
      updateLessonTags([...prev, raw]);
    });
    this.root.querySelectorAll('[data-remove-lesson-tag]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const drop = String(btn.dataset.removeLessonTag || '');
        const next = (L.tags || []).filter((x) => String(x) !== drop);
        updateLessonTags(next);
      });
    });

    const workCol = this.root.querySelector('#mediaWorkCol');
    if (workCol) this._bindRightPanelEvents(workCol, L);

    const playerEl = this.root.querySelector('#mediaPlayerEl');
    if (playerEl && Number(this.activeSec || 0) > 1) {
      const restorePos = () => {
        try {
          if (playerEl.duration && this.activeSec < playerEl.duration - 2) {
            playerEl.currentTime = this.activeSec;
          }
        } catch {}
      };
      if (playerEl.readyState >= 1) restorePos();
      else playerEl.addEventListener('loadedmetadata', restorePos, { once: true });
    }
    playerEl?.addEventListener('timeupdate', () => {
      this._updateActiveTimestampUI(playerEl.currentTime || 0);
      this._persistPlaybackProgress(false);
    });
    playerEl?.addEventListener('pause', () => {
      this._persistPlaybackProgress(true);
    });

    this.root.querySelector('#btnStuckPointAsk')?.addEventListener('click', () => {
      this._runStuckPointAsk({ sec: null, stuckPoint: true });
    });

    this.root.querySelector('#btnOpenMediaDraftsBox')?.addEventListener('click', () => {
      this.app.switchView('learn', { tab: 'drafts' });
    });

    this.root.querySelector('#btnToggleSplitCompanion')?.addEventListener('click', () => {
      this.splitCompanionOpen = !this.splitCompanionOpen;
      if (!this.splitCompanionOpen) {
        this._stopSplitStopwatch();
        this._stopTabAudioCapture();
      }
      this.render();
    });

    this.root.querySelector('#btnSplitLoadUrl')?.addEventListener('click', () => {
      const raw = this.root.querySelector('#splitCompanionUrlInp')?.value?.trim() || '';
      if (!this._isSafeHttpUrl(raw)) {
        toast('请输入合法的 http:// 或 https:// 课程网页地址', '△');
        return;
      }
      this._splitCustomUrl = raw;
      this.render();
    });

    this.root.querySelector('#splitRateSel')?.addEventListener('change', (e) => {
      const rate = Number(e.currentTarget.value || 1.0);
      this._splitRate = Number.isFinite(rate) && rate > 0 ? rate : 1.0;
    });
    this.root.querySelector('#btnSplitBack15')?.addEventListener('click', () => {
      this._updateActiveTimestampUI(Math.max(0, (this.activeSec || 0) - 15));
      this._persistPlaybackProgress(true);
    });
    this.root.querySelector('#btnSplitFwd15')?.addEventListener('click', () => {
      this._updateActiveTimestampUI((this.activeSec || 0) + 15);
      this._persistPlaybackProgress(true);
    });

    this.root.querySelector('#btnSplitTimerToggle')?.addEventListener('click', (ev) => {
      const btn = ev.currentTarget;
      if (this._splitRunning) {
        this._stopSplitStopwatch();
        this._persistPlaybackProgress(true);
      } else {
        const tsRaw = this.root.querySelector('#splitCueTsInp')?.value || '';
        this.activeSec = parseTsToSec(tsRaw);
        this._splitRunning = true;
        this._splitTimer = setInterval(() => {
          const step = Number(this._splitRate || 1.0);
          this._updateActiveTimestampUI((this.activeSec || 0) + step);
          this._persistPlaybackProgress(false);
        }, 1000);
      }
      btn.classList.toggle('accent', this._splitRunning);
      btn.textContent = this._splitRunning ? '暂停计时' : '开始伴学计时';
    });

    this.root.querySelector('#splitCueTsInp')?.addEventListener('change', (e) => {
      this._updateActiveTimestampUI(parseTsToSec(e.target.value));
      this._persistPlaybackProgress(true);
    });

    const splitVoiceBtn = this.root.querySelector('#btnSplitLiveVoice');
    const splitInp = this.root.querySelector('#splitTranscriptInp');
    splitVoiceBtn?.addEventListener('click', () => {
      toggleLiveVoiceDictation({ buttonEl: splitVoiceBtn, targetInputEl: splitInp, hotwords: L.title });
    });
    const splitCapBtn = this.root.querySelector('#btnSplitCaptureAudio');
    splitCapBtn?.addEventListener('click', () => {
      this._toggleTabAudioCapture(splitCapBtn, splitInp, L.title);
    });
    this.root.querySelector('#btnSplitUploadSub')?.addEventListener('click', () => {
      if (!this._requireDesktopPaired()) return;
      this.openSubtitleAttachModal(L);
    });
    this.root.querySelector('#btnUploadSubtitleAction')?.addEventListener('click', () => {
      if (!this._requireDesktopPaired()) return;
      this.openSubtitleAttachModal(L);
    });

    this.root.querySelector('#btnAutoTranscribe')?.addEventListener('click', async (ev) => {
      if (!this._requireDesktopPaired()) return;
      const btn = ev.currentTarget;
      btn.disabled = true;
      btn.textContent = '正在转写字幕…';
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/auto-transcribe`, {
          language: getUiLang() || 'auto',
          hotwords: [L.title, ...(L.tags || [])].join(' ').slice(0, 180),
        });
        toast(`本地 Whisper 已生成 ${res.cues_count || 0} 条时间轴字幕`, '✓', 4200);
        this.panelTab = 'transcript';
        await this.show(L.id);
      } catch (e) {
        toast(e.message || '自动生成字幕失败', '✕', 4600);
        btn.disabled = false;
        btn.textContent = '自动生成字幕';
      }
    });

    this.root.querySelector('#btnAppendTranscriptCue')?.addEventListener('click', async () => {
      if (!this._requireDesktopPaired()) return;
      const txt = (splitInp?.value || '').trim();
      if (!txt) {
        toast('请先听写或输入讲稿内容再追加', '△');
        return;
      }
      const tsStr = this.root.querySelector('#splitCueTsInp')?.value || fmtTs(this.activeSec);
      const sec = parseTsToSec(tsStr);
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/transcript`, {
          timestamp_sec: sec,
          text: txt,
          source: splitVoiceBtn?.classList.contains('is-listening') ? 'dictation' : 'manual',
        });
        L.transcript = res.transcript || L.transcript;
        this._updateActiveTimestampUI(sec);
        if (splitInp) splitInp.value = '';
        this.panelTab = 'transcript';
        toast(`已追加 [${res.cue?.ts || fmtTs(sec)}] 时间戳讲稿`, '✓');
        this._renderRightPanel();
      } catch (e) {
        toast(e.message || '追加讲稿失败', '✕');
      }
    });

    const openQuickTsNote = () => {
      const player = this.root.querySelector('#mediaPlayerEl');
      if (player && !player.paused) player.pause();
      const curSec = player ? Number(player.currentTime || this.activeSec || 0) : Number(this.activeSec || 0);
      this._updateActiveTimestampUI(curSec);
      const bar = this.root.querySelector('#quickTsNoteBar');
      const lbl = this.root.querySelector('#quickTsNoteLbl');
      const inp = this.root.querySelector('#quickTsNoteInp');
      if (bar) bar.classList.remove('hidden');
      if (lbl) {
        lbl.textContent = `[${fmtTs(curSec)}]`;
        lbl.dataset.sec = String(curSec);
      }
      inp?.focus();
    };

    this.root.querySelector('#btnPressNNote')?.addEventListener('click', openQuickTsNote);
    this._keyHandler = (e) => {
      if (this.app.currentView !== 'media') return;
      if (e.key.toLowerCase() === 'n' && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const tag = (document.activeElement?.tagName || '').toLowerCase();
        if (['input', 'textarea', 'select'].includes(tag)) return;
        e.preventDefault();
        openQuickTsNote();
      }
    };
    window.addEventListener('keydown', this._keyHandler);

    const saveQuickNote = async () => {
      const inp = this.root.querySelector('#quickTsNoteInp');
      const lbl = this.root.querySelector('#quickTsNoteLbl');
      const txt = (inp?.value || '').trim();
      if (!txt) return;
      const sec = Number(lbl?.dataset.sec || this.activeSec || 0);
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/note`, { timestamp_sec: sec, text: txt });
        L.notes_markdown = res.notes_markdown;
        inp.value = '';
        this.panelTab = 'notes';
        toast(`已插入 [${res.ts}] 时间戳笔记`, '✓');
        this._renderRightPanel();
      } catch (e) {
        toast(e.message || '保存失败', '✕');
      }
    };
    this.root.querySelector('#btnSaveQuickTsNote')?.addEventListener('click', saveQuickNote);
    this.root.querySelector('#quickTsNoteInp')?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        saveQuickNote();
      }
    });

    this.root.querySelector('#btnCaptureSlide')?.addEventListener('click', async () => {
      const video = this.root.querySelector('#mediaPlayerEl');
      if (!video || video.tagName !== 'VIDEO') return;
      const canvas = document.createElement('canvas');
      canvas.width = Math.min(640, video.videoWidth || 640);
      canvas.height = Math.round((canvas.width * (video.videoHeight || 360)) / Math.max(1, video.videoWidth || 640));
      const ctx = canvas.getContext('2d');
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const dataUrl = canvas.toDataURL('image/jpeg', 0.72);
      const sec = Number(video.currentTime || 0);
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/slide`, {
          timestamp_sec: sec,
          caption: `${fmtTs(sec)} 关键板书/课件`,
          image_data_url: dataUrl,
        });
        L.slides = res.slides || L.slides;
        toast(`已截取 [${fmtTs(sec)}] 课件帧`, '✓');
        this.render();
      } catch (e) {
        toast(e.message || '截帧保存失败', '✕');
      }
    });

    this.root.querySelector('#btnGenLessonPack')?.addEventListener('click', async (ev) => {
      const btn = ev.currentTarget;
      btn.disabled = true;
      btn.textContent = '正在提炼…';
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/generate`, {
          stage_note_draft: true,
          push_draft_quizzes: true,
        });
        this.activeLesson = res.lesson || L;
        this._lastStagedSummary = {
          notes: Number(res.note_drafts_added || 0),
          questions: Number(res.question_drafts_added || 0),
        };
        this.panelTab = 'notes';
        toast(
          `已将 ${this._lastStagedSummary.notes} 篇随堂笔记与 ${this._lastStagedSummary.questions} 道随堂题送入草稿箱待审核`,
          '✓',
          4600
        );
        this.render();
      } catch (e) {
        toast(e.message || '提炼失败', '✕');
        btn.disabled = false;
        btn.textContent = '提炼入草稿箱';
      }
    });

    this.root.querySelector('#btnDelLesson')?.addEventListener('click', async () => {
      await api.del(`/api/media/lessons/${encodeURIComponent(L.id)}`).catch(() => {});
      this.activeId = '';
      this.activeLesson = null;
      this.qaHistory = [];
      this._lastStagedSummary = null;
      toast('已删除该课程', '×');
      await this.show();
    });

    this.root.querySelector('#btnOpenLessonVaultNote')?.addEventListener('click', () => {
      if (L.notes_path) this.app.openNoteByPath(L.notes_path);
    });

    this.root.querySelector('#btnLessonFeynman')?.addEventListener('click', () => {
      const refTxt = (L.transcript || []).map((s) => s.text).join(' ') || L.notes_markdown || '';
      openFeynmanOralRecallModal({
        app: this.app,
        topic: L.title,
        referenceText: refTxt,
        hotwords: [L.title, ...(L.tags || [])].join(' '),
        lessonId: L.id,
        conceptTags: L.tags || [],
      });
    });
  }
}
