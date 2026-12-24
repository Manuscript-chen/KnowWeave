/* 知络 KnowWeave · 宿主桥接深模块（Android WebView 原生 KV 持久化、原生流式 HTTP 与 Web Fetch 透明降级） */

const _nativeCallbacks = new Map();
if (typeof window !== 'undefined') {
  window.__kwOnNativeStream = (reqId, kind, payload) => {
    const cb = _nativeCallbacks.get(reqId);
    if (cb) cb(kind, payload);
  };
  window.__kwOnNativeStreamBatch = (batch) => {
    if (!Array.isArray(batch)) return;
    for (let i = 0; i < batch.length; i++) {
      const item = batch[i];
      if (!Array.isArray(item) || item.length < 2) continue;
      const cb = _nativeCallbacks.get(item[0]);
      if (cb) cb(item[1], item[2] ?? '');
    }
  };
  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') {
        try {
          window.KnowWeaveNative?.drainPendingStreamEvents?.();
        } catch {}
      }
    });
  }
}

export function setNativeBackgroundWork(active, label = '') {
  try {
    window.KnowWeaveNative?.setBackgroundTaskActive?.(Boolean(active), String(label || ''));
  } catch {}
}

export function drainNativeStreamEvents() {
  try {
    window.KnowWeaveNative?.drainPendingStreamEvents?.();
  } catch {}
}

export function nativeStorageSet(key, strVal) {
  try {
    if (strVal === null || strVal === undefined) localStorage.removeItem(key);
    else localStorage.setItem(key, String(strVal));
  } catch {}
  try {
    window.KnowWeaveNative?.setItem?.(key, strVal === null || strVal === undefined ? '' : String(strVal));
  } catch {}
}

export function nativeStorageGet(key) {
  try {
    const nVal = window.KnowWeaveNative?.getItem?.(key);
    if (nVal && String(nVal).trim()) {
      try {
        if (!localStorage.getItem(key)) localStorage.setItem(key, nVal);
      } catch {}
      return String(nVal);
    }
  } catch {}
  try {
    return localStorage.getItem(key) || '';
  } catch {
    return '';
  }
}

export async function nativeSafeFetch({ url, method = 'GET', headers = {}, body = '', timeoutMs = 20000 } = {}) {
  const hasNative = typeof window !== 'undefined' && Boolean(window.KnowWeaveNative?.startStream);
  if (hasNative) {
    const reqId = `nsync_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    return new Promise((resolve, reject) => {
      let settled = false;
      let status = 200;
      const lines = [];
      const timer = timeoutMs
        ? setTimeout(() => {
            if (settled) return;
            settled = true;
            _nativeCallbacks.delete(reqId);
            try {
              window.KnowWeaveNative.cancelStream(reqId);
            } catch {}
            const err = new Error('网络请求超时');
            err.name = 'AbortError';
            reject(err);
          }, timeoutMs)
        : null;
      const finish = (fn, arg) => {
        if (settled) return;
        settled = true;
        if (timer) clearTimeout(timer);
        _nativeCallbacks.delete(reqId);
        fn(arg);
      };
      _nativeCallbacks.set(reqId, (kind, payload) => {
        if (kind === 'open') {
          status = Number(payload) || 200;
        } else if (kind === 'line') {
          lines.push(String(payload ?? ''));
        } else if (kind === 'done') {
          finish(resolve, { ok: status >= 200 && status < 300, status, text: lines.join('\n') });
        } else if (kind === 'http_error') {
          const idx = String(payload).indexOf(':');
          const code = idx > 0 ? Number(payload.slice(0, idx)) || 500 : 500;
          const detail = idx > 0 ? payload.slice(idx + 1) : String(payload || '');
          finish(resolve, { ok: false, status: code, text: detail });
        } else if (kind === 'error') {
          finish(reject, new Error(String(payload || '网络连接失败')));
        }
      });
      window.KnowWeaveNative.startStream(reqId, url, method, JSON.stringify(headers || {}), String(body || ''));
    });
  }
  const ctrl = new AbortController();
  const timer = timeoutMs ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  try {
    const res = await fetch(url, {
      method,
      headers,
      body: method === 'GET' || method === 'HEAD' ? undefined : body,
      signal: ctrl.signal,
    });
    const text = await res.text().catch(() => '');
    return { ok: res.ok, status: res.status, text };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

export async function streamHttpLines({ url, method = 'POST', headers = {}, body = '', signal, onLine }) {
  const hasNative = typeof window !== 'undefined' && Boolean(window.KnowWeaveNative?.startStream);
  if (hasNative) {
    const reqId = `nreq_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    return new Promise((resolve, reject) => {
      let aborted = false;
      const cleanup = () => {
        _nativeCallbacks.delete(reqId);
        signal?.removeEventListener?.('abort', onAbort);
      };
      const onAbort = () => {
        aborted = true;
        cleanup();
        try {
          window.KnowWeaveNative.cancelStream(reqId);
        } catch {}
        const err = new Error('已停止生成');
        err.name = 'AbortError';
        reject(err);
      };
      if (signal?.aborted) {
        onAbort();
        return;
      }
      signal?.addEventListener?.('abort', onAbort, { once: true });

      _nativeCallbacks.set(reqId, (kind, payload) => {
        if (aborted) return;
        if (kind === 'line') {
          onLine?.(payload);
        } else if (kind === 'done') {
          cleanup();
          resolve();
        } else if (kind === 'http_error') {
          cleanup();
          const idx = String(payload).indexOf(':');
          const code = idx > 0 ? payload.slice(0, idx) : 'HTTP';
          const detail = idx > 0 ? payload.slice(idx + 1) : payload;
          let msg = `模型接口返回异常 (${code})`;
          try {
            const j = JSON.parse(detail);
            msg = j?.error?.message || j?.message || j?.detail || msg;
          } catch {
            if (detail) msg = `${msg}：${String(detail).slice(0, 140)}`;
          }
          reject(new Error(msg));
        } else if (kind === 'error') {
          cleanup();
          reject(new Error(payload || '连接模型服务失败，请检查网络或配置'));
        }
      });

      window.KnowWeaveNative.startStream(reqId, url, method, JSON.stringify(headers), body);
    });
  }

  // Web / 桌面浏览器回退标准 Fetch ReadableStream
  const res = await fetch(url, {
    method,
    headers,
    body: method === 'GET' ? undefined : body,
    signal,
  });
  if (!res.ok) {
    const errTxt = await res.text().catch(() => '');
    let msg = `模型接口异常 (HTTP ${res.status})`;
    try {
      const j = JSON.parse(errTxt);
      msg = j?.error?.message || j?.message || msg;
    } catch {
      if (errTxt) msg = `${msg}：${errTxt.slice(0, 140)}`;
    }
    throw new Error(msg);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = '';
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf('\n')) >= 0) {
      const ln = buf.slice(0, nl).replace(/\r$/, '');
      buf = buf.slice(nl + 1);
      onLine?.(ln);
    }
  }
  if (buf.trim()) onLine?.(buf.replace(/\r$/, ''));
}
