/* 知络 KnowWeave · 按学段、年级与专业一键区分的学生初始化向导 & 学习目标管理
 * - 零打字负担：点选学段（小学 / 初中 / 高中 / 大学本科 / 研究生 / 职业进阶）即动态联动对应年级与专业/学科芯片
 * - 自动根据学段调整 AI 导师默认讲授方式（低学段重生活直观类比，高学段结合专业推导与实战）
 * - 全程不使用任何彩色 Emoji，不使用方头括号、直角引号或弯引号等特殊标点
 */
import { api, cacheSet, isMobileUnconfigured } from './api.js?v=84';
import { COLOR_MOOD_PRESETS, esc, openModal, toast } from './ui.js?v=84';
import { mountBrandIntro, renderLayeredBrandSVG } from './brand_emblem.js?v=84';
import { getUiLang, setUiLang } from './i18n.js?v=84';
import { saveLocalUserPreferencesForSync, recordLocalGoalForSync } from './sync_manager.js?v=84';
import { hasConfiguredDirectModel } from './mobile_direct_llm.js?v=84';

const ONBOARDING_CLOUD_PRESETS = [
 {
  id: 'bailian_token_plan',
  label: '阿里云百炼 Token Plan',
  billing_mode: 'subscription',
  provider: 'openai',
  base_url: 'https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1',
  console_url: 'https://bailian.console.aliyun.com/',
  hint: '包月配额轨 · 按每日次数/Token 额度防护（不计算虚构美元）',
 },
 {
  id: 'qianwen_token_plan',
  label: '千问 AI Token Plan',
  billing_mode: 'subscription',
  provider: 'openai',
  base_url: 'https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1',
  console_url: 'https://platform.qianwenai.com/home/api-keys',
  hint: '包月配额轨 · 套餐专属 Key（常见前缀 sk-sp-…）',
 },
 {
  id: 'zhipu_coding',
  label: '智谱 Coding Plan',
  billing_mode: 'subscription',
  provider: 'openai',
  base_url: 'https://open.bigmodel.cn/api/coding/paas/v4',
  console_url: 'https://open.bigmodel.cn/usercenter/apikeys',
  hint: '包月配额轨 · Coding Plan 专属接口，支持次数/Token 双额度条',
 },
 {
  id: 'deepseek',
  label: 'DeepSeek（按量）',
  billing_mode: 'payg',
  provider: 'openai',
  base_url: 'https://api.deepseek.com/v1',
  console_url: 'https://platform.deepseek.com/api_keys',
  hint: '按量参考轨 · 支持可编辑参考单价与每日美元红线',
 },
 {
  id: 'bailian_payg',
  label: '阿里云百炼（按量）',
  billing_mode: 'payg',
  provider: 'openai',
  base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
  console_url: 'https://bailian.console.aliyun.com/',
  hint: '按量参考轨 · 标准按量接口，汇总对话、摘要、记忆、嵌入与重排开销',
 },
 {
  id: 'openai',
  label: 'OpenAI API',
  billing_mode: 'payg',
  provider: 'openai',
  base_url: 'https://api.openai.com/v1',
  console_url: 'https://platform.openai.com/api-keys',
  hint: '按量参考轨 · 官方 OpenAI 接口',
 },
 {
  id: 'anthropic',
  label: 'Claude（Anthropic）',
  billing_mode: 'payg',
  provider: 'anthropic',
  base_url: 'https://api.anthropic.com',
  console_url: 'https://console.anthropic.com/settings/keys',
  hint: '按量参考轨 · 原生 Anthropic 协议与提示缓存',
 },
];

let _demoState = { isDemo: false, app: null, observerBound: false };

function _renderDemoChrome() {
 if (typeof document === 'undefined') return;
 const app = _demoState.app;
 const lang = getUiLang();
 const tx = (zh, en, ja) => (lang === 'en' ? en : lang === 'ja' ? ja : zh);
 const sidebar = document.getElementById('sidebar');
 const existingSb = document.getElementById('kwDemoModeSidebarBadge');

 if (!_demoState.isDemo) {
  existingSb?.remove();
  document.querySelectorAll('[data-kw-demo-strip="1"]').forEach((el) => el.remove());
  return;
 }

 // 1) 桌面常驻侧栏（覆盖全部七大一级目的地，侧栏收起时自动切换为 42px 紧凑图标按钮）
 const isMobileViewport = (window.innerWidth || 1280) <= 860;
 const isDesktopCollapsed = !isMobileViewport && Boolean(document.getElementById('shell')?.classList.contains('collapsed'));
 if (sidebar) {
  let sbBtn = existingSb;
  if (!sbBtn) {
   sbBtn = document.createElement('button');
   sbBtn.type = 'button';
   sbBtn.id = 'kwDemoModeSidebarBadge';
   sbBtn.setAttribute('data-demo-mode', 'offline_demo');
   const foot = sidebar.querySelector('.sb-foot');
   if (foot) sidebar.insertBefore(sbBtn, foot);
   else sidebar.appendChild(sbBtn);
  }
  const fullTip = tx(
   '当前未配置云端 API 密钥，正以离线演示模式运行（全功能零报错）。点击前往配置云端或包月套餐模型。',
   'No cloud API key configured yet — running in honest Offline Demo Mode (zero errors). Click to connect a model.',
   'クラウドAPIキー未設定のためオフラインデモモードで動作中。クリックしてモデルを設定。'
  );
  sbBtn.title = fullTip;
  sbBtn.setAttribute('aria-label', tx('离线演示模式 · 配置云端模型', 'Offline Demo Mode · Setup Model', 'オフラインデモ · モデル設定'));
  const renderKey = `${lang}|${isDesktopCollapsed ? 'col' : 'exp'}`;
  if (sbBtn.dataset.demoRenderKey !== renderKey) {
   sbBtn.dataset.demoRenderKey = renderKey;
   if (isDesktopCollapsed) {
    sbBtn.style.cssText =
     'margin:6px auto 4px;padding:0;width:42px;height:42px;border-radius:10px;border:1px solid var(--warn);' +
     'background:color-mix(in srgb, var(--warn) 10%, var(--bg-elev));color:var(--warn);' +
     'display:flex;align-items:center;justify-content:center;cursor:pointer;' +
     'font-size:15px;font-weight:700;line-height:1;flex:none;';
    sbBtn.innerHTML = '<span aria-hidden="true">◇</span>';
   } else {
    sbBtn.style.cssText =
     'margin:6px 10px 4px;padding:7px 10px;border-radius:10px;border:1px solid var(--warn);' +
     'background:color-mix(in srgb, var(--warn) 10%, var(--bg-elev));color:var(--ink);' +
     'display:flex;align-items:center;justify-content:space-between;gap:6px;cursor:pointer;' +
     'font-size:12px;line-height:1.35;text-align:left;flex:none;width:calc(100% - 20px);';
    sbBtn.innerHTML = `<span style="display:flex;align-items:center;gap:6px;min-width:0;overflow:hidden">
     <span style="color:var(--warn);font-weight:700;flex:none">◇</span>
     <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600">${esc(tx('离线演示模式', 'Offline Demo Mode', 'オフラインデモ'))}</span>
    </span>
    <span style="color:var(--accent);font-size:11px;white-space:nowrap;flex:none">${esc(tx('配模型 →', 'Setup →', '設定 →'))}</span>`;
   }
  }
  sbBtn.onclick = () => app?.switchView?.('studio', 'models');
 }

 // 2) 手机端：在当前激活的非模态一级目的地视图顶部挂载轻量 1 行标识条（flex:none 绝不压字）
 const activeView = document.querySelector('#mainStage > .view.active');
 const canMountStrip = isMobileViewport && Boolean(activeView) && !activeView.classList.contains('is-modal-overlay');
 document.querySelectorAll('[data-kw-demo-strip="1"]').forEach((el) => {
  if (!canMountStrip || el.parentElement !== activeView) el.remove();
 });
 if (canMountStrip && activeView && !activeView.querySelector(':scope > [data-kw-demo-strip="1"]')) {
  const strip = document.createElement('div');
  strip.setAttribute('data-kw-demo-strip', '1');
  strip.setAttribute('role', 'status');
  strip.style.cssText =
   'flex:none;display:flex;align-items:center;justify-content:space-between;gap:8px;' +
   'padding:5px 12px;font-size:12px;line-height:1.35;' +
   'background:color-mix(in srgb, var(--warn) 11%, var(--bg-elev));' +
   'border-bottom:1px solid color-mix(in srgb, var(--warn) 38%, var(--line));color:var(--ink);';
  strip.innerHTML = `<span style="display:flex;align-items:center;gap:6px;min-width:0;overflow:hidden">
   <span style="color:var(--warn);font-weight:700;flex:none">◇</span>
   <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(
    tx('离线演示模式 · 未配密钥也可零报错体验', 'Offline Demo Mode · Zero-error preview', 'オフラインデモモード · エラーなし体験')
   )}</span>
  </span>
  <button type="button" class="btn sm ghost" data-demo-setup-btn="1" style="padding:2px 8px;height:24px;font-size:11.5px;flex:none;color:var(--accent)">${esc(
   tx('配置云端模型 →', 'Setup Model →', 'モデル設定 →')
  )}</button>`;
  strip.querySelector('[data-demo-setup-btn]')?.addEventListener('click', () => {
   app?.switchView?.('studio', 'models');
  });
  activeView.prepend(strip);
 }
}

