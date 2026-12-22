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
    vec2 cell = p / spacing;
    vec2 fw = max(fwidth(cell), vec2(0.0008));
    vec2 g = abs(fract(cell - 0.5) - 0.5) / fw;
    float d = min(g.x, g.y);
    return 1.0 - smoothstep(0.0, thickness, d);
}

// 圆反演网格交点粒子微光（在网格交叉点处生成精致微点）
float gridNodeDots(vec2 p, float spacing, float radiusPx) {
    vec2 cell = (fract(p / spacing - 0.5) - 0.5) * spacing;
    float d = length(cell);
    return 1.0 - smoothstep(radiusPx * 0.55, radiusPx * 1.45, d);
}

// 圆反演网格专用局部空间扭曲：光标近域共形弯折，远处严格锚定原位
vec2 applyGridSpaceWarp(vec2 uv, vec2 focus, float minDim, float follow, float pulse, float t) {
    if (follow <= 0.001) return uv;
    vec2 d = uv - focus;
    float r = length(d);
    float sigma = minDim * 0.22;
    float s2 = sigma * sigma;
    float gauss = exp(-(r * r) / (2.0 * s2));
    float lensAmp = (0.30 + 0.10 * pulse) * follow;
    vec2 lensWarp = d * (lensAmp * gauss);
    vec2 tangent = vec2(-d.y, d.x);
    vec2 shearWarp = tangent * (0.085 * follow * gauss * (1.0 - gauss));
    vec2 dir = d / (r + 1.0);
    float wave = sin(r * (22.0 / minDim) - t * 2.4);
    vec2 rippleWarp = dir * (minDim * 0.0065 * follow * (0.35 + 0.65 * pulse) * wave * gauss);
    return uv - lensWarp - shearWarp - rippleWarp;
}

