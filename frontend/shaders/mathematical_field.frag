#version 300 es
precision highp float;

out vec4 fragColor;
uniform vec2 u_res;
uniform vec2 u_focus;
uniform float u_time;
uniform int u_motif;      // 0: inversion_grid, 1: golden_spiral, 2: lissajous, 3: polar
uniform int u_dark;
uniform vec3 u_ink;
uniform vec3 u_accent;
uniform float u_follow;   // 0.0: 静止, 0.26: 柔和/标准流动, 1.0: 跟随鼠标交互
uniform float u_pulse;    // 0.0..1.0: 光标移动/点击触发的局部冲量

const float PI = 3.14159265359;
const float PHI = 1.61803398875;
const float LN_PHI = 0.48121182506;

float gridLine(vec2 p, float spacing, float thickness) {
    vec2 g = abs(fract(p / spacing - 0.5) - 0.5) / max(fwidth(p / spacing), vec2(0.0005));
    float d = min(g.x, g.y);
    return 1.0 - smoothstep(0.0, thickness, d);
}

// 圆反演网格专用局部空间扭曲：光标近域弹性弯折，远处严格锚定原位
vec2 applyGridSpaceWarp(vec2 uv, vec2 focus, float minDim, float follow, float pulse, float t) {
    if (follow <= 0.001) return uv;
    vec2 d = uv - focus;
    float r = length(d);
    float sigma = minDim * 0.21;
    float s2 = sigma * sigma;
    float gauss = exp(-(r * r) / (2.0 * s2));
    float lensAmp = (0.28 + 0.08 * pulse) * follow;
    vec2 lensWarp = d * (lensAmp * gauss);
    vec2 tangent = vec2(-d.y, d.x);
    vec2 shearWarp = tangent * (0.075 * follow * gauss * (1.0 - gauss));
    vec2 dir = d / (r + 1.0);
    float wave = sin(r * (24.0 / minDim) - t * 2.6);
    vec2 rippleWarp = dir * (minDim * 0.006 * follow * (0.3 + 0.7 * pulse) * wave * gauss);
    return uv - lensWarp - shearWarp - rippleWarp;
}

