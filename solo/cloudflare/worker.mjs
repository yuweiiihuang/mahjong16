// Receives problem reports from the page and files each as an issue in a private repository.
// The sender's address is not stored; it only counts toward a short rate limit.

const MAX_REPORT = 60000;  // GitHub refuses issues longer than 65536 characters.
const DAILY = 50;

const reply = (status, error) => Response.json(error ? {error} : {}, {status,
  headers:{'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'}});
const FAILED = '傳送失敗，請稍後再試。';
const BUSY = '回報次數已達上限，請稍後再試。';

/** Indented code keeps mentions, links and HTML from a stranger inert. */
const quote = text => text.split(/\r\n|[\n\r\u2028\u2029]/).map(line => '    ' + line).join('\n');
const oneLine = (value, length) => typeof value === 'string'
  ? value.replace(/\s+/g, ' ').trim().slice(0, length) : '';

/** Read at most MAX_REPORT bytes, whatever the sender claims the length is. */
async function read(request) {
  const parts = [];
  let size = 0;
  for await (const part of request.body ?? []) {
    if ((size += part.length) > MAX_REPORT) return null;
    parts.push(part);
  }
  return new Blob(parts).text();
}

function issue({text, version, screen, error, log}, agent) {
  const about = Object.entries({版本:oneLine(version, 20), 畫面:oneLine(screen, 100),
    瀏覽器:oneLine(agent, 300), 錯誤:oneLine(error, 500)})
    .filter(([, value]) => value).map(([name, value]) => `${name}：${value}`).join('\n');
  // The whole report as one line, for solo/tools/open_report.py. Its heading cannot be forged,
  // because everything the player wrote is indented.
  const data = JSON.stringify({text, version, screen, error, log})
    .replace(/[\u2028\u2029]/g, mark => mark === '\u2028' ? '\\u2028' : '\\u2029');
  const parts = ['玩家說明：\n\n' + quote(text), quote(about),
    log ? '回報資料：\n\n' + quote(data) : '這一局沒有牌譜。'];
  let body = parts.join('\n\n---\n\n');
  if (body.length > 65000) body = [...parts.slice(0, 2), '牌譜太長，沒有附上。'].join('\n\n---\n\n');
  return {title:`回報：${oneLine(text, 40)}`, body};
}

async function report(request, env) {
  if (request.headers.get('Origin') !== new URL(request.url).origin
      || request.headers.get('Content-Type') !== 'application/json') return reply(400, FAILED);
  const {success} = await env.SOURCES.limit({key:request.headers.get('CF-Connecting-IP') ?? ''});
  if (!success) return reply(429, BUSY);
  const raw = await read(request).catch(() => null);
  if (raw === null) return reply(413, FAILED);
  let sent;
  try { sent = JSON.parse(raw); } catch { return reply(400, FAILED); }
  if (typeof sent?.text !== 'string' || !sent.text.trim() || sent.text.length > 2000) {
    return reply(400, FAILED);
  }
  if (!env.REPORT_REPO || !env.REPORT_TOKEN) return reply(503, FAILED);
  const url = `https://api.github.com/repos/${env.REPORT_REPO}/issues`;
  const github = (query, init) => fetch(url + query, {...init, redirect:'manual', signal:AbortSignal.timeout(8000),
    headers:{Authorization:`Bearer ${env.REPORT_TOKEN}`, Accept:'application/vnd.github+json',
      'Content-Type':'application/json', 'User-Agent':'mahjong16'}});
  try {
    // The issues themselves are the daily count: look at how old the 50th newest one is.
    const past = await github(`?state=all&sort=created&direction=desc&per_page=1&page=${DAILY}`);
    if (!past.ok) throw new Error(past.status);
    const [oldest] = await past.json();
    if (oldest && Date.now() - Date.parse(oldest.created_at) < 86400000) return reply(429, BUSY);
    const made = await github('', {method:'POST',
      body:JSON.stringify(issue(sent, request.headers.get('User-Agent')))});
    if (made.status !== 201) throw new Error(made.status);
    return reply(200);
  } catch {
    return reply(502, FAILED);
  }
}

/** Answered here because the rules in _headers would let browsers keep "not found" for a year. */
const missing = () => new Response('<!doctype html><html lang="zh-Hant"><meta charset="utf-8">'
  + '<title>找不到頁面</title><p>找不到頁面。<a href="/">回首頁</a></p></html>', {status:404,
  headers:{'Content-Type':'text/html; charset=utf-8', 'Cache-Control':'no-store',
    'X-Content-Type-Options':'nosniff', 'Content-Security-Policy':"default-src 'none'"}});

export default {
  fetch(request, env) {
    const {pathname} = new URL(request.url);
    if (!pathname.startsWith('/api/')) return missing();
    if (pathname !== '/api/report') return reply(404, '不支援這項功能。');
    return request.method === 'POST' ? report(request, env) : reply(405, FAILED);
  },
};
