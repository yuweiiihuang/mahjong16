import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as THREE from '../../ui/web/vendor/three.module.js';
import { MahjongTableView } from '../../ui/web/table3d.js';

test('safe-area CSS includes wide landscape touch phones without matching wide desktops', () => {
  const css=readFileSync(new URL('../../ui/web/style.css',import.meta.url),'utf8');
  const safeArea=css.slice(0,css.indexOf('--table-mobile:1'));
  const media=safeArea.slice(safeArea.lastIndexOf('@media')).split('{',1)[0];
  assert.deepEqual(media.replace(/^@media/,'').split(',')
    .map(query=>query.trim().split(/\s+and\s+/)
      .map(term=>term.replace(/\s/g,'')).sort().join('and')).sort(), [
    '(max-height:600px)and(orientation:landscape)and(pointer:coarse)',
    '(max-width:950px)and(orientation:landscape)',
  ], 'wide phones need safe-area framing while wide desktops must remain excluded');
});

test('table zoom uniformly enlarges projection and hit targets without accumulating on resize', t => {
  const originalStyle=globalThis.getComputedStyle;
  globalThis.getComputedStyle=()=>({getPropertyValue:()=>''});
  t.after(()=>{globalThis.getComputedStyle=originalStyle;});
  const view = Object.create(MahjongTableView.prototype);
  Object.assign(view, {zoom:1.19, camera:new THREE.PerspectiveCamera(30,1,.1,180),
    container:{clientWidth:1122,clientHeight:560,style:{setProperty(name,value) {this[name]=value;}}},renderer:{setSize() {}},draw() {},
    scene:new THREE.Scene(),handObjects:[]});
  const tile = new THREE.Mesh(new THREE.BoxGeometry(1,1.4,.42));
  tile.position.set(2,.77,10.9);
  view.scene.add(tile); view.handObjects.push(tile);
  for (const [width,height] of [[1384,774],[1440,900],[1280,853],[1024,768],[828,378],[651,363],[1384,774]]) {
    Object.assign(view.container,{clientWidth:width,clientHeight:height});
    view.resize();
    const expectedZoom=width>950&&width/height>=1.5?1.30:1.19;
    assert.equal(view.zoom,expectedZoom);
    assert.equal(view.container.style['--table-zoom'],view.zoom,
      'DOM overlays must use the same zoom as the camera after every resize');
    assert.ok(Math.abs(view.project([0,0,0]).x-width/2)<1e-7,
      'the physical table center must stay on the viewport horizontal center');
    const points = [[-9,.77,10.9],[8,.77,10.9],[10.3,1.75,0],[0,1.75,-9.1]];
    const zoomed = points.map(p => view.project(p));
    const hit = view.hitBoxes()[0];
    view.camera.clearViewOffset();
    const original = points.map(p => view.project(p));
    const originalHit = view.hitBoxes()[0];
    for (let i=1;i<points.length;i++) {
      for (const axis of ['x','y']) {
        assert.ok(Math.abs((zoomed[i][axis]-zoomed[0][axis])-
          expectedZoom*(original[i][axis]-original[0][axis]))<1e-7,
        'every seat must share the same enlargement');
      }
    }
    assert.ok(Math.abs(hit.width-originalHit.width*expectedZoom)<1e-7);
    assert.ok(Math.abs(hit.height-originalHit.height*expectedZoom)<1e-7);
    view.resize();
    assert.deepEqual(points.map(p => view.project(p)),zoomed,
      'repeated resizing must not compound zoom or shift hit targets');
    assert.deepEqual(view.hitBoxes()[0],hit);
  }
});