export async function syncGlobalDemoModeIndicator(app, modelsMeta = null) {
 if (app) _demoState.app = app;
 if (typeof window !== 'undefined' && !_demoState.observerBound) {
  _demoState.observerBound = true;
  const stage = document.getElementById('mainStage');
  const shell = document.getElementById('shell');
  if (stage && typeof MutationObserver !== 'undefined') {
   const moView = new MutationObserver(() => {
    if (_demoState.isDemo) _renderDemoChrome();
   });
   const observeDirectViews = () => {
    stage.querySelectorAll(':scope > .view').forEach((v) => {
     if (v.dataset.kwDemoObserved === '1') return;
     v.dataset.kwDemoObserved = '1';
     moView.observe(v, { attributes: true, attributeFilter: ['class'], childList: true });
    });
   };
   observeDirectViews();
   const moStage = new MutationObserver(() => {
    observeDirectViews();
    if (_demoState.isDemo) _renderDemoChrome();
   });
   moStage.observe(stage, { childList: true });
  }
  if (shell && typeof MutationObserver !== 'undefined') {
   const moShell = new MutationObserver(() => {
    if (_demoState.isDemo) _renderDemoChrome();
   });
   moShell.observe(shell, { attributes: true, attributeFilter: ['class'] });
  }
  window.addEventListener('resize', () => {
   if (_demoState.isDemo) _renderDemoChrome();
  });
 }

 let meta = modelsMeta;
 if (!meta && !isMobileUnconfigured()) {
  try {
   meta = await api.get('/api/system/models');
  } catch {
   meta = null;
  }
 }
 const hasDirect = hasConfiguredDirectModel();
 let isDemo = false;
 if (!hasDirect) {
  if (meta && typeof meta.demo_mode === 'boolean') {
   isDemo = meta.demo_mode;
  } else if (meta && meta.routes) {
   const chatId = meta.routes.chat || 'mock';
   const tutorId = meta.routes.tutor || 'mock';
   isDemo = chatId === 'mock' && tutorId === 'mock';
  } else if (isMobileUnconfigured()) {
   isDemo = true;
  }
 }
 _demoState.isDemo = isDemo;
 _renderDemoChrome();
 return isDemo;
}

export const EDUCATION_TAXONOMY = [
 {
  id: '小学',
  label: '小学',
  label_en: 'Elementary School',
  label_ja: '小学校',
  grades: ['一年级', '二年级', '三年级', '四年级', '五年级', '六年级'],
  grades_en: ['Grade 1', 'Grade 2', 'Grade 3', 'Grade 4', 'Grade 5', 'Grade 6'],
  grades_ja: ['小学1年', '小学2年', '小学3年', '小学4年', '小学5年', '小学6年'],
  majors: ['数学思维', '语文阅读', '英语启蒙', '科学探索', '少儿编程', '全科同步'],
  majors_en: ['Math Thinking', 'Reading & Writing', 'English Basics', 'Science Exploration', 'Kids Coding', 'All Subjects'],
  majors_ja: ['算数・思考力', '国語・読解', '英語入門', '理科探究', 'キッズプログラミング', '全教科'],
  defaultPrefs: { order: 'inductive', way: 'analogy', form: 'visual', pace: 'slow', length: 'brief' },
  defaultRules: [
   { id: 'r_stage_elem_1', category: '切入顺序', text: '先用切蛋糕、搭积木等生活中的具体画面讲道理，每次只讲一个小点', enabled: true },
   { id: 'r_stage_elem_2', category: '互动检验', text: '语气亲切鼓励，每次只问一个简单明了的小问题，不堆砌专业术语', enabled: true },
  ],
  defaultRules_en: [
   { id: 'r_stage_elem_1', category: 'Approach', text: 'Start with concrete everyday analogies (like slicing cake or building blocks) and teach one small idea at a time.', enabled: true },
   { id: 'r_stage_elem_2', category: 'Check-in', text: 'Use a warm, encouraging tone, ask one short friendly question at a time, and avoid heavy jargon.', enabled: true },
  ],
  defaultRules_ja: [
   { id: 'r_stage_elem_1', category: '導入', text: 'ケーキ分けや積み木など身近なたとえから入り、1回につき1つのポイントだけを説明する。', enabled: true },
   { id: 'r_stage_elem_2', category: '確認', text: 'やさしく励ます口調で、専門用語を並べずに短い質問を1つずつ出す。', enabled: true },
  ],
 },
 {
  id: '初中',
  label: '初中',
  label_en: 'Middle School',
  label_ja: '中学校',
  grades: ['初一', '初二', '初三'],
  grades_en: ['Grade 7', 'Grade 8', 'Grade 9'],
  grades_ja: ['中学1年', '中学2年', '中学3年'],
  majors: ['数学与物理', '中考全科', '语文与英语', '化学与生物', '信息学编程'],
  majors_en: ['Math & Physics', 'Core Subjects', 'English & Humanities', 'Chemistry & Biology', 'Intro Programming'],
  majors_ja: ['数学・物理', '高校受験・主要教科', '国語・英語', '化学・生物', '情報・プログラミング'],
  defaultPrefs: { order: 'inductive', way: 'analogy', form: 'visual', pace: 'normal', length: 'standard' },
  defaultRules: [
   { id: 'r_stage_mid_1', category: '切入顺序', text: '先用直观例子和画图帮我建立概念，再对应课本公式与解题步骤', enabled: true },
   { id: 'r_stage_mid_2', category: '互动检验', text: '讲完知识点后点出常见丢分点，配一道基础巩固小题', enabled: true },
  ],
  defaultRules_en: [
   { id: 'r_stage_mid_1', category: 'Approach', text: 'Build intuition with visual examples first, then connect to textbook formulas and step-by-step solutions.', enabled: true },
   { id: 'r_stage_mid_2', category: 'Check-in', text: 'Highlight common mistakes after each concept and follow up with one short practice check.', enabled: true },
  ],
  defaultRules_ja: [
   { id: 'r_stage_mid_1', category: '導入', text: '身近な例や図でイメージを作ってから、教科書の公式と解き方の手順につなげる。', enabled: true },
   { id: 'r_stage_mid_2', category: '確認', text: '解説後に減点されやすいミスを示し、基礎確認の小問を1つ出す。', enabled: true },
  ],
 },
 {
  id: '高中',
  label: '高中',
  label_en: 'High School',
  label_ja: '高校',
  grades: ['高一', '高二', '高三'],
  grades_en: ['Grade 10', 'Grade 11', 'Grade 12 / AP / IB'],
  grades_ja: ['高校1年', '高校2年', '高校3年 / 受験生'],
  majors: ['理科物理方向', '文科历史方向', '高考数学突破', '理综专项', '英语与语文', '竞赛与强基'],
  majors_en: ['Physics & STEM', 'Humanities & History', 'Calculus & Advanced Math', 'Chemistry & Biology', 'Language & Literature', 'Olympiads & Competitions'],
  majors_ja: ['理系・物理', '文系・歴史', '大学受験数学', '理系総合（物理・化学・生物）', '英語・国語', '情報オリンピック・競技'],
  defaultPrefs: { order: 'inductive', way: 'lecture', form: 'formula', pace: 'normal', length: 'standard' },
  defaultRules: [
   { id: 'r_stage_high_1', category: '切入顺序', text: '先讲清物理图像或几何/代数直觉，再给严谨公式推导和题型通法', enabled: true },
   { id: 'r_stage_high_2', category: '互动检验', text: '重点提醒高考/竞赛常见易错边界与分类讨论条件', enabled: true },
  ],
  defaultRules_en: [
   { id: 'r_stage_high_1', category: 'Approach', text: 'Explain the geometric or physical intuition first, then present rigorous derivations and general problem-solving patterns.', enabled: true },
   { id: 'r_stage_high_2', category: 'Check-in', text: 'Emphasize edge cases, hidden assumptions, and case-splitting traps common in exams.', enabled: true },
  ],
  defaultRules_ja: [
   { id: 'r_stage_high_1', category: '導入', text: '物理像や幾何・代数の直感を先に示してから、厳密な式変形と汎用解法を説明する。', enabled: true },
   { id: 'r_stage_high_2', category: '確認', text: '入試や競技で落としやすい境界条件・場合分けの注意点を重点的に確認する。', enabled: true },
  ],
 },
 {
  id: '大学本科',
  label: '大学本科',
  label_en: 'Undergraduate',
  label_ja: '大学（学部）',
  grades: ['大一', '大二', '大三', '大四'],
  grades_en: ['Freshman (Year 1)', 'Sophomore (Year 2)', 'Junior (Year 3)', 'Senior (Year 4)'],
  grades_ja: ['大学1年', '大学2年', '大学3年', '大学4年'],
  majors: [
   '电子与嵌入式',
   '计算机与软件',
   '人工智能',
   '自动化与控制',
   '通信工程',
   '电气与机械',
   '数学与统计',
   '经管与财会',
   '医学与生科',
   '法学与人文',
  ],
  majors_en: [
   'Electronics & Embedded Systems',
   'Computer Science & Software',
   'Artificial Intelligence',
   'Control & Robotics',
   'Communications Engineering',
   'Electrical & Mechanical',
   'Mathematics & Statistics',
   'Economics & Finance',
   'Medicine & Life Sciences',
   'Law & Humanities',
  ],
  majors_ja: [
   '電子・組み込みシステム',
   '情報工学・ソフトウェア',
   '人工知能・機械学習',
   '制御・ロボティクス',
   '通信工学',
   '電気・機械工学',
   '数学・統計学',
   '経済・経営・会計',
   '医学・生命科学',
   '法学・人文学',
  ],
  defaultPrefs: { order: 'inductive', way: 'derivation', form: 'code', pace: 'normal', length: 'standard' },
  defaultRules: [
   { id: 'r_stage_ug_1', category: '切入顺序', text: '先用直观场景建立核心直觉，再给出严谨定义、推导或最小可运行代码', enabled: true },
   { id: 'r_stage_ug_2', category: '互动检验', text: '讲完关键机制后追问一个易错边界条件或反例帮助巩固', enabled: true },
  ],
  defaultRules_en: [
   { id: 'r_stage_ug_1', category: 'Approach', text: 'Establish core intuition with a concrete scenario first, then give formal definitions, derivations, or minimal runnable code.', enabled: true },
   { id: 'r_stage_ug_2', category: 'Check-in', text: 'Follow up each core mechanism with one tricky edge case or counterexample to verify understanding.', enabled: true },
  ],
  defaultRules_ja: [
   { id: 'r_stage_ug_1', category: '導入', text: '具体例で直感をつかんでから、厳密な定義・導出または最小実行コードを示す。', enabled: true },
   { id: 'r_stage_ug_2', category: '確認', text: '重要な仕組みの後に、つまずきやすい境界条件や反例を1つ問いかけて定着させる。', enabled: true },
  ],
 },
 {
  id: '研究生',
  label: '研究生',
  label_en: 'Graduate / PhD',
  label_ja: '大学院（修士・博士）',
  grades: ['研一', '研二', '研三', '博士阶段'],
  grades_en: ["Master's Year 1", "Master's Year 2", 'PhD Candidate', 'Researcher'],
  grades_ja: ['修士1年', '修士2年', '博士課程', '研究者'],
  majors: ['人工智能与大模型', '嵌入式与机器人', '信号与控制理论', '计算机系统结构', '学术科研与论文', '跨学科研究'],
  majors_en: ['AI & Foundation Models', 'Embedded & Robotics', 'Signal & Control Theory', 'Computer Systems', 'Research & Papers', 'Interdisciplinary Research'],
  majors_ja: ['AI・大規模モデル', '組み込み・ロボティクス', '信号処理・制御理論', '計算機システム', '学術研究・論文執筆', '学際研究'],
  defaultPrefs: { order: 'deductive', way: 'derivation', form: 'formula', pace: 'fast', length: 'detailed' },
  defaultRules: [
   { id: 'r_stage_grad_1', category: '切入顺序', text: '直奔核心假设、形式化推导与方法对比，跳过浅层科普铺垫', enabled: true },
   { id: 'r_stage_grad_2', category: '互动检验', text: '重点讨论成立前提、复杂度/收敛边界及实验验证思路', enabled: true },
  ],
  defaultRules_en: [
   { id: 'r_stage_grad_1', category: 'Approach', text: 'Go straight to core assumptions, formal derivations, and method trade-offs without superficial hand-holding.', enabled: true },
   { id: 'r_stage_grad_2', category: 'Check-in', text: 'Focus on validity conditions, complexity/convergence bounds, and experimental verification.', enabled: true },
  ],
  defaultRules_ja: [
   { id: 'r_stage_grad_1', category: '導入', text: '浅い導入を省き、中核仮定・形式的導出・手法比較へ直接入る。', enabled: true },
   { id: 'r_stage_grad_2', category: '確認', text: '成立条件、計算量・収束境界、実験検証の観点を重点的に議論する。', enabled: true },
  ],
 },
 {
  id: '职业进阶',
  label: '职业进阶',
  label_en: 'Professional / Career',
  label_ja: '社会人・実務キャリア',
  grades: ['零基础转行', '在职提升', '考证备考'],
  grades_en: ['Career Switcher', 'Working Professional', 'Certification Prep'],
  grades_ja: ['未経験からの転身', '実務スキルアップ', '資格試験対策'],
  majors: ['嵌入式软硬件开发', 'AI 应用开发', '算法与数据结构', '全栈工程', '专业英语与考证'],
  majors_en: ['Embedded Hardware & Firmware', 'AI Engineering', 'Algorithms & Data Structures', 'Full-Stack Engineering', 'Certifications & Technical English'],
  majors_ja: ['組み込みハード・ソフト開発', 'AI アプリ開発', 'アルゴリズム・データ構造', 'フルスタック開発', '資格対策・技術英語'],
  defaultPrefs: { order: 'inductive', way: 'lecture', form: 'code', pace: 'normal', length: 'standard' },
  defaultRules: [
   { id: 'r_stage_pro_1', category: '切入顺序', text: '先讲工程实践场景与设计权衡，再配最小可运行代码或排查清单', enabled: true },
   { id: 'r_stage_pro_2', category: '互动检验', text: '聚焦真实线上踩坑点、性能瓶颈和面试高频追问', enabled: true },
  ],
  defaultRules_en: [
   { id: 'r_stage_pro_1', category: 'Approach', text: 'Start from real engineering trade-offs and production scenarios, backed by minimal runnable code or checklists.', enabled: true },
   { id: 'r_stage_pro_2', category: 'Check-in', text: 'Focus on production failure modes, performance bottlenecks, and deep interview follow-ups.', enabled: true },
  ],
  defaultRules_ja: [
   { id: 'r_stage_pro_1', category: '導入', text: '実務の設計トレードオフから入り、最小実行コードや切り分けチェックリストを添える。', enabled: true },
   { id: 'r_stage_pro_2', category: '確認', text: '本番障害の落とし穴、性能ボトルネック、技術面接での深掘り質問に焦点を当てる。', enabled: true },
  ],
 },
];

