import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {appContext} from './app-context.mjs';

const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');

test('each write names the table and decision shown in this tab', async () => {
  let sent;
  const ctx = appContext({state:null, fetch:async (_path, options) => {
    sent = options.headers;
    return {ok:true, json:async () => ({})};
  }});
  vm.runInContext(source.slice(source.indexOf('async function request('),
    source.indexOf('async function present(')), ctx);
  ctx.state = {room:{code:'ABCD1234'}};
  for (const path of ['start','next','action','leave'].map(name => `/api/room/${name}`)
    .concat('/api/ai')) {
    await ctx.request(path, {});
    assert.equal(sent['X-Mahjong16-Room'], 'ABCD1234', path);
  }
  await ctx.request('/api/room/join', {code:'WXYZ5678'});
  assert.equal(sent['X-Mahjong16-Room'], undefined, 'joining chooses a different room');
  ctx.state = {session_id:'table', decision_token:'turn'};
  await ctx.request('/api/action', {type:'PASS'});
  assert.equal(sent['X-Mahjong16-Session'], 'table');
  assert.equal(sent['X-Mahjong16-Decision'], 'turn');
  await ctx.request('/api/next', {});
  assert.equal(sent['X-Mahjong16-Decision'], undefined);
});