test('mobile framing raises the far hand to the top while keeping local controls safe', t => {
  const originalStyle=globalThis.getComputedStyle;
  globalThis.getComputedStyle=container=>({getPropertyValue:name=>
    name==='--table-mobile'?'1':String(container.insets[name]||0)});
  t.after(()=>{globalThis.getComputedStyle=originalStyle;});
  const view=Object.create(MahjongTableView.prototype);
  Object.assign(view,{camera:new THREE.PerspectiveCamera(30,1,.1,180),
    container:{style:{setProperty() {}}},renderer:{setSize() {}},draw() {},
    scene:new THREE.Scene(),handObjects:[]});
  for(const [width,height,left,right,bottom] of [
    [874,340,62,62,21],[874,378,62,62,21],[874,402,62,62,21],
    [956,440,62,62,21],[956,378,62,62,21],
    [874,402,62,0,21],
    [667,320,0,0,0],[874,402,62,62,21],
  ]){
    Object.assign(view.container,{clientWidth:width,clientHeight:height,
      insets:{'--safe-left':left,'--safe-right':right,'--safe-bottom':bottom}});
    view.resize();
    const frame=view.safeFrame;
    assert.deepEqual(frame,{left,right:width-right,top:8,
      bottom:height-bottom-10});
    // Independent physical bounds: full hands plus reserved meld and drawn slots.
    const points=[];
    for(const [sx,sz,angle,own] of [[0,9.1,0,true],[11.2,0,Math.PI/2,false],
      [0,-9.1,Math.PI,false],[-11.2,0,-Math.PI/2,false]]){
      for(const x of [-9.6,9.98])for(const y of [0,1.4]){
        for(const z of [own?1.1:-.7,own?2:.2]){
          points.push([sx+x*Math.cos(angle)+z*Math.sin(angle),y,
            sz-x*Math.sin(angle)+z*Math.cos(angle)]);
        }
      }
    }
    const projected=points.map(p=>view.project(p));
    for(const [index,p] of projected.entries()){
      assert.ok(p.x>=0&&p.x<=width,
        'the enlarged outer opponent slots must remain on screen');
      if(index<8)assert.ok(p.x>=frame.left-1e-6&&p.x<=frame.right+1e-6,
        'local meld, hand and drawn slots must stay within the side safe insets');
      assert.ok(p.y>=frame.top-1e-6&&p.y<=frame.bottom+1e-6,
        'all tiles stay visible above the Home gesture strip');
    }
    const farTop=Math.min(...[-7.84,7.84].map(x=>view.project([x,1.405,-9.32]).y));
    assert.ok(farTop>=frame.top-1e-6&&farTop<=frame.top+14,
      'the far tile edge, rather than a separate identity row, anchors the top');
    view.camera.clearViewOffset();
    const unscaled=points.map(p=>view.project(p));
    for(let i=1;i<points.length;i++)for(const axis of ['x','y']){
      assert.ok(Math.abs(projected[i][axis]-projected[0][axis]-
        view.zoom*(unscaled[i][axis]-unscaled[0][axis]))<1e-6,
        'every seat and axis must use one uniform scale');
    }
    view.resize();
    assert.deepEqual(points.map(p=>view.project(p)),projected);
  }
});

test('ting mode raises every eligible copy and drawn tile above ordinary selection', () => {
  const view = Object.create(MahjongTableView.prototype);
  const group = new THREE.Group();
  view.seatPositions = [0,1,2,3];
  view.seatGroup = () => group;
  view.makeTile = (id, upright, action, selected) => {
    const tile = new THREE.Group();
    tile.position.y = .705 + (selected ? .22 : 0);
    tile.userData = {id, selected};
    return tile;
  };
  const state = {hand:[4,4,9], drawn:4, legal_actions:[],
    players:[{melds:[], flowers:[]}]};
  view.addConcealed(0, state, {tingCandidates:[{tile:4,from:'hand'}, {tile:4,from:'drawn'}]});
  assert.equal(group.children.filter(tile => tile.userData.selected).length, 3);
  for (const tile of group.children) {
    assert.equal(tile.position.y, tile.userData.selected ? .705 + .22 + .55 : .705);
  }
  group.clear();
  view.addConcealed(0, state, {tingCandidates:[{tile:4,from:'drawn'}]});
  assert.equal(group.children.filter(tile => tile.userData.selected).length, 1,
    'a drawn-tile candidate must not raise identical but ineligible hand tiles');
});

test('thin discard frame and triangular bipyramid follow the tile without lifting it', () => {
  const view = Object.create(MahjongTableView.prototype);
  const tile = new THREE.Group();
  tile.rotation.x = -Math.PI / 2;
  tile.position.y = .235;
  view.markLatest(tile);
  assert.equal(tile.position.y, .235);
  const [outline,pointer] = tile.children;
  outline.geometry.computeBoundingBox();
  assert.ok(outline.geometry.boundingBox.max.x < .56, 'frame stays close to tile edges');
  assert.equal(pointer.children.length, 2);
  assert.equal(pointer.children[0].geometry.parameters.radialSegments, 3);
  assert.equal(pointer.children[0].geometry.parameters.openEnded, true);
  assert.equal(pointer.children[1].rotation.z, Math.PI);
  tile.updateMatrixWorld(true);
  assert.ok(new THREE.Box3().setFromObject(pointer).min.y > .6,
    'pointer is suspended above the face');
  const next = new THREE.Group();
  view.markLatest(next);
  assert.equal(next.children[0].geometry, outline.geometry);
  assert.equal(next.children[1].children[0].material, pointer.children[0].material);
});

test('pointer rotates slowly with one animation loop and stops when no discard remains', () => {
  const original = globalThis.requestAnimationFrame;
  const callbacks = [];
  globalThis.requestAnimationFrame = callback => { callbacks.push(callback); return callbacks.length; };
  try {
    const view = Object.create(MahjongTableView.prototype);
    let renders = 0;
    Object.assign(view,{latestPointer:new THREE.Group(),width:800,height:500,
      renderer:{render() { renders++; }},scene:{},camera:{}});
    view.rotateLatest(); view.rotateLatest();
    assert.equal(callbacks.length,1, 'redraws must not start duplicate animation loops');
    callbacks[0](2500);
    assert.ok(Math.abs(view.latestPointer.rotation.y - (.35 + Math.PI / 2)) < 1e-9);
    assert.equal(renders,1);
    const replacement = new THREE.Group();
    view.latestPointer = replacement;
    callbacks[1](5000);
    assert.ok(Math.abs(replacement.rotation.y - (.35 + Math.PI)) < 1e-9);
    view.latestPointer = null;
    callbacks[2](6000);
    assert.equal(callbacks.length,3, 'no pointer means no further frames');
    assert.equal(view.latestAnimation,null);
  } finally { globalThis.requestAnimationFrame = original; }
});

