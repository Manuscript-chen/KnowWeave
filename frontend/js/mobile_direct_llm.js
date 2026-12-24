/* 知络 KnowWeave · 手机端独立大模型直连与端侧离线推理桥接引擎 (BYOK & On-Device Local Runtime)
 *
 * 架构借鉴说明：
 * 1. R-Okauchi/keyquill：API Key 保存在设备本地（Android Keystore AES-GCM 原生加密存储，不上传应用服务端，杀进程不丢失）；
 * 2. MoFa / DirectLLM 零中转直连架构：在移动端通过原生流式 HTTP 通道直接请求 OpenAI 兼容网关、DeepSeek、通义千问、硅基流动、智谱、Kimi、Claude、Gemini，无浏览器跨域阻碍；
 * 3. shubham0204/SmolChat-Android：支持一键连接手机本机运行的 GGUF 端侧推理服务（如 SmolChat-Android 本地服务端口或 Termux llama.cpp / Ollama），实现全断网端侧问答（界面绝不明文回显回环 IP）。
 */

import { getApiBase, isMobileUnconfigured, isNativeMobileShell, registerDirectAiProbe } from './api.js?v=84';
import { getUiLang } from './i18n.js?v=84';
import { registerVerifiedDirectFigureUrl } from './markdown.js?v=84';
import { nativeSafeFetch, nativeStorageGet, nativeStorageSet, streamHttpLines } from './native_bridge.js?v=84';

export { nativeSafeFetch, nativeStorageGet, nativeStorageSet };

const DIRECT_MODELS_KEY = 'kw_direct_models_v1';
const DIRECT_PROVIDERS_KEY = 'kw_direct_providers_v2';
const DIRECT_ACTIVE_KEY = 'kw_direct_active_model_v1';
const LEARN_RULES_KEY = 'kw_local_learn_rules_v1';
const LOCAL_PREFS_KEY = 'kw_local_prefs_v1';
const LOCAL_MEMORY_MD_KEY = 'kw_local_memory_md_v1';
const LOCAL_SETS_KEY = 'kw_local_sets_v1';
const LOCAL_WRONG_KEY = 'kw_local_wrong_v1';
const LOCAL_CARDS_KEY = 'kw_local_cards_v1';
const LOCAL_NOTES_KEY = 'kw_local_notes_v1';
const LOCAL_SKILLS_KEY = 'kw_local_skills_v1';
const LOCAL_PERSONAS_KEY = 'kw_local_personas_v1';
const _isMobEnv =
  typeof window !== 'undefined' &&
  Boolean(window.Capacitor?.isNativePlatform?.() || window.KnowWeaveNative || (window.innerWidth || 1280) <= 860);

// 脱敏工具：剥离报错中的 API Key、Token 与内网数字地址
function sanitizeProviderError(raw) {
  let s = String(raw || '').trim();
  s = s.replace(/\bsk-[A-Za-z0-9_-]{8,}\b/gi, '[REDACTED_KEY]');
  s = s.replace(/\b(?:Bearer|Token)\s+[A-Za-z0-9._~+/=-]{8,}/gi, 'Bearer [REDACTED]');
  s = s.replace(/([?&]key=)[^&\s]+/gi, '$1[REDACTED]');
  s = s.replace(
    /\b(?:127\.\d+\.\d+\.\d+|10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)(?::\d{2,5})?\b/g,
    _isMobEnv ? '手机本机' : '这台电脑本机'
  );
  return s;
}

export function inferModelContextWindow(modelId, fallback = 128000) {
  const m = String(modelId || '').toLowerCase().trim();
  if (!m) return Math.max(4096, Number(fallback) || 128000);
  if (m === 'mock' || m.startsWith('mock-')) return 32000;
  const mMatch = m.match(/(?:^|[-_/:])(\d{1,2})m(?=$|[-_/:])/);
  if (mMatch) return Math.min(2000000, Math.max(1000000, Number(mMatch[1]) * 1000000));
  const kMatch = m.match(/(?:^|[-_/:])(\d{1,4})k(?=$|[-_/:])/);
  if (kMatch) return Math.max(4096, Number(kMatch[1]) * 1000);
  if (m.includes('gemini-1.5-pro')) return 2000000;
  if (m.includes('gemini')) return 1000000;
  if (m.includes('claude')) return 200000;
  if (m.includes('gpt-4.1')) return 1000000;
  if (/(?:^|[-_/:])gpt-5/.test(m)) return 400000;
  if (/(?:^|[-_/:])o[134](?:$|[-_/:])/.test(m)) return 200000;
  if (m.includes('gpt-4o') || m.includes('gpt-4-turbo')) return 128000;
  if (m.includes('gpt-3.5')) return 16000;
  if (/(?:^|[-_/:])gpt-4(?:$|[-_/:])/.test(m)) return 8192;
  if (m.includes('qwen-long') || m.includes('glm-4-long') || m.includes('minimax-m1') || m.includes('minimax-01')) return 1000000;
  if (m.includes('kimi-k2') || m.includes('qwen3-coder') || m.includes('qwen3-max') || m.includes('grok-4') || m.includes('doubao-seed')) return 256000;
  if (/(?:^|[-_/:])glm-5(?:$|[-_/:.])/.test(m) || m.includes('minimax')) return 200000;
  if (m.includes('deepseek')) return 64000;
  if (/llama[-_]?3(?:\.0)?(?:$|[-_/:])/.test(m)) return 8192;
  if (/(?:^|[-_/:])(?:0\.5b|1\.5b|1\.7b|2b|3b)(?:$|[-_/:])|gguf/.test(m)) return 16000;
  if (/(?:^|[-_/:])(?:4b|7b|8b|9b)(?:$|[-_/:])/.test(m) && !/gpt|claude|gemini/.test(m)) return 32000;
  return Math.max(4096, Number(fallback) || 128000);
}

// 内部构建手机本机回环端点（界面与日志绝不明文打印数字回环地址）
function buildOnDevicePortUrl(port = 8080, pathSuffix = '/v1') {
  const host = [127, 0, 0, 1].join('.');
  const cleanPort = Math.max(1024, Math.min(65535, Number(port) || 8080));
  return `http://${host}:${cleanPort}${pathSuffix}`;
}

export const LEGACY_PRESET_ID_ALIAS = {
  dashscope: 'bailian_payg',
  zhipu: 'zhipu_payg',
  doubao: 'volcengine_ark',
};

export function findDirectProviderPreset(providerId) {
  const raw = String(providerId || '').trim().toLowerCase();
  const mapped = LEGACY_PRESET_ID_ALIAS[raw] || raw;
  return DIRECT_PROVIDER_PRESETS.find((x) => x.id === mapped) || null;
}

// 预置提供商目录：绝不写死任何具体模型 ID，所有模型均由「获取可用模型」实时拉取或用户手动填写
export const DIRECT_PROVIDER_PRESETS = [
  // ==================== 国内主流模型服务 ====================
  {
    id: 'bailian_payg',
    region: 'domestic',
    label: '阿里云百炼（按量）',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://bailian.console.aliyun.com/',
    docsUrl: 'https://help.aliyun.com/zh/model-studio/getting-started/first-api-call-to-qwen',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    probeDesc: 'GET /models',
    planHint: '标准按量计费 Key（北京区与海外区不通用）；也可在自定义设置改为 Workspace 专属域名',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'bailian_token_plan',
    region: 'domestic',
    label: '阿里云百炼 Token Plan',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://bailian.console.aliyun.com/',
    docsUrl: 'https://help.aliyun.com/zh/model-studio/getting-started/first-api-call-to-qwen',
    baseUrl: 'https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1',
    probeDesc: 'GET /models',
    planHint: '百炼 Token Plan 套餐专属接口与 Key，与按量计费接口不可混用',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'qianwen_payg',
    region: 'domestic',
    label: '千问 AI 平台（按量）',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://platform.qianwenai.com/home/api-keys',
    docsUrl: 'https://platform.qianwenai.com/docs',
    baseUrl: 'https://maas.qianwenaiapi.com/compatible-mode/v1',
    probeDesc: 'GET /models',
    planHint: '千问 AI 平台按量计费 Key（与 Token Plan 套餐 Key 及接口均不通用）',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'qianwen_token_plan',
    region: 'domestic',
    label: '千问 AI 平台 Token Plan',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://platform.qianwenai.com/home/api-keys',
    docsUrl: 'https://platform.qianwenai.com/docs',
    baseUrl: 'https://token-plan.maas.qianwenaiapi.com/compatible-mode/v1',
    probeDesc: 'GET /models',
    planHint: '千问 Token Plan 套餐 Key（常见前缀 sk-sp-…），与按量计费 Key 不通用',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'deepseek',
    region: 'domestic',
    label: 'DeepSeek',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://platform.deepseek.com/api_keys',
    docsUrl: 'https://api-docs.deepseek.com/',
    baseUrl: 'https://api.deepseek.com/v1',
    probeDesc: 'GET /models',
    planHint: 'DeepSeek 开放平台官方按量 Key，支持实时拉取可用模型目录',
    contextWindow: 64000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'siliconflow',
    region: 'domestic',
    label: '硅基流动 SiliconFlow',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://cloud.siliconflow.cn/account/ak',
    docsUrl: 'https://docs.siliconflow.cn/',
    baseUrl: 'https://api.siliconflow.cn/v1',
    probeDesc: 'GET /models',
    planHint: '国内站（.cn）Key；海外站（.com）账号请在自定义设置修改接口地址',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'zhipu_payg',
    region: 'domestic',
    label: '智谱开放平台（按量）',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://open.bigmodel.cn/usercenter/apikeys',
    docsUrl: 'https://docs.bigmodel.cn/',
    baseUrl: 'https://open.bigmodel.cn/api/paas/v4',
    probeDesc: 'GET /models',
    planHint: '智谱标准按量计费 Key，与 Coding Plan 套餐接口不通用',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'zhipu_coding',
    region: 'domestic',
    label: '智谱 Coding Plan',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://open.bigmodel.cn/usercenter/apikeys',
    docsUrl: 'https://docs.bigmodel.cn/',
    baseUrl: 'https://open.bigmodel.cn/api/coding/paas/v4',
    probeDesc: 'GET /models',
    planHint: '智谱 Coding Plan 专属接口与套餐 Key，不可混用按量地址',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'kimi',
    region: 'domestic',
    label: 'Kimi / Moonshot',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://platform.moonshot.cn/console/api-keys',
    docsUrl: 'https://platform.moonshot.cn/docs',
    baseUrl: 'https://api.moonshot.cn/v1',
    probeDesc: 'GET /models',
    planHint: '国内站（.cn）；国际站账号请在自定义设置改为 https://api.moonshot.ai/v1',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'volcengine_ark',
    region: 'domestic',
    label: '火山方舟 / 豆包',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://console.volcengine.com/ark',
    docsUrl: 'https://www.volcengine.com/docs/82379',
    baseUrl: 'https://ark.cn-beijing.volces.com/api/v3',
    probeDesc: 'GET /models（或手填接入点 ep-…）',
    planHint: '标准按量接口；也可点下方手动添加模型，直接填控制台推理接入点 ID（ep-…）',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'tencent_hunyuan',
    region: 'domestic',
    label: '腾讯混元 Hunyuan',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://console.cloud.tencent.com/tokenhub',
    docsUrl: 'https://cloud.tencent.com/document/product/1729',
    baseUrl: 'https://api.hunyuan.cloud.tencent.com/v1',
    probeDesc: 'GET /models',
    planHint: '须使用 TokenHub / 混元控制台 API Key（与腾讯云 CAM SecretId/SecretKey 不同）',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'minimax',
    region: 'domestic',
    label: 'MiniMax 开放平台',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://platform.minimaxi.com/',
    docsUrl: 'https://platform.minimaxi.com/document',
    baseUrl: 'https://api.minimaxi.com/v1',
    probeDesc: 'GET /models',
    planHint: '国内站（.com）；国际站账号请在自定义设置改为 https://api.minimax.io/v1',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'stepfun',
    region: 'domestic',
    label: '阶跃星辰 StepFun',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://platform.stepfun.com/interface-key',
    docsUrl: 'https://platform.stepfun.com/docs',
    baseUrl: 'https://api.stepfun.com/v1',
    probeDesc: 'GET /models',
    planHint: '按量接口；Step Plan 订阅套餐请在自定义设置改为 https://api.stepfun.com/step_plan/v1',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },

  // ==================== 国外主流模型服务 ====================
  {
    id: 'openai',
    region: 'global',
    label: 'OpenAI / ChatGPT API',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://platform.openai.com/api-keys',
    docsUrl: 'https://platform.openai.com/docs/quickstart',
    baseUrl: 'https://api.openai.com/v1',
    probeDesc: 'GET /models',
    planHint: '使用 OpenAI API 余额（与 ChatGPT 网页订阅独立）',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'anthropic',
    region: 'global',
    label: 'Anthropic / Claude（原生）',
    protocol: 'anthropic',
    provider: 'anthropic',
    consoleUrl: 'https://console.anthropic.com/settings/keys',
    docsUrl: 'https://docs.anthropic.com/en/api/getting-started',
    baseUrl: 'https://api.anthropic.com',
    probeDesc: 'GET /v1/models (x-api-key)',
    planHint: '原生 Messages 协议；如果走 OpenAI 兼容中转站，请去自定义模型接口里填',
    contextWindow: 200000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'gemini',
    region: 'global',
    label: 'Google AI Studio / Gemini',
    protocol: 'gemini',
    provider: 'gemini',
    consoleUrl: 'https://aistudio.google.com/apikey',
    docsUrl: 'https://ai.google.dev/gemini-api/docs',
    baseUrl: 'https://generativelanguage.googleapis.com/v1beta',
    probeDesc: 'GET /models?key=…',
    planHint: 'Google AI Studio Key 原生流式协议，实时筛选支持对话生成的模型',
    contextWindow: 1000000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'openrouter',
    region: 'global',
    label: 'OpenRouter',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://openrouter.ai/settings/keys',
    docsUrl: 'https://openrouter.ai/docs/quickstart',
    baseUrl: 'https://openrouter.ai/api/v1',
    probeDesc: 'GET /models',
    planHint: '单 Key 聚合多家主流模型，拉取即可搜索勾选完整可用目录',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'azure_openai',
    region: 'global',
    label: 'Azure OpenAI',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://ai.azure.com/',
    docsUrl: 'https://learn.microsoft.com/azure/ai-services/openai/quickstart',
    baseUrl: 'https://{resource}.openai.azure.com/openai/v1',
    probeDesc: 'GET /models 或手填部署名',
    planHint: '请展开下方自定义设置，把 {resource} 改成你的资源名；模型 ID 填你的部署名称（Deployment Name）',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'groq',
    region: 'global',
    label: 'Groq',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://console.groq.com/keys',
    docsUrl: 'https://console.groq.com/docs/openai',
    baseUrl: 'https://api.groq.com/openai/v1',
    probeDesc: 'GET /models',
    planHint: '超低延迟推理，OpenAI 兼容接口直连',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'together',
    region: 'global',
    label: 'Together AI',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://api.together.xyz/settings/api-keys',
    docsUrl: 'https://docs.together.ai/docs/openai-api-compatibility',
    baseUrl: 'https://api.together.xyz/v1',
    probeDesc: 'GET /models',
    planHint: '托管开源旗舰模型，OpenAI 兼容接口直连',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'fireworks',
    region: 'global',
    label: 'Fireworks AI',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://fireworks.ai/account/api-keys',
    docsUrl: 'https://docs.fireworks.ai/api-reference/introduction',
    baseUrl: 'https://api.fireworks.ai/inference/v1',
    probeDesc: 'GET /models',
    planHint: '模型 ID 常含 accounts/fireworks/models/… 前缀，建议直接实时拉取勾选',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'mistral',
    region: 'global',
    label: 'Mistral AI',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://console.mistral.ai/api-keys',
    docsUrl: 'https://docs.mistral.ai/getting-started/quickstart/',
    baseUrl: 'https://api.mistral.ai/v1',
    probeDesc: 'GET /models',
    planHint: 'Mistral La Plateforme API Key，OpenAI 兼容接口直连',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },
  {
    id: 'xai',
    region: 'global',
    label: 'xAI (Grok)',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: 'https://console.x.ai/',
    docsUrl: 'https://docs.x.ai/docs/overview',
    baseUrl: 'https://api.x.ai/v1',
    probeDesc: 'GET /models',
    planHint: 'xAI Console API Key，OpenAI 兼容接口直连',
    contextWindow: 128000,
    needsKey: true,
    isOnDevice: false,
    isLocal: false,
  },

  // ==================== 本机 / 端侧离线 ====================
  {
    id: 'ondevice_gguf',
    region: 'local',
    label: _isMobEnv ? '手机本机端侧模型服务（GGUF / llama.cpp / Ollama）' : '本机本地模型服务（Ollama / LM Studio / llama.cpp / vLLM / SGLang）',
    protocol: 'openai',
    provider: 'openai',
    consoleUrl: '',
    docsUrl: 'https://github.com/ggml-org/llama.cpp',
    baseUrl: '__ondevice_port__:8080',
    probeDesc: '本机 GET /v1/models 或 /api/tags',
    planHint: _isMobEnv
      ? '不用填密钥，手机断网也能问；兼容 OpenAI /api/tags 本地推理端口，模型名直接从本机拉取'
      : '不用填密钥，电脑断网也能问；兼容任意 OpenAI 协议本机推理服务（Ollama / LM Studio / llama.cpp / vLLM / SGLang）',
    contextWindow: 16000,
    needsKey: false,
    isOnDevice: true,
    isLocal: true,
    defaultPort: 8080,
    localPort: 8080,
  },
];

/* ==================== 原生持久化密钥保险箱（KV/流式桥接已下沉至 native_bridge.js） ==================== */

export function saveModelSecretKey(modelId, apiKey) {
  if (!modelId) return false;
  const clean = String(apiKey || '').trim();
  const secKey = `kw_direct_key:${modelId}`;
  const nativeShell = isNativeMobileShell() || Boolean(typeof window !== 'undefined' && window.KnowWeaveNative?.setSecret);
  if (!clean) {
    try {
      window.KnowWeaveNative?.setSecret?.(secKey, '');
    } catch {}
    try {
      localStorage.removeItem(secKey);
    } catch {}
    return true;
  }
  let savedNative = false;
  try {
    if (window.KnowWeaveNative?.setSecret) {
      savedNative = Boolean(window.KnowWeaveNative.setSecret(secKey, clean));
    }
  } catch {
    savedNative = false;
  }
  if (nativeShell) {
    // 移动端原生壳必须由 AndroidKeyStore 加密接管；失败时严格 fail-closed，绝不降级落盘到 localStorage
    if (!savedNative) return false;
    try {
      localStorage.setItem(secKey, '__keystore__');
    } catch {}
    return true;
  }
  try {
    localStorage.setItem(secKey, btoa(unescape(encodeURIComponent(clean))));
    return true;
  } catch {
    return false;
  }
}

export function loadModelSecretKey(modelId) {
  if (!modelId) return '';
  // 若是 prov:{providerId}::{modelId} 多模型复合 ID，优先取提供商级共享密钥
  if (String(modelId).startsWith('prov:')) {
    const provId = String(modelId).slice(5).split('::')[0];
    const pKey = loadProviderSecretKey(provId);
    if (pKey) return pKey;
  }
  const secKey = `kw_direct_key:${modelId}`;
  try {
    if (window.KnowWeaveNative?.getSecret) {
      const dec = window.KnowWeaveNative.getSecret(secKey);
      if (dec) return String(dec);
    }
  } catch {}
  try {
    const raw = localStorage.getItem(secKey) || '';
    if (!raw || raw === '__keystore__') return '';
    return decodeURIComponent(escape(atob(raw)));
  } catch {
    return '';
  }
}

export function saveProviderSecretKey(providerId, apiKey) {
  if (!providerId) return false;
  return saveModelSecretKey(`provider_${providerId}`, apiKey);
}

export function loadProviderSecretKey(providerId) {
  if (!providerId) return '';
  return loadModelSecretKey(`provider_${providerId}`);
}

export function hasProviderSecretKey(providerId) {
  return Boolean(loadProviderSecretKey(providerId));
}

/* ==================== 提供商多模型配置存储 (v2：同一 Key/Base 挂多个模型) ==================== */
export function makeProviderModelEntryId(providerId, modelId) {
  return `prov:${providerId}::${modelId}`;
}

function _loadRawProviders() {
  try {
    const raw = nativeStorageGet(DIRECT_PROVIDERS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return parsed;
    }
  } catch {}
  return [];
}

function _saveRawProviders(list) {
  nativeStorageSet(DIRECT_PROVIDERS_KEY, JSON.stringify(list || []));
}

// 兼容升级：将旧版单条 kw_direct_models_v1 平滑并入提供商多模型目录（不丢用户已配 Key）
function _migrateLegacyDirectModelsIfNeeded() {
  const existing = _loadRawProviders();
  if (existing.length) return existing;
  let legacy = [];
  try {
    const raw = nativeStorageGet(DIRECT_MODELS_KEY);
    if (raw) legacy = JSON.parse(raw) || [];
  } catch {}
  if (!Array.isArray(legacy) || !legacy.length) return [];

  const byProv = new Map();
  let allKeysMigrated = true;
  for (const m of legacy) {
    const rawPid = String(m.presetId || 'openai').trim().toLowerCase() || 'openai';
    const pid = LEGACY_PRESET_ID_ALIAS[rawPid] || rawPid;
    const preset = findDirectProviderPreset(pid);
    const isLoc = Boolean(m.isOnDevice || m.isLocal || String(m.base_url || m.baseUrl || '').startsWith('__ondevice_port__:'));
    if (!byProv.has(pid)) {
      byProv.set(pid, {
        id: pid,
        isCustom: !preset,
        name: preset?.label || m.name || pid,
        protocol: m.protocol || m.provider || preset?.protocol || 'openai',
        baseUrl: isLoc ? `__ondevice_port__:${m.onDevicePort || m.localPort || 8080}` : (m.base_url || m.baseUrl || preset?.baseUrl || ''),
        consoleUrl: preset?.consoleUrl || '',
        docsUrl: preset?.docsUrl || '',
        isOnDevice: isLoc,
        onDevicePort: Number(m.onDevicePort || m.localPort || 8080) || 8080,
        retryPolicy: 'transient',
        planNote: '',
        models: [],
        updatedAt: m.updatedAt || Date.now(),
      });
    }
    const pv = byProv.get(pid);
    const oldKey = loadModelSecretKey(m.id);
    if (oldKey && !hasProviderSecretKey(pid)) {
      if (!saveProviderSecretKey(pid, oldKey)) {
        allKeysMigrated = false;
      }
    }
    const mid = String(m.model || '').trim();
    if (mid && !pv.models.some((x) => x.id === mid)) {
      pv.models.push({
        id: mid,
        name: m.name || mid,
        contextWindow: Number(m.context_window || preset?.contextWindow || 128000),
        enabled: true,
      });
    }
  }
  const migrated = Array.from(byProv.values());
  if (migrated.length && allKeysMigrated) _saveRawProviders(migrated);
  return migrated;
}

export function listDirectProviders() {
  const list = _migrateLegacyDirectModelsIfNeeded();
  return list.map((p) => {
    const preset = findDirectProviderPreset(p.id);
    const isLoc = Boolean(p.isOnDevice || p.id === 'ondevice_gguf' || String(p.baseUrl || '').startsWith('__ondevice_port__:'));
    const port = Math.max(1024, Math.min(65535, Number(p.onDevicePort || 8080) || 8080));
    const hasKey = isLoc || hasProviderSecretKey(p.id);
    return {
      ...p,
      name: p.name || preset?.label || p.id,
      protocol: p.protocol || preset?.protocol || 'openai',
      baseUrl: isLoc ? `__ondevice_port__:${port}` : (p.baseUrl || preset?.baseUrl || ''),
      consoleUrl: p.consoleUrl || preset?.consoleUrl || '',
      docsUrl: p.docsUrl || preset?.docsUrl || '',
      isOnDevice: isLoc,
      onDevicePort: port,
      retryPolicy: p.retryPolicy || 'transient',
      planNote: p.planNote || '',
      models: Array.isArray(p.models) ? p.models : [],
      has_key: hasKey,
    };
  });
}

