import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const mobileDir = path.resolve(__dirname, '..');
const repoRoot = path.resolve(mobileDir, '..');
const frontendDir = path.resolve(repoRoot, 'frontend');
const wwwDir = path.resolve(mobileDir, 'www');
const contentPacksDir = path.resolve(repoRoot, 'knowweave-content-packs');

function _trimText(str, maxLen) {
  const s = String(str || '').trim();
  if (s.length <= maxLen) return s;
  return `${s.slice(0, Math.max(0, maxLen - 1)).trimEnd()}…`;
}

function _buildCompactSeedCatalog() {
  const indexPath = path.join(contentPacksDir, 'store_catalog_index.json');
  const manifestPath = path.join(contentPacksDir, 'MANIFEST.json');
  const indexData = fs.existsSync(indexPath) ? JSON.parse(fs.readFileSync(indexPath, 'utf8')) : {};
  const manifestData = fs.existsSync(manifestPath) ? JSON.parse(fs.readFileSync(manifestPath, 'utf8')) : {};
  const enrich = indexData.seed_enrichment || {};

  const buildPayload = (maxQPerPack, maxStemLen, maxExpLen, maxDocLen) => {
    const items = [];

    for (const curated of indexData.curated_stage_packs || []) {
      if (!curated || !curated.id) continue;
      const docs = (curated.builtin_docs || []).map((d) => ({
        title: _trimText(d.title, 120),
        source: String(d.source || `store:${curated.id}`),
        text: _trimText(d.text, maxDocLen),
      }));
      items.push({
        id: curated.id,
        title: curated.title,
        description: _trimText(curated.description, 260),
        kind: curated.kind || 'notes',
        stages: curated.stages || [],
        subjects: curated.subjects || [],
        tags: curated.tags || [],
        difficulty: curated.difficulty || ['easy'],
        language: curated.language || 'zh',
        origin: curated.origin || 'authored',
        delivery: curated.delivery || 'builtin-app',
        license: curated.license || 'CC BY 4.0',
        license_url: curated.license_url || '',
        attribution: curated.attribution || '知络 KnowWeave',
        source_url: curated.source_url || '',
        doc_count: docs.length,
        offline_ready: true,
        recommended: true,
        builtin_docs: docs,
        sample_docs: docs.slice(0, 3).map((d) => d.title),
      });
    }

    for (const pack of manifestData.packs || []) {
      if (!pack || !pack.id) continue;
      const meta = enrich[pack.id] || {};
      const item = {
        id: pack.id,
        title: pack.title,
        description: _trimText(meta.description || pack.title, 260),
        kind: pack.kind || 'quiz',
        stages: meta.stages || ['大学'],
        subjects: meta.subjects || pack.subjects || [],
        tags: meta.tags || ['离线可用'],
        question_types: pack.question_types || [],
        difficulty: pack.difficulty || ['easy', 'medium'],
        language: pack.language || 'zh',
        origin: pack.origin || 'imported',
        delivery: 'builtin-seed',
        license: pack.license || 'MIT',
        license_url: meta.license_url || '',
        attribution: pack.attribution || '',
        source_url: pack.source_url || '',
        question_count: Number(pack.question_count || 0),
        doc_count: Number(pack.doc_count || pack.file_count || 0),
        offline_ready: true,
      };

      if (pack.questions_file) {
        const qPath = path.join(contentPacksDir, pack.questions_file);
        if (fs.existsSync(qPath)) {
          try {
            const rawQ = JSON.parse(fs.readFileSync(qPath, 'utf8'));
            const qList = Array.isArray(rawQ) ? rawQ : Array.isArray(rawQ?.questions) ? rawQ.questions : [];
            const seedQuestions = qList
              .filter((q) => q && String(q.stem || q.question || '').trim())
              .slice(0, maxQPerPack)
              .map((q, idx) => ({
                id: String(q.id || `${pack.id}_q${idx + 1}`),
                stem: _trimText(q.stem || q.question, maxStemLen),
                qtype: q.qtype || (Array.isArray(q.options) && q.options.length ? 'choice' : 'short'),
                options: Array.isArray(q.options) ? q.options.slice(0, 6).map((o) => _trimText(o, 140)) : [],
                answer: _trimText(q.answer ?? '', 200),
                explanation: _trimText(q.explanation || '', maxExpLen),
                concepts: Array.isArray(q.concepts) ? q.concepts.slice(0, 4) : (item.subjects || []).slice(0, 2),
                difficulty: typeof q.difficulty === 'number' ? q.difficulty : 0.5,
              }));
            item.seed_questions = seedQuestions;
            item.sample_questions = seedQuestions.slice(0, 3);
            if (!item.question_count) item.question_count = qList.length;
          } catch {}
        }
      } else if (pack.local_path) {
        const dirPath = path.join(contentPacksDir, pack.local_path);
        const docs = [];
        if (fs.existsSync(dirPath) && fs.statSync(dirPath).isDirectory()) {
          const mdFiles = fs
            .readdirSync(dirPath)
            .filter((f) => /\.(?:md|txt)$/i.test(f))
            .sort()
            .slice(0, 3);
          for (const f of mdFiles) {
            try {
              const rawTxt = fs.readFileSync(path.join(dirPath, f), 'utf8');
              docs.push({
                title: f.replace(/\.(?:md|txt)$/i, ''),
                source: `store:${pack.id}/${f}`,
                text: _trimText(rawTxt, maxDocLen),
              });
            } catch {}
          }
        }
        if (docs.length) {
          item.builtin_docs = docs;
          item.sample_docs = docs.map((d) => d.title);
        } else {
          item.builtin_docs = [
            {
              title: pack.title,
              source: `store:${pack.id}/overview.md`,
              text: `# ${pack.title}\n\n${item.description}\n\n- 学科：${(item.subjects || []).join('、')}\n- 许可协议：${item.license}`,
            },
          ];
          item.sample_docs = [pack.title];
        }
      }
      items.push(item);
    }

    return {
      schema_version: '1.0',
      generated_from: 'knowweave-content-packs',
      total_catalog: items.length,
      facets: {
        stages: indexData.stages || [],
        subjects: indexData.subjects || [],
      },
      items,
    };
  };

  const MAX_BYTES = 280 * 1024;
  const tiers = [
    [16, 360, 260, 1200],
    [10, 280, 200, 900],
    [6, 220, 150, 650],
    [4, 180, 120, 480],
  ];
  let serialized = '';
  let chosenCount = 0;
  for (const [maxQ, maxStem, maxExp, maxDoc] of tiers) {
    const payload = buildPayload(maxQ, maxStem, maxExp, maxDoc);
    serialized = JSON.stringify(payload);
    chosenCount = payload.items.length;
    if (Buffer.byteLength(serialized, 'utf8') <= MAX_BYTES) break;
  }

  const outDir = path.join(frontendDir, 'data');
  fs.mkdirSync(outDir, { recursive: true });
  const outPath = path.join(outDir, 'mobile_seed_catalog.json');
  fs.writeFileSync(outPath, serialized, 'utf8');
  const kb = (Buffer.byteLength(serialized, 'utf8') / 1024).toFixed(1);
  console.log(`[sync_web] Generated ${outPath} (${chosenCount} seed packs, ${kb} KB)`);
}

