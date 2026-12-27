import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');
const readLevels = source.slice(source.indexOf('  const readAiLevels ='),
  source.indexOf('  const updateAiNote ='));
const handler = source.slice(source.indexOf("  $('save-settings').onclick=async"),
  source.indexOf("\n};\n$('new-game').onclick"));

test('settings saved under the old name carry over without overwriting newer ones', () => {
  const start = source.indexOf('try {\n  for (const key of Object.keys(localStorage)');
  const migrate = source.slice(start, source.indexOf('\nconst $ =', start));
  const localStorage = {'qinghe-pace':'fast', 'qinghe-sound':'true', 'mahjong16-sound':'false', other:'x'};
  Object.defineProperties(localStorage, {
    getItem:{value:key => Object.hasOwn(localStorage, key) ? localStorage[key] : null},
    setItem:{value:(key, value) => { localStorage[key] = String(value); }},
    removeItem:{value:key => { delete localStorage[key]; }},
  });
  vm.runInContext(migrate, vm.createContext({localStorage}));
  assert.deepEqual({...localStorage}, {'mahjong16-pace':'fast', 'mahjong16-sound':'false', other:'x'});
  const full = Object.defineProperties({'qinghe-pace':'fast'}, {
    getItem:{value:() => null}, setItem:{value:() => { throw new Error('QuotaExceededError'); }},
  });
  assert.doesNotThrow(() => vm.runInContext(migrate, vm.createContext({localStorage:full})),
    'a full store must not stop the table from loading');
});

test('settings save syncs preferences, preserves newer dialogs and restores controls after failure', async () => {
  for (const [replaced, roomMode, failure, done] of [
    [false,false], [true,false], [false,true], [false,false,'font'], [false,true,'request'], [false,false,null,true],
  ]) {
    let finish, closed = 0, presented = 0;
    const stored = new Map(), requests = [], messages = [];
    const nodes = {
      'save-settings': {}, 'tile-font-setting': {value:'mahjong-jp'},
      'sound-setting': {checked:false}, 'flat-setting': {checked:false},
      'auto-ting-setting': {checked:false}, 'hints-setting': {checked:false},
      me:{replaceChildren() {}},
      'pace-setting': {value:roomMode ? 'shared' : 'natural'}, modal:{close() { closed++; }},
    };
    const context = vm.createContext({
      $:id => nodes[id], settingsOrder:[0,1,2,3], state:{auto_ting_discard:true,done}, roomMode, pace:'fast',
      tableView:{
        setFaceFont:() => new Promise((resolve,reject) => {
          finish = () => failure === 'font' ? reject(new Error('font failed')) : resolve();
        }),
        renderer:{shadowMap:{}},
      },
      storage:{setItem:(key,value) => stored.set(key,value)},
      document:{querySelector:() => ({value:'tiles'}), querySelectorAll:() => [], body:{classList:{toggle() {}}}},
      updateSound() {}, renderHand() {}, person() {}, renderTing() {}, renderActions() {}, toast:message => messages.push(message),
      busy:false, request:async (path,body) => {
        requests.push({path,auto_ting_discard:body.auto_ting_discard});
        if (failure === 'request') throw new Error('request failed');
        return {auto_ting_discard:false,done};
      }, present:async () => {presented++;}, render() {},
    });
    vm.runInContext(readLevels + handler, context);
    context.busy = true;
    const blocked = nodes['save-settings'].onclick();
    assert.equal(finish, undefined);
    await blocked;
    assert.equal(context.busy, true);
    assert.equal(stored.size, 0);
    context.busy = false;
    const pending = nodes['save-settings'].onclick();
    assert.equal(context.busy, true);
    assert.equal(nodes['save-settings'].disabled, true);
    if (replaced) nodes['save-settings'] = undefined;
    finish();
    await pending;
    assert.equal(context.busy, false);
    assert.deepEqual(requests,failure === 'font' ? [] : [
      {path:'/api/preferences',auto_ting_discard:false},
    ]);
    if (failure) {
      assert.equal(closed,0);
      assert.equal(stored.size,0);
      assert.equal(nodes['save-settings'].disabled,false);
      assert.equal(nodes['save-settings'].textContent,'儲存');
      assert.deepEqual(messages,['設定儲存失敗，請再試一次']);
      continue;
    }
    assert.equal(closed, replaced ? 0 : 1);
    assert.equal(presented, roomMode || done ? 0 : 1,
      'saving an already completed hand must keep settings until they close');
    assert.equal(stored.get('mahjong16-tile-font'), 'mahjong-jp');
    assert.equal(stored.get('mahjong16-pace'), roomMode ? 'fast' : 'natural');
    assert.equal(stored.get('mahjong16-auto-ting-discard'), 'false');
    assert.equal(stored.get('mahjong16-hints'), 'false');
    assert.equal(stored.get('mahjong16-chi-mode'), 'tiles');
  }
});

test('a seat without a choice keeps its level when settings are saved', () => {
  const selects = [[3,'advanced'], [1,'standard'], [2,'advanced']]
    .map(([seat, value]) => ({value, dataset:{aiSeat:String(seat)}}));
  const context = vm.createContext({state:{ai_levels:['standard','advanced','standard','standard']},
    document:{querySelectorAll:() => selects}});
  assert.deepEqual([...vm.runInContext(`${readLevels};readAiLevels()`, context)],
    ['standard','standard','advanced','advanced']);
});

test('public iPhone install preference stays in the tab', () => {
  const nodes = {'home-install':{}, 'home-install-close':{}, 'install-skip':{}};
  const sessionStorage = {
    getItem:key => sessionStorage[key], setItem:(key,value) => { sessionStorage[key] = value; },
  };
  const context = vm.createContext({
    document:{documentElement:{hasAttribute:name => name === 'data-public'}},
    navigator:{userAgent:'iPhone'}, installed:false, sessionStorage,
    $:id => nodes[id],
  });
  const setup = source.slice(source.indexOf('const publicMode ='), source.indexOf('const $ ='));
  const tip = source.slice(source.indexOf('const isIPhone ='), source.indexOf('async function showHome('));
  vm.runInContext(setup + tip, context);
  assert.equal(nodes['home-install'].hidden, false);
  nodes['home-install-close'].onclick();
  assert.equal(sessionStorage['mahjong16-install-tip'], 'hidden');
});