void main() {
    vec2 uv = gl_FragCoord.xy;
    vec2 center = u_res * 0.5;
    float minDim = max(min(u_res.x, u_res.y), 1.0);

    vec2 dFocus = uv - u_focus;
    float rFocus = length(dFocus);
    float sigma = minDim * 0.21;
    float gauss = exp(-(rFocus * rFocus) / (2.0 * sigma * sigma));

    float lineAlpha = 0.0;
    float accentAlpha = 0.0;

    if (u_motif == 0) {
        // 0. 圆反演流线网格：局部共形弯折，远离光标处保持平直锚定
        vec2 uvW = applyGridSpaceWarp(uv, u_focus, minDim, u_follow, u_pulse, u_time);
        vec2 drift = vec2(sin(u_time * 0.28), cos(u_time * 0.22)) * 14.0;
        float r2 = dot(dFocus, dFocus) + sigma * sigma * 0.6;
        vec2 localInv = ((sigma * sigma) / r2 - 1.0) * dFocus;
        vec2 pGrid = (uv - center) - localInv * (0.42 * u_follow * gauss) - (uv - uvW) * 0.35 + drift;
        lineAlpha = gridLine(pGrid, 64.0, 1.15) * 0.86;
        float ring = abs(rFocus - sigma * 0.62);
        accentAlpha = (1.0 - smoothstep(0.0, 1.8, ring)) * 0.28 * u_follow;
    } else if (u_motif == 1) {
        // 1. 黄金对数螺线：极点固定于黄金分割点，3 条主等角旋臂 + 黄金比例同心参照弧
        //    跟随鼠标时：光标方位顺滑牵引螺臂角相位，并在光标近域做切向等角柔弯与沿臂强调色微光
        vec2 goldenPoint = vec2(u_res.x * 0.618, u_res.y * 0.5);
        vec2 fVec = u_focus - goldenPoint;
        float fDist = length(fVec);
        vec2 fDir = fVec / (fDist + minDim * 0.08);
        float fDistNorm = fDist / minDim;

        // 局部切向柔弯与轻微透镜延展（仅在光标近域沿螺臂切线方向平滑偏折，远处严格锚定）
        float spiralSigma = minDim * 0.25;
        float gSp = exp(-(rFocus * rFocus) / (2.0 * spiralSigma * spiralSigma));
        float followGate = smoothstep(0.32, 1.0, u_follow);
        vec2 swirlDir = vec2(-dFocus.y, dFocus.x);
        vec2 uvSp = uv - swirlDir * (0.18 * (1.0 + 0.35 * u_pulse) * gSp * followGate)
                       - dFocus * (0.14 * (1.0 + 0.25 * u_pulse) * gSp * followGate);

        vec2 q = uvSp - goldenPoint;
        float r = length(q) + 1.5;
        float poleFade = smoothstep(minDim * 0.032, minDim * 0.13, r);
        float safeQx = (abs(q.x) < 1e-4 && abs(q.y) < 1e-4) ? 1e-4 : q.x;
        float th = atan(q.y, safeQx);
        vec2 eR = q / r;
        vec2 eT = vec2(-q.y, q.x) / r;
        vec2 dqdx = dFdx(q);
        vec2 dqdy = dFdy(q);

        // 光标方位平滑耦合旋转相位（无极点跳变、无 ±π 接缝，像转动黄铜星盘旋钮）
        float cursorPhase = (0.72 * fDir.y + 0.50 * fDir.x + 0.90 * fDistNorm) * followGate;
        float b = 0.3063489; // 2 * ln(phi) / pi
        float logR = log(r);

        // 3 条主黄金等角螺臂（解析屏幕导数抗锯齿，彻底消除 atan ±π 接缝）
        float armPhase = (logR / b - (th + u_time * 0.22 + cursorPhase)) * 1.5;
        vec2 gradArmQ = 1.5 * ((1.0 / b) * eR - eT) / r;
        float dArmPx = length(vec2(dot(gradArmQ, dqdx), dot(gradArmQ, dqdy)));
        float dArm = abs(sin(armPhase)) / max(dArmPx, 0.0005);
        float primaryArms = (1.0 - smoothstep(0.0, 1.35, dArm)) * poleFade;

        // 稀疏正交共轭轨迹（极轻衬托等角正交网格感）
        float orthoPhase = (logR * b + (th - u_time * 0.08 - cursorPhase * 0.35)) * 1.5;
        vec2 gradOrthoQ = 1.5 * (b * eR + eT) / r;
        float dOrthoPx = length(vec2(dot(gradOrthoQ, dqdx), dot(gradOrthoQ, dqdy)));
        float dOrtho = abs(sin(orthoPhase)) / max(dOrthoPx, 0.0005);
        float orthoArcs = (1.0 - smoothstep(0.0, 1.15, dOrtho)) * poleFade * 0.28;

        // 黄金比例等比参照弧 r_k = r0 * phi^k
        float phiScale = (logR - log(minDim * 0.065)) / LN_PHI - u_time * 0.06;
        float dPhiRing = abs(fract(phiScale) - 0.5) / max(fwidth(phiScale), 0.002);
        float phiRings = (1.0 - smoothstep(0.0, 1.1, dPhiRing)) * poleFade * 0.32;

        lineAlpha = clamp(primaryArms * 0.84 + orthoArcs + phiRings, 0.0, 0.92);

        // 强调色：极点内环常驻微光 + 跟随鼠标时沿光标附近主螺臂点亮切向弧光
        float poleRing = (1.0 - smoothstep(0.0, 1.7, abs(r - minDim * 0.085))) * 0.24;
        float armHighlight = primaryArms * gSp * (0.76 + 0.34 * u_pulse) * followGate;
        float cursorArc = (1.0 - smoothstep(0.0, 1.6, abs(rFocus - minDim * 0.068))) * 0.30 * followGate;
        accentAlpha = clamp(poleRing + armHighlight + cursorArc, 0.0, 0.92);
    } else if (u_motif == 2) {
        // 2. 谐振波纹：纯净二维耦合驻波等相线 + 跟随鼠标时化作谐振波源实时叠加产生干涉涟漪
        vec2 q = (uv - center) / (minDim * 0.23);
        float followGate = smoothstep(0.32, 1.0, u_follow);

        // 柔和流动的双轴耦合驻波势场（去掉违和的底层方格）
        float bgField = 0.56 * sin(2.05 * q.x + 0.52 * q.y + u_time * 0.52)
                      + 0.44 * cos(1.65 * q.y - 0.62 * q.x - u_time * 0.40);

        // 光标谐振波源：平滑圆心径向衰减行波，与背景驻波真实线性叠加形成干涉条纹
        float waveSigma = minDim * 0.32;
        float rSmooth = sqrt(rFocus * rFocus + 16.0);
        float srcEnv = exp(-(rFocus * rFocus) / (2.0 * waveSigma * waveSigma));
        float kWave = 28.0 / minDim;
        float srcWave = cos(rSmooth * kWave - u_time * 3.1) * srcEnv * (0.95 + 0.45 * u_pulse) * followGate;

        float totalField = bgField + srcWave;

        // 多层均匀等相线（纸感等高波纹，清晰而不噪杂）
        float contour = totalField * 1.65;
        float dContour = abs(fract(contour) - 0.5) / max(fwidth(contour), 0.0015);
        float waveLines = 1.0 - smoothstep(0.0, 1.25, dContour);

        // 稀疏主波峰辅助强调线
        float mainCrest = abs(sin(totalField * PI * 0.8)) / max(fwidth(totalField * PI * 0.8), 0.002);
        float crestLines = (1.0 - smoothstep(0.0, 1.15, mainCrest)) * 0.38;

        lineAlpha = clamp(waveLines * 0.72 + crestLines, 0.0, 0.88);

        // 干涉波峰强调色：仅在光标波源影响区点亮向外扩散的涟漪波脊
        float rippleRidge = 0.5 + 0.5 * cos(rSmooth * kWave - u_time * 3.1);
        float accentWave = waveLines * srcEnv * (0.56 + 0.44 * rippleRidge + 0.28 * u_pulse) * followGate;
        float focusCore = (1.0 - smoothstep(0.0, 1.7, abs(rFocus - minDim * 0.048))) * 0.28 * followGate;
        accentAlpha = clamp(accentWave + focusCore, 0.0, 0.92);
    } else if (u_motif == 3) {
        // 3. 极坐标星环：严格保持同心圆与径向子午线对称（绝不跟随鼠标扭曲），专注天文星盘式标准流动
        vec2 qp = uv - center;
        float rRaw = length(qp);
        float poleFade = smoothstep(minDim * 0.038, minDim * 0.115, rRaw);

        // 轻柔同心径向呼吸波（严格对称）
        float breathe = sin(u_time * 0.42 - rRaw * (8.5 / minDim)) * 2.8;
        float r = rRaw + breathe;
        float safeQpx = (abs(qp.x) < 1e-4 && abs(qp.y) < 1e-4) ? 1e-4 : qp.x;
        float th = atan(qp.y, safeQpx);

        // 同心测地星环（精确像素距离抗锯齿）
        float ringStep = 72.0;
        float dRings = abs(fract(r / ringStep) - 0.5) * ringStep;
        float rings = (1.0 - smoothstep(0.0, 1.25, dRings)) * poleFade;

        // 12 条主径向子午线缓慢顺时针岁差旋转（精确像素弧长抗锯齿，零 ±π 接缝）
        float thMain = (th + u_time * 0.065) * 6.0;
        float dMainRays = abs(sin(thMain)) * rRaw / 6.0;
        float mainRays = (1.0 - smoothstep(0.0, 1.15, dMainRays)) * poleFade * 0.74;

        // 外环 24 条精细刻度子午线（仅在外圈渐显，保持中心通透）
        float outerMask = smoothstep(minDim * 0.22, minDim * 0.36, rRaw);
        float thSub = (th - u_time * 0.025) * 12.0;
        float dSubRays = abs(sin(thSub)) * rRaw / 12.0;
        float subRays = (1.0 - smoothstep(0.0, 1.0, dSubRays)) * outerMask * 0.28;

        lineAlpha = clamp(max(rings * 0.82, max(mainRays, subRays)), 0.0, 0.88);

        // 双轨反向巡航强调色星弧（平稳、克制的天体运行感）
        float orbit1 = 1.0 - smoothstep(0.0, 1.9, abs(rRaw - minDim * 0.21));
        float arc1 = smoothstep(0.45, 0.96, cos(th - u_time * 0.28));
        float orbit2 = 1.0 - smoothstep(0.0, 1.9, abs(rRaw - minDim * 0.38));
        float arc2 = smoothstep(0.55, 0.97, cos(th + u_time * 0.19));
        accentAlpha = clamp(orbit1 * (0.14 + 0.42 * arc1) + orbit2 * (0.10 + 0.34 * arc2), 0.0, 0.65);
    }

    // 严格克制对比度：有文字的中心区域柔和通透，外围留出细腻几何层次；光标近域强调色略提清晰度
    vec2 norm = (uv / max(u_res, vec2(1.0))) - vec2(0.5);
    float edgeWeight = mix(0.76, 1.0, smoothstep(0.18, 0.62, length(norm)));
    float baseOpacity = (u_dark == 1 ? 0.042 : 0.038) * edgeWeight;
    float accentOpacity = (u_dark == 1 ? 0.052 : 0.046) * edgeWeight;
    vec3 col = mix(u_ink, u_accent, clamp(accentAlpha * 1.8, 0.0, 1.0));
    float maxAlpha = mix(0.048, 0.062, clamp(accentAlpha, 0.0, 1.0));
    float a = clamp(lineAlpha * baseOpacity + accentAlpha * accentOpacity, 0.0, maxAlpha);
    // 预乘 Alpha 输出，彻底消除 Windows WebGL2 DirectComposition 黑边/闪烁杂色
    fragColor = vec4(col * a, a);
}
