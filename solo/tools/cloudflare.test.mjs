// The report receiver in this process, with a stand-in for GitHub: node --test solo/tools/cloudflare.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import app from '../cloudflare/worker.mjs';

const HOST = 'https://table.example', DAY = 86400000;
let calls, newest, answer, allowed;
globalThis.fetch = async (url, {method = 'GET', headers, body, redirect}) => {
  calls.push({url, method, redirect, headers, body:body && JSON.parse(body)});
  return method === 'GET' ? Response.json(newest) : new Response('{}', {status:answer});
};
const env = {REPORT_REPO:'owner/reports', REPORT_TOKEN:'token',
  SOURCES:{limit:async () => ({success:allowed})}};
function send(body, {origin = HOST, vars = env, type = 'application/json'} = {}) {
  return app.fetch(new Request(`${HOST}/api/report`, {method:'POST', duplex:'half',
    headers:{Origin:origin, 'Content-Type':type, 'CF-Connecting-IP':'203.0.113.9', 'User-Agent':'Browser'},
    body:typeof body === 'string' ? body : JSON.stringify(body)}), vars);
}
const report = {text:'畫面卡住', version:'0.4.0', screen:'844x390', error:null, log:{steps:[1, 2]}};
test.beforeEach(() => { calls = []; newest = []; answer = 201; allowed = true; });

test('a report becomes one issue that open_report.py can read back', async () => {
  assert.equal((await send(report)).status, 200);
  assert.deepEqual(calls.map(call => call.method), ['GET', 'POST']);
  assert.ok(calls.every(call => call.url.includes('/repos/owner/reports/issues')));
  const {title, body} = calls[1].body;
  assert.equal(title, '回報：畫面卡住');
  const line = body.split('\n').filter(text => text.startsWith('    {"text":')).at(-1);
  assert.deepEqual(JSON.parse(line), report);
  assert.ok(!body.includes('203.0.113.9'), 'the address stays out');
});

test('words from a stranger stay inside indented code', async () => {
  const words = '第一行\r\n@someone\r<b>x</b>\u2028    # y';
  await send({...report, text:words, screen:'a\n@someone'});
  const text = calls[1].body.body;
  for (const line of text.split(/\r\n|[\n\r\u2028\u2029]/)) {
    assert.ok(/^( {4}.*|---|玩家說明：|回報資料：|)$/.test(line), line);
  }
  const line = text.split('\n').find(line => line.startsWith('    {"text":'));
  assert.equal(JSON.parse(line).text, words);
});

test('a report without a hand is still filed, and one that is too long loses the hand', async () => {
  await send({...report, log:null});
  assert.match(calls[1].body.body, /沒有牌譜/);
  await send({...report, text:'\n'.repeat(1900) + 'x', log:'a'.repeat(55000)});  // Quoting adds to it.
  assert.equal(calls.length, 4);
  assert.match(calls[3].body.body, /牌譜太長，沒有附上/);
  assert.ok(calls[3].body.body.length <= 65536);
});

test('the day is full once the fiftieth newest issue is under a day old', async () => {
  newest = [{created_at:new Date(Date.now() - DAY / 2).toISOString()}];
  assert.equal((await send(report)).status, 429);
  assert.equal(calls.length, 1);
  assert.match(calls[0].url, /per_page=1&page=50$/);
  newest = [{created_at:new Date(Date.now() - DAY * 2).toISOString()}];
  assert.equal((await send(report)).status, 200);
});

test('nothing reaches GitHub for a refused request', async () => {
  allowed = false;
  assert.equal((await send(report)).status, 429);
  allowed = true;
  assert.equal((await send(report, {origin:'https://other.example'})).status, 400);
  assert.equal((await send(report, {type:'text/plain'})).status, 400);
  assert.equal((await send('{')).status, 400);
  assert.equal((await send('null')).status, 400);
  assert.equal((await send({...report, text:' '})).status, 400);
  assert.equal((await send('x'.repeat(60001))).status, 413);
  assert.equal((await send(report, {vars:{SOURCES:env.SOURCES}})).status, 503);
  assert.equal(calls.length, 0);
});

test('the token does not follow a redirect', async () => {
  await send(report);
  assert.ok(calls.every(call => call.redirect === 'manual'));
});

test('a failure at GitHub is told to the player without details', async () => {
  answer = 403;
  const response = await send(report);
  assert.equal(response.status, 502);
  assert.deepEqual(await response.json(), {error:'傳送失敗，請稍後再試。'});
});

test('a missing file is never kept by the browser', async () => {
  const response = await app.fetch(new Request(`${HOST}/r/gone/app.js`), env);
  assert.equal(response.status, 404);
  assert.equal(response.headers.get('Cache-Control'), 'no-store');
});
