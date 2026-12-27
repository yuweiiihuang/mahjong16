// Answers the page's /api requests from the engine in this browser, in place of the server.
//
// The hand in play is kept in this browser's localStorage after every move, as what it began with
// and the choices made since. Tabs share it, so each request first catches up with other tabs.

import {DEFAULTS, numbers, recorded, summary, valid} from './table-rules.mjs';

const KEY = 'mahjong16-solo-table';
const FORMAT = 2;  // Raise when the saved table changes shape.
const RECORD_KEY = 'mahjong16-solo-record';
const RECORD_FORMAT = 1;  // Raise when the record changes shape, and carry the old one over.
const RULES_KEY = 'mahjong16-solo-rules';  // What the next table opens with.
const STALE = '牌局已在其他分頁更新，請重新選牌。';
const OUTDATED = '遊戲已更新，無法接續先前的牌局。';
const UNREADABLE = '無法讀取先前的牌局。';
const UNSAVED = '瀏覽器已停用儲存，進度不會保留。';
const KINDS = ['DISCARD', 'TING', 'HU', 'PASS', 'CHI', 'PONG', 'GANG', 'ANGANG', 'KAKAN'];

const refuse = message => { throw Object.assign(new Error(message), {status:400}); };

/** A whole number below `n`, every one equally likely. */
function below(n) {
  const limit = 2 ** 32 - 2 ** 32 % n, value = new Uint32Array(1);
  do crypto.getRandomValues(value); while (value[0] >= limit);
  return value[0] % n;
}
function shuffled(items) {
  for (let i = items.length - 1; i > 0; i--) {
    const j = below(i + 1);
    [items[i], items[j]] = [items[j], items[i]];
  }
  return items;
}
// Also for pages opened over plain http, where crypto.randomUUID is missing.
function newId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = bytes[6] & 15 | 64; bytes[8] = bytes[8] & 63 | 128;
  return [...bytes].map((b, i) => (i > 3 && i < 11 && i % 2 === 0 ? '-' : '')
    + b.toString(16).padStart(2, '0')).join('');
}
const fullWall = flowers => Array.from({length:flowers ? 144 : 136}, (_, i) => i < 136 ? i >> 2 : i - 102);

/** The number the engine lists for an action; it refuses numbers that are not legal now. */
export function code(action) {
  const [a, b] = action.type === 'CHI' ? action.use
    : [action.tile ?? 0, Number(action.from === 'drawn')];
  return KINDS.indexOf(action.type) | a << 4 | b << 10;
}

let worker, calls = 0;
const waiting = new Map();
/** Run one engine call in the worker; see worker.mjs. */
function engine(call, values = []) {
  if (!worker) {
    worker = new Worker(new URL('./worker.mjs', import.meta.url), {type:'module'});
    worker.onmessage = ({data}) => {
      const {resolve, reject} = waiting.get(data.id);
      waiting.delete(data.id);
      if (data.error) reject(new Error(data.error)); else resolve(data.result);
    };
    worker.onerror = () => {
      for (const {reject} of waiting.values()) reject(new Error('載入失敗，請重新整理。'));
      waiting.clear();
      worker = null;
    };
  }
  return new Promise((resolve, reject) => {
    waiting.set(++calls, {resolve, reject});
    worker.postMessage({id:calls, call, values});
  });
}

// `held` is the text of the last saved table; without storage it is the only copy. The engine has
// that table too while `synced`.
let build, held = null, table = null, blocked = false, synced = true;

function read() {
  if (blocked) return held;
  try { return localStorage.getItem(KEY); } catch { blocked = true; return held; }
}
/** Run `work` while no other tab does. Pages over plain http have no locks and go straight on. */
const alone = work => globalThis.navigator?.locks ? navigator.locks.request(KEY, work) : work();

/** Save the table, unless another tab saved one while this request was running. */
function keep() {
  if (read() !== held) { synced = false; refuse(STALE); }
  const text = JSON.stringify(table);
  try { if (!blocked) localStorage.setItem(KEY, text); } catch { blocked = true; }
  held = text;
}
const bits = seats => seats.reduce((all, on, pid) => all | on << pid, 0);
const advanced = levels => bits(levels.map(level => level === 'advanced'));

const whole = list => Array.isArray(list) && list.every(Number.isInteger);
const wellFormed = saved => typeof saved.id === 'string' && typeof saved.name === 'string'
  && Array.isArray(saved.levels) && saved.levels.length === 4 && valid(saved.rules)
  && (saved.hand === null || whole(saved.hand?.start) && Array.isArray(saved.hand.steps)
    && Array.isArray(saved.hand.degraded)
    && saved.hand.steps.every(step => whole(step) && step.length === 2));

