import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {readFileSync} from 'node:fs';
const source = readFileSync(new URL('../../ui/web/app.js', import.meta.url), 'utf8');
const slice = (from, to) => source.slice(source.indexOf(from), source.indexOf(to));

test('home follows a deal, or the end of a hand, that finishes after the player left', async () => {
  const shown = [];
  const ctx = vm.createContext({away:true, openTableId:'t', state:{round:0, done:false}, aiWaitSince:null,
    playbackFrame:null, selected:null, render() {}, showResult() {},
    showHome:(message, entry) => shown.push(JSON.parse(JSON.stringify(entry)))});
  vm.runInContext(slice('async function present(', 'async function perform(')
    + slice('function homeEntry()', 'function leaveTable()'), ctx);
  await ctx.present({round:1, done:false});
  await ctx.present({round:1, done:true});
  assert.deepEqual(shown, [
    {practice:{id:'t', hand_id:null, round:1}, can_start_practice:false},
    {practice:{id:'t', hand_id:null, round:1}, can_start_practice:true}]);
  ctx.away = false;
  await ctx.present({round:2, done:false});
  assert.equal(shown.length, 2, 'the table itself is showing');
});
