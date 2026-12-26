import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../../ui/web/app.js',import.meta.url),'utf8');

test('rotating refits the table even if the viewport size stays equal', () => {
  const events=new Map();
  let refits=0;
  const ctx=vm.createContext({tableView:{resize() {refits++;}},
    window:{addEventListener:(name,callback)=>events.set(name,callback)}});
  const start=source.indexOf('const resizeTable =');
  vm.runInContext(source.slice(start,source.indexOf('let playerName =',start)),ctx);
  events.get('orientationchange')();
  events.get('resize')();
  assert.equal(refits,2);
});

test('every short table tap becomes exactly one click, however quickly it repeats', () => {
  const handlers={},options={};
  let clicks=0,prevented=0,outside=0,released;
  const button={closest:()=>button,click:()=>clicks++};
  const other={closest:()=>other,click:()=>assert.fail('a control the finger never pressed')};
  const felt={closest:selector=>selector==='.table'?felt:null,click:()=>outside++};
  const ctx=vm.createContext({document:{elementFromPoint:()=>released,querySelector:()=>felt,
    addEventListener:(name,callback,given)=>{handlers[name]=callback;options[name]=given;}}});
  const start=source.indexOf('let tableTap');
  vm.runInContext(source.slice(start,source.indexOf("document.addEventListener('contextmenu'",start)),ctx);
  const tap=({at,held=80,move=0,fingers=1,inside=['.table'],on=button,end=on})=>{
    const target={closest:selector=>selector==='button,a,summary'?on.closest(selector)
      :inside.includes(selector)?{}:null};
    released=end;
    const point={clientX:100,clientY:300};
    handlers.touchstart({timeStamp:at,touches:Array(fingers).fill(point),target});
    handlers.touchend({timeStamp:at+held,cancelable:true,target,touches:[],
      changedTouches:[{...point,clientX:100+move}],preventDefault:()=>prevented++});
  };
  assert.equal(options.touchend.passive,false);
  tap({at:1000});tap({at:1190});tap({at:1400});
  assert.deepEqual([prevented,clicks],[3,3]);
  for (const native of [{held:900},{move:40},{fingers:2},{inside:[]},
    {inside:['.table','input,select']}]) tap({at:5000,...native});
  assert.deepEqual([prevented,clicks],[3,3],'holds, swipes, pinches, dialogs and sliders stay native');
  tap({at:9000,end:other});tap({at:9500,on:felt,end:other});
  assert.deepEqual([clicks,outside],[3,0],'a control that appears under the finger is not pressed');
  tap({at:10000,on:felt});
  assert.deepEqual([clicks,outside],[3,1],'a tap on the felt still counts as a click outside the menu');
});

test('long-press context menus are suppressed on tile surfaces but not text inputs', () => {
  let handler, prevented=0;
  const context=vm.createContext({document:{addEventListener:(name,callback)=>{
    assert.equal(name,'contextmenu'); handler=callback;
  }}});
  const start=source.indexOf("document.addEventListener('contextmenu'");
  vm.runInContext(source.slice(start,source.indexOf('document.body.classList.toggle',start)),context);
  handler({target:{closest:()=>({})},preventDefault:()=>prevented++});
  handler({target:{closest:()=>null},preventDefault:()=>prevented++});
  assert.equal(prevented,1);
});
