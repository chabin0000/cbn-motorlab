import * as THREE from 'three';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

const metal = (color, roughness=.3, metalness=.8) => new THREE.MeshStandardMaterial({color,roughness,metalness});
function cylinder(radius,length,mat,x=0,segments=64){
  const m=new THREE.Mesh(new THREE.CylinderGeometry(radius,radius,length,segments),mat);
  m.rotation.z=-Math.PI/2;m.position.x=x;m.castShadow=true;m.receiveShadow=true;return m;
}
function sector(outer,inner,length,start,end,mat){
  const sh=new THREE.Shape();sh.absarc(0,0,outer,start,end,false);
  sh.lineTo(inner*Math.cos(end),inner*Math.sin(end));sh.absarc(0,0,inner,end,start,true);sh.closePath();
  const g=new THREE.ExtrudeGeometry(sh,{depth:length,bevelEnabled:false,curveSegments:64});
  g.translate(0,0,-length/2);g.rotateY(Math.PI/2);
  const m=new THREE.Mesh(g,mat);m.castShadow=true;m.receiveShadow=true;return m;
}
function tube(points,r,mat,closed=false){
  const curve=new THREE.CatmullRomCurve3(points.map(p=>new THREE.Vector3(...p)),closed,'centripetal');
  const m=new THREE.Mesh(new THREE.TubeGeometry(curve,64,r,6,closed),mat);m.castShadow=true;return m;
}
function torus(r,thickness,mat,x){const m=new THREE.Mesh(new THREE.TorusGeometry(r,thickness,8,72),mat);m.rotation.y=Math.PI/2;m.position.x=x;return m;}