test('latest marker survives the next draw and disappears after a resolved claim', () => {
  const view = Object.create(MahjongTableView.prototype);
  let latest;
  Object.assign(view,{tiles:new THREE.Group(),updateIndicator() {},addConcealed() {},
    addRiver(pid,river,last) { latest = last; },draw() {}});
  const discard = {pid:3,type:'DISCARD',tile:12};
  const state = {players:[{},{},{},{}],seating_order:[0,1,2,3],
    rivers:[[],[],[],[12]],last_discard:null,events:[discard]};
  view.update(state,null);
  assert.equal(latest,discard);
  state.events.push({pid:0,type:'PONG',tile:12,from_pid:3});
  view.update(state,null);
  assert.equal(latest,null);
});

test('discard frame and pointer appear only after the flying tile lands', async () => {
  const original = globalThis.requestAnimationFrame;
  const callbacks = [];
  globalThis.requestAnimationFrame = callback => { callbacks.push(callback); return callbacks.length; };
  try {
    const view = Object.create(MahjongTableView.prototype);
    const scene = new THREE.Scene(), tiles = new THREE.Group();
    scene.add(tiles);
    const river = new THREE.Group(), tile = new THREE.Group();
    river.userData.riverPid = 0;
    tile.userData.riverIndex = 0;
    tile.position.set(2,.235,1.58);
    const markers = [new THREE.Group(),new THREE.Group()];
    tile.add(...markers); tile.userData.latestMarkers = markers;
    river.add(tile); tiles.add(river);
    Object.assign(view,{scene,tiles,seatPositions:[0,1,2,3],snapshot:{rivers:[[0]]},
      draw() {}});
    const destination = tile.position.clone();
    const motion = view.animateDiscard(0);
    assert.ok(markers.every(marker => !marker.visible));
    let rebuilt = false;
    view.updateIndicator = () => { rebuilt = true; };
    view.addConcealed = () => {};
    view.addRiver = () => {};
    const nextState = {players:[{},{},{},{}],seating_order:[0,1,2,3],rivers:[[0],[],[],[]],
      last_discard:{pid:0,tile:0},events:[]};
    view.update(nextState,{tile:5,from:'hand',index:0});
    assert.equal(rebuilt,false, 'selection redraw waits while the tile is in flight');
    assert.equal(river.children[0],tile, 'keep the animated tile instead of rebuilding it');
    assert.ok(markers.every(marker => !marker.visible));
    callbacks.shift()(performance.now());
    assert.ok(markers.every(marker => !marker.visible), 'in-flight frame stays unmarked');
    callbacks.shift()(performance.now() + 251);
    await motion;
    assert.ok(markers.every(marker => marker.visible));
    assert.ok(tile.position.distanceTo(destination) < 1e-9);
    assert.equal(rebuilt,true);
    assert.equal(view.selection.tile,5, 'latest selection is applied after landing');
    assert.equal(view.pendingUpdate,null);
  } finally { globalThis.requestAnimationFrame = original; }
});

test('discard animation still lands when animation frames never fire (hidden tab)', async t => {
  t.mock.timers.enable({apis:['setTimeout']});
  const original = globalThis.requestAnimationFrame;
  let pausedFrame;
  globalThis.requestAnimationFrame = callback => { pausedFrame = callback; return 1; };
  try {
    const view = Object.create(MahjongTableView.prototype);
    const scene = new THREE.Scene(), tiles = new THREE.Group();
    scene.add(tiles);
    const river = new THREE.Group(), tile = new THREE.Group();
    river.userData.riverPid = 0;
    tile.userData.riverIndex = 0;
    tile.position.set(2,.235,1.58);
    const markers = [new THREE.Group()];
    tile.add(...markers); tile.userData.latestMarkers = markers;
    river.add(tile); tiles.add(river);
    Object.assign(view,{scene,tiles,seatPositions:[0,1,2,3],snapshot:{rivers:[[0]]},
      draw() {}, updateIndicator() {}, addConcealed() {}, addRiver() {}});
    const destination = tile.position.clone();
    let landed = false;
    const motion = view.animateDiscard(0).then(() => { landed = true; });
    const nextState = {players:[{},{},{},{}],seating_order:[0,1,2,3],rivers:[[0],[],[],[]],
      last_discard:{pid:0,tile:0},events:[]};
    view.update(nextState,{tile:5,from:'hand',index:0});
    assert.notEqual(view.snapshot,nextState, 'updates wait while the tile is in flight');
    assert.equal(landed,false);
    t.mock.timers.tick(1000);
    await Promise.resolve();
    assert.equal(landed,true, 'the timeout settles the animation without a frame');
    await motion;
    assert.equal(view.discardAnimating,false);
    assert.ok(markers.every(marker => marker.visible));
    assert.ok(tile.position.distanceTo(destination) < 1e-9);
    assert.equal(view.snapshot,nextState, 'landing applies the deferred update');
    assert.equal(view.selection.tile,5);
    pausedFrame(performance.now() + 1000);
    assert.equal(view.snapshot,nextState, 'resuming frames keeps the latest table state');
  } finally { globalThis.requestAnimationFrame = original; }
});