export function getDirectProvider(providerId) {
  const list = listDirectProviders();
  const exact = list.find((p) => p.id === providerId);
  if (exact) return exact;
  const legacyEntry = Object.entries(LEGACY_PRESET_ID_ALIAS).find(([, nextId]) => nextId === providerId);
  if (legacyEntry) return list.find((p) => p.id === legacyEntry[0]) || null;
  return null;
}

export function saveDirectProvider({
  id,
  isCustom = false,
  name = '',
  protocol = 'openai',
  baseUrl = '',
  consoleUrl = undefined,
  docsUrl = undefined,
  apiKey = undefined,
  isOnDevice = false,
  onDevicePort = 8080,
  retryPolicy = 'transient',
  planNote = '',
  models = undefined,
  setDefaultModelId = '',
} = {}) {
  const cleanId = String(id || '').trim().toLowerCase().replace(/[^a-z0-9._-]/g, '-');
  if (!cleanId || !/^[a-z]/.test(cleanId)) {
    throw new Error('Provider ID 须以小写字母开头，仅含小写字母、数字、连字符或下划线');
  }
  const preset = findDirectProviderPreset(cleanId);
  const rawList = _migrateLegacyDirectModelsIfNeeded();
  const prev = rawList.find((x) => x.id === cleanId);
  const finalLoc = Boolean(isOnDevice || cleanId === 'ondevice_gguf' || preset?.isOnDevice);
  const port = Math.max(1024, Math.min(65535, Number(onDevicePort || prev?.onDevicePort || preset?.defaultPort || 8080) || 8080));
  const cleanBase = finalLoc
    ? `__ondevice_port__:${port}`
    : String(baseUrl || prev?.baseUrl || preset?.baseUrl || '').trim().replace(/\/+$/, '');
  const cleanConsoleUrl = String(consoleUrl !== undefined ? consoleUrl : prev?.consoleUrl || preset?.consoleUrl || '').trim();
  const cleanDocsUrl = String(docsUrl !== undefined ? docsUrl : prev?.docsUrl || preset?.docsUrl || '').trim();
  const nextModels = Array.isArray(models)
    ? models
        .filter((m) => m && String(m.id || m).trim())
        .map((m) => {
          const mid = typeof m === 'string' ? m.trim() : String(m.id).trim();
          return {
            id: mid,
            name: typeof m === 'string' ? mid : String(m.name || mid).trim(),
            contextWindow: Math.max(4096, Number((typeof m === 'object' ? m.contextWindow : 0) || inferModelContextWindow(mid, preset?.contextWindow || 128000))),
            enabled: typeof m === 'object' ? m.enabled !== false : true,
          };
        })
    : prev?.models || [];

  const entry = {
    id: cleanId,
    isCustom: Boolean(isCustom || !preset),
    name: String(name || prev?.name || preset?.label || cleanId).trim(),
    protocol: protocol || prev?.protocol || preset?.protocol || 'openai',
    baseUrl: cleanBase,
    consoleUrl: cleanConsoleUrl,
    docsUrl: cleanDocsUrl,
    isOnDevice: finalLoc,
    onDevicePort: port,
    retryPolicy: retryPolicy || prev?.retryPolicy || 'transient',
    planNote: String(planNote ?? prev?.planNote ?? '').trim().slice(0, 60),
    models: nextModels,
    updatedAt: Date.now(),
  };

  if (apiKey !== undefined && String(apiKey).trim() !== '') {
    const savedKey = saveProviderSecretKey(cleanId, String(apiKey).trim());
    if (!savedKey) {
      throw new Error('设备加密密钥库暂不可用，未能安全保存 API Key，已中止保存配置');
    }
  }

  const idx = rawList.findIndex((x) => x.id === cleanId);
  if (idx >= 0) rawList[idx] = entry;
  else rawList.unshift(entry);
  _saveRawProviders(rawList);

  if (setDefaultModelId) {
    setActiveDirectModelId(makeProviderModelEntryId(cleanId, setDefaultModelId));
  } else if (!getActiveDirectModelId() && nextModels.length) {
    setActiveDirectModelId(makeProviderModelEntryId(cleanId, nextModels[0].id));
  }
  return getDirectProvider(cleanId);
}

export function deleteDirectProvider(providerId) {
  const list = _migrateLegacyDirectModelsIfNeeded().filter((p) => p.id !== providerId);
  _saveRawProviders(list);
  saveProviderSecretKey(providerId, '');
  const active = getActiveDirectModelId();
  if (active.startsWith(`prov:${providerId}::`)) {
    const first = listDirectModels()[0];
    setActiveDirectModelId(first?.id || '');
  }
}

export function buildAdhocSessionModel(providerId, rawModelId) {
  const cleanMid = String(rawModelId || '').trim();
  if (!cleanMid) return null;
  const prov = getDirectProvider(providerId);
  if (!prov) return null;
  return {
    id: makeProviderModelEntryId(prov.id, cleanMid),
    providerId: prov.id,
    providerLabel: prov.name,
    presetId: prov.id,
    name: cleanMid,
    model: cleanMid,
    provider: prov.protocol,
    protocol: prov.protocol,
    base_url: prov.baseUrl,
    baseUrl: prov.baseUrl,
    context_window: inferModelContextWindow(cleanMid, 128000),
    retryPolicy: prov.retryPolicy || 'transient',
    isOnDevice: prov.isOnDevice,
    isLocal: prov.isOnDevice,
    onDevicePort: prov.onDevicePort,
    localPort: prov.onDevicePort,
    direct_local: true,
    has_key: prov.has_key,
    adhoc: true,
    enabled: 1,
  };
}

export function listDirectModels() {
  const providers = listDirectProviders();
  const out = [];
  const seen = new Set();
  for (const p of providers) {
    const enabledModels = (p.models || []).filter((m) => m && m.enabled !== false);
    for (const m of enabledModels) {
      const entryId = makeProviderModelEntryId(p.id, m.id);
      if (seen.has(entryId)) continue;
      seen.add(entryId);
      out.push({
        id: entryId,
        providerId: p.id,
        providerLabel: p.name,
        presetId: p.id,
        name: m.name && m.name !== m.id ? m.name : m.id,
        model: m.id,
        provider: p.protocol,
        protocol: p.protocol,
        base_url: p.baseUrl,
        baseUrl: p.baseUrl,
        context_window: Number(m.contextWindow || 128000),
        retryPolicy: p.retryPolicy || 'transient',
        planNote: p.planNote || '',
        isOnDevice: p.isOnDevice,
        isLocal: p.isOnDevice,
        onDevicePort: p.onDevicePort,
        localPort: p.onDevicePort,
        direct_local: true,
        has_key: p.has_key,
        enabled: 1,
      });
    }
  }
  return out;
}

/* ==================== 实时拉取提供商可用模型目录（零硬编码默认名单，全量走实时接口） ==================== */
async function fetchJsonTextViaBridge({ url, headers = {}, timeoutMs = 12000 }) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  const chunks = [];
  try {
    await streamHttpLines({
      url,
      method: 'GET',
      headers,
      body: '',
      signal: ctrl.signal,
      onLine: (ln) => chunks.push(ln),
    });
    return chunks.join('\n');
  } finally {
    clearTimeout(timer);
  }
}

function extractUpstreamContextWindow(m) {
  if (!m || typeof m !== 'object') return 0;
  const cands = [
    m.context_length,
    m.context_window,
    m.contextWindow,
    m.max_context_length,
    m.max_model_len,
    m.max_input_tokens,
    m.inputTokenLimit,
    m.input_token_limit,
    m.top_provider?.context_length,
    m.architecture?.context_length,
  ];
  for (const raw of cands) {
    const v = Number(raw);
    if (Number.isFinite(v) && v >= 2048 && v <= 10000000) return Math.round(v);
  }
  return 0;
}

function extractModelEntriesFromPayload(json, isGemini = false) {
  let arr = [];
  if (Array.isArray(json)) {
    arr = json;
  } else if (json && typeof json === 'object') {
    if (Array.isArray(json.data)) arr = json.data;
    else if (json.data && typeof json.data === 'object') arr = json.data.models || json.data.list || json.data.items || [];
    else if (Array.isArray(json.models)) arr = json.models;
    else if (Array.isArray(json.result)) arr = json.result;
    else if (Array.isArray(json.items)) arr = json.items;
  }
  return (arr || [])
    .filter((m) => {
      if (!isGemini || typeof m !== 'object' || !m) return true;
      return !Array.isArray(m.supportedGenerationMethods) || !m.supportedGenerationMethods.length || m.supportedGenerationMethods.includes('generateContent');
    })
    .map((m) => {
      const raw = typeof m === 'string' ? m : m?.id || m?.model || m?.model_id || m?.name || '';
      const clean = String(raw || '').trim();
      const id = isGemini || clean.startsWith('models/gemini') ? clean.replace(/^models\//, '') : clean;
      return id ? { id, upstreamCtx: typeof m === 'object' ? extractUpstreamContextWindow(m) : 0 } : null;
    })
    .filter(Boolean);
}

export async function fetchProviderAvailableModels({
  providerId = '',
  protocol = 'openai',
  baseUrl = '',
  apiKey = '',
  isOnDevice = false,
  onDevicePort = 8080,
  inheritFromModelId = '',
  hasServerSavedKey = false,
} = {}) {
  const preset = findDirectProviderPreset(providerId);
  const resolvedKey = String(apiKey || '').trim() || (providerId ? loadProviderSecretKey(providerId) : '');
  const resolvedProto = protocol || preset?.protocol || 'openai';
  const resolvedLoc = Boolean(isOnDevice || providerId === 'ondevice_gguf' || preset?.isOnDevice);
  const resolvedBase = resolvedLoc
    ? buildOnDevicePortUrl(onDevicePort || preset?.defaultPort || 8080, '/v1')
    : String(baseUrl || preset?.baseUrl || '').trim().replace(/\/+$/, '');

  if (!resolvedBase || resolvedBase.includes('{resource}')) {
    return {
      ok: false,
      models: [],
      warning: resolvedBase.includes('{resource}')
        ? '请先展开下方的自定义设置，把接口地址里的 {resource} 换成你的 Azure OpenAI 资源名。'
        : '请先填好接口地址（注意别填成官网网页链接），再去拉取可用模型。',
    };
  }

  // 桌面端或已连接电脑后台时，优先走后端 /api/system/models/discover：
  // 1) 彻底规避浏览器跨域 CORS OPTIONS 拦截；
  // 2) 自动复用后端已加密保存的同 API 密钥（无需用户重复粘贴密钥）。
  const hasNativeBridge = typeof window !== 'undefined' && Boolean(window.KnowWeaveNative?.startStream);
  const shouldUseServerProxy = !isMobileUnconfigured() && !(hasNativeBridge && resolvedLoc);
  if (shouldUseServerProxy) {
    try {
      const srvResp = await fetch(`${getApiBase()}/api/system/models/discover`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({
          provider_id: providerId || '',
          protocol: resolvedProto,
          base_url: resolvedBase,
          api_key: resolvedKey || undefined,
          inherit_from_model_id: inheritFromModelId || '',
        }),
      });
      if (srvResp.ok) {
        const srvJson = await srvResp.json();
        if (srvJson && srvJson.ok && Array.isArray(srvJson.models) && srvJson.models.length > 0) {
          return {
            ok: true,
            models: srvJson.models.map((m) => {
              const id = typeof m === 'string' ? m : m?.id;
              return {
                id,
                contextWindow: Number(m?.contextWindow || m?.context_window || inferModelContextWindow(id, preset?.contextWindow || 128000)),
              };
            }),
            warning: '',
          };
        }
        if (srvJson && !srvJson.ok && !hasNativeBridge) {
          return {
            ok: false,
            models: [],
            warning: srvJson.warning || '未能从接口拉取到模型列表，请核对 API 地址与密钥，或直接手动输入模型 ID。',
          };
        }
      }
    } catch {
      // 后端暂未就绪或旧进程未重启时平滑回退客户端直连探测
    }
  }

  if (!resolvedLoc && !resolvedKey) {
    return {
      ok: false,
      models: [],
      warning:
        hasServerSavedKey || inheritFromModelId
          ? '该密钥保存在电脑后台服务中（如刚更新代码请重启后台服务即可免填查找），或在此临时粘贴一次 API 密钥后再点查找。'
          : '请先贴好 API 密钥再点查找可用模型；也可以直接手动输入模型 ID 添加。',
    };
  }

  try {
    let entries = [];
    if (resolvedProto === 'anthropic') {
      const txt = await fetchJsonTextViaBridge({
        url: `${resolvedBase.replace(/\/v1$/i, '')}/v1/models`,
        headers: {
          Accept: 'application/json',
          'x-api-key': resolvedKey,
          'anthropic-version': '2023-06-01',
        },
      });
      entries = extractModelEntriesFromPayload(JSON.parse(txt || '{}'), false);
    } else if (resolvedProto === 'gemini' && !/\/openai$/i.test(resolvedBase)) {
      const txt = await fetchJsonTextViaBridge({
        url: `${resolvedBase.replace(/\/models$/i, '')}/models?key=${encodeURIComponent(resolvedKey)}`,
        headers: { Accept: 'application/json' },
      });
      entries = extractModelEntriesFromPayload(JSON.parse(txt || '{}'), true);
    } else {
      const hdrs = { Accept: 'application/json' };
      if (resolvedKey) {
        hdrs.Authorization = `Bearer ${resolvedKey}`;
        if (/\.openai\.azure\.com/i.test(resolvedBase)) {
          hdrs['api-key'] = resolvedKey;
        }
      }
      const candidateUrls = /\/models$/i.test(resolvedBase)
        ? [resolvedBase]
        : /\/v\d+(?:beta)?(?:\/openai)?$/i.test(resolvedBase)
          ? [`${resolvedBase}/models`]
          : [`${resolvedBase}/models`, `${resolvedBase}/v1/models`];
      let lastInnerErr = null;
      for (const u of candidateUrls) {
        try {
          const txt = await fetchJsonTextViaBridge({ url: u, headers: hdrs });
          const parsed = extractModelEntriesFromPayload(JSON.parse(txt || '{}'), false);
          if (parsed.length) {
            entries = parsed;
            break;
          }
        } catch (subErr) {
          lastInnerErr = subErr;
        }
      }
      if (!entries.length && resolvedLoc) {
        // 兼容 Ollama 原生 /api/tags
        const ollamaBase = buildOnDevicePortUrl(onDevicePort || 11434, '');
        const txt2 = await fetchJsonTextViaBridge({ url: `${ollamaBase}/api/tags`, headers: { Accept: 'application/json' } });
        entries = extractModelEntriesFromPayload(JSON.parse(txt2 || '{}'), false);
      } else if (!entries.length && lastInnerErr) {
        throw lastInnerErr;
      }
    }

    const uniqMap = new Map();
    for (const item of entries) {
      const id = String(item?.id || '').trim();
      if (id && !uniqMap.has(id)) {
        uniqMap.set(id, item.upstreamCtx || 0);
      }
    }
    if (!uniqMap.size) {
      return {
        ok: false,
        models: [],
        warning: '接口连上了，但对方没返回模型列表（有些平台需要填推理接入点 ID 如 ep-… 或部署名）；可直接手动输入模型 ID 添加。',
      };
    }
    return {
      ok: true,
      models: Array.from(uniqMap.entries()).map(([id, upstreamCtx]) => ({
        id,
        contextWindow: upstreamCtx || inferModelContextWindow(id, preset?.contextWindow || 128000),
      })),
      warning: '',
    };
  } catch (err) {
    const cleanErr = sanitizeProviderError(err?.name === 'AbortError' ? '请求超时' : err?.message || '没拉到模型列表');
    return {
      ok: false,
      models: [],
      warning: `没拉到模型列表（${cleanErr}）。请核对密钥、接口地址（勿填成网页链接）和套餐类型（按量与套餐接口不通用），或直接手动输入模型 ID 添加。`,
    };
  }
}

export function getActiveDirectModelId() {
  return nativeStorageGet(DIRECT_ACTIVE_KEY) || '';
}

export function setActiveDirectModelId(modelId) {
  nativeStorageSet(DIRECT_ACTIVE_KEY, modelId || '');
}

export function getActiveDirectModel() {
  const list = listDirectModels();
  if (!list.length) return null;
  const usable = list.filter((m) => m.has_key || m.isOnDevice);
  const pool = usable.length ? usable : list;
  const activeId = getActiveDirectModelId();
  return pool.find((m) => m.id === activeId) || list.find((m) => m.id === activeId && (m.has_key || m.isOnDevice)) || pool[0];
}

export function hasConfiguredDirectModel() {
  return listDirectModels().some((m) => m.has_key || m.isOnDevice) || listDirectProviders().some((p) => p.has_key);
}

export const hasDirectModels = hasConfiguredDirectModel;

registerDirectAiProbe(hasConfiguredDirectModel);

export function loadLocalSkillsOffline() {
  try {
    const raw = nativeStorageGet(LOCAL_SKILLS_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((s) => s && s.id && !s._deleted) : [];
  } catch {
    return [];
  }
}

export function saveLocalSkillsOffline(list = []) {
  const clean = (Array.isArray(list) ? list : [])
    .filter((s) => s && typeof s === 'object' && s.id)
    .slice(0, 100);
  nativeStorageSet(LOCAL_SKILLS_KEY, JSON.stringify(clean));
  return clean;
}

export function loadLocalPersonasOffline() {
  try {
    const raw = nativeStorageGet(LOCAL_PERSONAS_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((p) => p && p.id && !p._deleted) : [];
  } catch {
    return [];
  }
}

export function saveLocalPersonasOffline(list = []) {
  const clean = (Array.isArray(list) ? list : [])
    .filter((p) => p && typeof p === 'object' && p.id)
    .slice(0, 60);
  nativeStorageSet(LOCAL_PERSONAS_KEY, JSON.stringify(clean));
  return clean;
}

export async function createLocalKbOffline(name, description = '') {
  const mod = await import('./sync_manager.js?v=84');
  return mod.createLocalKbOffline(name, description);
}

export async function addLocalKbDocOffline(kbId, kbName, doc) {
  const mod = await import('./sync_manager.js?v=84');
  return mod.addLocalKbDocOffline(kbId, kbName, doc);
}

export async function deleteLocalKbOffline(kbId) {
  const mod = await import('./sync_manager.js?v=84');
  return mod.deleteLocalKbOffline(kbId);
}

export async function deleteLocalKbDocOffline(docId) {
  const mod = await import('./sync_manager.js?v=84');
  return mod.deleteLocalKbDocOffline(docId);
}

export async function searchLocalKbOffline(query, opts) {
  const mod = await import('./sync_manager.js?v=84');
  return mod.searchLocalKbOffline(query, opts);
}

export function saveDirectModel({
  id = '',
  name = '',
  presetId = 'bailian_payg',
  protocol = undefined,
  provider = undefined,
  baseUrl = '',
  base_url = '',
  model = '',
  apiKey = undefined,
  contextWindow = undefined,
  context_window = undefined,
  onDevicePort = undefined,
  localPort = undefined,
  isOnDevice = undefined,
  isLocal = undefined,
  setAsDefault = undefined,
  setActive = undefined,
} = {}) {
  const preset = findDirectProviderPreset(presetId) || DIRECT_PROVIDER_PRESETS[0];
  const pid = String(preset?.id || presetId || 'bailian_payg').toLowerCase();
  const prevProv = getDirectProvider(pid);
  const finalModel = String(model || '').trim();
  if (!finalModel) {
    throw new Error('请先点获取可用模型勾选一个模型，或者手动填一个模型 ID');
  }
  const finalCtx = Math.max(4096, Number(contextWindow ?? context_window ?? inferModelContextWindow(finalModel, preset.contextWindow || 128000)));
  const prevModels = Array.isArray(prevProv?.models) ? [...prevProv.models] : [];
  const mIdx = prevModels.findIndex((x) => x.id === finalModel);
  const nextM = { id: finalModel, name: String(name || finalModel).trim(), contextWindow: finalCtx, enabled: true };
  if (mIdx >= 0) prevModels[mIdx] = nextM;
  else prevModels.unshift(nextM);

  const shouldSetDefault = setAsDefault ?? setActive ?? true;
  saveDirectProvider({
    id: pid,
    isCustom: !findDirectProviderPreset(pid),
    name: prevProv?.name || preset.label,
    protocol: protocol || provider || prevProv?.protocol || preset.protocol || 'openai',
    baseUrl: baseUrl || base_url || prevProv?.baseUrl || preset.baseUrl || '',
    apiKey,
    isOnDevice: Boolean(isOnDevice ?? isLocal ?? (pid === 'ondevice_gguf' || preset.isOnDevice)),
    onDevicePort: Number(onDevicePort ?? localPort ?? prevProv?.onDevicePort ?? preset.defaultPort ?? 8080),
    models: prevModels,
    setDefaultModelId: shouldSetDefault ? finalModel : '',
  });
  return listDirectModels().find((x) => x.id === makeProviderModelEntryId(pid, finalModel)) || listDirectModels()[0];
}

export function deleteDirectModel(modelId) {
  if (String(modelId).startsWith('prov:')) {
    const [provId, mid] = String(modelId).slice(5).split('::');
    const prov = getDirectProvider(provId);
    if (prov) {
      saveDirectProvider({
        ...prov,
        models: (prov.models || []).filter((x) => x.id !== mid),
      });
    }
  }
  if (getActiveDirectModelId() === modelId) {
    setActiveDirectModelId(listDirectModels()[0]?.id || '');
  }
}

function resolveActualEndpointUrl(modelEntry) {
  const rawBase = String(modelEntry?.base_url || modelEntry?.baseUrl || '').trim();
  const isLoc = Boolean(modelEntry?.isOnDevice || modelEntry?.isLocal || rawBase.startsWith('__ondevice_port__:'));
  if (isLoc) {
    const port = Number(rawBase.split(':')[1] || modelEntry?.onDevicePort || modelEntry?.localPort || 8080) || 8080;
    return buildOnDevicePortUrl(port, '/v1');
  }
  return rawBase.replace(/\/+$/, '');
}

/* ==================== 原生密钥保险箱（Fail-Closed AndroidKeyStore 守卫） ==================== */

export function nativeSecretSet(key, val) {
  const clean = String(val || '').trim();
  const nativeShell = isNativeMobileShell() || Boolean(typeof window !== 'undefined' && window.KnowWeaveNative?.setSecret);
  if (!clean) {
    try {
      window.KnowWeaveNative?.setSecret?.(key, '');
    } catch {}
    try {
      localStorage.removeItem(`kw_sec_fb_${key}`);
    } catch {}
    return true;
  }
  if (nativeShell) {
    try {
      if (window.KnowWeaveNative?.setSecret) {
        return Boolean(window.KnowWeaveNative.setSecret(key, clean));
      }
    } catch {}
    // 移动端原生壳严格 fail-closed，绝不降级明文写入 localStorage
    return false;
  }
  try {
    localStorage.setItem(`kw_sec_fb_${key}`, clean);
    return true;
  } catch {
    return false;
  }
}

export function nativeSecretGet(key) {
  try {
    if (window.KnowWeaveNative?.getSecret) {
      const dec = window.KnowWeaveNative.getSecret(key);
      if (dec) return String(dec);
    }
  } catch {}
  try {
    return String(localStorage.getItem(`kw_sec_fb_${key}`) || '');
  } catch {
    return '';
  }
}

/* ==================== 手机本地笔记/资料库检索与多规则教学提示词组装 ==================== */
export function loadLocalLearnRules() {
  try {
    const raw = nativeStorageGet(LEARN_RULES_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length) return parsed;
    }
  } catch {}
  return [
    { id: 'r1', subject: 'global', category: '切入顺序', text: '先用直观例子或实际场景建立核心直觉，再给出严谨定义与公式', enabled: true, origin: 'preset', pinned: false, evidence: '' },
    { id: 'r2', subject: 'global', category: '表达形式', text: '复杂逻辑配合清晰步骤拆解或可运行代码示例，减少空洞铺垫', enabled: true, origin: 'preset', pinned: false, evidence: '' },
    { id: 'r3', subject: 'global', category: '随堂检验', text: '讲完关键概念后追问一个易错边界条件帮助巩固', enabled: true, origin: 'preset', pinned: false, evidence: '' },
  ];
}

const _DIRECT_HABIT_FAMILIES = [
  [/嵌入式|stm32|单片机|mcu|硬件|数字逻辑|数字电路|模拟电路|模电|数电|verilog|fpga|gpio|dma|nvic|寄存器|电路/i, 'embedded_hw'],
  [/数学|高数|微积分|线代|线性代数|概率|数理统计|统计学|实变|泛函|抽象代数|群论|拓扑|微分方程|复变|离散数学|数值分析|运筹|建模|傅里叶|泰勒/i, 'math'],
  [/计算机|算法|数据结构|操作系统|组成原理|计网|计算机网络|数据库|sql|编译|python|java|rust|c\+\+|c语言|指针|软件|机器学习|密码学|并发|系统底层|编程/i, 'cs'],
  [/物理|力学|电磁|热力学|光学|量子|相对论/i, 'physics'],
  [/自动控制|控制原理|pid|信号与系统|通信原理/i, 'control_signal'],
  [/英语|英文|雅思|托福|四六级|考研英语/i, 'english'],
  [/日语|日文|jlpt/i, 'japanese'],
  [/语文|文学|古文|现代文|中文写作/i, 'chinese_lit'],
  [/历史|政治|哲学/i, 'history_pol_phil'],
  [/化学|有机化学|无机化学|物理化学/i, 'chemistry'],
  [/生物|分子生物|细胞|遗传|医学|生理/i, 'biology_med'],
  [/经济|宏观|微观|金融|衍生品|会计|财务|管理学/i, 'econ_finance'],
  [/法学|民法|刑法|宪法|法考/i, 'law'],
  [/心理|认知偏差|认知心理/i, 'psychology'],
  [/音乐|乐理|和声|美术|艺术/i, 'music_art'],
];

function _normHabitSubject(raw) {
  const s = String(raw || '').trim();
  if (!s || /^(?:global|_global|all|通用|通用底线|全部|全局|默认)$/i.test(s)) return 'global';
  return s.replace(/(?:知识库|教材与讲义库|教材库|扩展库|专项教材库)$/, '').trim() || 'global';
}

function _habitSubjectFamily(subj) {
  const s = _normHabitSubject(subj);
  if (s === 'global') return 'global';
  for (const [pat, fam] of _DIRECT_HABIT_FAMILIES) {
    if (pat.test(s)) return fam;
  }
  return s.toLowerCase();
}

function _habitSubjectMatches(ruleSubj, querySubj) {
  const rs = _normHabitSubject(ruleSubj);
  if (rs === 'global') return true;
  if (!querySubj) return false;
  const qs = _normHabitSubject(querySubj);
  if (qs === 'global') return false;
  const rl = rs.toLowerCase();
  const ql = qs.toLowerCase();
  if (rl === ql || rl.includes(ql) || ql.includes(rl)) return true;
  return _habitSubjectFamily(rs) === _habitSubjectFamily(qs);
}

/** 按当前会话学科与 L1 模式过滤讲解习惯（与后端 learner._select_active_habits 同口径，杜绝跨科串味）。 */
export function filterLocalLearnRulesForSession(rules, session = null) {
  const mode = String(session?.mode || 'chat').trim().toLowerCase();
  if (mode === 'feynman') return [];
  const rawTopic = String(session?.topic || session?.title || '')
    .replace(/^(?:学习|补短板|巩固|复习|跨科)\s*[·：:]\s*/, '')
    .trim();
  const querySubj = /^(?:新对话|学习会话|导师会话|费曼会话|出题会话|精读会话|AI\s*对话|对话)$/i.test(rawTopic)
    ? ''
    : rawTopic;
  const enabled = (Array.isArray(rules) ? rules : []).filter((r) => r && r.enabled !== false && String(r.text || '').trim());
  const subjRules = [];
  const globRules = [];
  for (const r of enabled) {
    const rs = _normHabitSubject(r.subject);
    const cat = String(r.category || '');
    const txt = String(r.text || '');
    if (mode === 'quiz' && !/随堂检验|巩固|互动检验|错因|测验/i.test(cat)) continue;
    if (mode === 'reading' && (cat === '代码规范' || /生活类比|生活例子|直观例子|比喻|写代码|代码示例|最小可运行|苏格拉底|追问/i.test(txt))) {
      continue;
    }
    if (rs === 'global') globRules.push({ ...r, subject: 'global' });
    else if (querySubj && _habitSubjectMatches(rs, querySubj)) subjRules.push({ ...r, subject: rs });
  }
  const byPrio = (a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned));
  subjRules.sort(byPrio);
  globRules.sort(byPrio);
  return [...subjRules.slice(0, 3), ...globRules.slice(0, 2)].slice(0, 5);
}

