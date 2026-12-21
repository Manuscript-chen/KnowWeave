/* 知识脉络 Web Worker + WebAssembly 零分配高性能物理布局内核 (frontend/wasm/physics.wasm)
 * 迭代优化：
 * 1. 自适应步数（大图 400+ 节点 120–160 步即收敛，替代写死 260 步）
 * 2. WASM 内存直写（去掉每步 subarray 拷贝）+ 纯 JS 路径空间网格截断斥力（O(N) 局部 + 学科重心全局）
 * 3. 动能早停（节点最大位移 < 0.35px 时提前收敛结束）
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

  // 自适应迭代步数：小图精雕，中大图（300~1000 节点）迅速收敛避免卡顿
  const defaultSteps = n <= 80 ? 200 : n <= 220 ? 150 : n <= 550 ? 110 : 80;
  const steps = Math.min(ev.data.steps || defaultSteps, defaultSteps);
  const hasWasm = n <= 260 ? await ensureWasm() : false;

  const x = new Float64Array(n);
  const y = new Float64Array(n);
  const vx = new Float64Array(n);
  const vy = new Float64Array(n);
  const cx = new Float64Array(n);
  const cy = new Float64Array(n);
  const gravMul = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    x[i] = nodes[i].x;
    y[i] = nodes[i].y;
    const c = centers[i];
    cx[i] = c ? c[0] : 0;
    cy[i] = c ? c[1] : 0;
    gravMul[i] = nodes[i].anchorWeight ? clampNum(nodes[i].anchorWeight, 0.4, 3.0, 1.0) : 1.0;
  }

  // 预打包边表为连续类型数组（SoA 布局，区分三级拓扑与 Obsidian 双链权重）
  const m = edges.length;
  const eSrc = new Int32Array(m);
  const eDst = new Int32Array(m);
  const eRest = new Float64Array(m);
  const eStiff = new Float64Array(m);
  let validM = 0;
  for (let idx = 0; idx < m; idx++) {
    const e = edges[idx];
    if (e.si < 0 || e.ti < 0 || e.si >= n || e.ti >= n) continue;
    eSrc[validM] = e.si;
    eDst[validM] = e.ti;
    const t = e.type || '';
    let baseRest = 135;
    let baseStiff = 0.032;
    if (t === 'tag_note') {
      baseRest = 82;
      baseStiff = 0.056;
    } else if (t === 'part') {
      baseRest = 118;
      baseStiff = 0.05;
    } else if (t === 'subj_contains') {
      baseRest = 138;
      baseStiff = 0.046;
    } else if (t === 'unresolved_link') {
      baseRest = 94;
      baseStiff = 0.03;
    } else if (t === 'note_wikilink' || t === 'note_link') {
      baseRest = 116;
      baseStiff = 0.036;
    } else if (t === 'idea') {
      baseRest = 195;
      baseStiff = 0.015;
    } else if (t === 'cross') {
      baseRest = 248;
      baseStiff = 0.022;
    }
    eRest[validM] = baseRest * distScale;
    eStiff[validM] = baseStiff * linkScale;
    validM++;
  }

  // 空间网格加速结构（n > 200 时使用，将 O(N^2) 斥力降为近似 O(N)）
  const useSpatialGrid = !hasWasm && n > 180;
  const cellSize = 260;
  const invCell = 1 / cellSize;
  const cutoff2 = (cellSize * 1.45) * (cellSize * 1.45);
  const useWasm = hasWasm && n <= 260;

  let stepsRun = 0;
  for (let s = 0; s < steps; s++) {
    stepsRun = s + 1;
    const alpha = Math.max(0.04, 1 - s / steps);
    const repK = 6800.0 * repelScale * alpha;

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
      // O(N) 空间网格局部精确斥力 + 全局质心轻推防整体坍缩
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
        const gx = Math.floor(xi * invCell);
        const gy = Math.floor(yi * invCell);
        let vxi = vx[i];
        let vyi = vy[i];
        for (let ox = -1; ox <= 1; ox++) {
          for (let oy = -1; oy <= 1; oy++) {
            const arr = buckets.get((gx + ox + 32768) * 65536 + (gy + oy + 32768));
            if (!arr) continue;
            for (let k = 0; k < arr.length; k++) {
              const j = arr[k];
              if (j <= i) continue;
              const dx = xi - x[j];
              const dy = yi - y[j];
              const d2 = dx * dx + dy * dy + 4.0;
              if (d2 > cutoff2) continue;
              const invD = 1.0 / Math.sqrt(d2);
              const f = (repK / d2) * invD;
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
        let vxi = vx[i];
        let vyi = vy[i];
        for (let j = i + 1; j < n; j++) {
          const dx = xi - x[j];
          const dy = yi - y[j];
          const d2 = dx * dx + dy * dy + 4.0;
          const invD = 1.0 / Math.sqrt(d2);
          const f = (repK / d2) * invD;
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

    const gravBase = 0.025 * centerScale * alpha;
    let maxStepSq = 0;
    for (let i = 0; i < n; i++) {
      const g = gravBase * gravMul[i];
      const nvx = (vx[i] + (cx[i] - x[i]) * g) * 0.8;
      const nvy = (vy[i] + (cy[i] - y[i]) * g) * 0.8;
      vx[i] = nvx;
      vy[i] = nvy;
      x[i] += nvx;
      y[i] += nvy;
      const sq = nvx * nvx + nvy * nvy;
      if (sq > maxStepSq) maxStepSq = sq;
    }
    // 收敛早停：跑满前 35 步且最大单步位移 < 0.35px 时提前结束
    if (s >= 35 && maxStepSq < 0.12) {
      break;
    }
  }

  const positions = new Array(n);
  for (let i = 0; i < n; i++) {
    positions[i] = [x[i], y[i]];
  }
  postMessage({ id, positions, wasm: useWasm, stepsRun });
};
