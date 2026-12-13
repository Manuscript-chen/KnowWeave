/* 知络 KnowWeave · P2 音视频网课学习工作台 + 语音识别听写 (ASR) + 费曼口语复述模式
 *
 * 原创实现（借鉴 CoursePilot MIT 产品闭环思路）：
 * - 导入本地音视频（.mp4/.webm/.mp3/.m4a/.wav）与 .srt/.vtt 字幕，或粘贴时间轴讲稿/网页链接；
 * - 播放器点击字幕/章节/笔记/问答中的 [mm:ss] 徽章实时跳转；按 N 键自动暂停并插入时间戳笔记；一键截当前帧做课件摘录；
 * - 一键生成章节概览、带 [mm:ss] 跳转的结构化笔记、Mermaid 脑图，并把练习题送入 P1-3 待确认草稿箱；
 * - 语音听写优先本机 Web Speech API，回退本地 Whisper 桥接（带课程热词），绝不上传第三方未知服务器；
 * - 费曼口语复述对照原课程/笔记给出三栏反馈：已讲清 / 遗漏要点（一键建复习卡草稿）/ 讲错处（仅启发式追问，不直出答案）。
 */
import { api, getApiBase, isMobileUnconfigured, isNativeMobileShell } from './api.js?v=84';
import { getUiLang } from './i18n.js?v=84';
import { ICONS } from './icons.js?v=84';
import { esc, toast, openModal } from './ui.js?v=84';
import { renderMarkdown, hydrateInteractiveBlocks } from './markdown.js?v=84';
import { getSyncedBundle } from './sync_manager.js?v=84';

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

