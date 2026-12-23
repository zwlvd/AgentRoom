"use strict";
// Local-only window. No reply, dispatch, file-open or arbitrary command channel.
const desk=(()=>{
 const bridge=window.chrome?.webview;
 let book=[], current="", mode="all", inflight=false, initial=true, ready=false;
 let generated=0, selection=0, matches=[], stamp="", catalogVersion=data.version;
 const states={connected:"已接入",unpaired:"未配对",missing:"路径失效",changed:"已换绑",unavailable:"暂不可用",unlinked:"待关联"};
 const filters={all:"全部项目",connected:"已接入",unpaired:"未配对",other:"需检查",unread:"面板未读",input:"待确认",waiting:"等待回复"};
 const other=p=>!["connected","unpaired"].includes(p.status);
 const currentProject=()=>book.find(p=>p.id===current);
 function tag(p){return '<span class="tag '+p.status+'">'+states[p.status]+'</span>'}
 function badgeFor(p) {
   return (p.unread?'<i class="blue" title="面板有未读"></i>':'')+(p.input?'<em class="amber" title="待确认">'+p.input+'</em>':'');
 }
 function monogram(p) {
   const tint=parseInt(p.id.slice(0,3),16)%6;
   return '<span class="mark tint'+tint+'">'+h(Array.from(p.name.trim())[0]?.toUpperCase()||"·")+'</span>';
 }
 function pile(p){return '<span class="pile">'+p.members.slice(0,4).map(m=>av(m.name)).join("")+'</span>'}
 const storage={
   get(k){try{return localStorage.getItem(k)}catch{return null}},
   set(k,v){try{localStorage.setItem(k,v)}catch{}}
 };
 function seenKey(p,item){return "seen/"+p.id+"/"+p.me+"/"+p.generation+"/"+item.sender+"/"+item.events[0].time}
 function metrics(p){
   p.groups=groupItems(p.items);
   p.last=p.groups[0]?.history[0]?.time||0;
   p.input=0;p.unread=0;p.waiting=0;
   p.groups.forEach(g=>{
     g.unread=g.rounds.some(r=>r.unread&&r.events.at(-1).time>Number(storage.get(seenKey(p,r))||0));
     if(g.unread)p.unread++;
     if(g.status==="input")p.input++;
     if(g.status==="waiting")p.waiting++;
   });
   return p;
 }
 function seen(g){
   const p=currentProject();
   if(!p)return;
   g.rounds.forEach(r=>storage.set(seenKey(p,r),r.events.at(-1).time));
   metrics(p);
 }
 function send(action,extra={}){
   if(!bridge||inflight)return;
   inflight=true;
   bridge.postMessage({action,...extra});
 }
 function reset(){
   if(active)closeThread();
   page="home";person="";term="";scope="all";$("query").value="";
   $("fly").hidden=true;
   window.scrollTo(0,0);
 }
 function go(id="",topic=null){
   reset();current=id;mode="all";render();
   if(topic&&currentProject()?.status==="connected")openThread(topic);
 }
 function sort(a,b){
   const weight=p=>p.status==="connected"?0:p.status==="unpaired"?1:2;
   return weight(a)-weight(b)||b.input-a.input||b.unread-a.unread||b.last-a.last||a.name.localeCompare(b.name,"zh-CN");
 }
 function visible(p,filter){
   if(filter==="all")return true;
   if(filter==="other")return other(p);
   return p.status===filter||p[filter]>0;
 }
 function preview(p) {
   const g=p.groups[0];
   return '<div class="hovername">'+monogram(p)+'<b>'+h(p.name)+'</b>'+tag(p)+'</div><div class="location">'+h(p.path||"待选择原项目目录")+'</div>'+
    (g?'<div class="hoverrow">'+pile(p)+'<span>'+p.groups.length+' 个主题 · '+p.input+' 待确认</span></div><strong>'+h(g.title)+'</strong><div class="excerpt">'+h(g.history[0].text)+'</div>':
     '<div class="hoverrow">'+h(p.status==="unpaired"?"尚未建立 AgentRoom 配对，点击查看接入方式。":p.status==="connected"?"此视角还没有可见的讨论。":"点击查看项目状态。")+'</div>');
 }
 function rail() {
   const connected=book.filter(p=>p.status==="connected");
   const list=(title,entries)=>!entries.length?"":'<div class="railLabel">'+title+'<span>'+entries.length+'</span></div>'+
    entries.map(p=>'<button class="projectlink '+(p.status==="connected"?"linked":"")+'" data-project="'+h(p.id)+'">'+monogram(p)+'<span>'+h(p.name)+'</span>'+badgeFor(p)+(other(p)?icon("issue",14):'')+'</button>').join("");
   const back='<button class="back" data-home="1">'+icon("home",18)+'全部项目'+icon("next",15)+'</button>';
   const old=$("plist")?.scrollTop||0;
   $("projects").innerHTML=current?back:'<button id="hubHome" data-home="1">'+icon("home",18)+'本机总览<span>'+book.length+'</span></button><div id="plist">'+
    list("协作项目",connected)+list("未配对",book.filter(p=>p.status==="unpaired"))+list("需检查",book.filter(other))+'</div>'+
    '<div class="manage"><button data-add="picker" title="仅记录项目路径，不配对、不授权，也不改项目文件">'+icon("folder",16)+'登记目录</button><button data-add="states" title="只读查看已有 AgentRoom 数据，不连接 Agent 或迁移数据">查找旧库</button></div>';
   if($("plist"))$("plist").scrollTop=old;
   $("version").textContent="v"+catalogVersion;
   $("shield").innerHTML=icon("shield",22);
   $("theme").innerHTML=icon(document.body.classList.contains("night")?"sun":"moon",19);
   $("query").disabled=!!current&&currentProject()?.status!=="connected";
   $("query").placeholder=current?"搜索本项目":"搜索项目或讨论";
   $("fly").hidden=true;
 }
 function header(p) {
   const select=p.members.map(m=>'<option value="'+h(m.name)+'" '+(p.me===m.name?"selected":"")+'>'+h(display(m.name))+'</option>').join("");
   $("context").innerHTML='<span class="pname" title="'+h(p.path)+'">'+icon("folder",16)+h(p.path)+'</span>'+
   (p.legacy?'<span class="legacy">含旧版记录</span>':"")+
   (p.members.length?'<label class="perspective">查看视角<select id="as" aria-label="查看视角">'+(p.me?'':'<option selected disabled>重新选择</option>')+select+'</select></label>':'');
   if($("as"))$("as").onchange=e=>{
     const m=p.members.find(m=>m.name===e.target.value);
     if(!m)return;
     reset();stamp="";send("view",{id:p.id,name:m.name,generation:String(m.generation)});
   };
 }
 function singleHeader(){
   const p=currentProject();
   if(!p)return;
   rail();header(p);
   $("mode").textContent="本机 · 只读";
   $("heading").textContent=page==="home"?p.name:sections[page];
   $("project").textContent=p.name;
 }
 function vacant(p) {
   $("network").innerHTML="";
   $("heading").textContent=p.name;
   $("mode").textContent=states[p.status];
   rail();header(p);
   const tips={
     unpaired:["还没有接入 AgentRoom","此处只登记了项目路径。用该项目原有的客户端完成配对后，这里会自动显示讨论。", "在目标项目里对 Agent 说","请使用 AgentRoom 检查当前项目的配对状态，指导我配对需要协作的 Agent。"],
     missing:["找不到原项目目录","请检查磁盘或目录位置。移动项目后需核对配对，旧记录会保留。"],
     changed:["项目身份已变化","请核对配对后，在右上角重新选择查看视角。"],
     unavailable:["暂时无法读取项目","数据可能正在被占用。稍后刷新，或检查状态目录是否仍可访问。"],
     unlinked:["旧版项目需要关联","选择原项目工作目录，匹配成功后即可查看历史。"]
   }[p.status];
   $("content").innerHTML='<section class="panel vacant"><span>'+icon("folder",35)+'</span><h2>'+tips[0]+'</h2><p>'+tips[1]+'</p>'+
    (tips[2]?'<div class="instruction"><small>'+tips[2]+'</small><p>'+tips[3]+'</p><button data-instruction="1">'+icon("copy",15)+'复制引导语</button></div>':'')+
    '<button class="back" data-home="1">返回全部项目</button></section>';
   $("footnote").textContent="仅显示本机项目元数据，不读取未配对目录中的文件";
 }
 function hero(){
   const sum=k=>book.reduce((s,p)=>s+p[k],0);
   const connected=book.filter(p=>p.status==="connected");
   const clients=[...new Set(connected.flatMap(p=>p.members.map(m=>m.client)))].slice(0,3);
   const metrics=[["connected",connected.length,"已接入"],["input",sum("input"),"待确认"],["unread",sum("unread"),"面板未读"],["waiting",sum("waiting"),"等待回复"]];
   const bubbles=clients.map((c,i)=>'<span class="float f'+i+'" title="'+h(display(c))+'" style="--glow:'+hues[paint(c)]+'">'+robot(c,true)+'</span>').join("");
   return '<section class="sky panorama"><div class="sweep"></div><div class="caption">'+icon("radar",20)+'协作概况<span>·</span>'+book.length+' 个项目</div><div class="gauges">'+
    metrics.map(([k,n,label])=>'<button data-filter="'+k+'" class="gauge '+k+(mode===k?" chosen":"")+'"><b>'+n+'</b><span><i></i>'+label+'</span></button>').join("")+
    '</div><div class="friends">'+bubbles+'</div></section>';
 }
 function listRow(p) {
   const caption=p.path||"点击关联旧项目";
   const groups=p.groups.filter(g=>["input","unread","waiting"].includes(mode)?(mode==="unread"?g.unread:g.status===mode):true);
   const extra=p.status==="connected"?
    '<div class="smallrow">'+pile(p)+'<span>'+p.groups.length+' 个主题</span>'+(p.last?'<time>'+since(p.last)+'</time>':'')+'</div>':'';
   return '<button class="projectrow" data-project="'+p.id+'" title="'+h(caption)+'">'+monogram(p)+
    '<div class="pinfo"><div class="dtitle"><strong>'+h(p.name)+'</strong>'+tag(p)+badgeFor(p)+'</div><div class="location">'+h(caption)+'</div>'+extra+'</div>'+icon("next",16)+'</button>'+
    (["input","unread","waiting"].includes(mode)?groups.map(g=>jump(p,g)).join(""):"");
 }
 function jump(p,g) {
   const e=g.history[0];
   const b=g.status==="input"||g.status==="issue"?badge(g.status):"";
   return '<button class="jump" data-jump="'+p.id+'" data-title="'+h(g.title)+'">'+av(e.by)+'<div><div class="rowtop"><small>'+h(p.name)+'</small><time>'+since(e.time)+'</time></div>'+
    '<div class="dtitle">'+(g.unread?'<i class="blue"></i>':'')+'<strong>'+h(g.title)+'</strong>'+b+'</div><div class="excerpt">'+h(display(e.by))+' · '+h(e.text)+'</div></div></button>';
 }
 function search(p,q){
   return !q||[p.name,p.path,...p.members.map(m=>m.name)].some(v=>v.toLowerCase().includes(q));
 }
 function contains(g,q){return !q||[g.title,...g.history.map(e=>e.text),...g.people].some(v=>String(v).toLowerCase().includes(q))}
 function home(){
   const p=currentProject();
   document.body.classList.toggle("dashboard",!p);
   document.body.classList.toggle("noRoom",!!p&&p.status!=="connected");
   if(p){
     if(p.status!=="connected"){vacant(p);return true}
     data={...p,project:p.name,generated,version:catalogVersion,live:false,demo:false};
     return false;
   }
   data={members:book.flatMap(p=>p.members),me:"",generated,items:[]};
   $("context").innerHTML="";
   $("heading").textContent="本机总览";
   $("mode").textContent="实时 · 只读";
   document.title="AgentRoom · 本机总览";
   rail();
   const relevant=book.filter(p=>search(p,term)||p.groups.some(g=>contains(g,term)));
   const list=relevant.filter(p=>visible(p,mode));
   const tabs=["all","connected","unpaired","other"];
   if(!tabs.includes(mode))tabs.push(mode);
   const chips=tabs.map(k=>'<button class="'+(mode===k?"on":"")+'" data-filter="'+k+'">'+filters[k]+' <span>'+relevant.filter(p=>visible(p,k)).length+'</span></button>').join("");
   const frames=list.flatMap(p=>p.groups.filter(g=>(search(p,term)||contains(g,term)) && (!["unread","input","waiting"].includes(mode)||(mode==="unread"?g.unread:g.status===mode))).map(g=>({p,g})));
   frames.sort((a,b)=>b.g.history[0].time-a.g.history[0].time);
   const cards=frames.slice(0,term?60:6).map(({p,g})=>jump(p,g)).join("");
   $("network").innerHTML=term?"":hero();
   $("content").innerHTML='<div class="columns library"><section class="panel"><div class="panel-title"><h2>'+h(mode==="all"?"项目列表":filters[mode])+'<span>'+list.length+'</span></h2><button class="more" data-add="picker" title="仅记录项目路径，不配对、不授权，也不改项目文件">'+icon("folder",16)+'登记目录</button></div><div class="tabs">'+chips+'</div>'+
    (list.map(listRow).join("")||empty(initial?"正在读取本机项目":term?"没有匹配的项目":book.length?"当前筛选下没有项目":"请登记项目目录"))+
    '</section><section class="panel quick"><div class="panel-title"><h2>'+(term?"匹配的讨论":"讨论快览")+'</h2><button class="more" data-switch="1">搜索 '+icon("search",15)+'</button></div>'+
    (cards||empty("暂无可见讨论"))+'</section></div>';
   $("footnote").textContent="仅在本机显示 · 每个视角最近 80 轮 · 浏览不会确认 Agent 回执";
   return true;
 }

 function drawResults(){
   const q=$("lookup").value.trim().toLowerCase();
   matches=[];
   for(const p of book) {
     if(search(p,q))matches.push({p});
   }
   for(const p of book) {
     for(const g of p.groups) {
       if(contains(g,q))matches.push({p,g});
     }
   }
   matches=matches.slice(0,120);
   $("choices").innerHTML=matches.map(({p,g},i)=>'<button data-choice="'+i+'" class="'+(selection===i?"selected":"")+'">'+(g?icon("topics"):monogram(p))+'<div><strong>'+h(g?g.title:p.name)+'</strong><span class="excerpt">'+h(g?p.name+" · "+g.history[0].text:p.path||states[p.status])+'</span></div>'+icon("next",15)+'</button>').join("")||empty("没有匹配的项目或讨论");
 }
 function palette(){
   $("lookup").value="";selection=0;drawResults();$("switcher").showModal();$("lookup").focus();
 }
 function pick(index) {
   const match=matches[index];
   if(!match)return;
   $("switcher").close();go(match.p.id,match.g?.title);
 }
 function key(e){
   if(e.key.toLowerCase()==="k"&&(e.ctrlKey||e.metaKey)){
     e.preventDefault();
     if($("switcher").open)$("switcher").close();else palette();
     return true;
   }
   if(!$("switcher").open)return false;
   if(["ArrowDown","ArrowUp"].includes(e.key)&&matches.length){
     e.preventDefault();
     selection=(selection+(e.key==="ArrowDown"?1:-1)+matches.length)%matches.length;
     $("choices").querySelector(".selected")?.classList.remove("selected");
     const opt=$("choices").querySelector('[data-choice="'+selection+'"]');
     opt.classList.add("selected");opt.scrollIntoView({block:"nearest"});
   } else if(e.key==="Enter"&&!e.isComposing){e.preventDefault();pick(selection)}
   return true;
 }
 function click(button) {
   const d=button.dataset;
   if(d.project)go(d.project);
   else if(d.home)go();
   else if(d.jump)go(d.jump,d.title);
   else if(d.add)send(d.add);
   else if(d.switch)palette();
   else if(d.close)$("switcher").close();
   else if(d.choice!==undefined)pick(Number(d.choice));
   else if(d.filter){mode=mode===d.filter?"all":d.filter;render()}
   else if(d.refresh){stamp="";send("refresh")}
   else if(d.instruction){
     const copy=button.closest(".instruction").querySelector("p");
     navigator.clipboard.writeText(copy.textContent).then(()=>{button.textContent="已复制"}).catch(()=>{
       const r=document.createRange();r.selectNodeContents(copy);getSelection().removeAllRanges();getSelection().addRange(r);button.textContent="请手动复制";
     });
   }
   else if(button.id==="theme"){storage.set("night",document.body.classList.contains("night")?"0":"1");return false}
   else return false;
   return true;
 }
 function receive(result){
   inflight=false;
   if(result.cancelled)return;
   if(result.error){$("connection").hidden=false;$("connection").textContent=result.error;return}
   $("connection").hidden=true;
   generated=result.generated;
   $("sync").textContent="更新于 "+clock(generated);
   const fingerprint=JSON.stringify(result.projects);
   if(stamp===fingerprint&&Math.floor(data.generated/60)===Math.floor(generated/60))return;
   stamp=fingerprint;
   initial=false;
   catalogVersion=result.version;
   book=result.projects.map(metrics).sort(sort);
   if(current&&(!currentProject()||currentProject()?.status!=="connected")) {
     if(active)closeThread();
     if(!currentProject())current="";
   }
   render();
   if(!ready){ready=true;bridge?.postMessage({action:"ready"})}
 }
 function start(){
   document.body.classList.toggle("night",storage.get("night")==="1");
   $("network").insertAdjacentHTML("beforebegin",'<div id="context"></div>');
   $("finder").querySelector("kbd").remove();
   $("finder").insertAdjacentHTML("afterend",'<button class="quickkey" data-switch="1" title="切换项目 / 全局搜索">Ctrl K</button><button class="icon" data-refresh="1" aria-label="刷新" title="立即刷新">'+icon("timeline",18)+'</button>');
   $("version").insertAdjacentHTML("afterend",'<small id="sync"></small>');
   document.body.insertAdjacentHTML("beforeend",'<div id="fly" hidden></div><dialog id="switcher"><div class="lookup">'+icon("search",20)+'<input id="lookup" maxlength="128" placeholder="快速切换项目，或搜索任意讨论" autocomplete="off" aria-label="全局搜索"><button data-close="1">Esc</button></div><div id="choices"></div><div class="hotkeys">↑ ↓ 选择　 Enter 打开　 Esc 关闭</div></dialog>');
   $("lookup").oninput=()=>{selection=0;drawResults()};
   let hover;
   $("projects").addEventListener("mouseover",e=>{
     const node=e.target.closest(".projectlink");
     if(!node||node.contains(e.relatedTarget))return;
     clearTimeout(hover);
     hover=setTimeout(()=>{
       if(!node.matches(":hover"))return;
       const p=book.find(p=>p.id===node.dataset.project);
       if(!p)return;
       const fly=$("fly"),pos=node.getBoundingClientRect();
       fly.innerHTML=preview(p);
       fly.hidden=false;
       fly.style.left=(pos.right+14)+"px";
       fly.style.top=Math.min(pos.top,innerHeight-fly.offsetHeight-15)+"px";
     },320);
   });
   $("projects").addEventListener("mouseout",e=>{
     const node=e.target.closest(".projectlink");
     if(!node||node.contains(e.relatedTarget))return;
     clearTimeout(hover);$("fly").hidden=true;
   });
   document.addEventListener("visibilitychange",()=>{if(!document.hidden)send("refresh")});
   render();
   if(bridge){
     bridge.addEventListener("message",e=>receive(e.data));
     send("refresh");
     setInterval(()=>{if(!document.hidden)send("refresh")},5000);
   }
 }
 return {globalView:home,projectHeader:singleHeader,click,seen,key,start,receive};
})();
desk.start();
