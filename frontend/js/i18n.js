/* 知络 KnowWeave · 界面多语言引擎（简体中文 / English / 日本語）
 * - 支持设置页一键切换，自动持久化至本地偏好与服务端 /api/system/preferences（同步影响 AI 默认回复语言）
 * - 覆盖主导航、侧栏、按钮、设置、资料广场、练习、笔记、知识网、上下文浮窗及空状态
 */

import { EXACT_PHRASES, PATTERN_RULES } from './i18n_phrases.js?v=84';
import { EXTRA_EXACT_PHRASES, EXTRA_PATTERN_RULES } from './i18n_ui_en.js?v=84';
import {
  ERROR_MESSAGES,
  formatErrorCode as _formatErrorCode,
  formatApiError as _formatApiError,
} from './i18n_errors.js?v=84';

const UI_LANG_STORAGE_KEY = 'kw_ui_lang_v1';

export const LANG_OPTIONS = [
  { id: 'zh-CN', label: '简体中文', short: '中文' },
  { id: 'en', label: 'English', short: 'EN' },
  { id: 'ja', label: '日本語', short: '日本語' },
];

const DICTS = {
  'zh-CN': {
    'app.title': '知络 KnowWeave · 学习工作台',
    'app.brand': '知络',
    'nav.today': '今日',
    'nav.chat': '对话',
    'nav.notes': '笔记',
    'nav.graph': '知识网',
    'nav.learn': '练习',
    'nav.media': '网课',
    'nav.studio': '设置',
    'nav.new_chat': '新开对话',
    'nav.mode': '方式',
    'nav.mode_tip': '选择开始对话的方式（导师 / 费曼 / 出题 / 精读）',
    'nav.collapse_tip': '收起或展开侧栏 (Ctrl+B)',
    'nav.profile_tip': '个人资料与外观',
    'nav.search_ph': '搜历史对话，或按 Ctrl+K',
    'nav.search_mob_ph': '搜一下聊过的对话…',
    'nav.learner': '学习者',
    'nav.skin_tip': '切换皮肤（纸墨 / 素白 / 书卷）',
    'nav.theme_tip': '浅色 / 深色',
    'sidebar.pinned': '置顶',
    'sidebar.sessions': '会话',
    'sidebar.archived': '已归档',
    'sidebar.no_sessions': '暂无活跃会话',
    'spiro.close': '收起',
    'spiro.open_nav': '展开导航',
    'spiro.sub_daily': '学习概览',
    'spiro.sub_chat': '导师工作台',
    'spiro.sub_notes': '理解梳理',
    'spiro.sub_graph': '知识脉络',
    'spiro.sub_learn': '题库与资料',
    'spiro.sub_media': '视频与口语',
    'spiro.sub_studio': '模型与外观',
    'btn.done': '完成',
    'btn.save': '保存',
    'btn.cancel': '取消',
    'btn.reset': '重置筛选',
    'btn.close': '关闭',
    'btn.submit_grade': '提交判分',
    'btn.translate_zh': '译成中文',
    'btn.translate_en': '译成英文',
    'btn.translate_ja': '译成日文',
    'btn.show_original': '查看原文',
    'btn.translating': '翻译中…',
    'btn.translate_pack': '整包翻译',
    'btn.show_pack_orig': '全部显示原文',
    'btn.open_code': '在代码练习台打开',
    'btn.use_now': '去使用 →',
    'btn.remove': '移除',
    'btn.details': '详情与预览',
    'btn.download_quiz': '一键下载进题库',
    'btn.download_kb': '一键下载进知识库',
    'btn.sync_pack': '补全同步',
    'btn.visit_site': '前往原站 ↗',
    'set.title': '设置',
    'set.appearance': '界面外观',
    'set.language': '界面语言',
    'set.language_hint': '切换导航、按钮与提示语言；AI 回复也会默认跟随当前语言',
    'set.mood_presets': '推荐搭配',
    'set.mood_presets_hint': '底纸与矿物墨色成套调和，一键直达耐看组合',
    'set.skin': '界面风格',
    'set.skin_hint': '只换底色与纸感，不改变布局与强调色',
    'set.theme': '明暗模式',
    'set.light': '浅色',
    'set.dark': '深色',
    'set.palette': '主题强调色',
    'set.font': '阅读字体',
    'set.font_sans': '现代黑体',
    'set.font_serif': '出版宋体',
    'set.font_fangsong': '书卷仿宋',
    'set.font_kaiti': '手写楷体',
    'set.font_rounded': '圆润柔和',
    'set.font_mono': '等宽极客',
    'set.font_system': '系统原生',
    'set.in_use': '使用中',
    'set.btn_style': '按钮触感',
    'set.btn_style_hint': '微厚度哑光实体手感，按下即感下压反馈（遵循减少动态设置）',
    'set.bg_motif': '背景纹理与动效',
    'set.bg_motif_hint': '按纹理能力自适应展示有效动效；右侧支持实时交互预览',
    'set.bg_motion': '背景动效',
    'set.profile': '个人档案',
    'set.privacy': '隐私与数据',
    'set.tab_appearance': '外观手感',
    'set.tab_ai': '模型与学习',
    'set.tab_system': '同步与系统',
    'set.grp_prefs': '外观与通用',
    'set.grp_models': '模型服务',
    'set.grp_teach': 'AI 教学偏好',
    'set.grp_data': '资料与记忆',
    'set.grp_ext': '扩展能力',
    'set.grp_sys': '同步与状态',
    'set.repair': '诊断与修复',
    'learn.title': '练习',
    'learn.tab_sets': '题库',
    'learn.tab_plan': '计划与闪卡',
    'learn.tab_wrong': '错题本',
    'learn.tab_drafts': '草稿箱',
    'learn.code_deck': '代码练习台',
    'learn.import_q': '导入题目',
    'learn.goals': '目标',
    'learn.store': '资料商城',
    'learn.tab_store': '资料商城',
    'learn.my_sets': '我的题集',
    'learn.official_banks': '官方精选库',
    'learn.install_all': '全部导入',
    'learn.ready': '已就绪',
    'learn.search_classic': '检索真题',
    'learn.ai_gen': 'AI 出题',
    'learn.empty_sets': '暂无已导入题集',
    'learn.empty_arena': '从左侧选择题集，或在上方输入主题由 AI 即时出题',
    'learn.empty_wrong': '当前没有未巩固的错题',
    'learn.wrong_title': '错题复盘与变式练习（连对 3 次就过关）',
    'learn.wrong_hint': '讲解相关新概念时会自动穿插这些错题',
    'learn.topic_ph': '输入考察知识点或主题（如：环形缓冲区、Dijkstra 最短路、SQL 聚合）…',
    'store.title': '资料商城',
    'store.subtitle': '收录离线内置种子与开源在线题库讲义（覆盖高中、大学、考研、竞赛及语言词汇），一键下载导入并完整保留许可证与署名。',
    'store.pick_questions': '按需挑题',
    'store.import_mine': '+ 导入我的题库或资料',
    'store.remote_cfg': '远程目录',
    'store.tab_all': '全部',
    'store.tab_quiz': '题库',
    'store.tab_code': '编程练习',
    'store.tab_docs': '讲义与练习册',
    'store.tab_links': '外部站点',
    'store.tab_installed': '已下载',
    'store.search_ph': '搜学科、竞赛、经典题、教材或许可证…',
    'store.sort_rec': '为你推荐优先',
    'store.sort_cnt': '题量 / 篇数优先',
    'store.sort_inst': '已下载优先',
    'store.empty': '当前筛选条件下没有找到匹配的题包或资料，可点击重置筛选查看全部。',
    'chat.ctx_title': '上下文与思考深度',
    'chat.cache_hit': '缓存命中',
    'chat.cache_local': '本地命中',
    'chat.cache_prefix': '前缀复用',
    'chat.cache_miss': '缓存未命中',
    'chat.provider_cache': '服务商提示缓存',
    'chat.local_cache': '本地上下文缓存',
    'chat.prefix_reuse': '静态前缀复用',
    'chat.hit': '命中',
    'chat.miss': '未命中',
    'chat.reused': '已复用',
    'chat.first_turn': '首次建立',
    'chat.compact': '精简早期对话',
    'home.today_plan': '今日计划',
    'home.weekly_report': '学习周报',
    'home.learning_path': '学习路径',
    'home.cross_obs': '跨学科观察',
    'home.rhythm': '学习节律与巩固',
    'home.start_new': '开始今日学新',
    'home.continue': '继续学习',
    'home.enter_chat': '进入对话 →',
    'home.goals': '学习目标',
    'home.set_goal': '制定目标',
    'home.empty_title': '还没有学习记录，按你的步调轻松开始',
    'home.empty_sub': '直接提问开聊、在练习里打开资料挑一套免费题库或讲义导入，或者先定一个小目标，系统会随你的真实学习足迹自动生成今日安排。',
    'home.ask_now': '提问 →',
    'home.open_store': '↓ 打开资料',
    'home.ext_topics': '延伸切入专题',
    'home.rotate': '换一批',
    'home.flashcards': '闪卡',
    'home.mistakes': '错题',
    'home.report_btn': '周报 →',
    'home.go_graph': '知识网 →',
    'unit.min': '分钟',
  },
  en: {
    'app.title': 'KnowWeave · Study Workbench',
    'app.brand': 'KnowWeave',
    'nav.today': 'Today',
    'nav.chat': 'Chat',
    'nav.notes': 'Notes',
    'nav.graph': 'Graph',
    'nav.learn': 'Practice',
    'nav.media': 'Courses',
    'nav.studio': 'Settings',
    'nav.new_chat': 'New Chat',
    'nav.mode': 'Mode',
    'nav.mode_tip': 'Choose study mode (Tutor / Feynman / Quiz / Reader)',
    'nav.collapse_tip': 'Toggle Sidebar (Ctrl+B)',
    'nav.profile_tip': 'Profile & Appearance',
    'nav.search_ph': 'Search chats or press Ctrl+K',
    'nav.search_mob_ph': 'Search past chats…',
    'nav.learner': 'Learner',
    'nav.skin_tip': 'Switch paper skin (Classic / Pure / Atelier)',
    'nav.theme_tip': 'Light / Dark',
    'sidebar.pinned': 'Pinned',
    'sidebar.sessions': 'Chats',
    'sidebar.archived': 'Archived',
    'sidebar.no_sessions': 'No active chats yet',
    'spiro.close': 'Hide',
    'spiro.open_nav': 'Open Navigation',
    'spiro.sub_daily': 'Daily Overview',
    'spiro.sub_chat': 'AI Workbench',
    'spiro.sub_notes': 'Markdown Vault',
    'spiro.sub_graph': 'Concept Map',
    'spiro.sub_learn': 'Sets & Store',
    'spiro.sub_media': 'Video & Oral',
    'spiro.sub_studio': 'Models & UI',
    'btn.done': 'Done',
    'btn.save': 'Save',
    'btn.cancel': 'Cancel',
    'btn.reset': 'Reset Filters',
    'btn.close': 'Close',
    'btn.submit_grade': 'Submit & Grade',
    'btn.translate_zh': 'Translate to Chinese',
    'btn.translate_en': 'Translate to English',
    'btn.translate_ja': 'Translate to Japanese',
    'btn.show_original': 'Show Original',
    'btn.translating': 'Translating…',
    'btn.translate_pack': 'Translate Pack',
    'btn.show_pack_orig': 'Show Originals',
    'btn.open_code': 'Open in Code Pad',
    'btn.use_now': 'Open →',
    'btn.remove': 'Remove',
    'btn.details': 'Details & Preview',
    'btn.download_quiz': 'Download to Practice',
    'btn.download_kb': 'Download to Library',
    'btn.sync_pack': 'Sync',
    'btn.visit_site': 'Open Source Site ↗',
    'set.title': 'Settings',
    'set.appearance': 'Appearance',
    'set.language': 'Interface Language',
    'set.language_hint': 'Switches UI labels across views; AI replies also follow this language by default',
    'set.mood_presets': 'Curated Pairings',
    'set.mood_presets_hint': 'Coordinated paper and mineral-ink presets in one tap',
    'set.skin': 'Paper Skin',
    'set.skin_hint': 'Changes paper surface and ink tones without altering layout or accent',
    'set.theme': 'Color Mode',
    'set.light': 'Light',
    'set.dark': 'Dark',
    'set.palette': 'Accent Color',
    'set.font': 'Reading Font',
    'set.font_sans': 'Modern Sans',
    'set.font_serif': 'Editorial Serif',
    'set.font_fangsong': 'Book FangSong',
    'set.font_kaiti': 'Calligraphic Kai',
    'set.font_rounded': 'Soft Rounded',
    'set.font_mono': 'Monospace',
    'set.font_system': 'System Native',
    'set.in_use': 'Active',
    'set.btn_style': 'Button Feel',
    'set.btn_style_hint': 'Matte micro-depth tactile feedback without glare (respects reduced motion)',
    'set.bg_motif': 'Background Geometry & Motion',
    'set.bg_motif_hint': 'Adaptive motion controls with live local-warp preview on the right',
    'set.bg_motion': 'Motion',
    'set.profile': 'Profile',
    'set.privacy': 'Privacy & Data',
    'set.tab_appearance': 'Appearance',
    'set.tab_ai': 'Models & Study',
    'set.tab_system': 'Sync & System',
    'set.grp_prefs': 'Appearance',
    'set.grp_models': 'Models',
    'set.grp_teach': 'AI Teaching',
    'set.grp_data': 'Data & Memory',
    'set.grp_ext': 'Extensions',
    'set.grp_sys': 'Sync & Status',
    'set.repair': 'Diagnostics',
    'learn.title': 'Practice',
    'learn.tab_sets': 'Question Sets',
    'learn.tab_plan': 'Plan & Cards',
    'learn.tab_wrong': 'Mistake Book',
    'learn.tab_drafts': 'Drafts',
    'learn.code_deck': 'Code Pad',
    'learn.import_q': 'Import',
    'learn.goals': 'Goals',
    'learn.store': 'Resource Store',
    'learn.tab_store': 'Store',
    'learn.my_sets': 'My Sets',
    'learn.official_banks': 'Built-in Banks',
    'learn.install_all': 'Install All',
    'learn.ready': 'Ready',
    'learn.search_classic': 'Classic Problems',
    'learn.ai_gen': 'Generate',
    'learn.empty_sets': 'No question sets yet',
    'learn.empty_arena': 'Select a set on the left or enter a topic above to generate questions',
    'learn.empty_wrong': 'No unmastered mistakes right now',
    'learn.wrong_title': 'Mistake Review & Variants (3 correct in a row to clear)',
    'learn.wrong_hint': 'Related mistakes are interleaved automatically during tutoring',
    'learn.topic_ph': 'Enter a topic or concept (e.g. Ring Buffer, Dijkstra, SQL Joins)…',
    'store.title': 'Resource Store',
    'store.subtitle': 'Offline seed packs and open-licensed online question banks (High School, University, Grad Exam, Contests & Vocabulary) with full license & attribution.',
    'store.pick_questions': 'Custom Mix',
    'store.import_mine': '+ Import Own Pack',
    'store.remote_cfg': 'Remote Feeds',
    'store.tab_all': 'All',
    'store.tab_quiz': 'Quizzes',
    'store.tab_code': 'Coding',
    'store.tab_docs': 'Notes & PDFs',
    'store.tab_links': 'External Links',
    'store.tab_installed': 'Installed',
    'store.search_ph': 'Search subjects, contests, classics, or licenses…',
    'store.sort_rec': 'Recommended',
    'store.sort_cnt': 'Most Items',
    'store.sort_inst': 'Installed First',
    'store.empty': 'No matching packs under current filters. Click Reset Filters to view all.',
    'chat.ctx_title': 'Context & Reasoning',
    'chat.cache_hit': 'Cache Hit',
    'chat.cache_local': 'Local Hit',
    'chat.cache_prefix': 'Prefix Reused',
    'chat.cache_miss': 'Cache Miss',
    'chat.provider_cache': 'Provider Prompt Cache',
    'chat.local_cache': 'Local Context Cache',
    'chat.prefix_reuse': 'Static Prefix Reuse',
    'chat.hit': 'Hit',
    'chat.miss': 'Miss',
    'chat.reused': 'Reused',
    'chat.first_turn': 'Initial',
    'chat.compact': 'Compress History',
    'home.today_plan': "Today's Plan",
    'home.weekly_report': 'Weekly Report',
    'home.learning_path': 'Learning Path',
    'home.cross_obs': 'Cross-Disciplinary Notes',
    'home.rhythm': 'Weekly Rhythm',
    'home.start_new': 'Start New Lesson',
    'home.continue': 'Continue Study',
    'home.enter_chat': 'Open Chat →',
    'home.goals': 'Goals',
    'home.set_goal': 'Set Goal',
    'home.empty_title': 'Fresh workspace — start at your own pace',
    'home.empty_sub': 'Ask your AI tutor anything right away, browse free open-licensed packs in Practice Store, or set a study goal to build a personalized daily plan.',
    'home.ask_now': 'Ask →',
    'home.open_store': '↓ Open Store',
    'home.ext_topics': 'Explore Next',
    'home.rotate': 'Refresh',
    'home.flashcards': 'Cards',
    'home.mistakes': 'Mistakes',
    'home.report_btn': 'Report →',
    'home.go_graph': 'Graph →',
    'unit.min': 'min',
  },
  ja: {
    'app.title': '知絡 KnowWeave · 学習ワークベンチ',
    'app.brand': '知絡',
    'nav.today': '今日',
    'nav.chat': '対話',
    'nav.notes': 'ノート',
    'nav.graph': '知識網',
    'nav.learn': '演習',
    'nav.media': '動画講義',
    'nav.studio': '設定',
    'nav.new_chat': '新しい対話',
    'nav.mode': 'モード',
    'nav.mode_tip': '学習モードを選択（チューター / ファインマン / 出題 / 精読）',
    'nav.collapse_tip': 'サイドバー開閉 (Ctrl+B)',
    'nav.profile_tip': 'プロフィールと外観',
    'nav.search_ph': '履歴を検索、または Ctrl+K',
    'nav.search_mob_ph': '過去の対話を検索…',
    'nav.learner': '学習者',
    'nav.skin_tip': '紙面テーマ切替（紙墨 / 素白 / 書巻）',
    'nav.theme_tip': 'ライト / ダーク',
    'sidebar.pinned': 'ピン留め',
    'sidebar.sessions': '対話履歴',
    'sidebar.archived': 'アーカイブ',
    'sidebar.no_sessions': '進行中の対話はありません',
    'spiro.close': '閉じる',
    'spiro.open_nav': 'ナビを開く',
    'spiro.sub_daily': '今日の概要',
    'spiro.sub_chat': 'AI 対話',
    'spiro.sub_notes': 'ノート庫',
    'spiro.sub_graph': '概念マップ',
    'spiro.sub_learn': '問題集・資料',
    'spiro.sub_media': '動画と口頭復習',
    'spiro.sub_studio': 'モデルと外観',
    'btn.done': '完了',
    'btn.save': '保存',
    'btn.cancel': 'キャンセル',
    'btn.reset': '条件をリセット',
    'btn.close': '閉じる',
    'btn.submit_grade': '採点する',
    'btn.translate_zh': '中国語に翻訳',
    'btn.translate_en': '英語に翻訳',
    'btn.translate_ja': '日本語に翻訳',
    'btn.show_original': '原文を表示',
    'btn.translating': '翻訳中…',
    'btn.translate_pack': 'まとめて翻訳',
    'btn.show_pack_orig': 'すべて原文へ',
    'btn.open_code': 'コード練習で開く',
    'btn.use_now': '開く →',
    'btn.remove': '削除',
    'btn.details': '詳細とプレビュー',
    'btn.download_quiz': '問題集へ追加',
    'btn.download_kb': 'ライブラリに追加',
    'btn.sync_pack': '同期',
    'btn.visit_site': '公式サイトへ ↗',
    'set.title': '設定',
    'set.appearance': '外観',
    'set.language': '表示言語',
    'set.language_hint': 'UI の言語を切り替えます。AI の応答も既定でこの言語になります',
    'set.mood_presets': 'おすすめ配色',
    'set.mood_presets_hint': '紙色とインク色の調和セットをワンタップ適用',
    'set.skin': '紙面スキン',
    'set.skin_hint': 'レイアウトや強調色を変えずに背景と文字色のみ調整します',
    'set.theme': 'カラーモード',
    'set.light': 'ライト',
    'set.dark': 'ダーク',
    'set.palette': 'アクセントカラー',
    'set.font': '本文フォント',
    'set.font_sans': 'モダンゴシック',
    'set.font_serif': '出版明朝',
    'set.font_fangsong': '仿宋風',
    'set.font_kaiti': '楷書体',
    'set.font_rounded': '丸ゴシック',
    'set.font_mono': '等幅フォント',
    'set.font_system': 'システム標準',
    'set.in_use': '使用中',
    'set.btn_style': 'ボタンの質感',
    'set.btn_style_hint': '反射のない微厚ボタンと押下フィードバック（モーション軽減設定に準拠）',
    'set.bg_motif': '背景パターンと動き',
    'set.bg_motif_hint': 'パターンに応じて動きを最適化し、右側でリアルタイム確認できます',
    'set.bg_motion': '背景モーション',
    'set.profile': 'プロフィール',
    'set.privacy': 'プライバシーとデータ',
    'set.tab_appearance': '外観',
    'set.tab_ai': 'モデルと学習',
    'set.tab_system': '同期とシステム',
    'set.grp_prefs': '外観と一般',
    'set.grp_models': 'モデル設定',
    'set.grp_teach': 'AI 指導設定',
    'set.grp_data': '資料と記憶',
    'set.grp_ext': '拡張機能',
    'set.grp_sys': '同期と状態',
    'set.repair': '診断と修復',
    'learn.title': '演習',
    'learn.tab_sets': '問題集',
    'learn.tab_plan': '計画・カード',
    'learn.tab_wrong': '間違いノート',
    'learn.tab_drafts': '下書き',
    'learn.code_deck': 'コード練習',
    'learn.import_q': '問題インポート',
    'learn.goals': '目標',
    'learn.store': '資料広場',
    'learn.tab_store': '資料広場',
    'learn.my_sets': 'マイ問題集',
    'learn.official_banks': '内蔵問題集',
    'learn.install_all': 'すべて追加',
    'learn.ready': '準備完了',
    'learn.search_classic': '定番問題を検索',
    'learn.ai_gen': 'AI 出題',
    'learn.empty_sets': '問題集はまだありません',
    'learn.empty_arena': '左から問題集を選ぶか、上でテーマを入力して出題してください',
    'learn.empty_wrong': '未定着の間違いはありません',
    'learn.wrong_title': '間違い分析と類題演習（3回連続正解で定着）',
    'learn.wrong_hint': '関連する新概念の学習時に自動で出題されます',
    'learn.topic_ph': 'テーマや概念を入力（例：リングバッファ、ダイクストラ法、SQL結合）…',
    'store.title': '資料広場',
    'store.subtitle': 'オフライン収録パックとオープンライセンスのオンライン問題集（高校・大学・院試・競技・語彙）をライセンスと出典付きで導入できます。',
    'store.pick_questions': '条件で抽出',
    'store.import_mine': '+ 自分の問題/資料を追加',
    'store.remote_cfg': 'リモート目録',
    'store.tab_all': 'すべて',
    'store.tab_quiz': '問題集',
    'store.tab_code': 'プログラミング',
    'store.tab_docs': '講義・PDF',
    'store.tab_links': '外部リンク',
    'store.tab_installed': '導入済み',
    'store.search_ph': '教科、競技、定番問題、ライセンスで検索…',
    'store.sort_rec': 'おすすめ順',
    'store.sort_cnt': '収録数順',
    'store.sort_inst': '導入済み優先',
    'store.empty': '条件に一致するパックが見つかりませんでした。リセットして全体を表示できます。',
    'chat.ctx_title': 'コンテキストと思考深度',
    'chat.cache_hit': 'キャッシュヒット',
    'chat.cache_local': 'ローカルヒット',
    'chat.cache_prefix': 'プレフィックス再利用',
    'chat.cache_miss': 'キャッシュミス',
    'chat.provider_cache': 'プロバイダキャッシュ',
    'chat.local_cache': 'ローカルコンテキスト',
    'chat.prefix_reuse': '静的プレフィックス再利用',
    'chat.hit': 'ヒット',
    'chat.miss': 'ミス',
    'chat.reused': '再利用済',
    'chat.first_turn': '初回構築',
    'chat.compact': '過去の対話を要約',
    'home.today_plan': '今日の計画',
    'home.weekly_report': '週間レポート',
    'home.learning_path': '学習パス',
    'home.cross_obs': '分野横断ノート',
    'home.rhythm': '週間リズム',
    'home.start_new': '新しい学習を開始',
    'home.continue': '学習を続ける',
    'home.enter_chat': '対話を開く →',
    'home.goals': '学習目標',
    'home.set_goal': '目標を設定',
    'home.empty_title': 'まだ学習記録がありません。自分のペースで始めましょう',
    'home.empty_sub': 'AIにすぐ質問したり、演習の資料広場から無料問題集を追加したり、学習目標を設定して今日の計画を自動作成できます。',
    'home.ask_now': '質問する →',
    'home.open_store': '↓ 資料広場',
    'home.ext_topics': '次のおすすめテーマ',
    'home.rotate': '入れ替え',
    'home.flashcards': 'カード',
    'home.mistakes': '間違い',
    'home.report_btn': '週報 →',
    'home.go_graph': '知識網 →',
    'unit.min': '分',
  },
};

