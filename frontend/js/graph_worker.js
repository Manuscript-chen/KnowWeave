/* 知识脉络 Web Worker + WebAssembly 零分配高性能物理布局内核 (frontend/wasm/physics.wasm)
 * 迭代优化：
 * 1. ForceAtlas2 质量加权排斥（学科枢纽/高连接度分支自动撑开领域留白，叶节点与待建双链紧凑环绕）
 * 2. 跨学科连边柔性解耦（防止跨学科关联边将独立星系拉扯坍缩成中心毛球）
 * 3. 空间网格 O(N) 局部精确排斥 + 学科星系锚点引力 + 动能早停
 */
let wasmExports = null;
let cachedBuf = null;
let memF64 = null;

async function ensureWasm() {
  if (wasmExports) return true;
  try {
    const wasmUrl = new URL('../wasm/physics.wasm?v=84', self.location.href);
    const res = await fetch(wasmUrl);
    if (!res.ok) return false;
    const bytes = await res.arrayBuffer();
    const { instance } = await WebAssembly.instantiate(bytes);
    wasmExports = instance.exports;
    cachedBuf = wasmExports.memory.buffer;
    memF64 = new Float64Array(cachedBuf);
    return true;
  } catch {
    return false;
  }
}

function clampNum(v, lo, hi, fallback) {
  const n = Number(v);
  if (!Number.isFinite(n)) return fallback;
  return Math.max(lo, Math.min(hi, n));
}