function getLocalizedStageView(stageObj, lang) {
 if (lang === 'en') {
  return {
   id: stageObj.id,
   label: stageObj.label_en || stageObj.label,
   grades: stageObj.grades_en || stageObj.grades,
   majors: stageObj.majors_en || stageObj.majors,
   defaultPrefs: stageObj.defaultPrefs,
   defaultRules: stageObj.defaultRules_en || stageObj.defaultRules,
  };
 }
 if (lang === 'ja') {
  return {
   id: stageObj.id,
   label: stageObj.label_ja || stageObj.label,
   grades: stageObj.grades_ja || stageObj.grades,
   majors: stageObj.majors_ja || stageObj.majors,
   defaultPrefs: stageObj.defaultPrefs,
   defaultRules: stageObj.defaultRules_ja || stageObj.defaultRules,
  };
 }
 return stageObj;
}

function defaultTargetDate(daysAhead = 60) {
 const d = new Date(Date.now() + daysAhead * 86400000);
 return d.toISOString().slice(0, 10);
}

export function validatePositiveIntMinutes(raw) {
 const lang = getUiLang();
 const txt = String(raw ?? '').trim();
 if (!txt) {
  return {
   ok: false,
   error:
    lang === 'en'
     ? 'Please enter a positive whole number of minutes (e.g. 25, 60)'
     : lang === 'ja'
     ? '正の整数で分数を入力してください（例：25、60）'
     : '请输入正整数分钟数（如 25、75）',
  };
 }
 if (!/^\d+$/.test(txt)) {
  return {
   ok: false,
   error:
    lang === 'en'
     ? 'Whole numbers only (no decimals or negatives)'
     : lang === 'ja'
     ? '正の整数のみ入力できます（小数・負数は不可）'
     : '只能输入正整数（不支持小数或负号）',
  };
 }
 const n = Number(txt);
 if (!Number.isInteger(n) || n < 1 || n > 720) {
  return {
   ok: false,
   error:
    lang === 'en'
     ? 'Daily study time must be between 1 and 720 minutes'
     : lang === 'ja'
     ? '1日の学習時間は 1〜720 分の範囲で設定してください'
     : '每日学习时长需在 1 ~ 720 分钟之间',
  };
 }
 return { ok: true, value: n };
}

const CROSS_DISCIPLINE_TRACKS = [
 '编程与数据结构',
 '数字电路与嵌入式',
 '高等数学与线代',
 '操作系统与网络',
 'Python 与 SQL 数据',
 '英语阅读与学术写作',
 '竞赛与课程项目',
 '考研或考证备考',
 '人文通识与个人兴趣',
];

const CROSS_DISCIPLINE_TRACKS_EN = [
 'Programming & Data Structures',
 'Digital Logic & Embedded',
 'Calculus & Linear Algebra',
 'OS & Computer Networks',
 'Python & SQL Data',
 'Academic Reading & Writing',
 'Contests & Course Projects',
 'Exam & Certification Prep',
 'Humanities & Personal Interests',
];

const CROSS_DISCIPLINE_TRACKS_JA = [
 'プログラミング・データ構造',
 'デジタル回路・組み込み',
 '微積分・線形代数',
 'OS・ネットワーク',
 'Python・SQL データ分析',
 '英語読解・学術ライティング',
 '競技・開発プロジェクト',
 '試験・資格対策',
 '教養・個人的な興味',
];

function getLocalizedTracks(lang) {
 return lang === 'en' ? CROSS_DISCIPLINE_TRACKS_EN : lang === 'ja' ? CROSS_DISCIPLINE_TRACKS_JA : CROSS_DISCIPLINE_TRACKS;
}

