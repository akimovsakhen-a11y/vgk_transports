'use strict';
// Personal workspace and installable mobile shell.
const root=document.documentElement;
const readPref=(k,d)=>{try{return localStorage.getItem(k)||d}catch{return d}};
const writePref=(k,v)=>{try{localStorage.setItem(k,v)}catch{}};
const autoWall={emco:'truck','emco-dark':'coal',light:'conveyor',graphite:'coal',north:'ship',terracotta:'truck'};
const wallChoices=[['auto','По теме'],['side','Как в меню'],...scenes,['none','Без фото']];
let wallChoice=readPref('vgk-wallpaper','auto'),wallStrength=Number(readPref('vgk-wall-strength','25'));
function updateWallpaper(){
  if(!wallChoices.some(x=>x[0]===wallChoice))wallChoice='auto';
  const theme=root.dataset.theme,scene=wallChoice==='auto'?(autoWall[theme]||'truck'):wallChoice==='side'?root.dataset.scene:wallChoice;
  root.dataset.wallpaper=scene;root.style.setProperty('--wall-opacity',String(Math.max(0,Math.min(65,wallStrength))/100));
  document.querySelectorAll('#wallpaper-options button').forEach(b=>{b.classList.toggle('selected',b.dataset.wall===wallChoice);b.setAttribute('aria-pressed',String(b.dataset.wall===wallChoice))});
}
$('#wallpaper-options').innerHTML=wallChoices.map(([id,n])=>`<button class="scene-option" data-wall="${id}" aria-pressed="false">${scenes.some(x=>x[0]===id)?`<span class="scene-thumb" data-scene="${id}"></span>`:''}${n}</button>`).join('');
$('#wall-strength').value=wallStrength;
$('#wall-strength').oninput=e=>{wallStrength=Number(e.target.value);writePref('vgk-wall-strength',wallStrength);updateWallpaper()};
$('#wallpaper-options').onclick=e=>{const b=e.target.closest('[data-wall]');if(!b)return;wallChoice=b.dataset.wall;writePref('vgk-wallpaper',wallChoice);updateWallpaper()};
updateWallpaper();
const mobile=matchMedia('(max-width: 880px)');
let collapsed=readPref('vgk-sidebar','open')==='collapsed',drawer=false;
function syncSidebar(){
  root.dataset.sidebar=collapsed?'collapsed':'open';root.dataset.drawer=drawer&&mobile.matches?'open':'closed';
  $('#sidebar-scrim').hidden=!(drawer&&mobile.matches);
  $('#menu-toggle').setAttribute('aria-expanded',String(mobile.matches?drawer:!collapsed));
  $('#menu-toggle').setAttribute('aria-label',mobile.matches?(drawer?'Закрыть меню':'Открыть меню'):(collapsed?'Развернуть меню':'Свернуть меню'));
  $('#sidebar').inert=mobile.matches&&!drawer;
}
$('#menu-toggle').onclick=()=>{if(mobile.matches)drawer=!drawer;else{collapsed=!collapsed;writePref('vgk-sidebar',collapsed?'collapsed':'open')}syncSidebar()};
$('#sidebar-scrim').onclick=()=>{drawer=false;syncSidebar();$('#menu-toggle').focus()};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&drawer){drawer=false;syncSidebar();$('#menu-toggle').focus()}});
mobile.addEventListener('change',()=>{drawer=false;syncSidebar()});syncSidebar();

