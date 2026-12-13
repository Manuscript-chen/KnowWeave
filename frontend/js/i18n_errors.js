/* 知络 KnowWeave · 模块化双语结构化错误与状态通知词典（zh-CN / en）
 * - 统一承载后端 AppError.error_code 与 SSE error/notice 通知码的前端本地化渲染
 * - 支持 {key} 参数插值；未命中已知错误码时平滑回退至 detail / message
 * - 严格保持 zh-CN 与 en 键集合 100% 对等且零重复键
 */

export const ERROR_MESSAGES = {
  'zh-CN': {
    ERR_UNKNOWN: '发生未知错误，请稍后重试',
    ERR_INTERNAL: '服务内部处理异常：{reason}',
    ERR_INVALID_REQUEST: '请求格式无效，请检查输入参数',
    ERR_INVALID_PARAM: '参数 {field} 无效',
    ERR_MISSING_PARAM: '缺少必填参数：{field}',
    ERR_OUT_OF_RANGE: '参数 {field} 超出允许范围（{min}–{max}）',
    ERR_VALIDATION: '输入校验未通过：{reason}',
    ERR_UNAUTHORIZED: '身份认证失败或凭证已过期，请重新配对或检查密钥',
    ERR_FORBIDDEN: '当前操作未被授权：{target}',
    ERR_NOT_FOUND: '未找到请求的资源：{resource}',
    ERR_CONFLICT: '操作与当前状态冲突：{reason}',
    ERR_RATE_LIMITED: '请求过于频繁，请在 {seconds} 秒后重试',
    ERR_QUOTA_EXCEEDED: '今日配额已达上限（已用 {used} / 上限 {limit}）',
    ERR_HTTP_STATUS: '服务响应异常（HTTP {status}）',
    ERR_NETWORK_ERROR: '网络连接失败，请检查本地服务或网络状态',
    ERR_NETWORK_TIMEOUT: '请求超时（{seconds} 秒），请检查后台服务或网络连接',
    ERR_OFFLINE_UNCONFIGURED: '当前尚未连接电脑或配置可用模型，请先前往设置完成连接或密钥配置',
    ERR_MOBILE_LOOPBACK: '手机端不能填写本机回环地址，请使用自动发现或电脑配对码',
    ERR_AIRGAPPED_OFFLINE: '当前处于纯断网模式，已拦截外部网络请求',
    ERR_PRIVATE_VAULT_ISOLATED: '私密目录内容受隔离保护，无法参与该外部或索引操作',
    ERR_SSRF_BLOCKED: '目标地址属于受限内网或非法网段，已按安全策略拦截',
    ERR_FILE_NOT_FOUND: '文件不存在：{path}',
    ERR_FILE_TOO_LARGE: '文件体积超出限制（最大 {max_mb} MB）',
    ERR_UNSUPPORTED_FORMAT: '不支持的文件或数据格式：{format}',
    ERR_PERMISSION_DENIED: '没有权限访问或修改：{target}',
    ERR_PERMISSION_EXPIRED: '该工具执行授权已过期或已处理，请重新发起确认',
    ERR_STREAM_FAILED: '流式生成连接中断：{reason}',
    ERR_MODEL_UNAVAILABLE: '当前模型服务暂不可用（{provider}），请检查密钥与网络设置',
  },
  en: {
    ERR_UNKNOWN: 'An unexpected error occurred. Please try again later.',
    ERR_INTERNAL: 'Internal service error: {reason}',
    ERR_INVALID_REQUEST: 'Invalid request payload. Please verify your input.',
    ERR_INVALID_PARAM: 'Invalid parameter: {field}',
    ERR_MISSING_PARAM: 'Missing required parameter: {field}',
    ERR_OUT_OF_RANGE: 'Parameter {field} is out of range ({min}-{max}).',
    ERR_VALIDATION: 'Validation failed: {reason}',
    ERR_UNAUTHORIZED: 'Authentication failed or credentials expired. Please re-pair or check your API key.',
    ERR_FORBIDDEN: 'Operation not permitted: {target}',
    ERR_NOT_FOUND: 'Requested resource not found: {resource}',
    ERR_CONFLICT: 'Request conflicts with current state: {reason}',
    ERR_RATE_LIMITED: 'Too many requests. Please retry in {seconds} seconds.',
    ERR_QUOTA_EXCEEDED: 'Daily quota exceeded ({used} / {limit}).',
    ERR_HTTP_STATUS: 'Server returned an error (HTTP {status}).',
    ERR_NETWORK_ERROR: 'Network connection failed. Please check the local backend or network.',
    ERR_NETWORK_TIMEOUT: 'Request timed out after {seconds}s. Please check the backend service or network.',
    ERR_OFFLINE_UNCONFIGURED: 'No paired desktop or model key configured yet. Open Settings to connect or add an API key.',
    ERR_MOBILE_LOOPBACK: 'Mobile shell cannot use a loopback address. Use auto-discovery or scan the desktop pairing code.',
    ERR_AIRGAPPED_OFFLINE: 'Airgapped offline mode is active; external network requests are blocked.',
    ERR_PRIVATE_VAULT_ISOLATED: 'Private Vault content is isolated and excluded from this operation.',
    ERR_SSRF_BLOCKED: 'Target address points to a restricted network range and was blocked by security policy.',
    ERR_FILE_NOT_FOUND: 'File not found: {path}',
    ERR_FILE_TOO_LARGE: 'File size exceeds the maximum limit ({max_mb} MB).',
    ERR_UNSUPPORTED_FORMAT: 'Unsupported file or data format: {format}',
    ERR_PERMISSION_DENIED: 'Permission denied for target: {target}',
    ERR_PERMISSION_EXPIRED: 'Tool approval request expired or already resolved. Please retry.',
    ERR_STREAM_FAILED: 'Streaming response interrupted: {reason}',
    ERR_MODEL_UNAVAILABLE: 'Model provider unavailable ({provider}). Check your API key and network settings.',
  },
};

