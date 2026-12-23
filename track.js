/* Quiet local usage tracking. No popups, no third-party analytics.
   Events are queued in localStorage and retried if the home server is briefly unreachable. */
(function(){
var QKEY="judy_track_q";
var game=gameName();
var sessionId=makeId();
var visibleMs=0;
var visibleSince=document.visibilityState==="hidden"?0:Date.now();
var lostSent=false;
var ended=false;

function gameName(){
  var path=(location.pathname||"").split("/").pop()||"index.html";
  if(path.indexOf("mahjong")===0)return "mahjong";
  if(path.indexOf("tilematch")===0)return "tilematch";
  if(path.indexOf("solitaire")===0)return "solitaire";
  if(path.indexOf("balloons")===0)return "balloons";
  return "hub";
}
function makeId(){
  return Date.now().toString(36)+"-"+Math.random().toString(36).slice(2,10);
}
function apiUrl(){
  var path=location.pathname||"/";
  var base=path.replace(/\/[^\/]*$/, "/");
  if(base.charAt(base.length-1)!=="/")base+="/";
  return base+"api/events";
}
function nowIso(){return new Date().toISOString()}
function scoreNow(){
  try{if(window.Fun&&Fun.score)return Fun.score()}catch(e){}
  return null;
}
function readQueue(){
  try{var q=JSON.parse(localStorage.getItem(QKEY)||"[]");return q&&q.length?q:[]}catch(e){return []}
}
function writeQueue(q){
  try{localStorage.setItem(QKEY,JSON.stringify(q.slice(-200)))}catch(e){}
}
function addVisible(){
  if(!visibleSince)return;
  visibleMs+=Math.max(0,Date.now()-visibleSince);
  visibleSince=document.visibilityState==="hidden"?0:Date.now();
}
var lastStart=0;
function track(type, extra){
  extra=extra||{};
  addVisible();
  var ev={
    id:makeId(),
    type:type,
    game:game,
    sessionId:sessionId,
    ts:nowIso(),
    score:extra.score!=null?extra.score:scoreNow(),
    durationMs:Math.round(visibleMs),
    meta:extra.meta||null
  };
  var q=readQueue();
  q.push(ev);
  writeQueue(q);
  flush(false);
}
function flush(useBeacon){
  var q=readQueue();
  if(!q.length)return;
  var body=JSON.stringify({events:q});
  var url=apiUrl();
  if(useBeacon&&navigator.sendBeacon){
    try{
      var blob=new Blob([body],{type:"application/json"});
      if(navigator.sendBeacon(url,blob)){writeQueue([]);return}
    }catch(e){}
  }
  if(!window.fetch)return;
  fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:body,keepalive:true,credentials:"same-origin"})
    .then(function(r){
      if(!r.ok)return;
      var sent={};
      for(var i=0;i<q.length;i++)sent[q[i].id]=1;
      writeQueue(readQueue().filter(function(ev){return !sent[ev.id]}));
    })
    .catch(function(){});
}
function endSession(){
  if(ended)return;
  ended=true;
  addVisible();
  if(game==="tilematch")maybeLose();
  track("session_end",{score:scoreNow()});
  flush(true);
}
function maybeLose(){
  try{
    if(lostSent||!window.st||!st.tray)return;
    var left=(st.tiles||[]).filter(function(t){return !t.gone}).length;
    if(st.tray.length>=7&&left>0){
      lostSent=true;
      track("game_lose",{score:scoreNow()});
    }
  }catch(e){}
}
function wrapFun(){
  if(!window.Fun||Fun.__tracked)return;
  Fun.__tracked=true;
  var newGame=Fun.newGame;
  var finish=Fun.finish;
  Fun.newGame=function(){
    lostSent=false;
    var result=newGame.apply(this,arguments);
    var now=Date.now();
    if(now-lastStart>1000)track("game_start",{score:0});
    lastStart=now;
    return result;
  };
  Fun.finish=function(opts){
    var state=null;
    try{state=Fun.state&&Fun.state()}catch(e){}
    var already=state&&state.done;
    var result=finish.apply(this,arguments);
    if(!already)track("game_win",{score:scoreNow()});
    return result;
  };
}

addVisible();
wrapFun();
track("page_open");
track("session_start");

document.addEventListener("visibilitychange",function(){
  if(document.visibilityState==="hidden"){
    addVisible();
    track("heartbeat",{score:scoreNow()});
  }else{
    visibleSince=Date.now();
    ended=false;
  }
});
window.addEventListener("pagehide",endSession);
window.addEventListener("online",function(){flush(false)});
setInterval(function(){
  if(document.visibilityState==="hidden")return;
  addVisible();
  track("heartbeat",{score:scoreNow()});
},30000);
setInterval(function(){flush(false)},15000);

var newBtn=document.getElementById("new");
if(newBtn&&game==="tilematch"){
  newBtn.addEventListener("click",function(){maybeLose()},true);
}
})();
