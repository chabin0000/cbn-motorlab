import { MotorScene } from './motor.js';
const DATA=window.EXPERIMENT, CASES=DATA.cases;
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const fmt=(x,d=2)=>Math.abs(x)<1e-8?(0).toFixed(d):x.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
const names=['관심과 질문','모터의 구조','PWM의 의미','실험 설계','시간별 변화','조건별 결과','결과 해석','결론과 다음 탐구'];
const durations=[25,30,30,30,28,32,30,25];
const COLORS=['#93938b','#6b888d','#637d6b','#b17048','#7e7788','#272b2a'];
let index=0,elapsed=0,clock=0,auto=false,paused=false,pwmCase=3,resultCase=5,comparisonRunning=true,pwmManual=false,traceStart=0,last=performance.now(),ready=false;
let frames=0,frameDurations=[],frameEvents=[],frameWorst=0;
const layout=[
 [680,126,710,495], [145,210,1160,355], [645,185,510,300], [398,245,633,313],
 [940,228,430,235], [927,236,455,230], [760,200,625,355], [806,174,562,360]
];

function fit(){const scale=Math.min(innerWidth/1440,innerHeight/810);$('#stage').style.transform=`translate(-50%,-50%) scale(${scale})`;}
addEventListener('resize',fit);fit();
const svgNS='http://www.w3.org/2000/svg';
function el(type,attrs={},text=''){const node=document.createElementNS(svgNS,type);for(const[k,v]of Object.entries(attrs))node.setAttribute(k,v);if(text)node.textContent=text;return node;}
function linePath(points,x,y){return points.map((p,i)=>`${i?'L':'M'}${x(p[0]).toFixed(3)},${y(p[1]).toFixed(3)}`).join(' ');}
function axes(svg,{left,right,top,bottom,xmax,ymax,xticks,yticks,xlabel,ylabel}){
 const x=v=>left+v/xmax*(right-left), y=v=>bottom-v/ymax*(bottom-top);
 for(const v of yticks){svg.append(el('line',{x1:left,y1:y(v),x2:right,y2:y(v),class:'tick-line'}));svg.append(el('text',{x:left-16,y:y(v)+5,'text-anchor':'end'},v.toLocaleString()));}
 for(const v of xticks)svg.append(el('text',{x:x(v),y:bottom+29,'text-anchor':'middle'},String(v)));
 svg.append(el('line',{x1:left,y1:bottom,x2:right,y2:bottom,class:'grid-base'}));
 svg.append(el('text',{x:left,y:top-16,class:'axis-label'},ylabel));
 svg.append(el('text',{x:right,y:bottom+60,class:'axis-label','text-anchor':'end'},xlabel));
 return{x,y};
}
function drawWave(){
 const svg=$('#wave-chart');svg.replaceChildren();const c=CASES[pwmCase];
 const x=v=>40+v/1.5*560,y=v=>126-v/100*87;
 for(const v of [0,100]){svg.append(el('line',{x1:40,x2:600,y1:y(v),y2:y(v),class:'tick-line'}));svg.append(el('text',{x:29,y:y(v)+5,'text-anchor':'end'},String(v)));}
 for(const v of [0,.5,1,1.5])svg.append(el('text',{x:x(v),y:153,'text-anchor':'middle'},String(v)));
 svg.append(el('path',{d:linePath(c.wave,x,y),fill:'none',stroke:'#b17048','stroke-width':2.7,'stroke-linejoin':'round'}));
 svg.append(el('text',{x:617,y:153,'font-size':13},'ms'));
 $('#pwm-duty').textContent=c.duty+'%';$('#pwm-rpm').textContent=fmt(c.rpm);
 $$('[data-control="pwm"] button').forEach((b,i)=>{b.classList.toggle('selected',i===pwmCase);b.setAttribute('aria-pressed',i===pwmCase);});
}
let timePlot;
function drawTime(){
 const svg=$('#time-chart');svg.replaceChildren();
 const{x,y}=axes(svg,{left:76,right:818,top:38,bottom:330,xmax:4,ymax:2200,xticks:[0,1,2,3,4],yticks:[0,500,1000,1500,2000],xlabel:'시간 (s)',ylabel:'RPM'});
 const shade=el('rect',{x:x(3.8),y:38,width:x(4)-x(3.8),height:292,fill:'#dce7df',opacity:.85});svg.insertBefore(shade,svg.firstChild);
 CASES.forEach((c,i)=>{svg.append(el('path',{d:linePath(c.trace,x,y),fill:'none',stroke:COLORS[i],'stroke-width':i===3?2.8:1.5,opacity:i===3?1:.6}));
  svg.append(el('circle',{cx:100+i*117,cy:404,r:4,fill:COLORS[i]}));svg.append(el('text',{x:112+i*117,y:409},c.duty+'%'));
 });
 const cursor=el('line',{x1:x(0),x2:x(0),y1:38,y2:330,stroke:'#b17048','stroke-dasharray':'4 5',opacity:.65});
 const dot=el('circle',{cx:x(0),cy:y(0),r:6,class:'focus-circle'});svg.append(cursor,dot);
 svg.append(el('text',{x:x(3.6),y:28,'text-anchor':'middle','font-size':13},'3.8–4.0 s 평균'));
 timePlot={x,y,cursor,dot};
}
let resultPlot;
function drawResults(){
 const svg=$('#result-chart');svg.replaceChildren();
 const{x,y}=axes(svg,{left:78,right:816,top:32,bottom:334,xmax:100,ymax:1600,xticks:[0,20,40,60,80,100],yticks:[0,400,800,1200,1600],xlabel:'PWM 듀티비 (%)',ylabel:'정상상태 RPM'});
 const pts=CASES.map(c=>[c.duty,c.rpm]);
 svg.append(el('path',{d:linePath([[0,0],[100,CASES[5].rpm]],x,y),fill:'none',stroke:'#aaa49a','stroke-dasharray':'6 5','stroke-width':1.5}));
 svg.append(el('path',{d:linePath(pts,x,y),fill:'none',stroke:'#46756f','stroke-width':2.8}));
 const circles=[];
 CASES.forEach((c,i)=>{const dot=el('circle',{cx:x(c.duty),cy:y(c.rpm),r:6,fill:'#46756f','data-duty':c.duty});circles.push(dot);svg.append(dot);
 svg.append(el('text',{x:x(c.duty),y:y(c.rpm)-17,'text-anchor':'middle',class:'result-label'},fmt(c.rpm)));});
 svg.append(el('line',{x1:100,x2:128,y1:415,y2:415,stroke:'#46756f','stroke-width':2.8}));svg.append(el('text',{x:137,y:420},'6개 실험값'));
 svg.append(el('line',{x1:300,x2:328,y1:415,y2:415,stroke:'#aaa49a','stroke-dasharray':'6 5'}));svg.append(el('text',{x:337,y:420},'0%와 100%를 잇는 정비례 기준'));
 resultPlot={circles};updateResults();
}
function updateResults(){
 const c=CASES[resultCase];$('#result-duty').textContent=c.duty+'%';$('#result-rpm').textContent=fmt(c.rpm);
 resultPlot?.circles.forEach((dot,i)=>{dot.setAttribute('r',i===resultCase?9:5);dot.setAttribute('fill',i===resultCase?'#b17048':'#46756f');});
 $$('[data-control="result"] button').forEach((b,i)=>{b.classList.toggle('selected',i===resultCase);b.setAttribute('aria-pressed',i===resultCase);});
}
for(const group of $$('.duty-options'))CASES.forEach((c,i)=>{const b=document.createElement('button');b.textContent=c.duty+'%';b.dataset.case=i;b.onclick=()=>{if(group.dataset.control==='pwm'){pwmCase=i;pwmManual=true;drawWave();}else{resultCase=i;comparisonRunning=false;updateResults();}pauseAuto();};group.append(b);});
for(let i=0;i<8;i++){const b=document.createElement('button');b.title=names[i];b.setAttribute('aria-label',`${i+1}. ${names[i]}`);b.onclick=()=>go(i);$('#slide-dots').append(b);}

