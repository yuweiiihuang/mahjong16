import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {appContext} from './app-context.mjs';
import {readFileSync} from 'node:fs';
import {sortHand} from '../../ui/web/hand-sort.mjs';
import {WIND_LABELS, doorWinds} from '../../ui/web/door-wind.mjs';
const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');

function settlementView(winSource = 'TSUMO', flowerWin = null) {
  const node = tag => {
    const element = {tag, children:[], attrs:{}, className:'', append(...children) {
      this.children.push(...children);
    }, setAttribute(key,value) { this.attrs[key] = value; }};
    element.classList = {add: name => { element.className += ` ${name}`; }};
    return element;
  };
  const elements = Object.fromEntries(['result-summary','result-players','score-breakdown','result-new']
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
    $:id=>elements[id],document:{createElement:node},sortHand,doorWinds,WIND_LABELS,winds:['東','南','西','北'],
    escapeHtml:value=>String(value).replaceAll('<','&lt;').replaceAll('>','&gt;'),
    labels:{CHI:'吃',ANGANG:'暗槓'},tile:id=>Object.assign(node('tile'),{id}),
    modal:(title,html)=>{resultTitle = title;content = html;}, newGame() {}});
  vm.runInContext(source.slice(source.indexOf('function showResult('),source.indexOf("$('close-modal').onclick")),ctx);
  ctx.showResult();
  return {elements,state,ctx,content,resultTitle};
}

function renderedGroups(card) {
  return card.children[1].children.flatMap(group =>
    group.className === 'result-hand-run' ? group.children : [group]);
}

test('settlement shows winner first and keeps melds, flowers, sorted hands and last tiles distinct', () => {
  const {elements,content,state,resultTitle} = settlementView();
  assert.equal(resultTitle,'贏家 自摸');
  const cards = elements['result-players'].children;
  assert.deepEqual(cards.map(c=>c.children[0].innerHTML.match(/<strong[^>]*>(.*?)<\/strong>/)[1]),
    ['贏家','放槍&lt;玩家&gt;','第四家','本人']);
  const totals = elements['result-summary'].children.map(total => total.innerHTML.replace(/<[^>]*>/g,' ').trim().split(/\s+/));
  assert.deepEqual(totals, [['贏家','胡牌','+140','累積','1100'], ['放槍&lt;玩家&gt;','-60','累積','900'],
    ['第四家','-40','累積','1000'], ['本人','你','-40','累積','1000']]);
  const groups = renderedGroups(cards[0]);
  assert.deepEqual(groups.map(g=>g.children.map(t=>t.id)),
    [[34,35],[3,4,5],[6,6,6,6],[14,14,14],[1,2,9,18,27],[9]]);
  assert.deepEqual(state.final_hands[2].melds.map(m=>m.tiles),
    [[6,6,6,6],[3,4,5],[14,14,14]]);
  assert.deepEqual(state.final_hands[2].flowers,[35,34]);
  assert.match(groups.at(-1).className,/result-winning/);
  assert.deepEqual(renderedGroups(cards[1]).at(-1).children.map(t=>t.id),[32]);
  assert.deepEqual(renderedGroups(cards[3])[0].children.map(t=>t.id),[0,9,18,27]);
  assert.match(cards[1].children[0].innerHTML,/class="dealer">莊/);
  assert.deepEqual(cards.map(card=>card.attrs['data-wind']), ['S','E','W','N'],
    'stripes keep each player\'s chart colour when winner-first ordering rotates the rows');
  assert.equal(cards.filter(c=>c.children[0].innerHTML.includes('class="dealer"')).length,1);
  assert.deepEqual(cards[0].children[0].children[0].children.map(amount=>
    amount.children.map(child=>child.textContent)), [['本局','+140'],['累積','1100']]);
  assert.deepEqual(cards[1].children[0].children[0].children.map(amount=>
    amount.children.map(child=>child.textContent)), [['本局','-60'],['累積','900']]);
  assert.doesNotMatch(content,/score-players|settlement-table/);
  assert.doesNotMatch(content,/莊家付款/);
});

