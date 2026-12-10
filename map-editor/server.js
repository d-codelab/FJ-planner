/**
 * 甲板地图编辑器 —— 本地读写服务
 *
 * 作用：把编辑器的改动真正写回 fjj.scene.json（磁盘），而不是只留在浏览器缓存。
 *
 * 用法：
 *   node server.js
 *   然后浏览器打开 http://127.0.0.1:8731/
 *
 * 接口：
 *   GET  /                    → 编辑器页面
 *   GET  /api/scene           → 读取 fjj.scene.json
 *   PUT  /api/scene           → 整体覆盖写入（带备份 + 原子替换）
 *   GET  /api/status          → 服务与文件状态
 */
const http = require('http');
const fs = require('fs');
const path = require('path');

const ROOT = __dirname;
const SCENE = path.join(ROOT, 'fjj.scene.json');
const BACKUP_DIR = path.join(ROOT, '.scene-backups');
const PAGE = path.join(ROOT, '甲板地图编辑器.html');
const PORT = process.env.PORT ? Number(process.env.PORT) : 8731;

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
};

function ensureBackupDir() {
  if (!fs.existsSync(BACKUP_DIR)) fs.mkdirSync(BACKUP_DIR, { recursive: true });
}

/** 写入前先做一份带时间戳的备份，保留最近 50 份 */
function backupCurrent() {
  if (!fs.existsSync(SCENE)) return null;
  ensureBackupDir();
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const dest = path.join(BACKUP_DIR, `scene-${stamp}.json`);
  fs.copyFileSync(SCENE, dest);

  // 只保留最近 50 份
  const files = fs.readdirSync(BACKUP_DIR)
    .filter((f) => f.startsWith('scene-') && f.endsWith('.json'))
    .sort();
  while (files.length > 50) {
    const old = files.shift();
    try { fs.unlinkSync(path.join(BACKUP_DIR, old)); } catch (_) {}
  }
  return path.basename(dest);
}

function sendJSON(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

/** 原子写入：先写临时文件，再 rename 覆盖，避免中途失败导致文件损坏 */
function atomicWrite(target, content) {
  const tmp = `${target}.tmp-${process.pid}-${Date.now()}`;
  fs.writeFileSync(tmp, content, 'utf-8');
  fs.renameSync(tmp, target);
}

const server = http.createServer((req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  const pathname = decodeURIComponent(url.pathname);

  // —— 允许跨域（方便以 file:// 打开页面时也能连上本地服务）
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, PUT, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') { res.writeHead(204); return res.end(); }

  // ---------- API ----------
  if (pathname === '/api/status' && req.method === 'GET') {
    let stat = null;
    try {
      const s = fs.statSync(SCENE);
      stat = { size: s.size, mtime: s.mtime.toISOString() };
    } catch (_) {}
    return sendJSON(res, 200, { ok: true, scene: stat, port: PORT });
  }

  if (pathname === '/api/scene' && req.method === 'GET') {
    try {
      const raw = fs.readFileSync(SCENE, 'utf-8');
      res.writeHead(200, {
        'Content-Type': 'application/json; charset=utf-8',
        'Cache-Control': 'no-store',
      });
      return res.end(raw);
    } catch (e) {
      return sendJSON(res, 500, { ok: false, error: `读取失败: ${e.message}` });
    }
  }

  if (pathname === '/api/scene' && req.method === 'PUT') {
    let chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      try {
        const raw = Buffer.concat(chunks).toString('utf-8');
        // 校验必须是合法 JSON，避免把坏数据写进底层文件
        const parsed = JSON.parse(raw);

        // 基本结构校验
        if (!parsed || typeof parsed !== 'object') throw new Error('不是对象');
        if (!Array.isArray(parsed.points)) throw new Error('缺少 points 数组');
        if (!Array.isArray(parsed.areas)) throw new Error('缺少 areas 数组');

        const bak = backupCurrent();
        const out = JSON.stringify(parsed, null, 2);
        atomicWrite(SCENE, out);

        const st = fs.statSync(SCENE);
        console.log(`[save] ${new Date().toLocaleTimeString()} 写入 ${out.length} 字节，备份 ${bak}`);
        return sendJSON(res, 200, {
          ok: true,
          bytes: st.size,
          mtime: st.mtime.toISOString(),
          backup: bak,
          revision: parsed.modelRevision,
        });
      } catch (e) {
        return sendJSON(res, 400, { ok: false, error: e.message });
      }
    });
    return;
  }

  // ---------- 静态文件 ----------
  let filePath;
  if (pathname === '/' || pathname === '/index.html') {
    filePath = PAGE;
  } else {
    filePath = path.join(ROOT, pathname);
  }

  // 防目录穿越
  if (!path.resolve(filePath).startsWith(path.resolve(ROOT))) {
    res.writeHead(403); return res.end('Forbidden');
  }

  fs.readFile(filePath, (err, data) => {
    if (err) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
      return res.end('404 Not Found: ' + pathname);
    }
    const ext = path.extname(filePath).toLowerCase();

    let body = data;
    const headers = {
      'Content-Type': MIME[ext] || 'application/octet-stream',
      'Cache-Control': 'no-store, no-cache, must-revalidate, max-age=0',
      'Pragma': 'no-cache',
      'Expires': '0',
    };

    // HTML 注入构建戳，确保浏览器不会复用旧页面
    if (ext === '.html') {
      const stamp = Date.now().toString(36);
      body = Buffer.from(
        data.toString('utf-8').replace('</head>', `<script>window.__BUILD__="${stamp}";</script></head>`),
        'utf-8'
      );
      headers['Content-Length'] = body.length;
    }

    res.writeHead(200, headers);
    res.end(body);
  });
});

server.listen(PORT, '127.0.0.1', () => {
  console.log('');
  console.log('  甲板地图编辑器已启动');
  console.log(`  打开：http://127.0.0.1:${PORT}/`);
  console.log(`  数据：${SCENE}`);
  console.log(`  备份：${BACKUP_DIR}`);
  console.log('');
  console.log('  所有修改会自动写回 fjj.scene.json，Ctrl+C 退出');
  console.log('');
});
