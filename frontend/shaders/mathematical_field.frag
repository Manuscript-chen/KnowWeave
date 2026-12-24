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
        // 1. 星芒点阵（对标 Figma / Vercel Geist / Aceternity 点阵聚光画布）：精密微点矩阵 + 4x4 游标十字准星 + 清晰极光呼吸波 + 漫游/光标聚光位移
        float dotPitch = clamp(floor(minDim * 0.036 + 0.5), 26.0, 34.0);
        // 标准流动 (u_follow=0.26) 自动唤醒 0.44 漫游聚光场，跟随交互 (u_follow=1.0) 满幅响应光标
        float followGate = clamp(u_follow * 1.70, 0.0, 1.0);
        float cursorGate = smoothstep(0.32, 1.0, u_follow);
        float spotSigma = minDim * 0.22;
        float gSpot = exp(-(rFocus * rFocus) / (2.0 * spotSigma * spotSigma));

        // 聚光磁力柔性排斥场（近域微点外推回弹，标准流动也有轻柔呼吸位移）
        vec2 dirF = dFocus / (rFocus + 1.0);
        vec2 disp = dirF * (7.6 * (1.0 + 0.38 * u_pulse) * gSpot * (1.0 - 0.38 * gSpot) * followGate);
        vec2 pDot = (uv - center) - disp;

        vec2 cellIdx = floor(pDot / dotPitch + 0.5);
        vec2 local = pDot - cellIdx * dotPitch;
        float dCenter = length(local);

        // 对角双相极光呼吸波：从容舒缓掠过画布，既有呼吸韵律又不抢占正文视觉焦点
        float phaseWave = 0.5 + 0.5 * sin(cellIdx.x * 0.27 + cellIdx.y * 0.21 - u_time * 0.78)
                                    * cos(cellIdx.x * 0.13 - cellIdx.y * 0.18 + u_time * 0.48);
        float gleam = smoothstep(0.36, 0.92, phaseWave);

        // 每 4x4 主格点绘制精密游标微十字 (+)，其余绘制饱满抗锯齿圆微点
        vec2 mod4 = abs(mod(cellIdx + vec2(2.0), 4.0) - vec2(2.0));
        float isCross = step(1.5, mod4.x) * step(1.5, mod4.y);

        float dotRadius = 1.24 + 0.54 * gleam + (0.86 + 0.30 * u_pulse) * gSpot * followGate;
        float circleDot = (1.0 - smoothstep(dotRadius - 0.55, dotRadius + 0.55, dCenter)) * (1.0 - isCross);

        float armLen = 4.6 + 0.65 * gleam + 1.15 * gSpot * followGate;
        float crossH = (1.0 - smoothstep(0.0, 0.98, abs(local.y))) * (1.0 - smoothstep(armLen - 0.60, armLen + 0.60, abs(local.x)));
        float crossV = (1.0 - smoothstep(0.0, 0.98, abs(local.x))) * (1.0 - smoothstep(armLen - 0.60, armLen + 0.60, abs(local.y)));
        float vernierCross = max(crossH, crossV) * isCross;

        float markShape = max(circleDot * (0.82 + 0.18 * gleam), vernierCross * 0.94);
        float fieldVeil = gSpot * 0.07 * followGate + gleam * 0.032;
        lineAlpha = clamp(max(markShape, fieldVeil * 0.40), 0.0, 0.94);

        float ripple = (0.5 + 0.5 * cos(rFocus * (20.0 / minDim) - u_time * 2.8)) * gSpot * u_pulse * cursorGate;
        float spotGlow = markShape * (gSpot * (0.88 + 0.28 * u_pulse) * followGate + gleam * 0.56) + fieldVeil * 0.48;
        accentAlpha = clamp(spotGlow + ripple * markShape * 0.50, 0.0, 0.94);
    } else if (u_motif == 2) {
        // 2. 等距晶格（对标 Stripe / Linear 60° 轴测测地线织络）：正三角细线晶格 + 舒缓彗星流光 + 漫游/光标六角晶胞微辉
        float triPitch = clamp(minDim * 0.080, 52.0, 72.0);
        float followGate = clamp(u_follow * 1.65, 0.0, 1.0);
        float hexSigma = minDim * 0.22;
        float gHex = exp(-(rFocus * rFocus) / (2.0 * hexSigma * hexSigma));

        vec2 p = uv - center;
        float u1 = p.y / triPitch;
        float u2 = (0.8660254 * p.x + 0.5 * p.y) / triPitch;
        float u3 = (-0.8660254 * p.x + 0.5 * p.y) / triPitch;

        float d1 = abs(fract(u1 + 0.5) - 0.5) * triPitch;
        float d2 = abs(fract(u2 + 0.5) - 0.5) * triPitch;
        float d3 = abs(fract(u3 + 0.5) - 0.5) * triPitch;

        float l1 = 1.0 - smoothstep(0.0, 1.08, d1);
        float l2 = 1.0 - smoothstep(0.0, 1.08, d2);
        float l3 = 1.0 - smoothstep(0.0, 1.08, d3);
        float latticeLines = max(l1, max(l2, l3)) * 0.76;

        // 正三角晶格六向交汇顶点晶珠（随时间轻柔呼吸）
        float dVertex = sqrt(d1 * d1 + d2 * d2) * 0.80;
        float idx1 = floor(u1 + 0.5);
        float idx2 = floor(u2 + 0.5);
        float idx3 = floor(u3 + 0.5);
        float vBreath = 0.68 + 0.32 * sin(u_time * 0.95 + idx1 * 0.9 + idx2 * 1.1);
        float vertices = (1.0 - smoothstep(1.15, 2.55, dVertex)) * 0.88 * vBreath;

        // 沿三组晶轴滑行的流光彗星脉冲（每 3 条轨道激活 1 条，留白呼吸不抢视线）
        float s1 = p.x / triPitch;
        float s2 = (-0.5 * p.x + 0.8660254 * p.y) / triPitch;
        float s3 = (-0.5 * p.x - 0.8660254 * p.y) / triPitch;

        float act1 = 1.0 - step(0.5, abs(mod(idx1, 3.0)));
        float act2 = 1.0 - step(0.5, abs(mod(idx2 + 1.0, 3.0)));
        float act3 = 1.0 - step(0.5, abs(mod(idx3 + 2.0, 3.0)));

        float w1 = 1.0 - smoothstep(0.0, 1.55, d1);
        float w2 = 1.0 - smoothstep(0.0, 1.55, d2);
        float w3 = 1.0 - smoothstep(0.0, 1.55, d3);
        float pulse1 = w1 * act1 * smoothstep(0.60, 0.995, cos(s1 * 0.76 - u_time * 0.68 + idx1 * 1.7));
        float pulse2 = w2 * act2 * smoothstep(0.64, 0.995, cos(s2 * 0.76 + u_time * 0.58 + idx2 * 2.1));
        float pulse3 = w3 * act3 * smoothstep(0.68, 0.995, cos(s3 * 0.76 - u_time * 0.50 + idx3 * 1.4));
        float glidingPulses = max(pulse1, max(pulse2, pulse3)) * 0.84;

        // 晶胞内部微光呼吸与漫游/光标灯笼提亮
        float cellBreath = (0.5 + 0.5 * sin(idx1 * 0.65 - idx2 * 0.55 + u_time * 0.65)) * gHex * 0.11 * followGate;
        lineAlpha = clamp(max(max(latticeLines, vertices), cellBreath * 0.45), 0.0, 0.92);

        float lanternGlow = max(latticeLines * 1.15, vertices * 1.12) * gHex * (0.82 + 0.28 * u_pulse) * followGate;
        accentAlpha = clamp(glidingPulses + lanternGlow + vertices * glidingPulses * 0.52 + cellBreath * 0.75, 0.0, 0.94);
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

    // 层次温润清晰而不抢占阅读视野：中心正文阅读区自然退让 (edgeWeight 0.68->1.0)，四周渐显呼吸节律，四款纹样亮度体系融为一体
    vec2 norm = (uv / max(u_res, vec2(1.0))) - vec2(0.5);
    bool isBoostedMotif = (u_motif == 1 || u_motif == 2);
    float edgeWeight = mix(0.68, 1.0, smoothstep(0.12, 0.58, length(norm)));
    float baseOpacity = (isBoostedMotif ? (u_dark == 1 ? 0.104 : 0.086) : (u_dark == 1 ? 0.094 : 0.078)) * edgeWeight;
    float accentOpacity = (isBoostedMotif ? (u_dark == 1 ? 0.184 : 0.152) : (u_dark == 1 ? 0.165 : 0.138)) * edgeWeight;
    vec3 col = mix(u_ink, u_accent, clamp(accentAlpha * 1.75, 0.0, 1.0));
    float maxAlpha = mix(isBoostedMotif ? 0.106 : 0.098, isBoostedMotif ? 0.192 : 0.175, clamp(accentAlpha, 0.0, 1.0));
    float a = clamp(lineAlpha * baseOpacity + accentAlpha * accentOpacity, 0.0, maxAlpha);
    // 预乘 Alpha 输出，彻底消除 Windows WebGL2 DirectComposition 黑边/闪烁杂色
    fragColor = vec4(col * a, a);
}