test('discard preview uses the picked tile and never mutates the authoritative hand', async () => {
  const original = globalThis.requestAnimationFrame;
  const callbacks=[];
  globalThis.requestAnimationFrame=callback=>{callbacks.push(callback);return callbacks.length;};
  try {
    for (const [type,from] of [['DISCARD','hand'],['DISCARD','drawn'],
      ['TING','hand'],['TING','drawn']]) {
      const tile=from==='hand'?4:5;
      const action={type,tile,from};
      const state={hand:[4,4,9],drawn:5,legal_actions:[action],
        players:[{},{},{},{}],seating_order:[0,1,2,3],rivers:[[1],[],[],[]]};
      const before=JSON.stringify(state);
      const view=Object.create(MahjongTableView.prototype);
      const scene=new THREE.Scene(),tiles=new THREE.Group(),picked=new THREE.Group();
      scene.add(tiles);tiles.add(picked);picked.position.set(3,.925,10.9);
      picked.userData={id:tile,action};
      Object.assign(view,{snapshot:state,scene,tiles,handObjects:[picked],
        draw() {},updateIndicator() {},addConcealed() {},markLatest() {},
        makeTile(id) {const t=new THREE.Group();t.position.y=.235;t.userData={id};return t;}});
      const motion=view.previewDiscard(action);
      assert.ok(motion,'a legal picked tile must begin moving immediately');
      assert.deepEqual(view.snapshot.hand,from==='hand'?[4,9,5]:[4,4,9]);
      assert.equal(view.snapshot.drawn,null);
      assert.deepEqual(view.snapshot.rivers[0],[1,tile]);
      assert.equal(JSON.stringify(state),before,'prediction cannot mutate server state');
      const river=view.tiles.children.find(g=>g.userData.riverPid===0);
      scene.updateMatrixWorld(true);
      const position=river.children.at(-1).getWorldPosition(new THREE.Vector3());
      assert.ok(position.distanceTo(new THREE.Vector3(3,.925,10.9))<1e-9);
      callbacks.shift()(performance.now()+251);
      await motion;
      assert.equal(view.discardAnimating,false);
    }
  } finally {globalThis.requestAnimationFrame=original;}
});

// Exercise the real tile builder and seat transforms without creating a WebGL renderer.
test('chi restriction shades every forbidden copy and preserves disabled hit targets', () => {
  const view = Object.create(MahjongTableView.prototype);
  const originalFace = new THREE.MeshBasicMaterial({color:0xffffff});
  Object.assign(view, {tiles:new THREE.Group(),handObjects:[],seatPositions:[0,1,2,3],
    bodyGeometry:new THREE.BoxGeometry(1,1.4,.34),backGeometry:new THREE.BoxGeometry(1,1.4,.12),
    faceGeometry:new THREE.PlaneGeometry(.9,1.3),ivory:new THREE.MeshBasicMaterial(),
    jade:new THREE.MeshBasicMaterial(),faceMaterials:new Map([[2,originalFace],[3,originalFace]])});
  view.addConcealed(0,{hand:[2,2,3],drawn:null,blocked_discards:[2],
    legal_actions:[{type:'DISCARD',tile:3,from:'hand'}],players:[{melds:[],flowers:[]}]},null);
  const tiles=view.tiles.children[0].children;
  assert.equal(view.handObjects.length,3,'forbidden copies still have accessible disabled targets');
  assert.deepEqual(tiles.map(t=>Boolean(t.userData.blocked)),[true,true,false]);
  for(let i=0;i<3;i++) {
    const dark=tiles[0].children[i],normal=tiles[2].children[i];
    assert.notEqual(dark.material,normal.material);
    assert.equal(dark.material,tiles[1].children[i].material,'blocked copies share materials');
    assert.equal(dark.geometry,normal.geometry,'dimming must not add a face-only overlay');
    assert.ok(Math.abs(dark.material.color.r-normal.material.color.r*.55)<1e-9);
    assert.ok(Math.abs(dark.material.color.g-normal.material.color.g*.55)<1e-9);
    assert.ok(Math.abs(dark.material.color.b-normal.material.color.b*.55)<1e-9);
  }
  assert.equal(originalFace.color.getHex(),0xffffff,'shared normal faces must remain unchanged');
  assert.ok(tiles.every(tile=>tile.children.length===3),'all tiles retain the same shape');
});