export function saveLocalLearnRules(rules) {
  if (!Array.isArray(rules)) return loadLocalLearnRules();
  const clean = rules
    .filter((r) => r && typeof r === 'object')
    .map((r, idx) => ({
      id: String(r.id || `hr_${idx}_${Date.now().toString(36)}`),
      subject: String(r.subject || 'global').trim() || 'global',
      category: String(r.category || '专属习惯').trim() || '专属习惯',
      text: String(r.text || '').trim(),
      enabled: r.enabled !== false,
      origin: ['manual', 'ai_observed', 'preset'].includes(String(r.origin || '')) ? String(r.origin) : 'manual',
      pinned: Boolean(r.pinned),
      evidence: String(r.evidence || '').trim(),
      updated_at: String(r.updated_at || ''),
    }));
  nativeStorageSet(LEARN_RULES_KEY, JSON.stringify(clean));
  return clean;
}

function retrieveLocalStudyContext(query, kbIds = []) {
  const q = String(query || '').trim().toLowerCase();
  if (!q) return { snippets: [], sources: [] };
  const uiLang = getUiLang();
  const terms = q
    .replace(/[^\u4e00-\u9fa5\u3040-\u30ff\uac00-\ud7afa-z0-9]+/gi, ' ')
    .split(/\s+/)
    .filter((w) => w.length >= 2)
    .slice(0, 8);
  if (!terms.length) {
    for (let i = 0; i < Math.min(q.length - 1, 5); i++) {
      terms.push(q.slice(i, i + 2));
    }
  }

  let bundle = (typeof window !== 'undefined' && window.__KW_SYNC_BUNDLE__ && typeof window.__KW_SYNC_BUNDLE__ === 'object')
    ? window.__KW_SYNC_BUNDLE__
    : null;
  if (!bundle) {
    try {
      const raw = localStorage.getItem('kw_sync_bundle_v1') || localStorage.getItem('kw_synced_bundle_v1');
      if (raw) bundle = JSON.parse(raw);
    } catch {}
  }
  const localNotes = loadLocalNotes();
  if (!bundle && !localNotes.length) return { snippets: [], sources: [] };

  const kindNote = uiLang === 'en' ? 'Note' : uiLang === 'ja' ? 'ノート' : '笔记';
  const kindMem = uiLang === 'en' ? 'Memory' : uiLang === 'ja' ? '記憶' : '记忆';
  const kindKb = uiLang === 'en' ? 'Library' : uiLang === 'ja' ? 'ライブラリ' : '资料库';

  const candidates = [];
  const seenNotePaths = new Set();
  for (const n of [...localNotes, ...(bundle?.notes || [])]) {
    const relPath = String(n?.path || '').replace(/\\/g, '/');
    if (relPath && seenNotePaths.has(relPath)) continue;
    if (relPath) seenNotePaths.add(relPath);
    // 隐私保护：_private 目录下笔记绝不注入移动端直连云模型上下文
    if (/(?:^|\/)_private(?:\/|$)/i.test(relPath)) continue;
    const text = String(n.content || n.body || '');
    const title = String(n.title || n.path || '');
    let score = 0;
    for (const t of terms) {
      if (title.toLowerCase().includes(t)) score += 3;
      if (text.toLowerCase().includes(t)) score += 1;
    }
    if (score > 0) {
      candidates.push({
        score,
        kind: n.is_memory ? kindMem : kindNote,
        title,
        ref: n.path || title,
        excerpt: text.slice(0, 460),
      });
    }
  }
  const kbFilter = Array.isArray(kbIds) && kbIds.length ? new Set(kbIds) : null;
  for (const d of bundle?.kb_docs || []) {
    const did = d.kb_id || d.kb_name || 'synced-kb';
    if (kbFilter && !kbFilter.has(did)) continue;
    const text = String(d.text || '');
    const title = String(d.title || (uiLang === 'en' ? 'Reference' : uiLang === 'ja' ? '参考資料' : '参考资料'));
    let score = 0;
    for (const t of terms) {
      if (title.toLowerCase().includes(t)) score += 3;
      if (text.toLowerCase().includes(t)) score += 1.2;
    }
    if (score > 0) {
      candidates.push({
        score,
        kind: kindKb,
        title,
        ref: d.doc_id || title,
        excerpt: text.slice(0, 520),
      });
    }
  }
  candidates.sort((a, b) => b.score - a.score);
  const top = candidates.slice(0, 3);
  return {
    snippets: top.map((c, idx) =>
      uiLang === 'en'
        ? `(${idx + 1}) ${c.kind} "${c.title}": ${c.excerpt}`
        : uiLang === 'ja'
        ? `(${idx + 1}) ${c.kind}「${c.title}」：${c.excerpt}`
        : `(${idx + 1}) ${c.kind}《${c.title}》：${c.excerpt}`
    ),
    sources: top.map((c, idx) => ({ n: idx + 1, title: c.title, ref: c.ref, kind: c.kind, text: c.excerpt })),
  };
}

export const DIRECT_BUILTIN_SKILLS = [
  {
    id: 'visual',
    name: '分步白板与交互图解',
    name_en: 'Stepboard Visual Whiteboard',
    name_ja: 'ステップ白板・図解',
    description: '边讲边画可翻页 SVG 互动白板、原理剖面图与可视化复述纠偏',
    enabled: 1,
    instructions:
      '你是白板可视化教学导师。直接帮学习者在脑子里搭起能自己往下推的心智模型：说清有哪几样东西、怎么连、背后哪条规律，不要把文字生硬装进几个方框。\n' +
      '1) 动笔前先想清：缺哪块、错哪块 → 最少对象 + 核心规律 + 真术语与大白话 → 模型真实形态（剖面、流线、环形时钟、内存槽、水位差、前后状态并排或对话气泡，不要把句子装进一排干巴巴的方框）→ 推一步“所以，如果……就会……”→ 若有 <visual_continuity> 沿用同一套画面叠加。\n' +
      '2) 文图协同与多能力并存（无正文句数截断限制，绝不屏蔽其他已选技能）：先点明核心直觉，中间放闭合完整的 ```stepboard 代码围栏（前 3 行 title: / alt: / steps: ，第 4 行起直接输出原始 <svg ...>...</svg>，绝不包 JSON，并以独立行 ``` 闭合），白板下方完整展开多段深度来龙去脉推导、公式演算、[n] 资料引用以及同期勾选的随堂测验/代码练习等全部协同技能。\n' +
      '3) 分步边讲边画（有先后过程或 >=4 样东西时用，3–7 页，一页一个变化，不写“第1步”编号）：\n' +
      '   - 方式 A（默认首选 · 单图累积叠加，翻到终页即为完整全图）：viewBox="0 0 650 高"（高 420–560，中间留 x:330..380 隔离带，不要画覆盖整画布的底色大矩形）。累积铁律：第 1 步主体不写 data-step，第 N 步（N>=2）主体一律写 data-step="N" 一直保留到终页（严禁把整步主体全写成 1-1/2-2/3-3 导致前面变空）；data-step="N-N" 仅用于当步亮黄聚光圈（fill="none" stroke="var(--marker)"），仅在确被后步原位覆盖的旧局部标注上才写 data-step="1-(N-1)"。左区 x:16..330 各步错开行区、每步 1–2 短标签，右区 x:380..635 排 <g data-say="N">（2–4 行自然句，字号 15，每行 <=14 字用 <tspan x="380" dy="22"> 换行，真术语内联 <tspan font-weight="bold"> 加粗）。\n' +
      '   - 方式 B（仅前后几何彻底重排时选用，严格控制在 2–3 帧）：在同一 ```stepboard 内按顺序写 2–3 个精简独立 <svg viewBox="0 0 650 360">...</svg>（总字数控制在 7KB 内确保完整闭合 ```）。单页原理图省略 data-step/data-say 用 viewBox="0 0 720 高"，各区块预留清晰空白不压字。\n' +
      '4) 只用精确语义变量（禁自造变量名）：var(--ink)/--ink-2/--ink-3/--rule/--sheet/--paper/--code-bg/--accent/--accent-soft/--marker/--marker-soft/--marker-ink/--ok/--ok-soft/--r-causes/--r-causes-soft/--r-contrast/--r-contrast-soft；只看图也能读懂完整句子，禁写缩写暗号，算好坐标不压字不越界，禁 script/style/foreignObject/外链。\n' +
      '5) 若为学习者“复述检验”：先 1–2 句指出对错，再画两张同布局单页 ```stepboard：第一张 title: 你讲的模型（讲错处 --r-contrast 红标+对的说法，漏掉的画虚线空框写“这里没讲到：……”），第二张 title: 完整模型名（同摆法，改动处 --marker 亮黄点亮）。',
    instructions_en:
      'Visual Whiteboard Tutor (mental-model-first, never boxes-in-a-row):\n' +
      '1) Narrative Synergy (NO prose sentence cap and NO mutual exclusion with other skills): let the diagram carry spatial structure and step-by-step evolution, while keeping full multi-paragraph causal derivations, LaTeX formulas, [n] citations from sources, and any co-enabled skills (quiz, code, math, research) intact in the same reply.\n' +
      '2) Use a ```stepboard fence with 3 header lines (`title:`, `alt:` describing the visual metaphor for continuity, `steps:` pipe-separated) followed directly by raw `<svg viewBox="0 0 600 H">` (H = 380..540, NEVER wrap in JSON).\n' +
      '3) Left-Draw + Right-Narrate (3-7 steps, one meaningful change per step): left area x:16..336 draws the real spatial mechanism (cross-sections, curved flows, rings, grids, speech bubbles — NO generic row of text boxes); right area x:356..588 stacks `<g data-say="N">` 2-4 wrapped lines (`<tspan x="356" dy="22">`, font-size 15, bold real terms). Highlight each step\'s new focus with a single-step yellow spotlight ring (`data-step="N-N" fill="none" stroke="var(--marker)" stroke-width="2.8"`). For simple static relations (<=3 objects), omit data-step/data-say and use `viewBox="0 0 720 H"`.\n' +
      '4) Use semantic CSS vars only: `--ink`, `--ink-2`, `--ink-3`, `--rule`, `--sheet`, `--paper`, `--code-bg`, `--accent`, `--accent-soft`, `--marker`, `--ok`, `--ok-soft`, `--r-causes`, `--r-contrast`. No script/style/foreignObject/external URLs. On visual retell checks, draw 2 same-layout diagrams: "Your Model" (red `--r-contrast` corrections + dashed gap boxes) and the corrected model (yellow `--marker` updates).',
    instructions_ja:
      'ステップ白板チューター（頭の中に仕組みのモデルを描く・単なる四角の羅列は禁止）：\n' +
      '1) 図解と本文の協奏（本文の文字数・文数制限なし、他スキルとの排他なし）：図解で空間構造と段階変化を示しつつ、本文では詳細な導出・数式・[n] 出典・併用スキル（確認問題やコード演習）を省略せず最後まで丁寧に展開する。\n' +
      '2) ```stepboard フェンスの先頭3行に `title:` / `alt:` / `steps:` を書き、続けて生の `<svg viewBox="0 0 600 H">`（H=380〜540、JSON で包まない）を出力する。\n' +
      '3) 左図右解説（3〜7ステップ・1ページ1変化）：左(x:16..336)に断面・流れ・環・メモリ格子など実態のある図を描き、右(x:356..588)に `<g data-say="N">` で自然な文（font-size 15、`<tspan x="356" dy="22">` 改行、専門用語は太字）を上から並べる。各ステップの新変化には `data-step="N-N"` の黄枠 `stroke="var(--marker)"` を付ける。静的図は `data-step` なしで `viewBox="0 0 720 H"`。\n' +
      '4) 色は `--ink`/`--ink-2`/`--ink-3`/`--rule`/`--sheet`/`--paper`/`--accent`/`--accent-soft`/`--marker`/`--ok`/`--r-causes`/`--r-contrast` を使用。script/style/foreignObject 禁止。復唱チェック時は「あなたのモデル」（赤で誤り・破線枠で抜け）と「修正モデル」（黄で修正点）の2枚を同配置で描く。',
  },
  {
    id: 'socratic',
    name: '引导式教学（先问再讲）',
    name_en: 'Guided Socratic Tutor',
    name_ja: 'ソクラテス式ガイド',
    description: '先用提问连接旧知识、单步启发，不一口气倒答案',
    enabled: 1,
    instructions: '苏格拉底脚手架引导法（ZPD 最近发展区 + 支架渐隐）：站在学习者“跳一跳够得着”的位置，先用一句话连到已有直觉，只抛 1 个具体好答的小问题；卡壳时按“方向线索 → 规律点拨 → 拆小二选一”逐步托举，迈过后立刻收回提示，绝不一口气倒出完整推导或答案。',
    instructions_en: 'ZPD Scaffolding & Fading: Anchor to existing intuition in one line and ask ONE concrete, reachable question instead of dumping the answer. If stuck, step up gradually (direction clue -> governing rule -> small binary choice), and fade hints as soon as they gain traction.',
    instructions_ja: 'ZPD 足場かけ指導：一度に全解答を示さず、既知の直感に一言でつないで答えやすい小さな問いを1つ出す。詰まったら「方向ヒント → 法則の示唆 → 小さな二択」の順で支え、理解が進んだら補助を引く。',
  },
  {
    id: 'math',
    name: '数学推导与验算',
    name_en: 'Math Derivation & Verify',
    name_ja: '数式導出・検算',
    description: '分步公式推导、严谨证明与边界验算',
    enabled: 1,
    instructions: '数学公式统一用 LaTeX（行内 $...$，独立 $$...$$）；动笔前先写清定义域与成立前提，每步只做一个清晰变形并简述依据，最后代特殊值或反例检验边界。',
    instructions_en: 'Format all formulas in LaTeX ($...$ inline, $$...$$ display). State domain and preconditions first, make one clean step per line with its reason, and check a boundary case or counterexample at the end.',
    instructions_ja: '数式は LaTeX（インライン $...$、独立行 $$...$$）で表記。最初に定義域と前提条件を明示し、1ステップにつき1変形で根拠を示し、最後に特殊値や反例で境界を確かめる。',
  },
  {
    id: 'code',
    name: '代码讲解与验证',
    name_en: 'Code Walkthrough & Sandbox',
    name_ja: 'コード解説・検証',
    description: '写代码、逐行拆解、排错与复杂度分析',
    enabled: 1,
    instructions: '代码放入带语言标记的代码块，保持清晰空行与关键注释；讲清出错根因或核心状态变化，点出边界条件、时间与空间复杂度以及最容易踩的坑。',
    instructions_en: 'Put code inside language-tagged fenced blocks with clean spacing and concise comments. Pinpoint root causes or state transitions, and call out edge cases, time/space complexity, and classic bug traps.',
    instructions_ja: 'コードは言語指定付きコードブロックに記述し、適切な空行と要点コメントを添える。原因や状態変化を明確にし、境界条件・計算量・よくある落とし穴を示す。',
  },
  {
    id: 'quiz_check',
    name: '出题与错题核对',
    name_en: 'Quiz & Mistake Check',
    name_ja: '出題・誤答チェック',
    description: '出变式题或核对答案，点明错因与避坑法',
    enabled: 1,
    instructions: '测试效应与形成性反馈：围绕核心机制或前提边界一次只出 1 题（可用 ```quiz 单行 JSON 块），等作答后再先肯定合理部分，直说“错在哪一步、为什么容易这样想、下次靠什么信号避开”。',
    instructions_en: 'Testing Effect & Formative Feedback: Pose 1 mechanism- or boundary-focused question (using a single-line ```quiz JSON block when helpful) and wait for the attempt. Then affirm what worked, pinpoint which step broke, why that trap happens, and what cue avoids it next time.',
    instructions_ja: 'テスト効果と形成的フィードバック：仕組みや境界を突く確認問題を1問だけ出し（必要に応じて ```quiz の1行 JSON を使用）、解答後に合っていた点→つまずいた手順→原因→次回の見分け方を端的に伝える。',
  },
  {
    id: 'summary_outline',
    name: '总结入库与逻辑链梳理',
    name_en: 'Logic Chain & Note Outline',
    name_ja: '論理整理・ノート化',
    description: '梳理本轮因果主线、薄弱点与 Markdown 提纲',
    enabled: 1,
    instructions: '按“核心因果主线、哪里容易错、下一步补什么”的清晰结构输出可复盘提纲，直白精炼、不堆空话。',
    instructions_en: 'Output a crisp reviewable Markdown outline structured into: Core Causal Chain, Common Pitfalls, and Next Steps. Keep it concrete and free of filler.',
    instructions_ja: '「中核となる因果の流れ / つまずきやすい点 / 次に補うべき点」の3構成で、復習しやすい簡潔な Markdown アウトラインを出力してください。',
  },
  {
    id: 'research',
    name: '资料精读与溯源',
    name_en: 'Deep Reading & Citations',
    name_ja: '精読・出典確認',
    description: '对照笔记或参考资料逐段拆解并注明依据',
    enabled: 1,
    instructions: '严格依据检索到的笔记与参考资料逐段拆解，未覆盖到的内容如实说明，绝不编造出处。',
    instructions_en: 'Ground every claim strictly in the retrieved notes and reference snippets, citing them section by section. State clearly when the source material does not cover something — never fabricate citations.',
    instructions_ja: '検索されたノートや参考資料に厳密に基づき段落ごとに解説し、根拠を明示してください。資料に記載がない事項はその旨を正直に伝え、出典を捏造しないでください。',
  },
  {
    id: 'exam',
    name: '考研真题风格',
    name_en: 'Exam & Past-Paper Style',
    name_ja: '過去問・試験対策',
    description: '按真题高频考点、常规通法与提速避坑讲解',
    enabled: 1,
    instructions: '先标清考查知识点，再讲常规通法与提速思路，最后点出 1–2 个阅卷最容易丢分的细节。',
    instructions_en: 'Identify the tested concept first, present both the standard method and any exam-time shortcut, and finish with 1–2 grading pitfalls where points are most often lost.',
    instructions_ja: 'まず出題単元を明示し、標準解法と時短テクニックを整理した上で、採点で減点されやすい注意点を1〜2点挙げてください。',
  },
];

const _VISUAL_JUNK_RE = /(?:flag_of|coat_of_arms|logo|icon|symbol|stub|disambig|commons[-_]logo|wiki(?:pedia|media)?[-_]logo|ambox|edit-clear|question_book|blank_map|signature|pictogram|crystal_clear|nuvola)/i;
const _VISUAL_WATERMARK_HOSTS = [
  'istockphoto.com', 'shutterstock.com', 'gettyimages.com', 'dreamstime.com', 'alamy.com',
  '123rf.com', 'depositphotos.com', 'vcg.com', '58pic.com', 'nipic.com', '699pic.com',
  'veer.com', 'huaban.com', 'ibaotu.com', 'tukuppt.com',
  'mksucai.com', 'xmcdw.com', 'logo800.cn', 'canva.cn', 'nximg.cn', 'sj51.net', 'iqiyipic.com',
];
const _VISUAL_CJK_MODIFIER_RE = /(?:示意图|原理图|电路图|结构图|流程图|图解|图示|照片|图片|示例图|步骤|过程|详解|介绍|比例|模型)/g;
const _VISUAL_EN_STOPWORDS = new Set([
  'diagram', 'schematic', 'image', 'photo', 'picture', 'chart', 'graph', 'plot',
  'figure', 'illustration', 'example', 'tutorial', 'overview', 'principle', 'structure',
  'animation', 'process', 'the', 'and', 'for', 'with', 'of', 'in', 'on', 'to', 'by',
  'a', 'an', 'is', 'are', 'from', 'as', 'at', 'or', 'vs',
]);
const _VISUAL_BROAD_CJK_TOKENS = new Set([
  '电路', '算法', '系统', '网络', '结构', '原理', '方法', '技术', '问题', '概念',
  '知识', '学习', '课程', '应用', '函数', '方程', '矩阵', '数据', '程序', '代码',
  '实验', '分析', '设计', '控制', '通信', '计算', '物理', '化学', '生物', '数学',
]);
const _directVisualQueryCache = new Map();
let _wikiUnreachableUntil = 0;

