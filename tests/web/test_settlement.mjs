import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {appContext} from './app-context.mjs';
import {readFileSync} from 'node:fs';
import {sortHand} from '../../ui/web/hand-sort.mjs';
import {WIND_LABELS, doorWinds, roundName} from '../../ui/web/door-wind.mjs';
const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');

function settlementView(winSource = 'TSUMO', flowerWin = null) {
  const node = tag => {
    const element = {tag, children:[], attrs:{}, className:'', append(...children) {
      this.children.push(...children);
    }, replaceChildren(...children) {this.children=children;}, style:{setProperty(){}}, setAttribute(key,value) { this.attrs[key] = value; }};
    element.classList = {add: name => { element.className += ` ${name}`; }};
    return element;
  };
  const elements = Object.fromEntries(['result-players','result-tiles','result-scoring','result-new']
    .map(id => [id,node('div')]));
  const hands = Array.from({length:4}, () => ({hand:[0,9,18,27],drawn:null,
    melds:[],flowers:[],sort_order:[0,1,2,3]}));
  Object.assign(hands[2], {hand:[2,9,1,18,27], drawn:winSource === 'TSUMO' ? 9 : null,
    flowers:[35,34],sort_order:[1,0,2,3],
    melds:[{type:'ANGANG',tiles:[6,6,6,6]}, {type:'CHI',tiles:[3,4,5]},
      {type:'PON',tiles:[14,14,14]}]});
  hands[0].sort_order = [2,1,0,3];
  hands[1].drawn = 32;
  const state = {winner:2,round:3,win_source:winSource,win_tile:9,dealer:1,
    seating_order:[0,2,1,3],seat_winds:['N','E','S','W'],totals:[1000,900,1100,1000],final_hands:hands,
    settlement:{flower_win_type:flowerWin,payer:winSource === 'RON' ? 1 : null,
      tai:2,base_points:100,tai_points:20,payments:[-40,-60,140,-40],breakdown:[]}};
  let content, resultTitle;
  const ctx = appContext({state,names:['本人','放槍<玩家>','贏家','第四家'],sortOrder:[0,1,2,3],
    $:id=>elements[id],document:{createElement:node},sortHand,doorWinds,WIND_LABELS,roundName,winds:['東','南','西','北'],
    escapeHtml:value=>String(value).replaceAll('<','&lt;').replaceAll('>','&gt;'),
    labels:{CHI:'吃',ANGANG:'暗槓'},tile:id=>Object.assign(node('tile'),{id}),
    modal:(title,html)=>{elements['result-players'].replaceChildren();resultTitle = title;content = html;}, newGame() {}});
  vm.runInContext(source.slice(source.indexOf('function showResult('),source.indexOf("$('close-modal').onclick")),ctx);
  ctx.showResult();
  return {elements,state,ctx,content,resultTitle};
}

function groups(elements) {
  return elements['result-tiles'].children.map(group=>group.children.map(face=>face.id));
}

test('seats stay fixed while the selected hand, awards and viewer identity change independently', () => {
  const {elements,state,ctx,resultTitle} = settlementView();
  assert.equal(resultTitle,'贏家 自摸');
  state.opener = 1;
  state.settlement.breakdown = [{label:'三元牌',points:2}];
  ctx.showResult();
  const rows = elements['result-players'].children;
  assert.deepEqual(rows.map(row=>row.attrs['data-wind']), ['E','S','W','N']);
  assert.deepEqual(rows.map(row=>row.attrs['aria-pressed']), ['false','true','false','false']);
  assert.match(rows[0].innerHTML,/放槍&lt;玩家&gt;.*莊.*開/);
  assert.match(rows[1].innerHTML,/自摸.*\+140.*1100/s);
  assert.match(rows[3].className,/result-self/);
  assert.doesNotMatch(rows[3].innerHTML,/>你</);
  assert.deepEqual(groups(elements),[[34,35],[3,4,5],[6,6,6,6],[14,14,14],[1,2,9,18,27],[9]]);
  const tiles = elements['result-tiles'].children;
  assert.match(tiles[2].className,/concealed-kong/);
  assert.equal(tiles.at(-1).attrs['aria-label'],'自摸');
  assert.deepEqual(state.final_hands[2].flowers,[35,34]);
  assert.deepEqual(state.final_hands[2].melds[0].tiles,[6,6,6,6]);
  const score = elements['result-scoring'];
  assert.match(score.innerHTML,/三元牌/);
  rows[0].onclick();
  assert.equal(rows[0].attrs['aria-pressed'],'true');
  assert.equal(rows[1].attrs['aria-pressed'],'false');
  assert.deepEqual(groups(elements),[[0,9,18,27],[32]]);
  assert.match(score.innerHTML,/查看手牌中/);
  assert.doesNotMatch(score.innerHTML,/三元牌|合計|放槍/);
  rows[1].onclick();
  assert.match(score.innerHTML,/三元牌/);
  assert.deepEqual(groups(elements).at(-1),[9]);
});

