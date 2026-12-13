import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const mobileDir = path.resolve(__dirname, '..');
const frontendDir = path.resolve(mobileDir, '..', 'frontend');
const wwwDir = path.resolve(mobileDir, 'www');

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

for (const item of ['index.html', 'favicon.ico', 'css', 'js', 'shaders', 'vendor', 'wasm']) {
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
  for (const item of ['index.html', 'favicon.ico', 'css', 'js', 'shaders', 'vendor', 'wasm']) {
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