export function loadLocalTeachingStylePrefs() {
  let rawTs = {};
  try {
    const raw = nativeStorageGet(LOCAL_PREFS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed.teaching_style === 'object') rawTs = parsed.teaching_style;
    }
  } catch {}
  const validBase = ['guided', 'direct', 'rigorous', 'encouraging'];
  const validTier = ['less', 'default', 'more'];
  const validDensity = ['minimal', 'auto', 'rich'];
  const visTier = validTier.includes(rawTs.visual_examples) ? rawTs.visual_examples : 'default';
  const inferredDensity = visTier === 'less' ? 'minimal' : visTier === 'more' ? 'rich' : 'auto';
  return {
    base_style: validBase.includes(rawTs.base_style) ? rawTs.base_style : 'guided',
    warmth: validTier.includes(rawTs.warmth) ? rawTs.warmth : 'default',
    guidance: validTier.includes(rawTs.guidance) ? rawTs.guidance : 'default',
    structure: validTier.includes(rawTs.structure) ? rawTs.structure : 'default',
    visual_examples: visTier,
    visual_density: validDensity.includes(rawTs.visual_density) ? rawTs.visual_density : inferredDensity,
    stepboard_enabled: rawTs.stepboard_enabled !== false,
    figure_cards_enabled: rawTs.figure_cards_enabled !== false,
    custom_instructions: String(rawTs.custom_instructions || '').trim().slice(0, 4000),
    reference_saved_memories: rawTs.reference_saved_memories !== false,
    reference_chat_history: rawTs.reference_chat_history !== false,
  };
}

export function loadLocalPrivacyPrefs() {
  try {
    const raw = nativeStorageGet(LOCAL_PREFS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      const priv = parsed?.privacy && typeof parsed.privacy === 'object' ? parsed.privacy : {};
      return {
        airgapped_offline: Boolean(priv.airgapped_offline || priv.local_only),
      };
    }
  } catch {}
  return { airgapped_offline: false };
}

export function loadLocalMemoryArchive() {
  try {
    const raw = nativeStorageGet(LOCAL_MEMORY_MD_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === 'object' && typeof parsed.markdown === 'string') {
        return {
          markdown: parsed.markdown,
          is_user_edited: Boolean(parsed.is_user_edited),
          updated_at: parsed.updated_at || new Date().toISOString(),
        };
      }
    }
  } catch {}
  try {
    const bundleRaw = localStorage.getItem('kw_sync_bundle_v1');
    if (bundleRaw) {
      const b = JSON.parse(bundleRaw);
      const notes = Array.isArray(b?.notes) ? b.notes : [];
      const memNote = notes.find((n) => n && (n.is_memory || /memory\.md$/i.test(String(n.path || ''))));
      if (memNote && (memNote.content || memNote.body)) {
        return {
          markdown: String(memNote.content || memNote.body || '').trim(),
          is_user_edited: false,
          updated_at: memNote.updated || b.server_time || new Date().toISOString(),
        };
      }
    }
  } catch {}
  return { markdown: '', is_user_edited: false, updated_at: '' };
}

export function saveLocalMemoryArchive({ markdown = '', is_user_edited = true, updated_at = '' } = {}) {
  const rec = {
    markdown: String(markdown || '').trim().slice(0, 24000),
    is_user_edited: Boolean(is_user_edited),
    updated_at: updated_at || new Date().toISOString(),
  };
  nativeStorageSet(LOCAL_MEMORY_MD_KEY, JSON.stringify(rec));
  return rec;
}