function layout(meldCount, meldSize, flowerSeat, riverCount = 0, drawn = false) {
  const view = Object.create(MahjongTableView.prototype);
  Object.assign(view, {
    tiles: new THREE.Group(), handObjects: [], seatPositions: [0, 1, 2, 3],
    bodyGeometry: new THREE.BoxGeometry(1, 1.4, .34),
    backGeometry: new THREE.BoxGeometry(1, 1.4, .12),
    ivory: new THREE.MeshBasicMaterial(), jade: new THREE.MeshBasicMaterial(),
    faceMaterials: new Map(),
  });
  const state = {
    hand: Array(16 - 3 * meldCount).fill(0), drawn: drawn ? 3 : null, legal_actions: [],
    players: Array.from({length:4}, (_, pid) => ({
      count:16 - 3 * meldCount + Number(drawn), has_drawn:drawn,
      melds:Array.from({length:meldCount}, () => ({tiles:Array(meldSize).fill(0)})),
      flowers:flowerSeat === -1 || pid === flowerSeat ? Array.from({length:8}, (_, i) => i + 34) : [],
    })),
  };
  for (let pid = 0; pid < 4; pid++) view.addConcealed(pid, state, null, [0,1,2,3]);
  if (riverCount) for (let pid = 0; pid < 4; pid++) {
    view.addRiver(pid, Array(riverCount).fill(0), null);
  }
  view.tiles.updateMatrixWorld(true);
  return view.tiles.children.flatMap((seat, pid) => seat.children
    .filter(tile => riverCount || tile.rotation.x !== 0)
    .map(tile => ({pid:seat.userData.riverPid ?? pid,
      river:seat.userData.riverPid !== undefined, upright:tile.rotation.x === 0,
      flower:tile.userData.id >= 34, box:new THREE.Box3().setFromObject(tile)})));
}

test('flowers remain readable, above the table and clear of exposed melds in every seat', () => {
  for (const flowerSeat of [-1,0,1,2,3]) {
    for (let meldCount = 0; meldCount <= 5; meldCount++) {
      for (const meldSize of [3, 4]) {
        const tiles = layout(meldCount, meldSize, flowerSeat);
        for (const flower of tiles.filter(tile => tile.flower)) {
          const size = flower.box.getSize(new THREE.Vector3());
          assert.ok(Math.min(size.x, size.z) >= .75, 'flower faces must stay large enough to read');
          assert.ok(flower.box.min.y >= 0, 'flowers must not sink into the table');
          for (const other of tiles.filter(tile => tile !== flower)) {
            assert.ok(!flower.box.intersectsBox(other.box),
              `flower seat ${flowerSeat} intersects seat ${other.pid}, ${meldCount} melds × ${meldSize}`);
          }
        }
      }
    }
  }
});

test('adjacent seats clear all melds, concealed tiles and drawn slots at table corners', () => {
  for (let meldCount = 0; meldCount <= 5; meldCount++) {
    for (const meldSize of [3, 4]) {
      const tiles = layout(meldCount, meldSize, -1, 24, true);
      for (let i = 0; i < tiles.length; i++) {
        for (const other of tiles.slice(i + 1).filter(tile => tile.pid !== tiles[i].pid)) {
          assert.ok(!tiles[i].box.intersectsBox(other.box),
            `seat ${tiles[i].pid} intersects seat ${other.pid}, ${meldCount} melds × ${meldSize}`);
        }
      }
    }
  }
});

test('chi places the claimed discard between the sorted hand tiles in every seat', () => {
  const view = Object.create(MahjongTableView.prototype);
  view.seatPositions = [0, 1, 2, 3];
  view.makeTile = id => {
    const tile = new THREE.Group();
    tile.userData.id = id;
    return tile;
  };
  for (let pid = 0; pid < 4; pid++) {
    for (const [claimed, hand] of [[0, [2, 1]], [1, [2, 0]], [2, [1, 0]]]) {
      const meld = {type:'CHI', tiles:[...hand, claimed]};
      const original = [...meld.tiles];
      const group = new THREE.Group();
      view.addMeld(pid, meld, group, 0, 0);
      assert.deepEqual(group.children.map(tile => tile.userData.id),
        [Math.min(...hand), claimed, Math.max(...hand)]);
      assert.ok(group.children[0].position.x < group.children[1].position.x);
      assert.ok(group.children[1].position.x < group.children[2].position.x);
      assert.deepEqual(meld.tiles, original, 'display must not reorder engine data');
    }
  }
});

test('opposite exposed tiles face the viewer after seat rotation', () => {
  for (const seats of [[0, 1, 2, 3], [0, 2, 3, 1]]) {
    const view = Object.create(MahjongTableView.prototype);
    Object.assign(view, {
      tiles:new THREE.Group(), handObjects:[], seatPositions:seats,
      bodyGeometry:new THREE.BoxGeometry(1,1.4,.34),
      backGeometry:new THREE.BoxGeometry(1,1.4,.12),
      faceGeometry:new THREE.PlaneGeometry(.9,1.26),
      ivory:new THREE.MeshBasicMaterial(), jade:new THREE.MeshBasicMaterial(),
      faceMaterials:new Map([0, 34].map(id => [id, new THREE.MeshBasicMaterial()])),
    });
    const state = {
      hand:[], drawn:null, legal_actions:[],
      players:Array.from({length:4}, () => ({
        count:0, flowers:[34], melds:[{type:'PONG', tiles:[0,0,0]}],
      })),
    };
    for (let pid = 0; pid < 4; pid++) {
      view.addConcealed(pid, state, null, [0,1,2,3]);
      view.addRiver(pid, [0], null);
    }
    view.tiles.updateMatrixWorld(true);
    for (const group of view.tiles.children) {
      for (const tile of group.children) {
        const up = new THREE.Vector3(0,1,0).transformDirection(tile.matrixWorld);
        if (Math.abs(group.rotation.y - Math.PI) < 1e-6 || group.rotation.y === 0) {
          assert.ok(up.z < -.99, 'own and opposite faces point toward the viewer');
        } else {
          assert.equal(tile.rotation.z, 0, 'side seats retain their orientation');
        }
      }
    }
  }
});

