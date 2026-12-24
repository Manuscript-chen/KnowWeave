/* 知络 KnowWeave · 按学段、年级与专业一键区分的学生初始化向导 & 学习目标管理
 * - 零打字负担：点选学段（小学 / 初中 / 高中 / 大学本科 / 研究生 / 职业进阶）即动态联动对应年级与专业/学科芯片
 * - 自动根据学段调整 AI 导师默认讲授方式（低学段重生活直观类比，高学段结合专业推导与实战）
 * - 全程不使用任何彩色 Emoji，不使用方头括号、直角引号或弯引号等特殊标点
 */
import { api, cacheSet, isDesktopConnected, isMobileUnconfigured } from './api.js?v=84';
import { COLOR_MOOD_PRESETS, esc, openModal, toast } from './ui.js?v=84';
import { mountBrandIntro, renderLayeredBrandSVG } from './brand_emblem.js?v=84';
import { getUiLang, setUiLang } from './i18n.js?v=84';
import {
 saveLocalUserPreferencesForSync,
 recordLocalGoalForSync,
 recordLocalStudyPlanForSync,
 toggleLocalGoalForSync,
 deleteLocalGoalForSync,
} from './sync_manager.js?v=84';
import { getActiveDirectModel, hasConfiguredDirectModel, completeDirectJsonTurn } from './mobile_direct_llm.js?v=84';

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
  sbBtn.setAttribute('data-kw-tip', fullTip);
  sbBtn.removeAttribute('title');
  sbBtn.setAttribute('aria-label', tx('离线演示模式 · 配置云端模型', 'Offline Demo Mode · Setup Model', 'オフラインデモ · モデル設定'));
  const renderKey = `${lang}|${isDesktopCollapsed ? 'col' : 'exp'}`;
  if (sbBtn.dataset.demoRenderKey !== renderKey) {
   sbBtn.dataset.demoRenderKey = renderKey;
   if (isDesktopCollapsed) {
    sbBtn.style.cssText =
     'margin:4px auto;padding:0;width:36px;height:36px;border-radius:10px;border:1px solid var(--line);' +
     'background:color-mix(in srgb, var(--bg-elev) 72%, transparent);color:var(--warn);' +
     'display:flex;align-items:center;justify-content:center;cursor:pointer;' +
     'font-size:13.5px;font-weight:600;line-height:1;flex:none;transition:background var(--dur-micro) ease,transform var(--dur-micro) ease;';
    sbBtn.setAttribute('data-tip', tx('离线演示模式 · 配置云端模型', 'Offline Demo Mode · Setup Model', 'オフラインデモ · モデル設定'));
    sbBtn.innerHTML = '<span aria-hidden="true">◇</span>';
   } else {
    sbBtn.style.cssText =
     'margin:4px 10px 2px;padding:5px 9px;border-radius:8px;border:1px solid color-mix(in srgb, var(--line-2) 68%, transparent);' +
     'background:color-mix(in srgb, var(--bg-elev) 58%, transparent);color:var(--ink-2);' +
     'display:flex;align-items:center;justify-content:space-between;gap:6px;cursor:pointer;' +
     'font-size:11.5px;line-height:1.35;text-align:left;flex:none;width:calc(100% - 20px);';
    sbBtn.innerHTML = `<span style="display:flex;align-items:center;gap:5px;min-width:0;overflow:hidden">
     <span style="color:var(--warn);font-weight:700;flex:none">◇</span>
     <span style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:500">${esc(tx('离线演示', 'Demo Mode', 'オフラインデモ'))}</span>
    </span>
    <span style="color:var(--accent);font-size:11px;white-space:nowrap;flex:none">${esc(tx('配模型 →', 'Setup →', '設定 →'))}</span>`;
   }
  }
  sbBtn.onclick = () => app?.switchView?.('studio', 'models');
 }

 // 2) 手机端不再在顶栏下方硬插黄色警告横幅（保留侧栏抽屉内的轻量演示状态卡，不抢占首屏空间）
 document.querySelectorAll('[data-kw-demo-strip="1"]').forEach((el) => el.remove());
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

/* ==================== 本地 / 手机直连 AI 学习计划生成引擎（离线零报错兜底） ==================== */
function _extractFirstJsonObject(raw) {
 const txt = String(raw || '').replace(/```(?:json)?/gi, '').replace(/```/g, '').trim();
 const start = txt.indexOf('{');
 const end = txt.lastIndexOf('}');
 if (start < 0 || end <= start) return null;
 try {
  return JSON.parse(txt.slice(start, end + 1));
 } catch {
  return null;
 }
}

function buildDeterministicLocalPlan({
 title,
 daily_minutes = 60,
 stage = '',
 grade = '',
 major = '',
 tracks = [],
 background = '',
 approved_concepts = null,
}) {
 const safeMin = Math.max(15, Math.min(720, Math.round(Number(daily_minutes) || 60)));
 const cleanTitle = String(title || '').trim() || `${grade || ''}${major || '综合学习'}核心计划`;
 const extraSubjs = String(background || '')
  .split(/[,，、;；\n]+/)
  .map((s) => s.trim())
  .filter((s) => s.length >= 2 && s.length <= 24 && !/学生当前为|Learner is at|学習者は/.test(s));
 const subjectPool = [...new Set([major, ...(Array.isArray(tracks) ? tracks : []), ...extraSubjs].map((s) => String(s || '').trim()).filter(Boolean))];
 const primarySubj = subjectPool[0] || cleanTitle.slice(0, 12) || '综合学习';

 let concepts = [];
 if (Array.isArray(approved_concepts) && approved_concepts.length) {
  concepts = approved_concepts
   .map((c) => ({
    name: String(c?.name || '').trim(),
    subject: String(c?.subject || primarySubj).trim(),
    summary: String(c?.summary || '').trim(),
   }))
   .filter((c) => c.name);
 } else if (subjectPool.length >= 2) {
  concepts = subjectPool.slice(0, 4).map((subj, idx) => ({
   name: idx === 0 ? `${subj} · 核心概念与框架` : idx === 1 ? `${subj} · 关键原理推导` : idx === 2 ? `${subj} · 典型例题实战` : `${subj} · 综合巩固复盘`,
   subject: subj,
   summary: `围绕${stage || ''}${grade || ''}阶段“${subj}”建立清晰脉络并完成针对性练习。`,
  }));
 } else {
  const stem = major || cleanTitle.replace(/核心学习计划|学习计划|Core Study Plan/gi, '').trim() || primarySubj;
  concepts = [
   { name: `${stem} · 核心概念与直觉`, subject: primarySubj, summary: `梳理“${stem}”的基础定义、适用前提与直观模型。` },
   { name: `${stem} · 关键机制与推导`, subject: primarySubj, summary: `拆解核心公式或运行机制的因果链条与关键假设。` },
   { name: `${stem} · 典型题型拆解`, subject: primarySubj, summary: `结合代表性例题完成分步演练，形成稳定解题动作。` },
   { name: `${stem} · 易错边界与复盘`, subject: primarySubj, summary: `排查高频混淆点与边界反例，沉淀成长期复习卡。` },
  ];
 }

 const blockCount = Math.min(Math.max(2, concepts.length), safeMin <= 30 ? 2 : safeMin <= 75 ? 3 : 4);
 const weights = blockCount === 2 ? [0.55, 0.45] : blockCount === 3 ? [0.42, 0.33, 0.25] : [0.32, 0.28, 0.22, 0.18];
 const blocks = concepts.slice(0, blockCount).map((c, idx) => {
  const mins = Math.max(8, Math.round((safeMin * (weights[idx] || 1 / blockCount)) / 5) * 5);
  return {
   kind: idx === 0 ? 'study' : idx === blockCount - 1 ? 'review' : 'practice',
   title: c.name,
   concept_name: c.name,
   subject: c.subject,
   detail: c.summary || `按今日节奏推进“${c.name}”`,
   minutes: mins,
   done: false,
  };
 });

 return { concepts, blocks };
}

