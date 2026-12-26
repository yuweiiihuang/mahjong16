import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const source=readFileSync(new URL('../../ui/web/app.js',import.meta.url),'utf8');
test('ting options and their waits have a stable numeric tile order without mutating state',()=>{
  const context=vm.createContext({});
  vm.runInContext(source.slice(source.indexOf('function groupTingOptions('),
    source.indexOf('function renderTing(')),context);
  const options=[{tile:28,waits:[{tile:11,unseen:2},{tile:2,unseen:1}]},
    {tile:0,waits:[{tile:20,unseen:3}]},
    {tile:28,waits:[{tile:2,unseen:1},{tile:11,unseen:2}]}];
  const original=JSON.stringify(options);
  const result=JSON.parse(JSON.stringify(context.groupTingOptions(options)));
  assert.deepEqual(result.map(option=>option.tiles),[[0],[28]]);
  assert.deepEqual(result[1].waits.map(wait=>wait.tile),[2,11]);
  assert.equal(JSON.stringify(options),original);
});

test('discards that leave the same waits are listed as one group',()=>{
  const context=vm.createContext({});
  vm.runInContext(source.slice(source.indexOf('function groupTingOptions('),
    source.indexOf('function renderTing(')),context);
  const waits=[{tile:11,unseen:3},{tile:14,unseen:2}];
  const group=options=>JSON.parse(JSON.stringify(context.groupTingOptions(options)));
  assert.deepEqual(group([{tile:7,waits:[...waits].reverse()},{tile:3,waits},{tile:5,waits:[waits[0]]}]),
    [{tiles:[3,7],waits},{tiles:[5],waits:[waits[0]]}]);
  assert.equal(group([{tile:3,waits},{tile:7,waits:[waits[0],{tile:14,unseen:1}]}]).length,2,
    'different remaining counts stay apart');
  assert.deepEqual(group([{waits}]),[{tiles:[],waits}],'a hand already waiting has nothing to discard');
});

test('waits without a discard sit in the middle of the phone hint',()=>{
  const css=readFileSync(new URL('../../ui/web/style.css',import.meta.url),'utf8');
  const rule=css.match(/\.ting-row>\.wait-tiles:only-child\{([^}]*)\}/)?.[1]??'';
  assert.match(rule,/grid-column:1\/-1/);
  assert.match(rule,/justify-content:center/);
  const [,right,,left=right]=rule.match(/padding:([^;]*)/)[1].split(' ');
  assert.equal(left,right,'equal padding on both sides');
});
