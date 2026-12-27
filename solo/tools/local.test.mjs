// The page's requests answered in this process, without a browser. Run solo/build.sh first, then
// node --test solo/tools/local.test.mjs from the repository root.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {spawnSync} from 'node:child_process';

const site = new URL('../out/site/', import.meta.url);
let stored, storageWorks, reports, files, downloads, workers, tabs = 0;
// The same tiles every time, so that no run meets a hand too short for a test.
let seed = 1;
Object.defineProperty(globalThis, 'crypto', {value:{getRandomValues(list) {
  for (let i = 0; i < list.length; i++) {
    seed = seed + 0x6d2b79f5 | 0;
    let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
    list[i] = t ^ t >>> 14;
  }
  return list;
}}});
globalThis.location = {href:'https://table.example/'};
globalThis.localStorage = {
  getItem(key) { if (!storageWorks) throw new Error('blocked'); return stored.get(key) ?? null; },
  removeItem(key) { stored.delete(key); },
  setItem(key, value) {
    if (!storageWorks) throw new Error('blocked');
    assert.ok(locked, 'saved while other tabs are kept out');
    stored.set(key, value);
  },
};
let locked = false, line = Promise.resolve();
Object.defineProperty(globalThis, 'navigator', {value:{locks:{request(name, work) {
  const turn = line.then(async () => { locked = true; try { return await work(); } finally { locked = false; } });
  line = turn.catch(() => {});
  return turn;
}}}});
globalThis.fetch = async (path, options) => {
  if (path === '/api/report') { reports.push(JSON.parse(options.body)); return {ok:true}; }
  const name = String(path).split('/').pop();
  downloads.push(name);
  if (files[name] === null) throw new Error('offline');
  return new Response(files[name] ?? readFileSync(new URL(name, site)));
};
// Each worker is its own copy of the script, answering only the tab that started it.
const script = readFileSync(new URL('worker.mjs', site), 'utf8').replaceAll('import.meta.url', JSON.stringify(site.href));
globalThis.Worker = class {
  constructor() {
    this.run = new Function('postMessage', `let onmessage;\n${script}\nreturn onmessage;`)(
      data => { if (!this.dead) this.onmessage({data:structuredClone(data)}); });
    workers.push(this);
  }
  postMessage(data) { if (!this.dead) this.run({data:structuredClone(data)}); }
  terminate() { this.dead = true; }
};