test('melds stay anchored as concealed counts, draws and exposed groups change', () => {
  const view = Object.create(MahjongTableView.prototype);
  view.tiles = new THREE.Group();
  view.seatPositions = [0, 2, 3, 1];
  view.makeTile = (id, upright) => {
    const tile = new THREE.Group();
    tile.userData.id = id;
    tile.rotation.x = upright ? 0 : -Math.PI/2;
    return tile;
  };
  for (let pid = 0; pid < 4; pid++) {
    let previous = [];
    for (let count = 1; count <= 5; count++) {
      for (const drawn of [null, 8]) {
        const melds = Array.from({length:count}, (_, i) => ({
          type:i % 2 ? 'GANG' : 'PONG', tiles:Array(i % 2 ? 4 : 3).fill(i),
        }));
        const state = {
          hand:Array(16-3*count).fill(8), drawn, legal_actions:[],
          players:Array.from({length:4}, () => ({count:16-3*count, flowers:[], melds})),
        };
        view.tiles.clear();
        view.addConcealed(pid, state, null, [0,1,2,3]);
        view.tiles.updateMatrixWorld(true);
        const group = view.tiles.children[0];
        assert.equal(group.position.x, [0,11.2,0,-11.2][view.seatPositions[pid]]);
        const exposed = group.children.filter(tile => tile.rotation.x !== 0);
        const positions = exposed.map(tile => tile.getWorldPosition(new THREE.Vector3()).toArray());
        assert.deepEqual(positions.slice(0, previous.length), previous,
          'existing meld tiles must not move when another meld or drawn tile appears');
        assert.equal(exposed[0].position.x, -9.1);
        assert.ok(Math.abs(exposed[0].position.z - (pid === 0 ? 1.31 : -.49)) < 1e-9);
        previous = positions;
      }
    }
  }
});

test('concealed slots and drawn tile stay fixed for zero through five melds', () => {
  const view = Object.create(MahjongTableView.prototype);
  view.tiles = new THREE.Group();
  view.seatPositions = [0,1,2,3];
  view.makeTile = (id, upright) => {
    const tile = new THREE.Group();
    tile.rotation.x = upright ? 0 : -Math.PI/2;
    return tile;
  };
  for (let count = 0; count <= 5; count++) {
    for (const stage of ['rest', 'draw', 'claim']) {
      if (count === 0 && stage === 'claim') continue;
      const drawn = stage === 'draw' ? 8 : null;
      const size = 16-3*count+Number(stage === 'claim');
      const state = {
        hand:Array(size).fill(8), drawn, legal_actions:[],
        players:Array.from({length:4}, () => ({count:size+Number(drawn!==null),
          has_drawn:drawn!==null, flowers:[],
          melds:Array.from({length:count}, () => ({type:'PONG',tiles:[0,0,0]}))})),
      };
      for (let pid = 0; pid < 4; pid++) {
        view.tiles.clear();
        view.addConcealed(pid, state, null, [0,1,2,3]);
        const hand = view.tiles.children[0].children.filter(tile => tile.rotation.x === 0);
        assert.equal(hand.length, size + Number(drawn !== null));
        assert.ok(hand.every(tile => tile.position.z === (pid === 0 ? 1.8 : 0)),
          'only the local hand and drawn tile move toward the viewer');
        assert.ok(Math.abs(hand[size-1].position.x - 15*1.045/2) < 1e-9);
        if (count === 0) assert.ok(Math.abs(hand[0].position.x + hand[15].position.x) < 1e-9,
          'the full concealed hand is centered');
        if (pid === 0 && count > 0) {
          const melds = view.tiles.children[0].children.filter(tile => tile.rotation.x !== 0);
          assert.ok(Math.max(...melds.map(tile => tile.position.x)) + .5 < hand[0].position.x - .5,
            'local melds leave clearance before the concealed hand');
        }
        if (drawn !== null) assert.equal(hand.at(-1).position.x, 15*1.045/2+1.045+.55);
      }
    }
  }
});

