"use strict";
const $ = id => document.getElementById(id);
let data = JSON.parse($("seed").textContent);
const live = data.live;
let page = "home", person = "", scope = "all", active = null, term = "";
const names = {codex:"Codex",cursor:"Cursor",antigravity:"Antigravity"};
const display = name => Object.hasOwn(names,name) ? names[name] : name;
const h = s => String(s ?? "").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
const paths = {
 home:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
 input:'<path d="M3 14l3-9h12l3 9v5a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1zM3 14h5l2 3h4l2-3h5"/>',
 topics:'<path d="M9 17H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-4l-6 4zM7.5 9h9M7.5 12h5"/>',
 timeline:'<path d="M3 12a9 9 0 1 0 2-6L3 8m0-5v5h5m4-1v5l3 2"/>',
 handoff:'<path d="M3 7h17l-4-4M21 17H4l4 4"/>',
 shield:'<path d="M12 2l8 3v6c0 5-4.5 9-8 11-3.5-2-8-6-8-11V5zM8 12l3 3 5-6"/>',
 search:'<circle cx="10" cy="10" r="7"/><path d="m16 16 5 5"/>',
 sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"/>',
 moon:'<path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z"/>',
 next:'<path d="M9 5l7 7-7 7"/>', arrow:'<path d="M4 12h16m-6-6 6 6-6 6"/>',
 close:'<path d="M5 5l14 14m0-14L5 19"/>',
 check:'<path d="M5 12l5 5L20 7"/>',
 progress:'<path d="M2 13h4l3-9 5 16 3-11 2 4h3"/>',
 radar:'<circle cx="12" cy="12" r="2"/><path d="M8 7a6 6 0 0 0 0 10M16 7a6 6 0 0 1 0 10M5 4a10 10 0 0 0 0 16M19 4a10 10 0 0 1 0 16"/>',
 question:'<path d="M9 9a3 3 0 1 1 4 3c-1 .5-1 1-1 2m0 3h.01"/><circle cx="12" cy="12" r="9"/>',
 send:'<path d="M3 9l18-6-6 18-3-9-9-3zM12 12l9-9"/>',
 copy:'<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 5V4a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h1"/>',
 dot:'<circle cx="12" cy="12" r="4" fill="currentColor"/>',
 issue:'<path d="M12 3L2 20h20zM12 10v4m0 3h.01"/>',
 folder:'<path d="M3 7a2 2 0 0 1 2-2h4l3 3h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
};
function icon(name,size=18) {
 return '<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+paths[name]+'</svg>';
}
function paint(name) {
 const member=data.members.find(m=>m.name===name);
 const id=Object.hasOwn(names,name) ? name : member?.client;
 return id==="codex" ? 0 : id==="cursor" ? 1 : id==="antigravity" ? 2 : 3;
}
const hues=["#ff895d","#b69aff","#70dfce","#7ab9ff"];
let serial=0;
function robot(name, big=false) {
 const i=paint(name), tint=hues[i], id='a'+(++serial);
 const eye=[
  '<rect x="42" y="44" width="6" height="13" rx="3"/><rect x="68" y="44" width="6" height="13" rx="3"/><path d="M53 57q5 5 10 0" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>',
  '<path d="m40 45 7 6-7 6m22 0h11" stroke="currentColor" fill="none" stroke-width="4.7" stroke-linejoin="round" stroke-linecap="round"/>',
  '<path d="M39 54q5-12 11 0m15 0q6-12 11 0" stroke="currentColor" stroke-width="4" fill="none" stroke-linecap="round"/><circle cx="36" cy="57" r="2" opacity=".65"/><circle cx="79" cy="57" r="2" opacity=".65"/>',
  '<circle cx="44" cy="50" r="4"/><circle cx="72" cy="50" r="4"/>'
 ][i];
 const antenna=i===1 ? '<path d="M29 30l-4-15 18 10M87 30l4-15-18 10" fill="url(#'+id+')" stroke="'+tint+'" stroke-width="3" stroke-linejoin="round"/>' :
  '<path d="M58 24V12" stroke="'+tint+'" stroke-width="4"/><circle cx="58" cy="10" r="5" fill="'+tint+'"/><circle cx="56.6" cy="8.5" r="1.4" fill="white"/>';
 return '<svg class="bot" viewBox="'+(big?"0 0 116 116":"7 6 102 94")+'" aria-hidden="true">'+
 '<defs><linearGradient id="'+id+'" x1=".2" y1="0" x2=".7" y2="1"><stop stop-color="#fff"/><stop stop-color="'+tint+'" offset=".4"/><stop stop-color="'+tint+'" offset=".78"/><stop stop-color="#514171" offset="1"/></linearGradient><linearGradient id="'+id+'v" x2=".2" y2="1"><stop stop-color="#494960"/><stop stop-color="#111322" offset=".68"/></linearGradient></defs>'+
 (big?'<ellipse cx="58" cy="103" rx="36" ry="5" opacity=".22" fill="#080a1c"/><g fill="url(#'+id+')"><rect x="34" y="69" width="48" height="31" rx="15"/><rect x="20" y="75" width="12" height="19" rx="6" transform="rotate(20,26,84)"/><rect x="84" y="75" width="12" height="19" rx="6" transform="rotate(-20,90,84)"/></g><path stroke="#fff" stroke-width="3" stroke-linecap="round" d="M53 87h10"/>':'')+
 '<g class="head">'+antenna+'<rect x="9" y="40" width="98" height="26" rx="11" fill="url(#'+id+')"/>'+
 '<rect x="16" y="21" width="84" height="58" rx="24" fill="url(#'+id+')" stroke="'+tint+'" stroke-width="1.3"/>'+
 '<rect x="24" y="30" width="68" height="40" rx="17" fill="url(#'+id+'v)" stroke="white" stroke-opacity=".5" stroke-width="2"/>'+
 '<path d="M33 39q3-5 12-5h23" stroke="white" opacity=".15" stroke-width="2.5" stroke-linecap="round" fill="none"/>'+
 '<g color="'+tint+'" fill="currentColor">'+eye+'</g></g></svg>';
}
function av(name) {return '<span class="av c'+paint(name)+'" title="'+h(display(name))+'">'+robot(name)+'</span>'}
const labels={input:"待确认",waiting:"等待回复",done:"已完成",issue:"未送达或异常",idle:"已配对"};
const verbs={question:"发起讨论",ask:"发起反问",reply:"已回复",progress:"更新进度",blocked:"遇到阻碍",handoff:"交接工作",unavailable:"未发送"};
const states=["input","issue","waiting","done"];
function stat(list) {return states.find(s=>list.includes(s))||"idle"}
function badge(status, label) {return '<span class="badge '+status+'"><i></i>'+h(label||labels[status])+'</span>'}
function clock(t) {return new Date(t*1000).toLocaleTimeString("zh-CN",{hour:"2-digit",minute:"2-digit",hour12:false})}
function since(t) {
 const sec=Math.floor((data.generated-t));
 if(sec<60)return "刚刚";
 if(sec<3600)return Math.floor(sec/60)+" 分钟前";
 if(sec<86400)return Math.floor(sec/3600)+" 小时前";
 return new Date(t*1000).toLocaleDateString("zh-CN");
}
// A newer attempt on the same route supersedes a known unsent attempt.
// Questions, open deliveries and uncertain dispatches still need attention.
function activeStates(items, member) {
 const seen=new Set(), flags=[];
 for(const item of items) {
   for(const [peer,status] of Object.entries(item.states)){
     if(member && peer!==member)continue;
     const route=JSON.stringify([item.topic,item.sender,peer]);
     if(seen.has(route)&&item.events.some(e=>e.by===peer&&e.type==="unavailable")) continue;
     seen.add(route);
     flags.push(status);
   }
 }
 return flags;
}
function groupItems(items) {
 const groups=new Map();
 for (const item of items){
   if(!groups.has(item.topic)) groups.set(item.topic,{title:item.topic,rounds:[],people:new Set(),history:[]});
   const g=groups.get(item.topic);
   g.rounds.push(item);
   for(const who of [item.sender,...item.targets])g.people.add(who);
   for(const ev of item.events)g.history.push({...ev,title:item.topic,key:item.key,to:item.targets,open:item.states[ev.by]==="input"});
 }
 return [...groups.values()].map(g=>{
    g.history.sort((a,b)=>b.time-a.time);
    g.people=[...g.people];
    g.status=stat(activeStates(g.rounds));
    g.transfer=g.history.some(e=>e.type==="handoff");
    return g;
 });
}
function allPeople() {
 return data.members.map(m=>m.name).sort((a,b)=>a===data.me?-1:b===data.me?1:paint(a)-paint(b)||a.localeCompare(b));
}
function personStatus(name) {
 if (name===data.me) return "self";
 return stat(activeStates(data.items,name));
}
function personText(name) {
 const s=personStatus(name);
 return s==="self"?"当前身份":s==="input"?"等待你确认":s==="done"?"已回复":s==="waiting"?"等待回复":labels[s];
}
const sections={home:"协作总览",input:"待我确认",topics:"讨论记录",handoff:"工作交接",timeline:"活动时间线"};
function sidebar(groups) {
 $("project").textContent=data.project;
 $("projectIcon").innerHTML=icon("folder",21);
 $("total").textContent=data.members.length;
 $("shield").innerHTML=icon("shield",22);
 $("version").textContent="v"+data.version;
 const needs=groups.filter(g=>g.status==="input"||g.status==="issue").length;
 $("nav").innerHTML=Object.entries(sections).map(([id,name])=>'<button data-page="'+id+'" class="'+(page===id?'selected':'')+'">'+icon(id,19)+name+(id==="input"&&needs?'<em>'+needs+'</em>':'')+'</button>').join("");
 $("people").innerHTML=allPeople().map(who=>'<button data-person="'+h(who)+'" class="'+(who===person?'picked':'')+'" title="按成员筛选">'+av(who)+'<span>'+h(display(who))+'</span>'+(who===data.me?'<small>我</small>':'')+'<i class="led '+personStatus(who)+'"></i></button>').join("");
 $("mode").textContent=data.demo?"示例项目":live?"实时":"快照";
 $("heading").textContent=sections[page];
 document.title=sections[page]+" · AgentRoom";
 $("theme").innerHTML=icon(document.body.classList.contains("night")?"sun":"moon",19);
}
function constellation(groups) {
 if(page!=="home"||term||person){ $("network").innerHTML="";return; }
 let people=allPeople().slice(0,3);
 if(people.length===3) people=[people[1],people[0],people[2]];
 const partners=people.filter(name=>name!==data.me);
 const tracks=partners.map((name,i)=>{
   const start=people.length===2?25:50,end=people.length===2?75:(i?83.33:16.67);
   const middle=(start+end)/2;
   const linked=data.items.some(t=>(t.sender===name&&t.targets.includes(data.me))||(t.sender===data.me&&t.targets.includes(name)));
   if(!linked) return "";
   const line="M"+(start*10)+" 75 C"+(middle*10)+" 10 "+(middle*10)+" 140 "+(end*10)+" 75";
   const color=hues[paint(name)];
   return '<svg class="track" viewBox="0 0 1000 150" preserveAspectRatio="none" aria-hidden="true"><path d="'+line+'" stroke="'+color+'" opacity=".36" fill="none" stroke-width="1.6"/><path class="pulse" d="'+line+'" stroke="'+color+'" stroke-linecap="round" stroke-dasharray="3 11" stroke-width="3" fill="none"/></svg>'+
     '<span class="packet" style="left:'+middle+'%;color:'+color+'">'+icon(personStatus(name)==="input"?"question":personStatus(name)==="waiting"?"progress":"topics",16)+'</span>';
 }).join("");
 const nodes=people.map(name=>'<button class="node '+(name===data.me?"mine":"")+'" style="--glow:'+hues[paint(name)]+'" data-person="'+h(name)+'" title="查看 '+h(display(name))+' 参与的讨论"><span class="unit">'+robot(name,true)+'</span><b>'+h(display(name))+'</b><span class="state '+personStatus(name)+'"><i></i>'+h(personText(name))+'</span></button>').join("");
 $("network").innerHTML='<section class="sky"><div class="constellation"><div class="skytitle">'+icon("radar",19)+'协作网络</div><div class="counts">'+data.members.length+' 位成员 <span>·</span> '+groups.length+' 个主题</div></div><div class="orbit">'+tracks+nodes+'</div></section>';
}
function activity(list, full=false) {
 if(!list.length)return empty("还没有动态");
 return '<div class="feed">'+list.map(e=>'<button class="event" data-topic="'+h(e.title)+'">'+av(e.by)+'<span class="act"><span><b>'+h(display(e.by))+'</b> '+verbs[e.type]+'</span><time>'+h(full?new Date(e.time*1000).toLocaleDateString("zh-CN")+" "+clock(e.time):clock(e.time))+'</time><strong>'+h(e.title)+'</strong><span class="excerpt">'+h(e.text)+'</span></span></button>').join("")+'</div>';
}
function empty(label) {return '<div class="empty">'+icon("topics",32)+'<p>'+label+'</p></div>'}
function details(g) {
 const type=g.status==="input"?"question":g.status==="issue"?"issue":g.transfer?"handoff":g.status==="waiting"?"progress":"topics";
 const story=g.history[0];
 const subtitle=g.status==="input"?g.history.find(e=>e.open&&(e.type==="ask"||e.type==="blocked"))?.text:story.text;
 return '<button class="discussion" data-topic="'+h(g.title)+'"><span class="tile '+(g.transfer?"purple":g.status)+'">'+icon(type,21)+'</span><span class="dtext"><span class="dtitle"><strong>'+h(g.title)+'</strong>'+badge(g.status)+'</span><span class="excerpt">'+h(subtitle||story.text)+'</span></span><span class="dside"><time>'+h(since(story.time))+'</time><span class="pile">'+g.people.slice(0,4).map(av).join("")+(g.people.length>4?"+"+(g.people.length-4):"")+'</span></span>'+icon("next",15)+'</button>';
}
function tabbar(items) {
 const tabs={all:"全部",input:"待确认",waiting:"等待回复",done:"已完成",issue:"异常"};
 return '<div class="tabs">'+Object.entries(tabs).map(([key,label])=>{
   const n=items.filter(g=>key==="all"||g.status===key).length;
   if(!n&&key!=="all"&&scope!==key)return "";
   return '<button data-scope="'+key+'" class="'+(scope===key?"on":"")+'">'+label+' <span>'+n+'</span></button>';
 }).join("")+'</div>';
}
function matches(group) {
 const names=group.people.map(display);
 return (!person||group.people.includes(person))&&(!term||[group.title,...names,...group.history.map(e=>e.text)].some(v=>String(v).toLowerCase().includes(term)));
}
function render() {
 if (document.body.classList.contains("desktop") && desk.globalView()) return;
 const groups=groupItems(data.items);
 sidebar(groups);
 if (document.body.classList.contains("desktop")) desk.projectHeader();
 constellation(groups);
 let list=groups.filter(matches);
 if(page==="input")list=list.filter(g=>["input","issue"].includes(g.status));
 if(page==="handoff")list=list.filter(g=>g.transfer);
 const events=list.flatMap(g=>g.history).sort((a,b)=>b.time-a.time);
 let intro=person?'<button class="filter" data-person="'+h(person)+'">'+av(person)+h(display(person))+icon("close",14)+'</button>':"";
 if(term)intro+='<button class="filter" data-reset="yes">'+icon("search",15)+h(term)+icon("close",14)+'</button>';
 let html=intro?'<div class="filters">'+intro+'</div>':"";
 const shown=list.filter(g=>scope==="all"||g.status===scope);
 const home=page==="home"&&!term&&!person;
 const rows=shown.map(details).join("")||empty("没有匹配的讨论");
 const more=(page,label)=>'<button class="more" data-page="'+page+'">'+label+icon("arrow",14)+'</button>';
 if(page==="timeline"){
   html+='<section class="panel full"><div class="panel-title"><h2>全部动态 <span>'+events.length+'</span></h2></div>'+activity(events,true)+'</section>';
 } else{
   html+='<div class="'+(home?"columns":"")+'"><section class="panel"><div class="panel-title"><h2>'+(home?"最近讨论":page==="input"?"需要关注的讨论":page==="handoff"?"交接记录":"主题列表")+' <span>'+list.length+'</span></h2>'+(home?more("topics","查看全部"):"")+'</div>';
   if(page!=="input")html+=tabbar(list);
   html+='<div class="threads">'+rows+'</div></section>';
   if(home)html+='<section class="panel activity"><div class="panel-title"><h2>最近动态</h2>'+more("timeline","时间线")+'</div>'+activity(events.slice(0,5))+'</section>';
   html+='</div>';
 }
 $("content").innerHTML=html;
 $("footnote").textContent=(data.demo?"演示数据 · 不连接真实会话":live||document.body.classList.contains("desktop")?"仅在此页面可见时自动更新":"本地快照")+"   /   "+new Date(data.generated*1000).toLocaleString("zh-CN",{hour12:false})+"   /   最近 80 轮";
 if(active)openThread(active,true);
}
function openThread(title,refresh=false) {
 const g=groupItems(data.items).find(t=>t.title===title);
 if(!g){closeThread();return;}
 active=title;
 const box=$("detail");
 let history="";
 const previous=box.querySelector(".chat")?.scrollTop;
 for(const item of [...g.rounds].reverse()){
   history+='<div class="divider"><span>'+h(item.key||"讨论")+'</span>'+h(new Date(item.events[0].time*1000).toLocaleDateString("zh-CN"))+'</div>';
   for(const ev of item.events){
     const directed=["question","handoff"].includes(ev.type);
     history+='<div class="entry">'+av(ev.by)+'<div><div class="by"><b>'+h(display(ev.by))+'</b><span>'+verbs[ev.type]+'</span><time>'+clock(ev.time)+'</time></div>'+
      (directed?'<div class="to">发给 '+h(ev.to||item.targets.map(display).join("、"))+'</div>':'')+
      '<div class="bubble '+ev.type+'">'+h(ev.text)+'</div></div></div>';
   }
 }
 const pane='<div class="topic-head"><div><small>讨论详情</small><h2>'+h(title)+'</h2></div><button class="icon" data-dismiss="x" aria-label="关闭详情">'+icon("close")+'</button></div>'+
   '<div class="topic-meta">'+badge(g.status)+'<span>'+g.rounds.length+' 轮讨论</span><span>'+g.people.length+' 位成员</span></div><div class="chat">'+history+'</div>'+
   '<div class="bottom"><span>只读 · 在原客户端继续讨论</span><button class="copy" data-copy="yes">'+icon("copy",15)+'复制记录</button></div>';
 if(refresh&&box.dataset.revision===String(g.history[0].time)+"|"+g.status+"|"+g.history.length)return;
 box.dataset.revision=String(g.history[0].time)+"|"+g.status+"|"+g.history.length;
 box.innerHTML=pane;
 if(!box.open)box.showModal();
 if(document.body.classList.contains("desktop")) desk.seen(g);
 const chat=box.querySelector(".chat");
 chat.scrollTop=refresh?previous||0:chat.scrollHeight;
}
function closeThread(){active=null;$("detail").close()}
async function copyThread(button) {
 const group=groupItems(data.items).find(g=>g.title===active);
 const text=group.title+"\n"+[...group.history].reverse().map(ev=>display(ev.by)+" · "+verbs[ev.type]+"\n"+ev.text).join("\n\n");
 try{await navigator.clipboard.writeText(text);button.textContent="已复制"}catch{
   const range=document.createRange();range.selectNodeContents($("detail").querySelector(".chat"));
   const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
   button.textContent="已选中，请手动复制";
 }
}
document.addEventListener("click",e=>{
 const b=e.target.closest("button");
 if(!b)return;
 if(document.body.classList.contains("desktop")&&desk.click(b))return;
 const d=b.dataset;
 if(d.page){page=d.page;person="";term="";$("query").value="";scope="all";window.scrollTo(0,0)}
 else if("person" in d){person=person===d.person?"":d.person;page="home";scope="all"}
 else if("scope" in d)scope=d.scope;
 else if(d.reset){term="";$("query").value=""}
 else if("topic" in d)return openThread(d.topic);
 else if(d.dismiss)return closeThread();
 else if(d.copy)return copyThread(b);
 else if(b.id==="theme")document.body.classList.toggle("night");
 else return;
 render();
});
$("detail").addEventListener("cancel",()=>{active=null});
$("detail").addEventListener("click",e=>{if(e.target===$("detail")&&e.clientX<$("detail").getBoundingClientRect().left)closeThread()});
$("query").addEventListener("input",e=>{term=e.target.value.trim().toLowerCase();scope="all";render()});
document.addEventListener("keydown",e=>{
 if(document.body.classList.contains("desktop")&&desk.key(e))return;
 if(active)return;
 if(e.key==="/"&&document.activeElement!==$("query")){e.preventDefault();$("query").focus()}
 if(e.key==="Escape"){term="";$("query").value="";$("query").blur();render()}
});
$("glass").innerHTML=icon("search",17);
if(!document.body.classList.contains("desktop"))render();
async function refresh(){
 if(document.hidden)return;
 try {
   const res=await fetch("./data",{cache:"no-store",signal:AbortSignal.timeout(3800)});
   if(!res.ok)throw Error();
   data=await res.json();$("connection").hidden=true;render();
 }catch{
   $("connection").hidden=false;
   $("connection").textContent="连接已暂停，当前显示上次读取的记录。请核对面板服务和项目配对。";
 }
}
if(live&&!data.demo)setInterval(refresh,5000);