let motor;
try{motor=new MotorScene($('#motor-canvas'));}catch(e){$('#render-error').hidden=false;console.error(e);}
function go(n){
 index=Math.max(0,Math.min(7,n));elapsed=0;traceStart=clock;pwmManual=false;comparisonRunning=true;
 if(index===2){pwmCase=1;drawWave();}if(index===5){resultCase=0;updateResults();}
 $$('.slide').forEach((s,i)=>{s.classList.toggle('active',i===index);s.inert=i!==index;s.setAttribute('aria-hidden',i!==index);});
 $$('#slide-dots button').forEach((b,i)=>{b.classList.toggle('current',i===index);b.setAttribute('aria-current',i===index?'step':'false');});
 $('#counter').textContent=String(index+1).padStart(2,'0')+' / 08';$('#slide-name').textContent=names[index];
 $('#prev').disabled=index===0;$('#next').disabled=index===7;
 const[l,t,w,h]=layout[index];Object.assign($('#scene3d').style,{left:l+'px',top:t+'px',width:w+'px',height:h+'px'});
 motor?.setScene(index);$('#scene-labels').replaceChildren();
 if(index===1){const leaders=el('svg',{viewBox:'0 0 1440 810',width:1440,height:810});leaders.id='label-leaders';$('#scene-labels').append(leaders);for(const[name,text]of [['magnet','N / S 자석'],['coil','코일 · 빛점은 전류의 개념 표현'],['brush','브러시·정류자']]){const d=document.createElement('div');d.className='scene-label';d.dataset.anchor=name;d.innerHTML='<i></i>'+text;$('#scene-labels').append(d);leaders.append(el('path',{'data-leader':name,fill:'none',stroke:'#b9afa1','stroke-width':1}));}}
 frameEvents.push({event:'scene',index,time:performance.now()});
}
function pauseAuto(){auto=false;$('#auto').classList.remove('playing');$('#auto').textContent='▷';$('#auto').setAttribute('aria-label','자동 발표 켜기');}
$('#prev').onclick=()=>go(index-1);$('#next').onclick=()=>go(index+1);
$('#auto').onclick=()=>{auto=!auto;if(auto){if(index===7)go(0);$('#auto').classList.add('playing');$('#auto').textContent='Ⅱ';$('#auto').setAttribute('aria-label','자동 발표 멈추기');}else pauseAuto();};
$('#explode-replay').onclick=()=>{motor.explode=0;motor.targetExplode=1;elapsed=0;};
$('#trace-replay').onclick=()=>{traceStart=clock;};
$('#compare-play').onclick=()=>{elapsed=0;comparisonRunning=true;resultCase=0;updateResults();};
async function fullscreen(){try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch(e){console.warn('Fullscreen unavailable:',e.message);}}
$('#fullscreen').onclick=fullscreen;
function openModal(kind){
 paused=true;
 if(kind==='notes'){
  const n=window.SPEAKER_NOTES[index];$('#modal-content').innerHTML=`<p class="eyebrow">${index+1} / 8 · 예상 ${durations[index]}초 · 실제 낭독 미확인</p><h2>${names[index]}</h2><div class="note-stage">${n.cue}</div><p class="spoken">${n.text}</p>`;
 }else $('#modal-content').innerHTML=sourcesHTML();
 $('#modal').showModal();
}
function closeModal(){if($('#modal').open)$('#modal').close();paused=false;}
$('#modal').addEventListener('close',()=>paused=false);$('.modal-close').onclick=closeModal;
$('#notes').onclick=()=>openModal('notes');$('#sources').onclick=()=>openModal('sources');
$$('[data-open="sources"]').forEach(b=>b.onclick=()=>openModal('sources'));
addEventListener('keydown',e=>{
 if($('#modal').open){if(e.key==='Escape')closeModal();return;}
 if(e.target instanceof HTMLButtonElement&&(e.key===' '||e.key==='Enter'))return;
 if(['ArrowRight','PageDown',' '].includes(e.key)){e.preventDefault();go(index+1);}
 if(['ArrowLeft','PageUp'].includes(e.key)){e.preventDefault();go(index-1);}
 if(e.key==='Home')go(0);if(e.key==='End')go(7);
 if(e.key.toLowerCase()==='f')fullscreen();if(e.key.toLowerCase()==='n')openModal('notes');if(e.key.toLowerCase()==='s')openModal('sources');
 if(e.key.toLowerCase()==='p')$('#auto').click();
});
let touchStart;
$('#stage').addEventListener('touchstart',e=>{touchStart=e.touches[0].clientX;},{passive:true});
$('#stage').addEventListener('touchend',e=>{if(touchStart===undefined||$('#modal').open)return;const dx=e.changedTouches[0].clientX-touchStart;if(Math.abs(dx)>70)go(index+(dx<0?1:-1));touchStart=undefined;},{passive:true});