export function normalizeUiLang(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (s.startsWith('en')) return 'en';
  if (s.startsWith('ja') || s === 'jp') return 'ja';
  return 'zh-CN';
}

let _runtimeUiLang = null;

export function getUiLang() {
  try {
    if (typeof globalThis !== 'undefined' && globalThis.__KW_UI_LANG__) {
      return globalThis.__KW_UI_LANG__;
    }
    if (_runtimeUiLang) return _runtimeUiLang;
    if (typeof window !== 'undefined' && window.location?.search) {
      const qLang = new URLSearchParams(window.location.search).get('lang');
      if (qLang) return normalizeUiLang(qLang);
    }
    const dsLang = document.documentElement?.dataset?.lang;
    if (dsLang) return normalizeUiLang(dsLang);
    const saved = localStorage.getItem(UI_LANG_STORAGE_KEY);
    if (saved) return normalizeUiLang(saved);
    const htmlLang = document.documentElement?.lang;
    if (htmlLang) return normalizeUiLang(htmlLang);
  } catch {}
  return 'zh-CN';
}

export function setUiLang(lang) {
  const code = normalizeUiLang(lang);
  _runtimeUiLang = code;
  try {
    if (typeof globalThis !== 'undefined') globalThis.__KW_UI_LANG__ = code;
    localStorage.setItem(UI_LANG_STORAGE_KEY, code);
    if (typeof window !== 'undefined' && window.location?.search && window.history?.replaceState) {
      const u = new URL(window.location.href);
      if (u.searchParams.has('lang') && u.searchParams.get('lang') !== code) {
        u.searchParams.set('lang', code);
        window.history.replaceState(null, '', u.toString());
      }
    }
  } catch {}
  if (typeof document !== 'undefined') {
    document.documentElement.lang = code;
    document.documentElement.dataset.lang = code;
    document.title = t('app.title');
  }
  return code;
}