onmessage = async (ev) => {
  const { id, nodes, edges, centers, forces } = ev.data;
  const n = nodes.length;
  if (n === 0) {
    postMessage({ id, positions: [], wasm: false, stepsRun: 0 });
    return;
  }

  const fCfg = forces || {};
  const centerScale = clampNum(fCfg.center, 0.15, 3.0, 1.0);
  const repelScale = clampNum(fCfg.repel, 0.25, 3.0, 1.0);
  const linkScale = clampNum(fCfg.link, 0.2, 3.0, 1.0);
  const distScale = clampNum(fCfg.distance, 0.45, 2.2, 1.0);

  // 自适应迭代步数：小图精雕，中大图（300~1200+ 节点）迅速收敛且充分展开簇间留白
  const defaultSteps = n <= 80 ? 180 : n <= 240 ? 140 : n <= 550 ? 108 : 74;
  const steps = Math.min(ev.data.steps || defaultSteps, defaultSteps);
  const hasWasm = n <= 90 ? await ensureWasm() : false;

  const x = new Float64Array(n);
  const y = new Float64Array(n);
  const vx = new Float64Array(n);
  const vy = new Float64Array(n);
  const cx = new Float64Array(n);
  const cy = new Float64Array(n);
  const gravMul = new Float64Array(n);
  const mass = new Float64Array(n);
  const subjId = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    x[i] = nodes[i].x;
    y[i] = nodes[i].y;
    const c = centers[i];
    cx[i] = c ? c[0] : 0;
    cy[i] = c ? c[1] : 0;
    gravMul[i] = nodes[i].anchorWeight ? clampNum(nodes[i].anchorWeight, 0.35, 3.2, 1.0) : 1.0;
    mass[i] = nodes[i].mass ? clampNum(nodes[i].mass, 0.42, 4.0, 1.0) : 1.0;
    subjId[i] = Number.isInteger(nodes[i].subjIdx) ? nodes[i].subjIdx : -1;
  }

  // 预打包边表为连续类型数组（SoA 布局，对跨学科双链深度解耦拉力，防止高频跨目录引用将单篇笔记拽出所属学科簇）
  const m = edges.length;
  const capDenseNoteLinks = m > 180 || n > 90;
  const noteEdgeDeg = capDenseNoteLinks ? new Uint16Array(n) : null;
  const maxNoteDeg = m > 8000 ? 5 : 7;
  const eSrc = new Int32Array(m);
  const eDst = new Int32Array(m);
  const eRest = new Float64Array(m);
  const eStiff = new Float64Array(m);
  let validM = 0;
  for (let idx = 0; idx < m; idx++) {
    const e = edges[idx];
    if (e.si < 0 || e.ti < 0 || e.si >= n || e.ti >= n) continue;
    const t = e.type || '';
    const crossSubject =
      subjId[e.si] >= 0 && subjId[e.ti] >= 0 && subjId[e.si] !== subjId[e.ti];
    if (capDenseNoteLinks && (t === 'note_wikilink' || t === 'note_link' || t === 'unresolved_link' || t === 'relates')) {
      const lim = crossSubject ? 3 : maxNoteDeg;
      if (noteEdgeDeg[e.si] >= lim && noteEdgeDeg[e.ti] >= lim) continue;
      noteEdgeDeg[e.si]++;
      noteEdgeDeg[e.ti]++;
    }
    eSrc[validM] = e.si;
    eDst[validM] = e.ti;
    let baseRest = 128;
    let baseStiff = 0.034;
    if (t === 'tag_note') {
      baseRest = 64;
      baseStiff = 0.068;
    } else if (t === 'part') {
      baseRest = 104;
      baseStiff = 0.058;
    } else if (t === 'subj_contains') {
      baseRest = 132;
      baseStiff = 0.052;
    } else if (t === 'unresolved_link') {
      baseRest = 54;
      baseStiff = 0.056;
    } else if (t === 'note_wikilink' || t === 'note_link') {
      baseRest = 94;
      baseStiff = capDenseNoteLinks ? 0.026 : 0.036;
    } else if (t === 'idea') {
      baseRest = 215;
      baseStiff = 0.014;
    } else if (t === 'cross') {
      baseRest = 265;
      baseStiff = 0.014;
    }
    if (crossSubject) {
      baseRest *= 1.85;
      baseStiff *= (t === 'note_wikilink' || t === 'note_link' || t === 'relates') ? 0.055 : 0.22;
    }
    eRest[validM] = baseRest * distScale;
    eStiff[validM] = baseStiff * linkScale;
    validM++;
  }

  // 空间网格加速结构（n > 180 时使用，带节点质量权重，杜绝退化回 O(N^2)）
  const useWasm = hasWasm && n <= 90;
  const useSpatialGrid = !useWasm && n > 180;
  const cellSize = n > 650 ? 290 : 330;
  const invCell = 1 / cellSize;
  const cutoff2 = (cellSize * 1.46) * (cellSize * 1.46);
  const maxPerCell = n > 650 ? 22 : 32;

  let stepsRun = 0;
  for (let s = 0; s < steps; s++) {
    stepsRun = s + 1;
    const alpha = Math.max(0.04, 1 - s / steps);
    const repK = (n > 180 ? 8900.0 : 7400.0) * repelScale * alpha;

    if (useWasm) {
      if (wasmExports.memory.buffer !== cachedBuf) {
        cachedBuf = wasmExports.memory.buffer;
        memF64 = new Float64Array(cachedBuf);
      }
      memF64.set(x, 0);
      memF64.set(y, n);
      memF64.set(vx, 2 * n);
      memF64.set(vy, 3 * n);
      wasmExports.step_repulsion(n, repK);
      vx.set(memF64.subarray(2 * n, 3 * n));
      vy.set(memF64.subarray(3 * n, 4 * n));
    } else if (useSpatialGrid) {
      const buckets = new Map();
      for (let i = 0; i < n; i++) {
        const gx = Math.floor(x[i] * invCell);
        const gy = Math.floor(y[i] * invCell);
        const key = (gx + 32768) * 65536 + (gy + 32768);
        let arr = buckets.get(key);
        if (!arr) {
          arr = [];
          buckets.set(key, arr);
        }
        arr.push(i);
      }
      for (let i = 0; i < n; i++) {
        const xi = x[i];
        const yi = y[i];
        const mi = mass[i];
        const gx = Math.floor(xi * invCell);
        const gy = Math.floor(yi * invCell);
        let vxi = vx[i];
        let vyi = vy[i];
        for (let ox = -1; ox <= 1; ox++) {
          for (let oy = -1; oy <= 1; oy++) {
            const arr = buckets.get((gx + ox + 32768) * 65536 + (gy + oy + 32768));
            if (!arr) continue;
            const lim = arr.length > maxPerCell ? maxPerCell : arr.length;
            const stepK = arr.length > maxPerCell ? Math.max(1, Math.floor(arr.length / maxPerCell)) : 1;
            const scaleBoost = stepK > 1 ? Math.min(2.4, stepK * 0.75) : 1.0;
            for (let k = 0, tested = 0; k < arr.length && tested < lim; k += stepK, tested++) {
              const j = arr[k];
              if (j <= i) continue;
              const dx = xi - x[j];
              const dy = yi - y[j];
              const d2 = dx * dx + dy * dy + 196.0;
              if (d2 > cutoff2) continue;
              const invD = 1.0 / Math.sqrt(d2);
              const pairMass = mi * mass[j];
              const f = Math.min(54.0, ((repK * pairMass * scaleBoost) / d2) * invD);
              const fx = dx * f;
              const fy = dy * f;
              vxi += fx;
              vyi += fy;
              vx[j] -= fx;
              vy[j] -= fy;
            }
          }
        }
        vx[i] = vxi;
        vy[i] = vyi;
      }
    } else {
      for (let i = 0; i < n; i++) {
        const xi = x[i];
        const yi = y[i];
        const mi = mass[i];
        let vxi = vx[i];
        let vyi = vy[i];
        for (let j = i + 1; j < n; j++) {
          const dx = xi - x[j];
          const dy = yi - y[j];
          const d2 = dx * dx + dy * dy + 36.0;
          const invD = 1.0 / Math.sqrt(d2);
          const f = Math.min(52.0, ((repK * mi * mass[j]) / d2) * invD);
          const fx = dx * f;
          const fy = dy * f;
          vxi += fx;
          vyi += fy;
          vx[j] -= fx;
          vy[j] -= fy;
        }
        vx[i] = vxi;
        vy[i] = vyi;
      }
    }

    for (let ei = 0; ei < validM; ei++) {
      const a = eSrc[ei];
      const b = eDst[ei];
      const dx = x[b] - x[a];
      const dy = y[b] - y[a];
      const d = Math.sqrt(dx * dx + dy * dy) || 1.0;
      const f = ((d - eRest[ei]) * eStiff[ei] * alpha) / d;
      const fx = dx * f;
      const fy = dy * f;
      vx[a] += fx;
      vy[a] += fy;
      vx[b] -= fx;
      vy[b] -= fy;
    }

    const gravBase = (n > 200 ? 0.031 : 0.026) * centerScale * alpha;
    const maxStep = 58.0 * alpha + 8.0;
    const maxStepLimSq = maxStep * maxStep;
    let maxStepSq = 0;
    for (let i = 0; i < n; i++) {
      const g = gravBase * gravMul[i];
      let nvx = (vx[i] + (cx[i] - x[i]) * g) * 0.79;
      let nvy = (vy[i] + (cy[i] - y[i]) * g) * 0.79;
      const sqRaw = nvx * nvx + nvy * nvy;
      if (sqRaw > maxStepLimSq) {
        const sc = maxStep / Math.sqrt(sqRaw);
        nvx *= sc;
        nvy *= sc;
      }
      vx[i] = nvx;
      vy[i] = nvy;
      x[i] += nvx;
      y[i] += nvy;
      const sq = nvx * nvx + nvy * nvy;
      if (sq > maxStepSq) maxStepSq = sq;
    }
    if (s >= 28 && maxStepSq < 0.14) {
      break;
    }
  }

  const positions = new Array(n);
  for (let i = 0; i < n; i++) {
    positions[i] = [x[i], y[i]];
  }
  postMessage({ id, positions, wasm: useWasm, stepsRun });
};
