/* 知络 KnowWeave · 统一光学等面积高清矢量几何图标库 (20x20 视口 · 1.65px 均衡线宽)
 * 彻底替代因系统字体回退导致大小参差、笔画粗细不一、边缘发糊的 Unicode 字符符号。
 */

const S = (inner, cls = 'kw-ico') =>
 `<svg class="${cls}" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;

export const ICONS = {
 brand: `<svg class="kw-brand-ico" viewBox="0 0 28 28" fill="none" aria-hidden="true">
  <rect x="1.5" y="1.5" width="25" height="25" rx="7" fill="#121626" stroke="#2D3552" stroke-width="1.4"/>
  <g transform="translate(14,14)" stroke="#F4F6FB" stroke-linecap="round" stroke-linejoin="round">
   <ellipse rx="8.4" ry="3.7" stroke-width="1.9"/>
   <ellipse rx="8.4" ry="3.7" transform="rotate(60)" stroke-width="1.9" stroke-opacity="0.9"/>
   <ellipse rx="8.4" ry="3.7" transform="rotate(120)" stroke-width="1.9" stroke-opacity="0.9"/>
   <circle r="2.6" fill="#5B6CF2" stroke="none"/>
   <circle r="1.25" fill="#F8FAFF" stroke="none"/>
  </g>
 </svg>`,

 // 知络专属原子轨道导师徽标（3 条交叉轨道 + 核心点，16–20px 光学清晰）
 tutorMark: S('<ellipse cx="10" cy="10" rx="7.2" ry="3.0"/><ellipse cx="10" cy="10" rx="7.2" ry="3.0" transform="rotate(60 10 10)"/><ellipse cx="10" cy="10" rx="7.2" ry="3.0" transform="rotate(120 10 10)"/><circle cx="10" cy="10" r="1.75" fill="currentColor" stroke="none"/>'),

 // 主导航等视觉权重 20x20 几何图标（1.5px 均衡线宽 · 严格对齐 (10,10) 光学中心）
 navHome: S('<rect x="3.2" y="4.2" width="13.6" height="12.6" rx="2.2"/><line x1="3.2" y1="8.2" x2="16.8" y2="8.2"/><line x1="7" y1="2.8" x2="7" y2="5.6"/><line x1="13" y1="2.8" x2="13" y2="5.6"/><circle cx="10" cy="12.4" r="1.4" fill="currentColor" stroke="none"/>'),
 navNotes: S('<rect x="3.6" y="2.8" width="12.8" height="14.4" rx="2.2"/><line x1="7" y1="7" x2="13" y2="7"/><line x1="7" y1="10" x2="13" y2="10"/><line x1="7" y1="13" x2="10.8" y2="13"/>'),
 navGraph: S('<circle cx="10" cy="5" r="2.1"/><circle cx="4.4" cy="14.8" r="2.1"/><circle cx="15.6" cy="14.8" r="2.1"/><path d="M8.8 6.8L5.6 13M11.2 6.8L14.4 13M6.6 14.8h6.8"/>'),
 navLearn: S('<rect x="5.4" y="3.4" width="10.8" height="11" rx="2"/><path d="M3.8 6.6v8a2 2 0 0 0 2 2h7.6"/><path d="M8.5 9l1.7 1.7 3.1-3.2"/>'),
 navMedia: S('<rect x="2.8" y="4.2" width="14.4" height="11.6" rx="2.4"/><polygon points="8.4,7.4 13.4,10 8.4,12.6" fill="currentColor" fill-opacity="0.22"/>'),
 navStudio: S('<polygon points="10,3 16,6.5 16,13.5 10,17 4,13.5 4,6.5"/><circle cx="10" cy="10" r="2.6"/>'),

 // 全局外观、风格切换、更多菜单与编辑器工具统一矢量图标（彻底告别怪异 Unicode 符号与彩色 Emoji）
 sparkles: S('<path d="M9.5 2.5L11.2 7L15.7 8.7L11.2 10.4L9.5 14.9L7.8 10.4L3.3 8.7L7.8 7Z"/><path d="M15.2 13.2v3.2M13.6 14.8h3.2"/>'),
 sun: S('<circle cx="10" cy="10" r="3.6"/><path d="M10 2.3v2M10 15.7v2M2.3 10h2M15.7 10h2M4.5 4.5l1.4 1.4M14.1 14.1l1.4 1.4M15.5 4.5l-1.4 1.4M5.9 14.1l-1.4 1.4"/>'),
 moon: S('<path d="M14.8 12.6A6.2 6.2 0 0 1 7.4 5.2a6.3 6.3 0 1 0 7.4 7.4Z"/>'),
 themeInvert: S('<circle cx="10" cy="10" r="6.8"/><path d="M10 3.2a6.8 6.8 0 0 1 0 13.6Z" fill="currentColor" fill-opacity="0.82" stroke="none"/>'),
 sidebarToggle: S('<rect x="2.6" y="3.6" width="14.8" height="12.8" rx="2.3"/><line x1="7.6" y1="3.6" x2="7.6" y2="16.4"/><line x1="4.6" y1="6.9" x2="5.8" y2="6.9"/><line x1="4.6" y1="9.6" x2="5.8" y2="9.6"/>'),
 listTree: S('<circle cx="4.6" cy="5.4" r="1.3" fill="currentColor" stroke="none"/><line x1="8" y1="5.4" x2="16.4" y2="5.4"/><path d="M4.6 7.8v5.8a1.4 1.4 0 0 0 1.4 1.4h1.6"/><line x1="4.6" y1="10.4" x2="7.6" y2="10.4"/><line x1="9.8" y1="10.4" x2="16.4" y2="10.4"/><line x1="9.8" y1="15" x2="14.6" y2="15"/>'),
 forceLayout: S('<circle cx="9.6" cy="10" r="2.15" fill="currentColor" fill-opacity="0.18"/><circle cx="4.4" cy="5.2" r="1.45"/><circle cx="15.6" cy="5.6" r="1.45"/><circle cx="14.6" cy="15" r="1.45"/><circle cx="4.8" cy="14.8" r="1.3"/><path d="M5.6 6.3l2.4 2.2M14.3 6.6l-2.9 2.1M11.2 11.6l2.3 2.3M8 11.5l-2.1 2.2"/>'),
 treeLayout: S('<circle cx="10" cy="4.5" r="1.75"/><circle cx="5" cy="14.6" r="1.65"/><circle cx="10" cy="15.2" r="1.65"/><circle cx="15" cy="14.6" r="1.65"/><path d="M10 6.3v7.2M10 8.6c-3.2 0-5 1.4-5 4.3M10 8.6c3.2 0 5 1.4 5 4.3"/>'),
 search: S('<circle cx="8.8" cy="8.8" r="5.2"/><path d="M12.7 12.7L16.6 16.6"/>'),
 more: S('<circle cx="5" cy="10" r="1.25" fill="currentColor" stroke="none"/><circle cx="10" cy="10" r="1.25" fill="currentColor" stroke="none"/><circle cx="15" cy="10" r="1.25" fill="currentColor" stroke="none"/>'),
 edit: S('<path d="M13.6 3.6l2.8 2.8L7.2 15.6H4.4v-2.8L13.6 3.6Z"/>'),
 folder: S('<path d="M2.8 5.6a1.6 1.6 0 0 1 1.6-1.6h3.6l1.7 1.8h5.9a1.6 1.6 0 0 1 1.6 1.6v7.2a1.6 1.6 0 0 1-1.6 1.6H4.4a1.6 1.6 0 0 1-1.6-1.6V5.6Z"/>'),
 copy: S('<rect x="6.8" y="6.8" width="9.6" height="9.6" rx="1.8"/><path d="M4.6 13.2H4a1.6 1.6 0 0 1-1.6-1.6V4.4A1.6 1.6 0 0 1 4 2.8h7.2a1.6 1.6 0 0 1 1.6 1.6v.6"/>'),
 trash: S('<path d="M4.2 5.8h11.6"/><path d="M7.6 5.8V4.2a1.2 1.2 0 0 1 1.2-1.2h2.4a1.2 1.2 0 0 1 1.2 1.2v1.6"/><path d="M5.8 5.8l.7 10a1.5 1.5 0 0 0 1.5 1.4h4a1.5 1.5 0 0 0 1.5-1.4l.7-10"/>'),
 link: S('<path d="M8.4 11.6l3.2-3.2"/><path d="M7.2 14.2l-1.4 1.4a2.8 2.8 0 0 1-4-4l2.2-2.2a2.8 2.8 0 0 1 4 0"/><path d="M12.8 5.8l1.4-1.4a2.8 2.8 0 0 1 4 4L16 10.6a2.8 2.8 0 0 1-4 0"/>'),

 // 3 套细线纸墨皮肤专属几何线框图标（零 Emoji、零怪异数学字符）
 skinPure: S('<rect x="3.4" y="3.8" width="13.2" height="12.4" rx="2"/><line x1="3.4" y1="7.6" x2="16.6" y2="7.6"/><line x1="7.2" y1="7.6" x2="7.2" y2="16.2"/>'),
 skinAtelier: S('<path d="M10 5.2c-1.8-1.1-4.3-1.3-6.4-.7v10c2.1-.6 4.6-.4 6.4.7 1.8-1.1 4.3-1.3 6.4-.7v-10c-2.1-.6-4.6-.4-6.4.7Z"/><line x1="10" y1="5.2" x2="10" y2="15.2"/>'),
 skinClassic: S('<circle cx="10" cy="10" r="6.4"/><circle cx="10" cy="10" r="2.4"/>'),

 // 五种知识掌握状态等光学面积几何图形（圆/方/菱/三角/同心双圆，视觉面积与中心严格一致）
 shapeNew: S('<polygon points="10,3.2 16.8,15.8 3.2,15.8"/>'),
 shapeLearning: S('<rect x="4.3" y="4.3" width="11.4" height="11.4" rx="2"/>'),
 shapeReview: S('<polygon points="10,2.5 17.5,10 10,17.5 2.5,10"/>'),
 shapeMastered: S('<circle cx="10" cy="10" r="6.3"/>'),
 shapeIdea: S('<circle cx="10" cy="10" r="6.6"/><circle cx="10" cy="10" r="2.5" fill="currentColor" stroke="none"/>'),

 // 聊天框上方工具栏与五种学习模式
 model: S('<path d="M10 2.5l2 4.8 4.8 2-4.8 2-2 4.8-2-4.8-4.8-2 4.8-2 2-4.8Z"/><circle cx="15.8" cy="4.3" r="1.05" fill="currentColor" stroke="none"/>'),
 modelAuto: S('<circle cx="10" cy="10" r="6.8" stroke-dasharray="2.4 2.4"/><path d="M10 5.4l1.2 3.1 3.1 1.2-3.1 1.2-1.2 3.1-1.2-3.1-3.1-1.2 3.1-1.2L10 5.4Z"/>'),
 modelLocal: S('<rect x="3.5" y="4.5" width="13" height="9" rx="1.8"/><line x1="6.5" y1="16.2" x2="13.5" y2="16.2"/><line x1="10" y1="13.5" x2="10" y2="16.2"/>'),
 modeChat: S('<path d="M4.2 4.2h11.6a1.8 1.8 0 0 1 1.8 1.8v6.2a1.8 1.8 0 0 1-1.8 1.8H8.2L4.2 16.8V14a1.8 1.8 0 0 1-1.8-1.8V6a1.8 1.8 0 0 1 1.8-1.8Z"/>'),
 modeTutor: S('<circle cx="10" cy="10" r="7"/><polygon points="12.9,7.1 11.1,11.1 7.1,12.9 8.9,8.9" fill="currentColor" fill-opacity="0.22"/>'),
 modeFeynman: S('<path d="M4 7.2h11.2l-2.6-2.6"/><path d="M16 12.8H4.8l2.6 2.6"/>'),
 modeQuiz: S('<rect x="3.6" y="3.2" width="12.8" height="13.6" rx="2.2"/><line x1="6.8" y1="7.4" x2="13.2" y2="7.4"/><line x1="6.8" y1="10.4" x2="11.4" y2="10.4"/><circle cx="12.8" cy="13.4" r="1.15" fill="currentColor" stroke="none"/>'),
 modeReading: S('<path d="M10 5.3c-1.8-1.2-4.3-1.4-6.4-.8v10.2c2.1-.6 4.6-.4 6.4.8 1.8-1.2 4.3-1.4 6.4-.8V4.5c-2.1-.6-4.6-.4-6.4.8Z"/><line x1="10" y1="5.3" x2="10" y2="15.5"/>'),

 // 知识库、教学调节、严格度、图解强度、操作类图标
 kb: S('<ellipse cx="10" cy="5.2" rx="6" ry="2.3"/><path d="M4 5.2V10c0 1.27 2.69 2.3 6 2.3s6-1.03 6-2.3V5.2"/><path d="M4 10v4.8c0 1.27 2.69 2.3 6 2.3s6-1.03 6-2.3V10"/>'),
 tune: S('<line x1="3.4" y1="6.2" x2="16.6" y2="6.2"/><circle cx="7.4" cy="6.2" r="2" fill="var(--bg-elev)"/><line x1="3.4" y1="13.8" x2="16.6" y2="13.8"/><circle cx="12.8" cy="13.8" r="2" fill="var(--bg-elev)"/>'),
 skill: S('<polygon points="11,2.6 4.6,10.8 10,10.8 9,17.4 15.4,9.2 10,9.2"/>'),
 stepboard: S('<rect x="2.6" y="3.4" width="14.8" height="10.4" rx="2"/><path d="M6.4 16.8l2-3M13.6 16.8l-2-3"/><path d="M5.6 9.8h2.6l1.5-2.6 1.8 3.2 1.4-1.6h1.6"/>'),
 persona: S('<circle cx="10" cy="7.2" r="3.1"/><path d="M4.3 16.4c1.2-2.7 3.3-4 5.7-4s4.5 1.3 5.7 4"/>'),
 memory: S('<circle cx="10" cy="10" r="6.8"/><path d="M10 6.2V10l2.6 1.8"/>'),
 strict: S('<path d="M10 2.8l6 2.4v4.6c0 3.8-2.5 6.4-6 7.6-3.5-1.2-6-3.8-6-7.6V5.2l6-2.4Z"/>'),
 visChart: S('<path d="M3.4 15.6h13.2"/><path d="M4.2 13.2c2.2-5.4 4.2-5.4 5.8-1.4s3.4 2.4 5.8-5.2"/>'),
 split: S('<rect x="2.5" y="3.6" width="15" height="12.8" rx="2.3"/><line x1="10" y1="3.6" x2="10" y2="16.4"/><line x1="4.9" y1="7.4" x2="7.7" y2="7.4"/><line x1="4.9" y1="10.2" x2="6.9" y2="10.2"/><line x1="12.3" y1="7.4" x2="15.1" y2="7.4"/><line x1="12.3" y1="10.2" x2="14.3" y2="10.2"/>'),
 drawer: S('<rect x="2.6" y="3.6" width="14.8" height="12.8" rx="2.3"/><line x1="12.2" y1="3.6" x2="12.2" y2="16.4"/><line x1="14.2" y1="7.2" x2="15.4" y2="7.2"/><line x1="14.2" y1="9.8" x2="15.4" y2="9.8"/>'),
 archive: S('<rect x="3" y="4" width="14" height="3.6" rx="1.2"/><path d="M4.4 7.6v7.4a1.6 1.6 0 0 0 1.6 1.6h8a1.6 1.6 0 0 0 1.6-1.6V7.6"/><line x1="8" y1="11.4" x2="12" y2="11.4"/>'),
 branch: S('<circle cx="5.6" cy="4.8" r="1.8"/><circle cx="5.6" cy="15.2" r="1.8"/><circle cx="14.4" cy="12.2" r="1.9" fill="currentColor" fill-opacity="0.18"/><path d="M5.6 6.6v6.8"/><path d="M5.6 7.4c0 2.8 8.8 0.2 8.8 2.9"/>'),
 subSession: S('<circle cx="5.2" cy="4.6" r="1.35" fill="currentColor" stroke="none"/><path d="M5.2 6v4.6a2.4 2.4 0 0 0 2.4 2.4h6.8"/><path d="M12.1 10.6L14.6 13l-2.5 2.4"/>'),
 think: S('<circle cx="10" cy="9.2" r="5.6"/><path d="M8 16.6h4"/><circle cx="10" cy="9.2" r="1.4" fill="currentColor" stroke="none"/>'),
 send: S('<path d="M10 15.6V4.4"/><path d="M5.6 8.8L10 4.4l4.4 4.4"/>'),
 down: S('<path d="M10 4.2v11"/><path d="M5.8 11l4.2 4.4 4.2-4.4"/>'),
 check: S('<path d="M4.2 10.4l3.8 3.8 7.8-8.2"/>'),
 alert: S('<circle cx="10" cy="10" r="7"/><line x1="10" y1="6.5" x2="10" y2="10.5"/><circle cx="10" cy="13.5" r="0.9" fill="currentColor" stroke="none"/>'),
 plus: S('<path d="M10 4.2v11.6M4.2 10h11.6"/>'),
 refresh: S('<path d="M15.8 9.2A6 6 0 1 0 14.4 14"/><path d="M16 5.2v4.2h-4.2"/>'),
 pin: S('<path d="M6.8 3.4h6.4l-.9 4.1 2.2 2v1.5H5.5V9.5l2.2-2-.9-4.1Z"/><line x1="10" y1="11" x2="10" y2="16.8"/>'),
 pinFilled: S('<path d="M6.8 3.4h6.4l-.9 4.1 2.2 2v1.5H5.5V9.5l2.2-2-.9-4.1Z" fill="currentColor" fill-opacity="0.3"/><line x1="10" y1="11" x2="10" y2="16.8"/>'),
 close: S('<path d="M5.6 5.6l8.8 8.8M14.4 5.6l-8.8 8.8"/>'),
 file: S('<path d="M5.8 2.8h5.6l3.4 3.4v10a1.6 1.6 0 0 1-1.6 1.6H5.8a1.6 1.6 0 0 1-1.6-1.6V4.4a1.6 1.6 0 0 1 1.6-1.6Z"/><path d="M11.2 2.9v3.5h3.5"/><path d="M7.6 10.6l-1.4 1.4 1.4 1.4M12.4 10.6l1.4 1.4-1.4 1.4"/>'),
 code: S('<path d="M5.6 6.8L2.4 10l3.2 3.2M14.4 6.8L17.6 10l-3.2 3.2M11 5.2L9 14.8"/>'),
 keyboard: S('<rect x="2.6" y="4.8" width="14.8" height="10.4" rx="2.1"/><line x1="5.6" y1="8.2" x2="6.6" y2="8.2"/><line x1="9.2" y1="8.2" x2="10.8" y2="8.2"/><line x1="13.4" y1="8.2" x2="14.4" y2="8.2"/><line x1="6.4" y1="12" x2="13.6" y2="12"/>'),
 info: S('<circle cx="10" cy="10" r="7"/><line x1="10" y1="9.2" x2="10" y2="13.8"/><circle cx="10" cy="6.6" r="0.9" fill="currentColor" stroke="none"/>'),
 // 聊天输入「+」菜单统一线框矢量图标（20x20 视口 · 1.65px 均衡线宽，彻底替代风格不统一的 Emoji）
 camera: S('<path d="M3.2 7.2a1.8 1.8 0 0 1 1.8-1.8h1.8l1.2-1.8h4l1.2 1.8H15a1.8 1.8 0 0 1 1.8 1.8v7.6a1.8 1.8 0 0 1-1.8 1.8H5a1.8 1.8 0 0 1-1.8-1.8V7.2Z"/><circle cx="10" cy="11" r="2.7"/>'),
 mic: S('<rect x="7.2" y="3" width="5.6" height="8.4" rx="2.8"/><path d="M4.8 9.8a5.2 5.2 0 0 0 10.4 0"/><line x1="10" y1="15" x2="10" y2="17.2"/><line x1="7.4" y1="17.2" x2="12.6" y2="17.2"/>'),
 attachment: S('<path d="M14.8 8.6l-5.6 5.6a3 3 0 1 1-4.24-4.24l6.2-6.2a2 2 0 0 1 2.83 2.83l-6.1 6.1a1 1 0 1 1-1.41-1.41l5.1-5.1"/>'),
 oralRecall: S('<path d="M3.6 9.6a5.4 5.4 0 0 1 9.6-3.4l1.6-1.4v4.2h-4.2l1.5-1.3"/><path d="M16.4 10.4a5.4 5.4 0 0 1-9.6 3.4l-1.6 1.4V11h4.2l-1.5 1.3"/>'),
 expandWin: S('<path d="M12.2 3.8h4v4M16 4l-4.5 4.5M7.8 16.2h-4v-4M4 16l4.5-4.5"/>'),
 collapseWin: S('<path d="M16 7.8h-3.8V4M12.4 7.6L16.4 3.6M4 12.2h3.8V16M7.6 12.4L3.6 16.4"/>'),
 chevRight: S('<path d="M7.6 5.4L12.2 10l-4.6 4.6"/>'),
 chevDown: S('<path d="M5.5 7.8L10 12.3l4.5-4.5"/>'),
 chevUp: S('<path d="M5.5 12.2L10 7.7l4.5 4.5"/>'),
 filePlus: S('<path d="M5.6 2.8h5.6l3.4 3.4v10a1.6 1.6 0 0 1-1.6 1.6H5.6a1.6 1.6 0 0 1-1.6-1.6V4.4a1.6 1.6 0 0 1 1.6-1.6Z"/><path d="M11 2.9v3.5h3.5"/><path d="M9.3 9.5v4.6M7 11.8h4.6"/>'),
 upload: S('<path d="M10 13.4V4.4"/><path d="M6.4 8L10 4.4 13.6 8"/><path d="M3.6 13.2v1.6a1.8 1.8 0 0 0 1.8 1.8h9.2a1.8 1.8 0 0 0 1.8-1.8v-1.6"/>'),
 unarchive: S('<rect x="3" y="4" width="14" height="3.6" rx="1.2"/><path d="M4.4 7.6v7.4a1.6 1.6 0 0 0 1.6 1.6h8a1.6 1.6 0 0 0 1.6-1.6V7.6"/><path d="M10 14.2V9.8M7.9 11.8L10 9.7l2.1 2.1"/>'),
 image: S('<rect x="3" y="4" width="14" height="12" rx="2"/><circle cx="7.4" cy="8.2" r="1.3"/><path d="M3.5 14l4.1-3.8 2.8 2.6 2.2-2 3.9 3.2"/>'),
 incognito: S('<path d="M2.8 10.6h14.4"/><path d="M5.2 10.6L6.9 5.2a1.2 1.2 0 0 1 1.15-.85h3.9a1.2 1.2 0 0 1 1.15.85l1.7 5.4"/><circle cx="7.2" cy="14.2" r="2.1"/><circle cx="12.8" cy="14.2" r="2.1"/><path d="M9.3 14.2h1.4"/>'),
 menu: S('<line x1="3.5" y1="5.8" x2="16.5" y2="5.8"/><line x1="3.5" y1="10" x2="13.2" y2="10"/><line x1="3.5" y1="14.2" x2="16.5" y2="14.2"/>'),
 arrowLeft: S('<path d="M15.4 10H4.6"/><path d="M9.2 5.4L4.6 10l4.6 4.6"/>'),
 arrowUp: S('<path d="M10 15.6V4.4"/><path d="M5.6 8.8L10 4.4l4.4 4.4"/>'),
 moreVert: S('<circle cx="10" cy="4.8" r="1.25" fill="currentColor" stroke="none"/><circle cx="10" cy="10" r="1.25" fill="currentColor" stroke="none"/><circle cx="10" cy="15.2" r="1.25" fill="currentColor" stroke="none"/>'),
 filter: S('<path d="M3.4 4.6h13.2l-4.8 5.6v4.6l-3.6 1.4v-6L3.4 4.6Z"/>'),
 loading: `<svg class="kw-ico kw-spinner-ring" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" aria-hidden="true"><circle cx="10" cy="10" r="6.8" stroke-opacity="0.22"/><path d="M10 3.2a6.8 6.8 0 0 1 6.8 6.8"/></svg>`,

 // 插件中心六枚光学居中高清几何矢量图标（严格对齐 (10,10) 中心，消除字体字符错位）
 pluginLogicDag: S('<circle cx="5.2" cy="5.2" r="2.1"/><circle cx="14.8" cy="6.2" r="2.1"/><circle cx="10" cy="15" r="2.3" fill="currentColor" fill-opacity="0.2"/><path d="M7.3 5.6l5.4.5M6.3 7.1l2.7 5.8M13.8 8.1l-2.8 4.8"/>'),
 pluginVault: S('<rect x="3.5" y="3.5" width="5.2" height="5.2" rx="1.3"/><rect x="11.3" y="3.5" width="5.2" height="5.2" rx="1.3"/><rect x="3.5" y="11.3" width="5.2" height="5.2" rx="1.3"/><rect x="11.3" y="11.3" width="5.2" height="5.2" rx="1.3"/>'),
 pluginEuler: S('<path d="M13.2 3.5c-1.7 0-2.4 1.1-2.7 3.2l-.9 6.6c-.3 2.1-1 3.2-2.7 3.2"/><path d="M6.8 10h6.4"/><circle cx="14.6" cy="6.2" r="1" fill="currentColor" stroke="none"/>'),
 pluginPrism: S('<polygon points="10,3.6 16.4,15.6 3.6,15.6"/><line x1="2.4" y1="10.4" x2="7" y2="9.4"/><line x1="13" y1="9.2" x2="17.6" y2="7.8"/><line x1="13.6" y1="11.6" x2="17.6" y2="12.4"/>'),
 pluginFlash: S('<rect x="5.4" y="3.3" width="10.8" height="11.2" rx="2"/><path d="M3.8 6.5v8.2a2 2 0 0 0 2 2h7.6"/><path d="M8.5 9l1.7 1.7 3.1-3.2"/>'),
 pluginMirror: S('<line x1="10" y1="3.2" x2="10" y2="16.8" stroke-dasharray="2 2.2"/><polygon points="7.4,6.4 3.4,10 7.4,13.6"/><polygon points="12.6,6.4 16.6,10 12.6,13.6" fill="currentColor" fill-opacity="0.22"/>'),
 pluginAxiom: S('<path d="M10 2.9l5.8 2.3v4.5c0 3.7-2.4 6.2-5.8 7.4-3.4-1.2-5.8-3.7-5.8-7.4V5.2L10 2.9Z"/><path d="M7.6 10l1.7 1.7 3.3-3.4"/>'),
 pluginDefault: S('<path d="M10 3.2l6 3.4v6.8l-6 3.4-6-3.4V6.6l6-3.4Z"/><path d="M4 6.6l6 3.4 6-3.4M10 10v6.8"/>'),
};