const widgetDefs=[['summary','Сводка заявок'],['deliveries','Ближайшие поставки'],['overdue','Просроченные'],['plan','План и факт'],['recent','Последние заявки'],['documents','Документы'],['quick','Быстрые действия']];
const defaultWidgets=widgetDefs.map(x=>x[0]);
const baseProfile=()=>({display_name:'',color:'red',avatar:'',widgets:[...defaultWidgets],density:'comfortable'});
let P=baseProfile(), draftWidgets=[];
const jsonPut=(url,d)=>api(url,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});
function setAvatar(el){
  const name=P.display_name||me?.username||'';
  el.dataset.color=P.color;el.textContent=name.trim().split(/\s+/).slice(0,2).map(x=>x[0]?.toUpperCase()||'').join('')||'•';
  if(P.avatar&&me){const img=document.createElement('img');img.alt='';img.src='/api/profile/avatar?v='+encodeURIComponent(P.avatar);img.onerror=()=>img.remove();el.append(img)}
}
function syncProfile(){
  P={...baseProfile(),...(me?.profile||{})};$('#account-name').textContent=P.display_name||me?.username||'';
  $('#profile-name').value=P.display_name;$('#profile-color').value=P.color;
  setAvatar($('#avatar'));setAvatar($('#profile-avatar'));renderHome();
}
function applyProfile(p){if(!me)return;me.profile=p;syncProfile()}
$('#profile-form').onsubmit=async e=>{e.preventDefault();const token=epoch;try{const p=await jsonPut('/profile',{display_name:$('#profile-name').value,color:$('#profile-color').value});if(token===epoch){applyProfile(p);toast('Профиль сохранён')}}catch(e){toast(e.message,true)}};
$('#avatar-file').onchange=async e=>{
  const f=e.target.files[0];if(!f)return;const token=epoch;
  try{
    if(f.size>20*1024*1024)throw Error('Фото больше 20 МБ');
    const data=await new Promise((ok,no)=>{const reader=new FileReader();reader.onload=()=>ok(reader.result);reader.onerror=no;reader.readAsDataURL(f)});
    const img=await new Promise((ok,no)=>{const im=new Image();im.onload=()=>ok(im);im.onerror=()=>no(Error('Не удалось прочитать фото'));im.src=data});
    const canvas=document.createElement('canvas');canvas.width=canvas.height=256;const ctx=canvas.getContext('2d');const size=Math.min(img.naturalWidth,img.naturalHeight);ctx.drawImage(img,(img.naturalWidth-size)/2,(img.naturalHeight-size)/2,size,size,0,0,256,256);
    const blob=await new Promise(ok=>canvas.toBlob(ok,'image/png'));if(!blob||token!==epoch)return;
    const p=await api('/profile/avatar',{method:'PUT',body:blob});if(token===epoch){applyProfile(p);toast('Аватар обновлён')}
  }catch(e){toast(e.message||'Не удалось загрузить фото',true)}finally{e.target.value=''}
};
$('#avatar-remove').onclick=async()=>{const token=epoch;try{const p=await api('/profile/avatar',{method:'DELETE'});if(token===epoch)applyProfile(p)}catch(e){toast(e.message,true)}};
const miniRows=(items,desc)=>items.length?items.slice(0,5).map(r=>`<button class="home-list-row" data-view-id="${E(r.id)}"><span><strong>№${E(r.n)} · ${E(r.mat)}</strong><small>${fd(r.di)} · ${E(r.vol)} м³</small></span><span class="mini-arrow">›</span></button>`).join(''):`<div class="home-empty">${E(desc)}</div>`;
const homeLink=(page,label)=>`<button class="home-link" data-go="${page}">${label} →</button>`;
function renderHome(){
  if(!me){$('#home-widgets').replaceChildren();return}
  const today=localDate(new Date()),done=R.filter(r=>r.done).length,late=R.filter(isOverdue),upcoming=R.filter(r=>!r.done&&r.di>=today).sort((a,b)=>a.di.localeCompare(b.di)),docCount=R.reduce((a,r)=>a+(r.files||[]).length,0),withDocs=R.filter(r=>r.files?.length).length,missing=R.filter(r=>r.done&&!r.files?.length).length,stats=summarize(R),rate=stats.plan?stats.actual/stats.plan*100:0;
  $('#home-greeting').textContent='Здравствуйте, '+(P.display_name||me.username);
  $('#home-date').textContent=new Date().toLocaleDateString('ru-RU',{weekday:'long',day:'numeric',month:'long',year:'numeric'});
  document.querySelector('#home [data-go="new"]').hidden=!canWrite();
  const content={
    summary:`<div class="home-stat-grid"><div><small>Всего</small><strong>${R.length}</strong></div><div><small>В работе</small><strong>${R.length-done}</strong></div><div><small>Выполнено</small><strong>${done}</strong></div></div>${homeLink('list','Реестр')}`,
    deliveries:miniRows(upcoming,'Нет предстоящих поставок')+homeLink('calendar','Календарь'),
    overdue:miniRows(late,'Нет просроченных заявок')+`<button class="home-link" data-overdue="true">Все просроченные (${late.length}) →</button>`,
    plan:`<div class="home-plan"><div><small>План, м³</small><strong>${fmtNum(stats.plan)}</strong></div><div><small>Факт, м³</small><strong>${stats.known?fmtNum(stats.actual):'—'}</strong></div></div><div class="home-progress"><i style="width:${Math.min(100,Math.max(0,rate))}%"></i></div><p class="small muted">Факт внесён: ${stats.known} из ${stats.count} заявок</p>${homeLink('analytics','Аналитика')}`,
    recent:miniRows(R,'Реестр пока пуст')+homeLink('list','Все заявки'),
    documents:`<div class="home-stat-grid"><div><small>Файлы</small><strong>${docCount}</strong></div><div><small>С ТТН</small><strong>${withDocs}</strong></div><div><small>Закрыто без ТТН</small><strong>${missing}</strong></div></div>${homeLink('ttn','Документы')}`,
    quick:`<div class="home-quick">${canWrite()?'<button class="btn primary" data-go="new">＋ Заявка</button>':''}<button class="btn secondary" data-go="ttn">Документы ТТН</button><button class="btn secondary" data-go="calendar">Календарь</button><a class="btn secondary" href="/api/export" download>↓ Excel</a></div>`
  };
  $('#home-widgets').dataset.density=P.density;
  $('#home-widgets').innerHTML=P.widgets.length?P.widgets.filter(k=>content[k]!==undefined).map(k=>`<article class="card home-widget" data-widget="${k}"><h2>${widgetDefs.find(x=>x[0]===k)[1]}</h2>${content[k]}</article>`).join(''):'<div class="card">Виджеты скрыты. Добавьте нужные блоки в настройках главной.</div>';
}
$('#home').onclick=e=>{const b=e.target.closest('[data-go],[data-view-id],[data-overdue]');if(!b)return;if(b.dataset.viewId)openDetail(find(b.dataset.viewId));else if(b.dataset.overdue)goOverdue();else{if(b.dataset.go==='new')resetForm();go(b.dataset.go)}};
function drawWidgetConfig(){
  const order=[...draftWidgets,...defaultWidgets.filter(k=>!draftWidgets.includes(k))];
  $('#widget-config').innerHTML=order.map(k=>{const i=draftWidgets.indexOf(k);return `<div class="widget-config-row"><label class="check-line"><input type="checkbox" data-widget-toggle="${k}" ${i>=0?'checked':''}> ${widgetDefs.find(x=>x[0]===k)[1]}</label><div><button class="btn secondary compact" data-move="up" data-widget-key="${k}" aria-label="Выше" ${i<=0?'disabled':''}>↑</button><button class="btn secondary compact" data-move="down" data-widget-key="${k}" aria-label="Ниже" ${i<0||i===draftWidgets.length-1?'disabled':''}>↓</button></div></div>`}).join('');
}
$('#home-customize').onclick=()=>{draftWidgets=[...P.widgets];$('#home-density').value=P.density;drawWidgetConfig();$('#home-editor').hidden=false;$('#home-editor').scrollIntoView({block:'nearest',behavior:'smooth'})};
$('#home-close').onclick=()=>$('#home-editor').hidden=true;
$('#widget-config').onchange=e=>{const k=e.target.dataset.widgetToggle;if(!k)return;draftWidgets=e.target.checked?[...draftWidgets,k]:draftWidgets.filter(x=>x!==k);drawWidgetConfig()};
$('#widget-config').onclick=e=>{const b=e.target.closest('[data-move]');if(!b)return;const i=draftWidgets.indexOf(b.dataset.widgetKey),j=i+(b.dataset.move==='up'?-1:1);if(i<0||j<0||j>=draftWidgets.length)return;[draftWidgets[i],draftWidgets[j]]=[draftWidgets[j],draftWidgets[i]];drawWidgetConfig()};
$('#home-reset').onclick=()=>{draftWidgets=[...defaultWidgets];$('#home-density').value='comfortable';drawWidgetConfig()};
$('#home-save').onclick=async()=>{const token=epoch;try{const p=await jsonPut('/profile',{widgets:draftWidgets,density:$('#home-density').value});if(token===epoch){applyProfile(p);$('#home-editor').hidden=true;toast('Главная страница настроена')}}catch(e){toast(e.message,true)}};