// Revolved machining profiles give the rims real bevels instead of painted edges.
function turned(profile,mat,x=0){
  const g=new THREE.LatheGeometry(profile.map(([r,y])=>new THREE.Vector2(r,y)),96);
  const m=new THREE.Mesh(g,mat);m.rotation.z=-Math.PI/2;m.position.x=x;m.castShadow=true;m.receiveShadow=true;return m;
}
function brushedTexture(radial=false){
  const c=document.createElement('canvas');c.width=c.height=512;
  const ctx=c.getContext('2d'),img=ctx.createImageData(512,512);
  for(let y=0;y<512;y++)for(let x=0;x<512;x++){
    const r=radial?Math.hypot(x-256,y-256):y;
    const v=128+10*Math.sin(r*2.1)+5*Math.sin(r*5.73)+3*Math.sin(x*17.13+y*31.7);
    const i=(y*512+x)*4;img.data[i]=img.data[i+1]=img.data[i+2]=v;img.data[i+3]=255;
  }
  ctx.putImageData(img,0,0);const t=new THREE.CanvasTexture(c);t.wrapS=t.wrapT=THREE.RepeatWrapping;t.anisotropy=8;return t;
}
function socketScrew(x,y,z,mat,sign=1,size=.065){
  const g=new THREE.Group();g.position.set(x,y,z);
  const body=new THREE.Shape();body.absarc(0,0,size,0,Math.PI*2,false);
  const hole=new THREE.Path();for(let k=0;k<6;k++){const a=-k*Math.PI/3;const u=Math.cos(a)*size*.46,v=Math.sin(a)*size*.46;if(k===0)hole.moveTo(u,v);else hole.lineTo(u,v);}hole.closePath();body.holes.push(hole);
  const geo=new THREE.ExtrudeGeometry(body,{depth:.027,bevelEnabled:true,bevelSegments:2,steps:1,bevelSize:.005,bevelThickness:.004,curveSegments:16});geo.rotateY(sign*Math.PI/2);
  const head=new THREE.Mesh(geo,mat);head.castShadow=true;g.add(head);
  const socket=cylinder(size*.48,.003,new THREE.MeshStandardMaterial({color:0x11171a,roughness:.8}),sign*.004,6);g.add(socket);return g;
}
function ventilatedCap(mat){
  const sh=new THREE.Shape();sh.absarc(0,0,1.055,0,Math.PI*2,false);
  const center=new THREE.Path();center.absarc(0,0,.175,0,Math.PI*2,true);sh.holes.push(center);
  for(let n=0;n<8;n++){
    const a=n*Math.PI/4+.12,b=a+.43,hole=new THREE.Path();
    hole.absarc(0,0,.81,a,b,false);hole.lineTo(.63*Math.cos(b),.63*Math.sin(b));hole.absarc(0,0,.63,b,a,true);hole.closePath();sh.holes.push(hole);
  }
  const geo=new THREE.ExtrudeGeometry(sh,{depth:.11,bevelEnabled:true,bevelSegments:3,bevelSize:.012,bevelThickness:.012,curveSegments:48});geo.translate(0,0,-.055);geo.rotateY(Math.PI/2);
  const m=new THREE.Mesh(geo,mat);m.castShadow=true;m.receiveShadow=true;return m;
}
function fanBlade(mat){
  // A swept, pitched airfoil with closed front/back skins and a rounded tip.
  const vertices=[],indices=[],nr=32,nc=12;
  for(let side=0;side<2;side++)for(let i=0;i<=nr;i++)for(let j=0;j<=nc;j++){
    const t=i/nr,u=j/nc*2-1,r=.25+.87*t;
    const width=.29*Math.pow(Math.max(0,Math.sin(Math.PI*t)),.48);
    const a=.46*t+u*width;
    const x=.36*u*width*(.3+t)+.035*(1-u*u)*Math.sin(Math.PI*t)+(side===0?1:-1)*.013;
    vertices.push(x,r*Math.cos(a),r*Math.sin(a));
  }
  const skin=(nr+1)*(nc+1),idx=(i,j)=>i*(nc+1)+j;
  for(let s=0;s<2;s++)for(let i=0;i<nr;i++)for(let j=0;j<nc;j++){
    const a=s*skin+idx(i,j),b=a+1,c=a+nc+1,d=c+1;
    if(s===0)indices.push(a,c,b,b,c,d);else indices.push(a,b,c,b,d,c);
  }
  const edge=[];for(let j=0;j<=nc;j++)edge.push(idx(0,j));for(let i=1;i<=nr;i++)edge.push(idx(i,nc));for(let j=nc-1;j>=0;j--)edge.push(idx(nr,j));for(let i=nr-1;i>0;i--)edge.push(idx(i,0));
  for(let k=0;k<edge.length;k++){const a=edge[k],b=edge[(k+1)%edge.length];indices.push(a,b,a+skin,b,b+skin,a+skin);}
  const geo=new THREE.BufferGeometry();geo.setAttribute('position',new THREE.Float32BufferAttribute(vertices,3));geo.setIndex(indices);geo.computeVertexNormals();
  const mesh=new THREE.Mesh(geo,mat);mesh.castShadow=true;mesh.receiveShadow=true;return mesh;
}
function nameplate(){
  const c=document.createElement('canvas');c.width=1024;c.height=384;const ctx=c.getContext('2d');
  ctx.fillStyle='#18262c';ctx.fillRect(0,0,1024,384);ctx.strokeStyle='#62757b';ctx.lineWidth=4;ctx.strokeRect(18,18,988,348);
  ctx.fillStyle='#f5f4eb';ctx.font='600 76px Arial';ctx.fillText('DC / MOTOR',60,118);
  ctx.fillStyle='#d7ac73';ctx.font='500 31px Arial';ctx.fillText('PWM CONTROL · BRUSHED DRIVE',62,181);
  ctx.fillStyle='#9eafb3';ctx.font='26px Arial';ctx.fillText('EDUCATIONAL 3D MODEL',62,297);
  for(let i=0;i<35;i++)ctx.fillRect(740+i*5,240,2+(i%2),62-(i%3)*7);
  const texture=new THREE.CanvasTexture(c);texture.colorSpace=THREE.SRGBColorSpace;texture.anisotropy=8;
  const plate=new THREE.Mesh(new THREE.PlaneGeometry(1.38,.52),new THREE.MeshStandardMaterial({map:texture,roughness:.5,metalness:.08}));
  const angle=.53;plate.position.set(-.05,1.092*Math.sin(angle),1.092*Math.cos(angle));plate.rotation.x=-angle;return plate;
}

