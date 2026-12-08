/* Judy's Games - friendly scoring, milestone banners and pretend competitors.
   Everything here is local to the tablet (localStorage only, no network, no real players).
   Banners are NEVER interactive: they ignore all touches (pointer-events:none), have no
   close button, and fade away on their own after about 3 seconds. */
(function(){
var NAMES=["Martha","Bill","Dot","Earl","Ruth","Hank","June","Walt"];
var FACT=[1.18,1.07,0.97,0.86,0.72],EXPS=[0.7,0.85,1,1.2,1.45];
var CFG={},S=null,cur=null,strip=null,box=null,queue=[],busy=false,synced=false,lastSlip=0,bestAtStart=0;
function rnd(a,b){return a+Math.random()*(b-a)}
function shuf(a){a=a.slice();for(var i=a.length-1;i>0;i--){var j=Math.floor(Math.random()*(i+1));var x=a[i];a[i]=a[j];a[j]=x}return a}
function key(){return "judy_fun_"+CFG.id}
function save(){try{localStorage.setItem(key(),JSON.stringify(S))}catch(e){}}
function ord(n){return n+(n===1?"st":n===2?"nd":n===3?"rd":"th")}
function score(){return cur?Math.round(cur.base+cur.bonus):0}
function oppScore(o){if(!cur)return 0;
 if(CFG.mode==="drift"){var b=cur.pops*10;return Math.max(0,Math.round(b*(o.k+0.15*Math.sin(cur.pops/o.la+o.ph))))}
 return Math.round(o.t*Math.pow(Math.max(0,Math.min(1,cur.p)),o.e)/5)*5}
function table(){var me=score();var rows=cur.opps.map(function(o){return {n:o.n,s:oppScore(o),me:false}});
 rows.push({n:"You",s:me,me:true});
 rows.sort(function(a,b){return b.s-a.s||(a.me?-1:b.me?1:0)});return rows}
function myRank(rows){for(var i=0;i<rows.length;i++)if(rows[i].me)return i+1}

/* ---------- styles + elements ---------- */
function css(){var s=document.createElement("style");s.textContent=
".fun-strip{position:relative;z-index:5;display:flex;gap:8px;justify-content:center;align-items:center;height:48px;overflow:hidden;padding:4px 8px;background:rgba(10,30,20,.88);font-family:Verdana,Arial,sans-serif;pointer-events:none}"+
".fun-strip span{white-space:nowrap;font-size:21px;font-weight:bold;color:#fff;background:rgba(255,255,255,.14);border-radius:10px;padding:4px 12px;transition:background .4s}"+
".fun-strip span.me{background:#ffd94a;color:#111}"+
".fun-strip span.lbl{background:none;color:#fdf3c8;font-weight:normal;padding:4px 2px}"+
".fun-box{position:fixed;left:0;right:0;top:3px;z-index:10000;display:flex;justify-content:center;pointer-events:none}"+
".fun-toast{max-width:92vw;background:#fffbe6;color:#111;border:5px solid #e0a800;border-radius:20px;padding:8px 26px;font:bold 34px/1.2 Verdana,Arial,sans-serif;text-align:center;box-shadow:0 8px 30px rgba(0,0,0,.45);pointer-events:none;animation:funfade 3s ease forwards}"+
".fun-toast.big{border-color:#2e9a6a;background:#f2fff4;font-size:36px}"+
".fun-toast.verse{font-size:28px;line-height:1.35;padding:14px 28px;max-width:94vw;min-width:min(780px,92vw)}"+
".fun-toast.soft{border-color:#7aa7d9;background:#f4f8ff}"+
"@keyframes funfade{0%{opacity:0;transform:translateY(-20px) scale(.9)}10%{opacity:1;transform:none}80%{opacity:1}100%{opacity:0;transform:translateY(-10px)}}"+
".fun-cv{position:fixed;inset:0;z-index:9999;pointer-events:none}";
document.head.appendChild(s)}
function build(){css();strip=document.createElement("div");strip.className="fun-strip";strip.id="funStrip";strip.setAttribute("aria-live","off");
 var bar=document.querySelector(".bar");if(bar&&bar.parentNode)bar.parentNode.insertBefore(strip,bar.nextSibling);else document.body.insertBefore(strip,document.body.firstChild);
 box=document.createElement("div");box.className="fun-box";box.id="funBox";document.body.appendChild(box);
 addEventListener("resize",render)}
function render(){if(!strip||!cur)return;var rows=table(),r=myRank(rows);
 var fit=Math.max(3,Math.min(rows.length,Math.floor((innerWidth-150)/150)));var lo=Math.max(0,Math.min(r-1-Math.floor((fit-1)/2),rows.length-fit));
 var h='<span class="lbl">'+(CFG.mode==="drift"?"Scores":"This game")+':</span>';
 for(var i=lo;i<lo+fit;i++){var x=rows[i];h+='<span class="'+(x.me?"me":"")+'">'+(i===0?"🥇 ":(i+1)+". ")+(x.me?"⭐ You":x.n)+" "+x.s.toLocaleString()+"</span>"}
 strip.innerHTML=h}

/* ---------- non-interactive banners ---------- */
function chime(big){try{if(localStorage.getItem("judy_sound")!=="1")return;var A=window.__funAC=window.__funAC||new (window.AudioContext||window.webkitAudioContext)();
 (big?[523,659,784,1047]:[659,880]).forEach(function(f,i){var o=A.createOscillator(),g=A.createGain();o.type="sine";o.frequency.value=f;var t=A.currentTime+i*0.12;g.gain.setValueAtTime(0.0001,t);g.gain.exponentialRampToValueAtTime(0.06,t+0.03);g.gain.exponentialRampToValueAtTime(0.0001,t+0.4);o.connect(g);g.connect(A.destination);o.start(t);o.stop(t+0.45)})}catch(e){}}
function confetti(n){var c=document.createElement("canvas");c.className="fun-cv";c.width=innerWidth;c.height=innerHeight;document.body.appendChild(c);var x=c.getContext("2d");
 var C=["#e63946","#ffb703","#2a9d8f","#457b9d","#9b5de5","#06d6a0","#f4a261"],P=[];for(var i=0;i<n;i++)P.push({x:Math.random()*c.width,y:-20-Math.random()*c.height*0.3,vx:rnd(-1.5,1.5),vy:rnd(2,5),s:rnd(8,16),r:Math.random()*6,c:C[i%C.length]});
 var t0=performance.now();(function f(t){var k=(t-t0)/2400;x.clearRect(0,0,c.width,c.height);x.globalAlpha=Math.max(0,1-k*k);
 P.forEach(function(p){p.x+=p.vx;p.y+=p.vy;p.r+=0.1;x.save();x.translate(p.x,p.y);x.rotate(p.r);x.fillStyle=p.c;x.fillRect(-p.s/2,-p.s/4,p.s,p.s/2);x.restore()});
 if(k<1)requestAnimationFrame(f);else c.remove()})(t0)}
var afterCb=null;
function after(fn){afterCb=fn;if(!busy&&!queue.length){var f=afterCb;afterCb=null;if(f)setTimeout(f,0)}}
function next(){if(!queue.length){busy=false;var f=afterCb;afterCb=null;if(f)f();return}busy=true;var m=queue.shift();var d=document.createElement("div");d.className="fun-toast"+(m.big?" big":"")+(m.soft?" soft":"")+(m.verse?" verse":"");d.innerHTML=m.t;
 var dur=m.dur||(queue.length?2200:3000);d.style.animationDuration=dur+"ms";box.innerHTML="";box.appendChild(d);if(m.conf)confetti(m.big?90:35);if(!m.soft)chime(m.big);
 setTimeout(function(){d.remove();next()},dur+50)}
function say(t,o){o=o||{};var m={t:t,big:!!o.big,soft:!!o.soft,conf:o.conf!==false&&!o.soft,dur:o.dur,verse:!!o.verse};
 if(o.flush)queue=queue.filter(function(q){return q.big||q.verse});
 queue.push(m);while(queue.length>4){var i=queue.findIndex(function(q){return !q.big&&!q.verse});queue.splice(i<0?0:i,1)}
 if(!busy)next()}

/* ---------- game lifecycle ---------- */
function newGame(){var exp=[CFG.expected].concat((S.finals||[]).slice(-5));exp=exp.reduce(function(a,b){return a+b},0)/exp.length;
 var d=rnd(-0.16,0.12),names=shuf(NAMES).slice(0,5),fs=shuf(FACT),es=shuf(EXPS);
 cur={base:0,bonus:0,p:0,pops:0,mile:0,q:0,streak:0,last:0,rank:6,bestShown:false,done:false,round:0,opps:names.map(function(n,i){var f=fs[i]*(1+d)*rnd(0.94,1.06);
  return {n:n,t:Math.round(exp*f/5)*5,e:es[i],k:f,ph:Math.random()*6.28,la:rnd(18,45)}})};
 bestAtStart=S.best||0;cur.rank=myRank(table());S.cur=cur;save();render()}
function update(o){if(!cur)newGame();var rows0=table(),r0=myRank(rows0),before={};rows0.forEach(function(x){before[x.n]=x.s});
 var prevBase=cur.base,silent=!synced;synced=true;
 if(o.base!=null)cur.base=o.base;if(o.p!=null)cur.p=o.p;if(o.pops!=null)cur.pops=o.pops;
 var up=cur.base>prevBase,now=Date.now();
 if(up&&!silent&&!cur.done){
  cur.streak=(now-cur.last<(CFG.gap||12000))?cur.streak+1:1;cur.last=now;
  if(cur.streak>=(CFG.bonusFrom||3))cur.bonus+=(CFG.bonusPer||5);
  var sm=CFG.streakMarks||[3,5,8,12,20,30,40,50];if(sm.indexOf(cur.streak)>=0)say("🔥 "+cur.streak+" in a row! Bonus points!")}
 var sc=score(),M=CFG.miles||[];
 if(silent){while(cur.mile<M.length&&sc>=M[cur.mile])cur.mile++;cur.q=Math.floor(cur.p*4);cur.rank=myRank(table());S.cur=cur;save();render();return}
 if(!cur.done){var hit=null;while(cur.mile<M.length&&sc>=M[cur.mile]){hit=M[cur.mile];cur.mile++}
  if(hit)say("🌟 "+hit.toLocaleString()+" points!");
  if(CFG.mode!=="drift"){var q=Math.floor(cur.p*4);if(q>cur.q&&q<4){say(["","🌼 A quarter of the way!","🌼 Halfway there!","🌼 Three quarters done!"][q],{conf:false})}if(q>cur.q)cur.q=q}
  if(bestAtStart>0&&!cur.bestShown&&sc>bestAtStart){cur.bestShown=true;say("🏅 New personal best!",{big:true})}
  if(CFG.mode==="drift"&&cur.pops>=(cur.round+1)*(CFG.roundSize||50)){cur.round++;var rr=myRank(table());say("🎈 Round "+cur.round+" done! You're in "+ord(rr)+" place.",{big:rr===1})}}
 var rows=table(),r=myRank(rows);
 if(!cur.done&&r<r0){var passed=rows.filter(function(x){return !x.me&&before[x.n]>before.You&&x.s<=sc});var nm=passed.length?passed[passed.length-1].n:"someone";
  say("You passed "+nm+"! You're in "+ord(r)+" place!"+(r===1?" 🥇":""),{big:r===1})}
 else if(!cur.done&&r>r0&&up&&now-lastSlip>30000&&(CFG.mode==="drift"?cur.pops>=20:cur.p>=0.3)){lastSlip=now;var ah=rows[r-2];say(ah.n+" slipped just ahead. You can catch "+(["Martha","Dot","Ruth","June"].indexOf(ah.n)>=0?"her":"him")+"! 🙂",{soft:true})}
 cur.rank=r;if(CFG.mode==="drift"&&sc>(S.best||0))S.best=sc;S.cur=cur;save();render()}
function finish(o){o=o||{};if(!cur||cur.done)return;if(!synced){synced=true}cur.done=true;cur.p=1;cur.bonus+=(CFG.winBonus||0);
 var sc=score(),rows=table(),r=myRank(rows);cur.rank=r;
 S.finals=(S.finals||[]).concat([sc]).slice(-10);S.games=(S.games||0)+1;if(r===1)S.firsts=(S.firsts||0)+1;var nb=sc>(S.best||0)&&(S.best||0)>0;if(sc>(S.best||0))S.best=sc;
 if(!o.quiet){say((CFG.winText||"🎉 You did it!")+(CFG.winBonus?" +"+CFG.winBonus+" bonus":""),{big:true,flush:true});
 if(r===1)say("🏆 You finished 1st! Wonderful game!",{big:true});
 else say("You finished "+ord(r)+"! "+rows[0].n+" won this one. Great game! 💐",{big:r<=2});
 if(nb)say("🏅 New personal best: "+sc.toLocaleString()+"!",{big:true})}
 S.cur=cur;save();render()}
function init(cfg){CFG=cfg;try{S=JSON.parse(localStorage.getItem(key()))||{}}catch(e){S={}}S.finals=S.finals||[];cur=S.cur||null;bestAtStart=S.best||0;if(cur&&cur.bestShown)bestAtStart=0;build();if(!cur)newGame();render()}
window.Fun={init:init,newGame:function(){synced=true;newGame()},update:update,finish:finish,say:say,after:after,
 h:function(){return strip?strip.offsetHeight:0},score:score,table:function(){return cur?table():[]},state:function(){return cur}};
})();