void main() {
    vec2 uv = gl_FragCoord.xy;
    vec2 center = u_res * 0.5;
    float minDim = max(min(u_res.x, u_res.y), 1.0);

    vec2 dFocus = uv - u_focus;
    float rFocus = length(dFocus);
    float sigma = minDim * 0.22;
    float gauss = exp(-(rFocus * rFocus) / (2.0 * sigma * sigma));

    float lineAlpha = 0.0;
    float accentAlpha = 0.0;

    if (u_motif == 0) {
        // 0. 圆反演网格与格点粒子：近域共形弯折 + 网格交点微粒子 + 光标反演晕环
        vec2 uvW = applyGridSpaceWarp(uv, u_focus, minDim, u_follow, u_pulse, u_time);
        vec2 drift = vec2(sin(u_time * 0.24), cos(u_time * 0.19)) * 12.0;
        float r2 = dot(dFocus, dFocus) + sigma * sigma * 0.55;
        vec2 localInv = ((sigma * sigma) / r2 - 1.0) * dFocus;
        vec2 pGrid = (uv - center) - localInv * (0.38 * u_follow * gauss) - (uv - uvW) * 0.42 + drift;

        float spacing = clamp(minDim * 0.072, 48.0, 72.0);
        float majorLines = gridLine(pGrid, spacing, 1.12) * 0.84;
        float nodes = gridNodeDots(pGrid, spacing, 1.9);
        float nodeBreath = 0.58 + 0.42 * sin(u_time * 1.15 + dot(floor(pGrid / spacing), vec2(0.7, 1.1)));
        lineAlpha = clamp(max(majorLines, nodes * 0.52 * nodeBreath), 0.0, 0.94);

        float ring1 = 1.0 - smoothstep(0.0, 1.65, abs(rFocus - sigma * 0.54));
        float ring2 = 1.0 - smoothstep(0.0, 1.35, abs(rFocus - sigma * 0.86));
        float nearNodes = nodes * gauss * (0.95 + 0.45 * u_pulse);
        accentAlpha = clamp((ring1 * 0.42 + ring2 * 0.20 + nearNodes * 0.72) * max(u_follow, 0.18), 0.0, 0.95);
    } else if (u_motif == 1) {
        // 1. 黄金对数螺线：极点锚定黄金分割点，3 条解析抗锯齿主旋臂 + 等比参照环 + 正交微弧
        vec2 goldenPoint = vec2(u_res.x * 0.618, u_res.y * 0.5);
        vec2 fVec = u_focus - goldenPoint;
        float fDist = length(fVec);
        vec2 fDir = fVec / (fDist + minDim * 0.08);
        float fDistNorm = fDist / minDim;

        float spiralSigma = minDim * 0.26;
        float gSp = exp(-(rFocus * rFocus) / (2.0 * spiralSigma * spiralSigma));
        float followGate = smoothstep(0.30, 1.0, u_follow);
        vec2 swirlDir = vec2(-dFocus.y, dFocus.x);
        vec2 uvSp = uv - swirlDir * (0.14 * (1.0 + 0.30 * u_pulse) * gSp * followGate)
                       - dFocus * (0.10 * (1.0 + 0.22 * u_pulse) * gSp * followGate);

        vec2 q = uvSp - goldenPoint;
        float r = length(q) + 1.0;
        float poleFade = smoothstep(minDim * 0.028, minDim * 0.11, r);
        float safeQx = (abs(q.x) < 1e-4 && abs(q.y) < 1e-4) ? 1e-4 : q.x;
        float th = atan(q.y, safeQx);
        vec2 eR = q / r;
        vec2 eT = vec2(-q.y, q.x) / r;
        vec2 dqdx = dFdx(q);
        vec2 dqdy = dFdy(q);

        float cursorPhase = (0.68 * fDir.y + 0.46 * fDir.x + 0.80 * fDistNorm) * followGate;
        float b = 0.3063489; // 2 * ln(phi) / pi
        float logR = log(r);

        // 3 条主黄金等角螺臂（解析屏幕导数严格 1.25px 抗锯齿，零 ±π 接缝、零模糊）
        float armPhase = (logR / b - (th + u_time * 0.20 + cursorPhase)) * 1.5;
        vec2 gradArmQ = 1.5 * ((1.0 / b) * eR - eT) / r;
        float dArmPx = length(vec2(dot(gradArmQ, dqdx), dot(gradArmQ, dqdy)));
        float dArm = abs(sin(armPhase)) / max(dArmPx, 0.0005);
        float primaryArms = (1.0 - smoothstep(0.0, 1.30, dArm)) * poleFade;

        // 精细等角正交共轭轨迹
        float orthoPhase = (logR * b + (th - u_time * 0.07 - cursorPhase * 0.30)) * 1.5;
        vec2 gradOrthoQ = 1.5 * (b * eR + eT) / r;
        float dOrthoPx = length(vec2(dot(gradOrthoQ, dqdx), dot(gradOrthoQ, dqdy)));
        float dOrtho = abs(sin(orthoPhase)) / max(dOrthoPx, 0.0005);
        float orthoArcs = (1.0 - smoothstep(0.0, 1.10, dOrtho)) * poleFade * 0.32;

        // 黄金比例等比同心环 r_k = r0 * phi^k（精确径向像素距离）
        float phiScale = (logR - log(minDim * 0.062)) / LN_PHI - u_time * 0.045;
        float dPhiPx = abs(fract(phiScale) - 0.5) * (r * LN_PHI);
        float phiRings = (1.0 - smoothstep(0.0, 1.15, dPhiPx)) * poleFade * 0.38;

        lineAlpha = clamp(max(primaryArms * 0.90, max(orthoArcs, phiRings)), 0.0, 0.94);

        // 强调色：极点金环 + 沿螺臂推进的微光脉冲 + 光标近域沿臂高光
        float poleRing = (1.0 - smoothstep(0.0, 1.5, abs(r - minDim * 0.075))) * 0.36;
        float armPulse = primaryArms * (0.20 + 0.32 * smoothstep(0.45, 0.98, cos(logR * 1.8 - u_time * 0.85)));
        float armHighlight = primaryArms * gSp * (0.82 + 0.32 * u_pulse) * followGate;
        accentAlpha = clamp(poleRing + armPulse + armHighlight, 0.0, 0.95);
    } else if (u_motif == 2) {
        // 2. 谐振波纹（解析梯度精确抗锯齿，彻底消除 fwidth 拐点模糊块！）
        float invScale = 1.0 / (minDim * 0.24);
        vec2 q = (uv - center) * invScale;
        float followGate = smoothstep(0.30, 1.0, u_follow);

        float p1 = 2.05 * q.x + 0.52 * q.y + u_time * 0.48;
        float p2 = 1.65 * q.y - 0.62 * q.x - u_time * 0.36;
        float bgField = 0.56 * sin(p1) + 0.44 * cos(p2);
        // 背景波场的解析屏幕像素梯度（绝不依赖 2x2 quad 离散 fwidth）
        vec2 gradBg = vec2(
            0.56 * cos(p1) * 2.05 + 0.44 * sin(p2) * 0.62,
            0.56 * cos(p1) * 0.52 - 0.44 * sin(p2) * 1.65
        ) * invScale;

        // 光标谐振波源（平滑径向干涉行波 + 解析梯度）
        float waveSigma = minDim * 0.34;
        float invSig2 = 1.0 / (2.0 * waveSigma * waveSigma);
        float rSmooth = sqrt(rFocus * rFocus + 25.0);
        float srcEnv = exp(-(rFocus * rFocus) * invSig2);
        float kWave = 26.0 / minDim;
        float wPh = rSmooth * kWave - u_time * 2.8;
        float srcAmp = (0.88 + 0.38 * u_pulse) * followGate;
        float srcWave = cos(wPh) * srcEnv * srcAmp;
        vec2 dirR = dFocus / rSmooth;
        float dSrcDr = srcAmp * srcEnv * (-sin(wPh) * kWave - cos(wPh) * (rFocus / (waveSigma * waveSigma)));
        vec2 gradSrc = dirR * dSrcDr;

        float totalField = bgField + srcWave;
        vec2 totalGrad = gradBg + gradSrc;
        float gradLen = max(length(totalGrad), 0.0012);

        // 用真实距离 dPx = |sin(k * F)| / (k * |∇F|) 渲染锐利均匀等相波纹，绝不在波峰波谷发糊
        float kContour = PI * 1.75;
        float dWavePx = abs(sin(totalField * kContour)) / (kContour * gradLen);
        float waveLines = (1.0 - smoothstep(0.0, 1.25, dWavePx)) * smoothstep(0.0012, 0.0032, gradLen);

        // 主零势节线（更清晰一层骨架）
        float dNodePx = abs(totalField) / gradLen;
        float nodeLine = (1.0 - smoothstep(0.0, 1.35, dNodePx)) * smoothstep(0.0012, 0.0030, gradLen);

        lineAlpha = clamp(max(waveLines * 0.78, nodeLine * 0.92), 0.0, 0.92);

        // 强调色：光标近域清晰扩散涟漪 + 主节线微亮
        float rippleRing = (1.0 - smoothstep(0.0, 1.45, abs(sin(wPh * 0.5)) / max(kWave * 0.5, 0.001))) * srcEnv * followGate;
        float focusCore = (1.0 - smoothstep(0.0, 1.6, abs(rFocus - minDim * 0.042))) * 0.42 * followGate;
        accentAlpha = clamp(nodeLine * 0.24 + rippleRing * (0.62 + 0.28 * u_pulse) + focusCore, 0.0, 0.95);
    } else if (u_motif == 3) {
        // 3. 极坐标星环：天文星盘同心轨道 + 反向岁差刻度 + 双轨巡航强调弧与星点
        vec2 qp = uv - center;
        float rRaw = length(qp);
        float poleFade = smoothstep(minDim * 0.036, minDim * 0.11, rRaw);

        float breathe = sin(u_time * 0.38 - rRaw * (7.5 / minDim)) * 2.2;
        float r = rRaw + breathe;
        float safeQpx = (abs(qp.x) < 1e-4 && abs(qp.y) < 1e-4) ? 1e-4 : qp.x;
        float th = atan(qp.y, safeQpx);

        // 同心测地星环（按屏幕短边自适应间距）
        float ringStep = clamp(minDim * 0.088, 56.0, 84.0);
        float dRings = abs(fract(r / ringStep) - 0.5) * ringStep;
        float rings = (1.0 - smoothstep(0.0, 1.25, dRings)) * poleFade;

        // 12 条主径向子午线缓慢旋转（精确像素弧长抗锯齿，零 ±π 接缝）
        float thMain = (th + u_time * 0.055) * 6.0;
        float dMainRays = abs(sin(thMain)) * rRaw / 6.0;
        float mainRays = (1.0 - smoothstep(0.0, 1.15, dMainRays)) * poleFade * 0.70;

        // 外环 36 格游标精细刻度环（仅在特定轨道带浮现，极具精密仪器感）
        float vernierBand = (1.0 - smoothstep(0.0, 9.0, abs(rRaw - minDim * 0.30)))
                          + (1.0 - smoothstep(0.0, 7.0, abs(rRaw - minDim * 0.44)));
        float thTick = (th - u_time * 0.030) * 18.0;
        float dTicks = abs(sin(thTick)) * rRaw / 18.0;
        float ticks = (1.0 - smoothstep(0.0, 1.05, dTicks)) * clamp(vernierBand, 0.0, 1.0) * 0.52;

        lineAlpha = clamp(max(rings * 0.85, max(mainRays, ticks)), 0.0, 0.92);

        // 双轨反向巡航强调色星弧 + 轨道星点
        float rOrb1 = minDim * 0.21;
        float rOrb2 = minDim * 0.36;
        float orbit1 = 1.0 - smoothstep(0.0, 1.85, abs(rRaw - rOrb1));
        float arc1 = smoothstep(0.32, 0.96, cos(th - u_time * 0.30));
        vec2 sat1 = vec2(cos(u_time * 0.30), sin(u_time * 0.30)) * rOrb1;
        float dot1 = 1.0 - smoothstep(1.8, 4.2, length(qp - sat1));

        float orbit2 = 1.0 - smoothstep(0.0, 1.85, abs(rRaw - rOrb2));
        float arc2 = smoothstep(0.42, 0.97, cos(th + u_time * 0.21));
        vec2 sat2 = vec2(cos(-u_time * 0.21), sin(-u_time * 0.21)) * rOrb2;
        float dot2 = 1.0 - smoothstep(1.8, 4.2, length(qp - sat2));

        accentAlpha = clamp(orbit1 * (0.16 + 0.56 * arc1) + orbit2 * (0.12 + 0.46 * arc2) + dot1 * 0.85 + dot2 * 0.72, 0.0, 0.95);
    }

    // 清晰而不夺目：阅读中心适度柔化，外围几何与强调色星弧/交点层次分明
    vec2 norm = (uv / max(u_res, vec2(1.0))) - vec2(0.5);
    float edgeWeight = mix(0.72, 1.0, smoothstep(0.16, 0.58, length(norm)));
    float baseOpacity = (u_dark == 1 ? 0.082 : 0.068) * edgeWeight;
    float accentOpacity = (u_dark == 1 ? 0.148 : 0.122) * edgeWeight;
    vec3 col = mix(u_ink, u_accent, clamp(accentAlpha * 1.9, 0.0, 1.0));
    float maxAlpha = mix(0.088, 0.155, clamp(accentAlpha, 0.0, 1.0));
    float a = clamp(lineAlpha * baseOpacity + accentAlpha * accentOpacity, 0.0, maxAlpha);
    // 预乘 Alpha 输出，彻底消除 Windows WebGL2 DirectComposition 黑边/闪烁杂色
    fragColor = vec4(col * a, a);
}