function sourcesHTML(){return `<p class="eyebrow">과학적 근거 · 계산 결과 · 화면 표현</p><h2>자료 출처와 실험 설정</h2>
 <div class="source-grid"><div><h3>원리와 관심 주제의 참고 자료</h3><p><a href="https://www.ti.com/lit/ug/tiduaw3/tiduaw3.pdf" target="_blank" rel="noopener">Texas Instruments · TIDA-00620</a><br>2절: 브러시 DC 모터 구조와 PWM 제어<br>정지 자석, 코일, 정류자와 브러시의 역할</p>
 <h3>실험 모형</h3><p><a href="https://github.com/modelica/ModelicaStandardLibrary/blob/v4.1.0/Modelica/Electrical/PowerConverters/Examples/DCDC/HBridge/HBridge_DC_Drive.mo" target="_blank" rel="noopener">Modelica Standard Library 4.1.0 · HBridge_DC_Drive</a><br>OpenModelica 1.27.2에서 계산<br>Python: 실행 자동화·CSV 분석·그래프 작성</p></div>
 <div><h3>실험값의 원본</h3><p><a href="evidence/steady_state.csv" download>steady_state.csv</a> · <a href="evidence/verification.csv" download>verification.csv</a><br>시간 그래프: time_series.csv에서 표본 선택<br>PWM: pwm_waveform_samples.csv<br>재생 숫자는 이웃 시간 표본 사이를 선형 보간.<br>새 실험을 실행하지 않음.</p>
 <h3>설명용 3D</h3><p>브러시 DC 모터 구조를 단순화한 모형.<br>회전 각속도 = 표시 RPM × 2π ÷ 60 ÷ 40.<br>0% 조건은 정지. 비교 중간값은 새 실험값으로 표시하지 않음.</p></div></div>
 <h3>출력 듀티비와 내부 제어값</h3><p class="subtle">D는 브리지 출력의 높은 전압 구간 비율. 내부 입력 d = (1 + D)/2. 삼각파 반송 1 kHz, 20–80%의 출력 펄스 반복 2 kHz. 0%·100%는 일정한 출력.</p>
 <table><tr><th>실험 D (%)</th>${CASES.map(c=>`<td>${c.duty}</td>`).join('')}</tr><tr><th>내부 d</th>${CASES.map(c=>`<td>${c.internalDuty.toFixed(1)}</td>`).join('')}</tr></table>
 <p class="subtle">확인 자료: <a href="evidence/PWMExperiment.mo" download>PWMExperiment.mo</a> · <a href="https://github.com/modelica/ModelicaStandardLibrary/blob/v4.1.0/Modelica/Electrical/PowerConverters/DCDC/Control/SignalPWM.mo" target="_blank" rel="noopener">SignalPWM 원본</a></p>
 <h3>통제 조건과 수치 검증</h3><p class="subtle">100 V, Rₐ = 0.05 Ω, Lₐ = 1.5 mH, 추가 인덕터 4.5 mH, J = 0.15 kg·m². 모든 조건에 동일한 마찰·팬 부하 법칙 적용. 모터 기본값은 특정 제품의 실측값이 아님. 기준 속도에서 마찰 100 W, 팬 토크 50 N·m는 설정값.</p>
 <p class="subtle">50·25·12.5 µs는 출력 간격과 적분기 내부 최대 시간 간격. 총 18회는 수치 검증이며 독립 측정이 아님. 주 결과는 25 µs, 마지막 0.20초 시간 평균. 마지막 두 구간 평균 차이와 주기 평균 범위가 기준 이내인지 확인. 세부 사항은 <a href="evidence/experiment_conditions.json" download>조건 기록</a>에 포함.</p>
 <h3>한계와 다음 질문</h3><p class="subtle">전원 강하·전류 제한·정지 마찰·발열·브러시 전압강하 등 미반영. 100% 시동에서 약 600 A와 약 2,021 RPM이 계산되었으므로 순간값을 제품 성능 예측으로 사용하지 않음. 다음 탐구: 같은 듀티비에서 부하 법칙을 바꿔 정상상태 속도 비교.</p>`;}