_buildCompactSeedCatalog();

function copyRecursive(src, dst) {
  const stat = fs.statSync(src);
  if (stat.isDirectory()) {
    fs.mkdirSync(dst, { recursive: true });
    for (const entry of fs.readdirSync(src)) {
      copyRecursive(path.join(src, entry), path.join(dst, entry));
    }
    return;
  }
  fs.copyFileSync(src, dst);
}

fs.rmSync(wwwDir, { recursive: true, force: true });
fs.mkdirSync(wwwDir, { recursive: true });

for (const item of ['index.html', 'favicon.ico', 'css', 'js', 'shaders', 'vendor', 'wasm', 'data']) {
  const srcPath = path.join(frontendDir, item);
  if (fs.existsSync(srcPath)) {
    copyRecursive(srcPath, path.join(wwwDir, item));
  }
}

const htmlPath = path.join(wwwDir, 'index.html');
let html = fs.readFileSync(htmlPath, 'utf8');
html = html.replaceAll('/assets/', './');
fs.writeFileSync(htmlPath, html, 'utf8');

// 同步到 Android Capacitor assets/public 目录（若存在），彻底杜绝 www 与 APK 打包资产失步
const androidPublicDir = path.resolve(mobileDir, 'android', 'app', 'src', 'main', 'assets', 'public');
if (fs.existsSync(androidPublicDir)) {
  for (const item of ['index.html', 'favicon.ico', 'css', 'js', 'shaders', 'vendor', 'wasm', 'data']) {
    const srcPath = path.join(wwwDir, item);
    const dstPath = path.join(androidPublicDir, item);
    if (fs.existsSync(srcPath)) {
      fs.rmSync(dstPath, { recursive: true, force: true });
      copyRecursive(srcPath, dstPath);
    }
  }
  console.log(`[sync_web] Synced www -> ${androidPublicDir}`);
}

// 不在安装包中打包或输出任何本机局域网 IP，保障用户网络隐私
console.log(`[sync_web] Synced frontend -> ${wwwDir}`);