test('viewer sorting, exposed kong and missing opener in older records', () => {
  const {elements,ctx,state}=settlementView('RON');
  ctx.sortOrder=[2,1,0,3];
  state.final_hands[2].melds[0].type='GANG';
  ctx.showResult();
  assert.deepEqual(groups(elements),[[34,35],[14,14,14],[3,4,5],[6,6,6,6],[18,9,1,2,27],[9]]);
  assert.doesNotMatch(elements['result-tiles'].children[3].className,/concealed-kong/);
  const rows=elements['result-players'].children;
  assert.ok(rows.every(row=>!row.innerHTML.includes('>開<')));
  for(const row of rows.filter(row=>row!==rows[1])){
    row.onclick();
    assert.deepEqual(groups(elements)[0],[18,9,0,27]);
  }
});

test('flower wins display the decisive flower once and mark the payer for seven robbing one', () => {
  for(const kind of ['ba_xian','qi_qiang_yi']){
    const robbed = kind === 'qi_qiang_yi';
    const {elements,state,ctx}=settlementView(robbed ? 'RON' : 'TSUMO',kind);
    state.final_hands[2].flowers = [35,36,37,38,39,40,41];
    state.final_hands[robbed ? 1 : 2].flowers.push(34);
    state.final_hands[2].drawn=null;
    state.win_tile=34;

    ctx.showResult();
    assert.equal(groups(elements).flat().filter(id=>id===34).length,1);
    const payer = elements['result-players'].children[0];
    assert.equal(payer.innerHTML.includes('>放槍<'),robbed);
    if (robbed) {
      assert.deepEqual(groups(elements).at(-1),[34]);
      payer.onclick();
      assert.deepEqual(groups(elements)[0],[34]);
    }
  }
});

test('the dealer share alone can exceed the cap on a non-dealer self draw',()=>{
  const {elements,state,ctx}=settlementView();
  state.dealer_streak=1;
  Object.assign(state.settlement,{tai:3,tai_cap:4,payments:[-160,-180,500,-160]});
  ctx.showResult();
  assert.match(elements['result-scoring'].innerHTML,/3 台.*上限 4 台/);
  state.dealer=state.winner;
  state.settlement.payments=[-160,-160,480,-160];
  ctx.showResult();
  assert.doesNotMatch(elements['result-scoring'].innerHTML,/上限/);
});

test('dealer streak, capped awards, zero tai and draws keep separate meanings',()=>{
  const {elements,state,ctx}=settlementView('RON');
  const score=elements['result-scoring'];
  state.dealer_streak=2;
  Object.assign(state.settlement,{tai:9,tai_cap:4,payments:[0,-180,180,0]});
  ctx.showResult();
  assert.match(elements['result-players'].children[0].innerHTML,/莊×5.*放槍.*-180/s);
  assert.match(score.innerHTML,/9 台.*上限 4 台/);
  state.dealer_streak=0;
  state.settlement.tai=0;
  ctx.showResult();
  assert.match(score.innerHTML,/合計.*0 台/);
  assert.doesNotMatch(score.innerHTML,/只收底|上限/);
  state.winner=null;
  state.settlement.payer=null;
  ctx.showResult();
  assert.equal(elements['result-players'].children[3].attrs['aria-pressed'],'true');
  assert.doesNotMatch(score.innerHTML,/合計|台型/);
  assert.ok(elements['result-players'].children.every(row=>!row.innerHTML.includes('>放槍<')));
});