/* ==================== 1. 学段背景与多元并行学习任务设置面板 ==================== */
export async function openOnboardingModal(app, onFinished) {
 let savedProfile = {};
 let modelsInfo = null;
 try {
  const [cur, mRes] = await Promise.all([
   api.get('/api/system/preferences').catch(() => ({})),
   isMobileUnconfigured() ? Promise.resolve(null) : api.get('/api/system/models').catch(() => null),
  ]);
  savedProfile = cur?.profile || {};
  modelsInfo = mRes;
 } catch {}
 const isDemoNow = modelsInfo ? Boolean(modelsInfo.demo_mode) : !hasConfiguredDirectModel();
 let pickedCloudPresetId = ONBOARDING_CLOUD_PRESETS[0].id;
 let cloudSetupOpen = false;

 const uiLang = getUiLang();
 const isEn = uiLang === 'en';
 const isJa = uiLang === 'ja';
 const tx = (zh, en, ja) => (isEn ? en : isJa ? ja : zh);
 const localizedTracks = getLocalizedTracks(uiLang);
 const curTheme = document.documentElement.dataset.theme || 'light';
 const curSkin = document.documentElement.dataset.skin || 'atelier';
 const curPal = document.documentElement.dataset.palette || 'amber';
 const activeMoodId =
  COLOR_MOOD_PRESETS.find((m) => m.theme === curTheme && m.skin === curSkin && m.palette === curPal)?.id || '';

 const rawSavedStage = String(savedProfile.stage || '').trim();
 const matchedStage = EDUCATION_TAXONOMY.find(
  (s) => s.id === rawSavedStage || s.label === rawSavedStage || s.label_en === rawSavedStage || s.label_ja === rawSavedStage
 );
 let pickedStage = matchedStage ? matchedStage.id : '大学本科';
 const getStageObj = () => getLocalizedStageView(EDUCATION_TAXONOMY.find((s) => s.id === pickedStage) || EDUCATION_TAXONOMY[3], uiLang);

 const initSt = getStageObj();
 let pickedGrade = savedProfile.grade && initSt.grades.includes(savedProfile.grade) ? savedProfile.grade : initSt.grades[1] || initSt.grades[0];
 let pickedMajor = savedProfile.major && initSt.majors.includes(savedProfile.major) ? savedProfile.major : initSt.majors[0];
 let pickedMin = Number(savedProfile.daily_minutes) || 60;
 const selectedTracks = new Set(Array.isArray(savedProfile.learning_tracks) ? savedProfile.learning_tracks : []);
 let actionCommitted = false;

 openModal({
  title: tx('填一下你的学习阶段与在学方向', 'Tell us your study stage & focus', '学習段階と専攻・テーマを設定'),
  width: 680,
  bodyHTML: `
   <div style="display:grid;gap:14px">
    <div class="row-between" style="flex-wrap:wrap;gap:12px;align-items:center">
     <div style="display:flex;align-items:center;gap:12px;flex:1;min-width:240px">
      <div id="obBrandEmblemHost" style="flex:none">${renderLayeredBrandSVG({ size: 46, animated: savedProfile.onboarded === false, interactive: true, title: '知络 KnowWeave' })}</div>
      <p class="muted" style="margin:0;font-size:13px;line-height:1.65;flex:1;min-width:180px">
       ${esc(tx(
        '优先接入云端大模型或常见包月套餐账号（百炼 Token Plan / 千问 / 智谱 Coding Plan / DeepSeek 等）；暂未准备密钥也可直接以离线演示模式零报错体验全部功能。',
        'Start by connecting a cloud LLM or subscription plan (Bailian Token Plan, Zhipu Coding Plan, DeepSeek, OpenAI, Claude) — or skip keys to explore every section in honest zero-error Offline Demo Mode.',
        'まずはクラウドLLMや月額プラン（Token Plan / Coding Plan / DeepSeek 等）を接続しましょう。キー未設定でもオフラインデモモードで全機能をエラーなく試せます。'
       ))}
      </p>
     </div>
     <div class="seg" id="obLangSeg" aria-label="Interface language" style="flex:none">
      <button type="button" data-ob-lang="zh-CN" class="${uiLang === 'zh-CN' ? 'on' : ''}">中文</button>
      <button type="button" data-ob-lang="en" class="${uiLang === 'en' ? 'on' : ''}">EN</button>
      <button type="button" data-ob-lang="ja" class="${uiLang === 'ja' ? 'on' : ''}">日本語</button>
     </div>
    </div>

    <details class="card" id="obCloudGuideCard" ${isDemoNow ? 'open' : ''} style="padding:11px 15px;border-color:${isDemoNow ? 'var(--accent)' : 'var(--line)'}">
     <summary class="row-between" style="flex-wrap:wrap;gap:8px;cursor:pointer;list-style:none">
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
       <b style="font-size:13.5px">${esc(tx('0. 云端大模型与包月套餐', '0. Cloud LLM & Plan Setup', '0. クラウドLLM設定'))}</b>
       <span class="chip ${isDemoNow ? 'warn' : 'ok'}" id="obDemoModeBadge">${
        isDemoNow
         ? esc(tx('当前：离线演示模式（未配密钥，可无报错体验）', 'Offline Demo Mode (No key, zero-error)', 'オフラインデモモード（キー未設定）'))
         : esc(tx('已接入实时 AI 模型（点此可展开切换）', 'Live AI Model Active (click to switch)', 'オンラインモデル接続済み'))
       }</span>
      </div>
      <button type="button" class="btn sm ghost" id="btnObJumpModels">${esc(tx('进入完整模型工坊 →', 'Open Models Studio →', 'モデル設定へ →'))}</button>
     </summary>
     <div style="display:grid;gap:10px;margin-top:10px">
     <div style="display:grid;gap:6px">
      <div class="tiny">${esc(tx('包月与套餐轨（按每日次数与 Token 额度管理，不显示虚构美元）：', 'Subscription / Plan Track (daily call & token quotas, no phantom USD):', '月額プラン（回数・トークン上限管理）：'))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px" id="obPlanPresetRow">
       ${ONBOARDING_CLOUD_PRESETS.filter((p) => p.billing_mode === 'subscription')
        .map((p) => `<button type="button" class="btn sm kw-ob-chip" data-ob-cloud-preset="${esc(p.id)}">${esc(p.label)}</button>`)
        .join('')}
      </div>
      <div class="tiny" style="margin-top:2px">${esc(tx('按量计费轨（可编辑参考单价与每日金额红线）：', 'Pay-As-You-Go Track (editable reference pricing & daily USD cap):', '従量課金（編集可能な参考単価・日次上限）：'))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px" id="obPaygPresetRow">
       ${ONBOARDING_CLOUD_PRESETS.filter((p) => p.billing_mode === 'payg')
        .map((p) => `<button type="button" class="btn sm kw-ob-chip" data-ob-cloud-preset="${esc(p.id)}">${esc(p.label)}</button>`)
        .join('')}
      </div>
     </div>
     <div id="obQuickModelBox" class="kw-u-grid hidden" style="padding:10px 12px;border-radius:10px;background:var(--bg-subtle);border:1px solid var(--line);gap:8px">
      <div class="row-between" style="flex-wrap:wrap;gap:6px">
       <span class="tiny" id="obQuickPresetMeta" style="color:var(--ink-2)"></span>
       <a id="obQuickConsoleLink" class="btn sm ghost" href="#" target="_blank" rel="noopener noreferrer">${esc(tx('去控制台获取 Key ↗', 'Get API Key ↗', 'キー取得 ↗'))}</a>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(190px, 1fr));gap:8px">
       <input class="input mono" type="password" id="obQuickApiKey" autocomplete="off" placeholder="${esc(tx('粘贴 API 密钥（仅加密保存在本机）', 'Paste API key (stored securely on device)', 'APIキーを貼り付け（端末内に暗号化保存）'))}">
       <div style="display:flex;gap:6px">
        <input class="input mono" id="obQuickModelId" style="flex:1;min-width:0" placeholder="${esc(tx('输入模型 ID 或点发现', 'Model ID or click Discover', 'モデルIDを入力または取得'))}">
        <button type="button" class="btn sm" id="btnObQuickDiscover">${esc(tx('发现模型', 'Discover', '取得'))}</button>
       </div>
      </div>
      <div class="row-between" style="flex-wrap:wrap;gap:8px">
       <span class="tiny" id="obQuickCloudStatus" style="color:var(--accent)"></span>
       <button type="button" class="btn sm primary" id="btnObQuickSaveModel">${esc(tx('保存并设为默认模型', 'Save & Activate Model', '保存して有効化'))}</button>
      </div>
     </div>
     <div class="tiny" style="color:var(--ink-3)">${esc(tx('后台任务不调用本地模型已开启：未手动选中本地模型时，绝不会在后台私自唤醒本地模型服务（Ollama / LM Studio / llama.cpp / vLLM 等）占用算力。', 'Background Local-Model Lock active: local model services (Ollama / LM Studio / llama.cpp / vLLM, etc.) are never contacted unless explicitly selected.', 'ローカルモデル自動起動防止ロック有効：明示選択しない限りローカル推論は起動しません。'))}</div>
     </div>
    </details>

    <div class="card" style="padding:14px 16px;display:grid;gap:13px">
     <div>
      <div class="row-between" style="margin-bottom:6px;gap:8px;flex-wrap:wrap">
       <div class="tiny">${esc(tx('初始界面配色（点击即时预览，之后可随时在设置微调）', 'Initial Color Theme (live preview, tweak anytime in Settings)', '初期配色（タップで即時切替・後から設定で調整可能）'))}</div>
      </div>
      <div class="kw-mood-grid" id="obMoodGrid">
       ${COLOR_MOOD_PRESETS.map((mp) => {
        const lbl = isEn ? mp.label_en : isJa ? mp.label_ja : mp.label;
        const sub = isEn ? mp.sub_en : isJa ? mp.sub_ja : mp.sub;
        return `<button type="button" class="kw-mood-card ${mp.id === activeMoodId ? 'on' : ''}" data-ob-mood="${esc(mp.id)}" aria-pressed="${mp.id === activeMoodId ? 'true' : 'false'}">
         <span class="kw-mood-bar" aria-hidden="true">${mp.swatches.map((c) => `<i style="background:${esc(c)}"></i>`).join('')}</span>
         <span class="kw-mood-meta">
          <span class="kw-mood-name">${esc(lbl)}</span>
          <span class="kw-mood-sub">${esc(sub)}</span>
         </span>
        </button>`;
       }).join('')}
      </div>
     </div>

     <div>
      <div class="tiny" style="margin-bottom:6px">${esc(tx('1. 当前阶段', '1. Current Stage', '1. 現在の学習段階'))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px" id="obStageBox"></div>
     </div>

     <div>
      <div class="tiny" style="margin-bottom:6px">${esc(tx('2. 所在年级或进度', '2. Grade / Level', '2. 学年・レベル'))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px" id="obGradeBox"></div>
     </div>

     <div>
      <div class="row-between" style="margin-bottom:6px">
       <div class="tiny">${esc(tx('3. 主修背景或当前主线方向', '3. Major or Main Study Focus', '3. 専攻・メイン学習テーマ'))}</div>
       <span class="tiny kw-u-inline hidden" id="obCustomMajorHint" style="color:var(--accent)">${esc(tx('当前使用自定义主方向', 'Using custom focus', 'カスタム設定中'))}</span>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px" id="obMajorBox"></div>
      <input class="input" id="obCustomMajor" placeholder="${esc(tx('也可直接填写任意主线方向，如通信工程、数学建模、前端开发、自由探索', 'Or type any custom focus, e.g. Computer Science, Embedded Systems, Calculus', '自由入力も可能（例：情報工学、微積分、組み込み開発）'))}" autocomplete="off">
     </div>

     <div>
      <div class="tiny" style="margin-bottom:6px">${esc(tx('4. 同时在学的跨学科方向或支线任务（可多选，不限专业）', '4. Parallel / Cross-disciplinary Tracks (optional, multi-select)', '4. 並行して学ぶ他分野・サブテーマ（複数選択可）'))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px" id="obTracksBox"></div>
      <input class="input" id="obCustomTracks" placeholder="${esc(tx('补充其他想学的任务（用逗号分隔，例如：英语六级, 摄影光学, Rust编程）', 'Add other tracks separated by commas (e.g. Rust, Linear Algebra, Japanese)', '他のテーマをカンマ区切りで追加（例：Rust, 線形代数）'))}" autocomplete="off">
     </div>

     <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(220px, 1fr));gap:12px;align-items:start">
      <div>
       <div class="tiny" style="margin-bottom:4px">${esc(tx('你的称呼（选填）', 'Your Display Name (optional)', 'お名前・ニックネーム（任意）'))}</div>
       <input class="input" id="obName" value="${esc(savedProfile.display_name || '')}" placeholder="${esc(tx('留空默认显示年级与主方向', 'Leave blank to use level & focus', '空欄の場合は学年と専攻を表示'))}" autocomplete="off">
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">${esc(tx('每日总学习时长（可点选或输入任意正整数分钟）', 'Daily Study Goal (minutes)', '1日の学習時間目安（分）'))}</div>
       <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
        <div class="seg" id="obMinSeg">
         ${[30, 60, 90, 120, 180]
          .map((m) => `<button type="button" data-min="${m}" class="${m === pickedMin ? 'on' : ''}">${m} ${esc(tx('分', 'm', '分'))}</button>`)
          .join('')}
        </div>
        <div style="display:flex;align-items:center;gap:4px">
         <input class="input" type="number" id="obCustomMinutes" min="1" max="720" step="1"
             value="${pickedMin}" style="width:76px;height:30px;text-align:center" aria-label="${esc(tx('自定义每日学习时长（分钟）', 'Custom daily study minutes', 'カスタム学習時間（分）'))}">
         <span class="tiny">${esc(tx('分钟', 'min', '分'))}</span>
        </div>
       </div>
       <div class="field-err hidden" id="obMinErr"></div>
      </div>
     </div>

     <div class="tiny" id="obStatusMsg" style="color:var(--accent)"></div>
    </div>
   </div>
  `,
  footHTML: `
   <button type="button" class="btn sm ghost" id="btnObSkip" title="${esc(tx('不填学段与专业，直接以纯净空白工作台开始', 'Start with a clean neutral workspace without setting a profile', '未設定のままクリーンな学習画面から開始'))}">${esc(tx('先跳过，直接开始', 'Skip for Now', 'スキップして開始'))}</button>
   <button type="button" class="btn sm ghost" id="btnObDemo">${esc(tx('顺手导入基础题库', 'Import Starter Pack & Demo', '基礎問題集とサンプルを導入'))}</button>
   <div style="display:flex;gap:8px;margin-left:auto;flex-wrap:wrap">
    <button type="button" class="btn" id="btnObBlank">${esc(tx('先保存设置', 'Save & Start Clean', '設定を保存して開始'))}</button>
    <button type="button" class="btn primary" id="btnObAiStart">${esc(tx('保存并让 AI 排好今天计划', 'Save & Build AI Study Plan', '保存してAI学習計画を作成'))}</button>
   </div>
  `,
  onClose: () => {
   if (savedProfile.onboarded === false && !actionCommitted) {
    api.put('/api/system/preferences', { profile: { onboarded: true } }).catch(() => {});
   }
  },
  onMount: (mRoot, close) => {
   const brandHost = mRoot.querySelector('#obBrandEmblemHost');
   if (brandHost) {
    mountBrandIntro(brandHost, { autoPlay: savedProfile.onboarded === false, replayOnClick: true, fastForwardScope: mRoot });
   }
   const quickBox = mRoot.querySelector('#obQuickModelBox');
   const quickMeta = mRoot.querySelector('#obQuickPresetMeta');
   const quickConsole = mRoot.querySelector('#obQuickConsoleLink');
   const quickKeyInp = mRoot.querySelector('#obQuickApiKey');
   const quickMidInp = mRoot.querySelector('#obQuickModelId');
   const quickStatus = mRoot.querySelector('#obQuickCloudStatus');
   const syncQuickPreset = (pid) => {
    const pr = ONBOARDING_CLOUD_PRESETS.find((x) => x.id === pid) || ONBOARDING_CLOUD_PRESETS[0];
    pickedCloudPresetId = pr.id;
    mRoot.querySelectorAll('[data-ob-cloud-preset]').forEach((b) => {
     b.classList.toggle('on', cloudSetupOpen && b.dataset.obCloudPreset === pr.id);
    });
    quickBox?.classList.toggle('hidden', !cloudSetupOpen);
    if (quickMeta) quickMeta.textContent = `${pr.label} · ${pr.hint}`;
    if (quickConsole) quickConsole.href = pr.console_url;
   };
   mRoot.querySelectorAll('[data-ob-cloud-preset]').forEach((btn) => {
    btn.onclick = () => {
     const pid = btn.dataset.obCloudPreset;
     if (cloudSetupOpen && pickedCloudPresetId === pid) {
      cloudSetupOpen = false;
     } else {
      cloudSetupOpen = true;
      pickedCloudPresetId = pid;
     }
     syncQuickPreset(pickedCloudPresetId);
     if (cloudSetupOpen) quickKeyInp?.focus();
    };
   });
   mRoot.querySelector('#btnObJumpModels')?.addEventListener('click', () => {
    close();
    app?.switchView?.('studio', 'models');
   });
   mRoot.querySelector('#btnObQuickDiscover')?.addEventListener('click', async (ev) => {
    const pr = ONBOARDING_CLOUD_PRESETS.find((x) => x.id === pickedCloudPresetId) || ONBOARDING_CLOUD_PRESETS[0];
    const kVal = (quickKeyInp?.value || '').trim();
    if (!kVal) {
     if (quickStatus) quickStatus.textContent = tx('请先粘贴 API 密钥再自动发现可用模型', 'Paste your API key first to discover models', '先にAPIキーを貼り付けてください');
     quickKeyInp?.focus();
     return;
    }
    const b = ev.currentTarget;
    const orig = b.textContent;
    b.disabled = true;
    b.textContent = tx('探测中…', 'Probing…', '取得中…');
    try {
     const res = await api.post('/api/system/models/discover', {
      provider_id: pr.id,
      protocol: pr.provider,
      base_url: pr.base_url,
      api_key: kVal,
     });
     if (res.ok && Array.isArray(res.models) && res.models.length) {
      const firstId = res.models[0]?.id || '';
      if (quickMidInp && firstId) quickMidInp.value = firstId;
      if (quickStatus) {
       quickStatus.style.color = 'var(--ok)';
       quickStatus.textContent = tx(`已发现 ${res.models.length} 个模型，已预填 ${firstId}`, `Found ${res.models.length} models (prefilled ${firstId})`, `${res.models.length}件取得（${firstId}）`);
      }
     } else if (quickStatus) {
      quickStatus.style.color = 'var(--err)';
      quickStatus.textContent = res.warning || tx('未能拉取模型目录，可直接手动输入模型 ID', 'Could not list models; enter model ID manually', '一覧取得不可。モデルIDを手入力してください');
     }
    } catch (err) {
     if (quickStatus) {
      quickStatus.style.color = 'var(--err)';
      quickStatus.textContent = err?.message || tx('发现失败', 'Discovery failed', '取得に失敗しました');
     }
    } finally {
     b.disabled = false;
     b.textContent = orig;
    }
   });
   mRoot.querySelector('#btnObQuickSaveModel')?.addEventListener('click', async (ev) => {
    const pr = ONBOARDING_CLOUD_PRESETS.find((x) => x.id === pickedCloudPresetId) || ONBOARDING_CLOUD_PRESETS[0];
    const kVal = (quickKeyInp?.value || '').trim();
    const midVal = (quickMidInp?.value || '').trim();
    if (!kVal) {
     if (quickStatus) {
      quickStatus.style.color = 'var(--err)';
      quickStatus.textContent = tx('请先粘贴 API 密钥', 'Please paste an API key first', 'APIキーを入力してください');
     }
     quickKeyInp?.focus();
     return;
    }
    if (!midVal) {
     if (quickStatus) {
      quickStatus.style.color = 'var(--err)';
      quickStatus.textContent = tx('请填写模型 ID 或先点“发现模型”', 'Enter a model ID or click Discover first', 'モデルIDを入力してください');
     }
     quickMidInp?.focus();
     return;
    }
    const b = ev.currentTarget;
    b.disabled = true;
    try {
     const saved = await api.post('/api/system/models', {
      name: midVal,
      provider: pr.provider,
      base_url: pr.base_url,
      model: midVal,
      api_key: kVal,
      extra: {
       provider_id: pr.id,
       provider_label: pr.label,
       source_kind: 'third_party',
       billing_mode: pr.billing_mode,
      },
     });
     if (saved?.id) {
      await api.put('/api/system/routes', {
       routes: {
        chat: saved.id,
        tutor: saved.id,
        quiz: saved.id,
        summarize: saved.id,
        extract: saved.id,
        title: saved.id,
        verify: saved.id,
       },
      });
     }
     await app?.chat?.refreshMeta?.();
     await syncGlobalDemoModeIndicator(app);
     const badge = mRoot.querySelector('#obDemoModeBadge');
     if (badge) {
      badge.className = 'chip ok';
      badge.textContent = tx(`已启用 ${midVal}`, `Active: ${midVal}`, `有効：${midVal}`);
     }
     if (quickStatus) {
      quickStatus.style.color = 'var(--ok)';
      quickStatus.textContent = tx(`已保存并切换默认模型为 ${midVal}`, `Saved and activated ${midVal}`, `${midVal} を保存して有効化しました`);
     }
     toast(tx(`已接入模型 ${midVal}`, `Connected model ${midVal}`, `${midVal} を接続しました`), '✓');
    } catch (err) {
     if (quickStatus) {
      quickStatus.style.color = 'var(--err)';
      quickStatus.textContent = err?.message || tx('保存模型失败', 'Failed to save model', '保存に失敗しました');
     }
    } finally {
     b.disabled = false;
    }
   });

   mRoot.querySelector('#obMoodGrid')?.addEventListener('click', (ev) => {
    const card = ev.target.closest('[data-ob-mood]');
    if (!card) return;
    const preset = COLOR_MOOD_PRESETS.find((m) => m.id === card.dataset.obMood);
    if (!preset) return;
    mRoot.querySelectorAll('#obMoodGrid .kw-mood-card').forEach((x) => {
     const on = x === card;
     x.classList.toggle('on', on);
     x.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    app?.applySkin?.(preset.skin, { persist: false });
    app?.applyTheme?.(preset.theme, ev.clientX, ev.clientY, { persist: false });
    app?.applyPalette?.(preset.palette, '', { persist: false });
    app?.persistAppearancePatch?.({
     theme: preset.theme,
     ui_skin: preset.skin,
     palette: preset.palette,
     custom_accent: '',
    });
   });
   mRoot.querySelector('#obLangSeg')?.addEventListener('click', async (ev) => {
    const b = ev.target.closest('[data-ob-lang]');
    if (!b) return;
    const nextLang = b.dataset.obLang;
    setUiLang(nextLang);
    try {
     await api.put('/api/system/preferences', { appearance: { language: nextLang } });
    } catch {}
    app?.applyLanguage?.(nextLang);
    close();
    openOnboardingModal(app, onFinished);
   });
   const stageBox = mRoot.querySelector('#obStageBox');
   const gradeBox = mRoot.querySelector('#obGradeBox');
   const majorBox = mRoot.querySelector('#obMajorBox');
   const customMajorInp = mRoot.querySelector('#obCustomMajor');

   if (savedProfile.major && !getStageObj().majors.includes(savedProfile.major)) {
    customMajorInp.value = savedProfile.major;
   }

   const renderSelectors = () => {
    const stObj = getStageObj();
    if (!stObj.grades.includes(pickedGrade)) pickedGrade = stObj.grades[0];
    if (!stObj.majors.includes(pickedMajor) && !customMajorInp.value.trim()) {
     pickedMajor = stObj.majors[0];
    }

    stageBox.innerHTML = EDUCATION_TAXONOMY.map((s) => {
     const sv = getLocalizedStageView(s, uiLang);
     return `<button type="button" class="btn sm kw-ob-chip ${s.id === pickedStage ? 'on' : ''}" data-pick-stage="${esc(s.id)}">${esc(sv.label)}</button>`;
    }).join('');

    gradeBox.innerHTML = stObj.grades
     .map(
      (g) =>
       `<button type="button" class="btn sm kw-ob-chip ${g === pickedGrade ? 'on' : ''}" data-pick-grade="${esc(g)}">${esc(g)}</button>`
     )
     .join('');

    const typed = customMajorInp.value.trim();
    const customHint = mRoot.querySelector('#obCustomMajorHint');
    customHint?.classList.toggle('hidden', !typed);
    customMajorInp.style.borderColor = typed ? 'var(--accent)' : '';
    majorBox.innerHTML = stObj.majors
     .map(
      (mj) =>
       `<button type="button" class="btn sm kw-ob-chip ${!typed && mj === pickedMajor ? 'on' : 'chip-dimmed'}" data-pick-major="${esc(mj)}">${esc(mj)}</button>`
     )
     .join('');

    stageBox.querySelectorAll('[data-pick-stage]').forEach((b) => {
     b.onclick = () => {
      pickedStage = b.dataset.pickStage;
      const nextObj = getStageObj();
      pickedGrade = nextObj.grades[0];
      pickedMajor = nextObj.majors[0];
      customMajorInp.value = '';
      renderSelectors();
     };
    });

    gradeBox.querySelectorAll('[data-pick-grade]').forEach((b) => {
     b.onclick = () => {
      pickedGrade = b.dataset.pickGrade;
      renderSelectors();
     };
    });

    majorBox.querySelectorAll('[data-pick-major]').forEach((b) => {
     b.onclick = () => {
      pickedMajor = b.dataset.pickMajor;
      customMajorInp.value = '';
      renderSelectors();
     };
    });
   };

   const tracksBox = mRoot.querySelector('#obTracksBox');
   const customTracksInp = mRoot.querySelector('#obCustomTracks');
   const extraSavedTracks = Array.from(selectedTracks).filter((t) => !localizedTracks.includes(t));
   if (extraSavedTracks.length && customTracksInp) {
    customTracksInp.value = extraSavedTracks.join(', ');
   }
   const renderTrackChips = () => {
    if (!tracksBox) return;
    tracksBox.innerHTML = localizedTracks.map(
     (tr) => `<button type="button" class="btn sm kw-ob-chip ${selectedTracks.has(tr) ? 'on' : ''}" data-pick-track="${esc(tr)}">${esc(tr)}</button>`
    ).join('');
    tracksBox.querySelectorAll('[data-pick-track]').forEach((b) => {
     b.onclick = () => {
      const tr = b.dataset.pickTrack;
      if (selectedTracks.has(tr)) selectedTracks.delete(tr);
      else selectedTracks.add(tr);
      renderTrackChips();
     };
    });
   };
   renderTrackChips();

   customMajorInp.addEventListener('input', () => renderSelectors());
   renderSelectors();

   const minInp = mRoot.querySelector('#obCustomMinutes');
   const minErr = mRoot.querySelector('#obMinErr');
   let minValid = true;

   const syncMinuteUI = (valStr, fromChip = false) => {
    const res = validatePositiveIntMinutes(valStr);
    minValid = res.ok;
    if (res.ok) {
     pickedMin = res.value;
     minErr.classList.add('hidden');
     minInp.style.borderColor = '';
     mRoot.querySelectorAll('#obMinSeg button').forEach((x) => {
      x.classList.toggle('on', Number(x.dataset.min) === pickedMin);
     });
    } else {
     minErr.textContent = res.error;
     minErr.classList.remove('hidden');
     minInp.style.borderColor = 'var(--err)';
     if (!fromChip) {
      mRoot.querySelectorAll('#obMinSeg button').forEach((x) => x.classList.remove('on'));
     }
    }
    return res.ok;
   };

   mRoot.querySelector('#obMinSeg')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-min]');
    if (!b) return;
    const v = Number(b.dataset.min);
    if (minInp) minInp.value = String(v);
    syncMinuteUI(v, true);
   });

   minInp?.addEventListener('input', () => syncMinuteUI(minInp.value, false));

   const persistIdentity = async ({ seedStarter = true } = {}) => {
    if (!syncMinuteUI(minInp?.value ?? pickedMin)) {
     throw new Error(minErr?.textContent || '请输入有效的每日学习时长');
    }
    const finalMajor = customMajorInp.value.trim() || pickedMajor;
    const rawName = mRoot.querySelector('#obName').value.trim();
    const displayLabel = rawName || `${pickedGrade} · ${finalMajor}`;
    const stObj = getStageObj();
    const stageLabel = stObj.label;
    const typedTracks = (customTracksInp?.value || '')
     .split(/[,，、;；]+/)
     .map((x) => x.trim())
     .filter(Boolean);
    const allTracks = Array.from(new Set([...Array.from(selectedTracks).filter((t) => localizedTracks.includes(t)), ...typedTracks]));

    const profilePatch = {
     display_name: displayLabel,
     stage: stageLabel,
     grade: pickedGrade,
     major: finalMajor,
     learning_tracks: allTracks,
     bio: [stageLabel, pickedGrade, finalMajor, ...allTracks].filter(Boolean).join(' '),
     daily_minutes: pickedMin,
     onboarded: true,
    };

    let prefs;
    if (isMobileUnconfigured()) {
     prefs = await saveLocalUserPreferencesForSync({ profile: profilePatch });
    } else {
     try {
      prefs = await api.put('/api/system/preferences', {
       profile: profilePatch,
       profile_updated_at: Date.now(),
      });
     } catch (e) {
      if (e?.isOffline) {
       prefs = await saveLocalUserPreferencesForSync({ profile: profilePatch });
      } else {
       throw e;
      }
     }
    }

    const goalSummary = isEn
     ? `${stageLabel} ${pickedGrade} ${finalMajor}${allTracks.length ? ` + ${allTracks.slice(0, 3).join(', ')}` : ''}`
     : isJa
     ? `${stageLabel} ${pickedGrade} ${finalMajor}${allTracks.length ? `・${allTracks.slice(0, 3).join('、')}` : ''}`
     : `${stageLabel} ${pickedGrade} ${finalMajor}${allTracks.length ? ` 及 ${allTracks.slice(0, 3).join('、')}` : ''}`;

    if (!isMobileUnconfigured()) {
     await api.put('/api/learn/profile', {
      name: displayLabel,
      stage: stageLabel,
      grade: pickedGrade,
      major: finalMajor,
      learning_tracks: allTracks,
      goal: goalSummary,
      daily_minutes: pickedMin,
      prefs: { ...stObj.defaultPrefs, custom_note: '', rules: stObj.defaultRules || [] },
      seed_starter: Boolean(seedStarter),
     }).catch(() => {});
    }

    actionCommitted = true;
    app.applyUserPreferences(prefs, { persist: true });
    return { finalMajor, displayLabel, stageLabel };
   };

   // 什么都不填，直接以纯净中立工作台进入（绝不暗中套用大学本科/电子与嵌入式默认身份）
   mRoot.querySelector('#btnObSkip').onclick = async () => {
    try {
     actionCommitted = true;
     const skipProf = {
      display_name: savedProfile.display_name || '',
      stage: '',
      grade: '',
      major: '',
      learning_tracks: [],
      bio: '',
      onboarded: true,
     };
     let prefs;
     if (isMobileUnconfigured()) {
      prefs = await saveLocalUserPreferencesForSync({ profile: skipProf });
     } else {
      try {
       prefs = await api.post('/api/system/onboarding/skip', {});
      } catch (e) {
       if (e?.isOffline) prefs = await saveLocalUserPreferencesForSync({ profile: skipProf });
       else throw e;
      }
     }
     cacheSet('daily_bundle', null);
     app?.applyUserPreferences?.(prefs, { persist: true });
     close();
     toast(tx('已跳过身份填写，你可以直接开始提问、写笔记或随时在左上角设置方向', 'Skipped setup — start chatting or writing notes anytime', '設定をスキップしました。いつでも自由に始められます'), '✓', 3400);
     await onFinished?.();
    } catch (err) {
     toast(err.message || '跳过失败', '△');
    }
   };

   // 直接保存身份进入（不自动塞入默认起步主线，保持全新用户干净起点）
   mRoot.querySelector('#btnObBlank').onclick = async () => {
    try {
     const { finalMajor } = await persistIdentity({ seedStarter: false });
     cacheSet('daily_bundle', null);
     close();
     toast(
      tx(
       `已按 ${pickedGrade} · ${finalMajor}（每日 ${pickedMin} 分钟）调整导师深度与起步任务；如需完整知识树，可点击 制定目标 或让 AI 生成首轮计划。`,
       `Saved profile: ${pickedGrade} · ${finalMajor} (${pickedMin} min/day). Use Set Goal anytime to build a full knowledge plan.`,
       `${pickedGrade}・${finalMajor}（1日${pickedMin}分）で設定を保存しました。必要に応じて目標設定からAI学習計画を作成できます。`
      ),
      '✓',
      5200
     );
     await onFinished?.();
    } catch (err) {
     toast(err.message || tx('请检查输入项', 'Please check your input', '入力内容を確認してください'), '△');
    }
   };

   // 保存并由 AI 按学段年级专业生成首轮计划
   mRoot.querySelector('#btnObAiStart').onclick = async (e) => {
    const btn = e.currentTarget;
    const statusEl = mRoot.querySelector('#obStatusMsg');
    if (!syncMinuteUI(minInp?.value ?? pickedMin)) {
     toast(minErr?.textContent || tx('请输入有效的每日学习时长', 'Please enter a valid daily study duration', '有効な学習時間を入力してください'), '△');
     return;
    }
    btn.disabled = true;
    btn.textContent = tx('正在按学段与专业生成计划…', 'Building your AI study plan…', 'AI学習計画を作成中…');
    try {
     const { finalMajor, stageLabel } = await persistIdentity();
     statusEl.textContent = tx(
      `正在根据 ${stageLabel} ${pickedGrade} ${finalMajor} 拆解核心知识脉络与今日计划…`,
      `Mapping core concepts and today's plan for ${stageLabel} · ${pickedGrade} · ${finalMajor}…`,
      `${stageLabel} ${pickedGrade} ${finalMajor} に合わせて概念マップと今日の計画を生成中…`
     );
     const goalTitle = isEn
      ? `${pickedGrade} ${finalMajor} Core Study Plan`
      : isJa
      ? `${pickedGrade} ${finalMajor} コア学習計画`
      : `${pickedGrade}${finalMajor}核心学习计划`;
     const bgText = isEn
      ? `Learner is at ${stageLabel} (${pickedGrade}), focusing on ${finalMajor}. Match syllabus rigor and depth accordingly.`
      : isJa
      ? `学習者は${stageLabel}（${pickedGrade}）、専攻・テーマは${finalMajor}です。対応する難易度とカリキュラムに合わせてください。`
      : `学生当前为${stageLabel}${pickedGrade}，专业或学科方向为${finalMajor}，请匹配对应教学大纲与难度。`;
     const res = await api.post('/api/learn/goals/ai-plan', {
      title: goalTitle,
      target_date: defaultTargetDate(60),
      daily_minutes: pickedMin,
      stage: stageLabel,
      grade: pickedGrade,
      major: finalMajor,
      background: bgText,
     });
     cacheSet('daily_bundle', null);
     close();
     toast(
      tx(
       `已为 ${pickedGrade} ${finalMajor} 生成 ${res.concepts?.length || 0} 个知识节点与今日计划`,
       `Generated ${res.concepts?.length || 0} concept nodes and today's plan for ${pickedGrade} ${finalMajor}`,
       `${pickedGrade} ${finalMajor} 向けに ${res.concepts?.length || 0} 件のノードと今日の計画を作成しました`
      )
     );
     await onFinished?.();
    } catch (err) {
     btn.disabled = false;
     btn.textContent = tx('保存并让 AI 排好今天计划', 'Save & Build AI Study Plan', '保存してAI学習計画を作成');
     statusEl.textContent = tx(
      `生成提示：${err.message || '可先点击保存直接进入'}`,
      `Note: ${err.message || 'You can save and start clean instead'}`,
      `ヒント：${err.message || '先に設定を保存して開始できます'}`
     );
    }
   };

   // 加载多学科基础题库与示例数据体验
   mRoot.querySelector('#btnObDemo').onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = tx('正在导入题库…', 'Importing starter packs…', '問題集を導入中…');
    try {
     await persistIdentity({ seedStarter: false });
     await Promise.all([
      api.post('/api/learn/question-banks/install', { bank_id: 'all' }).catch(() => {}),
      api.post('/api/system/seed-demo', {}).catch(() => {}),
     ]);
     await persistIdentity({ seedStarter: false });
     cacheSet('daily_bundle', null);
     close();
     toast(tx('已导入 5 科精选基础题库与示例笔记', 'Imported 5 starter question banks & sample notes', '5教科の基礎問題集とサンプルノートを導入しました'), '✓');
     await onFinished?.();
    } catch (err) {
     btn.disabled = false;
     btn.textContent = tx('顺手导入基础题库', 'Import Starter Pack & Demo', '基礎問題集とサンプルを導入');
     toast(err.message || tx('导入失败，请稍后重试', 'Import failed, please retry', '導入に失敗しました'), '△');
    }
   };
  },
 });
}