export function t(key, fallback = '') {
  const lang = getUiLang();
  const dict = DICTS[lang] || DICTS['zh-CN'];
  if (dict && dict[key] !== undefined) return dict[key];
  if (DICTS['zh-CN'][key] !== undefined) return DICTS['zh-CN'][key];
  return fallback || key;
}

const CJK_RE = /[\u4e00-\u9fff]/;
const NO_I18N_ATTR_SELECTOR =
 '[data-no-i18n], code, pre, script, style, .prose, .vault-source, .qa-stem, .quiz-opt, .msg-body, .sess-title, .tree-file-name, .vsc-deck-stem, .cm-editor, .katex, .kw-mermaid-card, .kw-gtree-name';
const NO_I18N_TEXT_SELECTOR = `textarea, ${NO_I18N_ATTR_SELECTOR}`;
const ALL_PATTERN_RULE_GROUPS = [EXTRA_PATTERN_RULES, PATTERN_RULES];

const _origTextMap = new WeakMap();
const _lastTextMap = new WeakMap();
const _origAttrMap = new WeakMap();
const _lastAttrMap = new WeakMap();
let _i18nObserver = null;
let _i18nPendingRoots = new Set();
let _i18nFlushScheduled = false;

export function translateUiString(raw, lang = getUiLang()) {
 if (raw === null || raw === undefined) return '';
 const str = String(raw);
 if (lang === 'zh-CN' || !str || !CJK_RE.test(str)) return str;
 const langIdx = lang === 'ja' ? 1 : 0;

 const leadMatch = str.match(/^\s*/);
 const trailMatch = str.match(/\s*$/);
 const lead = leadMatch ? leadMatch[0] : '';
 const trail = trailMatch ? trailMatch[0] : '';
 const trimmed = str.trim();
 if (!trimmed) return str;

 // 1. Modular EN UI extension exact phrases (keeps i18n_phrases.js frozen per ADR-0008)
 const extraExact = EXTRA_EXACT_PHRASES[trimmed];
 if (extraExact !== undefined) {
  if (Array.isArray(extraExact)) {
   const picked = extraExact[langIdx] || extraExact[0];
   if (picked) return lead + picked + trail;
  } else if (lang === 'en') {
   return lead + extraExact + trail;
  }
 }

 // 2. Frozen legacy exact phrase table
 const exact = EXACT_PHRASES[trimmed];
 if (exact) return lead + exact[langIdx] + trail;

 // 3. Parameterized regex templates (modular extension rules first, then frozen legacy rules)
 for (let g = 0; g < ALL_PATTERN_RULE_GROUPS.length; g++) {
  const rules = ALL_PATTERN_RULE_GROUPS[g];
  for (let i = 0; i < rules.length; i++) {
   const [re, enFn, jaFn] = rules[i];
   const m = trimmed.match(re);
   if (m) {
    const translatedArgs = m.map((grp, idx) => (idx === 0 || !grp ? grp : translateUiString(grp, lang)));
    const fn = langIdx === 1 && jaFn ? jaFn : enFn;
    return lead + fn(...translatedArgs) + trail;
   }
  }
 }

 // 5. Composite separator splitting (e.g. '未开始 · 0%', 'A / B')
 // For ' / ', require ALL CJK segments to translate cleanly so we never output half-translated Chinglish.
 for (const sep of [' · ', ' / ']) {
  if (trimmed.includes(sep)) {
   const parts = trimmed.split(sep);
   let changed = false;
   const mapped = parts.map((p) => {
    const tp = translateUiString(p, lang);
    if (tp !== p) changed = true;
    return tp;
   });
   if (sep === ' / ') {
    const allClean =
     lang === 'en'
      ? mapped.every((tp, idx) => !CJK_RE.test(parts[idx]) || !CJK_RE.test(tp))
      : mapped.every((tp, idx) => !CJK_RE.test(parts[idx]) || tp !== parts[idx]);
    if (changed && allClean) return lead + mapped.join(sep) + trail;
   } else if (changed) {
    return lead + mapped.join(sep) + trail;
   }
  }
 }

 return str;
}

