import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import * as THREE from '../../ui/web/vendor/three.module.js';
import vm from 'node:vm';
import { appContext } from './app-context.mjs';
import { MahjongTableView, dieFaces } from '../../ui/web/table3d.js';
import { PHONE, placePhoneHand, placePhoneRiver, placePhoneSeat } from '../../ui/web/phone-table.mjs?v=wide-43';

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

// Desktop and Linux browsers never enlarge text this way, so a screenshot cannot catch it.
test('every page keeps iPhone Safari from enlarging text in landscape', () => {
  for (const file of ['style.css','access.html']) {
    const css=readFileSync(new URL(`../../ui/web/${file}`,import.meta.url),'utf8').replace(/\/\*[\s\S]*?\*\//g,'');
    const root=[...css.matchAll(/(?<=^|[}>])\s*html\s*\{([^}]*)\}/g)].map(rule=>rule[1]).join(';');
    assert.match(root,/(?:^|[;\s])-webkit-text-size-adjust\s*:\s*100%/,`${file}: Safari needs the prefixed property`);
  }
});

// Only a real iPhone or its simulator zooms, and it stays zoomed after the keyboard closes.
test('text fields are large enough that iPhone Safari does not zoom into them', () => {
  const css=readFileSync(new URL('../../ui/web/style.css',import.meta.url),'utf8').replace(/\/\*[\s\S]*?\*\//g,'');
  for (const field of ['.player-name-row input','.setting-row input[readonly]','#room-code','.report-dialog textarea']) {
    const rules=[...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter(([,selectors])=>selectors.split(',').some(s=>s.trim()===field));
    const size=rules.map(([,,body])=>body).join(';').match(/.*font-size\s*:\s*(?:max\()?(\d+)px/s)?.[1];
    assert.ok(size>=16,`${field}: ${size ?? 'no px'} font size`);
  }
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

function phoneView(t) {
  const originalStyle=globalThis.getComputedStyle;
  globalThis.getComputedStyle=container=>({getPropertyValue:name=>
    name==='--table-mobile'?(container.desktop?'':'1'):String(container.insets[name]||0)});
  t.after(()=>{globalThis.getComputedStyle=originalStyle;});
  const view=Object.create(MahjongTableView.prototype);
  Object.assign(view,{camera:new THREE.PerspectiveCamera(30,1,.1,180),
    container:{style:{setProperty() {}},insets:{}},renderer:{setSize() {}},draw() {},
    scene:new THREE.Scene(),tiles:new THREE.Group(),handObjects:[],seatPositions:[0,1,2,3],
    compass:new THREE.Group(),
    makeTile(id,standing,action=null,selected=false) {
      const tile=new THREE.Group();
      tile.position.y=standing?.705:.42;
      tile.userData={id,action,selected};
      if (action) this.handObjects.push(tile);
      return tile;
    },markLatest() {}});
  return {view,resize(width,height,left=0,right=0,bottom=0) {
    Object.assign(view.container,{clientWidth:width,clientHeight:height,
      insets:{'--safe-left':left,'--safe-right':right,'--safe-bottom':bottom}});
    view.resize();
  }};
}
const PHONES=[[874,338,62,62,20],[859,287,60,60,0],[874,292,62,62,20],[874,402,62,62,20],[956,440,62,62,20],
  [667,311,0,0,0],[640,280,0,0,0]];

test('phone framing fills the width with the hand and keeps full rivers and melds clear of it', t => {
  const {view,resize}=phoneView(t);
  for (const size of PHONES) {
    resize(...size);
    const [width,height,left]=size,{frame}=view.phone;
    assert.ok(frame.tile*17/(width-2*left)>.94,'seventeen slots span the usable width');
    assert.ok(frame.base<=height-7);
    // Physical bounds: opposite wall, side melds, and two full rows of own discards.
    const far=view.project([0,.78,PHONE.far.z]);
    const own=view.project([0,0,PHONE.river.near+PHONE.river.row+.7]);
    assert.ok(far.y>=0,'the opposite tiles stay below the top edge');
    assert.ok(own.y<=frame.handTop,'the second discard row stays above the hand');
    const {x:row,near}=PHONE.side;
    for (const x of [-row-.5,row+.5]) {
      const side=view.project([x,0,near]);
      // The camera cutout covers about 50 px of its 62 px inset.
      assert.ok(side.x>=left*.8&&side.x<=width-left*.8);
      assert.ok(side.y<=frame.handTop,'side melds end above the hand');
    }
    view.container.insets['--table-replaying']='1';
    view.resize();
    assert.ok(view.project([0,0,PHONE.river.near+PHONE.river.row+.7]).y
      <=frame.handTop-40*frame.scale,'replay controls leave the second discard row visible');
    delete view.container.insets['--table-replaying'];
  }
});

test('phone flowers and the centre stay clear of every other tile', t => {
  const {view,resize}=phoneView(t);
  view.makeTile=(id,standing)=>{
    const tile=new THREE.Group();
    tile.add(new THREE.Mesh(new THREE.BoxGeometry(...(standing?[1,1.4,.42]:[1,.42,1.4]))));
    tile.position.y=standing?.705:.235; tile.userData={id};
    return tile;
  };
  view.addMeld=(pid,meld,group,x,z)=>meld.tiles.forEach((id,i)=>{
    const tile=view.makeTile(id,false); tile.position.x=x+i*1.045; tile.position.z=z; group.add(tile);});
  const centre=new THREE.Box3(new THREE.Vector3(-2.2,0,-1.7),new THREE.Vector3(3.7,.3,1.7));
  centre.min.multiplyScalar(PHONE.center); centre.max.multiplyScalar(PHONE.center);
  for (const size of PHONES) for (const rivers of [8,11,16,18,20,24]) for (const melds of [0,2,4,5]) {
    for (const flowers of [1,3,4,5,8]) {
      resize(...size); view.tiles.clear();
      const state={rivers:Array.from({length:4},()=>Array.from({length:rivers},(_,i)=>i)),
        players:Array.from({length:4},()=>({count:16-3*melds,has_drawn:false,
          melds:Array.from({length:melds},()=>({type:'PONG',tiles:[1,1,1]})),
          flowers:Array.from({length:flowers},(_,i)=>34+i)}))};
      const {frame}=view.phone;
      // The left name, short and long: its owner's flowers pass beside it or end below it.
      const nameEnd=frame.left+(melds%4?125:150)*frame.scale;
      view.topNames=()=>({leftEnd:nameEnd,opposite:Infinity,right:Infinity});
      for (let pid=0;pid<4;pid++) { placePhoneSeat(view,pid,state); placePhoneRiver(view,pid,state.rivers[pid],null); }
      view.tiles.updateMatrixWorld(true);
      const plate={left:frame.left,right:frame.left+PHONE.name.width*frame.scale,
        top:frame.handTop-6-PHONE.name.height*frame.scale,bottom:frame.handTop-6};
      const boxes=[];
      view.tiles.traverse(node=>{
        if (node.userData.id===undefined) return;
        const {min,max}=new THREE.Box3().setFromObject(node), points=[];
        for (const x of [min.x,max.x]) for (const y of [min.y,max.y]) for (const z of [min.z,max.z]) points.push(view.project([x,y,z]));
        const xs=points.map(p=>p.x), ys=points.map(p=>p.y);
        assert.ok(Math.max(...xs)<=plate.left+1||Math.min(...xs)>=plate.right-1
          ||Math.max(...ys)<=plate.top+1||Math.min(...ys)>=plate.bottom-1,
        `tile ${node.userData.id} under the own name: ${size}, ${rivers} discards, ${melds} melds, ${flowers} flowers`);
        if (node.userData.id>=34&&max.x<-7) assert.ok(Math.min(...xs)>=nameEnd-1||Math.min(...ys)>=6+34*frame.scale,
          `flower ${node.userData.id} under the left name: ${size}, ${melds} melds, ${flowers} flowers`);
      });
      view.tiles.traverse(node=>{ if (node.userData.id!==undefined) boxes.push({id:node.userData.id,
        box:new THREE.Box3().setFromObject(node).expandByScalar(-.005)}); });
      const label=`${size}, ${rivers} discards, ${melds} melds, ${flowers} flowers`;
      for (const {box} of boxes) assert.ok(!box.intersectsBox(centre),`centre: ${label}`);
      for (const flower of boxes.filter(({id})=>id>=34)) for (const other of boxes) {
        if (other!==flower) assert.ok(!flower.box.intersectsBox(other.box),
          `flower ${flower.id} at ${flower.box.min.x.toFixed(2)},${flower.box.min.z.toFixed(2)} hits ${other.id} at ${other.box.min.x.toFixed(2)},${other.box.min.z.toFixed(2)}: ${label}`);
      }
    }
  }
});

test('phone flowers and melds lie at the owner\'s left hand, as on the full table', t => {
  const {view,resize}=phoneView(t);
  view.addMeld=(pid,meld,group,x,z)=>{ meld.tiles.forEach((id,i)=>{
    const tile=view.makeTile(id,false); tile.position.x=x+i; tile.position.z=z; group.add(tile);}); return x+3.3; };
  view.topNames=()=>({leftEnd:0,opposite:Infinity,right:Infinity});
  const player={count:10,has_drawn:false,flowers:[34,35,36,37,38],
    melds:[1,2].map(id=>({type:'PONG',tiles:[id,id,id]}))};
  const state={rivers:Array(4).fill([0]),players:Array(4).fill(player),
    hand:[1],drawn:null,legal_actions:[]};
  for (const desktop of [true,false]) for (const size of PHONES) for (const pid of [0,1,2,3]) {
    view.container.desktop=desktop; resize(...size); view.tiles.clear();
    view.addConcealed(pid,state,null,[0,1,2,3]);
    view.tiles.updateMatrixWorld(true);
    // From the middle of the table towards the owner, and from there to the owner's left.
    const [outX,outZ]=[[0,1],[1,0],[0,-1],[-1,0]][pid], left=[[-1,0],[0,1],[1,0],[0,-1]][pid];
    const spots=[];
    view.tiles.traverse(tile=>{ if (tile.userData.id===undefined) return;
      const {x,z}=tile.getWorldPosition(new THREE.Vector3());
      spots.push({id:tile.userData.id,left:x*left[0]+z*left[1],out:x*outX+z*outZ}); });
    const label=`${desktop?'desktop':size}, seat ${pid}`;
    const flowers=spots.filter(({id})=>id>=34), melds=spots.filter(({id})=>id===1||id===2);
    const backs=spots.filter(({id})=>id===null);
    // The phone's side rows may pass each other, so compare their middles.
    const middle=list=>list.reduce((sum,spot)=>sum+spot.left,0)/list.length;
    // The phone's own hand and melds have a layer of their own in front of the table.
    if (pid) assert.ok(middle(melds)>middle(backs),`melds: ${label}`);
    // Long sides touch: the second flower lies further left, level with the first.
    assert.ok(flowers[1].left>flowers[0].left+.4,`flowers grow to the left: ${label}`);
    if (!desktop) {
      const scale=view.tiles.children.flatMap(group=>group.children).find(tile=>tile.userData.id===34).scale.x;
      if (pid===0) assert.ok(scale>PHONE.flower.scale*.98,`own flowers keep their size: ${label}`);
      assert.ok(flowers[1].left-flowers[0].left<scale*1.09,`long sides touch: ${label}`);
      const {river:shape}=PHONE, rows=pid%2?3:2;
      const outer=(pid%2?shape.side:shape.near)+(rows-1)*shape.row+.7;
      assert.ok(Math.abs(flowers[0].out+.7*scale-outer)<1e-6,`level with the river: ${label}`);
    }
    assert.ok(Math.abs(flowers[1].out-flowers[0].out)<1e-6,`flowers share a row: ${label}`);
    const rows=new Set(flowers.map(({out})=>out.toFixed(3))).size;
    assert.equal(rows,!desktop&&pid===2?1:2,`four flowers fill a row: ${label}`);
    const river=(pid%2===0?PHONE.river.own:PHONE.side.columns)/2;
    if (!desktop) assert.ok(flowers[0].left>river-.6,`flowers lie beside the river: ${label}`);
  }
});

// The real name layout, with plates that are as wide as their text and respect a width limit.
function nameLayout(view, widths) {
  const seats=Object.fromEntries([1,2,3].map(pid=>[`seat-${pid}`,{style:{},firstElementChild:{},
    get offsetWidth() { return Math.min(widths[pid],parseFloat(this.style.maxWidth)||Infinity); }}]));
  const {frame}=view.phone, table=view.container.clientWidth;
  const box=rect=>({getBoundingClientRect:()=>rect});
  const elements={'.table':box({left:0}),'.table-toolbar .brand':box({right:frame.left+40*frame.scale}),
    '.my-heading':{style:{}},'.action-bar':{style:{setProperty() {}}}};
  const context=appContext({state:null,playbackFrame:null,
    document:{querySelector:selector=>elements[selector]},
    $:id=>seats[id]||{'table-menu':box({left:frame.right-40*frame.scale}),me:{offsetWidth:PHONE.name.width},
      'ting-panel':{hidden:true,style:{setProperty() {}}}}[id]});
  const source=readFileSync(new URL('../../ui/web/app.js',import.meta.url),'utf8');
  vm.runInContext(source.slice(source.indexOf('const fullNames'),source.indexOf('function actionButton(')),context);
  return {seats,context};
}

test('long phone names give way to the tiles and to each other', t => {
  const {view,resize}=phoneView(t);
  view.makeTile=(id,standing)=>{
    const tile=new THREE.Group();
    tile.add(new THREE.Mesh(new THREE.BoxGeometry(...(standing?[1,1.4,.42]:[1,.42,1.4]))));
    tile.position.y=standing?.705:.235; tile.userData={id};
    return tile;
  };
  view.addMeld=(pid,meld,group,x,z)=>meld.tiles.forEach((id,i)=>{
    const tile=view.makeTile(id,false); tile.position.x=x+i*1.045; tile.position.z=z; group.add(tile);});
  for (const replaying of [false,true]) for (const size of PHONES) for (const plate of [79,103,124]) {
    view.container.insets['--table-replaying']='';
    for (const other of [79,124]) for (const count of [0,4,8]) for (const discards of [4,24]) {
      resize(...size);
      if (replaying) { view.container.insets['--table-replaying']='1'; view.resize(); }
      view.tiles.clear();
      const {seats,context}=nameLayout(view,{1:plate,2:other,3:plate});
      const flowers=Array.from({length:count},(_,i)=>34+i), river=Array(discards).fill(1);
      const state=context.state={seating_order:[0,1,2,3],rivers:Array(4).fill(river),
        players:Array.from({length:4},()=>({count:13,has_drawn:true,flowers,
          melds:[{type:'PONG',tiles:[1,1,1]}]}))};
      view.topNames=()=>context.topNames(view);
      for (let pid=0;pid<4;pid++) { placePhoneSeat(view,pid,state); placePhoneRiver(view,pid,river,null); }
      context.placePhoneOverlays(view,state);
      view.tiles.updateMatrixWorld(true);
      const {scale}=view.phone.frame, label=`${size}, names ${plate}/${other}, ${count} flowers, ${discards} discards, replay ${replaying}`;
      const plates=[3,2,1].map(pid=>{ const left=parseFloat(seats[`seat-${pid}`].style.left);
        return {pid,left,right:left+seats[`seat-${pid}`].offsetWidth*scale,bottom:parseFloat(seats[`seat-${pid}`].style.top)+32*scale}; });
      assert.ok(plates[0].right<=plates[1].left&&plates[1].right<=plates[2].left,`names apart: ${label}`);
      for (const {pid,left,right} of plates) assert.ok(right-left>=Math.min(70,plate,other)*scale,`name ${pid} too short (${((right-left)/scale).toFixed()}): ${label}`);
      view.tiles.traverse(node=>{
        if (!node.isMesh) return;
        const {width,height,depth}=node.geometry.parameters, xs=[], ys=[];
        for (const x of [-.5,.5]) for (const y of [-.5,.5]) for (const z of [-.5,.5]) {
          const p=view.project(node.localToWorld(new THREE.Vector3(x*width,y*height,z*depth)).toArray());
          xs.push(p.x); ys.push(p.y);
        }
        for (const {pid,left,right,bottom} of plates) assert.ok(Math.max(...xs)<=left+1||Math.min(...xs)>=right-1||Math.min(...ys)>=bottom-1,
          `name ${pid} covers tile ${node.parent.userData.id}: ${label}`);
      });
    }
  }
});

test('a window too low for the table still gets a layout', t => {
  const {view,resize}=phoneView(t);
  view.addMeld=()=>{};
  const seat={count:16,has_drawn:false,melds:[],flowers:[34,35,36,37]};
  for (const height of [200,150,90,40]) {
    resize(874,height,62,62,20); view.tiles.clear();
    for (let pid=0;pid<4;pid++) placePhoneSeat(view,pid,{players:Array(4).fill(seat)});
    view.tiles.traverse(tile=>{ if (tile.userData.id!==undefined) assert.ok(tile.scale.x>0,`${height}px high`); });
  }
});

test('phone hand slots stay put for a drawn tile, stay on screen with four kongs, and rise when picked', t => {
  const {view,resize}=phoneView(t);
  const kong=type=>({type,tiles:[4,4,4,4],from_pid:1});
  const state=(melds,hand,drawn)=>({hand,drawn,blocked_discards:[],
    players:[{melds}],legal_actions:[...hand.map(tile=>({type:'DISCARD',tile,from:'hand'})),
      ...(drawn===null?[]:[{type:'DISCARD',tile:drawn,from:'drawn'}])]});
  const place=(value,selected=null)=>{
    view.phone.handLayer.clear();view.phone.ownMelds.clear();view.handObjects=[];
    placePhoneHand(view,value,selected,[0,1,2,3]);
    return view.hitBoxes();
  };
  for (const size of PHONES) {
    resize(...size);
    const {frame}=view.phone;
    const full=Array.from({length:16},(_,i)=>i);
    const waiting=place(state([],full,null)),drawn=place(state([],full,20));
    assert.equal(drawn.length,17);
    assert.deepEqual(drawn.slice(0,16).map(box=>box.left),waiting.map(box=>box.left));
    for (const boxes of [drawn,place(state(['ANGANG','GANG','KAKAN','ANGANG'].map(kong),[1,2,3,9],8))]) {
      for (const [index,box] of boxes.entries()) {
        assert.ok(box.left>=0&&box.left+box.width<=size[0]&&box.top+box.height===size[1]);
        if (index) assert.ok(box.left>=boxes[index-1].left+boxes[index-1].width-1e-6,
          'neighbouring tap areas never overlap');
      }
    }
    // Own melds lie flat inside their slots, between the frame edge and the hand, on the screen.
    view.phone.meldScene.updateMatrixWorld(true);
    const [firstHandTile]=view.hitBoxes();
    let end=frame.left;
    for (const meld of view.phone.ownMelds.children) {
      assert.equal(meld.children.length,4);
      assert.ok(meld.children[3].position.y>meld.children[0].position.y+.4,'the fourth tile lies on top');
      const centres=meld.children.map(tile=>tile.getWorldPosition(new THREE.Vector3()));
      const half=meld.scale.x/2;
      assert.ok(centres[0].x-half>=end-.01,'melds do not overlap');
      end=centres[2].x+half;
      for (const {y} of centres) assert.ok(y-half*1.4>0&&y+half*1.4<size[1]-frame.handTop+half,'on screen');
    }
    assert.equal(view.phone.ownMelds.children.length,4);
    assert.ok(end<firstHandTile.left,'the hand starts after the last meld');
    const picked=place(state([],full,20),{tile:5,from:'hand',index:5});
    assert.ok(picked[5].top<drawn[5].top);
    assert.equal(picked[6].top,drawn[6].top);
  }
});

test('every phone frame draws the table, the hand and the own melds', t => {
  const {view,resize}=phoneView(t);
  resize(...PHONES[0]);
  const drawn=[];
  view.renderer={autoClear:true,clearDepth() {},render:scene=>drawn.push(scene)};
  view.render();
  assert.deepEqual(drawn.map(scene=>scene.uuid),
    [view.scene,view.phone.scene,view.phone.meldScene].map(scene=>scene.uuid));
});

test('phone rivers shrink extra rows into their reserved depth without hiding a discard', t => {
  const {view,resize}=phoneView(t);
  const depth=(pid,count)=>{
    view.tiles.clear();
    view.addRiver(pid,Array(count).fill(1),{pid,tile:1});
    const tiles=view.tiles.children[0].children;
    assert.equal(tiles.length,count);
    assert.equal(new Set(tiles.map(tile=>`${tile.position.x}:${tile.position.z}`)).size,count);
    const last=tiles.at(-1);
    return last.position.z+.7*last.scale.z;
  };
  for (const size of [PHONES[0],PHONES[1]]) {
    resize(...size);
    const side=3*PHONE.side.columns;
    for (const [pid,limit] of [[0,20],[1,side],[2,20],[3,side]]) for (const count of [limit+1,30]) assert.ok(depth(pid,count)<=depth(pid,limit)+1e-6);
  }
});

test('standing backs stay on screen and clear of the melds beside them', t => {
  const {view,resize}=phoneView(t);
  view.makeTile=(id,standing)=>{
    const tile=new THREE.Group();
    tile.add(new THREE.Mesh(new THREE.BoxGeometry(...(standing?[1,1.4,.42]:[1,.42,1.4]))));
    tile.position.y=standing?.705:.235; tile.userData={id,standing};
    return tile;
  };
  view.addMeld=(pid,meld,group,x,z)=>meld.tiles.forEach((id,i)=>{
    const tile=view.makeTile(id,false); tile.position.x=x+i*1.045; tile.position.z=z; group.add(tile);});
  for (const size of PHONES) for (let melds=0;melds<=4;melds++) {
    resize(...size);
    const [width,height,left]=size;
    const player={count:17-3*melds,has_drawn:true,flowers:[],
      melds:Array(melds).fill({type:'PONG',tiles:[1,1,1]})};
    for (const pid of [1,2,3]) {
      view.tiles.clear();
      placePhoneSeat(view,pid,{rivers:[[],[],[],[]],players:Array(4).fill(player)});
      view.tiles.updateMatrixWorld(true);
      const backs=[],open=[];
      view.tiles.traverse(node=>{ if (node.userData.id!==undefined)
        (node.userData.standing?backs:open).push(new THREE.Box3().setFromObject(node)); });
      assert.equal(backs.length,player.count);
      const label=`${size}, seat ${pid}, ${melds} melds`;
      for (const {min,max} of backs) {
        for (const x of [min.x,max.x]) for (const y of [min.y,max.y]) for (const z of [min.z,max.z]) {
          const at=view.project([x,y,z]);
          assert.ok(at.x>=left*.8&&at.x<=width-left*.8&&at.y>=0&&at.y<=height,`on screen: ${label}`);
        }
        for (const other of open) assert.ok(!new THREE.Box3(min,max).expandByScalar(-.01)
          .intersectsBox(other),`melds: ${label}`);
      }
      // Side backs lean over the melds on screen, so the felt between them needs a visible strip.
      if (pid!==2) for (const back of backs) for (const other of open) {
        assert.ok(Math.max(back.min.x-other.max.x,other.min.x-back.max.x)>.3,`gap: ${label}`);
      }
    }
  }
});

test('side rows keep every meld inside their length and below the boxes at the top', t => {
  const {view,resize}=phoneView(t);
  const melds=Array(4).fill({type:'PONG',tiles:[4,4,4],from_pid:0});
  const state={rivers:[[],[],[],[]],players:[1,2,3,4].map(()=>({melds,flowers:[],count:5}))};
  for (const size of PHONES) {
    resize(...size);
    for (const pid of [1,3]) {
      view.tiles.clear();
      placePhoneSeat(view,pid,state);
      view.tiles.updateMatrixWorld(true);
      const spots=[];
      view.tiles.traverse(tile=>{
        if (tile.userData.id==null) return;
        const at=tile.getWorldPosition(new THREE.Vector3());
        spots.push(`${at.x.toFixed(2)}:${at.z.toFixed(2)}`);
        assert.ok(at.z<=PHONE.side.near&&at.z>=view.phone.rowFar);
        assert.ok(Math.abs(at.x)<=PHONE.side.x+.01);
        assert.ok(view.project(at).y>40*view.phone.frame.scale);
      });
      assert.equal(new Set(spots).size,12);
    }
  }
});

test('leaving the phone layout restores the full-size table centre', t => {
  const {view,resize}=phoneView(t);
  resize(...PHONES[0]);
  assert.notEqual(view.compass.scale.x,1);
  view.container.desktop=true;
  resize(1440,900);
  assert.equal(view.phone,null);
  assert.equal(view.compass.scale.x,1);
  assert.equal(view.safeFrame,null);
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

function compassView(t) {
  const prints = [];
  const context = () => {
    const ctx = {prints:[], blocks:[], at:null, scale() {}, save() {}, restore() {}, beginPath() {},
      arc() {}, rotate() {},
      translate(x, y) { this.spot = [x, y]; this.at = Math.abs(x) > Math.abs(y) ? [Math.sign(x),0] : [0,Math.sign(y)]; },
      fill() { this.blocks.push({color:this.fillStyle, at:this.box}); },
      roundRect(x, y, w, h) {
        const [cx, cy] = [x+w/2, y+h/2];
        this.box = Math.abs(cx) > Math.abs(cy) ? [Math.sign(cx),0] : [0,Math.sign(cy)];
      },
      measureText:() => ({actualBoundingBoxAscent:1, actualBoundingBoxDescent:0}),
      clearRect() { this.prints.length = this.blocks.length = 0; },
      fillText(value) { this.prints.push({value, color:this.fillStyle, at:this.at, spot:this.spot}); }};
    prints.push(ctx);
    return ctx;
  };
  const original = globalThis.document;
  globalThis.document = {createElement:() => ({getContext:context})};
  t.after(() => { globalThis.document = original; });
  const view = Object.create(MahjongTableView.prototype);
  Object.assign(view, {renderer:{capabilities:{getMaxAnisotropy:() => 1}}, handObjects:[],
    ivory:new THREE.MeshBasicMaterial(), jade:new THREE.MeshBasicMaterial(), faceMaterials:new Map(),
    bodyGeometry:new THREE.BoxGeometry(1,1.4,.34), backGeometry:new THREE.BoxGeometry(1,1.4,.12)});
  view.compass = view.makeCompass();
  return {view, face:prints[0], count:prints[1]};
}

test('compass prints every seat wind and whose turn it is', t => {
  const {view, face, count} = compassView(t);
  const state = {seating_order:[2,3,0,1], seat_winds:['W','N','E','S'], dealer:3,
    remaining:28, actor:0, done:false, quan_feng:'E', opener:2};
  const values = () => face.prints.map(print => print.value);
  const lit = () => face.prints.filter(print => print.color === '#102d29').map(print => print.value);
  const sides = [[0,1],[1,0],[0,-1],[-1,0]]; // below, right, above, left: the seats around the table
  for (let actor = 0; actor < 4; actor++) {
    state.actor = actor;
    view.updateIndicator(state);
    assert.deepEqual(values(), ['西','北','東','南']);
    assert.deepEqual(lit(), [['西','北','東','南'][actor]]);
    // Bands follow the base plate, own seat first: full colour to act, a pale tint of it otherwise.
    assert.deepEqual(face.blocks.slice(1,5).map(block => block.at), sides);
    assert.deepEqual(face.blocks.slice(1,5).map(block => block.color),
      ['#76cbd8','#b9a0e6','#efbd62','#ed8690'].map((color, seat) => seat === actor ? color : color+'59'));
    assert.deepEqual(face.prints.slice(0,4).map(print => print.at), sides);
    assert.deepEqual(count.prints.map(print => print.value), ['28']);
  }
  for (const change of [{opener:0}, {dealer:0}, {opener:null}]) {
    view.updateIndicator({...state, ...change});
    assert.deepEqual(values(), ['西','北','東','南'], 'the seats stay put from hand to hand');
  }
  view.updateIndicator({...state, seating_order:[0,2,1,3], seat_winds:['E','W','S','N']});
  assert.deepEqual(values(), ['東','南','西','北'], 'the plate follows a drawn seating order');
  for (const change of [{done:true}, {phase:'REACTION'}, {actor:null}]) {
    view.updateIndicator({...state, ...change});
    assert.deepEqual(lit(), [], 'no side is lit while nobody is to act');
  }
  assert.equal(view.wallMark.visible, true);
  for (const before of [null, {...state, waiting:true, actor:null, seat_winds:[null,null,null,null], opener:null}]) {
    view.updateIndicator(before);
    assert.deepEqual(values(), [], 'nothing to name before seats are drawn');
    assert.equal(new Set(face.blocks.slice(1,5).map(block => block.color)).size, 1, 'and no seat colour');
    assert.equal(view.wallMark.visible, false);
  }
});

const SEATED = {seating_order:[0,1,2,3], dealer:0, opener:0, remaining:43, actor:0, quan_feng:'E',
  seat_winds:['E','S','W','N']};
const shown = group => group.children.filter(die => die.visible);

test('the dealer dice count the hands dealt in a row, inside the dealer side', t => {
  const {view} = compassView(t);
  const inside = [box => box.min.z > .7, box => box.min.x > 1.2, box => box.max.z < -.7, box => box.max.x < -1.2];
  for (let dealer = 0; dealer < 4; dealer++) {
    for (const [streak, pips] of [[0,[1]], [1,[2]], [5,[6]], [6,[6,1]], [7,[6,2]], [12,[6,6,1]], [0,[1]]]) {
      view.updateIndicator({...SEATED, dealer, dealer_streak:streak});
      const dice = shown(view.dealerDice);
      assert.deepEqual(dice.map(die => die.userData.values.top), pips);
      view.compass.updateMatrixWorld(true);
      const boxes = dice.map(die => new THREE.Box3().setFromObject(die));
      boxes.forEach((box, i) => {
        assert.ok(inside[dealer](box), `dealer ${dealer}, streak ${streak}: die ${i} leaves its side`);
        assert.ok(Math.max(Math.abs(box.min.x),Math.abs(box.max.x)) < 2.15
          && Math.max(Math.abs(box.min.z),Math.abs(box.max.z)) < 1.65, 'dice stay on the plate');
        // One stack: every die rests on the one below, or on the plate.
        assert.ok(Math.abs(box.min.y-(i ? boxes[i-1].max.y : .3)) < .005, 'dice neither sink in nor float');
        const [turn, below] = [dice[i], dice[i-1]].map(die => die?.rotation.y);
        assert.ok(Math.abs(turn) < Math.PI/4 && turn !== below, 'every die is turned its own way');
      });
    }
  }
  view.updateIndicator({...SEATED, waiting:true, dealer:null});
  assert.equal(shown(view.dealerDice).length, 0);
  assert.equal(view.roundDie.visible, false);
});

test('the four winds sit on the centre lines of the plate, whoever deals', t => {
  const {view, face} = compassView(t);
  for (let dealer = 0; dealer < 4; dealer++) {
    view.updateIndicator({...SEATED, dealer, dealer_streak:7});
    const [below, right, above, left] = face.prints.map(print => print.spot);
    assert.deepEqual([below[0],above[0],right[1],left[1]], [0,0,0,0]);
    assert.equal(below[1], -above[1]);
    assert.equal(right[0], -left[0]);
  }
});

test('the middle shows the three rolled dice only when the state has them', t => {
  const {view} = compassView(t);
  view.updateIndicator({...SEATED, dice:[3,5,2]});
  assert.deepEqual(shown(view.rolledDice).map(die => die.userData.values.top), [3,5,2]);
  for (const dice of [undefined, null, [], [3,5], [3,5,7]]) {
    view.updateIndicator({...SEATED, dice});
    assert.equal(shown(view.rolledDice).length, 0);
  }
});

test('the round-wind die shows the round on top and the other winds on the sides that show', t => {
  const {view} = compassView(t);
  const winds = ['E','S','W','N'], ids = {E:27, S:28, W:29, N:30};
  view.dieWind = wind => ({wind, tile:ids[wind]});
  winds.forEach((quan_feng, i) => {
    view.updateIndicator({...SEATED, quan_feng});
    const {top, front, right, left, back} = view.roundDie.userData.faces;
    assert.deepEqual([top,front,right,left].map(mesh => mesh.material.wind),
      [0,1,2,3].map(step => winds[(i+step)%4]));
    assert.ok(top.visible && front.visible && !back.visible);
  });
});

test('the compass still draws where the canvas has no rounded rectangles', t => {
  const {view, face} = compassView(t);
  let squares = 0;
  Object.assign(face, {roundRect:undefined, rect() { squares++; }});
  view.updateIndicator(SEATED);
  assert.ok(squares >= 5);
});

test('every die is marked like a real one on the sides that show', () => {
  const normals = {top:[0,1,0], front:[0,0,1], right:[1,0,0], back:[0,0,-1], left:[-1,0,0]};
  for (let top = 1; top <= 6; top++) {
    const faces = dieFaces(top), at = {[7-top]:[0,-1,0]};
    for (const [side, value] of Object.entries(faces)) at[value] = normals[side];
    assert.equal(faces.top, top);
    assert.deepEqual(Object.keys(at), ['1','2','3','4','5','6'], `${top}: no number twice`);
    assert.equal(faces.front+faces.back, 7);
    assert.equal(faces.left+faces.right, 7);
    const turn = new THREE.Vector3(...at[1]).cross(new THREE.Vector3(...at[2])).dot(new THREE.Vector3(...at[3]));
    assert.equal(turn, -1, `${top}: 1, 2 and 3 run clockwise around their corner`);
  }
});

test('the wall tiles lie on the opener side of the count and open to its left', t => {
  const {view} = compassView(t);
  const toward = [[0,1],[1,0],[0,-1],[-1,0]], left = [[-1,0],[0,1],[1,0],[0,-1]];
  const number = view.wallMark.children[1].position.clone();
  for (let opener = 0; opener < 4; opener++) {
    view.updateIndicator({...SEATED, opener});
    view.compass.updateMatrixWorld(true);
    const at = view.wallTiles.position, along = ([x, z], v) => x*v.x+z*v.z;
    assert.ok(along(toward[opener],at.clone().sub(number)) > .7);
    assert.deepEqual(view.wallMark.children[1].position, number, 'the number never moves');
    const [low, , single] = view.wallTiles.children.map(tile => tile.getWorldPosition(new THREE.Vector3()));
    assert.ok(along(left[opener],single.clone().sub(low)) > .35);
  }
  view.updateIndicator({...SEATED, opener:null});
  assert.equal(view.wallTiles.visible, false, 'an unknown opener leaves only the count');
  assert.equal(view.wallMark.visible, true);
});

test('nothing standing on the table hides the wall count', t => {
  const {view} = compassView(t);
  for (let opener = 0; opener < 4; opener++) {
    view.updateIndicator({...SEATED, opener});
    view.compass.updateMatrixWorld(true);
    const number = view.wallMark.children[1].position; // digits: about .8 wide and .6 deep
    for (const slope of [42/24, 1/Math.tan(PHONE.elevation)]) { // desktop and phone cameras
      for (const tile of view.wallTiles.children) {
        const box = new THREE.Box3().setFromObject(tile);
        const hides = box.min.x < number.x+.4 && box.max.x > number.x-.4
          && box.min.z-box.max.y*slope < number.z+.3 && box.max.z > number.z-.3;
        assert.ok(!hides, `opener ${opener}: a wall tile stands in front of the count`);
      }
    }
  }
});

test('the own river does not hide the wall tiles on a phone', t => {
  const {view} = compassView(t);
  view.updateIndicator({...SEATED, opener:0});
  view.scaleCenter(PHONE.center);
  view.compass.updateMatrixWorld(true);
  const front = Math.max(...view.wallTiles.children.map(tile => new THREE.Box3().setFromObject(tile).max.z));
  const river = {back:PHONE.river.near-.7, height:.46}; // one lying tile of the nearest row
  assert.ok(front < river.back-river.height/Math.tan(PHONE.elevation));
});

test('compass and wall count clear every full or overflowing river', t => {
  const {view} = compassView(t);
  for (let opener = 0; opener < 4; opener++) {
    view.updateIndicator({...SEATED, opener});
    view.compass.updateMatrixWorld(true);
    const box = part => new THREE.Box3().setFromObject(part);
    const plate = box(view.compass.children[1]);
    const parts = [plate, box(view.roundDie), ...view.wallTiles.children.map(box)];
    assert.ok(parts.slice(2).every(tile => !tile.intersectsBox(plate)), 'the wall tiles stand clear of the plate');
    for (const riverCount of [18, 24, 30, 64]) {
      for (const meldCount of [0, 5]) {
        for (const tile of layout(meldCount, 3, -1, riverCount, true)) {
          for (const part of parts) assert.ok(!tile.box.intersectsBox(part),
            `opener ${opener}, ${riverCount} discards: seat ${tile.pid} tile hits the compass`);
        }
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

test('home tiles and dice stay beside the buttons and leave when a table opens', () => {
  for (const [width, height, safeFrame] of [[1280,720], [844,390,{left:47,right:797}], [667,375,{left:8,right:659}],
    [568,320,{left:8,right:560}]]) {
    const view = Object.create(MahjongTableView.prototype), material = new THREE.MeshBasicMaterial();
    const camera = new THREE.PerspectiveCamera(30,width/height,.1,180);
    camera.position.set(0,24,42); camera.lookAt(0,0,.2); camera.updateMatrixWorld();
    const box = new THREE.BoxGeometry(1,1.4,.42);
    Object.assign(view, {width, height, safeFrame, camera, scene:new THREE.Scene(), render() {},
      phone:safeFrame, compass:{visible:true}, bodyGeometry:box, backGeometry:box, ivory:material, jade:material,
      faceMaterials:new Map()});
    view.dressHome();
    assert.equal(view.compass.visible,false);
    const sides = view.home.map(group => {
      const {min, max} = new THREE.Box3().setFromObject(group);
      const xs = [min.x,max.x].flatMap(x => [min.z,max.z].map(z => view.project([x,0,z]).x));
      return [Math.min(...xs),Math.max(...xs)];
    });
    const label = `${width}: ${sides.map(side => side.map(Math.round))}`;
    assert.ok(sides[0][0] >= (safeFrame?.left ?? 0) && sides[0][1] <= width/2-130,label);
    assert.ok(sides[1][0] >= width/2+130 && sides[1][1] <= (safeFrame?.right ?? width),label);
    const groups = view.home;
    view.clearHome();
    assert.ok(groups.every(group => !group.parent));
    assert.equal(view.compass.visible,!safeFrame);
  }
});
