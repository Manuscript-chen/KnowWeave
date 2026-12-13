/* 知络 KnowWeave · 右下角圆形选择器功能注册表
 * 统一采用单一轻盈细线几何线稿 + 圆形转盘选择器交互（不再使用不同图形对应不同功能的映射）。
 */

import { getUiLang, t } from './i18n.js?v=84';

export class SpiroActionRegistry {
 constructor() {
  this._items = new Map();
 }

 register(action) {
  if (!action || !action.id) throw new Error('Action requires an id');
  this._items.set(action.id, { mode: 'route', ...action });
  return this;
 }

 unregister(id) {
  this._items.delete(id);
  return this;
 }

 get(id) {
  return this._items.get(id) || null;
 }

 list() {
  return Array.from(this._items.values());
 }
}

export function createDefaultSpiroRegistry() {
 const reg = new SpiroActionRegistry();

 reg.register({
  id: 'nav_daily',
  label: t('nav.today'),
  shortLabel: t('nav.today'),
  sublabel: t('spiro.sub_daily'),
  icon: 'navHome',
  mode: 'route',
  targetAppView: 'chat_daily',
 });

 reg.register({
  id: 'nav_dialogue',
  label: t('nav.chat'),
  shortLabel: t('nav.chat'),
  sublabel: t('spiro.sub_chat'),
  icon: 'modeChat',
  mode: 'route',
  targetAppView: 'chat_workspace',
 });

 reg.register({
  id: 'nav_notes',
  label: t('nav.notes'),
  shortLabel: t('nav.notes'),
  sublabel: t('spiro.sub_notes'),
  icon: 'navNotes',
  mode: 'route',
  targetAppView: 'notes',
 });

 reg.register({
  id: 'nav_graph',
  label: t('nav.graph'),
  shortLabel: t('nav.graph'),
  sublabel: t('spiro.sub_graph'),
  icon: 'navGraph',
  mode: 'route',
  targetAppView: 'graph',
 });

 reg.register({
  id: 'nav_learn',
  label: t('nav.learn'),
  shortLabel: getUiLang() === 'en' ? 'Quiz' : t('nav.learn'),
  sublabel: t('spiro.sub_learn'),
  icon: 'navLearn',
  mode: 'route',
  targetAppView: 'learn',
 });

 reg.register({
  id: 'nav_media',
  label: t('nav.media'),
  shortLabel: t('nav.media'),
  sublabel: t('spiro.sub_media'),
  icon: 'navMedia',
  mode: 'route',
  targetAppView: 'media',
 });

 reg.register({
  id: 'nav_studio',
  label: t('nav.studio'),
  shortLabel: t('nav.studio'),
  sublabel: t('spiro.sub_studio'),
  icon: 'navStudio',
  mode: 'route',
  targetAppView: 'studio',
 });

 return reg;
}
