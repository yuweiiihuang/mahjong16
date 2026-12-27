// Runs the engine and its opponents off the page's thread, one call at a time.

const THINKING = ['table_next', 'table_act', 'table_auto_discard'];
// Whether an advanced opponent sits in the hand in play, and in the next one.
let playing = false, next = false;
let engine, model = null, failed = false;

const start = (async () => {
  const response = await fetch(new URL('./solo.wasm', import.meta.url));
  if (!response.ok) throw new Error('載入失敗，請重新整理。');
  engine = (await WebAssembly.instantiate(await response.arrayBuffer(), {})).instance.exports;
})();
start.catch(() => {});  // Each call reports it.

function give(bytes) {
  const at = engine.input(bytes.length);  // May grow the memory, so look at the buffer afterwards.
  new Uint8Array(engine.memory.buffer).set(bytes, at);
}

/** Load the advanced opponent. Without it those seats play the standard level and say so. */
function loadModel() {
  return model ??= (async () => {
    const response = await fetch(new URL('./model.bin.gz', import.meta.url),
      {signal:AbortSignal.timeout(30000)});
    if (!response.ok) throw new Error(response.status);
    const plain = response.body.pipeThrough(new DecompressionStream('gzip'));
    const bytes = new Uint8Array(await new Response(plain).arrayBuffer());
    give(bytes);
    if (!engine.load_model()) throw new Error('model refused');
  })().catch(error => { console.error(error); model = null; failed = true; });
}

function text() {
  const at = engine.text(), length = engine.text_length();
  return JSON.parse(new TextDecoder().decode(new Uint8Array(engine.memory.buffer, at, length)));
}

/** Calls that write return what they wrote, or false when refused; the others return nothing. */
async function run(call, values) {
  await start;
  if (call === 'table_new') playing = next = false;
  if (call === 'table_levels') next = values[0] !== 0;
  // A saved hand has its own levels at 14 to 17, which may differ from the next hand's.
  if (call === 'table_restore') playing = next = values.slice(14, 18).some(Boolean);
  if (call === 'table_next') {
    playing = next;
    failed = false;  // Seats that fell back stay so until the next hand.
  }
  if (playing && !failed && THINKING.includes(call)) await loadModel();
  const list = ['table_next', 'table_restore', 'table_rules'].includes(call);
  if (list) give(new Uint8Array(new Int32Array(values).buffer));
  const accepted = engine[call](...list ? [] : values);
  if ((playing || next) && !failed) loadModel();  // Fetch it while the player is still looking at the table.
  if (accepted === 0) return false;
  return ['table_new', 'table_rules', 'table_levels', 'table_restore', 'table_degraded'].includes(call) || text();
}

// The page waits for each answer before it calls again; see send() in local.mjs.
onmessage = async ({data:{id, call, values}}) => {
  try { postMessage({id, result:await run(call, values)}); }
  catch (error) { postMessage({id, error:error.message}); }
};