function _isProtectedNode(el, selector) {
 if (!el || el.nodeType !== 1) return false;
 try {
  return Boolean(el.closest(selector));
 } catch {
  return false;
 }
}

const I18N_ATTRS = ['placeholder', 'title', 'aria-label', 'data-tip', 'data-kw-tip'];
let _everTranslatedNonZh = false;

export function translateUiSubtree(root = typeof document !== 'undefined' ? document.body : null, lang = getUiLang()) {
 if (!root || typeof document === 'undefined') return;
 if (lang === 'zh-CN' && !_everTranslatedNonZh) return;
 if (lang !== 'zh-CN') _everTranslatedNonZh = true;
 const targetEl = root === document ? document.body : root;
 if (!targetEl) return;
 if (targetEl !== document.body && _isProtectedNode(targetEl, NO_I18N_ATTR_SELECTOR)) return;

 // 1. Translate/restore attributes (placeholder / title / aria-label / data-tip; includes <textarea> attrs!)
 const processElementAttrs = (el) => {
  if (!el || el.nodeType !== 1 || _isProtectedNode(el, NO_I18N_ATTR_SELECTOR)) return;
  let origMap = _origAttrMap.get(el);
  let lastMap = _lastAttrMap.get(el);
  for (let i = 0; i < I18N_ATTRS.length; i++) {
   const attr = I18N_ATTRS[i];
   if (!el.hasAttribute(attr)) continue;
   const cur = el.getAttribute(attr) || '';
   const lastApplied = lastMap ? lastMap[attr] : undefined;
   if (lastApplied !== undefined && cur !== lastApplied) {
    // 业务代码写入了新属性值，刷新原始文本缓存
    if (origMap) origMap[attr] = cur;
   }
   let orig = origMap ? origMap[attr] : undefined;
   if (orig === undefined) {
    if (!CJK_RE.test(cur)) continue;
    orig = cur;
    if (!origMap) {
     origMap = {};
     _origAttrMap.set(el, origMap);
    }
    origMap[attr] = orig;
   }
   const nextVal = lang === 'zh-CN' ? orig : translateUiString(orig, lang);
   if (nextVal !== cur) {
    el.setAttribute(attr, nextVal);
   }
   if (!lastMap) {
    lastMap = {};
    _lastAttrMap.set(el, lastMap);
   }
   lastMap[attr] = nextVal;
  }
 };

 if (targetEl.nodeType === 1) processElementAttrs(targetEl);
 const elems = targetEl.querySelectorAll ? targetEl.querySelectorAll('[placeholder],[title],[aria-label],[data-tip],[data-kw-tip]') : [];
 for (let i = 0; i < elems.length; i++) processElementAttrs(elems[i]);

 // 2. 翻译/还原文本节点（跳过正文、代码、公式、题干、用户会话/笔记标题）
 const walker = document.createTreeWalker(targetEl, NodeFilter.SHOW_TEXT);
 let node;
 while ((node = walker.nextNode())) {
  const parent = node.parentElement;
  if (!parent || _isProtectedNode(parent, NO_I18N_TEXT_SELECTOR)) continue;
  const cur = node.nodeValue || '';
  if (!cur.trim()) continue;
  const lastApplied = _lastTextMap.get(node);
  if (lastApplied !== undefined && cur !== lastApplied) {
   // 应用层更新了该文本节点
   if (CJK_RE.test(cur)) {
    _origTextMap.set(node, cur);
   } else {
    _origTextMap.delete(node);
    _lastTextMap.delete(node);
    continue;
   }
  }
  let orig = _origTextMap.get(node);
  if (orig === undefined) {
   if (!CJK_RE.test(cur)) continue;
   orig = cur;
   _origTextMap.set(node, orig);
  }
  const nextVal = lang === 'zh-CN' ? orig : translateUiString(orig, lang);
  if (nextVal !== cur) {
   node.nodeValue = nextVal;
  }
  _lastTextMap.set(node, nextVal);
 }
}

