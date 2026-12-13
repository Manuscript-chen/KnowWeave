/* 手机/桌面跨端配对二维码扫码器：实时后置相机扫码 + 相册/拍照识别双路径（离线 jsQR + 原生 BarcodeDetector） */
import { esc, toast, openModal } from './ui.js?v=84';
import { ICONS } from './icons.js?v=84';

let _jsqrLoading = null;

function loadJsQr() {
 if (typeof window !== 'undefined' && typeof window.jsQR === 'function') {
  return Promise.resolve(window.jsQR);
 }
 if (_jsqrLoading) return _jsqrLoading;
 _jsqrLoading = new Promise((resolve) => {
  try {
   const script = document.createElement('script');
   script.src = new URL('../vendor/jsqr.js', import.meta.url).href;
   script.async = true;
   script.onload = () => resolve(typeof window.jsQR === 'function' ? window.jsQR : null);
   script.onerror = () => resolve(null);
   document.head.appendChild(script);
  } catch {
   resolve(null);
  }
 });
 return _jsqrLoading;
}

export async function decodeQrFromCanvas(canvas) {
 if (!canvas || !canvas.width || !canvas.height) return '';
 // 1. 优先用浏览器原生 BarcodeDetector（Android WebView / Chrome 硬件加速）
 if (typeof window !== 'undefined' && 'BarcodeDetector' in window) {
  try {
   const det = new window.BarcodeDetector({ formats: ['qr_code'] });
   const hits = await det.detect(canvas);
   const raw = hits?.[0]?.rawValue;
   if (raw && String(raw).trim()) return String(raw).trim();
  } catch {}
 }
 // 2. 离线纯 JS 解码器兜底（jsQR）
 const jsqr = await loadJsQr();
 if (typeof jsqr === 'function') {
  try {
   const ctx = canvas.getContext('2d', { willReadFrequently: true });
   if (!ctx) return '';
   const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
   const res = jsqr(imgData.data, imgData.width, imgData.height, { inversionAttempts: 'attemptBoth' });
   if (res?.data && String(res.data).trim()) return String(res.data).trim();
  } catch {}
 }
 return '';
}

export async function decodeQrFromFile(file) {
 if (!file) return '';
 const dataUrl = await new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(String(reader.result || ''));
  reader.onerror = () => reject(new Error('读取图片失败'));
  reader.readAsDataURL(file);
 });
 const img = await new Promise((resolve, reject) => {
  const el = new Image();
  el.onload = () => resolve(el);
  el.onerror = () => reject(new Error('图片格式无法解析'));
  el.src = dataUrl;
 });
 const maxSide = 960;
 const natW = img.naturalWidth || img.width || 320;
 const natH = img.naturalHeight || img.height || 320;
 const scale = Math.min(1, maxSide / Math.max(natW, natH));
 const pad = 28;
 const drawW = Math.max(64, Math.round(natW * scale));
 const drawH = Math.max(64, Math.round(natH * scale));
 const cv = document.createElement('canvas');
 cv.width = drawW + pad * 2;
 cv.height = drawH + pad * 2;
 const ctx = cv.getContext('2d', { willReadFrequently: true });
 ctx.fillStyle = '#FFFFFF';
 ctx.fillRect(0, 0, cv.width, cv.height);
 ctx.drawImage(img, pad, pad, drawW, drawH);
 return decodeQrFromCanvas(cv);
}

/**
 * 打开扫码弹窗：自动尝试开启后置相机实时扫电脑端配对码二维码，同时支持拍照/相册选图识别。
 */
