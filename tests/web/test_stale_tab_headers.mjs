import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {appContext} from './app-context.mjs';

const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');

test('each write names the table and decision shown in this tab', async () => {
  let sent;
  const ctx = appContext({publicMode:false, state:null, fetch:async (_path, options) => {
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
  await ctx.request('/api/report', {text:'x'});
  assert.equal(sent['X-Mahjong16-Session'], 'table', 'a report is about the table shown here');
});

test('settings last until the page closes when the browser blocks or fills its storage', () => {
  const setup = source.slice(source.indexOf('const kept ='), source.indexOf('// shortcut: carries'));
  const failing = () => { throw new Error('blocked'); };
  const context = vm.createContext({publicMode:false});
  Object.defineProperty(context, 'localStorage', {get:failing});
  assert.equal(vm.runInContext(`${setup}\nstorage.getItem('a')`, context), null);
  assert.equal(vm.runInContext("storage.setItem('a', true); storage.getItem('a')", context), 'true');
  const full = vm.createContext({publicMode:false, localStorage:{getItem:() => 'old', setItem:failing}});
  assert.equal(vm.runInContext(`${setup}\nstorage.setItem('a', 'new'); storage.getItem('a')`, full), 'new');
});

test('public requests keep the seat credential out of URLs and game state', async () => {
  const saved = new Map(), sent = [];
  const ctx = appContext({
    publicMode:true, state:null, URL,
    location:{href:'https://example.invalid/',replace:path => sent.push(path)},
    sessionStorage:{
      getItem:key => saved.get(key), setItem:(key,value) => saved.set(key,value),
      removeItem:key => saved.delete(key),
    },
    fetch:async (path, options) => {
      sent.push({path, options});
      return sent.length < 3
        ? {ok:true, json:async () => sent.length === 1 ? {token:'private'} : {}}
        : {ok:false, status:401, json:async () => ({code:'public_token_expired',error:'座位已失效'})};
    },
  });
  vm.runInContext(source.slice(source.indexOf('async function request('),
    source.indexOf('async function present(')), ctx);
  const result = await ctx.request('/api/practice', {});
  assert.equal(result.token, undefined);
  await ctx.request('/api/state');
  assert.equal(sent[1].path, '/api/state');
  assert.equal(sent[1].options.credentials, 'omit');
  assert.equal(sent[1].options.headers['X-Mahjong16-Token'], 'private');
  await assert.rejects(ctx.request('/api/start', {}), /座位已失效/);
  assert.ok(![...saved.values()].includes('private'));
  assert.equal(sent.at(-1), '/');
});

test('expired public invitation still prompts to join with the original code', async () => {
  const saved = new Map([['mahjong16-public-token','old']]);
  let invite, redirected, heartbeat;
  const ctx = appContext({
    publicMode:true, state:null, URL, busy:false, roomMode:false,
    location:{href:'https://example.invalid/?room=abcd1234',replace:path => {redirected=path;}},
    sessionStorage:{
      getItem:key => saved.get(key), setItem:(key,value) => saved.set(key,value),
      removeItem:key => saved.delete(key),
    },
    $:() => ({remove(){}}), setInterval:fn => {heartbeat=fn;},
    showHome:async()=>{}, setTableUrl(){}, showJoinRoom:(...args)=>{invite=args;},
    fetch:async (path, options) => options.headers?.['X-Mahjong16-Token']
      ? {ok:false,status:401,json:async()=>({code:'public_token_expired',error:'座位已失效'})}
      : {ok:true,json:async()=>({room_code:null})},
  });
  vm.runInContext(source.slice(source.indexOf('async function request('),
    source.indexOf('async function present(')), ctx);
  await vm.runInContext(source.slice(source.lastIndexOf('(async () => {\n  if (soloMode'),
    source.lastIndexOf('setInterval(async () =>')), ctx);
  assert.equal(redirected, undefined);
  assert.equal(saved.has('mahjong16-public-token'),false);
  assert.equal(invite[0],'ABCD1234');
  assert.match(invite[1],/失效/);
  ctx.state = {hand:[1]};
  let path;
  ctx.request = async url => {path=url;};
  heartbeat();
  assert.equal(path,'/api/home');
});

test('an expired seat on an open room page reloads into the same invitation', async () => {
  const saved = new Map([['mahjong16-public-token','old']]);
  let invite;
  const ctx = appContext({
    publicMode:true, state:null, URL, busy:false, roomMode:true,
    location:{href:'https://example.invalid/?room=ABCD1234',replace:path => {
      ctx.location.href = new URL(path, ctx.location.href).href;
    }},
    sessionStorage:{
      getItem:key => saved.get(key), setItem:(key,value) => saved.set(key,value),
      removeItem:key => saved.delete(key),
    },
    $:() => ({remove(){}}), setInterval(){}, showHome:async()=>{}, setTableUrl(){},
    showJoinRoom:(...args)=>{invite=args;},
    fetch:async (path, options) => options.headers?.['X-Mahjong16-Token']
      ? {ok:false,status:401,json:async()=>({code:'public_token_expired',error:'座位已失效'})}
      : {ok:true,json:async()=>({room_code:null})},
  });
  vm.runInContext(source.slice(source.indexOf('async function request('),
    source.indexOf('async function present(')), ctx);
  await assert.rejects(ctx.request('/api/room/state'), /座位已失效/);
  await vm.runInContext(source.slice(source.lastIndexOf('(async () => {\n  if (soloMode'),
    source.lastIndexOf('setInterval(async () =>')), ctx);
  assert.equal(invite[0],'ABCD1234');
  assert.match(invite[1],/失效/);
  assert.equal(saved.size,0);
});

test('a displaced tab follows room updates without taking the next long poll', async () => {
  const paths = [], delays = [];
  const ctx = appContext({
    state:{version:4, room:{code:'ABCD1234'}}, roomMode:true, pollGeneration:1, busy:false,
    render() {}, setTimeout(fn, delay) { delays.push(delay); fn(); },
    async request(path) {
      paths.push(path);
      if (paths.length === 3) ctx.roomMode = false;
      return paths.length === 1 ? {...ctx.state, poll_retry:true}
        : {version:5, room:ctx.state.room};
    },
  });
  vm.runInContext(source.slice(source.indexOf('async function pollRoom('),
    source.indexOf('async function roomCommand(')), ctx);
  await ctx.pollRoom(1);
  assert.deepEqual(delays, [3000]);
  assert.equal(ctx.state.version, 5);
  assert.match(paths[1], /[?&]passive=1/);
  assert.match(paths[2], /[?&]passive=1/);
});