export function startI18nObserver() {
 if (_i18nObserver || typeof MutationObserver === 'undefined' || typeof document === 'undefined' || !document.body) return;
 _i18nObserver = new MutationObserver((mutations) => {
  const lang = getUiLang();
  if (lang === 'zh-CN') return;
  for (let i = 0; i < mutations.length; i++) {
   const m = mutations[i];
   if (m.target?.nodeType === 1 && _isProtectedNode(m.target, NO_I18N_ATTR_SELECTOR)) continue;
   if (m.type === 'childList') {
    for (let j = 0; j < m.addedNodes.length; j++) {
     const nd = m.addedNodes[j];
     if (nd.nodeType === 1) {
      if (!_isProtectedNode(nd, NO_I18N_ATTR_SELECTOR)) _i18nPendingRoots.add(nd);
     } else if (nd.nodeType === 3 && nd.parentElement && !_isProtectedNode(nd.parentElement, NO_I18N_TEXT_SELECTOR)) {
      _i18nPendingRoots.add(nd.parentElement);
     }
    }
   } else if (m.type === 'characterData' && m.target?.parentElement) {
    if (!_isProtectedNode(m.target.parentElement, NO_I18N_TEXT_SELECTOR)) {
     _i18nPendingRoots.add(m.target.parentElement);
    }
   } else if (m.type === 'attributes' && m.target?.nodeType === 1) {
    _i18nPendingRoots.add(m.target);
   }
  }
  if (_i18nPendingRoots.size && !_i18nFlushScheduled) {
   _i18nFlushScheduled = true;
   Promise.resolve().then(() => {
    _i18nFlushScheduled = false;
    const curLang = getUiLang();
    const roots = Array.from(_i18nPendingRoots);
    _i18nPendingRoots.clear();
    if (curLang === 'zh-CN') return;
    for (let i = 0; i < roots.length; i++) {
     const r = roots[i];
     if (r && r.isConnected) translateUiSubtree(r, curLang);
    }
   });
  }
 });
 _i18nObserver.observe(document.body, {
  childList: true,
  subtree: true,
  characterData: true,
  attributes: true,
  attributeFilter: I18N_ATTRS,
 });
}