test('kongs use three base tiles and one centered top tile with correct visibility', () => {
  for (const type of ['GANG', 'KAKAN', 'ANGANG']) {
    for (let pid = 0; pid < 4; pid++) {
      const view = Object.create(MahjongTableView.prototype);
      Object.assign(view, {
        tiles:new THREE.Group(), handObjects:[], seatPositions:[0,1,2,3],
        bodyGeometry:new THREE.BoxGeometry(1,1.4,.34),
        backGeometry:new THREE.BoxGeometry(1,1.4,.12),
        ivory:new THREE.MeshBasicMaterial(), jade:new THREE.MeshBasicMaterial(),
        faceMaterials:new Map(),
      });
      const state = {
        hand:Array(13).fill(1), drawn:null, legal_actions:[],
        players:Array.from({length:4}, () => ({count:13, flowers:[], melds:[]})),
      };
      state.players[pid].melds = [{type, tiles:[27,27,27,27]}];
      view.addConcealed(pid, state, null, [0,1,2,3]);
      const kong = view.tiles.children[0].children.filter(tile => tile.rotation.x !== 0);
      assert.equal(kong.length, 4);
      const [left, middle, right, top] = kong;
      assert.ok(left.position.x < middle.position.x && middle.position.x < right.position.x);
      assert.equal(top.position.x, middle.position.x);
      assert.equal(top.position.z, middle.position.z);
      view.tiles.updateMatrixWorld(true);
      const baseBox = new THREE.Box3().setFromObject(middle);
      const topBox = new THREE.Box3().setFromObject(top);
      assert.ok(topBox.min.y >= baseBox.max.y - 1e-6, 'top tile must rest above the base');
      kong.forEach((tile, i) => {
        const faceDown = type === 'ANGANG' && (pid !== 0 || i < 3);
        assert.equal(tile.rotation.x, faceDown ? Math.PI/2 : -Math.PI/2);
        assert.equal(tile.userData.id, faceDown ? null : 27);
      });
    }
  }
});

test('table indicator separates the opener sector from turn lamps after seat changes', () => {
  const text = [], arcs = [], fills = [];
  const ctx = {
    clearRect() { text.length = 0; arcs.length = 0; fills.length = 0; },
    moveTo() {}, fillRect() {}, beginPath() {}, fill() { fills.push(this.fillStyle); }, stroke() {},
    arc(...args) { arcs.push(args); }, closePath() {},
    fillText(value, x, y) { text.push({value,x,y,color:this.fillStyle}); },
  };
  const view = Object.create(MahjongTableView.prototype);
  Object.assign(view, {indicatorContext:ctx, indicatorTexture:{}});
  const state = {
    seating_order:[2,3,0,1], seat_winds:['W','N','E','S'],
    remaining:28, actor:0, done:false, quan_feng:'E', opener:2,
  };
  for (let actor = 0; actor < 4; actor++) {
    state.actor = actor;
    view.updateIndicator(state);
    assert.equal(arcs.length, 18, 'turn lamps and four inner round-wind sectors');
    assert.deepEqual(fills.slice(-4), ['#eae6d5','#eae6d5','#78ab7d','#eae6d5'],
      'the opener sits at the top after this seating change, independently of actor');
    assert.deepEqual(arcs.slice(1,9).map(a => a[2]), [238,132,238,132,238,132,238,132]);
    assert.deepEqual(arcs.slice(-8).map(a => a[2]), [118,82,118,82,118,82,118,82],
      'round wind is a ring that leaves the number plate clear');
    assert.ok(text.some(t => t.value === '28'));
    const lamps = text.filter(t => ['東','南','西','北'].includes(t.value));
    const lit = lamps.filter(t => t.color === '#102d29');
    assert.equal(lit.length, 1);
    assert.equal(lit[0].value, ['西','北','東','南'][actor]);
    assert.equal(fills.slice(1,5).filter(color => color.endsWith('26')).length, 3,
      'only the actor\'s turn lamp is fully coloured');
    assert.deepEqual(lamps.map(t => t.value), ['西','北','東','南']);
    assert.ok(!text.some(t => t.value === '開'));
  }
  for (const opener of [0,1,2,3]) {
    state.opener = opener;
    view.updateIndicator(state);
    assert.equal(fills.slice(-4).indexOf('#78ab7d'), opener);
    assert.equal(fills.filter(color => color === '#78ab7d').length, 1);
    assert.ok(!text.some(t => t.value === '開'));
  }
  state.opener = 2; state.quan_feng = 'S';
  view.updateIndicator(state);
  assert.equal(fills.slice(-4).indexOf('#78ab7d'), 2, 'round wind must not move the green sector');
  state.done = true;
  view.updateIndicator(state);
  assert.ok(!text.some(t => t.color === '#102d29'));
  state.done = false;
  state.phase = 'REACTION';
  view.updateIndicator(state);
  assert.ok(!text.some(t => t.color === '#102d29'), 'reaction actor never lights a wind');
  view.updateIndicator(null);
  assert.ok(text.some(t => t.value === '—'));
  state.done = false; state.phase = undefined; state.opener = 2;
  state.waiting = true;
  view.updateIndicator(state);
  assert.ok(!fills.includes('#78ab7d'));
  assert.ok(!text.some(t => t.value === '開'));
  view.updateIndicator({...state, seat_winds:[null,null,null,null], seating_order:[0,1,2,3], opener:null});
  assert.ok(!text.some(t => ['東','南','西','北'].includes(t.value)), 'no winds before seats are drawn');
  delete state.waiting; delete state.opener;
  view.updateIndicator(state);
  assert.ok(!fills.includes('#78ab7d'));
  assert.ok(!text.some(t => t.value === '開'));
  view.updateIndicator(null);
});


