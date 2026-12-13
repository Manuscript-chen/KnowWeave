/* 知络 KnowWeave · 零依赖标准 ISO/IEC 18004 QR 二维码 SVG 生成器 (Versions 1..10, ECC-L, Byte Mode, 最高 271 字节)
 * 用于在电脑端「连接手机与同步」页面离线生成局域网直连配对二维码，无需任何外部 CDN。
 */

const V_TABLE = [
  null,
  { ver: 1, size: 21, g1Blocks: 1, g1Data: 19, g2Blocks: 0, g2Data: 0, ecPerBlock: 7, align: [] },
  { ver: 2, size: 25, g1Blocks: 1, g1Data: 34, g2Blocks: 0, g2Data: 0, ecPerBlock: 10, align: [6, 18] },
  { ver: 3, size: 29, g1Blocks: 1, g1Data: 55, g2Blocks: 0, g2Data: 0, ecPerBlock: 15, align: [6, 22] },
  { ver: 4, size: 33, g1Blocks: 1, g1Data: 80, g2Blocks: 0, g2Data: 0, ecPerBlock: 20, align: [6, 26] },
  { ver: 5, size: 37, g1Blocks: 1, g1Data: 108, g2Blocks: 0, g2Data: 0, ecPerBlock: 26, align: [6, 30] },
  { ver: 6, size: 41, g1Blocks: 2, g1Data: 68, g2Blocks: 0, g2Data: 0, ecPerBlock: 18, align: [6, 34] },
  { ver: 7, size: 45, g1Blocks: 2, g1Data: 78, g2Blocks: 0, g2Data: 0, ecPerBlock: 20, align: [6, 22, 38] },
  { ver: 8, size: 49, g1Blocks: 2, g1Data: 97, g2Blocks: 0, g2Data: 0, ecPerBlock: 24, align: [6, 24, 42] },
  { ver: 9, size: 53, g1Blocks: 2, g1Data: 116, g2Blocks: 0, g2Data: 0, ecPerBlock: 30, align: [6, 26, 46] },
  { ver: 10, size: 57, g1Blocks: 2, g1Data: 68, g2Blocks: 2, g2Data: 69, ecPerBlock: 18, align: [6, 28, 50] },
];

const GF_EXP = new Uint8Array(512);
const GF_LOG = new Uint8Array(256);
(() => {
  let x = 1;
  for (let i = 0; i < 255; i++) {
    GF_EXP[i] = x;
    GF_LOG[x] = i;
    x <<= 1;
    if (x & 0x100) x ^= 0x11d;
  }
  for (let i = 255; i < 512; i++) GF_EXP[i] = GF_EXP[i - 255];
})();

function gfMul(a, b) {
  return a === 0 || b === 0 ? 0 : GF_EXP[GF_LOG[a] + GF_LOG[b]];
}

function rsGeneratorPoly(degree) {
  let poly = [1];
  for (let i = 0; i < degree; i++) {
    const next = new Array(poly.length + 1).fill(0);
    const root = GF_EXP[i];
    for (let j = 0; j < poly.length; j++) {
      next[j] ^= poly[j];
      next[j + 1] ^= gfMul(poly[j], root);
    }
    poly = next;
  }
  return poly;
}

function rsComputeRemainder(data, degree) {
  const gen = rsGeneratorPoly(degree);
  const rem = new Uint8Array(degree);
  for (const byte of data) {
    const factor = byte ^ rem[0];
    rem.copyWithin(0, 1);
    rem[degree - 1] = 0;
    for (let i = 0; i < degree; i++) {
      rem[i] ^= gfMul(gen[i + 1], factor);
    }
  }
  return rem;
}

function bchFormatBits(ecBits, mask) {
  const d = (ecBits << 3) | mask;
  let rem = d << 10;
  for (let i = 4; i >= 0; i--) {
    if (rem & (1 << (i + 10))) rem ^= 0x537 << i;
  }
  return ((d << 10) | rem) ^ 0x5412;
}

function bchVersionBits(ver) {
  let rem = ver << 12;
  for (let i = 5; i >= 0; i--) {
    if (rem & (1 << (i + 12))) rem ^= 0x1f25 << i;
  }
  return (ver << 12) | rem;
}