export function openQrScannerModal({ onScanned, onFallbackManual } = {}) {
 let stream = null;
 let scanTimer = 0;
 let closed = false;
 let facingMode = 'environment';
 let scanningBusy = false;

 const stopCamera = () => {
  if (scanTimer) {
   clearInterval(scanTimer);
   scanTimer = 0;
  }
  if (stream) {
   try {
    stream.getTracks().forEach((t) => t.stop());
   } catch {}
   stream = null;
  }
 };

 openModal({
  title: '扫电脑二维码配对',
  width: 440,
  bodyHTML: `
   <div class="qr-scan-shell">
    <div class="qr-scan-stage" id="qrScanStage">
     <video id="qrScanVideo" playsinline autoplay muted></video>
     <div class="qr-scan-reticle" aria-hidden="true">
      <span class="qsr-c tl"></span>
      <span class="qsr-c tr"></span>
      <span class="qsr-c bl"></span>
      <span class="qsr-c br"></span>
     </div>
     <div class="qr-scan-fallback hidden" id="qrScanFallback">
      <div style="font-weight:600;font-size:13.5px;margin-bottom:4px" id="qrFallbackTitle">正在启动相机…</div>
      <div class="tiny" id="qrFallbackDesc" style="line-height:1.6">如果当前环境打不开实时摄像头，可以直接点下方 拍照 / 从相册选二维码 来扫电脑屏幕上的二维码。</div>
     </div>
    </div>
    <div class="tiny" id="qrScanStatus" style="text-align:center;line-height:1.5">对准电脑端 设置 → 同步与状态 → 连接手机与同步 里的二维码，扫到后会自动连上。</div>
    <input type="file" id="qrPhotoFileInp" accept="image/*" style="display:none">
    <div style="display:flex;gap:8px;flex-wrap:wrap;justify-content:center">
     <button type="button" class="btn primary sm" id="btnQrPickImage">${ICONS.upload || ''}<span>拍照 / 从相册选二维码</span></button>
     <button type="button" class="btn sm ghost" id="btnQrSwitchCam">切换镜头</button>
     ${onFallbackManual ? `<button type="button" class="btn sm ghost" id="btnQrManualCode">改用粘贴配对码</button>` : ''}
    </div>
   </div>
  `,
  footHTML: `<button type="button" class="btn ghost" id="btnQrClose">取消</button>`,
  onClose: () => {
   closed = true;
   stopCamera();
  },
  onMount: (mRoot, close) => {
   const videoEl = mRoot.querySelector('#qrScanVideo');
   const fbBox = mRoot.querySelector('#qrScanFallback');
   const fbTitle = mRoot.querySelector('#qrFallbackTitle');
   const fbDesc = mRoot.querySelector('#qrFallbackDesc');
   const statusEl = mRoot.querySelector('#qrScanStatus');
   const fileInp = mRoot.querySelector('#qrPhotoFileInp');
   const workCv = document.createElement('canvas');

   const finishWithCode = async (rawCode) => {
    const code = String(rawCode || '').trim();
    if (!code || closed) return;
    closed = true;
    stopCamera();
    close();
    if (typeof onScanned === 'function') {
     await onScanned(code);
    }
   };

   const showFallback = (title, desc) => {
    fbBox?.classList.remove('hidden');
    if (fbTitle) fbTitle.textContent = title;
    if (fbDesc) fbDesc.textContent = desc;
   };

   const startCamera = async () => {
    stopCamera();
    if (closed) return;
    loadJsQr(); // 提前并行加载离线解码器
    if (!navigator.mediaDevices?.getUserMedia) {
     showFallback(
      '当前页面不支持直接调起实时镜头',
      '点下方 拍照 / 从相册选二维码，直接拍下或选出电脑屏幕上的二维码图片就能识别。'
     );
     return;
    }
    try {
     stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: facingMode }, width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
     });
     if (closed) {
      stopCamera();
      return;
     }
     fbBox?.classList.add('hidden');
     videoEl.srcObject = stream;
     await videoEl.play().catch(() => {});
     if (statusEl) statusEl.textContent = '相机已就绪，请将电脑屏幕上的二维码放入取景框内…';

     scanTimer = setInterval(async () => {
      if (closed || scanningBusy || !videoEl || videoEl.readyState < 2) return;
      const vw = videoEl.videoWidth || 0;
      const vh = videoEl.videoHeight || 0;
      if (!vw || !vh) return;
      scanningBusy = true;
      try {
       const scale = Math.min(1, 720 / Math.max(vw, vh));
       workCv.width = Math.max(120, Math.round(vw * scale));
       workCv.height = Math.max(120, Math.round(vh * scale));
       const ctx = workCv.getContext('2d', { willReadFrequently: true });
       ctx.drawImage(videoEl, 0, 0, workCv.width, workCv.height);
       const decoded = await decodeQrFromCanvas(workCv);
       if (decoded) {
        await finishWithCode(decoded);
       }
      } finally {
       scanningBusy = false;
      }
     }, 180);
    } catch (err) {
     const msg = String(err?.name || err?.message || '');
     const denied = /NotAllowed|Permission/i.test(msg);
     showFallback(
      denied ? '未获得相机权限' : '未检测到可用摄像头',
      denied
       ? '请在系统设置里允许知络使用相机，或直接点下方 拍照 / 从相册选二维码 识别图片。'
       : '可直接点下方 拍照 / 从相册选二维码 识别电脑二维码截图或照片。'
     );
    }
   };

   mRoot.querySelector('#btnQrClose')?.addEventListener('click', () => {
    closed = true;
    stopCamera();
    close();
   });
   mRoot.querySelector('#btnQrSwitchCam')?.addEventListener('click', () => {
    facingMode = facingMode === 'environment' ? 'user' : 'environment';
    startCamera();
   });
   mRoot.querySelector('#btnQrManualCode')?.addEventListener('click', () => {
    closed = true;
    stopCamera();
    close();
    onFallbackManual?.();
   });
   mRoot.querySelector('#btnQrPickImage')?.addEventListener('click', () => {
    fileInp?.click();
   });
   fileInp?.addEventListener('change', async () => {
    const f = fileInp.files?.[0];
    fileInp.value = '';
    if (!f) return;
    if (statusEl) statusEl.textContent = '正在识别图片中的二维码…';
    try {
     const decoded = await decodeQrFromFile(f);
     if (decoded) {
      await finishWithCode(decoded);
     } else {
      if (statusEl) statusEl.textContent = '图片里没有识别到二维码，请拍清楚电脑上的二维码或换一张再试。';
      toast('未识别到二维码，请拍清二维码后重试', '△');
     }
    } catch (e) {
     if (statusEl) statusEl.textContent = e?.message || '解析二维码图片失败';
     toast(e?.message || '解析二维码图片失败', '✕');
    }
   });

   startCamera();
  },
 });
}