function traceValue(t){const a=CASES[3].trace;let lo=0,hi=a.length-1;while(lo<hi){const mid=(lo+hi)>>1;if(a[mid][0]<t)lo=mid+1;else hi=mid;}const j=Math.max(1,lo),p=a[j-1],q=a[j],u=Math.max(0,Math.min(1,(t-p[0])/(q[0]-p[0])));return p[1]+u*(q[1]-p[1]);}
function displayRPM(){if(index===0||index===7)return CASES[4].rpm;if(index===1)return CASES[3].rpm;if(index===2)return CASES[pwmCase].rpm;if(index===3)return CASES[3].rpm;if(index===4)return traceValue(Math.min(4,(clock-traceStart)/2));if(index===5)return CASES[resultCase].rpm;return CASES[2].rpm;}
function frame(now){
 const rawDt=(now-last)/1000;last=now;const dt=Math.min(rawDt,.10);const active=ready&&!paused&&!document.hidden;
 if(ready&&active){frameDurations.push(rawDt*1000);if(frameDurations.length>600)frameDurations.shift();frameWorst=Math.max(frameWorst,rawDt*1000);}
 if(active){clock+=dt;elapsed+=dt;}
 if(index===2&&!pwmManual){const seq=[1,3,5,3];const next=seq[Math.min(3,Math.floor(elapsed/4.5))];if(pwmCase!==next){pwmCase=next;drawWave();}}
 if(index===5&&comparisonRunning){const next=Math.min(5,Math.floor(elapsed/2.2));if(resultCase!==next){resultCase=next;updateResults();}}
 if(index===4){const t=Math.min(4,(clock-traceStart)/2),rpm=traceValue(t);$('#time-rpm').innerHTML=fmt(rpm)+' <small>RPM</small>';$('#time-clock').textContent='t = '+t.toFixed(2)+' s';timePlot.cursor.setAttribute('x1',timePlot.x(t));timePlot.cursor.setAttribute('x2',timePlot.x(t));timePlot.dot.setAttribute('cx',timePlot.x(t));timePlot.dot.setAttribute('cy',timePlot.y(rpm));}
 motor?.update(active?dt:0,displayRPM(),active);
 if(index===1)for(const label of $$('.scene-label')){const[x,y]=motor.project(label.dataset.anchor);const anchor=label.dataset.anchor;const positions={magnet:[920,270],coil:[960,445],brush:[235,335]};const[lx,ly]=positions[anchor];label.style.left=lx+'px';label.style.top=ly+'px';label.style.opacity=elapsed>1.5?1:0;const endpoint=anchor==='brush'?lx+label.offsetWidth:lx;const leader=$(`[data-leader="${anchor}"]`);leader.setAttribute('d',`M ${x} ${y} L ${(x+endpoint)/2} ${ly+16} L ${endpoint} ${ly+16}`);leader.style.opacity=elapsed>1.5?.8:0;}
 if(auto&&active){$('#progress-bar').style.width=Math.min(100,elapsed/durations[index]*100)+'%';if(elapsed>=durations[index]){if(index===7)pauseAuto();else go(index+1);}}else $('#progress-bar').style.width='0%';
 frames++;requestAnimationFrame(frame);
}
drawWave();drawTime();drawResults();go(0);requestAnimationFrame(frame);
Promise.all([document.fonts.ready,motor?.renderer.compileAsync(motor.scene,motor.camera)]).then(()=>{ready=true;$('#loading').style.opacity=0;setTimeout(()=>$('#loading').hidden=true,450);});

// Read-only runtime diagnostics used for validation; no alternative simulation is present.
window.deck={go, get state(){return{index,elapsed,auto,paused,pwmCase,resultCase,rpm:displayRPM(),angle:motor?.angle,explode:motor?.explode,ready,frames,rotationScale:1/40,frameMs:frameDurations.slice(),frameWorst,drawCalls:motor?.renderer.info.render.calls,triangles:motor?.renderer.info.render.triangles};},
 get data(){return DATA;},get duration(){return durations.reduce((a,b)=>a+b,0);},get events(){return frameEvents;}};