export function normalizeErrorLang(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (s.startsWith('en') || s.startsWith('ja') || s === 'jp') return 'en';
  return 'zh-CN';
}

export function interpolateMessage(template, params = {}) {
  if (template === null || template === undefined) return '';
  const str = String(template);
  if (!params || typeof params !== 'object') return str;
  return str.replace(/\{([A-Za-z0-9_.-]+)\}/g, (match, key) => {
    if (Object.prototype.hasOwnProperty.call(params, key) && params[key] !== undefined && params[key] !== null) {
      return String(params[key]);
    }
    return match;
  });
}

export function formatErrorCode(errorCode, params = {}, lang = 'zh-CN', fallback = '') {
  const code = String(errorCode || '').trim();
  if (!code) return String(fallback || '');
  const normLang = normalizeErrorLang(lang);
  const dict = ERROR_MESSAGES[normLang] || ERROR_MESSAGES['zh-CN'];
  const template = dict[code] ?? ERROR_MESSAGES.en[code] ?? ERROR_MESSAGES['zh-CN'][code];
  if (template !== undefined) {
    return interpolateMessage(template, params);
  }
  return String(fallback || code);
}

export function formatApiError(errOrPayload, lang = 'zh-CN') {
  if (errOrPayload === null || errOrPayload === undefined) return '';
  if (typeof errOrPayload === 'string') return errOrPayload;
  if (typeof errOrPayload !== 'object') return String(errOrPayload);

  const code = String(
    errOrPayload.error_code ||
      errOrPayload.errorCode ||
      errOrPayload.notice_code ||
      errOrPayload.noticeCode ||
      ''
  ).trim();
  const params =
    errOrPayload.params && typeof errOrPayload.params === 'object' ? errOrPayload.params : {};
  const fallback =
    errOrPayload.detail ||
    errOrPayload.message ||
    errOrPayload.reason ||
    errOrPayload.error ||
    '';

  if (code) {
    const dict = ERROR_MESSAGES[normalizeErrorLang(lang)] || ERROR_MESSAGES['zh-CN'];
    const hasKnown =
      Object.prototype.hasOwnProperty.call(dict, code) ||
      Object.prototype.hasOwnProperty.call(ERROR_MESSAGES.en, code) ||
      Object.prototype.hasOwnProperty.call(ERROR_MESSAGES['zh-CN'], code);
    if (hasKnown) {
      return formatErrorCode(code, params, lang, fallback);
    }
  }
  return String(fallback || code || '');
}