export function buildQrMatrix(text) {
  const utf8 = new TextEncoder().encode(String(text || ''));
  const spec = V_TABLE.find((v) => {
    if (!v) return false;
    const totalData = v.g1Blocks * v.g1Data + v.g2Blocks * v.g2Data;
    const headerBytes = v.ver >= 10 ? 3 : 2;
    return utf8.length + headerBytes <= totalData;
  });
  if (!spec) return null;
  const totalDataBytes = spec.g1Blocks * spec.g1Data + spec.g2Blocks * spec.g2Data;

  const bits = [];
  const pushBits = (val, len) => {
    for (let i = len - 1; i >= 0; i--) bits.push((val >>> i) & 1);
  };
  // Byte mode indicator (0100) + character count (8-bit for V1..9, 16-bit for V10+)
  pushBits(0b0100, 4);
  pushBits(utf8.length, spec.ver >= 10 ? 16 : 8);
  for (const b of utf8) pushBits(b, 8);

  const maxBits = totalDataBytes * 8;
  pushBits(0, Math.min(4, maxBits - bits.length));
  while (bits.length % 8 !== 0) bits.push(0);

  const dataCw = new Uint8Array(totalDataBytes);
  for (let i = 0; i < bits.length / 8; i++) {
    let v = 0;
    for (let b = 0; b < 8; b++) v = (v << 1) | bits[i * 8 + b];
    dataCw[i] = v;
  }
  const pads = [0xec, 0x11];
  for (let i = bits.length / 8, p = 0; i < totalDataBytes; i++, p++) {
    dataCw[i] = pads[p & 1];
  }
  // RS error correction + ISO/IEC 18004 codeword interleaving across groups/blocks (V1..V10)
  const dataBlocks = [];
  const ecBlocks = [];
  let offset = 0;
  for (let b = 0; b < spec.g1Blocks; b++) {
    const slice = dataCw.subarray(offset, offset + spec.g1Data);
    offset += spec.g1Data;
    dataBlocks.push(slice);
    ecBlocks.push(rsComputeRemainder(slice, spec.ecPerBlock));
  }
  for (let b = 0; b < spec.g2Blocks; b++) {
    const slice = dataCw.subarray(offset, offset + spec.g2Data);
    offset += spec.g2Data;
    dataBlocks.push(slice);
    ecBlocks.push(rsComputeRemainder(slice, spec.ecPerBlock));
  }
  const totalBlocks = dataBlocks.length;
  const maxDataLen = Math.max(spec.g1Data, spec.g2Data);
  const allCw = new Uint8Array(totalDataBytes + totalBlocks * spec.ecPerBlock);
  let pos = 0;
  for (let i = 0; i < maxDataLen; i++) {
    for (let b = 0; b < totalBlocks; b++) {
      if (i < dataBlocks[b].length) allCw[pos++] = dataBlocks[b][i];
    }
  }
  for (let i = 0; i < spec.ecPerBlock; i++) {
    for (let b = 0; b < totalBlocks; b++) allCw[pos++] = ecBlocks[b][i];
  }

  const n = spec.size;
  const mod = Array.from({ length: n }, () => new Uint8Array(n));
  const isFunc = Array.from({ length: n }, () => new Uint8Array(n));
  const setFunc = (r, c, dark) => {
    if (r < 0 || c < 0 || r >= n || c >= n) return;
    mod[r][c] = dark ? 1 : 0;
    isFunc[r][c] = 1;
  };

  const drawFinder = (tr, tc) => {
    for (let dr = -1; dr <= 7; dr++) {
      for (let dc = -1; dc <= 7; dc++) {
        const inOuter = dr >= 0 && dr <= 6 && dc >= 0 && dc <= 6;
        const onBorder = dr === 0 || dr === 6 || dc === 0 || dc === 6;
        const inCore = dr >= 2 && dr <= 4 && dc >= 2 && dc <= 4;
        setFunc(tr + dr, tc + dc, inOuter && (onBorder || inCore));
      }
    }
  };
  drawFinder(0, 0);
  drawFinder(0, n - 7);
  drawFinder(n - 7, 0);

  for (let i = 8; i < n - 8; i++) {
    setFunc(6, i, i % 2 === 0);
    setFunc(i, 6, i % 2 === 0);
  }

  if (spec.align.length) {
    for (const ar of spec.align) {
      for (const ac of spec.align) {
        if ((ar === 6 && ac === 6) || (ar === 6 && ac === n - 7) || (ar === n - 7 && ac === 6)) continue;
        for (let dr = -2; dr <= 2; dr++) {
          for (let dc = -2; dc <= 2; dc++) {
            const d = Math.max(Math.abs(dr), Math.abs(dc));
            setFunc(ar + dr, ac + dc, d !== 1);
          }
        }
      }
    }
  }

  // Reserve format info modules + dark module
  for (let i = 0; i <= 8; i++) {
    if (i !== 6) {
      setFunc(8, i, false);
      setFunc(i, 8, false);
    }
  }
  for (let i = 0; i < 8; i++) {
    setFunc(8, n - 1 - i, false);
    setFunc(n - 1 - i, 8, false);
  }
  setFunc(n - 8, 8, true);

  // Write ISO/IEC 18004 Version Information bits for V7..V10 (two 6x3 / 3x6 areas, reserved before data placement)
  if (spec.ver >= 7) {
    const vBits = bchVersionBits(spec.ver);
    for (let i = 0; i < 6; i++) {
      for (let j = 0; j < 3; j++) {
        const bit = ((vBits >>> (i * 3 + j)) & 1) === 1;
        setFunc(i, n - 11 + j, bit);
        setFunc(n - 11 + j, i, bit);
      }
    }
  }

  // Zigzag upward/downward 2-column data placement
  let bitIdx = 0;
  const totalBits = allCw.length * 8;
  for (let right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let vert = 0; vert < n; vert++) {
      const upward = ((right + 1) & 2) === 0;
      const r = upward ? n - 1 - vert : vert;
      for (let j = 0; j < 2; j++) {
        const c = right - j;
        if (isFunc[r][c]) continue;
        let dark = 0;
        if (bitIdx < totalBits) {
          dark = (allCw[bitIdx >>> 3] >>> (7 - (bitIdx & 7))) & 1;
          bitIdx++;
        }
        // Mask 0: (r + c) % 2 === 0
        if ((r + c) % 2 === 0) dark ^= 1;
        mod[r][c] = dark;
      }
    }
  }

  // Write ISO/IEC 18004 format bits (ECC L = 0b01, Mask 0; bit 14 = MSB, bit 0 = LSB)
  const fmt = bchFormatBits(0b01, 0);
  const getFmtBit = (k) => ((fmt >>> k) & 1) === 1;
  // Copy 1 (around top-left finder: horizontal bit 14..7, vertical bit 6..0)
  for (let i = 0; i <= 5; i++) setFunc(8, i, getFmtBit(14 - i));
  setFunc(8, 7, getFmtBit(8));
  setFunc(8, 8, getFmtBit(7));
  setFunc(7, 8, getFmtBit(6));
  for (let i = 0; i <= 5; i++) setFunc(5 - i, 8, getFmtBit(5 - i));
  // Copy 2 (bottom-left vertical bit 14..8, top-right horizontal bit 7..0)
  for (let i = 0; i <= 6; i++) setFunc(n - 1 - i, 8, getFmtBit(14 - i));
  for (let i = 0; i <= 7; i++) setFunc(8, n - 8 + i, getFmtBit(7 - i));
  setFunc(n - 8, 8, true);
  return { size: n, version: spec.ver, modules: mod };
}

export function renderQrSvg(text, { pixelSize = 148, margin = 3 } = {}) {
  const qr = buildQrMatrix(text);
  if (!qr) return '';
  const { size: n, modules: mod } = qr;
  const view = n + margin * 2;
  let path = '';
  for (let r = 0; r < n; r++) {
    for (let c = 0; c < n; c++) {
      if (mod[r][c]) path += `M${c + margin},${r + margin}h1v1h-1z`;
    }
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${view} ${view}" width="${pixelSize}" height="${pixelSize}" shape-rendering="crispEdges" style="border-radius:12px;background:#fff;border:1px solid var(--line);display:block;flex:none"><rect width="${view}" height="${view}" fill="#ffffff"/><path d="${path}" fill="#14151a"/></svg>`;
}