function clearPersonal(){
  P=baseProfile();$('#profile-form').reset();$('#avatar').replaceChildren();$('#profile-avatar').replaceChildren();$('#home-widgets').replaceChildren();$('#home-greeting').textContent='Ваш рабочий день';$('#home-editor').hidden=true;drawer=false;syncSidebar();
}
function onPage(t){drawer=false;syncSidebar();if(t==='home')renderHome()}
// Installation uses only the public application shell. API responses are never cached.
let installPrompt=null;
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e;$('#install-app').hidden=false});
window.addEventListener('appinstalled',()=>{installPrompt=null;$('#install-app').hidden=true;$('#install-info').textContent='Приложение установлено.'});
$('#install-app').onclick=async()=>{if(!installPrompt)return;const p=installPrompt;installPrompt=null;$('#install-app').hidden=true;await p.prompt()};
if(matchMedia('(display-mode: standalone)').matches)$('#install-info').textContent='Приложение открыто в автономном окне. Для работы с данными нужна связь с сервером.';
if('serviceWorker' in navigator&&window.isSecureContext)navigator.serviceWorker.register('/sw.js').catch(()=>{});
else if(location.protocol!=='file:')$('#install-info').textContent='Мобильный интерфейс доступен. Для установки приложения включите HTTPS на сервере.';
if(location.protocol==='file:')showLogin('Запустите start.bat, затем откройте адрес сервера.');else init();