test('settlement labels each player\'s door wind when the opener is known', () => {
  const {elements,state,ctx} = settlementView();
  state.opener = 1;
  elements['result-players'].children = [];
  ctx.showResult();
  const cards = elements['result-players'].children;
  const html = cards.map(c=>c.children[0].innerHTML);
  assert.deepEqual(html.map(text=>text.match(/class="result-wind" aria-label="(.*?)"/)[1]),
    ['座位南','座位東','座位西','座位北'], 'the large wind is the fixed seat');
  assert.deepEqual(html.map(text=>text.match(/class="result-wind".*?>(.*?)</)[1]), ['南','東','西','北']);
  assert.deepEqual(html.map(text=>text.match(/class="result-door">(.*?)</)[1]),
    ['門風北','門風東','門風南','門風西']);
});

test('settlement omits door winds for records without an opener', () => {
  const {elements} = settlementView();
  assert.ok(elements['result-players'].children.every(c=>!c.children[0].innerHTML.includes('門風')));
});

test('every settlement hand and meld uses the viewer order rather than its owner preference', () => {
  const {elements,ctx} = settlementView();
  ctx.sortOrder = [2,1,0,3];
  elements['result-players'].children = [];
  ctx.showResult();
  const cards = elements['result-players'].children;
  const concealed = cards.map(card=>renderedGroups(card)
    .find(group=>group.attrs['aria-label']==='手牌').children.map(tile=>tile.id));
  assert.deepEqual(concealed,[[18,9,1,2,27],[18,9,0,27],[18,9,0,27],[18,9,0,27]]);
  assert.deepEqual(renderedGroups(cards[0]).slice(0,4).map(g=>g.children.map(t=>t.id)),
    [[34,35],[14,14,14],[3,4,5],[6,6,6,6]]);
});

test('ron tile is separate and a flower already in its flower group is never duplicated', () => {
  const ron = settlementView('RON');
  assert.match(ron.elements['result-players'].children[1].children[0].innerHTML,/放槍/);
  assert.deepEqual(renderedGroups(ron.elements['result-players'].children[0]).at(-1).children.map(t=>t.id),[9]);
  const flower = settlementView('TSUMO','ba_xian');
  flower.state.final_hands[2].drawn = null;
  flower.state.win_tile = 34;
  flower.elements['result-players'].children = [];
  flower.ctx.showResult();
  const groups = renderedGroups(flower.elements['result-players'].children[0]);
  assert.equal(groups.filter(g=>g.className.includes('result-winning')).length,0);
  const flowers = groups.find(g=>g.attrs['aria-label'] === '花牌');
  assert.deepEqual(flowers.children.map(t=>t.id),[34,35]);
  assert.match(flowers.children[0].className,/result-winning-tile/);
});

test('player details explain dealer payments without adding dealer tai twice', () => {
  const {elements,state,ctx} = settlementView('RON');
  const render = () => {
    elements['result-players'].children = [];
    ctx.showResult();
    return elements['result-players'].children;
  };
  state.dealer_streak = 2;
  state.settlement.tai = 1;
  state.settlement.breakdown = [{label:'三元牌',points:1}];
  state.settlement.payments = [0,-220,220,0];
  let cards = render();
  assert.equal(cards[0].children[2].children[0].textContent,'胡牌 1 台');
  assert.equal(cards[0].children[2].open,true);
  const dealer = cards[1].children[2];
  assert.equal(dealer.tag,'details');
  assert.equal(dealer.attrs.open,undefined);
  assert.notEqual(dealer.open,true);
  assert.equal(dealer.children[0].textContent,'莊・連 2　加 5 台');
  assert.deepEqual(dealer.children.slice(1).map(row=>row.children.map(n=>n.textContent)),
    [['基本收付','120'],['莊家加台　5 × 20','100'],['付給 贏家','220']]);
  state.settlement.payments = [-120,-220,460,-120];
  cards = render();
  assert.equal(cards[1].children[2].children.at(-1).children[1].textContent,'220');
  Object.assign(state.settlement, {tai_cap:4, payments:[0,-180,180,0]});
  cards = render();
  assert.equal(cards[0].children[2].children[0].textContent,'胡牌 1 台');
  assert.deepEqual(cards[1].children[2].children.slice(1).map(row=>row.children.map(n=>n.textContent)),
    [['基本收付','120'],['莊家加台　3 × 20','60'],['付給 贏家','180']]);
  Object.assign(state.settlement, {tai:9, payments:[0,-180,180,0]});
  cards = render();
  assert.equal(cards[0].children[2].children[0].textContent,'胡牌 9 台，上限 4 台');
  assert.equal(cards[1].children[2].children[0].textContent,'莊・連 2　加 0 台');
  Object.assign(state.settlement, {tai:1, tai_cap:null});
  state.settlement.payments = [-120,0,120,0];
  cards = render();
  assert.equal(cards[1].children.length,2, 'zero-payment dealer has no redundant detail row');
  state.dealer = state.winner;
  state.settlement.tai = 6;
  state.settlement.breakdown = [{label:'三元牌',points:1},{label:'莊家',points:5}];
  cards = render();
  assert.equal(cards.filter(c=>c.children[2]?.tag==='details').length,1);
  assert.deepEqual(cards[0].children[2].children.slice(1).map(r=>r.children[1].textContent),['1 台','5 台']);
  state.winner = null;
  state.settlement.breakdown = [];
  cards = render();
  assert.equal(cards.filter(c=>c.children[2]?.tag==='details').length,0);
});