/** Open a tab, or the same one again after a reload. Its request() works like the page's. */
async function open() {
  const {send, code} = await import(`../out/site/local.mjs?tab=${++tabs}`);
  let shown = null;
  return {code, async request(path, body) {
    const headers = shown && {'X-Mahjong16-Session':shown.session_id,
      'X-Mahjong16-Decision':shown.decision_token};
    const response = await send(path, body && {headers:headers ?? {}, body:JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    if (data.session_id) shown = data;
    return data;
  }};
}
function reset() { stored = new Map(); storageWorks = true; reports = []; files = {}; downloads = []; workers = []; }
const settled = ({playback, ...state}) => state;
const choose = state => {
  const of = type => state.legal_actions.find(action => action.type === type);
  return of('HU') ?? of('TING') ?? of('PONG') ?? of('PASS') ?? state.legal_actions[0];
};
async function finish(tab, state) {
  while (!state.done) state = await tab.request('/api/action', choose(state));
  return state;
}
async function begin(levels) {
  const tab = await open();
  await tab.request('/api/practice', {});
  if (levels) await tab.request('/api/ai', {levels});
  return [tab, await tab.request('/api/start', {})];
}

test('hands play on through reloads, with points, seats and levels kept', async () => {
  reset();
  let [tab, state] = await begin(['standard', 'advanced', 'standard', 'advanced']);
  await tab.request('/api/player/name', {name:' 小明 '});
  let steps = 0;
  for (let round = 1; round <= 12; round++) {
    assert.equal(state.round, round);
    assert.deepEqual(state.ai_degraded, [false, false, false, false]);
    while (!state.done) {
      assert.ok(state.legal_actions.length, 'the player always has a choice');
      state = await tab.request('/api/action', choose(state));
      if (++steps % 5 === 0 || state.done) {
        tab = await open();
        const home = await tab.request('/api/home');
        assert.deepEqual(home.practice, {id:state.session_id, hand_id:null, round});
        assert.equal(home.can_start_practice, state.done);
        const again = await tab.request(`/api/state?table=${state.session_id}`);
        assert.deepEqual(again, {...settled(state), player_name:'小明'});
        state = again;
      }
    }
    assert.equal(state.totals.reduce((a, b) => a + b), 4000);
    state = await tab.request('/api/next', {});
  }
});

test('the rules dialog states the rules of this build', async () => {
  const {record} = JSON.parse(readFileSync(new URL('build.json', site)));
  const {rulesPage} = await import('../out/site/rules.mjs');
  const text = rulesPage(record).replace(/<br>|<\/?(tr|td|th|span)[^>]*>/g, ' ').replace(/<[^>]*>/g, '').replace(/\s+/g, ' ');
  assert.match(text, /底 100 每台 20，無上限 .*莊家 收付加 1 台/);
  assert.match(text, /1 台 圈風牌 .* 2 台 .* 3 台 門清自摸 .*32 台 天胡/);
  for (const [name, label] of Object.entries(record.scoring.labels)) {
    if (name !== 'dealer') assert.equal(text.split(` ${label} `).length, name === 'zimo' ? 3 : 2, label);
  }
  // The restrictions are written out, so a changed default must change the page too.
  for (const [name, value] of Object.entries({allow_upstream_gang:false, allow_immediate_kakan_after_pong:false,
    allow_same_tile_discard_after_chi:false, allow_other_end_discard_after_chi:false,
    allow_same_tile_discard_after_pong:false, allow_open_kong_draw_win:false, pass_blocks_pong:true,
    pass_blocks_wins:true, dead_wall_mode:'fixed'})) assert.equal(record.rules[name], value, name);
});

test('the record adds each hand once, survives a new table and can be cleared', async () => {
  reset();
  let [tab, state] = await begin(), sum = 0, wins = 0, best = 0, jangs = 0;
  for (let hand = 1; hand <= 60; hand++) {
    state = await finish(tab, state);
    const won = state.settlement.payments[0], before = state.jang_count;
    sum += won; best = Math.max(best, won); wins += Number(state.winner === 0);
    tab = await open();
    await tab.request(`/api/state?table=${state.session_id}`);
    const record = await tab.request('/api/record');
    state = await tab.request('/api/next', {});
    jangs += state.jang_count - before;
    assert.deepEqual(record, {format:1, jangs, hands:hand, wins, points:sum, best});
  }
  assert.ok(jangs >= 1, 'long enough to finish a 將');
  await finish(tab, state);
  await tab.request('/api/new', {});
  assert.equal((await tab.request('/api/record')).hands, 61);
  assert.equal((await tab.request('/api/record/clear', {})).hands, 0);
  assert.equal((await (await open()).request('/api/record')).hands, 0);
});

test('an older tab cannot act on a newer move, then catches up', async () => {
  reset();
  const [one, state] = await begin();
  const two = await open();
  const same = await two.request(`/api/state?table=${state.session_id}`);
  const newer = await two.request('/api/action', choose(same));
  await assert.rejects(one.request('/api/action', choose(state)), /其他分頁更新/);
  assert.deepEqual(await one.request('/api/state'), settled(newer));
  await finish(one, newer);
  await one.request('/api/new', {});
  await assert.rejects(two.request('/api/action', choose(newer)), /找不到這桌/);
});

test('when two tabs choose at once, one choice counts and the other is refused', async () => {
  for (let i = 0; i < 20; i++) {
    reset();
    const [one, state] = await begin();
    const two = await open(), same = await two.request(`/api/state?table=${state.session_id}`);
    const last = state.legal_actions.at(-1);
    const done = await Promise.allSettled([one.request('/api/action', choose(state)), two.request('/api/action', last)]);
    assert.deepEqual(done.map(d => d.status).sort(), ['fulfilled', 'rejected']);
    assert.match(done.find(d => d.reason).reason.message, /其他分頁更新/);
    const kept = settled(done.find(d => d.value).value);
    assert.deepEqual(await one.request('/api/state'), kept);
    assert.deepEqual(await two.request('/api/state'), kept);
    assert.ok(same.legal_actions.length);
  }
});

test('a new table keeps the name and the automatic discard setting', async () => {
  reset();
  const [tab, state] = await begin();
  await tab.request('/api/player/name', {name:'小明'});
  await finish(tab, await tab.request('/api/preferences', {auto_ting_discard:false}));
  const fresh = await tab.request('/api/new', {});
  assert.equal(fresh.player_name, '小明');
  assert.equal(fresh.auto_ting_discard, false);
  assert.deepEqual(fresh.totals, [1000, 1000, 1000, 1000]);
  assert.notEqual(fresh.session_id, state.session_id);
});

test('a broken engine is started again where the table was', async () => {
  for (storageWorks of [true, false]) {
    const works = storageWorks;
    reset();
    storageWorks = works;
    const [tab, state] = await begin();
    const run = workers[0].run;
    workers[0].run = ({data}) => data.call === 'table_act'
      ? workers[0].onmessage({data:{id:data.id, error:'broken'}}) : run({data});
    await assert.rejects(tab.request('/api/action', choose(state)), /broken/);
    assert.deepEqual(await tab.request('/api/state'), settled(state));
    assert.equal(workers.length, 2);
    await finish(tab, state);
  }
});

test('refused requests change nothing', async () => {
  reset();
  const [tab, state] = await begin();
  const before = stored.get('mahjong16-solo-table');
  await assert.rejects(tab.request('/api/action', {type:'ANGANG', tile:99}), /已失效/);
  await assert.rejects(tab.request('/api/action', {type:'NOTHING'}), /已失效/);
  await assert.rejects(tab.request('/api/next', {}), /尚未結束/);
  await assert.rejects(tab.request('/api/start', {}), /已開局/);
  await assert.rejects(tab.request('/api/new', {}), /尚未結束/);
  await assert.rejects(tab.request('/api/practice', {}), /未打完/);
  await assert.rejects(tab.request('/api/rooms', {}), /不支援/);
  assert.equal(stored.get('mahjong16-solo-table'), before);
  assert.deepEqual(await tab.request('/api/state'), settled(state));
});

test('a table from other rules, or a damaged one, is dropped with a notice', async () => {
  for (const damage of [saved => { saved.rules_version++; }, saved => { saved.format++; },
    saved => { saved.hand.steps[0][1] = 0x7fff; }, saved => { saved.hand.start.pop(); },
    saved => { saved.hand.start[30] = 77; }, saved => { delete saved.hand.steps; },
    saved => { saved.hand.steps.push([0]); }, saved => { saved.hand.steps.pop(); },
    saved => { delete saved.levels; }, saved => { saved.hand.start = {}; },
    saved => { saved.hand.start[0] = 0; }, saved => { saved.hand.start[3] = 4; },
    saved => { saved.hand.start[18] = 257; }, saved => { saved.done = true; },
    saved => { saved.moves++; }, saved => { saved.hand = null; }, saved => { delete saved.hand; }]) {
    reset();
    const [tab, state] = await begin();
    await tab.request('/api/action', choose(state));
    const saved = JSON.parse(stored.get('mahjong16-solo-table'));
    damage(saved);
    stored.set('mahjong16-solo-table', JSON.stringify(saved));
    const home = await (await open()).request('/api/home');
    assert.match(home.notice, /無法(接續|讀取)/);
    assert.equal(home.practice, null);
    assert.equal(home.can_start_practice, true);
    await begin();
  }
  reset();
  stored.set('mahjong16-solo-table', '{');
  assert.match((await (await open()).request('/api/home')).notice, /無法讀取/);
});

test('a hand that could not be saved is not counted, and a damaged record starts again', async () => {
  reset();
  let [tab, state] = await begin();
  const save = localStorage.setItem;
  localStorage.setItem = (key, value) => {
    if (key === 'mahjong16-solo-table') throw new Error('full');
    save(key, value);
  };
  await finish(tab, state);
  localStorage.setItem = save;
  assert.equal((await tab.request('/api/record')).hands, 0);
  tab = await open();
  state = await tab.request('/api/state');
  assert.equal(state.done, false, 'the hand is still there to finish');
  await finish(tab, state);
  assert.equal((await tab.request('/api/record')).hands, 1);
  stored.set('mahjong16-solo-record', '{"format":1,"hands":"<b>"}');
  assert.equal((await tab.request('/api/record')).hands, 0);
});

test('play goes on while a report is on its way', async () => {
  reset();
  const [tab, state] = await begin(), normal = globalThis.fetch;
  let arrive;
  globalThis.fetch = (path, options) => path === '/api/report'
    ? new Promise(resolve => { arrive = () => resolve({ok:false}); }) : normal(path, options);
  const sent = assert.rejects(tab.request('/api/report', {text:'慢', round:1, screen:'', error:''}), /傳送失敗/);
  await finish(tab, state);
  arrive();
  await sent;
  globalThis.fetch = normal;
});

test('without storage the table still plays, and without the model it says so', async () => {
  reset();
  storageWorks = false;
  files['model.bin.gz'] = null;
  const log = console.error;
  console.error = () => {};
  const [tab, state] = await begin(['standard', 'advanced', 'advanced', 'advanced']);
  assert.match((await tab.request('/api/home')).notice, /已停用儲存/);
  const end = await finish(tab, state);
  console.error = log;
  assert.ok(end.settlement);
  assert.deepEqual(end.ai_degraded, [false, true, true, true]);
  assert.equal(end.ai_failure_reasons[1], 'unavailable');
});

test('a seat that fell back stays so for the hand, also after a reload', async () => {
  reset();
  files['model.bin.gz'] = null;
  const log = console.error;
  console.error = () => {};
  let [tab, state] = await begin(['standard', 'advanced', 'advanced', 'advanced']);
  while (!state.ai_degraded.includes(true)) state = await tab.request('/api/action', choose(state));
  delete files['model.bin.gz'];
  const fell = state.ai_degraded;
  tab = await open();
  assert.deepEqual((await tab.request(`/api/state?table=${state.session_id}`)).ai_degraded, fell);
  state = await finish(tab, state);
  fell.forEach((on, pid) => assert.ok(!on || state.ai_degraded[pid]));
  assert.ok(downloads.filter(name => name === 'model.bin.gz').length <= 4, 'does not keep asking');
  state = await tab.request('/api/next', {});
  assert.deepEqual(state.ai_degraded, [false, false, false, false]);
  console.error = log;
});

test('a table of standard opponents never waits for the model', async () => {
  reset();
  files['model.bin.gz'] = null;
  let [tab, state] = await begin(['standard', 'advanced', 'standard', 'standard']);
  await tab.request('/api/ai', {levels:Array(4).fill('standard')});
  state = await finish(tab, state);
  downloads = [];
  for (let hand = 0; hand < 2; hand++) state = await finish(tab, await tab.request('/api/next', {}));
  await tab.request('/api/ai', {levels:['standard', 'advanced', 'standard', 'standard']});
  assert.deepEqual(downloads, ['model.bin.gz'], 'only once an advanced opponent is chosen again');
});

test('a report from an older tab never carries another table', async () => {
  reset();
  const [one, state] = await begin();
  const two = await open();
  await finish(two, await two.request(`/api/state?table=${state.session_id}`));
  await two.request('/api/new', {});
  await two.request('/api/start', {});
  await one.request('/api/report', {text:'卡住', round:1, screen:'', error:''});
  assert.equal(reports[0].text, '卡住');
  assert.equal(reports[0].log, null);
});

test('a report without a table is sent without a hand', async () => {
  reset();
  const tab = await open();
  await tab.request('/api/report', {text:'打不開'});
  assert.equal(reports[0].text, '打不開');
  assert.equal(reports[0].log, null);
});

test('a report goes out when the engine or the build cannot be loaded', async () => {
  reset();
  const [, state] = await begin();
  for (const name of ['solo.wasm', 'build.json']) {
    files[name] = null;
    const tab = await open();
    await assert.rejects(tab.request('/api/home'));
    await tab.request('/api/report', {text:name});
    assert.deepEqual([reports.at(-1).text, reports.at(-1).log], [name, null]);
    delete files[name];
    assert.equal((await tab.request('/api/home')).table, state.session_id, 'the table is still there');
  }
});

test('a report carries the hand it was opened on, and that hand replays', async () => {
  reset();
  const [tab, state] = await begin();
  await finish(tab, state);
  await tab.request('/api/next', {});
  for (const round of [1, 2, 3]) {
    await tab.request('/api/report', {text:'卡住', round, screen:'844×390', error:''});
  }
  assert.deepEqual(reports.map(report => report.log?.setup.wall.length), [144, 144, undefined]);
  assert.notEqual(reports[0].log.hand_id, reports[1].log.hand_id);
  assert.ok(!JSON.stringify(reports).includes('玩家'), 'no player name');
  const checked = spawnSync('.venv/bin/python', ['-c', `
import json, sys
sys.path[:0] = ['.', 'solo/tools']
from open_report import full_record
from domain.gameplay.recording import replay_hand
print([replay_hand(full_record(report['log'])).done for report in json.load(sys.stdin)[:2]])
`], {input:JSON.stringify(reports), encoding:'utf8'});
  assert.equal(checked.stdout.trim(), '[True, False]', checked.stderr);
});

test('a hand in play is given up only when asked to, and stays out of the record', async () => {
  reset();
  const tab = await open();
  const first = await tab.request('/api/practice', {});
  await tab.request('/api/start', {});
  await assert.rejects(tab.request('/api/practice', {}), /尚有未打完/);
  const home = await tab.request('/api/home');
  assert.equal(home.table, first.session_id);
  assert.equal(home.can_start_practice, false);
  const stale = {abandon:{id:first.session_id, round:2}}, other = {abandon:{id:'another', round:1}};
  for (const asked of [stale, other]) await assert.rejects(tab.request('/api/practice', asked), /其他分頁更新/);
  assert.equal((await tab.request('/api/home')).table, first.session_id);
  const next = await tab.request('/api/practice', {abandon:{id:first.session_id, round:1}});
  assert.notEqual(next.session_id, first.session_id);
  assert.equal(next.round, 0);
  assert.equal((await tab.request('/api/record')).hands, 0);
});