function linkifyTimestampsHTML(html) {
  return String(html || '').replace(
    /\[(\d{1,2}:\d{2}(?::\d{2})?)\]/g,
    (_, ts) => `<button type="button" class="media-ts-chip mono" data-jump-sec="${parseTsToSec(ts)}" title="点击跳到 ${ts}">${ts}</button>`
  );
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
              toast(data.detail || '未识别到有效语音内容', '△', 4000);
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
export function openFeynmanOralRecallModal({ app, topic = '当前知识点', referenceText = '', hotwords = '' } = {}) {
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
        <div id="feynmanEvalOut" style="display:none"></div>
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
        outEl.style.display = 'grid';
        outEl.style.gap = '10px';
        outEl.innerHTML = `
          ${res.score_hint ? `<div class="tiny" style="color:var(--accent);font-weight:500">${esc(res.score_hint)}</div>` : ''}
          <div class="feynman-grid">
            <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
              <div style="font-size:12.5px;font-weight:600;color:var(--ok);margin-bottom:6px">✓ 已讲清 (${(res.covered || []).length})</div>
              <ul style="margin:0;padding-left:16px;font-size:12.5px;line-height:1.6">
                ${(res.covered || []).map((c) => `<li>${esc(c)}</li>`).join('') || '<li>可再展开核心定义</li>'}
              </ul>
            </div>

            <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
              <div style="font-size:12.5px;font-weight:600;color:var(--warn);margin-bottom:6px">△ 遗漏要点 (${(res.missed || []).length})</div>
              <div style="display:grid;gap:6px">
                ${(res.missed || [])
                  .map(
                    (m, idx) => `<div style="font-size:12.5px;line-height:1.5;display:flex;justify-content:space-between;gap:6px;align-items:flex-start">
                      <span>${esc(m.point || m)}</span>
                      <button type="button" class="btn sm ghost" data-fn-draft="${idx}" style="flex:none">+ 入草稿卡</button>
                    </div>`
                  )
                  .join('') || '<div class="tiny">核心要点已基本覆盖 ✓</div>'}
              </div>
            </div>

            <div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
              <div style="font-size:12.5px;font-weight:600;color:var(--err);margin-bottom:6px">? 需纠偏处（引导追问，不直出答案）</div>
              <div style="display:grid;gap:8px">
                ${(res.misconceptions || [])
                  .map(
                    (mc, idx) => `<div style="font-size:12.5px;line-height:1.55">
                      <div><b>待核对：</b>${esc(mc.claim || '')}</div>
                      <div style="color:var(--accent);margin-top:3px"><b>追问：</b>${esc(mc.follow_up_question || '')}</div>
                      <button type="button" class="btn sm" style="margin-top:5px" data-fn-chase="${idx}">进入费曼追问对话 →</button>
                    </div>`
                  )
                  .join('') || '<div class="tiny">未发现明显概念性偏差 ✓</div>'}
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
            b.textContent = '已入草稿 ✓';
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
    this.panelTab = 'transcript'; // transcript | notes | qa | feynman
    this.caps = null;
    this.qaHistory = [];
    this._keyHandler = null;
  }

  hide() {
    if (this._keyHandler) {
      window.removeEventListener('keydown', this._keyHandler);
      this._keyHandler = null;
    }
  }

  async show(focusLessonId = null) {
    this.hide();
    try {
      const [caps, list] = await Promise.all([
        api.get('/api/media/capabilities').catch(() => null),
        api.get('/api/media/lessons'),
      ]);
      this.offline = false;
      this.caps = caps;
      this.lessons = Array.isArray(list) ? list : [];
    } catch {
      this.offline = true;
      const bundle = await getSyncedBundle().catch(() => null);
      this.lessons = Array.isArray(bundle?.media_lessons) ? bundle.media_lessons : [];
      this.caps = {
        ffmpeg: false,
        yt_dlp: false,
        local_asr: false,
        note: isNativeMobileShell() || (window.innerWidth || 1280) <= 860
          ? '手机上可以直接看同步过来的网课字幕、点时间点看笔记、看脑图和口语复述；重新转写或切音视频片段连上电脑就能做。'
          : '本机后台服务暂未响应：当前可浏览已缓存的网课字幕、时间戳笔记与脑图，服务恢复后即可导入本机音视频与重新转写。',
      };
    }

    const pickId = focusLessonId || this.activeId || this.lessons[0]?.id || '';
    if (pickId) {
      this.activeId = pickId;
      this.activeLesson = this.lessons.find((x) => x.id === pickId) || null;
      if (!this.offline && this.activeId) {
        this.activeLesson = await api.get(`/api/media/lessons/${encodeURIComponent(this.activeId)}`).catch(() => this.activeLesson);
      }
    } else {
      this.activeLesson = null;
    }
    this.render();
  }

  _seekPlayer(sec) {
    const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
    const player = this.root?.querySelector('#mediaPlayerEl');
    if (player && Number.isFinite(Number(sec))) {
      player.currentTime = Math.max(0, Number(sec));
      player.play?.().catch(() => {});
      toast(isMob ? `已跳到 ${fmtTs(sec)}` : `已跳转至 [${fmtTs(sec)}]`, '✓', 1500);
    } else {
      toast(
        isMob
          ? `已定位到 ${fmtTs(sec)}（可在手机上看同步字幕）`
          : `定位片段 [${fmtTs(sec)}]`,
        '✓',
        2000
      );
    }
  }

  render() {
    const L = this.activeLesson;
    const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
    const base = getApiBase() || '';
    const streamSrc = L && L.has_media_file && !this.offline ? `${base}/api/media/stream/${encodeURIComponent(L.id)}` : '';

    this.root.innerHTML = `
      <div class="scroll-page kw-media-page">
        <div class="kw-page-topbar">
          <div class="kw-page-topbar-left">
            <span class="kw-page-title">${isMob ? '网课与听记' : '音视频网课'}</span>
            ${
              this.lessons.length
                ? `<div class="kw-underline-tabs" role="tablist">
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
            <button type="button" class="btn sm ${L ? '' : 'primary'}" id="btnMediaImportModal">${ICONS.plus}<span>${isMob ? '导入课程' : '导入音视频 / 字幕'}</span></button>
          </div>
        </div>

        <div class="page-wrap" style="max-width:1240px">
          ${
            !L
              ? `<div class="card" style="padding:36px 18px;text-align:center;display:grid;gap:12px;justify-items:center">
                  <b style="font-size:15.5px">尚未导入网课视频或音频</b>
                  <div class="tiny" style="max-width:460px;line-height:1.6">
                    支持本地 <code class="mono">.mp4 / .webm / .mp3 / .wav</code> 与 <code class="mono">.srt / .vtt</code> 字幕，自动提炼章节重点、时间戳笔记与思维脑图。
                  </div>
                  <div style="display:flex;gap:8px;flex-wrap:wrap">
                    <button type="button" class="btn primary" id="btnMediaEmptyImport">+ 导入第一堂网课</button>
                    <button type="button" class="btn" id="btnMediaTrySample">载入示例微课</button>
                  </div>
                </div>`
              : `<div class="media-layout">
                  <!-- 左：播放器 + 快捷操作条 + 课件截帧 -->
                  <div class="media-player-col">
                    <div class="card media-player-card">
                      <div class="row-between" style="margin-bottom:10px;gap:8px;flex-wrap:wrap">
                        <b style="font-size:14.5px">${esc(L.title)}</b>
                        <div style="display:flex;gap:6px;flex-wrap:wrap">
                          <button type="button" class="btn sm primary" id="btnGenLessonPack">生成笔记与脑图</button>
                          <button type="button" class="btn sm ghost danger" id="btnDelLesson">删除</button>
                        </div>
                      </div>
                      ${
                        streamSrc
                          ? L.source_type === 'local_audio'
                            ? `<audio id="mediaPlayerEl" controls src="${esc(streamSrc)}" style="width:100%"></audio>`
                            : `<video id="mediaPlayerEl" controls playsinline src="${esc(streamSrc)}" style="width:100%;max-height:360px;border-radius:10px;background:#000"></video>`
                          : `<div class="card" style="padding:18px;text-align:center;background:var(--bg-subtle)">
                              <div style="font-size:13px;font-weight:500">${L.source_url ? `在线课程：${esc(L.source_url)}` : '字幕与讲稿精学模式'}</div>
                              <div class="tiny" style="margin-top:4px">${this.offline ? '已从电脑同步字幕、章节与时间戳笔记。' : '使用时间戳字幕、结构化笔记、脑图与课内问答。'}</div>
                            </div>`
                      }

                      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:10px;align-items:center">
                        <button type="button" class="btn sm" id="btnPressNNote" title="${isMob ? '记下当前时间点笔记' : '快捷键 N：插入当前时间戳笔记'}">${isMob ? '记时间点' : '时间戳笔记 (N)'}</button>
                        ${streamSrc && L.source_type !== 'local_audio' ? `<button type="button" class="btn sm" id="btnCaptureSlide">截取课件帧</button>` : ''}
                        <button type="button" class="btn sm" id="btnLessonFeynman">费曼口语复述</button>
                        ${L.notes_path ? `<button type="button" class="btn sm ghost" id="btnOpenLessonVaultNote">打开笔记库文档</button>` : ''}
                      </div>

                      <div id="quickTsNoteBar" style="display:none;margin-top:10px;gap:6px;align-items:center">
                        <span class="chip accent mono" id="quickTsNoteLbl">[00:00]</span>
                        <input class="input" id="quickTsNoteInp" placeholder="记下这一秒的关键理解（回车保存）…" style="flex:1;height:32px">
                        <button type="button" class="btn sm" id="btnSaveQuickTsNote">保存</button>
                      </div>
                    </div>

                    ${
                      (L.chapters || []).length
                        ? `<div class="card" style="padding:12px 14px">
                            <b style="font-size:13px;display:block;margin-bottom:8px">章节概览</b>
                            <div style="display:grid;gap:6px">
                              ${L.chapters
                                .map(
                                  (ch) => `<div class="media-seg-row" data-jump-sec="${Number(ch.start || 0)}">
                                    <span class="media-ts-chip mono">${esc(ch.ts || fmtTs(ch.start))}</span>
                                    <div style="min-width:0;flex:1">
                                      <div style="font-size:13px;font-weight:600">${esc(ch.title || '')}</div>
                                      <div class="tiny">${esc(ch.summary || '')}</div>
                                    </div>
                                  </div>`
                                )
                                .join('')}
                            </div>
                          </div>`
                        : ''
                    }

                    ${
                      (L.slides || []).length
                        ? `<div class="card" style="padding:12px 14px">
                            <b style="font-size:13px;display:block;margin-bottom:8px">课件截帧 (${L.slides.length})</b>
                            <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:8px">
                              ${L.slides
                                .map(
                                  (sl) => `<div class="card" style="padding:6px;cursor:pointer;background:var(--bg-subtle)" data-jump-sec="${Number(sl.sec || 0)}">
                                    ${sl.image_data_url ? `<img src="${esc(sl.image_data_url)}" alt="${esc(sl.caption)}" style="width:100%;border-radius:6px;display:block;margin-bottom:4px">` : ''}
                                    <div class="tiny mono">${esc(sl.ts)} ${esc(sl.caption || '')}</div>
                                  </div>`
                                )
                                .join('')}
                            </div>
                          </div>`
                        : ''
                    }
                  </div>

                  <!-- 右：字幕 / 时间戳笔记与脑图 / 课内问答 -->
                  <div class="card media-work-col" style="padding:14px">
                    <div class="kw-underline-tabs" id="mediaWorkTabSeg" style="margin-bottom:12px;border-bottom:1px solid var(--line)">
                      <button type="button" class="kw-utab ${this.panelTab === 'transcript' ? 'on' : ''}" data-mtab="transcript">逐字字幕 <span class="kw-utab-cnt">${(L.transcript || []).length}</span></button>
                      <button type="button" class="kw-utab ${this.panelTab === 'notes' ? 'on' : ''}" data-mtab="notes">笔记与脑图</button>
                      <button type="button" class="kw-utab ${this.panelTab === 'qa' ? 'on' : ''}" data-mtab="qa">课内问答</button>
                    </div>

                    ${
                      this.panelTab === 'transcript'
                        ? `<div style="display:grid;gap:6px;max-height:540px;overflow:auto">
                            ${
                              (L.transcript || []).length
                                ? L.transcript
                                    .map(
                                      (seg) => `<div class="media-seg-row" data-jump-sec="${Number(seg.start || 0)}">
                                        <span class="media-ts-chip mono">${esc(seg.ts || fmtTs(seg.start))}</span>
                                        <span style="font-size:13px;line-height:1.55;flex:1">${esc(seg.text || '')}</span>
                                      </div>`
                                    )
                                    .join('')
                                : `<div class="tiny" style="padding:18px;text-align:center">暂无字幕，点击右上角导入按钮可补充 .srt/.vtt 字幕或时间轴讲稿。</div>`
                            }
                          </div>`
                        : this.panelTab === 'notes'
                        ? `<div style="display:grid;gap:12px">
                            <div class="prose" id="mediaNotesRender">${linkifyTimestampsHTML(renderMarkdown(L.notes_markdown || ''))}</div>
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
                            <div style="display:flex;gap:6px;flex-wrap:wrap">
                              <input class="input" id="mediaQaInp" placeholder="结合本课字幕提问（回答自动附带可点击时间戳）…" style="flex:1;min-width:180px">
                              <button type="button" class="btn sm ghost voice-btn" id="btnMediaQaVoice" title="语音提问">语音</button>
                              <button type="button" class="btn sm" id="btnMediaQaSend">发送</button>
                            </div>
                            <div id="mediaQaList" style="display:grid;gap:8px;max-height:460px;overflow:auto">
                              ${this.qaHistory
                                .map(
                                  (qa) => `<div class="card" style="padding:10px 12px;background:var(--bg-subtle)">
                                    <div style="font-size:13px;font-weight:600;margin-bottom:6px">问：${esc(qa.q)}</div>
                                    <div class="prose" style="font-size:13px">${linkifyTimestampsHTML(renderMarkdown(qa.a || ''))}</div>
                                  </div>`
                                )
                                .join('') || `<div class="tiny" style="padding:12px">输入问题即可结合字幕定位解答。</div>`}
                            </div>
                          </div>`
                    }
                  </div>
                </div>`
          }
        </div>
      </div>
    `;

    hydrateInteractiveBlocks(this.root, { onOpenNote: (t) => this.app.openNoteByTitle(t) });
    this.bindEvents();
  }

  openImportModal() {
    const isMob = isNativeMobileShell() || (window.innerWidth || 1280) <= 860;
    openModal({
      title: isMob ? '导入音视频、字幕或讲稿' : '导入本地音视频 / 字幕 / 讲稿',
      width: 560,
      bodyHTML: `
        <div style="display:grid;gap:10px">
          <div class="tiny">${
            isMob
              ? '可以直接选手机里的 <code class="mono">.mp4/.webm/.mp3/.m4a/.wav</code> 音视频和 <code class="mono">.srt/.vtt</code> 字幕，或者直接粘贴带 <code class="mono">00:30</code> 时间点的讲稿文字（需先连上同一 Wi-Fi 的电脑处理导入）。'
              : '可以直接选择这台电脑上的 <code class="mono">.mp4/.webm/.mp3/.m4a/.wav</code> 音视频和 <code class="mono">.srt/.vtt</code> 字幕，也可以直接粘贴带 <code class="mono">[00:30]</code> 时间戳的讲稿文本。'
          }</div>
          <div>
            <div class="tiny" style="margin-bottom:4px">课程标题</div>
            <input class="input" id="miTitle" placeholder="例如：STM32 定时器与 PWM 原理精讲">
          </div>
          <div class="grid-2" style="gap:10px">
            <div>
              <div class="tiny" style="margin-bottom:4px">本地视频 / 音频文件（选填）</div>
              <input type="file" class="input" id="miMediaFile" accept=".mp4,.webm,.mp3,.m4a,.wav,.ogg,.mov">
            </div>
            <div>
              <div class="tiny" style="margin-bottom:4px">字幕文件 .srt / .vtt（选填）</div>
              <input type="file" class="input" id="miSubFile" accept=".srt,.vtt,.txt">
            </div>
          </div>
          <div>
            <div class="tiny" style="margin-bottom:4px">或网页课程参考链接（仅保存外链，需配合下方字幕或讲稿使用；暂不支持自动下载网页视频）</div>
            <input class="input" id="miUrl" placeholder="https://...">
          </div>
          <div>
            <div class="tiny" style="margin-bottom:4px">或直接粘贴带时间戳讲稿（如 [00:15] 讲义内容）</div>
            <textarea class="textarea mono" id="miTranscript" rows="4" placeholder="[00:00] 本节先回顾时钟树与预分频器概念&#10;[01:20] 当 ARR 设为 999、PSC 设为 71 时 PWM 频率为 1kHz"></textarea>
          </div>
        </div>
      `,
      footHTML: `<button type="button" class="btn primary" id="btnDoMediaUpload">导入并打开工作台 →</button>`,
      onMount: (mRoot, close) => {
        mRoot.querySelector('#btnDoMediaUpload').onclick = async (ev) => {
          const btn = ev.currentTarget;
          btn.disabled = true;
          btn.textContent = '导入中…';
          try {
            const fd = new FormData();
            fd.append('title', mRoot.querySelector('#miTitle')?.value?.trim() || '');
            fd.append('source_url', mRoot.querySelector('#miUrl')?.value?.trim() || '');
            fd.append('transcript_text', mRoot.querySelector('#miTranscript')?.value?.trim() || '');
            const mf = mRoot.querySelector('#miMediaFile')?.files?.[0];
            const sf = mRoot.querySelector('#miSubFile')?.files?.[0];
            if (mf) fd.append('media_file', mf);
            if (sf) fd.append('subtitle_file', sf);
            const base = getApiBase() || '';
            const res = await fetch(`${base}/api/media/upload`, { method: 'POST', body: fd });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.detail || `导入失败 (${res.status})`);
            close();
            if (data.notice) toast(data.notice, '◎', 4600);
            else toast(`已导入课程《${data.lesson?.title}》`, '✓');
            this.qaHistory = [];
            await this.show(data.lesson?.id);
          } catch (err) {
            toast(err.message || '导入失败', '✕');
            btn.disabled = false;
            btn.textContent = '导入并打开工作台 →';
          }
        };
      },
    });
  }

  bindEvents() {
    this.root.querySelector('#btnMediaImportModal')?.addEventListener('click', () => this.openImportModal());
    this.root.querySelector('#btnMediaEmptyImport')?.addEventListener('click', () => this.openImportModal());

    this.root.querySelector('#btnMediaTrySample')?.addEventListener('click', async () => {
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
          await api.post(`/api/media/lessons/${encodeURIComponent(data.lesson.id)}/generate`, { save_to_vault: false, push_draft_quizzes: true }).catch(() => {});
          toast('示例微课已就绪（含时间戳笔记、脑图与草稿题）', '✓');
          await this.show(data.lesson.id);
        }
      } catch (e) {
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
        this.qaHistory = [];
        this.show(b.dataset.pickLesson);
      };
    });

    this.root.querySelector('#mediaWorkTabSeg')?.addEventListener('click', (e) => {
      const b = e.target.closest('[data-mtab]');
      if (!b) return;
      this.panelTab = b.dataset.mtab;
      this.render();
    });

    this.root.querySelectorAll('[data-jump-sec]').forEach((el) => {
      el.addEventListener('click', () => this._seekPlayer(Number(el.dataset.jumpSec || 0)));
    });

    const L = this.activeLesson;
    if (!L) return;

    const openQuickTsNote = () => {
      const player = this.root.querySelector('#mediaPlayerEl');
      if (player && !player.paused) player.pause();
      const curSec = player ? Number(player.currentTime || 0) : 0;
      const bar = this.root.querySelector('#quickTsNoteBar');
      const lbl = this.root.querySelector('#quickTsNoteLbl');
      const inp = this.root.querySelector('#quickTsNoteInp');
      if (bar) bar.style.display = 'flex';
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
      const sec = Number(lbl?.dataset.sec || 0);
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/note`, { timestamp_sec: sec, text: txt });
        L.notes_markdown = res.notes_markdown;
        inp.value = '';
        this.panelTab = 'notes';
        toast(`已插入 [${res.ts}] 时间戳笔记`, '✓');
        this.render();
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
      btn.textContent = '正在生成学习资料…';
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/generate`, {
          save_to_vault: true,
          push_draft_quizzes: true,
        });
        this.activeLesson = res.lesson || L;
        this.panelTab = 'notes';
        toast(`已生成章节、时间戳笔记与 Mermaid 脑图，${res.drafts_added || 0} 道练习题已送入待确认草稿箱`, '✓', 4200);
        this.render();
      } catch (e) {
        toast(e.message || '生成失败', '✕');
        btn.disabled = false;
        btn.textContent = '生成笔记与脑图';
      }
    });

    this.root.querySelector('#btnDelLesson')?.addEventListener('click', async () => {
      await api.del(`/api/media/lessons/${encodeURIComponent(L.id)}`).catch(() => {});
      this.activeId = '';
      this.activeLesson = null;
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
        hotwords: L.title,
      });
    });

    const qaInp = this.root.querySelector('#mediaQaInp');
    const qaVoiceBtn = this.root.querySelector('#btnMediaQaVoice');
    qaVoiceBtn?.addEventListener('click', () => {
      toggleLiveVoiceDictation({ buttonEl: qaVoiceBtn, targetInputEl: qaInp, hotwords: L.title });
    });

    const sendQa = async () => {
      const q = (qaInp?.value || '').trim();
      if (!q) return;
      const player = this.root.querySelector('#mediaPlayerEl');
      const curSec = player ? Number(player.currentTime || 0) : 0;
      qaInp.value = '';
      try {
        const res = await api.post(`/api/media/lessons/${encodeURIComponent(L.id)}/ask`, { question: q, current_sec: curSec });
        this.qaHistory.unshift({ q, a: res.answer || '' });
        this.render();
      } catch (e) {
        toast(e.message || '问答失败', '✕');
      }
    };
    this.root.querySelector('#btnMediaQaSend')?.addEventListener('click', sendQa);
    qaInp?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        sendQa();
      }
    });
  }
}