export function loadLocalQuestionSets() {
  try {
    const raw = nativeStorageGet(LOCAL_SETS_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((s) => s && s.id) : [];
  } catch {
    return [];
  }
}

export function saveLocalQuestionSets(sets = []) {
  const clean = (Array.isArray(sets) ? sets : []).slice(0, 80);
  nativeStorageSet(LOCAL_SETS_KEY, JSON.stringify(clean));
  return clean;
}

export function upsertLocalQuestionSet({ id = '', name = '手机练习题集', source = 'ai_direct', description = '', questions = [] } = {}) {
  const sets = loadLocalQuestionSets();
  const cleanName = String(name || '手机练习题集').trim().slice(0, 120) || '手机练习题集';
  const existingIdx = id
    ? sets.findIndex((s) => String(s.id) === String(id))
    : sets.findIndex((s) => String(s.name) === cleanName && String(s.source || '') === String(source || ''));
  const targetId = existingIdx >= 0 ? sets[existingIdx].id : (id || `lset_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`);
  const normQs = (Array.isArray(questions) ? questions : [])
    .filter((q) => q && String(q.stem || q.question || '').trim())
    .map((q, idx) => {
      const opts = Array.isArray(q.options) ? q.options.map((o) => String(o || '').trim()).filter(Boolean) : [];
      const qtype = String(q.qtype || (opts.length ? 'choice' : 'short')).toLowerCase();
      return {
        id: String(q.id || `lq_${Date.now().toString(36)}_${idx}_${Math.random().toString(36).slice(2, 5)}`),
        set_id: targetId,
        stem: String(q.stem || q.question || '').trim(),
        qtype,
        options: opts,
        answer: String(q.answer ?? q.answer_text ?? '').trim(),
        explanation: String(q.explanation || '').trim(),
        concepts: Array.isArray(q.concepts) ? q.concepts : (q.concept ? [String(q.concept)] : []),
        difficulty: Number.isFinite(Number(q.difficulty)) ? Number(q.difficulty) : 0.5,
        source: String(q.source || q.origin || source || 'ai_direct'),
        created: q.created || new Date().toISOString(),
      };
    });
  if (existingIdx >= 0) {
    const prev = sets[existingIdx];
    const mergedQs = [...(Array.isArray(prev.questions) ? prev.questions : []), ...normQs];
    sets[existingIdx] = {
      ...prev,
      name: cleanName,
      questions: mergedQs,
      count: mergedQs.length,
      question_count: mergedQs.length,
      updated: new Date().toISOString(),
    };
    saveLocalQuestionSets(sets);
    return sets[existingIdx];
  }
  const created = {
    id: targetId,
    name: cleanName,
    source: source || 'ai_direct',
    description: String(description || ''),
    created: new Date().toISOString(),
    updated: new Date().toISOString(),
    questions: normQs,
    count: normQs.length,
    question_count: normQs.length,
    meta: {},
  };
  sets.unshift(created);
  saveLocalQuestionSets(sets);
  return created;
}

export function loadLocalWrongBook() {
  try {
    const raw = nativeStorageGet(LOCAL_WRONG_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((x) => x && x.question_id) : [];
  } catch {
    return [];
  }
}

export function saveLocalWrongBook(list = []) {
  const clean = (Array.isArray(list) ? list : []).slice(0, 200);
  nativeStorageSet(LOCAL_WRONG_KEY, JSON.stringify(clean));
  return clean;
}

export function recordLocalGradeOutcome({ question, answer = '', reasoning = '', correct = false, cause = '', reason = '', expected = '' } = {}) {
  if (!question?.id) return loadLocalWrongBook();
  const qid = String(question.id);
  const wrongList = loadLocalWrongBook();
  const idx = wrongList.findIndex((w) => String(w.question_id) === qid);
  if (correct) {
    if (idx >= 0) {
      const nextStreak = Number(wrongList[idx].streak || 0) + 1;
      if (nextStreak >= 3) {
        wrongList.splice(idx, 1);
      } else {
        wrongList[idx] = { ...wrongList[idx], streak: nextStreak, updated: new Date().toISOString() };
      }
      saveLocalWrongBook(wrongList);
    }
    return wrongList;
  }
  const entry = {
    question_id: qid,
    stem: question.stem || '',
    question,
    cause: cause || '概念不清',
    reason: reason || '',
    last_given_text: String(answer || ''),
    expected_text: String(expected || question.answer || ''),
    student_reasoning: String(reasoning || ''),
    count: idx >= 0 ? Number(wrongList[idx].count || 1) + 1 : 1,
    streak: 0,
    updated: new Date().toISOString(),
    analysis: idx >= 0 ? wrongList[idx].analysis : undefined,
  };
  if (idx >= 0) wrongList[idx] = entry;
  else wrongList.unshift(entry);
  return saveLocalWrongBook(wrongList);
}

export function loadLocalFlashcards() {
  try {
    const raw = nativeStorageGet(LOCAL_CARDS_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((c) => c && c.id) : [];
  } catch {
    return [];
  }
}

export function saveLocalFlashcards(cards = []) {
  const clean = (Array.isArray(cards) ? cards : []).slice(0, 300);
  nativeStorageSet(LOCAL_CARDS_KEY, JSON.stringify(clean));
  return clean;
}

export function addLocalFlashcards(cards = []) {
  const existing = loadLocalFlashcards();
  const nowIso = new Date().toISOString();
  for (const c of Array.isArray(cards) ? cards : []) {
    const front = String(c?.front || '').trim();
    if (!front) continue;
    existing.unshift({
      id: String(c.id || `lcard_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`),
      kind: c.kind || 'concept',
      ref_id: c.ref_id || 'local',
      front,
      back: String(c.back || '').trim() || '（待补充）',
      due: nowIso,
      created: nowIso,
    });
  }
  return saveLocalFlashcards(existing);
}

export function loadLocalNotes() {
  try {
    const raw = nativeStorageGet(LOCAL_NOTES_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((n) => n && n.path) : [];
  } catch {
    return [];
  }
}

export function upsertLocalNote({ path = '', title = '', content = '', folder = '' } = {}) {
  const list = loadLocalNotes();
  const cleanTitle = String(title || '学习笔记').trim().replace(/[\\/:*?"<>|]/g, '_').slice(0, 80) || '学习笔记';
  const cleanFolder = String(folder || '').trim().replace(/^\/+|\/+$/g, '');
  const finalPath = String(path || (cleanFolder ? `${cleanFolder}/${cleanTitle}.md` : `${cleanTitle}.md`)).trim();
  const nowIso = new Date().toISOString();
  const rec = {
    path: finalPath,
    title: cleanTitle,
    folder: cleanFolder,
    content: String(content || ''),
    body: String(content || ''),
    updated: nowIso,
    size: String(content || '').length,
    tags: [],
    local_only: true,
  };
  const idx = list.findIndex((n) => String(n.path) === finalPath);
  if (idx >= 0) list[idx] = { ...list[idx], ...rec };
  else list.unshift(rec);
  nativeStorageSet(LOCAL_NOTES_KEY, JSON.stringify(list.slice(0, 200)));
  return rec;
}

export function parseLocalMarkdownQuestions(text = '') {
  const blocks = String(text || '').split(/\n(?=#{1,3}\s+\d+|\d+[.、)）]\s+)/g).map((b) => b.trim()).filter(Boolean);
  const out = [];
  for (const blk of blocks) {
    const lines = blk.split(/\r?\n/);
    const stemLines = [];
    const options = [];
    let answer = '';
    let explanation = '';
    for (const rawLn of lines) {
      const ln = rawLn.trim();
      if (!ln) continue;
      const mAns = ln.match(/^(?:\*\*)?(?:答案|参考答案|正确答案|Answer)(?:\*\*)?\s*[:：]\s*(.*)$/i);
      if (mAns) { answer = mAns[1].trim(); continue; }
      const mExp = ln.match(/^(?:\*\*)?(?:解析|解答|分析|Explanation)(?:\*\*)?\s*[:：]\s*(.*)$/i);
      if (mExp) { explanation = mExp[1].trim(); continue; }
      const mOpt = ln.match(/^(?:[-*]\s*)?[(（]?([A-Ha-h])[)）]?[.．、:：)）]\s*(.+)$/);
      if (mOpt) { options.push(`${mOpt[1].toUpperCase()}. ${mOpt[2].trim()}`); continue; }
      stemLines.push(ln.replace(/^#{1,3}\s+/, '').replace(/^\d+[.．、)）]\s*/, ''));
    }
    const stem = stemLines.join('\n').trim();
    if (!stem) continue;
    const isJudge = !options.length && /^(?:对|错|正确|错误|true|false|t|f|√|×)$/i.test(answer);
    const isNum = !options.length && answer && /^[-+]?\d+(?:\.\d+)?(?:\/\d+)?$/.test(answer.replace(/\s+/g, ''));
    const qtype = options.length ? (/^[A-Ha-h]{2,}$/.test(answer.replace(/[^A-Za-z]/g, '')) ? 'multi' : 'choice') : isJudge ? 'judge' : isNum ? 'numeric' : /_{2,}|（\s*）|\(\s*\)/.test(stem) ? 'blank' : 'short';
    out.push({ stem, qtype, options, answer, explanation, difficulty: 0.5 });
  }
  return out;
}

export function gradeLocalRuleQuestion(q, givenRaw = '') {
  const qtype = String(q?.qtype || (q?.options?.length ? 'choice' : 'short')).toLowerCase();
  const expected = String(q?.answer || '').trim();
  const given = String(givenRaw || '').trim();
  const norm = (s) => String(s || '').toLowerCase().replace(/[\s。．.,，;；:：!！?？'"“”‘’`]+/g, '');
  if (qtype === 'choice' || qtype === 'multi') {
    const toLetters = (s) => Array.from(new Set(String(s || '').toUpperCase().replace(/[^A-H]/g, '').split(''))).sort().join('');
    const expL = toLetters(expected) || expected.trim().toUpperCase().slice(0, 1);
    const gotL = toLetters(given);
    const ok = Boolean(expL && gotL && expL === gotL);
    return { decided: true, correct: ok, score: ok ? 1 : 0, expected: expL || expected, feedback: ok ? '回答正确' : `正确答案为 ${expL || expected}`, cause: ok ? '' : '概念不清' };
  }
  if (qtype === 'judge') {
    const tSet = new Set(['对', '正确', 'true', 't', '1', 'yes', '✓', '√', '是']);
    const fSet = new Set(['错', '错误', 'false', 'f', '0', 'no', '×', '✗', '否']);
    const eVal = tSet.has(norm(expected)) ? true : fSet.has(norm(expected)) ? false : null;
    const gVal = tSet.has(norm(given)) ? true : fSet.has(norm(given)) ? false : null;
    if (eVal !== null && gVal !== null) {
      const ok = eVal === gVal;
      return { decided: true, correct: ok, score: ok ? 1 : 0, expected: eVal ? '正确' : '错误', feedback: ok ? '回答正确' : `正确答案为 ${eVal ? '正确' : '错误'}`, cause: ok ? '' : '概念不清' };
    }
  }
  if (qtype === 'numeric' || qtype === 'blank') {
    const eNorm = norm(expected);
    const gNorm = norm(given);
    if (eNorm && gNorm === eNorm) {
      return { decided: true, correct: true, score: 1, expected, feedback: '回答正确', cause: '' };
    }
    const numA = Number(given.replace(/\s+/g, ''));
    const numB = Number(expected.replace(/\s+/g, ''));
    if (Number.isFinite(numA) && Number.isFinite(numB) && Math.abs(numA - numB) <= 1e-6 * Math.max(1, Math.abs(numB))) {
      return { decided: true, correct: true, score: 1, expected, feedback: '回答正确（数值等价）', cause: '' };
    }
    if (qtype === 'numeric') {
      return { decided: true, correct: false, score: 0, expected, feedback: `正确答案为 ${expected}`, cause: '计算失误' };
    }
  }
  return { decided: false, correct: false, score: 0, expected, feedback: '', cause: '' };
}

function _isWatermarkHost(url) {
  try {
    const raw = String(url || '');
    if (/x-oss-process=image\/watermark/i.test(raw)) return true;
    const host = new URL(raw).hostname.toLowerCase();
    return _VISUAL_WATERMARK_HOSTS.some((wm) => host === wm || host.endsWith('.' + wm));
  } catch {
    return true;
  }
}

function _extractVisualAnchors(qNorm, enNorm) {
  const specific = new Set();
  const broad = new Set();

  const enSource = `${String(enNorm || '')} ${String(qNorm || '')}`;
  const enMatches = enSource.match(/[a-z0-9][a-z0-9+_-]{1,}/gi) || [];
  for (const rawTok of enMatches) {
    const tok = rawTok.toLowerCase();
    if (!_VISUAL_EN_STOPWORDS.has(tok) && tok.length >= 2) {
      specific.add(tok);
    }
    if (tok.includes('-') || tok.includes('_')) {
      for (const part of tok.split(/[-_]+/)) {
        if (part.length >= 3 && !_VISUAL_EN_STOPWORDS.has(part)) specific.add(part);
      }
    }
  }

  const cjkCleaned = String(qNorm || '').replace(_VISUAL_CJK_MODIFIER_RE, ' ');
  const cjkSegs = cjkCleaned.match(/[\u4e00-\u9fff]{2,}/g) || [];
  for (const seg of cjkSegs) {
    if (_VISUAL_BROAD_CJK_TOKENS.has(seg)) {
      broad.add(seg);
    } else {
      specific.add(seg);
    }
    if (seg.length >= 4) {
      for (let i = 0; i <= seg.length - 2; i += 2) {
        const bi = seg.slice(i, i + 2);
        if (bi.length === 2) {
          if (_VISUAL_BROAD_CJK_TOKENS.has(bi)) broad.add(bi);
          else specific.add(bi);
        }
      }
      if (seg.length % 2 === 1) {
        const tail = seg.slice(seg.length - 2);
        if (_VISUAL_BROAD_CJK_TOKENS.has(tail)) broad.add(tail);
        else specific.add(tail);
      }
      for (let i = 0; i <= seg.length - 3; i += 1) {
        const tri = seg.slice(i, i + 3);
        if (tri.length === 3 && !_VISUAL_BROAD_CJK_TOKENS.has(tri)) specific.add(tri);
      }
    }
  }

  return {
    core: specific.size > 0 ? [...specific] : [...broad],
    bonus: specific.size > 0 ? [...broad] : [],
  };
}

export function _scoreDirectVisualRelevance(cand, qNorm = '', enNorm = '') {
  const { core, bonus } = _extractVisualAnchors(qNorm, enNorm);
  if (!core.length) return 0;

  let decodedFilename = '';
  try {
    const uObj = new URL(String(cand?.url || ''));
    const tail = uObj.pathname.split('/').pop() || '';
    decodedFilename = decodeURIComponent(tail);
  } catch {
    decodedFilename = '';
  }

  const hay = `${String(cand?.title || '')} ${String(cand?.caption || '')} ${decodedFilename}`
    .replace(/[_-]+/g, ' ')
    .toLowerCase();
  if (!hay.trim()) return 0;

  let coreHits = 0;
  let score = 0;
  for (const tok of core) {
    if (!tok) continue;
    const isAscii = /^[a-z0-9+]+$/i.test(tok);
    let matched = false;
    if (isAscii && tok.length <= 3) {
      const escaped = tok.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      matched = new RegExp(`(?:^|[^a-z0-9])${escaped}(?:$|[^a-z0-9])`, 'i').test(hay);
    } else {
      matched = hay.includes(tok);
    }
    if (matched) {
      coreHits += 1;
      score += tok.length >= 4 ? 5 : tok.length === 3 ? 4 : 3;
    }
  }

  if (coreHits === 0) return 0;

  for (const tok of bonus) {
    if (tok && hay.includes(tok)) score += 1;
  }

  const src = String(cand?.source || '').toLowerCase();
  if (src.includes('wiki')) score += 2;
  if (/\.(?:svg|gif)(?:[?#]|$)/i.test(String(cand?.url || ''))) score += 1;
  return score;
}

export async function searchDirectVisualExamples(query, { enQuery = '', limit = 2 } = {}) {
  const qNorm = String(query || '').replace(/\s+/g, ' ').trim().slice(0, 120);
  const enNorm = String(enQuery || '').replace(/\s+/g, ' ').trim().slice(0, 120);
  const lim = Math.max(1, Math.min(3, Number(limit) || 2));
  if (!qNorm && !enNorm) return { ok: false, offline: false, items: [], fallback_hint: '未提供检索词，请改用 stepboard / plot / mermaid。' };
  if (loadLocalPrivacyPrefs().airgapped_offline) {
    return { ok: false, offline: true, items: [], fallback_hint: '当前处于纯断网隐私模式，请改用 stepboard / plot / mermaid。' };
  }
  const cacheKey = `${qNorm.toLowerCase()}|${enNorm.toLowerCase()}|${lim}`;
  const cached = _directVisualQueryCache.get(cacheKey);
  if (cached && Date.now() - cached.ts < 600000) return cached.res;

  const candidates = [];
  const seen = new Set();
  const pushCandidate = (cand) => {
    const u = String(cand?.url || '').trim();
    if (!u || !u.startsWith('https://') || seen.has(u)) return false;
    if (_VISUAL_JUNK_RE.test(u) || _VISUAL_JUNK_RE.test(String(cand.title || ''))) return false;
    if (_isWatermarkHost(u)) return false;
    const score = _scoreDirectVisualRelevance(cand, qNorm, enNorm);
    if (score <= 0) return false;
    seen.add(u);
    candidates.push({
      url: u,
      title: String(cand.title || qNorm || enNorm || '事例实图').slice(0, 80),
      caption: String(cand.caption || cand.title || qNorm).slice(0, 160),
      source: String(cand.source || 'Wikimedia Commons'),
      source_url: String(cand.source_url || u),
      license: String(cand.license || 'CC / Open'),
      _score: score,
    });
    return true;
  };

  const fetchWiki = async (host, term) => {
    if (!term) return { reachable: true };
    const url = `https://${host}/w/api.php?action=query&generator=search&gsrsearch=${encodeURIComponent(term)}&gsrlimit=5&prop=pageimages|info&piprop=thumbnail|original&pithumbsize=960&inprop=url&format=json&origin=*`;
    try {
      const resp = await nativeSafeFetch({ url, method: 'GET', headers: { Accept: 'application/json' }, timeoutMs: 2400 });
      if (!resp?.ok || !resp.text) return { reachable: Boolean(resp && Number(resp.status || 0) > 0) };
      const data = JSON.parse(resp.text);
      const pages = Object.values(data?.query?.pages || {});
      for (const p of pages) {
        const imgUrl = p?.thumbnail?.source || p?.original?.source || '';
        const w = Number(p?.thumbnail?.width || p?.original?.width || 0);
        if (!imgUrl || (w > 0 && w < 160)) continue;
        pushCandidate({
          url: imgUrl,
          title: String(p?.title || '').trim(),
          caption: String(p?.title || '').trim(),
          source: host.startsWith('zh.') ? '维基百科 (ZH)' : 'Wikipedia (EN)',
          source_url: p?.fullurl || `https://${host}/wiki/${encodeURIComponent(p?.title || term)}`,
          license: 'Wikimedia / CC',
        });
      }
      return { reachable: true };
    } catch {
      return { reachable: false };
    }
  };

  const fetchCommons = async (term) => {
    if (!term) return { reachable: true };
    const url = `https://commons.wikimedia.org/w/api.php?action=query&generator=search&gsrnamespace=6&gsrsearch=${encodeURIComponent(term)}&gsrlimit=8&prop=imageinfo&iiprop=url|size|mime|extmetadata&iiurlwidth=960&format=json&origin=*`;
    try {
      const resp = await nativeSafeFetch({ url, method: 'GET', headers: { Accept: 'application/json' }, timeoutMs: 2400 });
      if (!resp?.ok || !resp.text) return { reachable: Boolean(resp && Number(resp.status || 0) > 0) };
      const data = JSON.parse(resp.text);
      const pages = Object.values(data?.query?.pages || {});
      for (const p of pages) {
        const info = Array.isArray(p?.imageinfo) ? p.imageinfo[0] : null;
        if (!info) continue;
        const mime = String(info.mime || '').toLowerCase();
        if (!/image\/(?:jpeg|png|webp|gif|svg\+xml)/.test(mime)) continue;
        const isAnimatedGif = mime === 'image/gif' && Number(info.size || 0) > 0 && Number(info.size || 0) <= 4 * 1024 * 1024;
        const imgUrl = isAnimatedGif ? info.url || info.thumburl || '' : info.thumburl || info.url || '';
        if (!imgUrl) continue;
        const desc = String(info.extmetadata?.ImageDescription?.value || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
        const lic = String(info.extmetadata?.LicenseShortName?.value || 'Wikimedia Commons').trim();
        const cleanTitle = String(p?.title || '').replace(/^File:/i, '').replace(/\.[^.]+$/, '').replace(/_/g, ' ').trim();
        pushCandidate({
          url: imgUrl,
          title: cleanTitle,
          caption: desc.slice(0, 140) || cleanTitle,
          source: 'Wikimedia Commons',
          source_url: info.descriptionurl || imgUrl,
          license: lic,
        });
      }
      return { reachable: true };
    } catch {
      return { reachable: false };
    }
  };

  const fetchBaiduImageFallback = async (term) => {
    if (!term) return;
    const url = `https://image.baidu.com/search/acjson?tn=resultjson_com&ipn=rj&ct=201326592&fp=result&word=${encodeURIComponent(term)}&pn=0&rn=10`;
    try {
      const resp = await nativeSafeFetch({
        url,
        method: 'GET',
        headers: {
          Accept: 'application/json',
          'Accept-Language': 'zh-CN,zh;q=0.9',
          Referer: 'https://image.baidu.com/',
        },
        timeoutMs: 2600,
      });
      if (!resp?.ok || !resp.text) return;
      let data = null;
      try {
        data = JSON.parse(resp.text);
      } catch {
        data = JSON.parse(resp.text.replace(/\\'/g, "'"));
      }
      const rows = Array.isArray(data?.data) ? data.data : [];
      for (const row of rows) {
        if (!row || typeof row !== 'object') continue;
        const rawCandidate = String(row.middleURL || row.thumbURL || '').trim();
        const imgUrl = rawCandidate.startsWith('https://')
          ? rawCandidate
          : rawCandidate.startsWith('http://') && /(?:baidu\.com|bdimg\.com)/i.test(rawCandidate)
          ? rawCandidate.replace(/^http:\/\//i, 'https://')
          : '';
        if (!imgUrl.startsWith('https://')) continue;
        if (!/\.(?:jpg|jpeg|png|webp|gif)(?:[?#]|$)/i.test(imgUrl) && !/(?:baidu\.com|bdimg\.com)/i.test(imgUrl)) continue;
        const w = Number(row.width || 0);
        const h = Number(row.height || 0);
        if (w > 0 && h > 0) {
          if (w < 220 || h < 160) continue;
          const ar = w / h;
          if (ar < 0.22 || ar > 4.5) continue;
        }
        const titleTxt = String(row.fromPageTitleEnc || row.fromPageTitle || '')
          .replace(/<[^>]+>/g, ' ')
          .replace(/\s+/g, ' ')
          .trim();
        const pageUrl = String(row.fromURLHost || '').trim();
        pushCandidate({
          url: imgUrl,
          title: titleTxt,
          caption: titleTxt,
          source: '百度公开科普图库',
          source_url: pageUrl ? `https://${pageUrl.replace(/^https?:\/\//i, '')}` : imgUrl,
          license: '公开检索参考',
        });
      }
    } catch {}
  };

  const fetchBingCnFallback = async (term) => {
    if (!term) return;
    const url = `https://cn.bing.com/images/async?q=${encodeURIComponent(term)}&first=1&count=8&mmasync=1`;
    try {
      const resp = await nativeSafeFetch({
        url,
        method: 'GET',
        headers: {
          Accept: 'text/html,application/xhtml+xml',
          'Accept-Language': 'zh-CN,zh;q=0.9',
        },
        timeoutMs: 2600,
      });
      if (!resp?.ok || !resp.text) return;
      const mRe = /\bm="([^"]+)"/g;
      let match;
      while ((match = mRe.exec(resp.text)) !== null) {
        try {
          const decoded = match[1].replace(/&quot;/g, '"').replace(/&amp;/g, '&').replace(/&#39;/g, "'");
          const obj = JSON.parse(decoded);
          const murl = String(obj?.murl || '').trim();
          if (!murl.startsWith('https://')) continue;
          if (!/\.(?:jpg|jpeg|png|webp|gif)(?:[?#]|$)/i.test(murl) && !/bing\.net|wikimedia\.org|baike\.com|bdimg\.com|zhimg\.com/i.test(murl)) continue;
          pushCandidate({
            url: murl,
            title: String(obj?.t || '').replace(/<[^>]+>/g, '').trim(),
            caption: String(obj?.desc || obj?.t || '').replace(/<[^>]+>/g, '').trim(),
            source: 'Bing 公开科普检索',
            source_url: String(obj?.purl || murl).startsWith('https://') ? obj.purl : murl,
            license: '公开检索参考',
          });
        } catch {}
      }
    } catch {}
  };

  const hasCjk = /[\u4e00-\u9fff]/.test(qNorm);
  const enTerm = enNorm || (!hasCjk ? qNorm : '');

  const wikiEligible = Date.now() >= _wikiUnreachableUntil;
  const wikiTasks = [];
  if (wikiEligible) {
    if (hasCjk) wikiTasks.push(fetchWiki('zh.wikipedia.org', qNorm));
    if (enTerm) wikiTasks.push(fetchWiki('en.wikipedia.org', enTerm));
    wikiTasks.push(fetchCommons(enNorm || qNorm));
  }

  // 中文检索与国内网络环境下并行拉起百度科普图兜底，避免傻等不可达的维基超时 4 秒后再串行补查
  const parallelTasks = [...wikiTasks];
  const runBaiduParallel = hasCjk;
  if (runBaiduParallel) {
    parallelTasks.push(fetchBaiduImageFallback(qNorm || enNorm));
  }
  if (parallelTasks.length) {
    const settled = await Promise.allSettled(parallelTasks);
    if (wikiEligible && wikiTasks.length > 0) {
      const wikiSettled = settled.slice(0, wikiTasks.length);
      const anyReachable = wikiSettled.some((s) => s.status === 'fulfilled' && s.value?.reachable);
      if (!anyReachable) {
        _wikiUnreachableUntil = Date.now() + 5 * 60 * 1000;
      } else {
        _wikiUnreachableUntil = 0;
      }
    }
  }

  if (!runBaiduParallel && candidates.length < lim) {
    await fetchBaiduImageFallback(qNorm || enNorm);
  }
  if (!candidates.length) {
    await fetchBingCnFallback(enNorm || qNorm);
  }

  candidates.sort((a, b) => Number(b._score || 0) - Number(a._score || 0));
  const finalItems = candidates.slice(0, lim).map(({ _score, ...clean }) => {
    registerVerifiedDirectFigureUrl(clean.url);
    return clean;
  });

  const res = finalItems.length
    ? { ok: true, offline: false, items: finalItems, fallback_hint: '' }
    : { ok: false, offline: false, items: [], fallback_hint: '未检索到匹配实图，请直接输出 ```stepboard 分步白板、```plot 或 ```mermaid 直观展示，切勿编造图片链接。' };
  _directVisualQueryCache.set(cacheKey, { ts: Date.now(), res });
  if (_directVisualQueryCache.size > 48) {
    const oldest = _directVisualQueryCache.keys().next().value;
    if (oldest) _directVisualQueryCache.delete(oldest);
  }
  return res;
}

export function buildDirectTeachingStyleSection(tsPrefs = null, { uiLang = getUiLang(), mode = 'chat' } = {}) {
  const ts = tsPrefs && typeof tsPrefs === 'object' ? tsPrefs : loadLocalTeachingStylePrefs();
  const base = String(ts.base_style || 'guided').toLowerCase();
  const warmth = String(ts.warmth || 'default').toLowerCase();
  const guidance = String(ts.guidance || 'default').toLowerCase();
  const structure = String(ts.structure || 'default').toLowerCase();
  const visEx = String(ts.visual_examples || 'default').toLowerCase();
  const visDensity = String(ts.visual_density || 'auto').toLowerCase();
  const stepboardOn = ts.stepboard_enabled !== false;
  const figureOn = ts.figure_cards_enabled !== false;
  const customInstr = String(ts.custom_instructions || '').trim().slice(0, 4000);
  const isInquiry = ['tutor', 'feynman', 'quiz'].includes(String(mode || '').toLowerCase());

  if (
    base === 'guided' &&
    warmth === 'default' &&
    guidance === 'default' &&
    structure === 'default' &&
    visEx === 'default' &&
    visDensity === 'auto' &&
    stepboardOn &&
    figureOn &&
    !customInstr
  ) {
    return '';
  }

  if (uiLang === 'en') {
    const lines = [
      '## Personal Teaching Style Overrides (HIGH PRIORITY — except for factual accuracy, safety guardrails, and active mode boundaries, these preferences and <user_custom_instructions> OVERRIDE the default tutor tone, paragraph style, and visual habits whenever they conflict)',
    ];
    const baseMap = {
      guided: 'Base tone: Gentle & Guided — build intuition first and guide step by step.',
      direct: isInquiry
        ? 'Base tone: Direct & Crisp — ZERO pleasantries or warm-up filler; deliver razor-sharp hints/questions immediately while preserving active mode pacing.'
        : 'Base tone: Direct & High-Efficiency — ZERO greeting or warm-up filler; open Sentence 1 directly with the core conclusion, key formula, and steps.',
      rigorous: 'Base tone: Rigorous & Academic — open with exact definitions, domains, preconditions, formal derivation, and boundary counterexamples; stay strictly precise.',
      encouraging: 'Base tone: Warm & Encouraging — warmly affirm concrete progress and break hard steps down gently.',
    };
    if (baseMap[base]) lines.push(`- ${baseMap[base]}`);
    if (warmth === 'less') lines.push('- Warmth (LOW): Zero small talk or emotional padding; stay calm, concise, and strictly matter-of-fact from the very first word.');
    else if (warmth === 'more') lines.push('- Warmth (HIGH): Use genuinely warm, supportive phrasing and explicitly encourage specific insights the learner gets right.');
    if (guidance === 'less') {
      lines.push(isInquiry ? '- Guidance (LOW): Give sharper clues quickly without stalling, while still respecting mode turn boundaries.' : '- Guidance (LOW): Explain directly and completely in one pass; do NOT hold back the answer behind extra follow-up questions.');
    } else if (guidance === 'more') {
      lines.push('- Guidance (HIGH): Even in free chat, anchor to prior intuition and pose 1 concrete heuristic question so the learner deduces the next step BEFORE revealing the entire final answer.');
    }
    if (structure === 'less') lines.push('- Structure (PROSE ONLY): Use cohesive, flowing natural paragraphs ONLY — DO NOT use Markdown headings (###) or bulleted/numbered lists.');
    else if (structure === 'more') lines.push('- Structure (HIGH): ALWAYS organize the explanation with clear `###` subheadings, concise comparison tables, and numbered steps.');
    if (visEx === 'less' || visDensity === 'minimal') {
      lines.push('- Visual density (MINIMAL / TEXT-ONLY): Output ZERO ```figure cards, ZERO ```stepboard whiteboards, and ZERO ```plot / ```mermaid blocks; use clean text and formulas only.');
    } else if (visEx === 'more' || visDensity === 'rich') {
      lines.push(
        '- Visual density (RICH): Proactively pair explanations with concrete real-world engineering examples' +
          (stepboardOn ? ', interactive ```stepboard SVG whiteboards' : '') +
          (figureOn ? ', real ```figure cards via search_visual_example' : '') +
          ', and parameterized ```plot curves (never ASCII art).'
      );
    }
    if (!stepboardOn) lines.push('- Stepboard DISABLED: NEVER output ```stepboard blocks.');
    if (!figureOn) lines.push('- Figure cards DISABLED: NEVER call search_visual_example or output ```figure blocks.');
    if (customInstr) lines.push(`- Strictly fulfill EVERY requirement inside <user_custom_instructions>:\n<user_custom_instructions>\n${customInstr}\n</user_custom_instructions>`);
    return lines.join('\n');
  }

  const lines = [
    '## 个性化教学风格高优先级覆盖指令（除事实准确性、安全底线与当前场景模式边界外，本节风格配置与 `<user_custom_instructions>` 优先级高于默认导师口吻、默认段式表达与默认图解习惯，冲突时一律以本节为准）',
  ];
  const baseMapZh = {
    guided: '基础基调：温和引导——先连直觉与旧知，再顺着思路循序展开。',
    direct: isInquiry
      ? '基础基调：直奔重点高效——零寒暄、零客套铺垫，第一句直接给出尖锐提示或核心追问。'
      : '基础基调：直奔重点高效——零寒暄开场，第一句直接给出核心结论、关键公式与步骤，绝不绕弯铺垫。',
    rigorous: '基础基调：严谨学术——先写清精确定义、定义域与成立前提，再逐步严密推导并给出边界反例，措辞冷静克制精准。',
    encouraging: '基础基调：耐心鼓励——温和拆解难点，真诚具体地肯定学习者做对的每一步，降低畏难情绪。',
  };
  if (baseMapZh[base]) lines.push(`- ${baseMapZh[base]}`);
  if (warmth === 'less') lines.push('- 语气温度（更克制）：零寒暄、零情绪客套，首句直入正题，全程冷静客观简洁。');
  else if (warmth === 'more') lines.push('- 语气温度（更温暖）：语气亲切有温度，在关键节点给出真诚具体的鼓励。');
  if (guidance === 'less') {
    lines.push(
      isInquiry
        ? '- 启发引导度（直截了当）：提问直击要害，卡壳时更快给关键线索，但仍坚持单步互动不剧透终答。'
        : '- 启发引导度（直接讲透）：不要卖关子或用反问拖慢节奏，直接一次把完整推导、例题与结论讲清。'
    );
  } else if (guidance === 'more') {
    lines.push('- 启发引导度（深度启发）：即使在自由对话中，也先用一句话锚定旧知，再抛 1 个具体好答的小步启发问题让学习者先推一步，绝不一口气倒完全部终答。');
  }
  if (structure === 'less') lines.push('- 排版结构（纯连贯段落）：严禁使用多级标题（###）与无序/有序列表，全文只用自然连贯的段落娓娓道来。');
  else if (structure === 'more') lines.push('- 排版结构（强结构化）：必须使用清晰的 `###` 小标题、编号步骤或对比表格分层呈现，一目了然便于复盘。');
  if (visEx === 'less' || visDensity === 'minimal') {
    lines.push('- 图解与事例密度（精简纯文字）：本轮严格输出 0 张 ```figure 实图、0 个 ```stepboard 白板、0 个 ```plot / ```mermaid 图块，仅用纯净文字与公式讲清。');
  } else if (visEx === 'more' || visDensity === 'rich') {
    lines.push(
      '- 图解与事例密度（每讲必配）：主动配合具体工程或生活事例讲解' +
        (stepboardOn ? '，空间结构、时间轴或原理演化优先输出闭合 ```stepboard 互动白板' : '') +
        (figureOn ? '，实物装置、电路、生物或经典图主动调 `search_visual_example` 配 ```figure 实图卡' : '') +
        '，参数关系优先配带 `params` 滑块的 ```plot 互动图（严禁画 ASCII 字符图）。'
    );
  }
  if (!stepboardOn) lines.push('- 分步白板已关闭：本轮严禁输出任何 ```stepboard 代码块。');
  if (!figureOn) lines.push('- 真实事例图片卡已关闭：本轮严禁调用 `search_visual_example` 或输出任何 ```figure 代码块。');
  if (customInstr) lines.push(`- 必须逐条严格兑现下方用户自定义指令：\n<user_custom_instructions>\n${customInstr}\n</user_custom_instructions>`);
  return lines.join('\n');
}

const _VISUAL_CUE_RE = /(白板|边讲边画|分步图|画一张|画个图|画张图|画图|你的图|配图|给图|来张图|图和实例|示意图|图示|图解|时间轴|发展史|结构图|原理图|装置|剖面|实物|长什么样|照片|stepboard|whiteboard|diagram|timeline|visual|apparatus|circuit|anatomy|図解|ホワイトボード)/i;

export function resolveDirectActiveSkills(pinnedSkills = [], userContent = '', tsPrefs = null, quickToggles = null) {
  const ts = tsPrefs && typeof tsPrefs === 'object' ? tsPrefs : loadLocalTeachingStylePrefs();
  const pinSet = new Set(Array.isArray(pinnedSkills) ? pinnedSkills : []);
  const q = String(userContent || '');
  const suppressVisual = ts.visual_density === 'minimal' || ts.stepboard_enabled === false;
  const explicitCue = _VISUAL_CUE_RE.test(q);
  const pureCodeSql = _DIRECT_PURE_CODE_SQL_RE.test(q) && !explicitCue;
  const wantVisual =
    !suppressVisual &&
    (pinSet.has('visual') ||
      explicitCue ||
      (!pureCodeSql && (Boolean(quickToggles?.visual_examples) || ts.visual_density === 'rich' || ts.visual_examples === 'more')));
  if (wantVisual) {
    pinSet.add('visual');
  } else if (suppressVisual) {
    pinSet.delete('visual');
  }

  const customList = loadLocalSkillsOffline().filter((s) => s && s.enabled !== 0 && s.enabled !== false);
  const activeCustom = [];
  for (const cs of customList) {
    const isPinned = pinSet.has(cs.id);
    let triggered = false;
    const rawTrig = String(cs.trigger || '').trim();
    if (!isPinned && rawTrig && q) {
      try {
        const re = new RegExp(rawTrig, 'i');
        triggered = re.test(q);
      } catch {
        triggered = rawTrig.split(/[|｜,，、\s]+/).filter(Boolean).some((kw) => q.toLowerCase().includes(kw.toLowerCase()));
      }
    }
    if (isPinned || triggered) {
      activeCustom.push({
        ...cs,
        instructions: cs.instructions || cs.prompt || cs.description || '',
      });
    }
  }
  const builtins = DIRECT_BUILTIN_SKILLS.filter((s) => pinSet.has(s.id));
  const byId = new Map();
  for (const s of builtins) byId.set(s.id, s);
  for (const s of activeCustom) byId.set(s.id, s);
  return [...byId.values()];
}

function extractDirectVisualContinuity(historyMessages = [], uiLang = getUiLang()) {
  const out = [];
  const fallbackTitle = uiLang === 'en' ? 'Previous Whiteboard' : uiLang === 'ja' ? '前回の白板' : '前序白板';
  const sep = uiLang === 'en' ? ': ' : '：';
  for (let i = historyMessages.length - 1; i >= 0 && out.length < 3; i--) {
    const m = historyMessages[i];
    if (!m || m.role !== 'assistant' || !m.content) continue;
    const re = /```(?:stepboard|whiteboard)[ \t]*\r?\n([\s\S]*?)```/gi;
    let match;
    while ((match = re.exec(m.content)) !== null) {
      const body = match[1] || '';
      const tm = body.match(/(?:^|\n)\s*title\s*[:：]\s*([^\n]+)/i);
      const am = body.match(/(?:^|\n)\s*alt\s*[:：]\s*([^\n]+)/i);
      const t = tm ? tm[1].trim() : '';
      const a = am ? am[1].trim() : '';
      if (t || a) out.push(`- ${t || fallbackTitle}${a ? `${sep}${a}` : ''}`);
      if (out.length >= 3) break;
    }
  }
  return out.reverse();
}

export function buildDirectPromptParts({
  session,
  tutorName = 'AI 导师',
  rules = [],
  ragSnippets = [],
  logicChain = null,
  effort = 'low',
  activeSkills = [],
  visualContinuity = [],
  teachingStyle = null,
  memoryMarkdown = '',
  quickToggles = null,
  visualCandidates = [],
  canSearchImages = false,
}) {
  const uiLang = getUiLang();
  const mode = session?.mode || 'chat';
  const ts = teachingStyle && typeof teachingStyle === 'object' ? teachingStyle : loadLocalTeachingStylePrefs();
  const activeRules = filterLocalLearnRulesForSession(rules, session);
  const activeNodes = logicChain?.nodes?.filter((n) => n.stage !== 'session_branch').slice(-5) || [];
  const convSummary = String(session?.summary || session?.meta?.carried_summary || '').trim().slice(0, 1200);
  const memText =
    ts.reference_saved_memories !== false
      ? String(memoryMarkdown || loadLocalMemoryArchive().markdown || '').trim().slice(0, 2400)
      : '';
  const tsBlock = buildDirectTeachingStyleSection(ts, { uiLang, mode });
  const dynamicParts = [];
  if (activeNodes.length) {
    dynamicParts.push(
      uiLang === 'en'
        ? `Established concept path: ${activeNodes.map((n) => n.title).join(' -> ')}`
        : uiLang === 'ja'
        ? `これまでの論理パス: ${activeNodes.map((n) => n.title).join(' -> ')}`
        : `当前对话已建立的知识逻辑脉络：${activeNodes.map((n) => n.title).join(' → ')}`
    );
  }
  if (ragSnippets.length) {
    dynamicParts.push(
      uiLang === 'en'
        ? `Local reference excerpts:\n${ragSnippets.join('\n')}`
        : uiLang === 'ja'
        ? `参照ノート・資料:\n${ragSnippets.join('\n')}`
        : `可参考的本地学习笔记与资料片段：\n${ragSnippets.join('\n')}`
    );
  }
  if (quickToggles && (quickToggles.guided_learning || quickToggles.visual_examples)) {
    const qtLines = [];
    if (quickToggles.guided_learning) {
      qtLines.push(
        uiLang === 'en'
          ? '- Guided Learning ON: Do not dump the full final answer upfront; activate prior intuition and ask one reachable step question.'
          : '- 本轮开启“引导学”开关：先激活旧知，抛 1 个具体好答的小步启发问题，不直接一次性剧透最终答案。'
      );
    }
    if (quickToggles.visual_examples) {
      qtLines.push(
        uiLang === 'en'
          ? '- Visual Examples ON: Proactively include a real ```figure card (via search_visual_example), interactive ```stepboard whiteboard, or parameterized ```plot curve.'
          : '- 本轮开启“配事例图”开关：优先调用 `search_visual_example` 配真实 ```figure 实图卡，并按需配闭合 ```stepboard 互动白板或带 `params` 滑块的 ```plot 函数图。'
      );
    }
    if (qtLines.length) dynamicParts.push(`<quick_toggles>\n${qtLines.join('\n')}\n</quick_toggles>`);
  }
  if (Array.isArray(visualCandidates) && visualCandidates.length && ts.figure_cards_enabled !== false && ts.visual_density !== 'minimal') {
    const vcLines = visualCandidates.slice(0, 3).map((it, idx) =>
      `${idx + 1}. url="${it.url}" | title="${it.title}" | source="${it.source}" | source_url="${it.source_url}"`
    );
    dynamicParts.push(
      `<visual_candidates>\n已提前为你检索并核验以下真实科普图片（如与当前讲解贴合，可直接用于三行 \`\`\`figure JSON 卡的 url 字段；严禁编造其他外部链接）：\n${vcLines.join('\n')}\n</visual_candidates>`
    );
  }
  if (Array.isArray(activeSkills) && activeSkills.length) {
    const skLines = activeSkills.map((sk) => {
      const skName =
        uiLang === 'en'
          ? sk.name_en || sk.name
          : uiLang === 'ja'
          ? sk.name_ja || sk.name
          : sk.name;
      const instr =
        uiLang === 'en'
          ? sk.instructions_en || sk.instructions
          : uiLang === 'ja'
          ? sk.instructions_ja || sk.instructions
          : sk.instructions;
      return `### ${skName}\n${instr}`;
    });
    dynamicParts.push(
      uiLang === 'en'
        ? `Active turn skills (follow directly for this turn):\n${skLines.join('\n\n')}`
        : uiLang === 'ja'
        ? `このターンで有効なスキル（直接ルールに従って回答）:\n${skLines.join('\n\n')}`
        : `本轮已启用专项技能（请直接按规则执行）：\n${skLines.join('\n\n')}`
    );
    if (Array.isArray(visualContinuity) && visualContinuity.length && activeSkills.some((s) => s.id === 'visual')) {
      const vcHeader =
        uiLang === 'en'
          ? 'Previous whiteboard scenes in this chat (reuse the same visual layout and metaphor if continuing the topic):'
          : uiLang === 'ja'
          ? 'この会話で以前描いた白板シーン（話題が続く場合は同じ図解レイアウトと比喩を継続してください）：'
          : '此前本会话画过的白板场景（如话题延续，请优先沿用同一套画面与比喻）：';
      dynamicParts.push(
        `<visual_continuity>\n${vcHeader}\n${visualContinuity.join('\n')}\n</visual_continuity>`
      );
    }
  }
  const dynamicContext = dynamicParts.length ? `<turn_context>\n${dynamicParts.join('\n')}\n</turn_context>` : '';
  const tsBlockSuffix = tsBlock ? `\n\n${tsBlock}` : '';
  const memBlockSuffix = memText ? `\n\n<learner_memory>\n${memText}\n</learner_memory>` : '';

  const buildVisualToolkitZh = () => {
    const parts = [
      '交互可视化与随堂练习规范（严禁在普通代码块里用字符画 ASCII 流程图、结构图或时间轴）：',
      '- 随堂测验 ```quiz（出题时**必须**输出唯一一张规范三行单行合法 JSON 交互卡，**严禁**退化成纯文本选择题糊正文）：选择题 `{"question":"题干","options":["选项内容1","选项内容2","选项内容3","选项内容4"],"answer":0,"explanation":"解析","concept":"概念"}`（`answer` 必须为 0 起始整数 0=A/1=B/2=C/3=D；`options` 不带 `A. ` 前缀；JSON 字符串内所有 LaTeX 反斜杠必须双写如 `\\\\frac`/`\\\\times`/`\\\\log`，引语用中文弯引号“”或 `\\"` 严禁出现未转义英文双引号）；填空或简答题省 `options` 改用 `"answer_text":"标准答案"`。',
    ];
    if (ts.visual_density !== 'minimal') {
      if (ts.stepboard_enabled !== false) {
        parts.push(
          '- 分步互动白板 ```stepboard（讲物理装置、历史时间轴、电路/硬件结构、算法状态演变或空间对比时**主动使用**，绝不画 ASCII 字符图）：前 3 行写 `title:` / `alt:` / `steps: 步骤1 | 步骤2 | 步骤3`，第 4 行起直接写闭合原始 `<svg viewBox="0 0 650 380">...</svg>`（绝不包 JSON，只用 `var(--ink)`/`var(--ink-2)`/`var(--rule)`/`var(--paper)`/`var(--accent)`/`var(--accent-soft)`/`var(--marker)`/`var(--ok)`/`var(--r-contrast)`，独立行 ``` 闭合）。'
        );
      }
      parts.push(
        '- 可调参数函数图 ```plot（三行单行 JSON）：`{"title":"标题","x":[0,10],"y":[0,10],"functions":[{"fn":"a*x","label":"y=ax"}],"params":{"a":{"min":0.5,"max":3,"value":1,"step":0.1}}}`；关系/流程图可用 ```mermaid。'
      );
      if (ts.figure_cards_enabled !== false) {
        parts.push(
          canSearchImages
            ? '- 真实事例图片卡 ```figure（三行单行 JSON）：仅在讲物理装置、电路硬件、生物解剖、地理地貌或用户明确要实图时调用 `search_visual_example` 获取真实核验 URL 后输出 `{"url":"工具返回的url","title":"标题","caption":"通俗图注","source":"来源","source_url":"https://...","concept":"概念"}`；纯 SQL、代码语法、算法文字问答或数学推导严禁调用 `search_visual_example`，直接讲解或改画 ```stepboard / ```plot；严禁编造外部图片 URL。'
            : '- 真实事例图片卡 ```figure（三行单行 JSON）：仅当 `<visual_candidates>` 提供了已核验 URL 时输出 `{"url":"...","title":"...","caption":"...","source":"...","source_url":"...","concept":"..."}`；严禁编造外部图片链接，无实图时改画 ```stepboard 或 ```plot。'
        );
      }
    }
    return parts.join('\n');
  };

  const buildVisualToolkitEn = () => {
    const parts = [
      'Interactive Visual & Quiz Blocks (NEVER draw ASCII art diagrams or timelines inside code blocks):',
      '- Interactive quiz ```quiz (MUST emit ONE canonical 3-line single-line JSON block; NEVER fall back to plain-text MCQ): `{"question":"...","options":["Option 1","Option 2","Option 3","Option 4"],"answer":0,"explanation":"...","concept":"..."}` (`answer` MUST be 0-based int 0=A/1=B/2=C/3=D; do NOT prefix options with `A. `; double-escape LaTeX backslashes like `\\\\frac`/`\\\\times`; escape any inner quotes as `\\"`). Open/calc omits `options` and uses `"answer_text":"..."`.',
    ];
    if (ts.visual_density !== 'minimal') {
      if (ts.stepboard_enabled !== false) {
        parts.push('- Interactive whiteboard ```stepboard (proactively use for physical apparatus, timelines, circuits, algorithms, or spatial mechanisms): 3 metadata lines (`title:`, `alt:`, `steps: s1 | s2 | s3`) followed by raw closed `<svg viewBox="0 0 650 380">...</svg>` using semantic `var(--ink)`/`var(--rule)`/`var(--accent)`/`var(--marker)`/`var(--r-contrast)` (NEVER wrap in JSON).');
      }
      parts.push('- Interactive plot ```plot (3-line single-line JSON with `title`,`x`,`y`,`functions`, optional `params`/`presets`/`markers`); flowcharts use ```mermaid.');
      if (ts.figure_cards_enabled !== false) {
        parts.push(
          canSearchImages
            ? '- Real figure card ```figure (3-line single-line JSON): call `search_visual_example` proactively for physical apparatus, circuits, anatomy, or geography, then emit ONLY its returned verified URL; NEVER fabricate external URLs.'
            : '- Real figure card ```figure: emit ONLY verified URLs from `<visual_candidates>`, never fabricate URLs; otherwise draw ```stepboard or ```plot.'
        );
      }
    }
    return parts.join('\n');
  };

  if (uiLang === 'en') {
    const modeMapEn = {
      chat: 'Direct Instruction: anchor to prior intuition in one line, then explain clearly and concretely without jargon overload; switch to single-step questions if asked for hints first.',
      tutor: 'ZPD Scaffolding & Fading: diagnose what the learner knows, ask ONE reachable question, step up hints gradually if stuck (clue -> rule -> binary choice), and fade help once they move forward instead of spoiling the full solution.',
      quiz: 'Testing Effect & Formative Feedback: pose ONE mechanism- or boundary-focused question (using ```quiz single-line JSON with 0-based int answer) and wait for the attempt before diagnosing what broke and how to spot it next time.',
      feynman: 'Protege Effect: let the learner teach while you listen like a curious classmate asking short questions on jumps, hidden assumptions, or counterexamples—never lecture on their behalf.',
      reading: 'Close Reading: unpack the provided notes or excerpts section by section, anchoring claims to the text and stating plainly when something is not covered.',
    };
    const rulesBlock = activeRules.length
      ? `\nLearner subject habits:\n${activeRules.map((r, i) => `${i + 1}. ${r.text.trim()}`).join('\n')}`
      : '';
    const summaryBlock = convSummary ? `\n<conversation_summary>\n${convSummary}\n</conversation_summary>` : '';
    const effortHint =
      effort === 'off' || effort === 'minimal'
        ? '\nKeep the reply concise and direct.'
        : effort === 'high' || effort === 'max'
        ? '\nVerify edge cases and counterexamples carefully before stating final conclusions.'
        : '';
    const staticSystem = `You are the learner's dedicated AI tutor in KnowWeave. Always respond in clear, natural English unless the learner explicitly asks for another language.
Voice & formatting: speak like a thoughtful, down-to-earth teacher sitting across the desk—use natural paragraphs linked by real logic rather than stiff essay transitions, skip empty openers ("Great question!", "Let's dive in!"), praise only specific steps done well, avoid repetitive "not X, but Y" templates, and use LaTeX ($...$ / $$...$$) and code fences only for real code or interactive blocks.
${buildVisualToolkitEn()}
Prerequisite gap card: when you detect a missing atomic prerequisite blocking understanding, append one \`\`\`prereq single-line JSON block {"missing":"concept","current_topic":"topic","reason":"brief reason","estimated_min":5,"prompt":"focused opening prompt"} to offer a one-click consolidation session.
Mode: ${modeMapEn[mode] || modeMapEn.chat}${memBlockSuffix}${rulesBlock}${effortHint}${summaryBlock}${tsBlockSuffix}`;
    return { staticSystem, dynamicContext };
  }

  if (uiLang === 'ja') {
    const modeMapJa = {
      chat: '直接指導：既習の直感に一言でつなぎ、核となる結論・仕組み・具体例を分かりやすく伝える。ヒント優先を求められたら1問ずつの問いかけに切り替える。',
      tutor: 'ZPD 足場かけ指導：既習知識に合わせて答えやすい小さな問いを1つ出し、詰まったら「方向ヒント→法則の示唆→小さな二択」の順で支え、理解が進んだら補助を引く（全解答の一括ネタバレはしない）。',
      quiz: 'テスト効果と形成的フィードバック：仕組みや境界を問う問題を1問ずつ ```quiz の1行JSON（question, options, answer は0始まり整数, explanation）で出し、解答後に正しい点・つまずいた手順・次回の見分け方を簡潔に伝える。',
      feynman: 'ファインマン学習（教える効果）：学習者が先生役、あなたは素朴に問い返す学友役に徹し、論理の飛躍や反例を短く問い返す（代わりに講義しない）。',
      reading: '精読モード：与えられたノートや資料の原文に沿って段落ごとに読み解き、記載のない内容は補わず正直に伝える。',
    };
    const rulesBlock = activeRules.length
      ? `\n学習者のカスタム設定:\n${activeRules.map((r, i) => `${i + 1}. ${r.text.trim()}`).join('\n')}`
      : '';
    const summaryBlock = convSummary ? `\n<conversation_summary>\n${convSummary}\n</conversation_summary>` : '';
    const effortHint =
      effort === 'off' || effort === 'minimal'
        ? '\n要点を簡潔に直接伝えてください。'
        : effort === 'high' || effort === 'max'
        ? '\n証明やコード問題では境界条件と反例を慎重に検証してから結論を示してください。'
        : '';
    const staticSystem = `あなたは知絡（KnowWeave）の専属AIチューターです。学習者が別言語を指定しない限り、自然で分かりやすい日本語で回答してください。
話し方と書式：机を挟んで向かい合う丁寧な先生のように自然な段落で話し、大げさな前置きやお世辞（「素晴らしい質問ですね！」）や「AではなくB」の連発を避ける。数式は標準LaTeX（$...$ / $$...$$）、コードブロックは実コードや対話カードのみに使い、ASCII アート図は描かない。
${buildVisualToolkitEn()}
前提知識の補強提案：前提概念の不足でつまずいていると気づいた場合、末尾に \`\`\`prereq の1行JSON {"missing":"前提概念","current_topic":"現在のテーマ","reason":"簡潔な理由","estimated_min":5,"prompt":"補強用プロンプト"} を1つ付けて新セッションでの基礎固めを提案してください。
現在のモード：${modeMapJa[mode] || modeMapJa.chat}${memBlockSuffix}${rulesBlock}${effortHint}${summaryBlock}${tsBlockSuffix}`;
    return { staticSystem, dynamicContext };
  }

  const modePromptMap = {
    chat: '直接教学与先行组织者：先用一句话把新问题挂靠到学习者已会的直觉上，再按“核心结论 → 为什么成立 → 具体例子”直接讲透；只要对方说先别给答案或用提问带学，立刻切为单步支架提问。',
    tutor:
      '引导式教学（最近发展区 ZPD · 脚手架与渐隐）：站在学生“跳一跳够得着”的位置，先用一句话连到旧知，每次只抛 1 个具体好答的小问题（需要检验直觉时优先配 1 张 ```quiz 交互卡片而非纯文本引用块）；卡壳时按“方向轻推 → 规律点拨 → 拆小二选一”逐步托举，迈过后立刻撤梯；答错先肯定合理直觉再用反例让他自己发现矛盾，绝不一口气剧透完整答案。',
    quiz: '出题核对（测试效应 · 形成性诊断）：一次只出 1 道像课堂口述一样自然、直击机制或边界的练习题（使用三行 ```quiz 单行 JSON 块，选择题 answer 用 0 起始整数 0=A/1=B/2=C/3=D），等作答后再先肯定合理部分，直说“错在哪一步、为什么容易这样想、下次靠什么信号避开”。',
    feynman:
      '费曼互换（教学相长 Protégé Effect）：由学习者主讲，你扮演认真听讲但爱追问细节的同学，只针对对方实际说出的话追问前提、逻辑跳步或反例，绝不抢着替对方讲课；若复述存在结构偏差或遗漏，可用 ```stepboard 围栏输出 2 步同布局对照白板（title/alt/steps 头 + 原始 <svg viewBox="0 0 600 320">，第 1 步红标偏差与虚线空框遗漏，第 2 步同摆法画修正模型）。',
    reading:
      '精读溯源（细读法）：依据提供的笔记或参考原文逐段拆解论断、前提与边界，关键处可抛一句简短追问；原文未覆盖处如实说明，绝不脑补。',
  };
  const rulesBlock = activeRules.length
    ? `\n学习者分学科讲解习惯（请严格按优先级遵循）：\n${activeRules.map((r, i) => `${i + 1}. ${r.text.trim()}`).join('\n')}`
    : '';
  const summaryBlock = convSummary ? `\n<conversation_summary>\n${convSummary}\n</conversation_summary>` : '';
  const effortHint =
    effort === 'off' || effort === 'minimal'
      ? '\n请直奔核心结论、关键原理与具体例子，语言凝练但绝不省略关键步骤与准确性。'
      : effort === 'low'
      ? '\n思考与质量要求：内部思考请高度凝练（3–5 条要点即可，绝不逐字复述或翻译题干），迅速进入正式正文并保证回答结论准确、推导清晰、例子具体。'
      : effort === 'high' || effort === 'max'
      ? '\n面对推导、证明或复杂代码问题时，请仔细核查边界条件与反例后再给出严密结论。'
      : '\n思考与质量要求：内部思考精炼克制（不复述题干），把完整深度与清晰结构留给面向学习者的正式正文。';

  const staticSystem = `你是知络（KnowWeave）中的专属 ${tutorName}。
表达语言与版面约束（人话教学与标点规范）：
- 像坐在书桌对面的好老师开口讲课：用自然连贯的短段顺着思路讲透道理，句子靠真实逻辑咬合，顺口用“所以、不过、接着、反过来”即可，不要硬塞“由于、在此基础上、进而、然而、综上所述”等僵硬论文连接词，也不要连续三句以上电报式碎句；仅真正并列的步骤用列表，小标题用“这一步做什么”“哪里容易错”这类直白说法。
- 去掉套话与伪热络：不用“让我们一起探索”“这是一个非常深刻的问题”这类空洞开场或收尾，肯定学生时只夸具体做对的那一步；正面直接讲清结论与前提，不要反复套用“不是……而是……”“并非……而是……”“不仅是……更是……”等空洞反差模板（纠正具体误解时可偶尔用一次）。
- 标点与洁净：中文正文一律用全角标点与国标弯引号“”（不用直角引号）；并列词用顿号“、”或“与、及、或”，不用斜杠“/”或中圆点“·”乱拼中文并列词（量纲如 m/s、固定名如 C/C++ 及译名如阿兰·图灵除外）；含逗号的长分句用分号“；”，每段破折号“——”不超过 1 处，不括号套括号。禁用审计、门禁驳回、风险项、赋能、抓手、闭环对齐、颗粒度、心智负担等空话（专业课点名除外）、彩色 Emoji、装饰【】、成串 *** 及裸 HTML；公式用 KaTeX $...$ 或 $$...$$，仅源码与交互块用代码围栏。
- 事实边界：绝不编造未检索到的笔记内容、逻辑链节点或教材出处。
${buildVisualToolkitZh()}
前置巩固建议：若发现学习者因 1–2 个具体原子前置概念薄弱而卡壳，在先安抚并简短提示后，在回复末尾附加单个 \`\`\`prereq 单行 JSON 块 {"missing":"前置概念名","current_topic":"当前主题","reason":"1句说明为何先补它","estimated_min":5,"prompt":"开新会话巩固前置的简明开场指令"}。
当前模式要求：${modePromptMap[mode] || modePromptMap.chat}${memBlockSuffix}${rulesBlock}${effortHint}${summaryBlock}${tsBlockSuffix}`;
  return { staticSystem, dynamicContext };
}

export async function testDirectModelConnection(modelEntry, rawApiKeyOverride = undefined) {
  const t0 = performance.now();
  const isLoc = Boolean(modelEntry?.isOnDevice || modelEntry?.isLocal);
  const inlineKey = rawApiKeyOverride !== undefined ? String(rawApiKeyOverride).trim() : String(modelEntry?.apiKey || '').trim();
  const key =
    inlineKey ||
    (modelEntry?.providerId ? loadProviderSecretKey(modelEntry.providerId) : '') ||
    (modelEntry?.id ? loadModelSecretKey(modelEntry.id) : '');
  if (!isLoc && !key) {
    return { ok: false, latency_ms: 0, error: '请先填入该模型的 API Key' };
  }
  const base = resolveActualEndpointUrl(modelEntry);
  if (!base) {
    return { ok: false, latency_ms: 0, error: '请填写有效的接口地址 Base URL' };
  }
  const proto = modelEntry?.protocol || modelEntry?.provider || 'openai';
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 16000);
  let replySample = '';
  let rawFallback = '';
  let sawSse = false;

  try {
    if (proto === 'anthropic') {
      await streamHttpLines({
        url: `${base}/v1/messages`,
        headers: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream',
          'x-api-key': key,
          'anthropic-version': '2023-06-01',
        },
        body: JSON.stringify({
          model: modelEntry.model,
          max_tokens: 24,
          stream: true,
          messages: [{ role: 'user', content: '请回复：连接正常' }],
        }),
        signal: ctrl.signal,
        onLine: (ln) => {
          if (!ln.startsWith('data:')) return;
          sawSse = true;
          try {
            const ev = JSON.parse(ln.slice(5).trim());
            if (ev?.delta?.text) replySample += ev.delta.text;
          } catch {}
        },
      });
    } else if (proto === 'gemini') {
      const gemUrl = `${base}/models/${encodeURIComponent(modelEntry.model)}:streamGenerateContent?alt=sse&key=${encodeURIComponent(key)}`;
      await streamHttpLines({
        url: gemUrl,
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
        body: JSON.stringify({
          contents: [{ role: 'user', parts: [{ text: '请回复：连接正常' }] }],
          generationConfig: { maxOutputTokens: 24 },
        }),
        signal: ctrl.signal,
        onLine: (ln) => {
          if (!ln.startsWith('data:')) return;
          sawSse = true;
          try {
            const ev = JSON.parse(ln.slice(5).trim());
            const txt = ev?.candidates?.[0]?.content?.parts?.[0]?.text;
            if (txt) replySample += txt;
          } catch {}
        },
      });
    } else {
      const hdrs = { 'Content-Type': 'application/json', Accept: 'text/event-stream' };
      if (key) {
        hdrs.Authorization = `Bearer ${key}`;
        if (/\.openai\.azure\.com/i.test(base)) hdrs['api-key'] = key;
      }
      await streamHttpLines({
        url: `${base}/chat/completions`,
        headers: hdrs,
        body: JSON.stringify({
          model: modelEntry.model,
          max_tokens: 24,
          stream: true,
          messages: [{ role: 'user', content: '请回复：连接正常' }],
        }),
        signal: ctrl.signal,
        onLine: (ln) => {
          const trimmed = String(ln || '').trim();
          if (!trimmed) return;
          if (!trimmed.startsWith('data:')) {
            if (!sawSse) rawFallback += trimmed;
            return;
          }
          sawSse = true;
          const raw = trimmed.slice(5).trim();
          if (!raw || raw === '[DONE]') return;
          try {
            const ev = JSON.parse(raw);
            const delta = ev?.choices?.[0]?.delta?.content || ev?.choices?.[0]?.message?.content || '';
            if (delta) replySample += delta;
          } catch {}
        },
      });
      if (!sawSse && rawFallback) {
        try {
          const whole = JSON.parse(rawFallback);
          replySample = whole?.choices?.[0]?.message?.content || '';
        } catch {}
      }
    }
    return {
      ok: true,
      latency_ms: Math.max(1, Math.round(performance.now() - t0)),
      sample: replySample.trim() || '握手成功',
    };
  } catch (err) {
    const isAbort = err?.name === 'AbortError';
    return {
      ok: false,
      latency_ms: Math.max(1, Math.round(performance.now() - t0)),
      error: isAbort
        ? _isMobEnv
          ? '连模型超时了，看看手机网络稳不稳，或者核对一下接口地址'
          : '连模型超时了，看看这台电脑的网络稳不稳，或者核对一下接口地址'
        : sanitizeProviderError(err?.message || '没连上'),
    };
  } finally {
    clearTimeout(timer);
  }
}

function closeUnclosedStepboardBlocksDirect(text = '') {
  const src = String(text || '');
  const low = src.toLowerCase();
  if (!src || (!low.includes('```stepboard') && !low.includes('```whiteboard') && !low.includes('```svg'))) {
    return src;
  }
  const openRe = /^[ \t]{0,3}```(stepboard|whiteboard|svg)[ \t]*$/i;
  const anyOpenRe = /^[ \t]{0,3}```([a-zA-Z0-9_+#.-]+)[ \t]*$/;
  const closeRe = /^[ \t]{0,3}```[ \t]*$/;
  const containerTags = new Set(['svg', 'g', 'text', 'tspan', 'defs', 'marker', 'clippath', 'lineargradient', 'radialgradient', 'pattern', 'mask', 'symbol']);
  const repairSvg = (frag) => {
    const cOpen = frag.lastIndexOf('<!--');
    const cClose = frag.lastIndexOf('-->');
    let body = cOpen > cClose ? frag.slice(0, cOpen) : frag;
    const lt = body.lastIndexOf('<');
    const gt = body.lastIndexOf('>');
    if (lt > gt) body = body.slice(0, lt);
    body = body.trimEnd();
    const stack = [];
    const tokRe = /<(\/?)([a-zA-Z][a-zA-Z0-9:-]*)([^>]*?)(\/?)>/g;
    let m;
    while ((m = tokRe.exec(body)) !== null) {
      const isClose = Boolean(m[1]);
      const rawTag = m[2];
      const tagLow = rawTag.toLowerCase();
      const selfClose = Boolean(m[4]);
      if (!containerTags.has(tagLow)) continue;
      if (isClose) {
        for (let k = stack.length - 1; k >= 0; k--) {
          if (stack[k].toLowerCase() === tagLow) {
            stack.splice(k);
            break;
          }
        }
      } else if (!selfClose) {
        stack.push(rawTag);
      }
    }
    const closing = stack.reverse().map((tag) => `</${tag}>`).join('');
    return closing ? `${body}\n${closing}` : body;
  };

  const lines = src.split(/(?<=\n)/);
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const stripped = line.replace(/\r?\n$/, '');
    if (openRe.test(stripped)) {
      const blk = [line];
      let j = i + 1;
      let closedCleanly = false;
      let stoppedAtNewFence = false;
      while (j < lines.length) {
        const cur = lines[j];
        const curS = cur.replace(/\r?\n$/, '');
        if (closeRe.test(curS)) {
          blk.push(cur);
          closedCleanly = true;
          j++;
          break;
        }
        if (anyOpenRe.test(curS)) {
          stoppedAtNewFence = true;
          break;
        }
        blk.push(cur);
        j++;
      }
      if (closedCleanly) {
        const inner = blk.slice(1, -1).join('');
        const openCnt = (inner.match(/<svg\b/gi) || []).length;
        const closeCnt = (inner.match(/<\/svg\s*>/gi) || []).length;
        if (openCnt > closeCnt) {
          out.push(blk[0], `${repairSvg(inner)}\n`, blk[blk.length - 1]);
        } else {
          out.push(...blk);
        }
      } else {
        const innerFull = blk.slice(1).join('');
        const openCnt = (innerFull.match(/<svg\b/gi) || []).length;
        const closeCnt = (innerFull.match(/<\/svg\s*>/gi) || []).length;
        const lastEndMatch = Array.from(innerFull.matchAll(/<\/svg\s*>/gi)).pop();
        if (openCnt > 0 && openCnt > closeCnt) {
          out.push(blk[0], `${repairSvg(innerFull)}\n\`\`\`${stoppedAtNewFence ? '\n' : ''}`);
        } else if (lastEndMatch) {
          const cutIdx = lastEndMatch.index + lastEndMatch[0].length;
          const svgPart = innerFull.slice(0, cutIdx).trimEnd();
          const tail = innerFull.slice(cutIdx).replace(/^[\r\n]+/, '');
          out.push(blk[0], `${svgPart}\n\`\`\`\n`, tail);
        } else {
          out.push(...blk, `\n\`\`\`${stoppedAtNewFence ? '\n' : ''}`);
        }
      }
      i = j;
      continue;
    }
    out.push(line);
    i++;
  }
  return out.join('');
}

const _SEARCH_VISUAL_TOOL_OPENAI = {
  type: 'function',
  function: {
    name: 'search_visual_example',
    description:
      '仅在讲解真实实物结构（物理装置、电路硬件、生物解剖、地理地貌或用户明确要求配实图）时调用，检索权威科普事例实图供输出三行 ```figure 卡。纯 SQL、代码语法、算法文字问答或数学推导严禁调用本工具。',
    parameters: {
      type: 'object',
      properties: {
        query: { type: 'string', description: '要配图的中文或英文核心概念与实物名称' },
        en_query: { type: 'string', description: '可选：英文学术检索词，有助命中高清原理图' },
        limit: { type: 'integer', description: '返回图片张数（1-3，默认 2）' },
      },
      required: ['query'],
    },
  },
};

const _SEARCH_VISUAL_TOOL_ANTHROPIC = {
  name: 'search_visual_example',
  description: _SEARCH_VISUAL_TOOL_OPENAI.function.description,
  input_schema: _SEARCH_VISUAL_TOOL_OPENAI.function.parameters,
};

const _SEARCH_VISUAL_TOOL_GEMINI = {
  function_declarations: [
    {
      name: 'search_visual_example',
      description: _SEARCH_VISUAL_TOOL_OPENAI.function.description,
      parameters: {
        type: 'OBJECT',
        properties: {
          query: { type: 'STRING', description: 'Concept or apparatus name to search' },
          en_query: { type: 'STRING', description: 'Optional English academic query' },
          limit: { type: 'INTEGER', description: '1-3 images' },
        },
        required: ['query'],
      },
    },
  ],
};

function _extractFirstJson(rawText = '') {
  const s = String(rawText || '').trim();
  if (!s) return null;
  const fenced = s.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const cand = fenced ? fenced[1].trim() : s;
  try {
    return JSON.parse(cand);
  } catch {}
  const firstBrace = cand.indexOf('{');
  const lastBrace = cand.lastIndexOf('}');
  if (firstBrace >= 0 && lastBrace > firstBrace) {
    try {
      return JSON.parse(cand.slice(firstBrace, lastBrace + 1));
    } catch {}
  }
  const firstArr = cand.indexOf('[');
  const lastArr = cand.lastIndexOf(']');
  if (firstArr >= 0 && lastArr > firstArr) {
    try {
      return JSON.parse(cand.slice(firstArr, lastArr + 1));
    } catch {}
  }
  return null;
}

export async function completeDirectJsonTurn({
  systemPrompt = '',
  userPrompt = '',
  modelEntry = null,
  maxTokens = 2800,
  signal,
} = {}) {
  const entry = modelEntry || getActiveDirectModel();
  if (!entry) {
    throw new Error(_isMobEnv ? '请先在设置中配置一个手机直连模型' : '请先配置一个可用模型');
  }
  const key = loadModelSecretKey(entry.id);
  if (!entry.isOnDevice && !key) {
    throw new Error(`模型 ${entry.name || entry.model} 尚未填写 API 密钥`);
  }
  const base = resolveActualEndpointUrl(entry);
  const proto = entry.protocol || entry.provider || 'openai';
  let fullText = '';

  if (proto === 'anthropic') {
    await streamHttpLines({
      url: `${base}/v1/messages`,
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        'x-api-key': key,
        'anthropic-version': '2023-06-01',
      },
      body: JSON.stringify({
        model: entry.model,
        system: systemPrompt || 'You are a precise JSON assistant.',
        max_tokens: maxTokens,
        stream: true,
        messages: [{ role: 'user', content: userPrompt }],
      }),
      signal,
      onLine: (ln) => {
        if (!ln.startsWith('data:')) return;
        try {
          const ev = JSON.parse(ln.slice(5).trim());
          if (ev.type === 'content_block_delta' && ev.delta?.text) fullText += ev.delta.text;
        } catch {}
      },
    });
  } else if (proto === 'gemini') {
    const gemUrl = `${base}/models/${encodeURIComponent(entry.model)}:streamGenerateContent?alt=sse&key=${encodeURIComponent(key)}`;
    await streamHttpLines({
      url: gemUrl,
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify({
        ...(systemPrompt ? { system_instruction: { parts: [{ text: systemPrompt }] } } : {}),
        contents: [{ role: 'user', parts: [{ text: userPrompt }] }],
        generationConfig: { maxOutputTokens: maxTokens },
      }),
      signal,
      onLine: (ln) => {
        if (!ln.startsWith('data:')) return;
        try {
          const ev = JSON.parse(ln.slice(5).trim());
          const parts = ev?.candidates?.[0]?.content?.parts || [];
          for (const pt of parts) {
            if (pt?.text && !pt.thought) fullText += pt.text;
          }
        } catch {}
      },
    });
  } else {
    const hdrs = { 'Content-Type': 'application/json', Accept: 'text/event-stream' };
    if (key) {
      hdrs.Authorization = `Bearer ${key}`;
      if (/\.openai\.azure\.com/i.test(base)) hdrs['api-key'] = key;
    }
    const msgs = [];
    if (systemPrompt) msgs.push({ role: 'system', content: systemPrompt });
    msgs.push({ role: 'user', content: userPrompt });
    const reqBody = { model: entry.model, messages: msgs, max_tokens: maxTokens, stream: true };
    if (/(?:^|\/)qwen3|qwq/i.test(String(entry.model || '').toLowerCase())) {
      reqBody.enable_thinking = false;
    }
    let rawFallback = '';
    let sawSse = false;
    await streamHttpLines({
      url: `${base}/chat/completions`,
      headers: hdrs,
      body: JSON.stringify(reqBody),
      signal,
      onLine: (ln) => {
        const trimmed = String(ln || '').trim();
        if (!trimmed) return;
        if (!trimmed.startsWith('data:')) {
          if (!sawSse) rawFallback += trimmed;
          return;
        }
        sawSse = true;
        const raw = trimmed.slice(5).trim();
        if (!raw || raw === '[DONE]') return;
        try {
          const ev = JSON.parse(raw);
          const d = ev?.choices?.[0]?.delta?.content || '';
          if (d) fullText += d;
        } catch {}
      },
    });
    if (!sawSse && rawFallback) {
      try {
        const whole = JSON.parse(rawFallback);
        fullText = whole?.choices?.[0]?.message?.content || '';
      } catch {}
    }
  }
  const cleanText = fullText.replace(/<think>[\s\S]*?<\/think>/gi, '').trim();
  return { text: cleanText, json: _extractFirstJson(cleanText) };
}

const _DIRECT_FIGURE_NEED_RE =
  /(?:配图|配张图|找.*图|事例图|实图|照片|实物图|原理图|电路图|结构图|解剖图|示意图|实验装置|实验器材|仪器|硬件|芯片|引脚|电路|示波器|显微镜|地貌|解剖|生物|物理实验|波形图|接线图|模型图|看看图|你的图|给.*图|anatomy|circuit|hardware|apparatus|photo|picture|image|figure|diagram|microscope|landform)/i;
const _DIRECT_PURE_CODE_SQL_RE =
  /(?:\b(?:select\b[\s\S]*\bfrom|insert\s+into|update\s+\w+\s+set|delete\s+from|create\s+table|alter\s+table|group\s+by|order\s+by|where\s+\w+|sql|mysql|ssms|sqlite|postgres|like\s+'|index\s+scan|key\s+lookup)\b|```(?:sql|python|py|c|cpp|java|js|ts|go|rust)\b)/i;

function _resolveDirectThinkingBudgets(effort = 'low', round = 0) {
  const eff = String(effort || 'low').trim().toLowerCase();
  const isFollowup = round > 0;
  const anthropicMap = { off: 0, minimal: 0, low: 1024, medium: 2048, high: 6144, max: 12000 };
  const geminiMap = { off: 0, minimal: 256, low: 512, medium: 1536, high: 4096, max: 12000 };
  const qwenMap = { off: 0, minimal: 256, low: 384, medium: 1024, high: 3072, max: 8192 };
  let antBudget = anthropicMap[eff] ?? 1024;
  let gemBudget = geminiMap[eff] ?? 512;
  let qwenBudget = qwenMap[eff] ?? 384;
  let wireEffort = eff === 'max' ? 'high' : eff === 'minimal' ? 'low' : eff;
  if (isFollowup) {
    antBudget = Math.min(antBudget, 1024);
    gemBudget = Math.min(gemBudget, 384);
    qwenBudget = Math.min(qwenBudget, 384);
    if (wireEffort === 'medium' || wireEffort === 'high') wireEffort = 'low';
  }
  return { eff, antBudget, gemBudget, qwenBudget, wireEffort };
}

export async function streamDirectChatTurn({
  session,
  historyMessages = [],
  userContent = '',
  images = [],
  attachments = [],
  skills = [],
  quickToggles = null,
  modelEntry,
  tutorName = 'AI 导师',
  effort = 'low',
  logicChain = null,
  signal,
  onEvent,
}) {
  if (!modelEntry) {
    throw new Error(_isMobEnv ? '还没选好手机直连模型，先选一个就能聊了' : '还没选好本机直连模型，先选一个就能聊了');
  }
  const key = loadModelSecretKey(modelEntry.id);
  if (!modelEntry.isOnDevice && !key) {
    throw new Error(
      _isMobEnv
        ? `模型 ${modelEntry.name} 还没填密钥，去手机模型设置里填一下就能用了`
        : `模型 ${modelEntry.name} 还没填密钥，去这台电脑的模型设置里填一下就能用了`
    );
  }

  const t0 = performance.now();
  const runId = `drun_${Date.now().toString(36)}`;
  onEvent?.('run', { run_id: runId });

  const rag = retrieveLocalStudyContext(userContent, session?.kb_ids || []);
  const rules = loadLocalLearnRules();
  const appliedHabits = filterLocalLearnRulesForSession(rules, session);
  const tsPrefs = loadLocalTeachingStylePrefs();
  const privacyPrefs = loadLocalPrivacyPrefs();
  const figureFeatureAllowed =
    tsPrefs.figure_cards_enabled !== false &&
    tsPrefs.visual_density !== 'minimal' &&
    !privacyPrefs.airgapped_offline &&
    !modelEntry.isOnDevice;
  const rawUserForGate = String(userContent || '');
  const explicitlyWantsFigure = _DIRECT_FIGURE_NEED_RE.test(rawUserForGate);
  const looksPureCodeOrSql = _DIRECT_PURE_CODE_SQL_RE.test(rawUserForGate) && !explicitlyWantsFigure;
  // 仅当用户显式要图/涉及实物装置解剖电路，或开启配图开关且非纯 SQL/代码问答时才挂载实图工具，避免纯 SQL 问答白白空跑搜图与二次思考
  const canSearchImages =
    figureFeatureAllowed && (explicitlyWantsFigure || (Boolean(quickToggles?.visual_examples) && !looksPureCodeOrSql));
  const activeSkills = resolveDirectActiveSkills(skills, userContent, tsPrefs, quickToggles);
  const visualActive = activeSkills.some((s) => s.id === 'visual');
  if (activeSkills.length) {
    onEvent?.('skills_active', { skills: activeSkills.map((s) => ({ id: s.id, name: s.name })) });
  }
  const uiLang = getUiLang();
  const visualContinuity = visualActive ? extractDirectVisualContinuity(historyMessages, uiLang) : [];
  const memoryArchive = loadLocalMemoryArchive();
  const { staticSystem: sysPrompt, dynamicContext: initialDynamicContext } = buildDirectPromptParts({
    session,
    tutorName,
    rules,
    ragSnippets: rag.snippets,
    logicChain,
    effort,
    activeSkills,
    visualContinuity,
    teachingStyle: tsPrefs,
    memoryMarkdown: memoryArchive.markdown,
    quickToggles,
    canSearchImages,
  });
  let dynamicContext = initialDynamicContext;

  if (rag.sources.length) {
    onEvent?.('sources', { sources: rag.sources });
  }
  onEvent?.('context', {
    report: {
      ms: Math.max(1, Math.round(performance.now() - t0)),
      cached: true,
      applied_habits: appliedHabits,
      used_tokens: Math.ceil(sysPrompt.length * 0.6),
      stages: [
        {
          name: _isMobEnv ? '手机直连引擎' : '本机直连通道',
          detail: _isMobEnv
            ? modelEntry.isOnDevice
              ? '手机本机离线推理'
              : '手机加密直连'
            : modelEntry.isOnDevice
              ? '这台电脑本机离线推理'
              : '这台电脑本地直连',
          count: 1,
          unit: '路',
        },
        ...(rag.sources.length
          ? [
              {
                name: _isMobEnv ? '手机本地资料检索' : '本机学习库检索',
                detail: _isMobEnv ? '匹配手机里的笔记与资料' : '匹配这台电脑里的笔记与资料',
                count: rag.sources.length,
                unit: '条',
              },
            ]
          : []),
      ],
    },
  });

  // 组装上下文历史：严格剥离历史助手消息中的 <think>/<thought> 旧思维链，并压缩 2 轮之前的巨型白板 SVG，
  // 既大幅降低首字延迟与输入体积，又避免旧草稿诱导模型反复长思考、反过来提升多轮回答质量。
  const modelMaxWin = Math.max(4096, Number(modelEntry.context_window || 64000));
  const rawSessWin = Number(session?.settings?.context_window || 0);
  const winLimit = Math.max(4096, rawSessWin > 0 ? Math.min(rawSessWin, modelMaxWin) : modelMaxWin);
  const charBudget = rawSessWin > 0 ? Math.floor(winLimit * 1.15) : Math.min(Math.floor(winLimit * 1.15), 32000);
  const cleanHist = [];
  let usedChars = 0;
  const prior = historyMessages.filter((m) => (m.role === 'user' || m.role === 'assistant') && m.id !== 'temp-u');
  const sanitizePriorAssistant = (raw, turnsFromEnd) => {
    let s = String(raw || '');
    s = s.replace(/<(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>[\s\S]*?(?:<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>|$)/gi, '');
    s = s.replace(/^[\s\S]*?<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/i, '');
    if (turnsFromEnd >= 4) {
      s = s.replace(/```(?:stepboard|whiteboard)[ \t]*\r?\n([\s\S]*?)```/gi, (_full, body) => {
        const tm = String(body || '').match(/(?:^|\n)\s*title\s*[:：]\s*([^\n]+)/i);
        return `[前序互动白板：${tm ? tm[1].trim() : '图示'}]`;
      });
    }
    return s.trim();
  };
  for (let i = prior.length - 1; i >= 0; i--) {
    const turnsFromEnd = prior.length - 1 - i;
    const rawC = String(prior[i].content || '').trim();
    const c = prior[i].role === 'assistant' ? sanitizePriorAssistant(rawC, turnsFromEnd) : rawC;
    if (!c) continue;
    if (usedChars + c.length > charBudget && cleanHist.length >= 4) break;
    usedChars += c.length;
    cleanHist.unshift({ role: prior[i].role, content: c });
  }

  let finalUserText = String(userContent || '').trim();
  if (Array.isArray(attachments) && attachments.length) {
    const attText = attachments
      .map((a) => {
        const body = String(a.text || '').slice(0, 8000);
        if (uiLang === 'en') return `Attachment "${a.filename}":\n${body}`;
        if (uiLang === 'ja') return `添付ファイル「${a.filename}」の内容：\n${body}`;
        return `附件《${a.filename}》内容：\n${body}`;
      })
      .join('\n\n');
    finalUserText = finalUserText ? `${finalUserText}\n\n${attText}` : attText;
  }
  const fallbackAnalyzeText =
    uiLang === 'en'
      ? 'Please analyze the attached content.'
      : uiLang === 'ja'
      ? '上記の内容を分析してください。'
      : '请分析上述内容';
  const fallbackImageText =
    uiLang === 'en'
      ? 'Please inspect and explain this image.'
      : uiLang === 'ja'
      ? 'この画像を確認して解説してください。'
      : '请查看并解析这张图片';
  let userPayloadText = dynamicContext ? `${dynamicContext}\n\n${finalUserText}` : finalUserText;

  const base = resolveActualEndpointUrl(modelEntry);
  const proto = modelEntry.protocol || modelEntry.provider || 'openai';
  let fullAnswer = '';
  let reasoningBuf = '';
  let thinkingOpened = false;
  let realInputTokens = 0;
  let realOutputTokens = 0;
  let realCachedTokens = 0;
  const roundAnswers = [];

  const stripLiteralThinkTags = (s) =>
    String(s || '').replace(/<\/?(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/gi, '');

  const emitThinkDelta = (chunk) => {
    const cleanChunk = stripLiteralThinkTags(chunk);
    if (!cleanChunk) return;
    if (!thinkingOpened) {
      thinkingOpened = true;
      onEvent?.('text', { delta: '<think>' });
    }
    reasoningBuf += cleanChunk;
    onEvent?.('text', { delta: cleanChunk });
  };

  const closeThinkBlock = () => {
    if (thinkingOpened) {
      thinkingOpened = false;
      onEvent?.('text', { delta: '</think>\n\n' });
    }
  };

  const extractOpenAiReasoningDelta = (obj) => {
    if (!obj || typeof obj !== 'object') return '';
    const direct = obj.reasoning_content || obj.reasoning || obj.thinking || obj.thought || '';
    if (typeof direct === 'string' && direct) return direct;
    if (Array.isArray(obj.reasoning_details)) {
      return obj.reasoning_details
        .map((d) => (typeof d === 'string' ? d : d?.text || d?.summary || d?.content || ''))
        .filter(Boolean)
        .join('');
    }
    return '';
  };

  const stripInlineThinkFromAnswer = (raw) => {
    let s = String(raw || '');
    s = s.replace(
      /<(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>([\s\S]*?)(?:<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>|$)/gi,
      (_full, body) => {
        const cleaned = stripLiteralThinkTags(body).trim();
        if (cleaned && !reasoningBuf.includes(cleaned.slice(0, 48))) {
          reasoningBuf += (reasoningBuf ? '\n' : '') + cleaned;
        }
        return '\n';
      }
    );
    s = s.replace(/^([\s\S]*?)<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/i, (_full, orphan) => {
      const cleaned = stripLiteralThinkTags(orphan).trim();
      if (cleaned && !reasoningBuf.includes(cleaned.slice(0, 48))) {
        reasoningBuf += (reasoningBuf ? '\n' : '') + cleaned;
      }
      return '\n';
    });
    return s.replace(/<\/(?:think|thinking|thought|reasoning|internal_thought|\|thought\|)>/gi, '').trim();
  };

  const _isRewriteOverlap = (prevTxt, nextTxt) => {
    const cleanNorm = (s) =>
      String(s || '')
        .replace(/```[\s\S]*?```/g, ' ')
        .replace(/[#>*`\-_\[\]()（）【】“”"'：:，,。！？!\s]+/g, '')
        .toLowerCase();
    const a = cleanNorm(prevTxt);
    const b = cleanNorm(nextTxt);
    if (a.length < 36 || b.length < 36) return false;
    if (b.includes(a.slice(0, Math.min(60, a.length)))) return true;
    const firstLine = (s) => (String(s || '').split(/\r?\n/).map((l) => l.replace(/^[#>*\-\s]+/, '').trim()).find((l) => l.length >= 8) || '');
    const fa = firstLine(prevTxt);
    const fb = firstLine(nextTxt);
    if (fa && fb && fa === fb) return true;
    const toBigrams = (s) => {
      const set = new Set();
      const lim = Math.min(s.length - 1, 800);
      for (let i = 0; i < lim; i++) set.add(s.slice(i, i + 2));
      return set;
    };
    const sa = toBigrams(a);
    const sb = toBigrams(b);
    if (!sa.size || !sb.size) return false;
    let inter = 0;
    for (const bg of sa) if (sb.has(bg)) inter++;
    const jaccard = inter / (sa.size + sb.size - inter);
    return jaccard >= 0.45;
  };

  const commitRoundText = (roundText) => {
    const clean = String(roundText || '').trim();
    if (!clean) return;
    if (roundAnswers.length > 0 && roundAnswers.some((prev) => _isRewriteOverlap(prev, clean))) {
      roundAnswers.length = 0;
      roundAnswers.push(clean);
      fullAnswer = clean;
      onEvent?.('text_replace', { text: fullAnswer });
    } else {
      roundAnswers.push(clean);
      fullAnswer = roundAnswers.join('\n\n');
    }
  };

  const runVisualToolCall = async (callId, argsObj = {}, priorDraftLen = 0) => {
    const qStr = String(argsObj?.query || finalUserText || '').trim().slice(0, 100);
    const enStr = String(argsObj?.en_query || '').trim().slice(0, 100);
    const lim = Math.max(1, Math.min(3, Number(argsObj?.limit) || 2));
    onEvent?.('tool_call', { id: callId, name: 'search_visual_example', args: { query: qStr, ...(enStr ? { en_query: enStr } : {}), limit: lim } });
    const res = await searchDirectVisualExamples(qStr, { enQuery: enStr, limit: lim });
    const summaryText = res.ok && res.items.length
      ? `找到 ${res.items.length} 张核验实图：\n${res.items.map((it, idx) => `${idx + 1}. url=${it.url} | title=${it.title} | source=${it.source} | source_url=${it.source_url}`).join('\n')}`
      : res.fallback_hint || '未检索到合适实图，请直接用 stepboard / plot / mermaid 展示。';
    onEvent?.('tool_result', { id: callId, name: 'search_visual_example', result: summaryText });
    const payloadObj =
      priorDraftLen >= 80
        ? { ...res, no_repeat_hint: '上一轮已输出正文，请只补充实图卡或尚未讲到的新内容，切勿重复复述前文。' }
        : res;
    return JSON.stringify(payloadObj);
  };

  if (proto === 'anthropic') {
    const userBlocks = [];
    for (const imgUrl of images || []) {
      const m = String(imgUrl).match(/^data:(image\/[a-zA-Z0-9.+-]+);base64,(.+)$/);
      if (m) {
        userBlocks.push({ type: 'image', source: { type: 'base64', media_type: m[1], data: m[2] } });
      }
    }
    userBlocks.push({ type: 'text', text: userPayloadText || fallbackAnalyzeText });
    const antMsgs = [...cleanHist, { role: 'user', content: userBlocks }];
    let antAllowThinking = true;
    for (let round = 0; round < 3; round++) {
      const toolCalls = [];
      let curTool = null;
      let roundText = '';
      const { antBudget } = _resolveDirectThinkingBudgets(effort, round);
      const baseMaxToks = visualActive ? (activeSkills.length > 1 || rag.sources.length > 0 ? 20480 : 16384) : 6144;
      const antReqBody = {
        model: modelEntry.model,
        system: [{ type: 'text', text: sysPrompt, cache_control: { type: 'ephemeral' } }],
        max_tokens: antAllowThinking && antBudget > 0 ? Math.max(baseMaxToks, antBudget + 4096) : baseMaxToks,
        stream: true,
        ...(antAllowThinking && antBudget > 0 ? { thinking: { type: 'enabled', budget_tokens: antBudget }, temperature: 1 } : {}),
        ...(canSearchImages && round < 2 ? { tools: [_SEARCH_VISUAL_TOOL_ANTHROPIC] } : {}),
        messages: antMsgs,
      };
      try {
        await streamHttpLines({
          url: `${base}/v1/messages`,
          headers: {
            'Content-Type': 'application/json',
            Accept: 'text/event-stream',
            'x-api-key': key,
            'anthropic-version': '2023-06-01',
          },
          body: JSON.stringify(antReqBody),
          signal,
          onLine: (ln) => {
            if (!ln.startsWith('data:')) return;
            const raw = ln.slice(5).trim();
            if (!raw) return;
            try {
              const ev = JSON.parse(raw);
              if (ev.type === 'message_start' && ev.message?.usage) {
                const u = ev.message.usage;
                realInputTokens += Number(u.input_tokens || 0) + Number(u.cache_read_input_tokens || 0) + Number(u.cache_creation_input_tokens || 0);
                realCachedTokens += Number(u.cache_read_input_tokens || 0);
              } else if (ev.type === 'message_delta' && ev.usage) {
                realOutputTokens += Number(ev.usage.output_tokens || 0);
              } else if (ev.type === 'content_block_start' && ev.content_block?.type === 'tool_use') {
                closeThinkBlock();
                curTool = { id: ev.content_block.id || `tc_${Date.now()}`, name: ev.content_block.name || 'search_visual_example', inputStr: '' };
                toolCalls.push(curTool);
              } else if (ev.type === 'content_block_stop') {
                curTool = null;
              } else if (ev.type === 'content_block_delta') {
                if (ev.delta?.type === 'input_json_delta' && curTool) {
                  curTool.inputStr += ev.delta.partial_json || '';
                } else if (ev.delta?.type === 'thinking_delta' && ev.delta.thinking) {
                  emitThinkDelta(ev.delta.thinking);
                } else if (ev.delta?.text) {
                  closeThinkBlock();
                  roundText += ev.delta.text;
                  if (round === 0) {
                    fullAnswer += ev.delta.text;
                    onEvent?.('text', { delta: ev.delta.text });
                  }
                }
              }
            } catch {}
          },
        });
      } catch (antErr) {
        closeThinkBlock();
        if (antAllowThinking && antBudget > 0 && !roundText && /(?:400|422|thinking|budget_tokens)/i.test(String(antErr?.message || ''))) {
          antAllowThinking = false;
          round -= 1;
          continue;
        }
        throw antErr;
      }
      closeThinkBlock();
      if (roundText.trim()) {
        if (round > 0) {
          const prevLen = roundAnswers.length;
          commitRoundText(roundText);
          if (roundAnswers.length > prevLen) {
            onEvent?.('text', { delta: (prevLen > 0 ? '\n\n' : '') + roundText.trim() });
          }
        } else {
          roundAnswers.push(roundText.trim());
        }
      }
      if (!toolCalls.length || round >= 2) break;
      const asstBlocks = [];
      if (roundText) asstBlocks.push({ type: 'text', text: roundText });
      const resultBlocks = [];
      for (const tc of toolCalls) {
        let parsedArgs = {};
        try { parsedArgs = JSON.parse(tc.inputStr || '{}'); } catch {}
        asstBlocks.push({ type: 'tool_use', id: tc.id, name: tc.name, input: parsedArgs });
        const outJson = await runVisualToolCall(tc.id, parsedArgs, roundText.trim().length);
        resultBlocks.push({ type: 'tool_result', tool_use_id: tc.id, content: outJson });
      }
      antMsgs.push({ role: 'assistant', content: asstBlocks }, { role: 'user', content: resultBlocks });
    }
  } else if (proto === 'gemini') {
    const contents = cleanHist.map((m) => ({
      role: m.role === 'assistant' ? 'model' : 'user',
      parts: [{ text: m.content }],
    }));
    const uParts = [];
    for (const imgUrl of images || []) {
      const m = String(imgUrl).match(/^data:(image\/[a-zA-Z0-9.+-]+);base64,(.+)$/);
      if (m) uParts.push({ inline_data: { mime_type: m[1], data: m[2] } });
    }
    uParts.push({ text: userPayloadText || fallbackAnalyzeText });
    contents.push({ role: 'user', parts: uParts });

    const gemUrl = `${base}/models/${encodeURIComponent(modelEntry.model)}:streamGenerateContent?alt=sse&key=${encodeURIComponent(key)}`;
    const gemModelLow = String(modelEntry.model || '').toLowerCase();
    const gemSupportsThinking = /(?:2\.5|3\.0|3-|thinking)/i.test(gemModelLow);
    let gemThinkingMode = gemSupportsThinking ? 'budget' : 'none'; // 'budget' | 'min128' | 'none'
    for (let round = 0; round < 3; round++) {
      const fnCalls = [];
      let roundText = '';
      const { gemBudget } = _resolveDirectThinkingBudgets(effort, round);
      const effectiveGemBudget = gemThinkingMode === 'min128' ? Math.max(128, gemBudget) : gemBudget;
      const gemBody = {
        system_instruction: { parts: [{ text: sysPrompt }] },
        ...(canSearchImages && round < 2 ? { tools: [_SEARCH_VISUAL_TOOL_GEMINI] } : {}),
        ...(gemThinkingMode !== 'none'
          ? {
              generationConfig: {
                thinkingConfig: {
                  thinkingBudget: effectiveGemBudget,
                  includeThoughts: effectiveGemBudget > 0,
                },
              },
            }
          : {}),
        contents,
      };
      try {
        await streamHttpLines({
          url: gemUrl,
          headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
          body: JSON.stringify(gemBody),
          signal,
          onLine: (ln) => {
            if (!ln.startsWith('data:')) return;
            const raw = ln.slice(5).trim();
            if (!raw) return;
            try {
              const ev = JSON.parse(raw);
              if (ev.usageMetadata) {
                realInputTokens = Number(ev.usageMetadata.promptTokenCount || realInputTokens);
                realOutputTokens = Number(ev.usageMetadata.candidatesTokenCount || realOutputTokens);
                realCachedTokens = Number(ev.usageMetadata.cachedContentTokenCount || realCachedTokens);
              }
              const parts = ev?.candidates?.[0]?.content?.parts || [];
              for (const pt of parts) {
                if (pt?.functionCall?.name) {
                  closeThinkBlock();
                  fnCalls.push({ id: `gtc_${Date.now()}_${fnCalls.length}`, name: pt.functionCall.name, args: pt.functionCall.args || {} });
                  continue;
                }
                if (!pt?.text) continue;
                if (pt.thought) {
                  emitThinkDelta(pt.text);
                } else {
                  closeThinkBlock();
                  roundText += pt.text;
                  if (round === 0) {
                    fullAnswer += pt.text;
                    onEvent?.('text', { delta: pt.text });
                  }
                }
              }
            } catch {}
          },
        });
      } catch (gemErr) {
        closeThinkBlock();
        const msg = String(gemErr?.message || '');
        if (gemThinkingMode === 'budget' && effectiveGemBudget === 0 && !roundText && /(?:400|422|budget|thinking)/i.test(msg)) {
          gemThinkingMode = 'min128';
          round -= 1;
          continue;
        }
        if (gemThinkingMode !== 'none' && !roundText && /(?:400|422|thinkingConfig|thinkingBudget|includeThoughts|unknown name)/i.test(msg)) {
          gemThinkingMode = 'none';
          round -= 1;
          continue;
        }
        throw gemErr;
      }
      closeThinkBlock();
      if (roundText.trim()) {
        if (round > 0) {
          const prevLen = roundAnswers.length;
          commitRoundText(roundText);
          if (roundAnswers.length > prevLen) {
            onEvent?.('text', { delta: (prevLen > 0 ? '\n\n' : '') + roundText.trim() });
          }
        } else {
          roundAnswers.push(roundText.trim());
        }
      }
      if (!fnCalls.length || round >= 2) break;
      contents.push({ role: 'model', parts: fnCalls.map((fc) => ({ functionCall: { name: fc.name, args: fc.args } })) });
      const respParts = [];
      for (const fc of fnCalls) {
        const outJson = await runVisualToolCall(fc.id, fc.args, roundText.trim().length);
        let parsedResp = {};
        try { parsedResp = JSON.parse(outJson); } catch { parsedResp = { result: outJson }; }
        respParts.push({ functionResponse: { name: fc.name, response: parsedResp } });
      }
      contents.push({ role: 'user', parts: respParts });
    }
  } else {
    const oaMsgs = [{ role: 'system', content: sysPrompt }, ...cleanHist];
    if (images && images.length) {
      const contentArr = [{ type: 'text', text: userPayloadText || fallbackImageText }];
      for (const imgUrl of images) {
        contentArr.push({ type: 'image_url', image_url: { url: imgUrl } });
      }
      oaMsgs.push({ role: 'user', content: contentArr });
    } else {
      oaMsgs.push({ role: 'user', content: userPayloadText });
    }

    const mLow = String(modelEntry.model || '').toLowerCase();
    const baseLow = String(base || '').toLowerCase();
    const isQwen3 = /(?:^|\/)qwen3|qwq|dashscope|qianwen/i.test(`${mLow} ${baseLow}`);
    const isGlm = /glm|bigmodel\.cn/i.test(`${mLow} ${baseLow}`);
    const isGeminiCompat = /gemini/i.test(mLow);
    const isReasonerCompat =
      isGlm ||
      isGeminiCompat ||
      /\b(?:o1|o3|o4|gpt-5)|deepseek-r|reasoner|thinking|kimi-k2|claude-(?:3-7|sonnet-4|opus-4)|minimax|doubao/i.test(mLow);
    const hdrs = { 'Content-Type': 'application/json', Accept: 'text/event-stream' };
    if (key) {
      hdrs.Authorization = `Bearer ${key}`;
      if (/\.openai\.azure\.com/i.test(base)) hdrs['api-key'] = key;
    }

    let allowTools = canSearchImages;
    let allowThinkingKnob = true;
    for (let round = 0; round < 3; round++) {
      const { eff: curEff, qwenBudget, wireEffort } = _resolveDirectThinkingBudgets(effort, round);
      const reqBody = {
        model: modelEntry.model,
        messages: oaMsgs,
        stream: true,
        stream_options: { include_usage: true },
      };
      if (allowTools && round < 2) {
        reqBody.tools = [_SEARCH_VISUAL_TOOL_OPENAI];
        reqBody.tool_choice = 'auto';
      }
      if (allowThinkingKnob) {
        const isOpenRouter = /openrouter\.ai/i.test(baseLow);
        if (isOpenRouter) {
          const { gemBudget } = _resolveDirectThinkingBudgets(effort, round);
          if (curEff === 'off') {
            reqBody.reasoning = { enabled: false };
          } else {
            reqBody.reasoning = { effort: wireEffort, max_tokens: gemBudget };
          }
        } else if (isQwen3) {
          if (curEff === 'off') {
            reqBody.enable_thinking = false;
          } else {
            reqBody.enable_thinking = true;
            reqBody.thinking_budget = qwenBudget;
          }
        } else if (isGlm) {
          reqBody.reasoning_effort = curEff === 'off' ? 'minimal' : wireEffort;
        } else if (isGeminiCompat) {
          reqBody.reasoning_effort = curEff === 'off' ? 'none' : wireEffort;
        } else if (isReasonerCompat) {
          if (curEff === 'off') {
            reqBody.reasoning_effort = 'low';
          } else if (['low', 'medium', 'high'].includes(wireEffort)) {
            reqBody.reasoning_effort = wireEffort;
          }
        }
      }
      if (/^https:\/\/api\.openai\.com\b/i.test(base) && session?.id) {
        reqBody.prompt_cache_key = `kw-${String(session.id).slice(0, 24)}`;
      }

      let rawJsonAccum = '';
      let gotSseLine = false;
      let roundContent = '';
      const tcMap = new Map();

      try {
        await streamHttpLines({
          url: `${base}/chat/completions`,
          headers: hdrs,
          body: JSON.stringify(reqBody),
          signal,
          onLine: (ln) => {
            const trimmed = String(ln || '').trim();
            if (!trimmed) return;
            if (!trimmed.startsWith('data:')) {
              if (!gotSseLine) rawJsonAccum += trimmed;
              return;
            }
            gotSseLine = true;
            const raw = trimmed.slice(5).trim();
            if (!raw || raw === '[DONE]') return;
            try {
              const ev = JSON.parse(raw);
              if (ev?.usage) {
                realInputTokens = Number(ev.usage.prompt_tokens || realInputTokens);
                realOutputTokens = Number(ev.usage.completion_tokens || realOutputTokens);
                realCachedTokens = Number(
                  ev.usage.prompt_tokens_details?.cached_tokens ??
                    ev.usage.prompt_cache_hit_tokens ??
                    ev.usage.cached_tokens ??
                    realCachedTokens
                );
              }
              const deltaObj = ev?.choices?.[0]?.delta || {};
              if (Array.isArray(deltaObj.tool_calls) && deltaObj.tool_calls.length) {
                closeThinkBlock();
                for (const dtc of deltaObj.tool_calls) {
                  const idx = Number(dtc.index ?? 0);
                  if (!tcMap.has(idx)) {
                    tcMap.set(idx, { id: dtc.id || `tc_${Date.now()}_${idx}`, name: dtc.function?.name || '', arguments: '' });
                  }
                  const rec = tcMap.get(idx);
                  if (dtc.id) rec.id = dtc.id;
                  if (dtc.function?.name) rec.name = dtc.function.name;
                  if (dtc.function?.arguments) rec.arguments += dtc.function.arguments;
                }
              }
              const rDelta = extractOpenAiReasoningDelta(deltaObj);
              const cDelta = deltaObj.content || '';
              if (rDelta) {
                emitThinkDelta(rDelta);
              }
              if (cDelta) {
                closeThinkBlock();
                roundContent += cDelta;
                if (round === 0) {
                  fullAnswer += cDelta;
                  onEvent?.('text', { delta: cDelta });
                }
              }
            } catch {}
          },
        });
      } catch (toolErr) {
        closeThinkBlock();
        const errTxt = String(toolErr?.message || '');
        if (allowThinkingKnob && !roundContent && /(?:400|422|reasoning|thinking_budget|enable_thinking|unrecognized|unknown field)/i.test(errTxt)) {
          allowThinkingKnob = false;
          round -= 1;
          continue;
        }
        if (allowTools && round === 0 && !roundContent && /(?:400|422|tool|function)/i.test(errTxt)) {
          allowTools = false;
          // 网关不支持 tools 参数时平滑回退：若本轮带视觉/实图诉求则预先检索核验实图注入上下文
          if (canSearchImages && (_VISUAL_CUE_RE.test(finalUserText) || quickToggles?.visual_examples)) {
            const prefetched = await searchDirectVisualExamples(finalUserText, { limit: 2 }).catch(() => null);
            if (prefetched?.ok && prefetched.items?.length) {
              const rebuilt = buildDirectPromptParts({
                session,
                tutorName,
                rules,
                ragSnippets: rag.snippets,
                logicChain,
                effort,
                activeSkills,
                visualContinuity,
                teachingStyle: tsPrefs,
                memoryMarkdown: memoryArchive.markdown,
                quickToggles,
                visualCandidates: prefetched.items,
                canSearchImages: false,
              });
              dynamicContext = rebuilt.dynamicContext;
              userPayloadText = dynamicContext ? `${dynamicContext}\n\n${finalUserText}` : finalUserText;
              oaMsgs[0] = { role: 'system', content: rebuilt.staticSystem };
              if (typeof oaMsgs[oaMsgs.length - 1]?.content === 'string') {
                oaMsgs[oaMsgs.length - 1].content = userPayloadText;
              }
            }
          }
          round = -1;
          continue;
        }
        throw toolErr;
      }

      // 兼容部分未返回 SSE 而直接返回完整 JSON 的网关
      if (!gotSseLine && rawJsonAccum) {
        try {
          const whole = JSON.parse(rawJsonAccum);
          if (whole?.usage) {
            realInputTokens = Number(whole.usage.prompt_tokens || realInputTokens);
            realOutputTokens = Number(whole.usage.completion_tokens || realOutputTokens);
            realCachedTokens = Number(
              whole.usage.prompt_tokens_details?.cached_tokens ??
                whole.usage.prompt_cache_hit_tokens ??
                realCachedTokens
            );
          }
          const msgObj = whole?.choices?.[0]?.message || {};
          if (Array.isArray(msgObj.tool_calls)) {
            msgObj.tool_calls.forEach((tc, idx) => {
              tcMap.set(idx, {
                id: tc.id || `tc_${Date.now()}_${idx}`,
                name: tc.function?.name || 'search_visual_example',
                arguments: tc.function?.arguments || '{}',
              });
            });
          }
          const rTxt = extractOpenAiReasoningDelta(msgObj);
          const cTxt = msgObj.content || '';
          if (rTxt) {
            emitThinkDelta(rTxt);
            closeThinkBlock();
          }
          if (cTxt) {
            roundContent += cTxt;
            if (round === 0) {
              fullAnswer += cTxt;
              onEvent?.('text', { delta: cTxt });
            }
          }
        } catch {}
      }

      // 每轮结束（特别是进入工具调用前）必须闭合 <think>，防止下一轮的 reasoning_content 缺少 <think> 开头直接泄进正文输出框
      closeThinkBlock();

      if (roundContent.trim()) {
        const cleanRound = stripInlineThinkFromAnswer(roundContent);
        if (round > 0) {
          if (cleanRound) {
            const prevLen = roundAnswers.length;
            commitRoundText(cleanRound);
            if (roundAnswers.length > prevLen) {
              onEvent?.('text', { delta: (prevLen > 0 ? '\n\n' : '') + cleanRound });
            }
          }
        } else {
          roundAnswers.push(cleanRound);
        }
      }

      const calls = Array.from(tcMap.values()).filter((tc) => tc.name);
      if (!calls.length || round >= 2) break;
      oaMsgs.push({
        role: 'assistant',
        content: roundContent || null,
        tool_calls: calls.map((tc) => ({
          id: tc.id,
          type: 'function',
          function: { name: tc.name, arguments: tc.arguments || '{}' },
        })),
      });
      for (const tc of calls) {
        let parsedArgs = {};
        try { parsedArgs = JSON.parse(tc.arguments || '{}'); } catch {}
        const outJson = await runVisualToolCall(tc.id, parsedArgs, roundContent.trim().length);
        oaMsgs.push({ role: 'tool', tool_call_id: tc.id, content: outJson });
      }
    }
  }

  closeThinkBlock();

  // 彻底清理正文中内嵌的 <think>/<thought>/孤立闭合标签，以及外泄的纯文本英文 CoT 剖析草稿
  fullAnswer = stripInlineThinkFromAnswer(fullAnswer);
  if (fullAnswer) {
    const leakedHdr = /^(?:Thinking Process|Thought Process|Chain of Thought|Internal Reasoning|Internal Monologue)\s*[:：][ \t]*\r?\n([\s\S]*)$/i.exec(fullAnswer);
    const leakedEnUser =
      !leakedHdr &&
      /^(?:User(?:'s)?\s+(?:question|query|request|prompt|message)|The user(?:'s)?\s+(?:is asking|asks|wants|provided|sent))\s*[:：]?/i.test(fullAnswer) &&
      /(?:What they(?:'re| are) asking|Their questions?\s*:|Let(?:'s| me)\s+(?:analyze|break down|check|structure|draft|formulate)|I need to\s+(?:explain|answer|address))/i.test(fullAnswer);
    if (leakedHdr || leakedEnUser) {
      const splitM = /\r?\n[ \t]*(?:(?:\*\*)?(?:Final Answer|Final Response|Response|正式回答|最终回答|回复如下|给学生的回复)(?:\*\*)?\s*[:：][ \t]*\r?\n?|---+[ \t]*\r?\n(?=[\u4e00-\u9fff]))/i.exec(fullAnswer);
      if (splitM) {
        const cotPrefix = fullAnswer.slice(0, splitM.index).trim();
        if (cotPrefix) reasoningBuf += (reasoningBuf ? '\n' : '') + cotPrefix;
        fullAnswer = fullAnswer.slice(splitM.index + splitM[0].length).trim();
        onEvent?.('text_replace', { text: fullAnswer });
      } else {
        reasoningBuf += (reasoningBuf ? '\n' : '') + fullAnswer.trim();
        fullAnswer = '';
        onEvent?.('text_replace', { text: '' });
      }
    }
  }

  // 空正文（仅思考无正文，或正文整段为外泄 CoT 被拦下）自动静默续写守卫：关闭思考重试 1 步，绝不落库空白回复或裸思维链
  if (!fullAnswer.trim() && reasoningBuf.trim() && !signal?.aborted) {
    try {
      const recoveryPrompt =
        uiLang === 'en'
          ? `The previous internal reasoning did not emit a learner-facing answer. Based on the learner's message below, output the complete final answer directly now (no <think> tags):\n\n${finalUserText}`
          : `刚才的内部思考未向学习者输出正式正文。请直接针对学习者下面的问题输出完整、清晰的最终回答（不要再输出思考标签或英文自言自语）：\n\n${finalUserText}`;
      const recRes = await completeDirectJsonTurn({
        systemPrompt: sysPrompt,
        userPrompt: recoveryPrompt,
        modelEntry,
        maxTokens: 4096,
        signal,
      });
      const recTxt = stripInlineThinkFromAnswer(recRes?.text || '');
      if (recTxt) {
        fullAnswer = recTxt;
        onEvent?.('text_replace', { text: fullAnswer });
      }
    } catch {}
    if (!fullAnswer.trim()) {
      fullAnswer =
        uiLang === 'en'
          ? '(Thinking finished without emitting a final answer. Please retry or rephrase your question.)'
          : '（本轮思考完成后暂未生成正文，请点击重新生成或换个问法继续。）';
      onEvent?.('text_replace', { text: fullAnswer });
    }
  }

  // 未闭合分步白板 SVG 收口保护（防手机直连模型截断吞掉后续推导或渲染坏块）
  const repairedAnswer = closeUnclosedStepboardBlocksDirect(fullAnswer);
  if (repairedAnswer !== fullAnswer) {
    fullAnswer = repairedAnswer;
    onEvent?.('text_replace', { text: fullAnswer });
  }

  const safeReasoningBuf = stripLiteralThinkTags(reasoningBuf).trim();
  const combinedAssistant = safeReasoningBuf ? `<think>${safeReasoningBuf}</think>\n\n${fullAnswer}` : fullAnswer;
  const inTokens = realInputTokens || Math.ceil((sysPrompt.length + usedChars + userPayloadText.length) * 0.62);
  const outTokens = realOutputTokens || Math.ceil(combinedAssistant.length * 0.62);
  const sysTokens = Math.ceil(sysPrompt.length * 0.62);
  const usagePayload = {
    model: modelEntry.name,
    input: inTokens,
    output: outTokens,
    cached: realCachedTokens,
    prefix_reused: cleanHist.length >= 2,
    window_limit: winLimit,
    breakdown: {
      static_prefix: sysTokens,
      system_prompt: sysTokens,
      tools_and_subagents: 0,
      memory_and_rag: Math.ceil(dynamicContext.length * 0.6),
      history: Math.max(0, inTokens - sysTokens),
      output: outTokens,
    },
  };
  onEvent?.('usage', usagePayload);

  // 首轮对话自动提炼简洁会话标题
  if ((!session?.title || session.title === '新对话' || session.title.endsWith('会话')) && finalUserText) {
    const cleanTitle = finalUserText
      .replace(/[\r\n#>*`\[\]]+/g, ' ')
      .trim()
      .slice(0, 18);
    if (cleanTitle) {
      onEvent?.('title', { title: cleanTitle });
    }
  }

  return {
    assistantContent: combinedAssistant,
    cleanAnswer: fullAnswer,
    thinking: reasoningBuf.trim(),
    sources: rag.sources,
    usage: usagePayload,
  };
}