/* ==================== 2. 学习目标制定与管理面板 ==================== */
export async function openGoalPlannerModal(app, onChanged) {
 let goals = [];
 let learnerProf = {};
 try {
  [goals, learnerProf] = await Promise.all([
   api.get('/api/learn/goals?active_only=false'),
   api.get('/api/learn/profile').catch(() => ({})),
  ]);
 } catch {}

 const identityBadge = [learnerProf.stage, learnerProf.grade, learnerProf.major].filter(Boolean).join(' · ');

 const activeGoalsCnt = (goals || []).filter((g) => g && g.active !== false).length;

 openModal({
  title: '多任务学习总安排与目标管理',
  width: 660,
  bodyHTML: `
   <div style="display:grid;gap:14px">
    <div class="row-between" style="flex-wrap:wrap;gap:8px">
     <div>
      <b style="font-size:13.5px" id="goalModalCountTitle">当前并行学习任务 (${activeGoalsCnt})</b>
      <div class="tiny">可同时保持多个跨学科任务进行中，系统会统筹分配你的每日学习计划</div>
     </div>
     <button type="button" class="btn sm kw-goal-identity-btn" id="btnSwitchEduIdentity">
      ${identityBadge ? `背景：${esc(identityBadge)}（修改多元方向）` : '设置学段与多元方向'}
     </button>
    </div>

    <div id="goalListBox" style="display:grid;gap:8px"></div>

    <div class="divider" style="margin:2px 0"></div>

    <div class="card" style="padding:14px 16px">
     <div class="row-between" style="margin-bottom:10px">
      <b style="font-size:14px">新增一项学习任务 / 目标</b>
      <span class="chip accent">支持跨学科自由添加 · AI 自动拆解路径</span>
     </div>
     <div style="display:grid;gap:10px">
      <div>
       <div class="tiny" style="margin-bottom:4px">目标名称</div>
       <input class="input" id="ngTitle" placeholder="例如：期末微积分冲刺、掌握 FreeRTOS 内核与驱动、中考物理力学专项">
      </div>
      <div class="kw-goal-two-col">
       <div>
        <div class="tiny" style="margin-bottom:4px">目标日期（可选）</div>
        <input class="input" type="date" id="ngDate" value="${defaultTargetDate(45)}">
       </div>
       <div>
        <div class="tiny" style="margin-bottom:4px">每日计划时长（分钟）</div>
        <input class="input" type="number" id="ngMinutes" value="${learnerProf.daily_minutes || 60}" min="1" max="720" step="1">
        <div class="field-err hidden" id="ngMinErr"></div>
       </div>
      </div>
      <div>
       <div class="tiny" style="margin-bottom:4px">补充说明、学习偏好或指定知识点（选填）</div>
       <input class="input" id="ngExtra" placeholder="例如：先机制推导再刷题；重点突破定时器与中断管理">
      </div>
      <div class="tiny" id="ngStatus" style="color:var(--accent)"></div>
      <div id="ngPostSavePrompt" class="kw-u-flex hidden" style="padding:10px 12px;border-radius:10px;border:1px solid var(--accent);background:var(--accent-soft);align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
       <span style="font-size:13px">目标已记下。要不要现在让 AI 拆成今日任务与前置节点？</span>
       <button type="button" class="btn sm primary" id="btnNgQuickAiSplit">立即让 AI 拆解 →</button>
      </div>
     </div>
    </div>
   </div>
  `,
  footHTML: `
   <button type="button" class="btn ghost" id="btnManualCreateGoal">仅保存目标</button>
   <button type="button" class="btn primary" id="btnAiCreateGoal">AI 拆解路径并排入今日计划</button>
  `,
  onMount: (mRoot, close) => {
   const listBox = mRoot.querySelector('#goalListBox');

   mRoot.querySelector('#btnSwitchEduIdentity').onclick = () => {
    close();
    openOnboardingModal(app, onChanged);
   };

   const renderGoals = () => {
    const activeCnt = (goals || []).filter((g) => g && g.active !== false).length;
    const cntEl = mRoot.querySelector('#goalModalCountTitle');
    if (cntEl) cntEl.textContent = `当前并行学习任务 (${activeCnt})`;
    if (!goals.length) {
     listBox.innerHTML = `<div class="card" style="padding:14px;text-align:center">
      <span class="tiny">目前还没定学习目标。在下面写上你想学的课或备考方向，AI 会结合你的时间自动排好每天该学什么、该复习什么。</span>
     </div>`;
     return;
    }
    listBox.innerHTML = goals
     .map((g) => {
      const cList = (g.concepts || []).slice(0, 6).join(' - ');
      return `
       <div class="card" style="padding:11px 14px">
        <div class="row-between" style="flex-wrap:wrap;gap:8px">
         <div>
          <div style="display:flex;align-items:center;gap:7px;flex-wrap:wrap">
           <b>${esc(g.title)}</b>
           <span class="chip ${g.active ? 'ok' : ''}">${g.active ? '进行中' : '已暂停'}</span>
           <span class="tiny mono">每日 ${g.daily_minutes || 60} 分钟 · 截止 ${esc(g.target_date || '长期')}</span>
          </div>
          ${cList ? `<div class="tiny" style="margin-top:4px">核心节点：${esc(cList)}${(g.concepts || []).length > 6 ? ' 等' : ''}</div>` : ''}
         </div>
         <div style="display:flex;gap:6px;align-items:center">
          <button type="button" class="btn sm ghost" data-toggle-g="${esc(g.id)}">${g.active ? '暂停' : '启用'}</button>
          <button type="button" class="btn sm danger ghost" data-del-g="${esc(g.id)}">删除</button>
         </div>
        </div>
       </div>
      `;
     })
     .join('');

    listBox.querySelectorAll('[data-toggle-g]').forEach((b) => {
     b.onclick = async () => {
      const gid = b.dataset.toggleG;
      const cur = goals.find((x) => x.id === gid);
      if (!cur) return;
      await api.put(`/api/learn/goals/${gid}`, { active: !cur.active });
      await api.get('/api/learn/plan?regenerate=true').catch(() => {});
      goals = await api.get('/api/learn/goals?active_only=false');
      renderGoals();
      cacheSet('daily_bundle', null);
      await onChanged?.();
     };
    });

    listBox.querySelectorAll('[data-del-g]').forEach((b) => {
     b.onclick = async () => {
      const gid = b.dataset.delG;
      await api.del(`/api/learn/goals/${gid}`);
      await api.get('/api/learn/plan?regenerate=true').catch(() => {});
      goals = await api.get('/api/learn/goals?active_only=false');
      renderGoals();
      cacheSet('daily_bundle', null);
      toast('已删除目标并更新今日计划');
      await onChanged?.();
     };
    });
   };

   renderGoals();

   const ngMinInp = mRoot.querySelector('#ngMinutes');
   const ngMinErr = mRoot.querySelector('#ngMinErr');
   const checkNgMinutes = () => {
    const res = validatePositiveIntMinutes(ngMinInp?.value);
    if (ngMinErr) {
     ngMinErr.textContent = res.ok ? '' : res.error;
     ngMinErr.classList.toggle('hidden', res.ok);
    }
    if (ngMinInp) ngMinInp.style.borderColor = res.ok ? '' : 'var(--err)';
    return res;
   };
   ngMinInp?.addEventListener('input', checkNgMinutes);

   let lastSavedGoalDraft = null;
   const postPromptEl = mRoot.querySelector('#ngPostSavePrompt');

   const runAiBreakdown = async ({ title, target_date, daily_minutes, background }) => {
    const aiBtn = mRoot.querySelector('#btnAiCreateGoal');
    const stEl = mRoot.querySelector('#ngStatus');
    aiBtn.disabled = true;
    aiBtn.textContent = '正在生成学习计划预览…';
    stEl.textContent = '先为你生成可编辑的阶段学习计划，确认无误后再写入图谱与待确认草稿箱…';
    try {
     const prev = await api.post('/api/learn/goals/preview-plan', {
      title,
      target_date,
      daily_minutes,
      background,
     });
     let draftConcepts = Array.isArray(prev?.concepts) ? prev.concepts.map((c) => ({ ...c })) : [];
     openModal({
      title: `生成前学习计划确认 · ${esc(title)}`,
      width: 620,
      bodyHTML: `
       <div style="display:grid;gap:10px">
        <div class="tiny">先审阅并调整以下阶段节点（可改名、删减、调序或补充），确认后再真正生成知识图谱与待确认复习卡草稿：</div>
        <div id="planPreviewList" style="display:grid;gap:7px;max-height:48vh;overflow:auto"></div>
        <div style="display:flex;gap:6px">
         <input class="input" id="planPreviewAddName" placeholder="补充阶段节点名称（可选）…" style="flex:1">
         <button type="button" class="btn sm" id="btnPlanPreviewAdd">+ 添加节点</button>
        </div>
       </div>`,
      footHTML: `
       <button type="button" class="btn ghost" id="btnPlanPreviewCancel">返回修改</button>
       <button type="button" class="btn primary" id="btnPlanPreviewConfirm">确认计划并写入图谱 →</button>
      `,
      onMount: (pRoot, pClose) => {
       const listHost = pRoot.querySelector('#planPreviewList');
       const drawPreview = () => {
        listHost.innerHTML = draftConcepts
         .map(
          (c, i) => `<div class="card" style="padding:8px 10px;display:grid;gap:6px;background:var(--bg-subtle)">
           <div style="display:flex;gap:6px;align-items:center">
            <span class="chip mono">${i + 1}</span>
            <input class="input" data-pv-name="${i}" value="${esc(c.name || '')}" style="flex:1;height:30px">
            <button type="button" class="icon-btn sm" data-pv-up="${i}" ${i === 0 ? 'disabled' : ''} aria-label="上移节点" title="上移节点">↑</button>
            <button type="button" class="icon-btn sm" data-pv-dn="${i}" ${i === draftConcepts.length - 1 ? 'disabled' : ''} aria-label="下移节点" title="下移节点">↓</button>
            <button type="button" class="icon-btn sm danger" data-pv-del="${i}" aria-label="删除节点" title="删除节点">×</button>
           </div>
           <input class="input" data-pv-sum="${i}" value="${esc(c.summary || '')}" placeholder="一句话说明（选填）" style="height:28px;font-size:12px">
          </div>`
         )
         .join('');
        listHost.querySelectorAll('[data-pv-name]').forEach((inp) => {
         inp.onchange = () => {
          draftConcepts[Number(inp.dataset.pvName)].name = inp.value.trim();
         };
        });
        listHost.querySelectorAll('[data-pv-sum]').forEach((inp) => {
         inp.onchange = () => {
          draftConcepts[Number(inp.dataset.pvSum)].summary = inp.value.trim();
         };
        });
        listHost.querySelectorAll('[data-pv-up]').forEach((b) => {
         b.onclick = () => {
          const i = Number(b.dataset.pvUp);
          if (i > 0) {
           [draftConcepts[i - 1], draftConcepts[i]] = [draftConcepts[i], draftConcepts[i - 1]];
           drawPreview();
          }
         };
        });
        listHost.querySelectorAll('[data-pv-dn]').forEach((b) => {
         b.onclick = () => {
          const i = Number(b.dataset.pvDn);
          if (i < draftConcepts.length - 1) {
           [draftConcepts[i + 1], draftConcepts[i]] = [draftConcepts[i], draftConcepts[i + 1]];
           drawPreview();
          }
         };
        });
        listHost.querySelectorAll('[data-pv-del]').forEach((b) => {
         b.onclick = () => {
          draftConcepts.splice(Number(b.dataset.pvDel), 1);
          drawPreview();
         };
        });
       };
       drawPreview();
       pRoot.querySelector('#btnPlanPreviewAdd').onclick = () => {
        const inp = pRoot.querySelector('#planPreviewAddName');
        const nm = (inp?.value || '').trim();
        if (!nm) return;
        draftConcepts.push({ name: nm, summary: '' });
        inp.value = '';
        drawPreview();
       };
       pRoot.querySelector('#btnPlanPreviewCancel').onclick = pClose;
       pRoot.querySelector('#btnPlanPreviewConfirm').onclick = async (ev) => {
        const cBtn = ev.currentTarget;
        cBtn.disabled = true;
        cBtn.textContent = '正在写入图谱…';
        try {
         const cleanList = draftConcepts.filter((c) => String(c.name || '').trim());
         const res = await api.post('/api/learn/goals/ai-plan', {
          title,
          target_date,
          daily_minutes,
          background,
          approved_concepts: cleanList,
          draft_cards: true,
         });
         pClose();
         mRoot.querySelector('#ngTitle').value = '';
         mRoot.querySelector('#ngExtra').value = '';
         postPromptEl?.classList.add('hidden');
         const prefNote = res.applied_prefs?.length ? ` · 已映射教法：${res.applied_prefs.join('、')}` : '';
         stEl.textContent = `已确认写入 ${res.concepts?.length || 0} 个知识节点，${res.drafts_created || 0} 张复习卡已送入待确认草稿箱${prefNote}`;
         goals = await api.get('/api/learn/goals?active_only=false');
         renderGoals();
         cacheSet('daily_bundle', null);
         toast(`学习计划已确认：${res.concepts?.length || 0} 个节点入图，${res.drafts_created || 0} 张草稿卡待审阅`, '✓');
         await onChanged?.();
        } catch (err) {
         toast(`写入失败：${err.message}`, '✕');
         cBtn.disabled = false;
         cBtn.textContent = '确认计划并写入图谱 →';
        }
       };
      },
     });
    } catch (err) {
     stEl.textContent = `生成计划预览失败：${err.message || '请检查网络或模型配置'}`;
    } finally {
     aiBtn.disabled = false;
     aiBtn.textContent = 'AI 拆解路径并排入今日计划';
    }
   };

   mRoot.querySelector('#btnManualCreateGoal').onclick = async () => {
    const title = mRoot.querySelector('#ngTitle').value.trim();
    if (!title) {
     toast('请先填写目标名称');
     return;
    }
    const mRes = checkNgMinutes();
    if (!mRes.ok) {
     toast(mRes.error, '△');
     return;
    }
    const target_date = mRoot.querySelector('#ngDate').value || null;
    const daily_minutes = mRes.value;
    const rawExtra = mRoot.querySelector('#ngExtra').value.trim();
    let res = {};
    let savedOffline = false;
    if (isMobileUnconfigured()) {
     res = (await recordLocalGoalForSync({ title, target_date, daily_minutes })) || {};
     savedOffline = true;
    } else {
     try {
      res = await api.post('/api/learn/goals', {
       title,
       target_date,
       daily_minutes,
       background: rawExtra,
      });
     } catch (e) {
      if (e?.isOffline) {
       res = (await recordLocalGoalForSync({ title, target_date, daily_minutes })) || {};
       savedOffline = true;
      } else {
       throw e;
      }
     }
    }
    lastSavedGoalDraft = { title, target_date, daily_minutes, background: rawExtra };
    mRoot.querySelector('#ngTitle').value = '';
    mRoot.querySelector('#ngExtra').value = '';
    goals = await api.get('/api/learn/goals?active_only=false').catch(() => goals);
    renderGoals();
    cacheSet('daily_bundle', null);
    const stEl = mRoot.querySelector('#ngStatus');
    const prefHint = res.applied_prefs?.length ? `已映射教学偏好（${res.applied_prefs.join('、')}）；` : '';
    const skelCnt = res.skeleton_concepts?.length || 0;
    if (stEl) {
     stEl.textContent = savedOffline
      ? '学习目标已保存在本机，下次点击同步时会自动合并到电脑并更新今日计划。'
      : `${prefHint}已为知识树预生成 ${skelCnt} 个骨架节点并更新今日计划。`;
    }
    if (postPromptEl && !savedOffline) postPromptEl.classList.remove('hidden');
    toast(savedOffline ? '目标已暂存本机，下次同步自动合并到电脑' : '目标已记下，已预生成知识树骨架', '✓');
    await onChanged?.();
   };

   mRoot.querySelector('#btnNgQuickAiSplit')?.addEventListener('click', async () => {
    if (!lastSavedGoalDraft) return;
    await runAiBreakdown(lastSavedGoalDraft);
   });

   mRoot.querySelector('#btnAiCreateGoal').onclick = async () => {
    const title = mRoot.querySelector('#ngTitle').value.trim();
    if (!title) {
     toast('请先填写目标名称');
     return;
    }
    const mRes = checkNgMinutes();
    if (!mRes.ok) {
     toast(mRes.error, '△');
     return;
    }
    const target_date = mRoot.querySelector('#ngDate').value || null;
    const daily_minutes = mRes.value;
    const background = mRoot.querySelector('#ngExtra').value.trim();
    await runAiBreakdown({ title, target_date, daily_minutes, background });
   };
  },
 });
}