export function formatErrorCode(errorCode, params = {}, lang = getUiLang(), fallback = '') {
  return _formatErrorCode(errorCode, params, lang, fallback);
}

export function formatApiError(errOrPayload, lang = getUiLang()) {
  return _formatApiError(errOrPayload, lang);
}

export function resolveErrorMessage(errOrPayload, lang = getUiLang()) {
  return _formatApiError(errOrPayload, lang);
}

export { ERROR_MESSAGES };

export function applyStaticI18n(root = document) {
  if (!root || !root.querySelectorAll) return;
  const lang = getUiLang();
  if (root === document && document.documentElement) {
    document.documentElement.lang = lang;
    document.documentElement.dataset.lang = lang;
    document.title = t('app.title');
  }
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    const k = el.getAttribute('data-i18n');
    if (k) el.textContent = t(k, el.textContent);
  });
  root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
    const k = el.getAttribute('data-i18n-placeholder');
    if (k) el.setAttribute('placeholder', t(k, el.getAttribute('placeholder') || ''));
  });
  root.querySelectorAll('[data-i18n-title]').forEach((el) => {
    const k = el.getAttribute('data-i18n-title');
    if (!k) return;
    const translated = t(k, el.getAttribute('data-kw-tip') || el.getAttribute('title') || '');
    if (el.hasAttribute('data-tip') || el.hasAttribute('data-kw-tip')) {
      el.setAttribute('data-kw-tip', translated);
      el.removeAttribute('title');
    } else {
      el.setAttribute('title', translated);
    }
  });
  startI18nObserver();
  translateUiSubtree(root === document ? document.body : root, lang);
}
