import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');

function open(reportsHere = true, request = async () => ({}), state = {round:3}) {
  const nodes = {report:{}, 'report-form':{}, 'report-text':{value:'', isConnected:true},
    modal:{open:false, className:'', close() { this.open = false; }}};
  const send = {disabled:true}, sent = [], toasts = [], opened = [];
  const ctx = vm.createContext({
    reportsHere, note:text => text, state, lastError:'x'.repeat(400), innerWidth:844, innerHeight:390,
    $:id => nodes[id], document:{querySelector:() => send},
    window:{open:(...args) => opened.push(args)}, toast:text => toasts.push(text),
    modal(title, content, className) { nodes.modal.open = true; nodes.modal.className = className; },
    request:(path, body) => { sent.push([path, {...body}]); return request(); },
  });
  vm.runInContext(source.slice(source.indexOf('function reporting()'),
    source.indexOf('function confirmNewPractice()')), ctx);
  nodes.report.onclick();
  return {ctx, nodes, send, sent, toasts, opened,
    type(text) { nodes['report-text'].value = text; nodes['report-text'].oninput(); },
    submit:() => nodes['report-form'].onsubmit({preventDefault() {}})};
}

test('a report needs text and sends only the text, screen size and last error', async () => {
  const page = open();
  assert.equal(page.ctx.reporting(), true);
  await page.submit();
  page.type(' \n ');
  assert.equal(page.send.disabled, true);
  await page.submit();
  assert.deepEqual(page.sent, []);
  page.type('摸牌後畫面沒動');
  assert.equal(page.send.disabled, false);
  page.ctx.state = {round:4};
  const first = page.submit();
  await page.submit();
  await first;
  assert.deepEqual(page.sent, [['/api/report',
    {text:'摸牌後畫面沒動', round:3, screen:'844×390', error:'x'.repeat(300)}]]);
  assert.equal(page.ctx.reporting(), false);
  assert.deepEqual(page.toasts, ['已送出']);
});

test('a failed report keeps the text and can be sent again', async () => {
  const page = open(true, async () => { throw new Error('傳送失敗，請稍後再試。'); });
  page.type('卡住');
  await page.submit();
  assert.equal(page.ctx.reporting(), true);
  assert.equal(page.nodes['report-text'].value, '卡住');
  assert.equal(page.send.disabled, false);
  assert.deepEqual(page.toasts, ['傳送失敗，請稍後再試。']);
  page.nodes['report-text'].value = '';
  page.nodes.report.onclick();
  assert.equal(page.nodes['report-text'].value, '卡住', 'closing the form keeps unsent text');
});

test('a table that failed to load can still be reported', async () => {
  const page = open(true, undefined, null);
  page.type('打不開');
  await page.submit();
  assert.equal(page.sent[0][1].text, '打不開');
  assert.deepEqual(page.toasts, ['已送出']);
});

test('without a receiver the button opens the public issue page', () => {
  const page = open(false);
  assert.equal(page.nodes.modal.open, false);
  assert.deepEqual(page.opened,
    [['https://github.com/yuweiiihuang/mahjong16/issues', '_blank', 'noopener']]);
});

test('settlement never replaces a report being written', () => {
  const ctx = vm.createContext({replay:null, away:false, state:{}, names:[], reporting:() => true,
    modal() { throw new Error('report replaced'); }});
  vm.runInContext(source.slice(source.indexOf('function showResult('),
    source.indexOf('\n}', source.indexOf('function showResult(')) + 2), ctx);
  ctx.showResult();
});