export class MotorScene{
  constructor(canvas){
    this.renderer=new THREE.WebGLRenderer({canvas,antialias:true,alpha:true,powerPreference:'high-performance'});
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio,2));
    this.renderer.setClearColor(0xffffff,0);this.renderer.shadowMap.enabled=true;
    this.renderer.shadowMap.type=THREE.VSMShadowMap;
    this.renderer.toneMapping=THREE.ACESFilmicToneMapping;this.renderer.toneMappingExposure=1.05;
    this.scene=new THREE.Scene();this.camera=new THREE.PerspectiveCamera(34,1,.1,70);
    this.camera.position.set(5,3,8);this.camera.lookAt(0,0,0);
    const pmrem=new THREE.PMREMGenerator(this.renderer);const room=new RoomEnvironment();
    this.scene.environment=pmrem.fromScene(room,.02).texture;this.scene.environmentIntensity=.85;pmrem.dispose();room.dispose();
    this.scene.add(new THREE.HemisphereLight(0xe8f4ff,0x726452,.65));
    const key=new THREE.DirectionalLight(0xfff4e4,3.2);key.position.set(-3,6,5);key.castShadow=true;
    key.shadow.mapSize.set(2048,2048);Object.assign(key.shadow.camera,{left:-5,right:5,top:4,bottom:-4,near:.1,far:20});
    key.shadow.radius=6;key.shadow.blurSamples=12;
    key.shadow.normalBias=.035;key.shadow.bias=-.0001;this.scene.add(key);
    const rim=new THREE.DirectionalLight(0xc9e0f3,3);rim.position.set(4,2,-4);this.scene.add(rim);
    this.root=new THREE.Group();this.scene.add(this.root);
    const brushed=brushedTexture(),radial=brushedTexture(true);
    this.mats={silver:metal(0xbec7cc,.28,.96),edge:metal(0x59666d,.26,.94),dark:metal(0x253038,.38,.7),
      copper:new THREE.MeshPhysicalMaterial({color:0xb86a30,roughness:.25,metalness:.86,clearcoat:.38,clearcoatRoughness:.2}),gold:metal(0xaf8540,.3,.86),blue:metal(0x425d6e,.43,.5),
      red:metal(0x985142,.43,.5),carbon:metal(0x1a2024,.65,.15),ivory:metal(0xd7d9d5,.35,.1),
      polished:metal(0xdbe4e9,.16,1),cap:metal(0x71828b,.33,.92),rubber:metal(0x12191c,.7,0),
      fan:new THREE.MeshPhysicalMaterial({color:0x18272e,roughness:.46,metalness:.08,clearcoat:.22,clearcoatRoughness:.4,side:THREE.DoubleSide})};
    for(const name of ['silver','edge']){this.mats[name].bumpMap=brushed;this.mats[name].bumpScale=.007;}
    this.mats.cap.bumpMap=radial;this.mats.cap.bumpScale=.005;
    this.build();
    const floor=new THREE.Mesh(new THREE.PlaneGeometry(200,200),new THREE.ShadowMaterial({opacity:.045}));
    floor.rotation.x=-Math.PI/2;floor.position.y=-1.19;floor.receiveShadow=true;this.scene.add(floor);
    const shadowCanvas=document.createElement('canvas');shadowCanvas.width=shadowCanvas.height=128;
    const shadowCtx=shadowCanvas.getContext('2d'),gradient=shadowCtx.createRadialGradient(64,64,3,64,64,62);
    gradient.addColorStop(0,'rgba(27,40,49,.22)');gradient.addColorStop(.45,'rgba(27,40,49,.12)');gradient.addColorStop(1,'rgba(27,40,49,0)');
    shadowCtx.fillStyle=gradient;shadowCtx.fillRect(0,0,128,128);
    this.contact=new THREE.Mesh(new THREE.PlaneGeometry(6.6,3.7),new THREE.MeshBasicMaterial({map:new THREE.CanvasTexture(shadowCanvas),transparent:true,depthWrite:false}));
    this.contact.rotation.x=-Math.PI/2;this.contact.position.set(.25,-1.18,0);this.scene.add(this.contact);
    this.explode=0;this.targetExplode=0;this.angle=0;this.fanWeight=0;this.cameraDistance=9;
    this.cameraGoal=9;this.yaw=-.05;this.yawGoal=-.05;this.floor=floor;
  }
  build(){
    const M=this.mats;
    this.rotor=new THREE.Group();this.root.add(this.rotor);
    this.rotor.add(turned([[0,-2.25],[.11,-2.25],[.135,-2.20],[.135,2.55],[.12,2.59],[0,2.59]],M.polished));
    this.rotor.add(cylinder(.42,2.0,M.dark));
    for(let k=0;k<42;k++)this.rotor.add(torus(.426,.006,M.edge,-.98+k*.047));
    // Three wound armature poles; the fine parallel paths are copper turns.
    this.currentPaths=[];this.currentBeads=[];
    for(let p=0;p<3;p++){
      const theta=p*Math.PI*2/3;
      const pole=new THREE.Mesh(new RoundedBoxGeometry(1.75,.46,.50,3,.04),M.dark);
      pole.position.set(0,.43*Math.cos(theta),.43*Math.sin(theta));pole.rotation.x=theta;pole.castShadow=true;this.rotor.add(pole);
      for(let n=0;n<18;n++){
        const offset=(n-8.5)*.018;
        const pts=[[-.88,.55,-.27+offset],[-1.0,.62,-.20+offset],[-1.0,.69,.10+offset],[-.88,.70,.22+offset],
                   [.88,.70,.22+offset],[1.0,.69,.10+offset],[1.0,.62,-.20+offset],[.88,.55,-.27+offset]];
        const rotated=pts.map(([x,y,z])=>[x,y*Math.cos(theta)-z*Math.sin(theta),y*Math.sin(theta)+z*Math.cos(theta)]);
        this.rotor.add(tube(rotated,.0105,M.copper,true));
        if(n===8)this.currentPaths.push(new THREE.CatmullRomCurve3(rotated.map(p=>new THREE.Vector3(...p)),true,'centripetal'));
      }
      const c=sector(.33,.19,.46,p*2*Math.PI/3+.035,(p+1)*2*Math.PI/3-.035,M.copper);c.position.x=-1.42;this.rotor.add(c);
    }
    this.rotor.add(torus(.335,.025,M.rubber,-1.65));this.rotor.add(torus(.335,.025,M.rubber,-1.19));
    this.rotor.add(cylinder(.22,.07,M.gold,-1.75));this.rotor.add(cylinder(.21,.08,M.gold,1.22));
    this.currentFlow=new THREE.Group();this.rotor.add(this.currentFlow);
    const glow=new THREE.MeshStandardMaterial({color:0xffe1a5,emissive:0xb87724,emissiveIntensity:.8,roughness:.3});
    for(let i=0;i<9;i++){const bead=new THREE.Mesh(new THREE.SphereGeometry(.032,8,6),glow);this.currentBeads.push(bead);this.currentFlow.add(bead);}
    this.currentFlow.visible=false;this.flowClock=0;
    // One asymmetric shaft index makes the direction and relative speed readable.
    const marker=new THREE.Mesh(new RoundedBoxGeometry(.42,.014,.045,2,.006),M.dark);marker.position.set(2.12,.136,0);this.rotor.add(marker);
    this.rear=new THREE.Group();this.front=new THREE.Group();this.root.add(this.rear,this.front);
    this.rear.position.x=-1.32;this.front.position.x=1.32;
    for(const [cap,sign] of [[this.rear,-1],[this.front,1]]){
      cap.add(ventilatedCap(M.cap));
      cap.add(turned([[1.025,-.065],[1.073,-.065],[1.098,-.04],[1.098,.045],[1.078,.07],[1.025,.07]],M.polished));
      cap.add(torus(1.056,.012,M.dark,sign*.076));
      cap.add(turned([[.15,-.03],[.38,-.03],[.39,.04],[.32,.13],[.25,.15],[.15,.15]],M.cap,sign*.08));
      cap.add(torus(.295,.015,M.polished,sign*.20));
      cap.add(sector(.23,.146,.035,0,Math.PI*2,M.rubber));
      const bearing=sector(.215,.14,.055,0,Math.PI*2,M.gold);bearing.position.x=sign*.23;cap.add(bearing);
      cap.add(torus(.169,.009,M.polished,sign*.262));
      for(let i=0;i<4;i++){
        const a=i*Math.PI/2+.18;
        cap.add(socketScrew(sign*.08,.925*Math.cos(a),.925*Math.sin(a),M.polished,sign));
      }
      for(let i=0;i<8;i++){
        const a=i*Math.PI/4+.17;
        const rib=new THREE.Mesh(new RoundedBoxGeometry(.10,.19,.055,2,.012),M.cap);
        rib.position.set(sign*.09,.49*Math.cos(a),.49*Math.sin(a));rib.rotation.x=a;rib.castShadow=true;cap.add(rib);
      }
    }
    this.shells=[];
    for(let i=0;i<2;i++){
      const g=new THREE.Group();
      g.add(sector(1.08,1.025,2.49,i*Math.PI+.008,(i+1)*Math.PI-.008,M.silver));
      for(const x of [-1.17,1.17]){
        const gasket=sector(1.087,1.025,.030,i*Math.PI+.008,(i+1)*Math.PI-.008,M.rubber);gasket.position.x=x;g.add(gasket);
        const trim=sector(1.099,1.081,.065,i*Math.PI+.008,(i+1)*Math.PI-.008,M.polished);trim.position.x=x+(x>0?.045:-.045);g.add(trim);
      }
      for(const x of [-1.0,1.0]){const groove=sector(1.083,1.080,.016,i*Math.PI+.008,(i+1)*Math.PI-.008,M.edge);groove.position.x=x;g.add(groove);}
      const mag=sector(.99,.86,1.98,i*Math.PI+.22,(i+1)*Math.PI-.22,i?M.red:M.blue);g.add(mag);
      this.root.add(g);this.shells.push(g);
    }
    this.shells[0].add(nameplate());
    for(const sign of [-1,1]){
      const terminal=new THREE.Mesh(new RoundedBoxGeometry(.23,.17,.25,3,.035),M.rubber);terminal.position.set(-.14,sign*.51,0);this.rear.add(terminal);
      const tab=new THREE.Mesh(new RoundedBoxGeometry(.35,.09,.12,2,.01),M.gold);tab.position.set(-.35,sign*.51,0);this.rear.add(tab);
      this.rear.add(tube([[-.51,sign*.51,0],[-.68,sign*.57,0],[-.76,sign*.77,-.12],[-.72,sign*.87,-.34]],.033,sign>0?M.red:M.rubber));
    }
    this.brushes=new THREE.Group();this.root.add(this.brushes);
    for(const sign of [-1,1]){
      const b=new THREE.Mesh(new RoundedBoxGeometry(.30,.21,.28,2,.02),M.carbon);b.position.set(-1.42,sign*.43,0);b.castShadow=true;this.brushes.add(b);
      const spring=new THREE.Mesh(new THREE.BoxGeometry(.18,.06,.22),M.gold);spring.position.set(-1.42,sign*.58,0);this.brushes.add(spring);
      this.brushes.add(tube([[-1.42,sign*.60,0],[-1.85,sign*.83,-.1],[-2.25,sign*.83,-.35]],.034,sign>0?M.red:M.dark));
    }
    this.fan=new THREE.Group();this.fan.position.x=2.45;this.rotor.add(this.fan);
    this.fan.add(turned([[0,-.17],[.29,-.17],[.32,-.12],[.32,.09],[.28,.15],[.15,.18],[0,.18]],M.fan));
    this.fan.add(turned([[0,0],[.24,0],[.24,.03],[.20,.08],[0,.095]],M.polished,.14));
    this.fan.add(torus(.242,.012,M.edge,.17));
    for(let j=0;j<7;j++){
      const blade=fanBlade(M.fan);blade.rotation.x=j*Math.PI*2/7;this.fan.add(blade);
    }
    for(let j=0;j<3;j++){const a=j*Math.PI*2/3;this.fan.add(socketScrew(.22,.135*Math.cos(a),.135*Math.sin(a),M.edge,1,.028));}
    const indexMark=new THREE.Mesh(new THREE.SphereGeometry(.018,12,8),M.copper);indexMark.scale.set(.22,1,1);indexMark.position.set(.228,.19,0);this.fan.add(indexMark);
    this.fan.visible=false;
    this.field=new THREE.Group();this.root.add(this.field);
    const lineMat=new THREE.LineBasicMaterial({color:0x80979b,transparent:true,opacity:.35});
    for(let x of [-.65,0,.65]){
      const curve=new THREE.CatmullRomCurve3([new THREE.Vector3(x,-.4,-1.2),new THREE.Vector3(x,.12,-1.25),new THREE.Vector3(x,.85,0),new THREE.Vector3(x,.12,1.25),new THREE.Vector3(x,-.4,1.2)]);
      this.field.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(50)),lineMat));
    }
    this.field.visible=false;
    this.anchors={magnet:new THREE.Vector3(.2,1.1,-.8),coil:new THREE.Vector3(0,.6,0),brush:new THREE.Vector3(-1.42,.5,0),shaft:new THREE.Vector3(2.3,0,0)};
  }
  setScene(index){
    this.targetExplode=index===1?1:0;
    this.cameraGoal=index===1?9.3:index===3?8.8:index===6?9.6:9.2;
    this.yawGoal=index===1?-.14:index===3?.10:index===6?-.1:0;
    this.fan.visible=index!==1;this.field.visible=index===1;this.currentFlow.visible=index===1;
    this.floor.visible=index!==1;this.contact.visible=index!==1;
  }
  update(dt,rpm,active=true){
    const ease=1-Math.exp(-dt*3.4);
    this.explode+=(this.targetExplode-this.explode)*ease;this.cameraDistance+=(this.cameraGoal-this.cameraDistance)*ease;
    this.yaw+=(this.yawGoal-this.yaw)*ease;this.root.rotation.y=this.yaw;
    const e=this.explode;
    this.front.position.x=1.32+e*1.50;this.rear.position.x=-1.32-e*1.60;
    // Move shells radially away; keep the complete rotor exposed at the centre.
    this.shells[0].position.set(0,e*.95,-e*1.05);
    this.shells[1].position.set(0,-e*.85,e*.95);
    this.brushes.position.x=-e*.12;
    this.field.children.forEach(l=>l.material.opacity=e*.30);
    if(active)this.angle+=dt*Math.max(0,rpm)*Math.PI*2/60/40;
    if(active)this.flowClock+=dt;
    this.currentBeads.forEach((b,i)=>b.position.copy(this.currentPaths[i%3].getPoint((this.flowClock*.24+Math.floor(i/3)/3)%1)));
    this.rotor.rotation.x=this.angle;
    const d=this.cameraDistance;this.camera.position.set(d*.48,d*.29,d*.78);this.camera.lookAt(0,-.05,0);
    const rect=this.renderer.domElement.parentElement.getBoundingClientRect();
    const w=Math.max(1,Math.round(rect.width)),h=Math.max(1,Math.round(rect.height));
    if(this.width!==w||this.height!==h){this.width=w;this.height=h;this.renderer.setSize(w,h,false);this.camera.aspect=w/h;this.camera.updateProjectionMatrix();}
    this.renderer.render(this.scene,this.camera);
  }
  project(name,stageScale){
    const v=this.anchors[name].clone();
    if(name==='magnet')v.add(this.shells[0].position);
    this.root.localToWorld(v);v.project(this.camera);
    const el=this.renderer.domElement.parentElement;
    return [el.offsetLeft+(v.x*.5+.5)*el.offsetWidth,el.offsetTop+(-v.y*.5+.5)*el.offsetHeight];
  }
}