async function askDirectLlmForPlan({ title, daily_minutes, stage, grade, major, tracks, background, tutorName }) {
 if (!hasConfiguredDirectModel()) return null;
 const modelEntry = getActiveDirectModel();
 if (!modelEntry) return null;
 const subjText = [major, ...(Array.isArray(tracks) ? tracks : [])].filter(Boolean).join('、') || title;
 const prompt = [
  '请根据以下学习者信息，拆解原子级可检验的递进知识点路径，严格只输出一个合法 JSON 对象（不要任何解释或 Markdown 围栏）：',
  `目标：${title}`,
  `学段与年级：${[stage, grade].filter(Boolean).join(' ') || '通用'}`,
  `重点学科：${subjText}`,
  `每日学习时长：${daily_minutes} 分钟`,
  background ? `补充要求：${background}` : '',
  'JSON 格式严格如下：',
  '{"concepts":[{"name":"原子知识点名(<=16字)","subject":"所属学科","summary":"一句话学习要点(<=36字)"}],"blocks":[{"title":"今日任务标题","subject":"所属学科","detail":"具体执行步骤(<=36字)","minutes":20,"kind":"study"}]}',
  '要求：concepts 返回 5 个由浅入深的递进原子知识点（前者为后者前置基础）；blocks 返回 3 个今日学习块，总分钟数接近每日学习时长。',
 ]
  .filter(Boolean)
  .join('\n');

 const ctrl = new AbortController();
 const timer = setTimeout(() => ctrl.abort(), 24000);
 let parsed = null;
 try {
  const { json, text } = await completeDirectJsonTurn({
   systemPrompt: `你是知络学习路径规划导师（${tutorName || 'AI 导师'}），只返回严格 JSON 对象。`,
   userPrompt: prompt,
   modelEntry,
   maxTokens: 1600,
   signal: ctrl.signal,
  });
  parsed = json || _extractFirstJsonObject(text || '');
 } catch {
  return null;
 } finally {
  clearTimeout(timer);
 }

 if (!parsed || !Array.isArray(parsed.concepts) || !parsed.concepts.length) return null;
 const concepts = parsed.concepts
  .map((c) => ({
   name: String(c?.name || c?.title || '').trim(),
   subject: String(c?.subject || major || '综合学习').trim(),
   summary: String(c?.summary || c?.detail || '').trim(),
  }))
  .filter((c) => c.name)
  .slice(0, 8);
 if (!concepts.length) return null;
 const blocks = Array.isArray(parsed.blocks)
  ? parsed.blocks
     .map((b, idx) => ({
      kind: b?.kind === 'review' || b?.kind === 'practice' ? b.kind : 'study',
      title: String(b?.title || concepts[idx]?.name || '').trim(),
      concept_name: String(b?.concept_name || concepts[idx]?.name || b?.title || '').trim(),
      subject: String(b?.subject || concepts[idx]?.subject || major || '').trim(),
      detail: String(b?.detail || concepts[idx]?.summary || '').trim(),
      minutes: Math.max(5, Math.min(180, Math.round(Number(b?.minutes) || Math.round(daily_minutes / Math.max(1, parsed.blocks.length))))),
      done: false,
     }))
     .filter((b) => b.title)
     .slice(0, 5)
  : [];
 return { concepts, blocks };
}

async function previewStudyPlanSmart({ title, target_date, daily_minutes, stage, grade, major, tracks, background, tutorName }) {
 if (isDesktopConnected()) {
  try {
   return await api.post('/api/learn/goals/preview-plan', { title, target_date, daily_minutes, background });
  } catch (err) {
   if (!err?.isOffline && !hasConfiguredDirectModel()) throw err;
  }
 }
 const directRes = await askDirectLlmForPlan({ title, daily_minutes, stage, grade, major, tracks, background, tutorName });
 if (directRes?.concepts?.length) return { concepts: directRes.concepts, source: 'direct_llm' };
 const localRes = buildDeterministicLocalPlan({ title, daily_minutes, stage, grade, major, tracks, background });
 return { concepts: localRes.concepts, source: 'local_plan' };
}

async function _writeAtomicPathToLocalGraph(concepts = [], major = '') {
 if (!Array.isArray(concepts) || !concepts.length) return;
 try {
  const createdIds = [];
  for (const c of concepts) {
   const name = String(c?.name || '').trim();
   if (!name) continue;
   const res = await api
    .post('/api/graph/concepts', {
     name,
     subject: String(c?.subject || major || '核心主线').trim(),
     summary: String(c?.summary || '').trim(),
     status: 'new',
    })
    .catch(() => null);
   if (res?.id) createdIds.push(res.id);
  }
  for (let i = 0; i < createdIds.length - 1; i++) {
   await api
    .post('/api/graph/links', {
     src: createdIds[i],
     dst: createdIds[i + 1],
     type: 'prereq',
     reason: '目标学习路径前置递进',
    })
    .catch(() => {});
  }
 } catch {}
}

async function commitStudyPlanSmart({
 title,
 target_date,
 daily_minutes,
 stage = '',
 grade = '',
 major = '',
 tracks = [],
 background = '',
 approved_concepts = null,
 draft_cards = true,
 tutorName = 'AI 导师',
}) {
 if (isDesktopConnected()) {
  try {
   return await api.post('/api/learn/goals/ai-plan', {
    title,
    target_date,
    daily_minutes,
    stage,
    grade,
    major,
    background,
    ...(Array.isArray(approved_concepts) ? { approved_concepts, draft_cards } : {}),
   });
  } catch (err) {
   if (!err?.isOffline) throw err;
  }
 }
 let concepts = null;
 let blocks = null;
 let source = 'local_plan';
 if (Array.isArray(approved_concepts) && approved_concepts.length) {
  const localPlan = buildDeterministicLocalPlan({ title, daily_minutes, stage, grade, major, tracks, background, approved_concepts });
  concepts = localPlan.concepts;
  blocks = localPlan.blocks;
 } else {
  const directRes = await askDirectLlmForPlan({ title, daily_minutes, stage, grade, major, tracks, background, tutorName });
  if (directRes?.concepts?.length) {
   concepts = directRes.concepts;
   blocks = directRes.blocks;
   source = 'direct_llm';
  } else {
   const localPlan = buildDeterministicLocalPlan({ title, daily_minutes, stage, grade, major, tracks, background });
   concepts = localPlan.concepts;
   blocks = localPlan.blocks;
  }
 }
 await api
  .post('/api/learn/goals', {
   title,
   target_date,
   daily_minutes,
   background,
   concepts: concepts.map((c) => c.name),
  })
  .catch(() => null);
 await _writeAtomicPathToLocalGraph(concepts, major);
 const saved = await recordLocalStudyPlanForSync({ title, target_date, daily_minutes, major, concepts, blocks });
 window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'goal_ai_plan' } }));
 return { ...saved, concepts, blocks, source };
}

/* ==================== 1. 学段入口（统一跳转至融合面板的「学段与时长」页签） ==================== */
export async function openOnboardingModal(app, onFinished) {
 return openGoalPlannerModal(app, onFinished, { initialTab: 'profile' });
}

