/* Synthetic map and interactions; no host APIs, storage or campaign data. */
window.createExampleScene = function (canvas, onZoom) {
  const ctx = canvas.getContext('2d');
  const tile = 48, worldWidth = 1824, worldHeight = 1248;
  const texture = document.createElement('canvas');
  texture.width = worldWidth; texture.height = worldHeight;
  const paint = texture.getContext('2d');
  const state = { x: 0, y: 0, scale: 1, width: 0, height: 0, tool: 'select', grid: true, fog: false, darkness: 0, lightsOn: true, images: [], layer: 'game', strokes: [], lights: [], walls: [], effects: [], doors: [], selected: null };
  const tokens = [
    { name: 'Lia', x: 840, y: 650, color: '#8caa96', initial: 'L' },
    { name: 'Doran', x: 895, y: 710, color: '#b8a277', initial: 'D' },
    { name: 'Mira', x: 790, y: 715, color: '#8c9aaf', initial: 'M' },
    { name: 'Kael', x: 845, y: 770, color: '#af8b7d', initial: 'K' }
  ];
  let gesture = null, frame = 0, firstResize = true;
  function hash(x, y) { const n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return n - Math.floor(n); }
  function buildMap(variant = 0) {
    const cells = new Set();
    const rooms = variant === 1
      ? [[10,5,18,15],[4,9,6,6],[28,9,6,6],[16,20,6,5]]
      : [[12,9,13,9],[15,1,7,6],[15,20,7,5],[2,10,7,6],[28,8,8,8],[3,2,7,5],[17,7,3,2],[17,18,3,2],[9,12,3,2],[25,11,3,2],[6,7,2,3]];
    rooms.forEach(([x,y,w,h]) => { for (let a=x;a<x+w;a++) for (let b=y;b<y+h;b++) cells.add(`${a},${b}`); });
    paint.fillStyle = '#20291e'; paint.fillRect(0,0,worldWidth,worldHeight);
    for(let y=0;y<26;y++) for(let x=0;x<38;x++) {
      const v=hash(x,y);
      paint.fillStyle=`rgba(104,112,70,${v*.065})`; paint.fillRect(x*tile,y*tile,tile,tile);
      if (!cells.has(`${x},${y}`)) {
        for(let n=0;n<4;n++) {
          const px=(x+hash(x+n,y))*tile, py=(y+hash(x,y+n+9))*tile;
          paint.strokeStyle='#5c65421d'; paint.lineWidth=1;
          paint.beginPath(); paint.moveTo(px,py); paint.lineTo(px+2,py-6); paint.stroke();
        }
        continue;
      }
      paint.fillStyle=`hsl(35 9% ${28+v*9}%)`; paint.fillRect(x*tile,y*tile,tile,tile);
      paint.strokeStyle='#25251f'; paint.lineWidth=1.5; paint.strokeRect(x*tile+1,y*tile+1,tile-2,tile-2);
      paint.strokeStyle='#d4c7a515'; paint.strokeRect(x*tile+3,y*tile+3,tile-6,tile-6);
      for (let n=0;n<10;n++) {
        paint.fillStyle = n%2 ? '#d9d0b00b' : '#17181316';
        paint.fillRect(x*tile+hash(x+n,y)*44,y*tile+hash(x,y+n)*44,3+hash(n,x)*8,1);
      }
      if(v>.7) {
        paint.strokeStyle='#1c211944'; paint.beginPath(); paint.moveTo(x*tile+7,y*tile+1); paint.lineTo(x*tile+12,y*tile+12); paint.lineTo(x*tile+9,y*tile+20); paint.stroke();
      }
    }
    for(const key of cells) {
      const [x,y]=key.split(',').map(Number);
      [[0,-1,0,0,48,0],[1,0,48,0,48,48],[0,1,0,48,48,48],[-1,0,0,0,0,48]].forEach(([dx,dy,a,b,c,d])=>{
        if(cells.has(`${x+dx},${y+dy}`))return;
        const x1=x*tile+a,y1=y*tile+b,x2=x*tile+c,y2=y*tile+d;
        paint.beginPath(); paint.moveTo(x1,y1); paint.lineTo(x2,y2); paint.strokeStyle='#080c09'; paint.lineWidth=17; paint.stroke();
        paint.strokeStyle='#43473b'; paint.lineWidth=10; paint.stroke();
        paint.strokeStyle='#6b6b564d'; paint.lineWidth=2; paint.stroke();
        for(let i=0;i<3;i++) {
          const p=i/3; const px=x1+(x2-x1)*p,py=y1+(y2-y1)*p;
          paint.beginPath(); paint.moveTo(px+(dx? -5:0),py+(dy?-5:0)); paint.lineTo(px+(dx?5:0),py+(dy?5:0)); paint.strokeStyle='#161d15'; paint.stroke();
        }
      });
    }
    // Furnishings are drawn overhead using only synthetic geometry.
    function stone(x,y,w,h) {
      paint.fillStyle='#121611'; paint.fillRect(x-4,y-2,w+8,h+10);
      paint.fillStyle='#55584b'; paint.fillRect(x,y,w,h);
      paint.strokeStyle='#898675'; paint.lineWidth=2; paint.strokeRect(x+3,y+3,w-6,h-6);
      paint.strokeStyle='#2f342b'; paint.strokeRect(x+9,y+9,w-18,h-18);
    }
    stone(785,520,140,72); stone(800,110,135,66);
    [[620,490],[1110,490],[620,780],[1110,780]].forEach(([x,y])=>{
      paint.fillStyle='#131810';paint.beginPath();paint.arc(x+2,y+3,19,0,Math.PI*2);paint.fill();
      paint.fillStyle='#686c59';paint.beginPath();paint.arc(x,y,16,0,Math.PI*2);paint.fill();
      paint.strokeStyle='#96958055';paint.lineWidth=2;paint.stroke();
      paint.fillStyle='#555c4a';paint.fillRect(x-7,y-7,14,14);
    });
    [[175,535],[220,535],[175,580],[1540,630]].forEach(([x,y])=>{
      paint.fillStyle='#4d3d29';paint.strokeStyle='#1d2119';paint.lineWidth=4;paint.beginPath();paint.arc(x,y,16,0,Math.PI*2);paint.fill();paint.stroke();
      paint.strokeStyle='#8b77513d';paint.lineWidth=2;paint.beginPath();paint.moveTo(x-9,y-12);paint.lineTo(x-9,y+12);paint.moveTo(x+9,y-12);paint.lineTo(x+9,y+12);paint.stroke();
    });
    [[1490,425],[1580,425],[1490,460],[1580,460],[215,150],[215,200]].forEach(([x,y])=>{
      paint.fillStyle='#291f19';paint.fillRect(x,y,70,25);paint.fillStyle='#51432f';paint.fillRect(x+2,y+2,66,21);
      for(let n=0;n<10;n++){paint.fillStyle=['#686146','#514538','#454d3b'][n%3];paint.fillRect(x+4+n*6,y+4,4,17);}
    });
    for(let n=0;n<6;n++) { paint.fillStyle=n%2?'#626052':'#41483a';paint.fillRect(784,1080+n*11,136,10); }
    [[605,575],[1158,575],[805,70],[1370,540],[345,595],[760,1050]].forEach(([x,y])=>{
      const glow=paint.createRadialGradient(x,y,0,x,y,145);glow.addColorStop(0,'#d9a4574d');glow.addColorStop(.3,'#bf8b3430');glow.addColorStop(1,'#b0792000');paint.fillStyle=glow;paint.fillRect(x-145,y-145,290,290);
      paint.fillStyle='#e3b864';paint.beginPath();paint.arc(x,y,3,0,Math.PI*2);paint.fill();
    });
    state.doors=[{x:888,y:432,open:false},{x:480,y:624,open:true},{x:1272,y:576,open:false},{x:888,y:912,open:false}];
    redraw();
  }
  function redraw() { if(!frame) frame=requestAnimationFrame(render); }
  function line(points,color,width) {
    if(points.length<2)return;ctx.beginPath();points.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));ctx.strokeStyle=color;ctx.lineWidth=width;ctx.lineCap='round';ctx.stroke();
  }
  function render() {
    frame=0;const dpr=Math.min(devicePixelRatio||1,2);ctx.setTransform(dpr,0,0,dpr,0,0);ctx.fillStyle='#1c241b';ctx.fillRect(0,0,state.width,state.height);
    ctx.translate(state.x,state.y);ctx.scale(state.scale,state.scale);ctx.drawImage(texture,0,0);
    if(state.grid){
      ctx.beginPath();for(let x=0;x<=worldWidth;x+=tile){ctx.moveTo(x,0);ctx.lineTo(x,worldHeight);}for(let y=0;y<=worldHeight;y+=tile){ctx.moveTo(0,y);ctx.lineTo(worldWidth,y);}ctx.strokeStyle='#d2d3b217';ctx.lineWidth=.6/state.scale;ctx.stroke();
    }
    state.images.forEach(item=>ctx.drawImage(item.image,item.x,item.y,item.width,item.height));
    state.strokes.forEach(s=>line(s,'#c6b36b',2/state.scale));state.walls.forEach(s=>line(s,'#91acae',3/state.scale));
    if(!state.lightsOn){ctx.fillStyle=`rgba(0,0,0,${state.darkness})`;ctx.fillRect(0,0,worldWidth,worldHeight);}
    if(state.lightsOn)state.lights.forEach(p=>{ const g=ctx.createRadialGradient(p.x,p.y,0,p.x,p.y,180);g.addColorStop(0,'#edc67165');g.addColorStop(1,'#ebc25e00');ctx.fillStyle=g;ctx.fillRect(p.x-180,p.y-180,360,360); });
    state.effects.forEach(p=>{ctx.strokeStyle='#7ea89799';ctx.lineWidth=2;ctx.beginPath();ctx.arc(p.x,p.y,56,0,Math.PI*2);ctx.stroke();});
    state.doors.forEach(p=>{
      ctx.save();ctx.translate(p.x,p.y);ctx.scale(1/state.scale,1/state.scale);
      ctx.fillStyle='#10151be8';ctx.fillRect(-11,-11,22,22);ctx.strokeStyle=p.open?'#80b99a':'#dfb96f';ctx.lineWidth=1.4;
      ctx.beginPath();ctx.moveTo(-8,8);ctx.lineTo(8,8);ctx.moveTo(-5,8);ctx.lineTo(-5,-8);ctx.lineTo(p.open?2:5,p.open?-10:-8);ctx.lineTo(p.open?2:5,8);ctx.stroke();ctx.fillStyle=ctx.strokeStyle;ctx.fillRect(p.open?-1:2,0,1.5,1.5);ctx.restore();
    });
    for(const token of tokens){
      ctx.fillStyle='#0c1112';ctx.beginPath();ctx.arc(token.x,token.y,22,0,Math.PI*2);ctx.fill();
      ctx.fillStyle='#27302d';ctx.beginPath();ctx.arc(token.x,token.y,19,0,Math.PI*2);ctx.fill();ctx.strokeStyle=token===state.selected?'#e0b66b':token.color;ctx.lineWidth=token===state.selected?3:1.5;ctx.stroke();
      ctx.fillStyle=token.color;ctx.font='600 17px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(token.initial,token.x,token.y);
      if(token===state.selected){ctx.fillStyle='#10151bee';ctx.fillRect(token.x-28,token.y+27,56,23);ctx.fillStyle='#e3dccb';ctx.font='12px system-ui';ctx.fillText(token.name,token.x,token.y+39);}
    }
    if(state.fog){ctx.fillStyle='#080d0bd9';ctx.fillRect(0,0,worldWidth,390);ctx.fillRect(1330,0,worldWidth-1330,worldHeight);}
    if(gesture?.points){
      const points=gesture.points;line(points,gesture.tool==='measure'?'#e1c18a':'#c6b36b',2/state.scale);
      if(gesture.tool==='measure'&&points.length>1){
        const p=points[points.length-1],a=points[0];const distance=(Math.hypot(p.x-a.x,p.y-a.y)/tile*1.5).toFixed(1)+' m';
        ctx.save();ctx.translate(p.x,p.y);ctx.scale(1/state.scale,1/state.scale);ctx.fillStyle='#10151be8';ctx.fillRect(9,-29,76,23);ctx.fillStyle='#e5d4b3';ctx.font='12px system-ui';ctx.textAlign='center';ctx.fillText(distance,47,-17);ctx.restore();
      }
    }
  }
  function fit(){state.scale=Math.min(state.width/worldWidth,state.height/worldHeight)*.94;state.x=(state.width-worldWidth*state.scale)/2;state.y=(state.height-worldHeight*state.scale)/2;onZoom(state.scale);redraw();}
  function zoom(factor,point={x:state.width/2,y:state.height/2}){const old=state.scale;state.scale=Math.max(.1,Math.min(3.2,old*factor));state.x=point.x-(point.x-state.x)/old*state.scale;state.y=point.y-(point.y-state.y)/old*state.scale;onZoom(state.scale);redraw();}
  function local(e){const r=canvas.getBoundingClientRect();return{x:e.clientX-r.left,y:e.clientY-r.top};}
  function world(e){const p=local(e);return{x:(p.x-state.x)/state.scale,y:(p.y-state.y)/state.scale};}
  const life=new AbortController(); const listen=(name,handler,options={})=>canvas.addEventListener(name,handler,{...options,signal:life.signal});
  listen('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?1.12:1/1.12,local(e));},{passive:false});
  listen('contextmenu',e=>e.preventDefault());
  listen('pointerdown',e=>{
    canvas.focus();const p=world(e);canvas.setPointerCapture(e.pointerId);
    if(e.button===2||e.button===1){gesture={pan:local(e),x:state.x,y:state.y};return;}
    const door=state.doors.find(d=>Math.hypot(d.x-p.x,d.y-p.y)<15/state.scale);
    if(door&&state.tool==='select'){door.open=!door.open;redraw();return;}
    if(['draw','measure','wall','door'].includes(state.tool)){gesture={tool:state.tool,points:[p,p]};redraw();return;}
    if(state.tool==='light'){state.lights.push(p);redraw();return;}
    if(state.tool==='particle'){state.effects.push(p);redraw();return;}
    const token=tokens.find(t=>Math.hypot(t.x-p.x,t.y-p.y)<25);
    state.selected=token||null;
    gesture=token?{token,offset:{x:token.x-p.x,y:token.y-p.y}}:{pan:local(e),x:state.x,y:state.y};redraw();
  });
  listen('pointermove',e=>{
    if(!gesture)return;
    const p=world(e);
    if(gesture.pan){const q=local(e);state.x=gesture.x+q.x-gesture.pan.x;state.y=gesture.y+q.y-gesture.pan.y;}
    if(gesture.token){gesture.token.x=p.x+gesture.offset.x;gesture.token.y=p.y+gesture.offset.y;}
    if(gesture.points){if(gesture.tool==='draw')gesture.points.push(p);else gesture.points[1]=p;}
    redraw();
  });
  function finish(cancelled=false){
    if(!cancelled&&gesture?.points){
      if(gesture.tool==='draw')state.strokes.push(gesture.points);
      if(gesture.tool==='wall')state.walls.push(gesture.points);
      if(gesture.tool==='door'){const[a,b]=gesture.points;state.doors.push({x:(a.x+b.x)/2,y:(a.y+b.y)/2,open:false});}
    }
    gesture=null;redraw();
  }
  listen('pointerup',()=>finish());listen('pointercancel',()=>finish(true));listen('lostpointercapture',()=>finish(true));
  listen('keydown',e=>{
    if(e.key==='Escape'){finish(true);state.selected=null;redraw();}
    if(state.selected&&['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){
      e.preventDefault();state.selected.x+=e.key==='ArrowLeft'?-tile:e.key==='ArrowRight'?tile:0;state.selected.y+=e.key==='ArrowUp'?-tile:e.key==='ArrowDown'?tile:0;redraw();
    }
  });
  const observer=new ResizeObserver(()=>{
    const {width,height}=canvas.getBoundingClientRect();
    state.x+=(width-state.width)/2;state.y+=(height-state.height)/2;state.width=width;state.height=height;
    const dpr=Math.min(devicePixelRatio||1,2);canvas.width=Math.round(width*dpr);canvas.height=Math.round(height*dpr);
    if(firstResize){firstResize=false;fit();}else redraw();
  });observer.observe(canvas);buildMap();
  return {state,tokens,fit,zoom,redraw,
    setTool(tool){state.tool=tool;canvas.dataset.tool=tool;},
    setScene(index){state.strokes=[];state.walls=[];state.lights=[];state.effects=[];state.images=[];buildMap(index);fit();},
    addImage(image){const width=Math.min(360,image.naturalWidth),height=width*image.naturalHeight/image.naturalWidth;state.images.push({image,width,height,x:(state.width/2-state.x)/state.scale-width/2,y:(state.height/2-state.y)/state.scale-height/2});redraw();},
    focusToken(index){state.selected=tokens[index];state.scale=Math.max(1,state.scale);state.x=state.width/2-tokens[index].x*state.scale;state.y=state.height/2-tokens[index].y*state.scale;onZoom(state.scale);redraw();},
    destroy(){life.abort();observer.disconnect();cancelAnimationFrame(frame);}
  };
};