test('only a host can start another hand',()=>{
  const {elements,state,ctx}=settlementView();
  state.room={host:false};
  ctx.showResult();
  assert.equal(elements['result-new'].disabled,true);
  assert.equal(elements['result-new'].textContent,'等待房主');
  elements['result-players'].children[0].onclick();
  ctx.updateNextHand({host:true});
  assert.equal(elements['result-new'].disabled,false);
  assert.match(elements['result-new'].innerHTML,/下一局/);
  assert.deepEqual(groups(elements),[[0,9,18,27],[32]]);
  assert.match(elements['result-scoring'].innerHTML,/查看手牌中/);
});

test('older snapshots only expose public groups and the recorded winning hand',()=>{
  const {state,ctx,elements}=settlementView('RON');
  delete state.final_hands;
  state.winning_hand=[18,0,9];
  state.players=Array.from({length:4},()=>({flowers:[],melds:[]}));
  state.players[1].melds=[{type:'ANGANG',tiles:[null,null,null,null]}];
  state.players[1].flowers=[37];
  ctx.showResult();
  assert.deepEqual(groups(elements),[[0,9,18]]);
  elements['result-players'].children[0].onclick();
  assert.deepEqual(groups(elements),[[37]]);
});

test('result dialog focuses its named heading while other dialogs keep native initial focus', () => {
  let focused=0, opened=0;
  const nodes={'room-panel':{},toast:{classList:{remove() {}}},modal:{open:false,
    showModal() {this.open=true;opened++;}},'modal-content':{},
    'modal-title':{focus(options) {assert.equal(options.preventScroll,true);focused++;}}};
  const ctx=appContext({settingsSelectCleanup:null,settingsClosePrompt:null,$:id=>nodes[id],escapeHtml:value=>value});
  vm.runInContext(source.slice(source.indexOf('function modal('),source.indexOf('function showResult(')),ctx);
  ctx.modal('贏家 胡牌','<div>結算內容</div>','result-dialog');
  assert.match(nodes['modal-content'].innerHTML,/<h2 id="modal-title" tabindex="-1">贏家 胡牌<\/h2>/);
  assert.equal(focused,1);
  assert.equal(opened,1);
  ctx.modal('牌桌設定','<div>設定內容</div>','settings-dialog');
  assert.equal(focused,1);
  assert.doesNotMatch(nodes['modal-content'].innerHTML,/tabindex/);
  const html=readFileSync(new URL('../../ui/web/index.html',import.meta.url),'utf8');
  assert.match(html,/<dialog[^>]+aria-labelledby="modal-title"/);
});


test('replacing settings with a confirmation preserves the table action and its guard', () => {
  let inDialog=true;
  const parked=[];
  const action={disabled:true,onclick() {},closest() {return inDialog?{}:null;}};
  const nodes={'new-game':action,'table-actions':{append(node) {parked.push(node);inDialog=false;}},
    toast:{classList:{remove() {}}},modal:{open:true},'modal-content':{}};
  Object.defineProperty(nodes['modal-content'],'innerHTML',{set() {
    assert.equal(inDialog,false,'table action must move before settings content is replaced');
  }});
  const ctx=appContext({settingsSelectCleanup:null,settingsClosePrompt:null,$:id=>nodes[id],escapeHtml:value=>value});
  vm.runInContext(source.slice(source.indexOf('function modal('),source.indexOf('function showResult(')),ctx);
  ctx.modal('建立新對局？','確認內容');
  assert.equal(parked[0],action);
  assert.equal(action.disabled,true);
  assert.equal(typeof action.onclick,'function');
  ctx.modal('牌局紀錄','紀錄內容');
  assert.equal(parked.length,1,'already parked actions need no further move');
});


test('historical settlement uses its own final hands and returns without starting a new hand', () => {
  const {elements,state,ctx} = settlementView('RON');
  const original = JSON.stringify(state);
  const past = structuredClone(state);
  past.totals = [900,800,1300,1000];
  let returned = false;
  elements['result-players'].children = [];
  ctx.showResult(past, ['old A','old B','old C','old D'], () => {returned = true;});
  assert.match(elements['result-players'].children[1].innerHTML,/old C.*1300/s);
  assert.equal(elements['result-new'].textContent, '返回紀錄');
  elements['result-new'].onclick();
  assert.equal(returned, true);
  assert.equal(JSON.stringify(state), original);
});