/** Give the engine a saved table. False when it was not played like that. */
async function resume(saved) {
  if (!await engine('table_rules', numbers(saved.rules))) return false;
  await engine('table_auto_discard', [Number(saved.auto)]);
  if (saved.hand) {
    const {start, steps, degraded} = saved.hand;
    if (!await engine('table_restore', [...start, ...steps.flat()])) return false;
    await engine('table_degraded', [bits(degraded)]);
    const now = await engine('table_save');
    if (now.steps.length !== steps.length || now.moves !== saved.moves || now.done !== saved.done
        || start[0] !== saved.round) return false;
  } else if (saved.round || saved.done) return false;
  await engine('table_levels', [advanced(saved.levels)]);
  return true;
}

/** Bring the engine to the saved table. Returns a notice when that table can no longer go on. */
async function catchUp() {
  build ??= await (await fetch('build.json')).json();
  const text = read();
  if (synced && text === held) return '';
  await engine('table_new');
  let saved = null, notice = '';
  try { saved = JSON.parse(text); } catch { notice = UNREADABLE; }
  // Tables of format 1 had no choice of rules.
  if (saved?.format === 1) saved = {...saved, format:FORMAT, rules:DEFAULTS};
  if (saved) {
    if (saved.format !== FORMAT || saved.rules_version !== build.record.rules_version) notice = OUTDATED;
    else if (!wellFormed(saved) || !await resume(saved)) notice = UNREADABLE;
  }
  if (notice) await engine('table_new');
  table = notice ? null : saved;
  held = text;
  synced = true;
  return notice;
}

// A choice made for an earlier one of these is stale.
const decision = () => `${table.id}.${table.round}.${table.moves}`;

/** What this browser remembers about the player. `jangs` counts finished 將, `best` one hand. */
function readRecord() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(RECORD_KEY)); } catch {}
  const empty = {format:RECORD_FORMAT, jangs:0, hands:0, wins:0, points:0, best:0};
  return saved?.format === RECORD_FORMAT && Object.keys(empty).every(key => Number.isInteger(saved[key]))
    ? saved : empty;
}
function writeRecord(record) {
  try { localStorage.setItem(RECORD_KEY, JSON.stringify(record)); } catch {}
}
function count(state) {
  const record = readRecord(), won = state.settlement.payments[0];
  // Where the hand began; see Start::write in src/session.rs.
  const [, dealer,, passed, roundWind] = table.hand.start;
  const lastDeal = roundWind === 3 && passed === 3;
  record.hands++;
  record.wins += Number(state.winner === 0);
  record.points += won;
  record.best = Math.max(record.best, won);
  record.jangs += Number(lastDeal && state.winner !== null && state.winner !== dealer);
  writeRecord(record);
}

/** Save the engine's hand, then describe the table the way the server does. */
async function answer(played) {
  const hand = await engine('table_save');
  table.hand = hand.start && {start:hand.start, steps:hand.steps, degraded:hand.degraded};
  const state = {...played ?? await engine('table_view')};
  table.levels = state.ai_levels;
  table.round = state.round;
  table.done = state.done;
  table.moves = hand.moves;
  const ended = state.done && !table.counted;
  table.counted = state.done;
  await alone(() => {
    keep();
    if (ended && !blocked) count(state);  // A hand that was not saved can be played to its end again.
  });
  return {...state, session_id:table.id, player_name:table.name,
    rules:table.rules, rules_label:summary(table.rules), decision_token:decision()};
}

function rememberedRules() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(RULES_KEY)); } catch {}
  return valid(saved) ? saved : table?.rules ?? DEFAULTS;
}

async function newTable() {
  const rules = rememberedRules();
  await engine('table_new');
  await engine('table_rules', numbers(rules));
  table = {format:FORMAT, rules_version:build.record.rules_version, id:newId(), rules,
    name:table?.name ?? '玩家', auto:table?.auto ?? true, levels:Array(4).fill('standard'),
    hand:null, hand_id:null, previous:null, round:0, moves:0, done:false, counted:false};
  await engine('table_auto_discard', [Number(table.auto)]);
  return answer();
}

const deal = () => engine('table_next', [...shuffled([0, 1, 2, 3]),
  1 + below(6), 1 + below(6), 1 + below(6), ...shuffled(fullWall(table.rules.include_flowers))]);

/** The report's hand in the form the record tools read; see solo/tools/open_report.py. */
async function handOf(id, round) {
  // Another tab may have opened a new table since the form was opened.
  if (!table || id !== table.id) return null;
  const record = recorded(build.record, table.rules);
  if (table.round === round && table.hand) {
    return {...record, hand_id:table.hand_id, ...await engine('table_record')};
  }
  return table.previous?.round === round ? {...record, ...table.previous.hand} : null;
}

