"use strict";
const $ = id => document.getElementById(id);
const offline=document.getElementById("archive");
const names = {x86:"Ноут",pc:"ПК",arm:"ARM",mac:"Mac"};
const hosts = {
 pc:["ПК · Ryzen","Ryzen 5 3600 · x86-64 · 12 потоков"],
 x86:["Ноутбук · Intel","Core i3 M 380 · x86-64 · 4 потока"],
 arm:["Виртуалка · ARM","Parallels · ARM64 · 4 vCPU"],
};
const kinds = {compile:"В сборке",run:"Запуск",read:"Чтение",change:"Изменение",send:"На стенд",receive:"На Mac",download:"Из Debian",test:"Проверка",result:"Результат"};
const phases = {prepare:"Подготовка",instrument:"Сборка со счётчиками",train:"Обучение",optimize:"Сборка с профилем",bolt:"Оптимизация BOLT",package:"Сборка пакета",test:"Проверка",benchmark:"Замер скорости",done:"Этап завершён",error:"Ошибка",idle:"Ожидание"};
const statuses = {ok:"Успешно",info:"Запись",active:"Начало операции",error:"Ошибка"};
const steps = {clean:"С нуля",local:"Один файл",spread:"Несколько файлов",private:"Закрытый заголовок",public:"Общий заголовок",fresh:"Сумма после правок"};
const paths = {download:"M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5",pc:"M3 4h18v13H3zM12 17v4m-5 0h10M3 14h18",compile:"m8 5-6 7 6 7m8-14 6 7-6 7M10 19l4-14",x86:"M4 4h16v12H4z M2 20h20 M8 8l2 2-2 2m5 0h3",arm:"M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3m0 14v3m-6-3v3M2 9h3m-3 6h3m14 0h3m-3-6h3",pause:"M8 5v14m8-14v14",play:"M7 4l12 8-12 8z",send:"M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",receive:"M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5",read:"M3 5h9v14H3zM12 5h9v14h-9",change:"m4 16 12-12 4 4-12 12-5 1zM14 6l4 4",test:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6",result:"M4 19h16M6 15v-4m6 4V4m6 11V8",run:"M4 5l7 7-7 7m9 0h7",arrow:"m9 6 6 6-6 6"};
const icon = name => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+paths[name]+'"/></svg>';
const esc = v => String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = (v,n=1) => v==null ? "—" : Number(v).toFixed(n).replace(".",",");
const stamp = (s,date=false) => s ? new Date(s*1000).toLocaleString("ru-RU",{timeZone:"Europe/Moscow",...(date?{day:"2-digit",month:"2-digit",year:"numeric"}:{}),hour:"2-digit",minute:"2-digit",second:"2-digit"}) : "—";
const since = s => s<60?Math.max(0,Math.round(s))+" с назад":s<3600?Math.floor(s/60)+" мин назад":Math.floor(s/3600)+" ч назад";
const label = m => '<span class="machine '+m+'">'+names[m]+'</span>';
let data,paused=false,loading=false,limit=40,filtered=[],section="overview",lastRows=[];
function graph(a, who) {
  const rows = a || [];
  if(rows.length<2) return "";
  const end=rows.at(-1)[0], start=Math.min(end-60,rows[0][0]);
  let path="",last=0;
  for(const [ts,v] of rows){
    if(v==null) {last=0;continue}
    path+=(ts-last>24?"M":"L")+((ts-start)/(end-start)*103).toFixed(1)+" "+(25-v*.23).toFixed(1);
    last=ts;
  }
  return '<svg viewBox="0 0 104 27" preserveAspectRatio="none" role="img" aria-label="Загрузка CPU за последние '+Math.round(end-start)+' с"><path d="M0 25h104" stroke="#384650"/><path d="'+path+'" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>';
}
// A test in its own subdirectory can run while the last top-level log
// still says PASS. Show the coordinator's open job until it is closed.
// Public events are newest first. There is one foreground job per stand.
function foreground(events, machine, now){
  const closed=[];
  for(const ev of events||[]){
    if(ev.machine!==machine || ev.origin!=="current" || ev.ts>now+5)continue;
    if(now-ev.ts>3600)break;
    if(ev.kind==="result")closed.push(ev);
    if(!["test","run"].includes(ev.kind)||ev.status!=="active"||/датчик/i.test(ev.title))continue;
    const completed=closed.some(row=>row.id&&ev.id?row.id===ev.id:
      ["Завершено · ","Сбой · "].some(prefix=>row.title===Array.from(prefix+ev.title).slice(0,132).join("")));
    return completed?null:ev;
  }
  return null;
}
function node(m){
  const x=data.machines[m] || {},age=data.now-x.ts,stale=!x.ts||age>28;
  const current=!stale&&foreground(data.events,m,data.now);
  const seq=["prepare","instrument","train","optimize",...(m==="x86"?[]:["bolt"]),"package","test","benchmark"];
  const running=current||(!stale&&x.jobs?.length);
  const pending=running&&x.phase==="done";
  const phase=pending?(current?.kind==="run"?"benchmark":"test"):x.phase;
  const at=seq.indexOf(phase),done=phase==="done",active=!!running;
  const course=at>=0?("Этап "+(at+1)+" из "+seq.length):"";
  const groups={}; for (const job of x.jobs||[])groups[job]=(groups[job]||0)+1;
  const jobline=Object.entries(groups).map(([n,c])=>n+(c>1?" ×"+c:"")).join(" · ");
  const latest=[x.item || "",jobline].filter(Boolean).join(" · ");
  const line=stale && x.ts ? "Последний снимок · "+stamp(x.ts,true) : latest;
  const activity=phase==="error"?"Ошибка":active?"В работе":done?"Завершено":"На связи";
  const title=pending?(current?"Запущена задача":"Выполняются команды"):(x.phase==="benchmark"||((x.phase==="done"||x.phase==="error")&&/^Qt(?: Creator)? · (?:i?gcc) · /.test(x.details))||x.details?.startsWith("DejaGNU")||x.details?.startsWith("GCC собран")||x.details==="Пакет собран")?x.details:(phases[x.phase]||"Жду показания");
  const stats=x.ram_total ? fmt(x.ram_used/1024)+' <small>/ '+fmt(x.ram_total/1024)+' ГиБ</small>':"—";
  return '<article class="panel node '+m+'"><div class="bar"><div class="name"><div class="icon">'+icon(m)+'</div><div><h2>'+
    hosts[m][0]+'</h2><div class="platform">'+hosts[m][1]+
    '</div></div></div><span class="chip '+(stale?"stale":x.phase==="error"?"error":"")+'"><span class="dot"></span>'+(stale?"Нет связи":activity)+'</span></div>'+
    '<div class="stage"><b>'+esc(title)+'</b><span>'+course+'</span></div><div class="track" aria-label="'+course+'">'+seq.map((p,i)=>'<i title="'+phases[p]+'" class="'+(i<at||done?"done":i===at?"here":"")+'"></i>').join("")+
    '</div><div class="caption">'+esc(current?.title||data.focus[m])+'<span class="current" title="'+esc(line)+'">'+esc(line||(x.ts?"Нет активных команд компиляции":"Ожидаю первую выборку"))+'</span></div>'+
    '<div class="stats"><div class="datum"><span>Процессор</span><div class="meter"><strong>'+fmt(x.cpu,0)+'<small> %</small></strong>'+graph(x.series,m)+'</div></div>'+
    '<div class="datum"><span>Память</span><div class="meter"><strong>'+stats+'</strong></div></div>'+
    '<div class="datum"><span>'+(x.temp!=null?"Температура":"Место на диске")+'</span><div class="meter"><strong>'+(x.temp!=null?fmt(x.temp,0)+'<small> °C</small>':fmt(x.disk_free)+'<small> ГиБ</small>')+
    '</strong></div></div></div><div class="nodefoot"><span>'+(x.objects!=null?"GCC · "+x.objects+" .o":"Debian 13")+'</span><span>Swap '+(x.swap??"—")+' МиБ</span><span>'+(x.ts?since(age):"Нет данных")+'</span></div><div class="jumps">'+[["activity","Журнал"],["files","Передачи"],["read","Чтение"]].map(([d,t])=>'<a href="#'+d+'/'+m+'" aria-label="'+t+' · '+hosts[m][0]+'">'+t+' ↗</a>').join("")+'</div></article>';
}
function row(e,short=false){
 const i=lastRows.push(e)-1, title=kinds[e.kind], summary=e.paths[0] || e.command || "";
 return '<button class="row '+e.status+'" data-row="'+i+'"><time title="'+stamp(e.ts,true)+'">'+stamp(e.ts)+'</time>'+label(e.machine)+'<span class="kind" title="'+title+'">'+icon(e.kind)+'</span>'+
   (short?"":'<span class="action">'+title+'</span>')+'<span class="body"><span>'+esc(e.title)+'</span>'+(summary?'<small>'+esc(summary)+'</small>':"")+'</span>'+
   (e.status==="error"?'<span class="error">Сбой</span>':"")+'<span class="chevron">'+icon("arrow")+'</span></button>';
}
function ratio(v){return v?"×"+fmt(v.ratio,3):"—"}
const caseName = k => k==="qt"?"Qt":"Масштаб";
function variation(r){
 if(!r.base_range_ms||!r.igcc_range_ms)return "";
 const ends=arr=>arr.map(n=>fmt(n/1000,1)).join("–")+" с";
 return '<p class="spread '+(r.noisy?"warn":"subtle")+'">'+(r.noisy?"Большой разброс. Предварительная серия. ":"")+"С нуля · GCC "+ends(r.base_range_ms)+" · igcc "+ends(r.igcc_range_ms)+"</p>";
}
function showParallel(tasks){
 const labels={review:"Разбор",test:"Проверка",result:"Результат",blocked:"Приостановлено"};
 $("parallel").hidden=!tasks.length;
 $("streams").innerHTML=tasks.map(t=>'<article class="stream"><div class="bar"><span class="state '+esc(t.status)+'">'+esc(labels[t.status])+'</span><time>'+esc(stamp(t.ts))+'</time></div><h3>'+esc(t.title)+'</h3><p>'+esc(t.detail)+'</p></article>').join("");
}
function showOverview(){
 const f=data.focus;
 showParallel(data.parallel||[]);
 $("focus").textContent=f.title||"Наблюдение за стендами";
 for(const [id,k] of [["desc","description"],["next","next"],["mac","mac"]]) $(id).textContent=f[k]||"Нет записи";
 $("sync").textContent=offline?"Показания сохранены":"Показания каждые 6–7 с";
 $("local").textContent=stamp(f.ts);
 $("machines").innerHTML=Object.keys(hosts).map(node).join("");
 $("recent").innerHTML=data.events.slice(0,7).map(e=>row(e,true)).join("")||'<div class="empty">Действий пока нет</div>';
 if(data.github?.length){
  $("quick").innerHTML='<div class="bar"><h2>Сборка с нуля</h2><a href="#results/github" class="link">Все замеры ↗</a></div><div class="subtle">GCC / igcc · mold · без PCH и кеша</div>'+
  data.github.map(r=>'<div class="metric"><span>'+projectTitle(r)+'</span><strong>'+ratio({ratio:runMedian(r.clean,0)/runMedian(r.clean,1)})+'</strong></div>').join("");
  return;
 }
 const r=data.reports[0];
 $("quick").innerHTML='<div class="bar"><h2>Последний замер</h2><a href="#results" class="link">Подробнее ↗</a></div>'+(r?'<div class="subtle">'+esc(r.package)+' · '+names[r.machine]+' · '+caseName(r.kind)+' · без PCH</div>'+(r.noisy?'<p class="warn provisional">Большой разброс, требуется повтор</p>':"")+["clean","fresh"].filter(k=>r.steps[k]).map(k=>'<div class="metric"><span>'+steps[k]+'</span><strong>'+ratio(r.steps[k])+'</strong></div>').join(""):'<p class="subtle">Ожидаю проверенный результат</p>');
}
const views={activity:["Журнал действий","Видимые операции проекта. Нажми на строку, чтобы посмотреть детали."],files:["Передачи файлов","Архивы и скрипты с Mac, загрузки из Debian на стендах и полученные результаты."],read:["Что изучаю","По умолчанию здесь мои проверки. Выбери «В сборке», чтобы увидеть исходники из журнала GCC. Короткие команды могут пропускаться."]};
function showList(){
 $("journal-title").textContent=views[section][0];$("journal-intro").textContent=views[section][1];
 const q=$("search").value.toLowerCase().trim(),m=$("machine").value,k=$("kind").value;
 const source=section==="read"?[...data.events,...(data.inputs||[])].sort((a,b)=>b.ts-a.ts):data.events;
 filtered=source.filter(e=>(!m||e.machine===m)&&(!k||e.kind===k)&&(section!=="files"||["send","receive","download"].includes(e.kind))&&(section!=="read"||["read","compile"].includes(e.kind))&&
 [e.title,e.detail,e.command,kinds[e.kind],...e.paths].join(" ").toLowerCase().includes(q));
 $("matches").textContent="Записей · "+filtered.length;
 $("list").innerHTML=filtered.slice(0,limit).map(e=>row(e)).join("")||'<div class="empty">По этим условиям записей нет.</div>';
 $("more").hidden=filtered.length<=limit;
}
function reportNote(r){
 const clean=r.steps.clean, notes=[];
 if(clean?.base_rss_kib&&clean.igcc_rss_kib){
  const a=clean.base_rss_kib,b=clean.igcc_rss_kib,d=(b/a-1)*100;
  notes.push("Пик памяти одного дочернего процесса при чистой сборке · "+fmt(a/1024,0)+" → "+fmt(b/1024,0)+" МиБ ("+(d>0?"+":"")+fmt(d,1)+"%)");
 }
 if(r.ts)notes.push("Замер · "+stamp(r.ts,true)+" МСК");
 return notes.map(n=>'<p class="subtle">'+esc(n)+'</p>').join("");
}
const warmLabels = {clean:"С нуля",local:"Новая правка",undo:"Отмена правки",warm:"Все .o удалены",idle:"Без изменений"};
function reuseReport(r) {
 const rows = Object.entries(r.steps).map(([step,v])=>{
  const g=v.gcc.ms,c=v["gcc-cache"].ms,i=v.igcc;
  const hits=i.total?i.hits+" / "+i.total:"—";
  return '<tr><td>'+warmLabels[step]+'</td><td>'+fmt(g/1000,3)+'</td><td>'+fmt(c/1000,3)+'</td><td>'+fmt(i.ms/1000,3)+'</td><td>'+hits+'</td><td>'+(step==="idle"?"—":ratio({ratio:g/i.ms}))+'</td><td>'+(step==="idle"?"—":ratio({ratio:c/i.ms}))+'</td></tr>';
 }).join("");
 const warm=r.steps.warm.igcc, back=r.steps.undo.igcc;
 return '<section class="panel report"><div class="bar"><h2>'+esc(r.package)+' · '+names[r.machine]+' · '+caseName(r.kind)+'</h2><span class="subtle">'+r.units+' исх. · -j'+r.jobs+' · повторов '+r.rounds+' · '+esc(r.config)+' · '+esc(r.linker)+'</span></div>'+
 '<div class="table"><table aria-label="Сборка с кешем"><thead><tr><th>Сценарий</th><th>GCC, с</th><th>GCC + кеш, с</th><th>igcc, с</th><th>Попадания igcc</th><th>К GCC</th><th>К GCC + кеш</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
 '<p class="subtle">После отмены правки на линковку ушло '+fmt(back.link_ms,1)+' мс из '+fmt(back.ms,1)+' мс. При возврате всех объектов из кеша — '+fmt(warm.link_ms,1)+' мс из '+fmt(warm.ms,1)+' мс. Размер кеша igcc в этот момент — '+fmt(warm.cache_kib/1024,1)+' МиБ.</p>'+
 '<p class="subtle">По времени приведены медианы, по попаданиям — суммы за все круги. Коэффициент выше ×1 означает, что igcc быстрее. В обоих режимах с кешем проверены одинаковые счётчики попаданий. Хеши всех возвращённых .o совпали с исходными в каждом каталоге.</p>'+reportNote(r)+'</section>';
}
const projectTitle = r=>r.host==="x86"?"Qt Core · Core i3 M 380":r.host==="arm"?"Qt 6.8.2 · ARM64":r.project==="real"?"Qt 6.8.2 · Ryzen 5 3600":"Qt Creator 16.0.1 · Ryzen 5 3600";
function timeStrip(v,longest,idx){
 const color=["--blue","--a","--amber"][idx];
 return '<svg class="fleet-strip" aria-hidden="true" viewBox="0 0 100 6" preserveAspectRatio="none"><rect fill="var(--line)" width="100" height="6" rx="1.5"/><rect width="'+100*v/longest+'" height="6" fill="var('+color+')" rx="1.5"/></svg>';
}
const runMedian = (runs,col)=>runs.reduce((sum,pair)=>sum+pair[col],0)/runs.length;
function duration(seconds,withHours=false) {
 const ticks = Math.round(seconds*100);
 if(withHours){
  const h=Math.floor(ticks/360000), m=String(Math.floor(ticks/6000)%60).padStart(2,"0");
  const s=String(Math.floor(ticks/100)%60).padStart(2,"0");
  return h+":"+m+":"+s+(ticks%100?","+String(ticks%100).padStart(2,"0"):"");
 }
 return Math.floor(ticks/6000)+":"+String(Math.floor(ticks/100)%60).padStart(2,"0")+","+String(ticks%100).padStart(2,"0");
}
function projectReport(r){
 const count=n=>n.toLocaleString("ru-RU");
 const g=runMedian(r.clean,0), i=runMedian(r.clean,1), longest=Math.max(g,i,r.clang||0);
 const hours=longest>=3600;
 const progress=(name,v,col)=>'<div class="build-strip"><b>'+name+'</b><svg viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true"><rect fill="var(--line)" width="100" height="8" rx=".6"/><rect fill="var(--'+col+')" width="'+100*v/longest+'" height="8" rx=".6"/></svg><strong>'+duration(v,hours)+'</strong></div>';
 const elapsed=g-i, delta=Math.abs(elapsed/g)*100;
 const score=(elapsed>=0?"Сэкономлено ":"Дольше на ")+duration(Math.abs(elapsed),hours)+" · "+fmt(delta,1)+"%";
 const passes=r.clean.map((v,j)=>"Пара "+(j+1)+" · "+duration(v[0],hours)+" / "+duration(v[1],hours)).join("　");
 const proof=[];
 if(r.warnings!=null)proof.push("Совпали предупреждения в первом сравнении · "+r.warnings);
 if(r.identical!=null){
  proof.push("Совпало сразу "+count(r.identical)+" объектов, при повторе в одном каталоге ещё "+count(r.replayed));
  if(r.different)proof.push("Объекты с отличиями в байтах · "+count(r.different));
  if(r.untested)proof.push("Не проверено "+count(r.untested)+" объектов");
 }
 if(r.checks!=null)proof.push("CTest · у GCC и igcc прошло по "+r.passed+" из "+r.checks+(r.clang_passed!=null?", Clang прошёл "+r.clang_passed+" из "+r.checks:""));
 const editTable=()=>{
   const runs=r.triples||r.edits, three=!!r.triples;
   if(!runs)return "";
   const labels={cpp:"Файл C++",qml:"Разметка QML",header:"Заголовок с Q_OBJECT",idle:"Без правок"};
   const timed=["cpp","qml","header"];
   const sum=k=>timed.reduce((s,name)=>s+runs[name][k],0);
   const line=(name,values,total=false)=>{
     const [a,b]=values, n=values[values.length-1];
     const times=values.slice(0,-1), max=Math.max(...times);
     const cells=times.map((ms,index)=>'<td>'+fmt(ms/1000,3)+timeStrip(ms,max,index)+'</td>').join("");
     return '<tr'+(total?' class="total"':'')+'><td>'+name+'</td><td>'+n+'</td>'+cells+'<td class="'+(a>=b?"ok":"warn")+'">'+(n===0?"—":ratio({ratio:a/b}))+'</td></tr>';
   };
   const narrow=r.focused&&three?
     line("Две цели вместо all", [0,1,2].map(col=>timed.reduce((acc,k)=>acc+r.focused[k][col],0)).concat("—"),true):"";
   const scope=narrow?' Отдельно запустили те же правки для galleryexample и contactlistexample. Компиляции и линковки совпали, изменился объём проверки графа Ninja.':"";
   const description=three?"Медианы шести порядков запуска для каждой правки":"Повторов в паре · "+r.edits_rounds;
   return '<div class="table"><table aria-label="Пересборка после правки"><thead><tr><th>Сценарий</th><th>Объекты</th><th>GCC, с</th><th>igcc, с</th>'+(three?'<th>Clang, с</th>':'')+'<th>GCC / igcc</th></tr></thead><tbody>'+
   ["idle",...timed].map(k=>line(labels[k],runs[k])).join("")+line("Сумма трёх правок",runs.cpp.slice(0,-1).map((_,i)=>sum(i)).concat("—"),true)+narrow+'</tbody></table></div><p class="subtle">'+description+'. В каждой строке своя шкала. Время включает генераторы и линковку. Складываем медианы трёх правок без пустой сборки.'+scope+'</p>';
 };
 const clang=r.clang==null?"":'<p class="subtle"><strong>Clang 19.</strong> '+(r.project==="real"?"В Debug основная часть Qt с GCC и igcc использует -Og, с Clang действует уровень по умолчанию.":"В Qt Creator распределение уровней оптимизации совпало.")+'</p>';
 const info=[count(r.commands)+" компиляций", r.host?"Ninja -j4":"Ninja -j10"];
 if(r.host==="x86")info.push("Только цель Core и её зависимости");
 if(r.sources!=null)info.push(count(r.sources)+" из исходников");
 if(r.qml!=null)info.push(count(r.qml)+" из qmlcache");
 return '<section class="panel report github"><div class="bar"><div><h2>'+projectTitle(r)+'</h2><div class="project-facts">'+info.join(" · ")+'</div></div><div class="build-score '+(i<=g?"ok":"warn")+'">'+ratio({ratio:g/i})+'</div></div>'+
 '<div class="build-compare"><div>'+progress("GCC",g,"blue")+progress("igcc",i,"a")+(r.clang?progress("Clang",r.clang,"amber"):"")+'</div><div class="build-delta"><span>С нуля · '+(hours?"ч:мин:сек":"мин:сек,сотые")+'</span><strong>'+score+'</strong><span>'+(r.clean.length===1?"Первая пара измерений":"Медианы двух пар, порядок обратный")+'</span></div></div>'+
 (r.clean.length>1?'<p class="subtle">'+passes+' · GCC / igcc</p>':"")+clang+editTable()+
 (proof.length?'<ul class="project-proof">'+proof.map(s=>'<li>'+s+'</li>').join("")+'</ul>':"")+'</section>';
}
function fleetReport(){
 const rows=data.fleet||[];
 const projects={onetbb:"oneTBB",protobuf:"Protobuf",openssl:"OpenSSL",ffmpeg:"FFmpeg",opencv:"OpenCV"};
 const machines={pc:"Ryzen 5 3600",x86:"Core i3 M 380",arm:"ARM64 · Parallels"};
 const table=(machine,title)=>{
   const series=rows.filter(r=>r.machine===machine);
   const body=Object.entries(projects).map(([id,label])=>{
     const r=series.find(x=>x.project===id);
     if(!r)return '<tr><td>'+label+'</td><td colspan="5" class="fleet-pending">Жду три проверенных результата</td></tr>';
     const [g,i,c]=r.data.map(x=>x[0]);
     const diff=100*(g-i)/g;
     const cells=r.data.map(([v,n,k],idx)=>{
       const mark=v===Math.min(g,i,c)&&r.same_clang_set;
       const strip=timeStrip(v,Math.max(g,i,c),idx);
       return '<td class="'+(mark?'fast':'')+'" title="Пиковая память процесса · '+fmt(k/1024,1)+' МиБ">'+duration(v)+(idx===2&&!r.same_clang_set?' *':'')+strip+'</td>';
     }).join("");
     return '<tr><td>'+label+'</td><td>'+r.data[0][1].toLocaleString("ru-RU")+'</td>'+cells+'<td class="'+(diff>0?"gain":diff<0?"loss":"")+'">'+(diff>0?"−":diff<0?"+":"")+fmt(Math.abs(diff),1)+'%</td></tr>';
   }).join("");
   const note=series.some(r=>!r.same_clang_set)?'<p class="subtle">* Clang собрал другой набор объектов. Для этой строки самый быстрый результат не выделен.</p>':"";
   return '<section class="panel report fleet"><div class="bar"><h2>'+title+'</h2><div class="project-facts">-j'+(machine==="pc"?10:4)+' · '+series.length+' из 5 проектов</div></div><div class="fleet-scroll"><table><thead><tr><th>Проект</th><th>Объекты GCC</th><th>GCC 14</th><th>igcc 0.4</th><th>Clang 19</th><th>igcc к GCC</th></tr></thead><tbody>'+body+'</tbody></table></div>'+note+'</section>';
 };
 return '<section class="panel fleet-header"><div class="bar"><h2>Чистые сборки · '+3*rows.length+' из 45</h2><span class="project-facts">5 проектов × 3 стенда × 3 компилятора</span></div><progress max="45" value="'+(3*rows.length)+'" aria-label="Проверенные сборки"></progress><p class="subtle">Строка появляется после проверки трёх сборок. Время в минутах и секундах. У каждой строки своя шкала. Чем короче полоса, тем быстрее сборка. Лучшее время выделено зелёным. Минус в последней колонке означает экономию времени, плюс — замедление. Один запуск на точку.</p></section>'+
   Object.entries(machines).map(([id,title])=>table(id,title)).join("");
}
function showResults(){
 const isFleet=location.hash==="#results/fleet";
 $("rebuildFleet").setAttribute("aria-current",isFleet?"page":"false");
 const isLarge=location.hash==="#results/github";
 const isWarm = location.hash === "#results/cache";
 $("rebuildCache").setAttribute("aria-current", isWarm?"page":"false");
 $("rebuildClean").setAttribute("aria-current", !isWarm&&!isLarge&&!isFleet?"page":"false");
 $("rebuildGithub").setAttribute("aria-current", isLarge?"page":"false");
 if(isFleet){
  $("resultsLead").textContent="Новые каталоги, без PCH и кеша объектов. Измеряется сборка, без настройки и пробного запуска. У каждого проекта свои флаги и набор библиотек.";
  $("reports").innerHTML=fleetReport();
  return;
 }
 if(isLarge){
  $("resultsLead").textContent="Сравнивай полоски внутри одной группы. Чем короче, тем быстрее. Для каждого стенда свои цели Qt. Ninja и mold, без PCH, unity и кеша объектов. Время настройки CMake учитывается отдельно.";
  $("reports").innerHTML=(data.github||[]).map(projectReport).join("")||'<p class="subtle">Жду завершения первой пары.</p>';
  return;
 }
 $("resultsLead").textContent=isWarm
  ? "Отдельно замерены отмена правки и возврат всех объектов после ninja -t clean. База сравнения — GCC с тем же ccache и без него. Сборка без PCH и группировки файлов."
  : "Тестовые проекты без PCH и группировки файлов. Внутри пары одна машина, один линковщик и одинаковый список пересобранных файлов. Попаданий в кеш в этих замерах нет.";
 if(isWarm){
  $("reports").innerHTML=(data.reuse||[]).map(reuseReport).join("")||'<p>Проверенных замеров с тёплым кешем пока нет.</p>';
  return;
 }
 $("reports").innerHTML=data.reports.map(r=>'<section class="panel report"><div class="bar"><h2>'+esc(r.package)+' · '+names[r.machine]+' · '+caseName(r.kind)+(r.series==="repeat"?" · повтор":"")+'</h2><span class="subtle">'+r.units+' исх. · '+(r.jobs?'-j'+r.jobs+' · ':'')+'повторов '+r.rounds+' · '+esc(r.config)+' · '+esc(r.linker)+'</span></div><div class="table"><table><thead><tr><th>Сценарий</th><th>GCC, с</th><th>igcc, с</th><th>Ускорение</th><th>Побед</th></tr></thead><tbody>'+
 Object.entries(r.steps).map(([k,v])=>'<tr class="'+(k==="fresh"?"total":"")+'"><td>'+steps[k]+'</td><td>'+fmt(v.base_ms/1000,3)+'</td><td>'+fmt(v.igcc_ms/1000,3)+'</td><td class="'+(v.ratio>1?"ok":"warn")+'">'+ratio(v)+'</td><td>'+(v.wins!=null?v.wins+" / "+r.rounds:"—")+'</td></tr>').join("")+
 '</tbody></table></div>'+variation(r)+reportNote(r)+'<p class="subtle">Приведены медианы. Выше ×1 — быстрее.'+(r.steps.fresh?' В последней строке суммируются медианы правок.':'')+'</p></section>').join("")||'<p>Проверенных замеров ещё нет.</p>';
}

const changeStates={all:"Все",shipped:"В пакете",patch:"Патчи пакета",code:"С кодом",testing:"Проверяю",shelved:"Отложено",separate:"Отдельно",measured:"Итоги версий"};
const areas={core:"Ядро GCC",preprocessor:"Препроцессор",build:"Сборка GCC",driver:"Драйвер",package:"Пакет",tools:"Инструменты"};
let changeData=null,changeFilter="all",expanded="",changeBusy=false,changeLoadedAt=0;
const sourcePatches=e=>e.refs.filter(path=>Object.hasOwn(changeData.patches,path));
function changeFits(e,f){return f==="all" || e.state===f || f==="patch" && sourcePatches(e).some(p=>p.startsWith("patches/")) || f==="code" && sourcePatches(e).length>0}
function changeCard(e){
 const refs=e.refs.map(p=>'<code>'+esc(p)+'</code>').join("");
 const diffs=sourcePatches(e).map(p=>'<details class="diff" data-path="'+esc(p)+'"><summary>'+(p.startsWith("patches/")?"Код патча в пакете":"Код эксперимента")+' · '+esc(p)+'</summary><pre>'+
  changeData.patches[p].trimEnd().split("\n").map(line=>'<span class="'+(line.startsWith("+")?"added":line.startsWith("-")?"removed":"")+'">'+esc(line)+'</span>').join("\n")+'</pre></details>').join("");
 const specific=e.state==="measured"?' <a class="link" href="#results">Замеры ↗</a>':"";
 return '<details class="panel note '+e.state+'" id="entry-'+e.id+'"'+(e.id===expanded?" open":"")+'>'+
 '<summary><span class="note-main"><span class="note-tags"><strong>'+changeStates[e.state]+'</strong><span>'+areas[e.area]+'</span><span>'+esc(e.version)+'</span></span>'+
 '<span class="note-title">'+esc(e.title)+'</span><span class="note-what">'+esc(e.what)+'</span></span>'+
 '<span class="note-impact"><span class="overline">ЧТО ЭТО ДАЛО</span>'+esc(e.impact)+'</span><span class="fold">'+icon("arrow")+'</span></summary>'+
 '<div class="note-detail"><p>'+esc(e.proof)+'</p><div class="evidence">'+refs+'</div>'+diffs+
 '<div class="jumps"><a href="#changes/'+e.id+'">Ссылка на эту правку ↗</a>'+specific+'</div></div></details>';
}
function changeResults(){
 if(!changeData)return;
 const q=$("change-search").value.toLowerCase().trim(),a=$("change-area").value,v=$("change-version").value;
 const base=changeData.rows.filter(e=>(!a||a===e.area)&&(!v||v===e.version)&&
  [e.title,e.what,e.impact,e.proof,e.version,areas[e.area],...e.refs].join(" ").toLowerCase().includes(q));
 const selected=base.filter(e=>changeFits(e,changeFilter));
 const open=[...$("change-cards").querySelectorAll(".note[open]")].map(el=>el.id);
 const diffOpen=[...$("change-cards").querySelectorAll(".note .diff[open]")].map(el=>[el.closest(".note").id,el.dataset.path]);
 const focusButton=document.activeElement?.dataset?.filter;
 $("change-nav").innerHTML=Object.entries(changeStates).map(([key,name])=>'<button data-filter="'+key+'" aria-pressed="'+(changeFilter===key)+'">'+name+' <span>'+base.filter(e=>changeFits(e,key)).length+'</span></button>').join("");
 if(focusButton)$("change-nav").querySelector('[data-filter="'+focusButton+'"]')?.focus({preventScroll:true});
 $("change-total").textContent="Записей · "+selected.length;
 $("change-cards").innerHTML=selected.map(changeCard).join("")||'<div class="panel empty">Нет подходящих правок. Попробуй другой фильтр.</div>';
 for(const id of open)if($(id))$(id).open=true;
 for(const [id,path] of diffOpen){
  const match=Array.from($(id)?.querySelectorAll(".diff")||[]).find(el=>el.dataset.path===path);
  if(match)match.open=true;
 }
}
function chooseChanges(key){
 changeFilter=key;expanded="";
 $("change-search").value=$("change-area").value=$("change-version").value="";
}
function openChange(key){
 if(Object.hasOwn(changeStates,key))chooseChanges(key);
 else{chooseChanges("all");expanded=key||""}
 changeResults();
 if(expanded&&changeData)$("entry-"+expanded)?.scrollIntoView({block:"start"});
}
function setChanges(result){
 if(!result?.rows?.length||!result.patches)throw Error("Empty history");
 if(changeData&&changeData.signature===JSON.stringify(result))return;
 const first=!changeData;
 changeData={...result, signature:JSON.stringify(result)};
 // Group source patches, running experiments and published measurements.
 const rank=e=>e.state==="shipped"&&sourcePatches(e).length?0:e.state==="testing"?1:
  ({measured:2,shipped:3,shelved:4,separate:5}[e.state]??6);
 result.rows.sort((a,b)=>rank(a)-rank(b)||b.version.localeCompare(a.version,"ru",{numeric:true}));
 const keep=$("change-version").value;
 const versions=Array.from(new Set(result.rows.map(x=>x.version))).sort((a,b)=>b.localeCompare(a,"ru",{numeric:true}));
 $("change-version").innerHTML='<option value="">Все версии</option>'+versions.map(v=>'<option>'+esc(v)+'</option>').join("");
 if(versions.includes(keep))$("change-version").value=keep;
 changeResults();
 if(first&&expanded)$("entry-"+expanded)?.scrollIntoView({block:"start"});
}
async function loadChanges(force=false){
 if(offline||changeBusy||(!force&&Date.now()-changeLoadedAt<20000))return;
 changeBusy=true;
 try{
  const r=await fetch("/api/changes",{cache:"no-store",signal:AbortSignal.timeout(5000)});
  if(!r.ok)throw Error("History unavailable");
  const fresh=await r.json();setChanges(fresh);
  changeLoadedAt=Date.now();$("change-warning").hidden=true;
 }catch{ $("change-warning").hidden=false }
 finally{changeBusy=false}
}
$("change-area").innerHTML+=Object.entries(areas).map(([k,n])=>'<option value="'+k+'">'+n+'</option>').join("");
$("change-nav").onclick=e=>{
 const key=e.target.closest("button")?.dataset?.filter;
 if(!Object.hasOwn(changeStates,key))return;
 changeFilter=key;expanded="";history.replaceState(null,"","#changes/"+key);changeResults();
};
$("change-reset").onclick=()=>{chooseChanges("all");history.replaceState(null,"","#changes");changeResults()};
for(const id of ["change-search","change-area","change-version"])$(id).oninput=()=>{expanded="";changeResults()};

function render(){
 if(!data)return;
 const selected = document.activeElement?.dataset?.row, old = selected!=null ? lastRows[selected] : null;
 lastRows=[];
 if(section==="overview")showOverview();else if(section==="results")showResults();else if(section==="changes")loadChanges();else showList();
 $("time").textContent=stamp(data.now);
 if(old){
   const idx=lastRows.findIndex(x=>x.ts===old.ts&&x.machine===old.machine&&x.title===old.title);
   if(idx>=0)document.querySelector('[data-row="'+idx+'"]')?.focus({preventScroll:true});
 }
}
function navigate(){
 const [fragment,host,kind]=location.hash.slice(1).split("/");
 section=Object.hasOwn(views,fragment)||fragment==="results"||fragment==="changes"?fragment:"overview";
 const list=Object.hasOwn(views,section);
 $("overview").hidden=section!=="overview";$("browse").hidden=!list;$("results").hidden=section!=="results";$("changes").hidden=section!=="changes";
 for(const el of document.querySelectorAll("nav a")){if(el.hash==="#"+section)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current")}
 if(section==="changes"){window.scrollTo(0,0);openChange(host);render();return}
 $("kind").hidden=false;
 $("kind").innerHTML='<option value="">Все действия</option>'+Object.entries(kinds).filter(([k])=>section==="read"?["read","compile"].includes(k):k!=="compile"&&(section!=="files"||["send","receive","download"].includes(k))).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join("");
 reset();if(list&&Object.hasOwn(names,host))$("machine").value=host;
 if(list&&Object.hasOwn(kinds,kind)&&[...$("kind").options].some(o=>o.value===kind))$("kind").value=kind;
 render();window.scrollTo(0,0)
}
function reset(){$("search").value=$("machine").value="";$("kind").value=section==="read"?"read":"";limit=40;render()}
function modal(title,body){
 $("d-type").textContent=title;$("detail-content").innerHTML=body;$("detail").showModal()
}
document.addEventListener("click",event=>{
 const button=event.target.closest("[data-row]");if(!button)return;
 const e=lastRows[button.dataset.row];
 modal(kinds[e.kind]+" · "+names[e.machine]+" · "+stamp(e.ts,true),'<h2>'+esc(e.title)+'</h2><p>'+esc(e.detail)+'</p>'+(e.paths.length?'<code>'+e.paths.map(esc).join("\n")+'</code>':"")+(e.command?'<pre>'+esc(e.command)+'</pre>':"")+(e.sha256?'<code>SHA-256\n'+esc(e.sha256)+'</code>':"")+'<p class="subtle">'+statuses[e.status]+' · '+(e.origin==="history"?"Восстановлено по журналам":e.origin==="sample"?"Выборка журнала компиляции":"Текущая сессия")+'</p>')
});
$("close").onclick=()=>$("detail").close();
$("detail").onclick=e=>{
 const b=$("detail").getBoundingClientRect();
 if(e.target===$("detail")&&(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom))$("detail").close()
};
$("help").onclick=()=>modal("Об этой странице",'<h2>Откуда берутся данные</h2><p>Все три стенда работают на Debian 13. На ПК и ноутбуке файлы проекта хранятся в ~/igcc-lab. Показания приходят каждые 6–7 секунд. CPU и память относятся ко всей машине. График показывает последние 10 минут. Файлы .o считаются в основном каталоге GCC. Это не процент готовности. Шкала показывает этапы работы с разной длительностью.</p><p>Журнал содержит действия по igcc, которые я записываю, и историю из журналов стендов. Это не запись каждого системного вызова. Чтение означает выбранные файлы или данные, которые я изучал. У передачи могут быть перечислены каталоги целиком. Команды могут быть сокращены.</p><p>Только локальное чтение. У страницы нет доступа к терминалу и элементов управления стендами. При пропаже показаний сохраняется последний снимок. Пауза останавливает обновление этой вкладки, работа на стендах продолжается.</p>');
function saveFilters(){
 const m=$("machine").value,k=$("kind").value;
 history.replaceState(null,"","#"+section+(m||k?"/"+m:"")+(k?"/"+k:""));
}
$("reset").onclick=()=>{reset();saveFilters()};
$("more").onclick=()=>{limit+=50;render()};
for (const key of ["search","kind","machine"])$(key).oninput=()=>{limit=40;if(key!=="search")saveFilters();render()};
$("export").onclick=()=>{const a=document.createElement("a"),url=URL.createObjectURL(new Blob([JSON.stringify(filtered,null,2)],{type:"application/json"}));a.href=url;a.download="igcc-"+section+".json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1500)};
function button(){
 $("connection").textContent=paused?"Пауза":data?"В эфире":"Подключение";
 $("connection").className=paused?"warn":"";
 $("freeze").innerHTML=icon(paused?"play":"pause");
 $("freeze").title=paused?"Продолжить обновления":"Приостановить обновления";
 $("freeze").setAttribute("aria-label",$("freeze").title);
}
$("freeze").onclick=()=>{paused=!paused;button();if(!paused)refresh()};
async function refresh(){
 if(paused||loading)return;
 loading=true;
 try{
   const resp=await fetch("/api/state",{cache:"no-store",signal:AbortSignal.timeout(4800)});
   if(!resp.ok)throw Error(resp.status);
   const fresh=await resp.json();if(paused)return;data=fresh;
   $("alert").hidden=true;button();render();
 }catch(error){
   $("connection").textContent="Нет связи";$("connection").className="warn";$("alert").hidden=false;
   $("alert").textContent="Нет связи с локальным сервером. Продолжаю проверять подключение.";
 }finally{loading=false}
}
window.addEventListener("hashchange",navigate);
if(offline){
 const frozen=JSON.parse(offline.textContent);
 data=frozen.state;setChanges(frozen.changes);
 $("connection").textContent="Снимок";$("connection").className="warn";$("freeze").hidden=true;
 $("alert").textContent="Автономная копия · "+stamp(data.now,true)+" МСК. Показания на момент сохранения.";
 $("alert").hidden=false;navigate();
}else{navigate();button();refresh();setInterval(refresh,4000)}
