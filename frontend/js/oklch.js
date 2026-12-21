/* 知络 KnowWeave · OKLCH 感知色域与 WCAG 对比度自动钳位模块（零依赖）
 * - 在 OKLCH 空间固定色相 h、仅二分调整感知亮度 L 与色度 C，确保任意自定义强调色 / 知识图谱分组色 / 热力图阶梯
 *   在浅色/深色纸面上恒定满足 WCAG 对比度（非文本图形 >= 3.05:1，文本强调 >= 4.55:1），避免 HSL 压暗黄橙色塌成脏褐。
 */

function parseHex(hex) {
  const clean = String(hex || '').trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{3}$/.test(clean) || /^[0-9a-fA-F]{4}$/.test(clean)) {
    return [0, 1, 2].map((i) => parseInt(clean[i] + clean[i], 16) / 255);
  }
  if (/^[0-9a-fA-F]{6}$/.test(clean) || /^[0-9a-fA-F]{8}$/.test(clean)) {
    return [0, 2, 4].map((i) => parseInt(clean.slice(i, i + 2), 16) / 255);
  }
  return null;
}

const toLinear = (v) => (v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4));
const toGamma = (v) => (v <= 0.0031308 ? 12.92 * v : 1.055 * Math.pow(v, 1 / 2.4) - 0.055);

function linearToOklab(r, g, b) {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

function oklabToLinear(L, a, b) {
  const l = Math.pow(L + 0.3963377774 * a + 0.2158037573 * b, 3);
  const m = Math.pow(L - 0.1055613458 * a - 0.0638541728 * b, 3);
  const s = Math.pow(L - 0.0894841775 * a - 1.291485548 * b, 3);
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ];
}

function oklchToLinear(c) {
  const rad = (c.h * Math.PI) / 180;
  return oklabToLinear(c.l, c.c * Math.cos(rad), c.c * Math.sin(rad));
}

const inGamut = (rgb) => rgb.every((v) => v >= -1e-4 && v <= 1 + 1e-4);

export function hexToOklch(hex) {
  const rgb = parseHex(hex);
  if (!rgb) return null;
  const [L, a, b] = linearToOklab(toLinear(rgb[0]), toLinear(rgb[1]), toLinear(rgb[2]));
  const c = Math.hypot(a, b);
  let h = (Math.atan2(b, a) * 180) / Math.PI;
  if (h < 0) h += 360;
  return { l: L, c, h };
}

function gamutMap(color) {
  if (inGamut(oklchToLinear(color))) return color;
  let lo = 0;
  let hi = color.c;
  for (let i = 0; i < 22; i++) {
    const mid = (lo + hi) / 2;
    if (inGamut(oklchToLinear({ ...color, c: mid }))) lo = mid;
    else hi = mid;
  }
  return { ...color, c: lo };
}

export function oklchToHex(color) {
  const fitted = gamutMap({
    l: Math.max(0, Math.min(1, color.l)),
    c: Math.max(0, color.c),
    h: color.h,
  });
  const lin = oklchToLinear(fitted);
  const toByte = (v) =>
    Math.round(Math.max(0, Math.min(1, toGamma(Math.max(0, Math.min(1, v))))) * 255)
      .toString(16)
      .padStart(2, '0');
  return `#${toByte(lin[0])}${toByte(lin[1])}${toByte(lin[2])}`.toUpperCase();
}

function luminanceOfLinear(rgb) {
  const r = Math.max(0, Math.min(1, rgb[0]));
  const g = Math.max(0, Math.min(1, rgb[1]));
  const b = Math.max(0, Math.min(1, rgb[2]));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function relativeLuminance(hex) {
  const rgb = parseHex(hex);
  if (!rgb) return 0;
  return luminanceOfLinear(rgb.map(toLinear));
}

export function contrastRatio(a, b) {
  const la = relativeLuminance(a);
  const lb = relativeLuminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

const _clampCache = new Map();

function clampColorContrast(hex, surfaceHex, minRatio) {
  const key = `${hex}|${surfaceHex}|${minRatio}`;
  const hit = _clampCache.get(key);
  if (hit) return hit;

  const base = hexToOklch(hex);
  if (!base) return hex;
  const surfaceY = relativeLuminance(surfaceHex);
  const isDarkSurface = surfaceY < 0.25;
  const passes = (cand) => contrastRatio(oklchToHex(cand), surfaceHex) >= minRatio;
  let out;
  if (passes(base)) {
    out = oklchToHex(base);
  } else {
    let lo = isDarkSurface ? base.l : 0;
    let hi = isDarkSurface ? 1 : base.l;
    for (let i = 0; i < 24; i++) {
      const mid = (lo + hi) / 2;
      const ok = passes({ ...base, l: mid });
      if (isDarkSurface) {
        if (ok) hi = mid;
        else lo = mid;
      } else if (ok) {
        lo = mid;
      } else {
        hi = mid;
      }
    }
    out = oklchToHex({ ...base, l: isDarkSurface ? hi : lo });
  }
  if (_clampCache.size > 256) _clampCache.clear();
  _clampCache.set(key, out);
  return out;
}

/** 保证非文本图形（节点色点、热力图、曲线标记）在指定表面 >= 3.05:1 对比度。 */
export function readableGraphicColor(hex, surfaceHex = '#FFFFFF', minRatio = 3.05) {
  return clampColorContrast(hex, surfaceHex, minRatio);
}

/** 保证强调文字/链接在指定纸面上 >= 4.55:1（WCAG AA）对比度，保留原色相不发灰。 */
export function readableAccentColor(hex, surfaceHex = '#FFFFFF', minRatio = 4.55) {
  return clampColorContrast(hex, surfaceHex, minRatio);
}

/** 从当前主题强调色在 OKLCH 空间平滑派生 4 级活跃热力图色阶（含低饱和浅阶到高辨识满阶）。 */
export function deriveHeatmapRamp(accentHex, isDark = false) {
  const base = hexToOklch(accentHex) || { l: 0.48, c: 0.12, h: 45 };
  if (isDark) {
    return [
      oklchToHex({ l: 0.30, c: Math.min(base.c * 0.45, 0.06), h: base.h }),
      oklchToHex({ l: 0.44, c: Math.min(base.c * 0.72, 0.10), h: base.h }),
      oklchToHex({ l: 0.59, c: Math.min(base.c * 0.92, 0.13), h: base.h }),
      oklchToHex({ l: 0.74, c: Math.min(base.c * 1.05, 0.15), h: base.h }),
    ];
  }
  return [
    oklchToHex({ l: 0.88, c: Math.min(base.c * 0.40, 0.05), h: base.h }),
    oklchToHex({ l: 0.74, c: Math.min(base.c * 0.68, 0.09), h: base.h }),
    oklchToHex({ l: 0.60, c: Math.min(base.c * 0.90, 0.12), h: base.h }),
    oklchToHex({ l: 0.46, c: Math.min(base.c * 1.05, 0.14), h: base.h }),
  ];
}
