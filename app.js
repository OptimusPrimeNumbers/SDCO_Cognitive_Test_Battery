(function(){
const root=document.getElementById('cognitive_app'),q=s=>root.querySelector(s),home=q('#home'),stage=q('#stage'),test=q('#test'),progress=q('#progress');
const VERSION='2.1-study-specific-csv';
// Study-specific fixed stimuli. Do not change after starting data collection.
const P={corsi:{on:700,gap:250,first:2,max:9,perSpan:2,seq:{2:[[2,5],[7,3]],3:[[1,5,9],[8,4,2]],4:[[3,7,1,5],[9,2,6,4]],5:[[2,8,4,1,7],[6,3,9,5,2]],6:[[1,6,3,8,5,2],[7,4,9,1,6,3]],7:[[2,7,4,9,1,6,3],[8,5,2,7,4,1,9]],8:[[1,5,9,3,7,2,6,4],[8,4,2,6,1,5,9,3]],9:[[3,7,1,8,4,9,2,6,5],[6,2,9,5,1,8,4,7,3]]}},
 tmt:{a:Array.from({length:25},(_,i)=>String(i+1)),b:Array.from({length:25},(_,i)=>i%2===0?String((i/2)+1):String.fromCharCode(65+(i-1)/2)),
 // Coordinates indexed by sequence position; normalized 0..100, fixed for every participant.
 positionsA:[[9,13],[32,9],[62,14],[87,10],[77,29],[51,26],[23,33],[10,49],[34,52],[62,43],[87,51],[76,68],[52,62],[27,74],[10,87],[35,90],[61,82],[87,89],[90,34],[62,94],[46,39],[13,68],[42,13],[70,56],[21,17]],
 positionsB:[[12,12],[42,9],[73,14],[88,29],[61,33],[31,26],[10,44],[35,48],[65,53],[89,51],[78,71],[51,67],[25,76],[11,89],[37,90],[61,88],[88,88],[80,13],[50,19],[18,59],[43,39],[68,75],[91,68],[54,47],[24,14]]},
 flanker:{trials:20,isi:350},psmt:{show:850,rounds:3,seq:[['🍎','🚗','🔑','🏠','🚲','🎸'],['🚲','🏠','🍎','🎸','🚗','🔑'],['🔑','🎸','🚲','🍎','🏠','🚗']]}};
let pid='',sid='',rows=[],events=[],session=0,cleanup=()=>{},studyStart=0,completed=false,pausedAt=null,pauseMs=0,saveRunning=null,saveAgain=false,saveError=null,saveTimer=null,lastInput='mouse';
const now=()=>new Date().toISOString();
function schedule(fn,ms){let s=session;return setTimeout(()=>{if(s===session)fn()},ms)}
function stop(){session++;cleanup();cleanup=()=>{}}
function screen(el){home.classList.add('hidden');stage.classList.add('hidden');el.classList.remove('hidden')}
function add(r){rows.push({participant_id:pid,phase:'test',...r,timestamp:now(),test_version:VERSION,input_method:r.input_method||lastInput});queueSave()}
function device(){return {user_agent:navigator.userAgent,screen_width:window.screen.width,screen_height:window.screen.height,viewport_width:innerWidth,viewport_height:innerHeight,pixel_ratio:devicePixelRatio}}
let saving=false,saveRequested=false,saveRetryTimer=null,unsaved=false;
async function save(){
  if(!pid||!studyStart)return;
  saveRequested=true;
  if(saving)return;
  saving=true;
  try{
    while(saveRequested){
      saveRequested=false;
      const snapshot=rows.slice();
      const payload={participant_id:pid,session_id:sid,rows:snapshot,events,device:device(),version:VERSION,
        completed_at:completed?now():null,
        total_duration_ms:completed?Math.round(performance.now()-studyStart):null,
        pause_duration_ms:Math.round(pauseMs)};

      const response=await fetch('/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      let result={};try{result=await response.json()}catch(_){}
      if(!response.ok||!result.ok)throw Error(result.error||'Serverfejl HTTP '+response.status);
      unsaved=false;saveError=null;

    }
  }catch(e){
    unsaved=true;saveError=e;saveRequested=true;

    clearTimeout(saveRetryTimer);
    saveRetryTimer=setTimeout(()=>{save().catch(()=>{})},3000);
    throw e;
  }finally{saving=false}
}
function queueSave(){
  unsaved=true;
  clearTimeout(saveTimer);
  saveTimer=setTimeout(()=>{saveTimer=null;save().catch(()=>{})},100);
}
root.addEventListener('pointerdown',e=>{lastInput=e.pointerType||'mouse'},true);root.addEventListener('keydown',()=>{lastInput='keyboard'},true);
// Deltageren indtaster selv sit deltagernummer. Knappen er låst, til nummeret er gyldigt.
const PID_OK=/^[A-Z0-9_-]{1,32}$/,pidInput=q('#pid-input'),pidMsg=q('#pid-msg'),HINT=pidMsg.textContent;
function readPid(){const v=pidInput.value.trim().toUpperCase();return PID_OK.test(v)?v:''}
pidInput.addEventListener('input',()=>{const v=pidInput.value.trim().toUpperCase(),ok=PID_OK.test(v);q('#begin').disabled=!ok;pidMsg.classList.toggle('err',v!==''&&!ok);pidMsg.textContent=(v!==''&&!ok)?'Ugyldigt nummer: brug kun bogstaver (A-Z), tal, bindestreg og understreg.':HINT});
pidInput.addEventListener('keydown',e=>{if(e.key==='Enter'&&!q('#begin').disabled)q('#begin').click()});
q('#begin').onclick=async()=>{const v=readPid();if(!v)return;q('#begin').disabled=true;let j;try{const r=await fetch('/check?pid='+encodeURIComponent(v));j=await r.json()}catch(_){pidMsg.textContent='Kunne ikke kontrollere deltagernummeret. Kontrollér forbindelsen, og prøv igen.';pidMsg.classList.add('err');q('#begin').disabled=false;return}if(!j.allowed){pidMsg.textContent='Dette deltagernummer findes ikke. Kontrollér nummeret, og prøv igen.';pidMsg.classList.add('err');q('#begin').disabled=false;pidInput.focus();return}if(j.exists&&!confirm('Dette deltagernummer er allerede brugt. Er du sikker på, at du vil fortsætte med samme nummer?')){q('#begin').disabled=false;return}pid=v;sid='S'+Date.now().toString(36).toUpperCase()+Math.random().toString(36).slice(2,9).toUpperCase();rows=[];events=[];completed=false;studyStart=performance.now();screen(stage);save().then(()=>corsi()).catch(()=>{test.innerHTML='<div class="center"><h2>Kunne ikke oprette forbindelse til gemning</h2><p>Undersøgelsen er ikke startet. Kontrollér, at Jupyter kører, og at browseren har adgang til den lokale server.</p><p class="subtle" id="start-error"></p><button id="retry-start">PRØV IGEN</button></div>';q('#start-error').textContent=String(saveError&&saveError.message||saveError||'Ukendt forbindelsesfejl');q('#retry-start').onclick=()=>save().then(()=>corsi()).catch(e=>{q('#start-error').textContent=String(e.message||e)})})};
document.addEventListener('visibilitychange',()=>{if(!studyStart||completed)return;if(document.hidden){pausedAt=performance.now();events.push({event:'tab_hidden',at:now()})}else if(pausedAt!==null){pauseMs+=performance.now()-pausedAt;pausedAt=null;events.push({event:'tab_visible',at:now()})}queueSave()});
function banner(){return '<div class="practice">PRØVEFORSØG – IKKE DEN RIGTIGE TEST<br><small>Ingen tidsfrist · tæller ikke med i resultatet</small></div>'}
function intro(name,description,go){test.innerHTML=`<div class="wrap"><div class="eyebrow">INSTRUKTION</div><h1>${name}</h1><div class="card">${description}</div><p>Du begynder med et prøveforsøg, som du kan gentage uden tidsfrist.</p><button id="go">START PRØVEFORSØG</button></div>`;q('#go').onclick=go}
function practiceDone(repeat,real){test.innerHTML=`<div class="center">${banner()}<h2>Prøveforsøget er afsluttet</h2><p>Det tæller ikke med i dit resultat.</p><div class="row"><button id="again">GENTAG PRØVEFORSØG</button><button id="real">START DEN RIGTIGE TEST</button></div></div>`;q('#again').onclick=repeat;q('#real').onclick=real}
function next(n){stop();if(n===2)tmt();else if(n===3)flanker();else if(n===4)psmt();else finish()}
function nextButton(n){test.innerHTML='<div class="center"><h1>Opgaven er afsluttet</h1><button id="continue">FORTSÆT</button></div>';q('#continue').onclick=()=>next(n)}
async function finish(){
  completed=true;progress.textContent='Undersøgelsen afsluttet';
  test.innerHTML='<div class="center"><h1>Tak for deltagelsen</h1><p>Gemmer de sidste svar…</p></div>';
  clearTimeout(saveTimer);
  try{
    // A previous autosave may still be running; request a final save and wait.
    await save();
    while(saving)await new Promise(resolve=>setTimeout(resolve,50));
    if(saveError||unsaved)throw(saveError||Error('Afventer gemning'));
    test.innerHTML='<div class="center"><h1>Tak for deltagelsen!</h1><p>Alle dine svar er gemt. Du kan lukke vinduet.</p></div>';
  }catch(e){
    test.innerHTML='<div class="center"><h1>Gemningen er ikke bekræftet</h1><p>Lad vinduet være åbent. Systemet forsøger automatisk igen.</p><button id="retry">GEM NU</button></div>';
    q('#retry').onclick=finish;
  }
}
// CORSI: fixed coordinates, two sequences per span; stop after two failed sequences at one span.
function corsi(){progress.textContent='Test 1 af 4 · Corsi Block Tapping';let span=2,trialAtSpan=0,trial=0,best=0,correctN=0,errors=0,seq=[],resp=[],accept=false,last=0,practice=false;
cleanup=()=>accept=false;
function board(){test.innerHTML=`<div class="wrap">${practice?banner():''}<div class="feedback" id="msg">Se på blokkene</div><div class="corsi-board">${[1,2,3,4,5,6,7,8,9].map((i)=>{let coords=[[8,12],[42,7],[76,18],[23,38],[58,34],[6,67],[42,62],[78,69],[65,51]][i-1];return `<button class="cblock" data-b="${i}" style="left:${coords[0]}%;top:${coords[1]}%" aria-label="Blok ${i}"></button>`}).join('')}</div></div>`}
function show(s,isPractice){practice=isPractice;seq=s;resp=[];accept=false;board();let i=0;function step(){if(i===seq.length){q('#msg').textContent='Din tur – tryk på blokkene';accept=true;last=performance.now();return}let b=q(`[data-b="${seq[i]}"]`);b.classList.add('active');schedule(()=>{b.classList.remove('active');i++;schedule(step,P.corsi.gap)},P.corsi.on)}schedule(step,500)}
function tap(e){let b=e.target.closest('.cblock');if(!b||!accept)return;let n=+b.dataset.b,rt=Math.round(performance.now()-last);last=performance.now();resp.push(n);if(!practice)add({test:'corsi_forward',row_type:'RESPONSE',trial,span,position:resp.length,stimulus:seq[resp.length-1],response:n,correct:+(n===seq[resp.length-1]),reaction_time_ms:rt});b.classList.add('active');schedule(()=>{if(b.isConnected)b.classList.remove('active')},130);if(resp.length===seq.length){accept=false;if(practice){q('#msg').textContent=resp.every((v,i)=>v===seq[i])?'Rigtigt!':'Prøv gerne igen';schedule(()=>practiceDone(()=>show([4,8],true),real),550)}else{let ok=resp.every((v,i)=>v===seq[i]);add({test:'corsi_forward',row_type:'TRIAL',trial,span,correct:+ok,stimulus:seq.join('|'),response:resp.join('|')});if(ok){correctN++;best=Math.max(best,span)}else errors++;q('#msg').textContent=ok?'KORREKT – du huskede rækkefølgen!':'FORKERT – rækkefølgen var ikke korrekt.';q('#msg').style.color=ok?'#176B32':'#B42318';schedule(()=>advance(ok),1450)}}}
let failures=0;
function advance(ok){if(ok){if(span>=P.corsi.max){add({test:'corsi_forward',row_type:'SUMMARY',corsi_span:best,correct_sequences:correctN,errors});return nextButton(2)}span++;trialAtSpan=0;failures=0;return realRound()}failures++;trialAtSpan++;if(failures>=P.corsi.perSpan){add({test:'corsi_forward',row_type:'SUMMARY',corsi_span:best,correct_sequences:correctN,errors});return nextButton(2)}realRound()}
function realRound(){trial++;let s=P.corsi.seq[span][trialAtSpan];show(s,false)}
function real(){trial=0;span=2;trialAtSpan=0;failures=0;best=0;correctN=0;errors=0;realRound()}
intro('Corsi Block Tapping','<p>Husk de blokke, som lyser blåt, og tryk på dem i samme rækkefølge. Vent, indtil hele sekvensen er vist.</p>',()=>show([4,8],true));
test.addEventListener('click',tap);const old=cleanup;cleanup=()=>{old();test.removeEventListener('click',tap)}}
// TRAIL MAKING: fixed positions for each participant. Separate untimed examples A and B.
function tmt(){progress.textContent='Test 2 af 4 · Trail Making Test';let results={},part='A',practice=false,seq=[],idx=0,errors=0,consecutive=0,start=0,last=0,running=false,prev=null;
cleanup=()=>running=false;
function draw(p,isPractice){part=p;practice=isPractice;seq=isPractice?(p==='A'?['1','2','3','4','5']:['1','A','2','B','3']):P.tmt[p.toLowerCase()];idx=0;errors=0;consecutive=0;prev=null;running=false;let coords=isPractice?[[16,20],[39,39],[68,17],[79,73],[28,79]]:P.tmt[p==='A'?'positionsA':'positionsB'];test.innerHTML=`<div class="wrap">${isPractice?banner():''}<h2>Trail Making – del ${p}</h2><p>${p==='A'?'Tryk på tallene i rækkefølge.':'Skift mellem tal og bogstaver: 1, A, 2, B, 3…'}</p><div class="tmt-board"><svg class="tmt-svg"></svg><div class="tmt-targets">${seq.map((s,i)=>`<button class="tmt-target" data-label="${s}" style="left:${coords[i][0]}%;top:${coords[i][1]}%">${s}</button>`).join('')}</div></div><div class="feedback" id="msg"></div></div>`;let board=q('.tmt-board');board.querySelectorAll('button').forEach(el=>{el.onclick=()=>hit(el)});requestAnimationFrame(()=>requestAnimationFrame(()=>{start=performance.now();last=start;running=true}))}
function line(a,b){let br=q('.tmt-board').getBoundingClientRect(),ar=a.getBoundingClientRect(),cr=b.getBoundingClientRect(),l=document.createElementNS('http://www.w3.org/2000/svg','line');for(let [k,v] of Object.entries({x1:ar.left-br.left+ar.width/2,y1:ar.top-br.top+ar.height/2,x2:cr.left-br.left+cr.width/2,y2:cr.top-br.top+cr.height/2,stroke:'#2878d0','stroke-width':'3'}))l.setAttribute(k,v);q('.tmt-svg').appendChild(l)}
function hit(el){if(!running)return;let t=performance.now(),expected=seq[idx],clicked=el.dataset.label,ok=clicked===expected;if(!practice)add({test:'trail_making',row_type:'RESPONSE',part,sequence_position:idx+1,stimulus:expected,response:clicked,correct:+ok,elapsed_ms:Math.round(t-start),reaction_time_ms:Math.round(t-last)});last=t;if(!ok){errors++;consecutive++;q('#msg').textContent='Forkert – prøv den rigtige cirkel';el.classList.add('err');schedule(()=>el.classList.remove('err'),250);if(!practice&&consecutive>=5){running=false;endPart(true,t)}return}consecutive=0;q('#msg').textContent='';el.classList.add('ok');el.disabled=true;if(prev)line(prev,el);prev=el;idx++;if(idx===seq.length){running=false;if(practice)practiceDone(()=>draw(part,true),()=>draw(part,false));else endPart(false,t)}}
function endPart(stopped,t){let elapsed=Math.round(t-start);results[part]={elapsed,errors,stopped};add({test:'trail_making',row_type:'SUMMARY_PART',part,elapsed_ms:elapsed,wrong_clicks:errors,stop_reason:stopped?'five_consecutive_errors':'completed'});if(stopped){add({test:'trail_making',row_type:'SUMMARY',part,stop_reason:'five_consecutive_errors'});nextButton(3)}else if(part==='A'){intro('Trail Making – del B','<p>Nu skal du skifte mellem tal og bogstaver: 1, A, 2, B, 3…</p>',()=>draw('B',true))}else{add({test:'trail_making',row_type:'SUMMARY',tmt_a_seconds:results.A.elapsed/1000,tmt_b_seconds:elapsed/1000,errors_a:results.A.errors,errors_b:errors});nextButton(3)}}
intro('Trail Making – del A','<p>Tryk på cirklerne fra 1 til 25 i rækkefølge. Prøveforsøget har kun fem cirkler og ingen tidsfrist.</p>',()=>draw('A',true))}
// FLANKER: 5 each congruent/incongruent × left/right, fixed balanced order.
function flanker(){progress.textContent='Test 3 af 4 · Flanker';let conditions=[['left',true],['right',false],['right',true],['left',false],['right',false],['left',true],['left',false],['right',true],['left',true],['right',false],['left',false],['right',true],['right',true],['left',false],['right',false],['left',true],['left',false],['right',true],['left',true],['right',false]];let trial=0,correct=0,rts=[],locked=true,target='',dirs=[],onset=0,practice=false;
cleanup=()=>locked=true;
function arrow(d){return d==='left'?'←':'→'}
function present(t,congruent,isPractice){practice=isPractice;target=t;let flank=congruent?t:(t==='left'?'right':'left');dirs=[flank,flank,t,flank,flank];locked=false;test.innerHTML=`<div class="wrap">${practice?banner():''}<h2>Flanker</h2>${!practice?`<p>Forsøg ${trial+1} af 20</p>`:''}<div class="arrow-card"><div class="arrow-row">${dirs.map(arrow).join(' ')}</div></div><p style="text-align:center">Svar kun efter pilen i midten. Ingen tidsfrist i prøveforsøget.</p><div class="row"><button id="left">← VENSTRE</button><button id="right">HØJRE →</button></div><div class="feedback" id="msg"></div></div>`;requestAnimationFrame(()=>requestAnimationFrame(()=>{onset=performance.now();q('#left').onclick=()=>answer('left');q('#right').onclick=()=>answer('right')}))}
function answer(r){if(locked)return;locked=true;let rt=Math.round(performance.now()-onset),ok=r===target;if(practice){q('#msg').textContent=ok?'Rigtigt – du valgte den midterste pil':'Det var ikke den midterste pils retning';schedule(()=>practiceDone(()=>present('right',false,true),real),450);return}trial++;if(ok)correct++;rts.push(rt);add({test:'arrow_swipe',row_type:'RESPONSE',trial,stimulus:dirs.join('|'),target_direction:target,response_direction:r,congruency:dirs[0]===target?'congruent':'incongruent',correct:+ok,reaction_time_ms:rt,input_method:'button'});if(trial===20){add({test:'arrow_swipe',row_type:'SUMMARY',trials:20,correct,errors:20-correct,accuracy_pct:correct*5,mean_reaction_time_ms:Math.round(rts.reduce((a,b)=>a+b,0)/20)});nextButton(4)}else schedule(realTrial,P.flanker.isi)}
function realTrial(){present(...conditions[trial],false)}function real(){trial=0;correct=0;rts=[];realTrial()}
intro('Flanker','<p>Der vises fem pile. Du skal kun reagere på pilen i midten. Brug knapperne VENSTRE eller HØJRE. Prøveforsøget har ingen tidsfrist.</p>',()=>present('right',false,true))}
// PICTURE SEQUENCE: fixed order, 3 rounds; emoji rendering depends on OS (limitation).
function psmt(){progress.textContent='Test 4 af 4 · Picture Sequence Memory';let round=0,seq=[],resp=[],results=[],last=0,practice=false;
cleanup=()=>{};
function present(s,isPractice){practice=isPractice;seq=s;resp=[];let i=0;function show(){if(i===seq.length){choose();return}test.innerHTML=`<div class="center">${practice?banner():`<h3>Runde ${round+1} af 3</h3>`}<div class="object">${seq[i]}</div><p>Objekt ${i+1} af ${seq.length}</p></div>`;i++;schedule(show,P.psmt.show)}show()}
function choose(){last=performance.now();let options=practice?['🚗','🍎','🔑']:['🍎','🚗','🔑','🏠','🚲','🎸'];test.innerHTML=`<div class="wrap">${practice?banner():''}<h2>Tryk på billederne i den viste rækkefølge</h2><p id="count">0 / ${seq.length}</p><div class="row">${options.map(x=>`<button class="pspic" data-p="${x}">${x}</button>`).join('')}</div><div class="feedback" id="msg"></div></div>`;test.querySelectorAll('.pspic').forEach(b=>b.onclick=()=>{let t=performance.now(),pos=resp.length;resp.push(b.dataset.p);if(!practice)add({test:'picture_sequence_memory',row_type:'RESPONSE',round:round+1,position:pos+1,stimulus:seq[pos],response:b.dataset.p,correct:+(seq[pos]===b.dataset.p),reaction_time_ms:Math.round(t-last)});last=t;b.disabled=true;q('#count').textContent=`${resp.length} / ${seq.length}`;if(resp.length===seq.length){if(practice){q('#msg').textContent=seq.every((x,i)=>x===resp[i])?'Rigtigt':'Du kan prøve igen';schedule(()=>practiceDone(()=>present(['🍎','🚗','🔑'],true),real),400)}else{let c=seq.filter((x,i)=>x===resp[i]).length;results.push(c);add({test:'picture_sequence_memory',row_type:'ROUND',round:round+1,target_sequence:seq.join('|'),response_sequence:resp.join('|'),correct_positions:c,total:6});round++;if(round<3){test.innerHTML=`<div class="center"><h2>Runde ${round} afsluttet</h2><button id="next-round">NÆSTE RUNDE</button></div>`;q('#next-round').onclick=realRound}else{add({test:'picture_sequence_memory',row_type:'SUMMARY',rounds:3,round_1_correct:results[0],round_2_correct:results[1],round_3_correct:results[2],correct_positions:results.reduce((a,b)=>a+b,0),total:18});nextButton(5)}}}})}
function realRound(){present(P.psmt.seq[round],false)}function real(){round=0;results=[];realRound()}
intro('Picture Sequence Memory','<p>Se billederne ét ad gangen. Når de er færdige med at blive vist, trykker du på dem i samme rækkefølge. Du kan bruge så lang tid, du vil på at svare i prøveforsøget.</p>',()=>present(['🍎','🚗','🔑'],true))}
})();