const routes = {
  '/api/home': (_, {notice}) => ({
    room_code:null, table:table?.id, notice:notice || (blocked ? UNSAVED : ''),
    practice:table?.round ? {id:table.id, hand_id:null, round:table.round} : null,
    can_start_practice:!table?.round || table.done,
  }),
  '/api/practice': ({abandon}) => {
    if (table?.round && !table.done) {
      if (!abandon) refuse('尚有未打完的單人牌局，請先繼續對局。');
      // The player agreed to give up one hand, which another tab may have replaced since.
      if (abandon.id !== table.id || abandon.round !== table.round) refuse('牌局已在其他分頁更新，請再試一次。');
    }
    return table && !table.round ? answer() : newTable();
  },
  '/api/state': (_, {notice}) => table ? answer() : refuse(notice || '找不到這桌牌局。'),
  '/api/new': () => table.round && !table.done
    ? refuse('本局尚未結束，請先打完再開新對局。') : newTable(),
  '/api/rules': async ({rules}) => {
    if (table.round) refuse('本場已開局，下一場才能修改場規。');
    if (!valid(rules) || !await engine('table_rules', numbers(rules))) refuse('場規設定有誤。');
    table.rules = rules;
    const state = await answer();
    await alone(() => { try { localStorage.setItem(RULES_KEY, JSON.stringify(rules)); } catch {} });
    return state;
  },
  '/api/start': async ({rules}) => {
    if (table.round) refuse('本桌已開局。');
    if (Object.keys(DEFAULTS).some(key => rules?.[key] !== table.rules[key])) refuse('場規已在其他分頁更新，請確認後再開始。');
    const played = await deal();
    table.hand_id = newId();
    table.counted = false;
    return answer(played);
  },
  '/api/next': async () => {
    if (!table.done) refuse('本局尚未結束。');
    // A report may still be about the hand that just ended.
    const ended = {round:table.round,
      hand:{hand_id:table.hand_id, ...await engine('table_record')}};
    const played = await deal();
    table.previous = ended;
    table.hand_id = newId();
    table.counted = false;
    return answer(played);
  },
  '/api/action': async (action, {token}) => {
    if (token && token !== decision()) refuse(STALE);
    return answer(await engine('table_act', [code(action)]) || refuse('這個操作已失效，請重新選牌。'));
  },
  '/api/ai': async ({levels}) => {
    await engine('table_levels', [advanced(levels)]);
    return answer();
  },
  '/api/preferences': async ({auto_ting_discard:auto}) => {
    table.auto = auto;
    return answer(await engine('table_auto_discard', [Number(auto)]));
  },
  '/api/player/name': ({name}) => {
    name = name.trim();
    if (!name) refuse('請輸入顯示名稱。');
    table.name = name.slice(0, 200);
    return answer();
  },
  '/api/record': () => readRecord(),
  '/api/record/clear': () => {
    try { localStorage.removeItem(RECORD_KEY); } catch {}
    return readRecord();
  },
  // The only request that leaves this device, and only when the player sends a report.
  '/api/report': async ({text, round, screen, error}, {asked, broken}) => {
    const log = broken ? null : await handOf(asked, round).catch(() => { restart(); return null; });
    const body = JSON.stringify({text, screen, error, version:build?.version, log});
    // Sent outside the queue, so that a slow network never holds up play.
    return {later:async () => {
      const response = await fetch('/api/report', {method:'POST', headers:{'Content-Type':'application/json'},
        credentials:'omit', signal:AbortSignal.timeout(20000), body}).catch(() => null);
      return response?.ok ? {ok:true, status:200, json:async () => ({})}
        : {ok:false, status:502, json:async () => ({error:'傳送失敗，請稍後再試。'})};
    }};
  },
};

/** The engine may be broken or halfway through a move; the next request starts it again. */
function restart() {
  worker?.terminate();
  worker = null;
  synced = false;
}

let queue = Promise.resolve();
/** Stands in for fetch in the page's request(). Requests run one at a time, in order. */
export function send(path, {headers = {}, body} = {}) {
  const run = async () => {
    try {
      const url = new URL(path, location.href);
      let notice = '', broken = false;
      try { notice = await catchUp(); } catch (error) {
        // A report still goes out, without the hand, when the engine is what failed.
        if (url.pathname !== '/api/report') throw error;
        restart();
        broken = true;
      }
      const route = routes[url.pathname] ?? refuse('不支援這項功能。');
      const asked = headers['X-Mahjong16-Session'] || url.searchParams.get('table');
      if (asked && asked !== table?.id && url.pathname !== '/api/report') refuse(notice || '找不到這桌牌局。');
      const data = await route(body && JSON.parse(body),
        {notice, broken, asked, token:headers['X-Mahjong16-Decision']});
      return data.later ? data : {ok:true, status:200, json:async () => data};
    } catch (error) {
      if (!error.status) restart();
      return {ok:false, status:error.status ?? 500, json:async () => ({error:error.message})};
    }
  };
  queue = queue.then(run);
  return queue.then(result => result.later ? result.later() : result);
}