test('zero-tai winner has a plain label instead of an empty expandable detail', () => {
  const {elements,state,ctx} = settlementView('RON');
  state.settlement.tai = 0;
  state.settlement.breakdown = [];
  state.settlement.payments = [0,-120,120,0];
  elements['result-players'].children = [];
  ctx.showResult();
  const cards = elements['result-players'].children;
  const winner = cards[0].children[2];
  assert.equal(winner.tag,'div');
  assert.equal(winner.children.length,1);
  assert.equal(winner.children[0].tag,'span');
  assert.equal(winner.children[0].textContent,'胡牌 0 台');
  assert.equal(cards[1].children[2].tag,'details');
});


test('settlement keeps the concealed hand and final tile in one wrapping run', () => {
  const {elements} = settlementView();
  const run = elements['result-players'].children[0].children[1].children.at(-1);
  assert.equal(run.className,'result-hand-run');
  assert.deepEqual(run.children.map(group=>group.attrs['aria-label']), ['手牌','自摸']);
  assert.deepEqual(run.children.at(-1).children.map(tile=>tile.id), [9]);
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


test('viewer identity, dealer role and outcome labels coexist without replacing one another', () => {
  for (const [winner,payer,outcome] of [[2,0,'放槍'],[0,1,'胡牌'],[null,null,null]]) {
    const {elements,state,ctx}=settlementView('RON');
    state.dealer=0;state.winner=winner;state.settlement.payer=payer;
    elements['result-players'].children=[];
    ctx.showResult();
    const own=elements['result-players'].children.find(card=>
      card.children[0].innerHTML.includes('title="本人"')).children[0].innerHTML;
    assert.match(own,/<div class="result-name-line"><strong[^>]*>本人<\/strong><span class="result-self">你<\/span><\/div>/);
    assert.match(own,/<span class="result-status"><span class="dealer">莊家<\/span>/);
    assert.equal((own.match(/class="result-self"/g)||[]).length,1);
    assert.equal((own.match(/class="dealer"/g)||[]).length,1);
    if(outcome) assert.ok(own.includes(`>${outcome}</span>`));
    else assert.doesNotMatch(own,/class="result-badge"|class="result-payer"/);
    assert.equal(own.includes('class="result-badge"'),outcome==='胡牌');
    assert.equal(own.includes('class="result-payer"'),outcome==='放槍');
  }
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
  assert.match(elements['result-players'].children[0].children[0].innerHTML, /old C/);
  assert.equal(elements['result-players'].children[0].children[0].children[0]
    .children[1].children[1].textContent, '1300');
  assert.equal(elements['result-new'].textContent, '返回紀錄');
  elements['result-new'].onclick();
  assert.equal(returned, true);
  assert.equal(JSON.stringify(state), original);
});