function roundWindDie() {
  const view = Object.create(MahjongTableView.prototype);
  const faceMaterials = new Map([27, 28, 29, 30].map(id =>
    [id, new THREE.MeshBasicMaterial({map: new THREE.Texture({tile: id})})]));
  Object.assign(view, {
    ivory: new THREE.MeshBasicMaterial(), jade: new THREE.MeshPhysicalMaterial(), faceMaterials,
  });
  const cup = view.makeRoundWindDie();
  cup.updateMatrixWorld(true);
  return {view, cup, faceMaterials};
}

test('round-wind die shows the round wind tile face and hides without one', () => {
  const {view, cup, faceMaterials} = roundWindDie();
  for (const part of cup.children.slice(0, 2)) {
    assert.notEqual(part.material, view.jade);
    assert.equal(part.material.roughness, .6);
    assert.equal(part.material.clearcoat, .06);
  }
  assert.notEqual(view.jade.roughness, .6);
  assert.notEqual(view.jade.clearcoat, .06);
  ['E','S','W','N'].forEach((wind, i) => {
    view.updateRoundWindDie({quan_feng: wind});
    assert.equal(view.roundWindFace.visible, true);
    assert.equal(view.roundWindFace.material.map.image.tile, 27 + i);
  });
  view.updateRoundWindDie({quan_feng: 'E'});
  const material = view.roundWindFace.material;
  view.updateRoundWindDie({quan_feng: 'E'});
  assert.equal(view.roundWindFace.material, material, 'cached per source material');
  assert.ok(Math.abs(material.map.repeat.y - 384 / 538) < 1e-9);
  assert.equal(faceMaterials.get(27).map.repeat.y, 1);
  for (const state of [null, {quan_feng: undefined}]) {
    view.updateRoundWindDie(state);
    assert.equal(view.roundWindFace.visible, false);
  }
  view.faceMaterials = new Map();
  view.updateRoundWindDie({quan_feng: 'E'});
  assert.equal(view.roundWindFace.visible, false);
});

test('round-wind die clears the compass and every full or overflowing river', () => {
  const {cup} = roundWindDie();
  const box = new THREE.Box3().setFromObject(cup);
  assert.ok(box.min.x > 2.08 && box.min.y > -.1 && box.max.z <= 2.08 + 1e-6);
  for (const riverCount of [18, 24, 30, 64]) {
    for (const meldCount of [0, 5]) {
      for (const tile of layout(meldCount, 3, -1, riverCount, true)) {
        assert.ok(!tile.box.intersectsBox(box),
          `${riverCount} discards, ${meldCount} melds: seat ${tile.pid} tile hits the die cup`);
      }
    }
  }
});

test('full and overflowing rivers clear hands, melds, flowers and rivers in every seat', () => {
  for (const flowerSeat of [-1,0,1,2,3]) {
    for (let meldCount = 0; meldCount <= 5; meldCount++) {
      for (const meldSize of [3, 4]) {
        for (const riverCount of [18,19,24,30,64]) {
          const tiles = layout(meldCount, meldSize, flowerSeat, riverCount, true);
          assert.equal(tiles.filter(tile => tile.river).length, riverCount * 4);
          for (let pid=0;pid<4;pid++) {
            const row=tiles.filter(tile=>tile.pid===pid&&!tile.river&&!tile.flower);
            const hand=row.find(tile=>tile.upright);
            const edge=box=>[box.max.z,box.max.x,box.min.z,box.min.x][pid];
            for (const meld of row.filter(tile=>!tile.upright)) {
              assert.ok(Math.abs(edge(meld.box)-edge(hand.box))<1e-6,
                'meld and hand bodies must align at their seat outer edge');
            }
          }
          // 64 per seat is intentionally beyond a legal round to stress the layout.
          for (const river of tiles.filter(tile => tile.river)) {
            for (const other of tiles.filter(tile => tile !== river)) {
              assert.ok(!river.box.intersectsBox(other.box),
                `${riverCount} discards: river seat ${river.pid} intersects seat ${other.pid}, ${meldCount} melds × ${meldSize}`);
            }
          }
        }
      }
    }
  }
});


test('waiting rooms draw no concealed tiles even with a stale drawn flag', () => {
  const view = Object.create(MahjongTableView.prototype);
  view.seatGroup = () => { throw new Error('waiting rooms must not build tile groups'); };
  const state = {room:{started:false}, drawn:8, hand:[0],
    players:Array.from({length:4}, () => ({count:0, has_drawn:true}))};
  for (let pid=0;pid<4;pid++) view.addConcealed(pid,state,null,[0,1,2,3]);
});

test('display restoration resizes and rebuilds the latest queued state', () => {
  const view=Object.create(MahjongTableView.prototype), calls=[];
  const old={round:1}, latest={round:2};
  Object.assign(view,{snapshot:old,selection:null,sortOrder:[0,1,2,3],
    resize:()=>calls.push('resize'),update:(...args)=>calls.push(args)});
  view.refresh();
  assert.equal(calls[0],'resize');
  assert.equal(calls[1][0],old);
  view.pendingUpdate=[latest,{tile:5},[3,0,1,2]];
  view.refresh();
  assert.equal(calls[3][0],latest);
  assert.equal(calls[3][1].tile,5);
});