/* ==================== 2. 目标与学习计划统一面板（融合：制定目标 + 学段与每日时长） ==================== */
export async function openGoalPlannerModal(app, onChanged, { initialTab = 'goals' } = {}) {
 let goals = [];
 let learnerProf = {};
 let savedProfile = {};
 try {
  const [gRes, lpRes, prefRes] = await Promise.all([
   api.get('/api/learn/goals?active_only=false').catch(() => []),
   api.get('/api/learn/profile').catch(() => ({})),
   api.get('/api/system/preferences').catch(() => ({})),
  ]);
  goals = Array.isArray(gRes) ? gRes : [];
  learnerProf = lpRes && typeof lpRes === 'object' ? lpRes : {};
  savedProfile = prefRes?.profile || app?.userPrefs?.profile || {};
 } catch {
  savedProfile = app?.userPrefs?.profile || {};
 }

 const uiLang = getUiLang();
 const isEn = uiLang === 'en';
 const isJa = uiLang === 'ja';
 const tx = (zh, en, ja) => (isEn ? en : isJa ? ja : zh);
 const localizedTracks = getLocalizedTracks(uiLang);

 const rawSavedStage = String(savedProfile.stage || learnerProf.stage || '').trim();
 const matchedStage = EDUCATION_TAXONOMY.find(
  (s) => s.id === rawSavedStage || s.label === rawSavedStage || s.label_en === rawSavedStage || s.label_ja === rawSavedStage
 );
 let pickedStage = matchedStage ? matchedStage.id : '大学本科';
 const getStageObj = () => getLocalizedStageView(EDUCATION_TAXONOMY.find((s) => s.id === pickedStage) || EDUCATION_TAXONOMY[3], uiLang);

 const initSt = getStageObj();
 const rawSavedGrade = savedProfile.grade || learnerProf.grade || '';
 let pickedGrade = rawSavedGrade && initSt.grades.includes(rawSavedGrade) ? rawSavedGrade : initSt.grades[1] || initSt.grades[0];
 let pickedMin = Number(savedProfile.daily_minutes || learnerProf.daily_minutes) || 60;
 const selectedSubjects = new Set();
 const rawSavedMajor = String(savedProfile.major || learnerProf.major || '').trim();
 if (rawSavedMajor) selectedSubjects.add(rawSavedMajor);
 const rawTracks = Array.isArray(savedProfile.learning_tracks) ? savedProfile.learning_tracks : learnerProf.learning_tracks;
 if (Array.isArray(rawTracks)) {
  rawTracks.forEach((tr) => {
   const s = String(tr || '').trim();
   if (s) selectedSubjects.add(s);
  });
 }
 if (!selectedSubjects.size && initSt.majors[0]) selectedSubjects.add(initSt.majors[0]);

 const isPreviewOnboarding = typeof location !== 'undefined' && new URLSearchParams(location.search || '').get('kw_preview_onboarding') === '1';
 const isFirstOnboarding = (initialTab === 'profile' && savedProfile.onboarded === false) || isPreviewOnboarding;
 let activeTab = isFirstOnboarding || initialTab === 'profile' ? 'profile' : 'goals';
 let actionCommitted = false;
 let customSubjExpanded = !isFirstOnboarding;
 let obStep = 1;
 const activeGoalsCnt = (goals || []).filter((g) => g && g.active !== false).length;
 const savedEduTag = [savedProfile.grade || learnerProf.grade, savedProfile.major || learnerProf.major].filter(Boolean).join(' · ');
 const initialNickVal = (() => {
  const dn = String(savedProfile.display_name || '').trim();
  return dn && dn !== savedEduTag ? dn : '';
 })();

 openModal({
  title: isFirstOnboarding
   ? tx('欢迎使用知络', 'Welcome to KnowWeave', 'KnowWeave へようこそ')
   : tx('目标与学习计划', 'Goals & Study Plan', '目標と学習計画'),
  width: isFirstOnboarding ? 420 : 560,
  hideHeader: isFirstOnboarding,
  ariaLabel: isFirstOnboarding ? tx('欢迎使用知络', 'Welcome to KnowWeave', 'KnowWeave へようこそ') : '',
  backdropClass: 'is-mob-dialog-backdrop',
  boxClass: isFirstOnboarding ? 'is-mob-dialog is-ob-minimal' : 'is-mob-dialog',
  bodyHTML: isFirstOnboarding
   ? `
   <div class="kw-ob2-shell" id="goalPaneProfile">
    <div class="kw-ob2-top">
     <div class="kw-ob2-dots" aria-hidden="true">
      <span class="kw-ob2-dot is-on" data-ob-dot="1"></span>
      <span class="kw-ob2-dot" data-ob-dot="2"></span>
      <span class="kw-ob2-step-num kw-num" id="obStepNumLbl">1 / 2</span>
     </div>
     <button type="button" class="kw-ob2-skip" id="btnObSkip">${esc(tx('跳过', 'Skip', 'スキップ'))}</button>
    </div>

    <div class="kw-ob2-pane" id="obStepPane1">
     <h2 class="kw-ob2-title">${esc(tx('选择当前学习阶段', 'Choose your learning stage', '現在の学習段階を選択'))}</h2>
     <p class="kw-ob2-sub">${esc(tx('按阶段匹配推导深度与示例难度，随时可在设置修改', 'Tailors derivation depth and examples — change anytime', '段階に合わせて解説の深さを調整します（後から変更可）'))}</p>
     <div class="kw-ob2-stage-grid" id="obStageBox"></div>
     <div class="kw-ob2-grade-seg" id="obGradeBox" role="radiogroup" aria-label="${esc(tx('年级或进度', 'Grade or level', '学年・レベル'))}"></div>
     <div class="kw-ob2-foot">
      <button type="button" class="btn primary kw-ob2-next" id="btnObNextStep">${esc(tx('下一步 →', 'Continue →', '次へ →'))}</button>
     </div>
    </div>

    <div class="kw-ob2-pane hidden" id="obStepPane2">
     <h2 class="kw-ob2-title">${esc(tx('最近主攻什么方向？', 'What are you focusing on?', '現在注力している分野は？'))}</h2>
     <p class="kw-ob2-sub">${esc(tx('点选常用方向，或直接输入任意自定义学科按回车添加', 'Pick suggestions or type any custom subject and press Enter', '候補から選ぶか、自由に入力してEnterで追加できます'))}</p>

     <div class="kw-ob2-tagbox" id="obTagComposerBox">
      <div class="kw-ob2-tags" id="obSelectedSubjectsBar"></div>
      <div class="kw-ob2-inp-row" id="obCustomSubjRow">
       <input class="kw-ob2-inp" id="obCustomSubjectInp" placeholder="${esc(tx('输入自定义学科，回车添加…', 'Type custom subject & press Enter…', 'カスタム科目を入力してEnter…'))}" autocomplete="off">
       <button type="button" class="kw-ob2-add-btn" id="btnObAddSubject">${esc(tx('+ 添加', '+ Add', '+ 追加'))}</button>
      </div>
     </div>

     <div class="kw-ob2-chips" id="obSubjectBox"></div>

     <div class="kw-ob2-pace-row">
      <span class="kw-ob2-pace-lbl">${esc(tx('每日目标', 'Daily goal', '1日の目標'))}</span>
      <div class="seg kw-ob2-min-seg" id="obMinSeg">
       ${[30, 60, 90, 120]
        .map((m) => `<button type="button" data-min="${m}" class="${m === pickedMin ? 'on' : ''}">${m}${esc(tx('分', 'm', '分'))}</button>`)
        .join('')}
      </div>
     </div>
     <input type="hidden" id="obCustomMinutes" value="${pickedMin}">
     <input type="hidden" id="obName" value="${esc(initialNickVal)}">
     <div class="field-err hidden" id="obMinErr"></div>
     <div class="tiny" id="obStatusMsg" style="color:var(--accent)"></div>

     <div class="kw-ob2-foot is-split">
      <button type="button" class="btn ghost" id="btnObPrevStep">${esc(tx('← 上一步', '← Back', '← 戻る'))}</button>
      <button type="button" class="btn primary" id="btnObAiStart">${esc(tx('开始使用 →', 'Get Started →', 'はじめる →'))}</button>
     </div>
     <button type="button" class="hidden" id="btnObDemo" tabindex="-1" aria-hidden="true"></button>
     <button type="button" class="hidden" id="btnObBlank" tabindex="-1" aria-hidden="true"></button>
    </div>
   </div>
  `
   : `
   <div style="display:grid;gap:14px">
    <div class="kw-goal-modal-tabs">
     <div class="seg" id="goalUnifiedSeg" role="tablist" aria-label="${esc(tx('目标与学段切换', 'Goals and study stage tabs', '目標と学習段階の切替'))}">
      <button type="button" role="tab" data-goal-tab="goals" aria-selected="${activeTab === 'goals' ? 'true' : 'false'}" class="${activeTab === 'goals' ? 'on' : ''}">${esc(tx('制定目标', 'Study Goals', '学習目標'))}</button>
      <button type="button" role="tab" data-goal-tab="profile" aria-selected="${activeTab === 'profile' ? 'true' : 'false'}" class="${activeTab === 'profile' ? 'on' : ''}">${esc(tx('学段与时长', 'Stage & Pace', '学段・学習時間'))}</button>
     </div>
     <span class="tiny" id="goalUnifiedBadge" style="color:var(--ink-3)">${esc(savedEduTag || tx('每日 ' + pickedMin + ' 分钟', pickedMin + ' min/day', '1日 ' + pickedMin + ' 分'))}</span>
    </div>

    <section id="goalPaneGoals" class="kw-goal-pane ${activeTab === 'goals' ? '' : 'hidden'}">
     <div class="row-between" style="flex-wrap:wrap;gap:8px">
      <b style="font-size:13.5px" id="goalModalCountTitle">${esc(tx(`当前进行中 (${activeGoalsCnt})`, `Active Goals (${activeGoalsCnt})`, `進行中の目標 (${activeGoalsCnt})`))}</b>
     </div>

     <div id="goalListBox" style="display:grid;gap:8px"></div>

     <div class="divider" style="margin:2px 0"></div>

     <div class="card" style="padding:14px 16px">
      <div class="row-between" style="margin-bottom:10px">
       <b style="font-size:14px">${esc(tx('新增学习目标', 'New Study Goal', '新しい学習目標'))}</b>
      </div>
      <div style="display:grid;gap:10px">
       <div>
        <div class="tiny" style="margin-bottom:4px;color:var(--ink-2)">${esc(tx('目标名称', 'Goal Title', '目標名'))}</div>
        <input class="input" id="ngTitle" placeholder="${esc(tx('例如：期末微积分冲刺、掌握 FreeRTOS 内核与驱动', 'e.g. Calculus finals prep, Master FreeRTOS kernel', '例：微積分期末対策、FreeRTOS 習得'))}">
       </div>
       <div class="kw-goal-two-col">
        <div>
         <div class="tiny" style="margin-bottom:4px;color:var(--ink-2)">${esc(tx('目标日期（选填）', 'Target Date (optional)', '目標日（任意）'))}</div>
         <input class="input" type="date" id="ngDate" value="${defaultTargetDate(45)}">
        </div>
        <div>
         <div class="tiny" style="margin-bottom:4px;color:var(--ink-2)">${esc(tx('每日时长（分钟）', 'Daily Minutes', '1日の時間（分）'))}</div>
         <input class="input" type="number" id="ngMinutes" value="${pickedMin}" min="1" max="720" step="1">
         <div class="field-err hidden" id="ngMinErr"></div>
        </div>
       </div>
       <div>
        <div class="tiny" style="margin-bottom:4px;color:var(--ink-2)">${esc(tx('涉及学科或补充要求（选填，支持多科逗号分隔）', 'Subjects or preferences (optional, comma-separated)', '対象科目・要望（任意・カンマ区切り可）'))}</div>
        <input class="input" id="ngExtra" placeholder="${esc(tx('例如：高等数学, 模拟电子；先机制推导再刷题', 'e.g. Calculus, Analog Circuits; derivations before drills', '例：微積分, 回路理論；原理優先'))}">
       </div>
       <div class="tiny" id="ngStatus" style="color:var(--accent)"></div>
       <div id="ngPostSavePrompt" class="kw-u-flex hidden" style="padding:10px 12px;border-radius:10px;border:1px solid var(--accent);background:var(--accent-soft);align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap">
        <span style="font-size:13px">${esc(tx('目标已保存，是否让 AI 拆成今日任务？', 'Goal saved — break it into today’s tasks?', '目標を保存しました。今日のタスクに分解しますか？'))}</span>
        <button type="button" class="btn sm primary" id="btnNgQuickAiSplit">${esc(tx('立即拆解 →', 'Break Down →', '今すぐ分解 →'))}</button>
       </div>
      </div>
     </div>
    </section>

    <section id="goalPaneProfile" class="kw-goal-pane is-profile ${activeTab === 'profile' ? '' : 'hidden'}">
     <div>
      <div class="tiny" style="margin-bottom:6px;color:var(--ink-2)">${esc(tx('学段', 'Stage', '学習段階'))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px" id="obStageBox"></div>
     </div>

     <div>
      <div class="tiny" style="margin-bottom:6px;color:var(--ink-2)">${esc(tx('年级 / 进度', 'Level', '学年・レベル'))}</div>
      <div style="display:flex;flex-wrap:wrap;gap:6px" id="obGradeBox"></div>
     </div>

     <div>
      <div class="row-between" style="margin-bottom:6px;gap:8px">
       <div class="tiny" style="color:var(--ink-2)">${esc(tx('在学学科（可多选）', 'Subjects (multi-select)', '学習科目（複数選択可）'))}</div>
       <span class="tiny kw-num" id="obSelectedCountLbl" style="color:var(--accent)"></span>
      </div>
      <div class="kw-ob-sel-bar" id="obSelectedSubjectsBar"></div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px" id="obSubjectBox"></div>
      <div id="obCustomSubjRow" class="kw-u-flex" style="gap:6px;margin-top:8px;align-items:center">
       <input class="input" id="obCustomSubjectInp" style="flex:1;min-width:0;height:32px;min-height:32px" placeholder="${esc(tx('自定义学科，回车添加（可逗号分隔）', 'Custom subjects, press Enter to add', 'カスタム科目を入力してEnter'))}" autocomplete="off">
       <button type="button" class="btn sm" id="btnObAddSubject" style="height:32px;min-height:32px">${esc(tx('+ 添加', '+ Add', '+ 追加'))}</button>
      </div>
     </div>

     <div style="display:grid;grid-template-columns:repeat(auto-fit, minmax(210px, 1fr));gap:12px;align-items:start">
      <div>
       <div class="tiny" style="margin-bottom:5px;color:var(--ink-2)">${esc(tx('每日学习时长', 'Daily Study Goal', '1日の学習時間'))}</div>
       <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
        <div class="seg" id="obMinSeg">
         ${[30, 60, 90, 120]
          .map((m) => `<button type="button" data-min="${m}" class="${m === pickedMin ? 'on' : ''}">${m}${esc(tx('分', 'm', '分'))}</button>`)
          .join('')}
        </div>
        <div style="display:flex;align-items:center;gap:4px">
         <input class="input" type="number" id="obCustomMinutes" min="1" max="720" step="1"
             value="${pickedMin}" style="width:68px;height:30px;text-align:center" aria-label="${esc(tx('自定义每日学习时长（分钟）', 'Custom daily study minutes', 'カスタム学習時間（分）'))}">
         <span class="tiny">${esc(tx('分钟', 'min', '分'))}</span>
        </div>
       </div>
       <div class="field-err hidden" id="obMinErr"></div>
      </div>
      <div>
       <div class="tiny" style="margin-bottom:5px;color:var(--ink-2)">${esc(tx('称呼（选填）', 'Display Name (optional)', 'ニックネーム（任意）'))}</div>
       <input class="input" id="obName" value="${esc(initialNickVal)}" placeholder="${esc(tx('留空默认显示年级与主科', 'Optional', '任意'))}" autocomplete="off">
      </div>
     </div>

     <div class="tiny" id="obStatusMsg" style="color:var(--accent)"></div>
    </section>
   </div>
  `,
  footHTML: isFirstOnboarding
   ? ''
   : `
   <div id="goalFootGoals" class="kw-ob-foot-wrap ${activeTab === 'goals' ? '' : 'hidden'}">
    <div class="kw-ob-foot-primary" style="width:100%;justify-content:flex-end">
     <button type="button" class="btn ghost" id="btnManualCreateGoal">${esc(tx('仅保存目标', 'Save Goal Only', '目標のみ保存'))}</button>
     <button type="button" class="btn primary" id="btnAiCreateGoal">${esc(tx('AI 拆解并排入计划', 'Build Study Plan', '学習計画を作成'))}</button>
    </div>
   </div>
   <div id="goalFootProfile" class="kw-ob-foot-wrap ${activeTab === 'profile' ? '' : 'hidden'}">
    <div class="kw-ob-foot-secondary">
     <button type="button" class="btn sm ghost" id="btnObSkip">${esc(tx('暂不设置', 'Skip', 'スキップ'))}</button>
     <button type="button" class="btn sm ghost" id="btnObDemo">${esc(tx('导入基础题库', 'Starter Pack', '基礎問題集'))}</button>
    </div>
    <div class="kw-ob-foot-primary">
     <button type="button" class="btn" id="btnObBlank">${esc(tx('保存', 'Save', '保存'))}</button>
     <button type="button" class="btn primary" id="btnObAiStart">${esc(tx('保存并生成计划', 'Save & Build Plan', '保存して計画作成'))}</button>
    </div>
   </div>
  `,
  onClose: () => {
   if (savedProfile.onboarded === false && !actionCommitted) {
    if (isMobileUnconfigured()) {
     saveLocalUserPreferencesForSync({ profile: { onboarded: true } }).catch(() => {});
    } else {
     api.put('/api/system/preferences', { profile: { onboarded: true } }).catch(() => {});
    }
   }
  },
  onMount: (mRoot, close) => {
   const paneGoals = mRoot.querySelector('#goalPaneGoals');
   const paneProfile = mRoot.querySelector('#goalPaneProfile');
   const footGoals = mRoot.querySelector('#goalFootGoals');
   const footProfile = mRoot.querySelector('#goalFootProfile');
   const tabSeg = mRoot.querySelector('#goalUnifiedSeg');
   const modalBody = mRoot.closest('.modal-box')?.querySelector('.modal-body');

   const switchUnifiedTab = (tab) => {
    activeTab = tab === 'profile' ? 'profile' : 'goals';
    paneGoals?.classList.toggle('hidden', activeTab !== 'goals');
    paneProfile?.classList.toggle('hidden', activeTab !== 'profile');
    footGoals?.classList.toggle('hidden', activeTab !== 'goals');
    footProfile?.classList.toggle('hidden', activeTab !== 'profile');
    tabSeg?.querySelectorAll('[data-goal-tab]').forEach((b) => {
     const isOn = b.dataset.goalTab === activeTab;
     b.classList.toggle('on', isOn);
     b.setAttribute('aria-selected', isOn ? 'true' : 'false');
    });
    if (modalBody) modalBody.scrollTop = 0;
   };

   tabSeg?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-goal-tab]');
    if (!b) return;
    switchUnifiedTab(b.dataset.goalTab);
   });

   /* ---------- Tab 2: 学段、多学科与每日时长 ---------- */
   const stageBox = mRoot.querySelector('#obStageBox');
   const gradeBox = mRoot.querySelector('#obGradeBox');
   const subjectBox = mRoot.querySelector('#obSubjectBox');
   const selectedBar = mRoot.querySelector('#obSelectedSubjectsBar');
   const countLbl = mRoot.querySelector('#obSelectedCountLbl');
   const customSubjInp = mRoot.querySelector('#obCustomSubjectInp');

   const addTypedSubjects = () => {
    const raw = (customSubjInp?.value || '').trim();
    if (!raw) return;
    raw
     .split(/[,，、;；\n]+/)
     .map((x) => x.trim())
     .filter(Boolean)
     .forEach((s) => selectedSubjects.add(s));
    if (customSubjInp) customSubjInp.value = '';
    renderSelectors();
   };

   const setObStep = (stepNum) => {
    obStep = stepNum === 2 ? 2 : 1;
    mRoot.querySelector('#obStepPane1')?.classList.toggle('hidden', obStep !== 1);
    mRoot.querySelector('#obStepPane2')?.classList.toggle('hidden', obStep !== 2);
    const numLbl = mRoot.querySelector('#obStepNumLbl');
    if (numLbl) numLbl.textContent = `${obStep} / 2`;
    mRoot.querySelectorAll('[data-ob-dot]').forEach((d) => {
     d.classList.toggle('is-on', Number(d.dataset.obDot) <= obStep);
    });
    if (obStep === 2) {
     requestAnimationFrame(() => mRoot.querySelector('#obMinSeg')?._kwSyncGlide?.(false));
    }
   };
   mRoot.querySelector('#btnObNextStep')?.addEventListener('click', () => setObStep(2));
   mRoot.querySelector('#btnObPrevStep')?.addEventListener('click', () => setObStep(1));

   const renderSelectors = () => {
    const stObj = getStageObj();
    if (!stObj.grades.includes(pickedGrade)) pickedGrade = stObj.grades[0];

    stageBox.innerHTML = EDUCATION_TAXONOMY.map((s) => {
     const sv = getLocalizedStageView(s, uiLang);
     const cls = isFirstOnboarding ? `kw-ob2-stage-tile ${s.id === pickedStage ? 'on' : ''}` : `btn sm kw-ob-chip ${s.id === pickedStage ? 'on' : ''}`;
     return `<button type="button" class="${cls}" data-pick-stage="${esc(s.id)}">${esc(sv.label)}</button>`;
    }).join('');

    gradeBox.innerHTML = stObj.grades
     .map((g) => {
      const cls = isFirstOnboarding ? `kw-ob2-grade-btn ${g === pickedGrade ? 'on' : ''}` : `btn sm kw-ob-chip ${g === pickedGrade ? 'on' : ''}`;
      return `<button type="button" class="${cls}" data-pick-grade="${esc(g)}">${esc(g)}</button>`;
     })
     .join('');

    const selList = Array.from(selectedSubjects);
    if (countLbl) {
     countLbl.textContent = selList.length
      ? tx(`已选 ${selList.length} 科`, `${selList.length} selected`, `${selList.length}科目選択`)
      : '';
    }
    const stageMajors = stObj.majors || [];
    if (selectedBar) {
     selectedBar.classList.toggle('hidden', !selList.length);
     selectedBar.innerHTML = selList
      .map(
       (s, i) => `<button type="button" class="kw-ob-sel-pill ${i === 0 ? 'is-primary' : ''}" data-rm-subj="${esc(s)}"><span>${esc(s)}</span><span class="kw-ob-sel-x" aria-hidden="true">×</span></button>`
      )
      .join('');
     selectedBar.querySelectorAll('[data-rm-subj]').forEach((b) => {
      b.onclick = () => {
       selectedSubjects.delete(b.dataset.rmSubj);
       renderSelectors();
      };
     });
    }

    const rawPool = customSubjExpanded
     ? Array.from(new Set([...stageMajors, ...localizedTracks]))
     : stageMajors.slice(0, 6);
    const basePool = isFirstOnboarding ? rawPool.filter((mj) => !selectedSubjects.has(mj)) : rawPool;
    const chipCls = isFirstOnboarding ? 'kw-ob2-sug-pill' : 'btn sm kw-ob-chip';
    subjectBox.innerHTML =
     basePool
      .map(
       (mj) =>
        `<button type="button" class="${chipCls} ${selectedSubjects.has(mj) ? 'on' : ''}" data-toggle-subj="${esc(mj)}">${esc(mj)}</button>`
      )
      .join('') +
     (!customSubjExpanded
      ? `<button type="button" class="${chipCls} is-more" id="btnObExpandSubjects">${esc(tx('+ 更多', '+ More', '+ その他'))}</button>`
      : '');
    subjectBox.querySelector('#btnObExpandSubjects')?.addEventListener('click', () => {
     customSubjExpanded = true;
     renderSelectors();
    });

    stageBox.querySelectorAll('[data-pick-stage]').forEach((b) => {
     b.onclick = () => {
      const prevSt = getStageObj();
      pickedStage = b.dataset.pickStage;
      const nextObj = getStageObj();
      pickedGrade = nextObj.grades[0];
      if (selectedSubjects.size === 1 && prevSt.majors.includes(Array.from(selectedSubjects)[0])) {
       selectedSubjects.clear();
       if (nextObj.majors[0]) selectedSubjects.add(nextObj.majors[0]);
      }
      renderSelectors();
     };
    });

    gradeBox.querySelectorAll('[data-pick-grade]').forEach((b) => {
     b.onclick = () => {
      pickedGrade = b.dataset.pickGrade;
      renderSelectors();
     };
    });

    subjectBox.querySelectorAll('[data-toggle-subj]').forEach((b) => {
     b.onclick = () => {
      const s = b.dataset.toggleSubj;
      if (selectedSubjects.has(s)) selectedSubjects.delete(s);
      else selectedSubjects.add(s);
      renderSelectors();
     };
    });
   };

   mRoot.querySelector('#btnObAddSubject')?.addEventListener('click', addTypedSubjects);
   customSubjInp?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.isComposing) {
     e.preventDefault();
     addTypedSubjects();
    }
   });
   renderSelectors();

   const minInp = mRoot.querySelector('#obCustomMinutes');
   const minErr = mRoot.querySelector('#obMinErr');
   const ngMinInp = mRoot.querySelector('#ngMinutes');
   const ngMinErr = mRoot.querySelector('#ngMinErr');

   const syncMinuteUI = (valStr, fromChip = false) => {
    const res = validatePositiveIntMinutes(valStr);
    if (res.ok) {
     pickedMin = res.value;
     minErr?.classList.add('hidden');
     if (minInp) minInp.style.borderColor = '';
     if (ngMinInp) ngMinInp.value = String(pickedMin);
     mRoot.querySelectorAll('#obMinSeg button').forEach((x) => {
      x.classList.toggle('on', Number(x.dataset.min) === pickedMin);
     });
    } else {
     if (minErr) {
      minErr.textContent = res.error;
      minErr.classList.remove('hidden');
     }
     if (minInp) minInp.style.borderColor = 'var(--err)';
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
    addTypedSubjects();
    if (!syncMinuteUI(minInp?.value ?? pickedMin)) {
     throw new Error(minErr?.textContent || '请输入有效的每日学习时长');
    }
    const stObj = getStageObj();
    const allSubjs = Array.from(selectedSubjects);
    const finalMajor = allSubjs[0] || stObj.majors[0] || '综合学习';
    const allTracks = allSubjs.slice(1);
    const rawName = (mRoot.querySelector('#obName')?.value || '').trim();
    const displayLabel = rawName || `${pickedGrade} · ${finalMajor}`;
    const stageLabel = stObj.label;

    const profilePatch = {
     display_name: rawName,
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
    app?.applyUserPreferences?.(prefs, { persist: true });
    return { finalMajor, allTracks, displayLabel, stageLabel };
   };

   mRoot.querySelector('#btnObSkip').onclick = async () => {
    try {
     actionCommitted = true;
     const skipProf = {
      display_name: initialNickVal,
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
     toast(tx('已跳过学段填写，随时可点右上角进度环设置目标与学段', 'Skipped setup — tap the top-right goal ring anytime', '設定をスキップしました。右上の目標リングからいつでも変更できます'), '✓', 3400);
     await onChanged?.();
    } catch (err) {
     toast(err.message || '跳过失败', '△');
    }
   };

   mRoot.querySelector('#btnObBlank').onclick = async () => {
    try {
     const { finalMajor } = await persistIdentity({ seedStarter: false });
     cacheSet('daily_bundle', null);
     close();
     toast(
      tx(
       `已保存 ${pickedGrade} · ${finalMajor}（每日 ${pickedMin} 分钟），随时可在右上角圆环生成学习计划`,
       `Saved ${pickedGrade} · ${finalMajor} (${pickedMin} min/day). Open the goal ring anytime to generate a plan.`,
       `${pickedGrade}・${finalMajor}（1日${pickedMin}分）で保存しました。`
      ),
      '✓',
      4200
     );
     await onChanged?.();
    } catch (err) {
     toast(err.message || tx('请检查输入项', 'Please check your input', '入力内容を確認してください'), '△');
    }
   };

   mRoot.querySelector('#btnObAiStart').onclick = async (e) => {
    const btn = e.currentTarget;
    const statusEl = mRoot.querySelector('#obStatusMsg');
    if (!syncMinuteUI(minInp?.value ?? pickedMin)) {
     toast(minErr?.textContent || tx('请输入有效的每日学习时长', 'Please enter a valid daily study duration', '有効な学習時間を入力してください'), '△');
     return;
    }
    btn.disabled = true;
    btn.textContent = tx('正在排好今天计划…', 'Building your plan…', '今日の計画を作成中…');
    try {
     const { finalMajor, allTracks, stageLabel } = await persistIdentity({ seedStarter: false });
     if (statusEl) {
      statusEl.textContent = hasConfiguredDirectModel() || !isMobileUnconfigured()
       ? tx(`正在根据 ${stageLabel} · ${pickedGrade} · ${finalMajor} 拆解核心脉络与今日计划…`, `Mapping concepts and today's plan for ${stageLabel} · ${pickedGrade} · ${finalMajor}…`, `${stageLabel}・${pickedGrade}・${finalMajor}の計画を生成中…`)
       : tx(`正在按 ${pickedGrade} · ${finalMajor}（每日 ${pickedMin} 分钟）离线排布起步计划…`, `Building your offline starter plan for ${pickedGrade} · ${finalMajor} (${pickedMin} min/day)…`, `オフライン起步計画を作成中…`);
     }
     const goalTitle = isEn
      ? `${pickedGrade} ${finalMajor} Core Study Plan`
      : isJa
      ? `${pickedGrade} ${finalMajor} コア学習計画`
      : `${pickedGrade}${finalMajor}核心学习计划`;
     const bgText = [finalMajor, ...allTracks].filter(Boolean).join(', ');
     const res = await commitStudyPlanSmart({
      title: goalTitle,
      target_date: defaultTargetDate(60),
      daily_minutes: pickedMin,
      stage: stageLabel,
      grade: pickedGrade,
      major: finalMajor,
      tracks: allTracks,
      background: bgText,
      tutorName: app?.tutorName || 'AI 导师',
     });
     cacheSet('daily_bundle', null);
     close();
     const nodeCnt = res?.concepts?.length || 0;
     const blockCnt = res?.plan?.blocks?.length || 0;
     toast(
      res?.source === 'local_plan'
       ? tx(`已离线排好 ${nodeCnt} 个知识节点与 ${blockCnt} 项今日任务（连电脑或配模型后可继续深化）`, `Built ${nodeCnt} study nodes & ${blockCnt} tasks offline`, `${nodeCnt}件のノードと${blockCnt}件の今日のタスクを作成しました`)
       : tx(`已为 ${pickedGrade} ${finalMajor} 排好 ${nodeCnt} 个知识节点与今日计划`, `Generated ${nodeCnt} concept nodes and today's plan for ${pickedGrade} ${finalMajor}`, `${pickedGrade} ${finalMajor} 向けに ${nodeCnt} 件のノードと今日の計画を作成しました`),
      '✓',
      4000
     );
     await onChanged?.();
    } catch (err) {
     btn.disabled = false;
     btn.textContent = tx(isFirstOnboarding ? '开始使用 →' : '保存并生成计划', isFirstOnboarding ? 'Get Started →' : 'Save & Build Plan', isFirstOnboarding ? 'はじめる →' : '保存して計画作成');
     if (statusEl) {
      statusEl.textContent = tx(
       `生成提示：${err.message || '可先点击保存直接进入'}`,
       `Note: ${err.message || 'You can save and start clean instead'}`,
       `ヒント：${err.message || '先に設定を保存して開始できます'}`
      );
     }
     await onChanged?.();
    }
   };

   mRoot.querySelector('#btnObDemo').onclick = async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = tx('正在导入题库…', 'Importing starter packs…', '問題集を導入中…');
    try {
     await persistIdentity({ seedStarter: false });
     if (!isMobileUnconfigured()) {
      await Promise.all([
       api.post('/api/learn/question-banks/install', { bank_id: 'all' }).catch(() => {}),
       api.post('/api/system/seed-demo', {}).catch(() => {}),
      ]);
      await persistIdentity({ seedStarter: false });
     }
     cacheSet('daily_bundle', null);
     close();
     toast(
      isMobileUnconfigured()
       ? tx('已保存学段配置；连电脑同步或进入资料库可离线导入精选基础题库', 'Saved profile — browse Library or sync with PC to import starter packs', '設定を保存しました')
       : tx('已导入 5 科精选基础题库与示例笔记', 'Imported 5 starter question banks & sample notes', '5教科の基礎問題集とサンプルノートを導入しました'),
      '✓'
     );
     await onChanged?.();
    } catch (err) {
     btn.disabled = false;
     btn.textContent = tx('导入基础题库', 'Starter Pack', '基礎問題集');
     toast(err.message || tx('导入失败，请稍后重试', 'Import failed, please retry', '導入に失敗しました'), '△');
    }
   };

   /* ---------- Tab 1: 制定目标与计划管理 ---------- */
   const listBox = mRoot.querySelector('#goalListBox');
   if (!listBox) return;

   const renderGoals = () => {
    const activeCnt = (goals || []).filter((g) => g && g.active !== false).length;
    const cntEl = mRoot.querySelector('#goalModalCountTitle');
    if (cntEl) cntEl.textContent = tx(`当前进行中 (${activeCnt})`, `Active Goals (${activeCnt})`, `進行中の目標 (${activeCnt})`);
    if (!goals.length) {
     listBox.innerHTML = `<div class="card" style="padding:14px;text-align:center">
      <span class="tiny">${esc(tx('还没有设定学习目标，在下方新增一个，或切到「学段与时长」按学科一键排好今日计划。', 'No study goals yet — add one below or switch to Stage & Pace to auto-build today’s plan.', 'まだ学習目標がありません。下で追加するか「学段・学習時間」から自動作成できます。'))}</span>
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
           <span class="chip ${g.active ? 'ok' : ''}">${g.active ? tx('进行中', 'Active', '進行中') : tx('已暂停', 'Paused', '一時停止')}</span>
           <span class="tiny mono">${tx(`每日 ${g.daily_minutes || 60} 分钟 · 截止 ${esc(g.target_date || '长期')}`, `${g.daily_minutes || 60} min/day · Due ${esc(g.target_date || 'Open')}`, `1日${g.daily_minutes || 60}分 · 期限 ${esc(g.target_date || '無期限')}`)}</span>
          </div>
          ${cList ? `<div class="tiny" style="margin-top:4px">${tx('核心节点：', 'Key nodes: ', '主要ノード：')}${esc(cList)}${(g.concepts || []).length > 6 ? ' …' : ''}</div>` : ''}
         </div>
         <div style="display:flex;gap:6px;align-items:center">
          <button type="button" class="btn sm ghost" data-edit-g="${esc(g.id)}">${tx('编辑', 'Edit', '編集')}</button>
          <button type="button" class="btn sm ghost" data-toggle-g="${esc(g.id)}">${g.active ? tx('暂停', 'Pause', '停止') : tx('启用', 'Resume', '再開')}</button>
          <button type="button" class="btn sm danger ghost" data-del-g="${esc(g.id)}">${tx('删除', 'Delete', '削除')}</button>
         </div>
        </div>
       </div>
      `;
     })
     .join('');

    listBox.querySelectorAll('[data-edit-g]').forEach((b) => {
     b.onclick = () => {
      const gid = b.dataset.editG;
      const cur = goals.find((x) => String(x.id) === String(gid));
      if (!cur) return;
      openModal({
       title: tx('编辑目标与延期', 'Edit Goal & Target Date', '目標を編集・延期'),
       width: 440,
       backdropClass: 'is-mob-dialog-backdrop',
       boxClass: 'is-mob-dialog',
       bodyHTML: `
        <div style="display:grid;gap:10px">
         <div>
          <div class="tiny" style="margin-bottom:4px">${esc(tx('目标名称', 'Goal Title', '目標名'))}</div>
          <input class="input" id="editGoalTitle" value="${esc(cur.title || '')}">
         </div>
         <div class="grid-2" style="gap:8px">
          <div>
           <div class="tiny" style="margin-bottom:4px">${esc(tx('目标日期（可延期）', 'Target Date', '目標日'))}</div>
           <input type="date" class="input" id="editGoalDate" value="${esc(cur.target_date || '')}">
          </div>
          <div>
           <div class="tiny" style="margin-bottom:4px">${esc(tx('每日分钟数', 'Daily Minutes', '1日あたり（分）'))}</div>
           <input type="number" min="5" max="480" class="input" id="editGoalMins" value="${esc(cur.daily_minutes || 60)}">
          </div>
         </div>
        </div>`,
       footHTML: `
        <button type="button" class="btn ghost" id="btnCancelEditGoal">${esc(tx('取消', 'Cancel', 'キャンセル'))}</button>
        <button type="button" class="btn primary" id="btnSaveEditGoal">${esc(tx('保存修改', 'Save Changes', '変更を保存'))}</button>`,
       onMount: (eRoot, eClose) => {
        eRoot.querySelector('#btnCancelEditGoal').onclick = eClose;
        eRoot.querySelector('#btnSaveEditGoal').onclick = async () => {
         const nextTitle = (eRoot.querySelector('#editGoalTitle')?.value || '').trim();
         const nextDate = (eRoot.querySelector('#editGoalDate')?.value || '').trim() || null;
         const minsRes = validatePositiveIntMinutes(eRoot.querySelector('#editGoalMins')?.value);
         if (!nextTitle) {
          toast(tx('请填写目标名称', 'Please enter a goal title', '目標名を入力してください'), '△');
          return;
         }
         if (!minsRes.ok) {
          toast(minsRes.error, '△');
          return;
         }
         const patch = { title: nextTitle, target_date: nextDate, daily_minutes: minsRes.value };
         await api.put(`/api/learn/goals/${encodeURIComponent(gid)}`, patch).catch(() => {});
         if (isDesktopConnected()) {
          await api.get('/api/learn/plan?regenerate=true').catch(() => {});
         }
         goals = await api.get('/api/learn/goals?active_only=false').catch(() =>
          goals.map((x) => (String(x.id) === String(gid) ? { ...x, ...patch } : x))
         );
         eClose();
         renderGoals();
         cacheSet('daily_bundle', null);
         window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'goal_edit' } }));
         toast(tx('已更新目标与日期', 'Goal updated', '目標を更新しました'), '✓');
         await onChanged?.();
        };
       },
      });
     };
    });

    listBox.querySelectorAll('[data-toggle-g]').forEach((b) => {
     b.onclick = async () => {
      const gid = b.dataset.toggleG;
      const cur = goals.find((x) => String(x.id) === String(gid));
      if (!cur) return;
      try {
       await api.put(`/api/learn/goals/${encodeURIComponent(gid)}`, { active: !cur.active });
       if (isDesktopConnected()) {
        await api.get('/api/learn/plan?regenerate=true').catch(() => {});
       } else {
        await toggleLocalGoalForSync(gid, !cur.active).catch(() => {});
       }
      } catch (e) {
       if (!isDesktopConnected() || e?.isOffline) await toggleLocalGoalForSync(gid, !cur.active);
       else throw e;
      }
      goals = await api.get('/api/learn/goals?active_only=false').catch(() =>
       goals.map((x) => (String(x.id) === String(gid) ? { ...x, active: !cur.active } : x))
      );
      renderGoals();
      cacheSet('daily_bundle', null);
      window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'goal_toggle' } }));
      await onChanged?.();
     };
    });

    listBox.querySelectorAll('[data-del-g]').forEach((b) => {
     b.onclick = async () => {
      const gid = b.dataset.delG;
      try {
       await api.del(`/api/learn/goals/${encodeURIComponent(gid)}`);
       if (isDesktopConnected()) {
        await api.get('/api/learn/plan?regenerate=true').catch(() => {});
       } else {
        await deleteLocalGoalForSync(gid).catch(() => {});
       }
      } catch (e) {
       if (!isDesktopConnected() || e?.isOffline) await deleteLocalGoalForSync(gid);
       else throw e;
      }
      goals = await api.get('/api/learn/goals?active_only=false').catch(() => goals.filter((x) => String(x.id) !== String(gid)));
      renderGoals();
      cacheSet('daily_bundle', null);
      window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'goal_delete' } }));
      toast(tx('已删除目标并更新今日计划', 'Deleted goal and updated today’s plan', '目標を削除しました'));
      await onChanged?.();
     };
    });
   };

   renderGoals();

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
    aiBtn.textContent = tx('正在生成学习计划预览…', 'Generating plan preview…', '計画プレビューを作成中…');
    if (stEl) stEl.textContent = tx('先为你生成可编辑的阶段学习计划，确认无误后再写入今日队列与知识网…', 'Generating editable milestones for review before adding to Today…', '編集可能なマイルストーンを生成中…');
    try {
     const stObj = getStageObj();
     const allSubjs = Array.from(selectedSubjects);
     const prev = await previewStudyPlanSmart({
      title,
      target_date,
      daily_minutes,
      stage: stObj.label,
      grade: pickedGrade,
      major: allSubjs[0] || '',
      tracks: allSubjs.slice(1),
      background,
      tutorName: app?.tutorName || 'AI 导师',
     });
     let draftConcepts = Array.isArray(prev?.concepts) ? prev.concepts.map((c) => ({ ...c })) : [];
     openModal({
      title: `${tx('确认学习计划', 'Confirm Study Plan', '学習計画の確認')} · ${esc(title)}`,
      width: 600,
      backdropClass: 'is-mob-dialog-backdrop',
      boxClass: 'is-mob-dialog',
      bodyHTML: `
       <div style="display:grid;gap:10px">
        <div class="tiny">${esc(tx('先审阅并调整以下阶段节点（可改名、删减、调序或补充），确认后再写入今日计划与知识网：', 'Review or reorder milestones below before committing to Today and your graph:', '以下のノードを確認・編集してから反映します：'))}</div>
        <div id="planPreviewList" style="display:grid;gap:7px;max-height:48vh;overflow:auto"></div>
        <div style="display:flex;gap:6px">
         <input class="input" id="planPreviewAddName" placeholder="${esc(tx('补充阶段节点名称（可选）…', 'Add milestone name (optional)…', 'ノード名を追加（任意）…'))}" style="flex:1">
         <button type="button" class="btn sm" id="btnPlanPreviewAdd">${esc(tx('+ 添加节点', '+ Add Node', '+ 追加'))}</button>
        </div>
       </div>`,
      footHTML: `
       <button type="button" class="btn ghost" id="btnPlanPreviewCancel">${esc(tx('返回修改', 'Back', '戻る'))}</button>
       <button type="button" class="btn primary" id="btnPlanPreviewConfirm">${esc(tx('确认计划并排入今日 →', 'Confirm & Schedule →', '確定して反映 →'))}</button>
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
           <input class="input" data-pv-sum="${i}" value="${esc(c.summary || '')}" placeholder="${esc(tx('一句话说明（选填）', 'Short summary (optional)', '一言メモ（任意）'))}" style="height:28px;font-size:12px">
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
        cBtn.textContent = tx('正在写入计划…', 'Scheduling…', '反映中…');
        try {
         const cleanList = draftConcepts.filter((c) => String(c.name || '').trim());
         const res = await commitStudyPlanSmart({
          title,
          target_date,
          daily_minutes,
          stage: stObj.label,
          grade: pickedGrade,
          major: allSubjs[0] || '',
          tracks: allSubjs.slice(1),
          background,
          approved_concepts: cleanList,
          draft_cards: true,
          tutorName: app?.tutorName || 'AI 导师',
         });
         pClose();
         close();
         cacheSet('daily_bundle', null);
         const cnt = res?.concepts?.length || cleanList.length;
         toast(tx(`学习计划已确认：${cnt} 个节点入图并排入今日队列`, `Plan confirmed: ${cnt} nodes added to Today`, `${cnt}件のノードを今日の計画に反映しました`), '✓');
         await onChanged?.();
        } catch (err) {
         toast(`写入失败：${err.message}`, '✕');
         cBtn.disabled = false;
         cBtn.textContent = tx('确认计划并排入今日 →', 'Confirm & Schedule →', '確定して反映 →');
        }
       };
      },
     });
    } catch (err) {
     if (stEl) stEl.textContent = tx(`生成计划预览失败：${err.message || '请检查网络或模型配置'}`, `Preview failed: ${err.message || 'Check network or model'}`, `プレビュー生成失敗：${err.message || ''}`);
    } finally {
     aiBtn.disabled = false;
     aiBtn.textContent = tx('AI 拆解并排入计划', 'Build Study Plan', '学習計画を作成');
    }
   };

   mRoot.querySelector('#btnManualCreateGoal').onclick = async () => {
    const title = mRoot.querySelector('#ngTitle').value.trim();
    if (!title) {
     toast(tx('请先填写目标名称', 'Please enter a goal title', '目標名を入力してください'));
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
    let savedOffline = !isDesktopConnected();
    try {
     res = (await api.post('/api/learn/goals', {
      title,
      target_date,
      daily_minutes,
      background: rawExtra,
     })) || {};
     if (!isDesktopConnected()) {
      await recordLocalGoalForSync({ title, target_date, daily_minutes }).catch(() => {});
     }
    } catch (e) {
     if (!isDesktopConnected() || e?.isOffline) {
      res = (await recordLocalGoalForSync({ title, target_date, daily_minutes })) || {};
      savedOffline = true;
     } else {
      throw e;
     }
    }
    window.dispatchEvent(new CustomEvent('kw:learning-updated', { detail: { source: 'goal_create' } }));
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
      ? tx('学习目标已保存在本机，随时可点下方「立即拆解」排入今日队列。', 'Goal saved locally — tap Break Down below to schedule today’s blocks.', '目標を端末に保存しました。')
      : `${prefHint}已为知识树预生成 ${skelCnt} 个骨架节点并更新今日计划。`;
    }
    if (postPromptEl) postPromptEl.classList.remove('hidden');
    toast(savedOffline ? tx('目标已保存本机，已更新今日计划', 'Goal saved locally', '目標を保存しました') : '目标已记下，已预生成知识树骨架', '✓');
    await onChanged?.();
   };

   mRoot.querySelector('#btnNgQuickAiSplit')?.addEventListener('click', async () => {
    if (!lastSavedGoalDraft) return;
    await runAiBreakdown(lastSavedGoalDraft);
   });

   mRoot.querySelector('#btnAiCreateGoal').onclick = async () => {
    const title = mRoot.querySelector('#ngTitle').value.trim();
    if (!title) {
     toast(tx('请先填写目标名称', 'Please enter a goal title', '目標名を入力してください'));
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
