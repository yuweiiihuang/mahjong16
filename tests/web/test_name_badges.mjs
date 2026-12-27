import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
import {appContext} from './app-context.mjs';

const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');

function badges({hints = true, passed = false, ready = false} = {}) {
  const node = () => ({querySelector: () => ({textContent:'', append() {}, replaceWith() {}}), setAttribute() {}, append() {}, classList:{add() {}}, style:{}, dataset:{}});
  let nodes;
  const context = appContext({hints, names:['甲','乙','丙','丁'], playbackFrame:null,
    state:{win_blocked:passed, dealer:2, dealer_streak:1, totals:[0,0,0,0], ai_levels:[],
      players:Array.from({length:4}, () => ({ting:ready})),
      room:{members:Array(4).fill({human:true})}},
    document:{createElement: () => { nodes.push(node()); return nodes.at(-1); }}, escapeHtml:String, showRename() {}});
  vm.runInContext(source.slice(source.indexOf('function person('), source.indexOf('function renderHand(')), context);
  return [0,1,2,3].map(pid => {
    nodes = [];
    context.person(pid);
    return [...nodes[0].innerHTML.matchAll(/aria-label="([^"]*)">([^<]*)</g)].map(([, label, text]) => `${text}：${label}`);
  });
}

test('the passed-win badge replaces the ready badge on its owner\'s plate only', () => {
  const [own, next, dealer] = badges({passed:true, ready:true});
  assert.deepEqual(own, ['過水：已宣告聽牌，過水中，暫時不能胡']);
  assert.deepEqual(next, ['聽：已宣告聽牌']);
  assert.deepEqual(dealer, ['莊：莊家，連莊 1', '聽：已宣告聽牌']);
  assert.deepEqual(badges({passed:true})[0], ['過水：過水中，暫時不能胡']);
});

test('without table hints a passed win stays hidden and a declared ready hand still shows', () => {
  assert.deepEqual(badges({passed:true, ready:true, hints:false})[0], ['聽：已宣告聽牌']);
  assert.deepEqual(badges({passed:true, hints:false})[0], []);
});
