'use strict';
const $=s=>document.querySelector(s), F=['dz','di','mat','vol','tr','qty','inf','adr','cp','ph','sup','dp','cus','ini','actual_vol','actual_date'];
const E=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fd=d=>d?E(String(d).split('-').reverse().join('.')+' г.'):'';
const roles={admin:'Администратор',operator:'Оператор',viewer:'Просмотр'};
const themes=[
  {id:'emco',name:'EMCO · Светлая',colors:['#202124','#d62f2b','#eff1f2','#fff']},
  {id:'emco-dark',name:'EMCO · Графит',colors:['#111214','#d62f2b','#2d3034','#f3f4f4']},
  {id:'light',name:'Светлая',colors:['#ffffff','#2859c5','#f4f6f9','#192436']},
  {id:'graphite',name:'Графит',colors:['#171c23','#70a0ff','#20252d','#36404b']},
  {id:'north',name:'Север',colors:['#16363d','#087b82','#edf3f4','#fff']},
  {id:'terracotta',name:'Терракота',colors:['#362b26','#a84827','#f6f1e9','#fffdf9']},
  {id:'system',name:'Как в системе',colors:['#ffffff','#93a4ba','#20252d','#64748b']}
];
let me=null,R=[],flt='all',last='',defaults={},loading=false,toastTimer,epoch=0,editId=null,editRev=0,copiedFrom=null,editNumber=null,detailId=null,overdueSeen=null,lastDay='',auditRows=[];
const media=matchMedia('(prefers-color-scheme: dark)');
function applyTheme(name){
  if(!themes.some(t=>t.id===name))name='emco';
  try{localStorage.setItem('vgk-theme',name)}catch{}
  document.documentElement.dataset.theme=name==='system'?(media.matches?'graphite':'light'):name;
  $('#theme').value=name;$('#login-theme').value=name;if(typeof updateWallpaper==='function')updateWallpaper();
  document.querySelectorAll('.theme-option').forEach(b=>{b.classList.toggle('selected',b.dataset.theme===name);b.setAttribute('aria-pressed',String(b.dataset.theme===name))});
}
for(const selector of ['#theme','#login-theme'])$(selector).innerHTML=themes.map(t=>`<option value="${t.id}">${t.name}</option>`).join('');
$('#theme-options').innerHTML=themes.map(t=>`<button class="theme-option" data-theme="${t.id}" aria-pressed="false"><span class="swatch">${t.colors.map(c=>`<i style="background:${c}"></i>`).join('')}</span>${t.name}</button>`).join('');
let initialTheme='emco';try{initialTheme=localStorage.getItem('vgk-theme')||'emco'}catch{}
applyTheme(initialTheme);
$('#theme').onchange=$('#login-theme').onchange=e=>applyTheme(e.target.value);
$('#theme-options').onclick=e=>{const b=e.target.closest('[data-theme]');if(b)applyTheme(b.dataset.theme)};
media.addEventListener('change',()=>{if($('#theme').value==='system')applyTheme('system')});
const scenes=[['truck','Карьерный самосвал'],['ship','Морской терминал'],['coal','Погрузка угля'],['conveyor','Конвейер']];
$('#scene').innerHTML=scenes.map(([id,n])=>`<option value="${id}">${n}</option>`).join('');
$('#scene-options').innerHTML=scenes.map(([id,n])=>`<button class="scene-option" data-scene="${id}" aria-pressed="false"><span class="scene-thumb" data-scene="${id}"></span>${n}</button>`).join('');
function applyScene(id){
  if(!scenes.some(x=>x[0]===id))id='truck';
  document.documentElement.dataset.scene=id;$('#scene').value=id;$('#scene-caption').textContent=scenes.find(x=>x[0]===id)[1];
  try{localStorage.setItem('vgk-scene',id)}catch{};if(typeof updateWallpaper==='function')updateWallpaper();
  document.querySelectorAll('.scene-option').forEach(b=>{b.classList.toggle('selected',b.dataset.scene===id);b.setAttribute('aria-pressed',String(b.dataset.scene===id))});
}
let savedScene='truck';try{savedScene=localStorage.getItem('vgk-scene')||'truck'}catch{}
applyScene(savedScene);
$('#scene').onchange=e=>applyScene(e.target.value);
$('#scene-options').onclick=e=>{const b=e.target.closest('.scene-option');if(b)applyScene(b.dataset.scene)};


function toast(message,error=false){
  const t=$('#toast');t.textContent=message;t.classList.toggle('error',error);t.hidden=false;
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>{t.hidden=true},3800);
}
function showLogin(message=''){
  epoch++;if(typeof clearPersonal==='function')clearPersonal();me=null;R=[];last='';defaults={};loading=false;editId=null;editNumber=null;copiedFrom=null;overdueSeen=null;auditRows=[];detailId=null;
  if($('#request-detail').open)$('#request-detail').close();$('#detail-body').replaceChildren();$('#audit-list').replaceChildren();$('#backup-list').replaceChildren();
  $('#workspace').hidden=true;$('#login').hidden=false;
  $('#password').value='';$('#login-error').textContent=message;$('#login-error').hidden=!message;
  F.forEach(k=>$('#'+k).value='');$('#search').value='';$('#ttn-search').value='';$('#user-list').replaceChildren();$('#password-form').reset();$('#user-form').reset();
  render();prev();
}
async function api(url,options={},handle401=true){
  const headers={'X-Requested-With':'VGK-Transport',...(options.headers||{})};
  const r=await fetch('/api'+url,{...options,headers,credentials:'same-origin',cache:'no-store'});
  const data=await r.json().catch(()=>({}));
  if(r.status===401&&handle401)showLogin('Сеанс завершён. Войдите снова.');
  if(!r.ok)throw new Error(data.error||'Ошибка '+r.status);
  return data;
}
const post=(url,d,handle401=true)=>api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)},handle401);
const localDate=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
function resetForm(){
  editId=null;editRev=0;copiedFrom=null;editNumber=null;$('#request-done').checked=false;
  F.forEach(k=>$('#'+k).value=defaults[k]??'');
  const now=new Date(),tomorrow=new Date();tomorrow.setDate(now.getDate()+1);
  $('#dz').value=localDate(now);$('#di').value=localDate(tomorrow);updateEditor();prev();
}
async function showWorkspace(account){
  const current=++epoch;
  me=account;R=[];last='';flt='all';overdueSeen=null;$('#search').value='';$('#ttn-search').value='';
  $('#account-name').textContent=me.username;$('#account-role').textContent=roles[me.role]||me.role;$('#avatar').textContent=me.username.slice(0,1).toUpperCase();if(typeof syncProfile==='function')syncProfile();
  $('#users-card').hidden=$('#nav-audit').hidden=me.role!=='admin';$('#save').disabled=me.role==='viewer';$('#viewer-message').hidden=me.role!=='viewer';
  try{defaults=await api('/defaults')}catch{defaults={vol:'200',qty:'1',tr:'Самосвал'}}
  if(!me||current!==epoch)return;
  resetForm();$('#login').hidden=true;$('#workspace').hidden=false;go('home');render();await load();
  const deep=new URLSearchParams(location.search).get('request');if(deep&&me){const r=find(deep);if(r){go('list');openDetail(r)}else toast('Заявка из QR-кода не найдена.',true)}
}
$('#login-form').onsubmit=async e=>{
  e.preventDefault();const button=$('#login-button');button.disabled=true;$('#login-error').hidden=true;
  try{const account=await post('/login',{username:$('#username').value,password:$('#password').value},false);$('#password').value='';await showWorkspace(account)}
  catch(e){$('#login-error').textContent=e.message;$('#login-error').hidden=false}
  finally{button.disabled=false}
};
$('#logout').onclick=async()=>{try{await post('/logout',{});showLogin()}catch(e){toast('Не удалось выйти: '+e.message,true)}};
async function init(){
  if(location.protocol==='file:'){showLogin('Запустите start.bat и откройте адрес сервера.');return}
  try{await showWorkspace(await api('/me',{},false))}catch{showLogin()}
}
const get=()=>Object.fromEntries(F.map(k=>[k,$('#'+k).value]));
function doc(r){return `<h2>ЗАЯВКА НА САМОСВАЛ${r.n?' № '+E(r.n):''}</h2><table>
<tr><th>Дата заявки</th><td>${fd(r.dz)}</td></tr><tr><th>Поставщик</th><td>${E(r.sup)}</td></tr><tr><th>Заказчик (плательщик)</th><td>${E(r.cus)}</td></tr>
<tr><th>Вид транспорта / Количество</th><td>${E(r.tr)} — ${E(r.qty)}</td></tr><tr><th>Поставщик ТС</th><td>${E(r.sup)}</td></tr>
<tr><th>Телефон диспетчера</th><td>${E(r.dp)}</td></tr><tr><th>Дата исполнения заявки</th><td>${fd(r.di)}</td></tr>
<tr><th>Дополнительная информация</th><td>${E(r.inf)}</td></tr></table><table>
<tr><th>Заказчик</th><td>${E(r.cus)}</td></tr><tr><th>Пункт назначения (полный адрес)</th><td>${E(r.adr)}</td></tr>
<tr><th>Телефон</th><td>${E(r.ph)}</td></tr><tr><th>Контактное лицо</th><td>${E(r.cp)}</td></tr></table><table>
<tr><th>Наименование груза</th><td>${E(r.mat)}</td></tr><tr><th>Общий объём</th><td>${E(r.vol)} м³</td></tr>
<tr><th>ФИО инициатора, должность</th><td>${E(r.ini)}</td></tr></table>`}
const CSS='@page{size:A4;margin:14mm}body{font:13px/1.4 Arial,sans-serif;color:#111;background:#fff;margin:0}h2{text-align:center;font-size:17px}table{width:100%;border-collapse:collapse;margin-bottom:10px}td,th{border:1px solid #888;padding:5px 7px;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#eee;width:38%}tr{break-inside:avoid}';
const full=r=>`<!DOCTYPE html><html lang="ru"><head><meta charset="utf-8"><title>Заявка ${E(r.n||'')}</title><style>${CSS}</style></head><body>${doc(r)}</body></html>`;
function prev(){$('#prev').innerHTML=doc({...get(),n:editNumber||undefined})}
F.forEach(k=>$('#'+k).addEventListener('input',prev));
function printDoc(r){
  if(!r)return;
  if(r.id){const url='/api/requests/'+encodeURIComponent(r.id)+'/document?print=1';const w=window.open(url,'_blank');if(w){try{w.opener=null}catch{}}else toast('Разрешите всплывающие окна для печати.',true);return}
  const w=window.open('','_blank');
  if(w){
    w.document.open();w.document.write(full(r));w.document.close();w.focus();
    setTimeout(()=>{try{w.print()}catch{toast('Не удалось открыть печать.',true)}},250);return
  }
  const f=document.createElement('iframe');f.style.cssText='position:fixed;width:0;height:0;border:0';document.body.appendChild(f);
  f.contentDocument.open();f.contentDocument.write(full(r));f.contentDocument.close();
  setTimeout(()=>{try{f.contentWindow.focus();f.contentWindow.print()}catch{toast('Разрешите всплывающие окна для печати.',true)}setTimeout(()=>f.remove(),2000)},250)
}
$('#prn').onclick=$('#preview-print').onclick=()=>{if(editId!==null){toast('Сохраните изменения перед печатью документа с QR.');return}printDoc(get())};
function status(ok){$('#bn').className='connection '+(ok?'ok':'error');$('#bn span').textContent=ok?'Сервер подключён':'Нет связи с сервером'}
async function load(){
  if(!me||loading)return;
  loading=true;const current=epoch;
  try{const d=await api('/requests');if(!me||current!==epoch)return;status(true);const s=JSON.stringify(d);const day=localDate(new Date());if(s!==last||day!==lastDay){last=s;lastDay=day;R=d;render()}checkNotifications()}
  catch{if(me&&current===epoch)status(false)}finally{if(current===epoch)loading=false}
}
setInterval(load,8000);
$('#request-form').onsubmit=async e=>{
  e.preventDefault();if(!canWrite())return;const b=$('#save');b.disabled=true;
  const data={r:get(),done:$('#request-done').checked};
  try{
    let r;
    if(editId!==null){r=await api('/requests/'+encodeURIComponent(editId),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,rev:editRev})})}
    else{if(copiedFrom!==null)data.copied_from=copiedFrom;r=await post('/requests',data)}
    await load();resetForm();go('list');toast('Заявка №'+r.n+' сохранена. QR-код доступен при печати из реестра.')
  }catch(e){toast('Не удалось сохранить: '+e.message,true)}
  finally{b.disabled=!me||me.role==='viewer'}
};
function updateEditor(){
  $('#editor-title').textContent=editId!==null?'Редактирование №'+editNumber:copiedFrom!==null?'Новая заявка из копии':'Данные заявки';
  $('#editor-chip').textContent=editId!==null?'Редактирование':copiedFrom!==null?'Копия':'Черновик';
  $('#save').textContent=editId!==null?'Сохранить изменения':'Сохранить заявку';
  $('#cancel-edit').hidden=editId===null&&copiedFrom===null;
}
function useRequest(r,copy=false){
  if(!canWrite()||!r)return;resetForm();F.forEach(k=>$('#'+k).value=r[k]??'');
  if(copy){copiedFrom=r.id;$('#dz').value=localDate(new Date());$('#actual_vol').value='';$('#actual_date').value='';$('#request-done').checked=false}
  else{editId=r.id;editRev=r.rev??0;editNumber=r.n;$('#request-done').checked=!!r.done}
  updateEditor();prev();if($('#request-detail').open)$('#request-detail').close();go('new');
}
$('#cancel-edit').onclick=()=>{resetForm();go('list')};
const pages={home:['Главная','Обзор заявок и поставок.'],ocr:['ИИ-документы','Локальное распознавание и проверка товарно-транспортных накладных.'],new:['Новая заявка','Заполните данные — документ сформируется автоматически.'],list:['Реестр заявок','Отслеживайте исполнение и печатайте сохранённые заявки.'],ttn:['Подписанные ТТН','Загружайте PDF и фотографии, находите документы по номеру заявки.'],calendar:['Календарь поставок','Плановое исполнение заявок по дням.'],analytics:['План и факт','Сравнение объёмов и выгрузка отчёта Excel по плановой дате.'],audit:['Журнал и резервные копии','История действий и защищённые архивы данных.'],settings:['Настройки','Управляйте оформлением и доступом к системе.']};
function go(t){
  if(!pages[t]||t==='audit'&&me?.role!=='admin')return;
  document.querySelectorAll('.tab').forEach(x=>x.classList.toggle('on',x.id===t));
  document.querySelectorAll('#nav button').forEach(b=>{b.classList.toggle('on',b.dataset.t===t);if(b.dataset.t===t)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
  $('#crumb').textContent=$('#page-title').textContent=pages[t][0];$('#page-subtitle').textContent=pages[t][1];
  $('#metrics').hidden=['home','ocr','settings','audit','calendar','analytics'].includes(t);$('#new-shortcut').hidden=!['list','ttn','calendar'].includes(t)||!canWrite();
  if(t==='calendar')renderCalendar();if(t==='analytics')renderAnalytics();if(t==='audit')loadAudit();
  if(t==='new'&&editId!==null){$('#page-title').textContent='Редактирование заявки №'+editNumber;$('#crumb').textContent='Редактирование'}
  if(t==='settings'&&me?.role==='admin')loadUsers();if(typeof onPage==='function')onPage(t);
}
$('#new-shortcut').onclick=()=>{resetForm();go('new')};
$('#nav').onclick=e=>{const b=e.target.closest('[data-t]');if(b)go(b.dataset.t)};
$('#flt').onclick=e=>{const b=e.target.closest('[data-f]');if(b){flt=b.dataset.f;document.querySelectorAll('#flt button').forEach(x=>x.classList.toggle('on',x===b));render()}};
$('#search').oninput=$('#ttn-search').oninput=render;
function matches(r,q){return [r.n,r.mat,r.adr,r.di,r.sup,r.cus,...(r.files||[])].some(v=>String(v??'').toLowerCase().includes(q.toLowerCase().trim()))}
const empty=(title,desc)=>`<div class="empty"><strong>${title}</strong>${desc}</div>`;
const canWrite=()=>me&&me.role!=='viewer', canDelete=()=>me&&me.role==='admin';
const find=id=>R.find(x=>String(x.id)===String(id));
const isOverdue=r=>!r.done&&/^\d{4}-\d{2}-\d{2}$/.test(String(r.di||''))&&r.di<localDate(new Date());
const fmtNum=v=>Number(v).toLocaleString('ru-RU',{maximumFractionDigits:2});
const val=v=>v!==null&&v!==undefined&&String(v).trim()!==''&&Number.isFinite(Number(v))&&Number(v)>=0?Number(v):null;
const textNum=v=>v===null?'—':fmtNum(v);
const stateText=r=>r.done?'✓ Выполнена':isOverdue(r)?'Просрочена':'В работе';
function checkNotifications(){
  const ids=new Set(R.filter(isOverdue).map(r=>String(r.id)));
  const count=overdueSeen===null?ids.size:[...ids].filter(id=>!overdueSeen.has(id)).length;
  overdueSeen=ids;if(count)toast('Просроченные заявки: '+count+'. Откройте уведомления.');
}
function goOverdue(){flt='overdue';$('#search').value='';go('list');render()}
$('#overdue-bell').onclick=$('#overdue-open').onclick=goOverdue;

function render(){
  const done=R.filter(r=>r.done).length, overdue=R.filter(isOverdue).length;
  $('#overdue-count').textContent=overdue;$('#overdue-banner').hidden=!overdue||!me;$('#overdue-title').textContent='Просрочено заявок: '+overdue;
  $('#nav-count').textContent=$('#total').textContent=R.length;$('#pending').textContent=R.length-done;$('#completed').textContent=done;$('#with-files').textContent=R.filter(r=>r.files?.length).length;
  document.querySelectorAll('#flt button').forEach(b=>b.classList.toggle('on',b.dataset.f===flt));
  const l=R.filter(r=>(flt==='all'||flt==='overdue'&&isOverdue(r)||flt==='d'&&r.done||flt==='n'&&!r.done)&&matches(r,$('#search').value));
  $('#lc').innerHTML=l.length?l.map(r=>`<div class="request-row" data-id="${E(r.id)}">
    <div class="request-info"><strong>№${E(r.n)} · ${E(r.mat)}</strong><small>План: ${E(r.vol)} м³ · Факт: ${val(r.actual_vol)===null?'—':E(fmtNum(r.actual_vol))+' м³'} · ${fd(r.di)}</small><div class="request-volume">${E(r.adr)}${r.created_by?' · '+E(r.created_by):''}</div></div>
    <button class="badge ${r.done?'done':isOverdue(r)?'overdue':''}" data-action="status" ${canWrite()?'':'disabled'}>${stateText(r)}</button>
    <div class="actions-inline"><button class="btn secondary compact" data-action="view">Карточка</button>
    ${canWrite()?'<button class="btn secondary compact" data-action="edit">Изменить</button><button class="btn secondary compact" data-action="copy">Копировать</button>':''}
    <button class="btn secondary compact" data-action="print">Печать / QR</button>
    ${canDelete()?'<button class="btn secondary compact danger" data-action="delete">Удалить</button>':''}</div></div>`).join(''):empty('Заявки не найдены',R.length?'Измените фильтр или поисковый запрос.':'Создайте первую заявку в разделе «Новая заявка».');
  const t=R.filter(r=>matches(r,$('#ttn-search').value));
  $('#tc').innerHTML=t.length?t.map(r=>`<div class="request-row" data-id="${E(r.id)}"><div class="request-info"><strong>№${E(r.n)} · ${E(r.mat)} · ${E(r.vol)} м³</strong><small>${fd(r.di)} · ${(r.files||[]).length} файлов</small>
    <div class="files">${(r.files||[]).map((name,i)=>`<span class="file-chip"><a href="/api/requests/${encodeURIComponent(r.id)}/ttn/${i}" target="_blank" rel="noopener">${E(name)}</a>${canWrite()?`<button data-action="recognize-file" data-index="${i}" title="Распознать ТТН" aria-label="Распознать ТТН">✦</button>`:''}${r.ttn_meta?.[name]?'<span class="verified-label" title="Проверено сотрудником">✓</span>':''}${canDelete()?`<button data-action="delete-file" data-index="${i}" aria-label="Удалить ТТН">×</button>`:''}</span>`).join('')||'<small>ТТН ещё не прикреплены</small>'}</div></div>
    ${canWrite()?'<label class="btn primary compact">＋ Прикрепить документ<input type="file" accept="application/pdf,image/jpeg,image/png,image/webp" multiple hidden></label>':''}</div>`).join(''):empty('Документы не найдены',R.length?'Измените поисковый запрос.':'Сначала создайте заявку.');
  if(typeof renderHome==='function'){renderHome();refreshOCRRequests()}if($('#calendar').classList.contains('on'))renderCalendar();if($('#analytics').classList.contains('on'))renderAnalytics();
}
$('#lc').onclick=async e=>{
  const b=e.target.closest('[data-action]'),row=e.target.closest('[data-id]');if(!b||!row)return;
  const r=R.find(x=>String(x.id)===row.dataset.id);if(!r)return;
  const id=encodeURIComponent(r.id);b.disabled=true;
  try{
    if(b.dataset.action==='print'){printDoc(r);return}
    if(b.dataset.action==='view'){openDetail(r);return}
    if(b.dataset.action==='edit'||b.dataset.action==='copy'){useRequest(r,b.dataset.action==='copy');return}
    if(b.dataset.action==='status'){await api('/requests/'+id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({done:!r.done})});toast('Статус обновлён.')}
    if(b.dataset.action==='delete'){if(!confirm('Удалить заявку №'+r.n+' и все её ТТН?'))return;await api('/requests/'+id,{method:'DELETE'});toast('Заявка удалена.')}
    await load()
  }catch(e){toast(e.message,true)}finally{b.disabled=false}
};
$('#tc').onchange=async e=>{
  const inp=e.target;if(inp.type!=='file'||!canWrite())return;
  const row=inp.closest('[data-id]');if(!row)return;
  const files=Array.from(inp.files);inp.disabled=true;
  try{for(const file of files){if(file.size>100*1024*1024)throw new Error('Файл больше 100 МБ.');await api('/requests/'+encodeURIComponent(row.dataset.id)+'/ttn?name='+encodeURIComponent(file.name),{method:'POST',body:file})}toast('ТТН прикреплены.')}
  catch(e){toast('Не удалось загрузить: '+e.message,true)}
  finally{inp.value='';inp.disabled=false;await load()}
};
$('#tc').onclick=async e=>{
  const b=e.target.closest('[data-action]'),row=e.target.closest('[data-id]');if(!b||!row)return;if(b.dataset.action==='recognize-file'){openExistingOCR(row.dataset.id,Number(b.dataset.index));return}if(b.dataset.action!=='delete-file'||!confirm('Удалить этот документ?'))return;
  try{await api('/requests/'+encodeURIComponent(row.dataset.id)+'/ttn/'+encodeURIComponent(b.dataset.index),{method:'DELETE'});await load();toast('ТТН удалена.')}catch(e){toast(e.message,true)}
};
$('#password-form').onsubmit=async e=>{
  e.preventDefault();try{await post('/password',{old:$('#old-password').value,password:$('#new-password').value});e.target.reset();showLogin('Пароль изменён. Войдите с новым паролем.')}catch(e){toast(e.message,true)}
};
async function loadUsers(){
  try{const list=await api('/users');if(!me||me.role!=='admin')return;
    $('#user-list').innerHTML=list.map(u=>`<div class="request-row"><div class="request-info"><strong>${E(u.username)}</strong><small>${E(roles[u.role]||u.role)}</small></div>${u.username!==me.username?`<button class="btn secondary compact danger" data-delete-user="${E(u.username)}">Удалить</button>`:'<span class="chip">Вы</span>'}</div>`).join('')
  }catch(e){toast(e.message,true)}
}
$('#user-form').onsubmit=async e=>{
  e.preventDefault();try{await post('/users',{username:$('#new-user').value,role:$('#user-role').value,password:$('#user-password').value});e.target.reset();await loadUsers();toast('Пользователь добавлен.')}catch(e){toast(e.message,true)}
};
$('#user-list').onclick=async e=>{
  const b=e.target.closest('[data-delete-user]');if(!b||!confirm('Удалить пользователя '+b.dataset.deleteUser+'?'))return;
  try{await api('/users/'+encodeURIComponent(b.dataset.deleteUser),{method:'DELETE'});await loadUsers();toast('Пользователь удалён.')}catch(e){toast(e.message,true)}
};

// Deep-linkable, authenticated request card and QR preview.
function openDetail(r){
  if(!r||!me)return;detailId=r.id;
  $('#detail-title').textContent='Заявка №'+r.n+' · '+stateText(r);
  const fields=[['Груз',r.mat],['План, м³',r.vol],['Факт, м³',val(r.actual_vol)===null?'Не внесён':fmtNum(r.actual_vol)],['Дата исполнения',fd(r.di)],['Дата факта',r.actual_date?fd(r.actual_date):'—'],['Количество ТС',r.qty],['Адрес',r.adr],['Поставщик',r.sup],['Заказчик',r.cus],['Контакт',r.cp],['Телефон',r.ph],['ТТН',(r.files||[]).length]];
  $('#detail-body').innerHTML='<div class="detail-grid">'+fields.map(([n,v])=>`<div class="detail-value"><span>${E(n)}</span><strong>${E(v??'—')}</strong></div>`).join('')+'</div><div class="detail-qr"><img alt="QR-код заявки" src="/api/requests/'+encodeURIComponent(r.id)+'/qr.png"><p>Код открывает эту заявку после входа. Телефон должен иметь доступ к адресу сервера.</p></div>';
  if(Object.keys(r.ttn_meta||{}).length)$('#detail-body').innerHTML+='<h2 class="scene-heading">Проверенные ТТН</h2>'+Object.entries(r.ttn_meta).map(([name,m])=>`<div class="detail-ttn"><strong>${E(name)}</strong><small>Проверил: ${E(m.reviewed_by)} · ${E(m.reviewed_at?.slice(0,10))}</small><div class="detail-grid">${[['Номер',m.fields?.number],['Дата',m.fields?.date],['Груз',m.fields?.material],['Количество',[m.fields?.volume,m.fields?.unit].filter(Boolean).join(' ')],['Автомобиль',m.fields?.vehicle],['Поставщик',m.fields?.supplier]].map(([k,v])=>`<div class="detail-value"><span>${k}</span><strong>${E(v||'—')}</strong></div>`).join('')}</div></div>`).join('');
  $('#detail-edit').hidden=$('#detail-copy').hidden=!canWrite();
  if(!$('#request-detail').open)$('#request-detail').showModal();
}
$('#detail-close').onclick=()=>$('#request-detail').close();
$('#detail-print').onclick=()=>printDoc(find(detailId));
$('#detail-edit').onclick=()=>useRequest(find(detailId));
$('#detail-copy').onclick=()=>useRequest(find(detailId),true);

// Monthly delivery calendar, Monday as the first day.
let calDate=new Date(),selectedDay=localDate(new Date());
function renderCalendar(){
  const y=calDate.getFullYear(),m=calDate.getMonth(),first=new Date(y,m,1),offset=(first.getDay()+6)%7,start=new Date(y,m,1-offset),today=localDate(new Date());
  $('#cal-month').textContent=first.toLocaleDateString('ru-RU',{month:'long',year:'numeric'});
  const byDay=new Map();for(const r of R){if(!byDay.has(r.di))byDay.set(r.di,[]);byDay.get(r.di).push(r)}
  let html=['Пн','Вт','Ср','Чт','Пт','Сб','Вс'].map(n=>'<div class="weekday">'+n+'</div>').join('');
  for(let i=0;i<42;i++){
    const d=new Date(start);d.setDate(start.getDate()+i);const iso=localDate(d),list=byDay.get(iso)||[];
    const status=list.some(isOverdue)?'overdue-dot':list.every(r=>r.done)?'done-dot':'due-dot';
    html+=`<button class="day ${d.getMonth()!==m?'outside':''} ${iso===selectedDay?'selected':''} ${iso===today?'today':''}" data-day="${iso}" aria-label="${E(d.toLocaleDateString('ru-RU'))}, заявок: ${list.length}" aria-pressed="${iso===selectedDay}"><span class="day-number">${d.getDate()}</span>${list.length?`<span class="day-count"><i class="legend-dot ${status}"></i>${list.length} заяв.</span>`:''}</button>`;
  }
  $('#calendar-grid').innerHTML=html;$('#cal-date').textContent='Поставки · '+selectedDay.split('-').reverse().join('.');
  $('#cal-new').hidden=!canWrite();
  const list=byDay.get(selectedDay)||[];
  $('#cal-list').innerHTML=list.length?list.map(r=>`<div class="request-row"><div class="request-info"><strong>№${E(r.n)} · ${E(r.mat)}</strong><small>План ${E(r.vol)} м³ · ${E(stateText(r))}</small></div><button class="btn secondary compact" data-view-id="${E(r.id)}">Открыть</button></div>`).join(''):empty('Нет поставок','На эту дату заявки отсутствуют.');
}
function moveMonth(delta){calDate=new Date(calDate.getFullYear(),calDate.getMonth()+delta,1);selectedDay=localDate(calDate);renderCalendar()}
$('#cal-prev').onclick=()=>moveMonth(-1);$('#cal-next').onclick=()=>moveMonth(1);
$('#cal-today').onclick=()=>{calDate=new Date();selectedDay=localDate(calDate);renderCalendar()};
$('#calendar-grid').onclick=e=>{const b=e.target.closest('[data-day]');if(!b)return;selectedDay=b.dataset.day;const [y,m,d]=selectedDay.split('-').map(Number);calDate=new Date(y,m-1,d);renderCalendar()};
$('#cal-list').onclick=e=>{const b=e.target.closest('[data-view-id]');if(b)openDetail(find(b.dataset.viewId))};
$('#cal-new').onclick=()=>{if(!canWrite())return;resetForm();$('#di').value=selectedDay;prev();go('new')};

// Report cohorts use planned date; actual fields are independent of completion status.
function summarize(items){
  let plan=0,actual=0,known=0,done=0,overdue=0;
  for(const r of items){plan+=val(r.vol)||0;const a=val(r.actual_vol);if(a!==null){actual+=a;known++}if(r.done)done++;else if(isOverdue(r))overdue++}
  return {count:items.length,plan,actual,known,done,overdue,variance:items.length&&known===items.length?actual-plan:null}
}
function reportPeriod(){
  const from=$('#report-from').value,to=$('#report-to').value;
  return {from,to,valid:!from||!to||from<=to};
}
function renderAnalytics(){
  const {from,to,valid}=reportPeriod(),url=new URLSearchParams();if(from)url.set('from',from);if(to)url.set('to',to);
  $('#report-export').href='/api/export?'+url.toString();$('#report-export').setAttribute('aria-disabled',String(!valid));
  const items=valid?R.filter(r=>(!from||r.di>=from)&&(!to||r.di<=to)):[];
  const s=summarize(items),m=[['План, м³',textNum(s.plan),'Заявок: '+s.count],['Внесённый факт, м³',s.known?textNum(s.actual):'—','С фактом: '+s.known+' из '+s.count],['Отклонение, м³',textNum(s.variance),s.variance===null?'Требуется полный факт':'Факт − план'],['Просрочено',s.overdue,'По плановой дате']];
  $('#analytics-metrics').innerHTML=m.map(([n,v,sub])=>`<div class="metric"><span>${E(n)}</span><strong>${E(v)}</strong><small>${E(sub)}</small></div>`).join('');
  const map=new Map();for(const r of items){const k=r.mat||'Без наименования';if(!map.has(k))map.set(k,[]);map.get(k).push(r)}
  const groups=[...map].map(([name,recs])=>({name,...summarize(recs)})).sort((a,b)=>b.plan-a.plan||a.name.localeCompare(b.name,'ru'));
  const max=Math.max(1,...groups.map(g=>Math.max(g.plan,g.actual)));
  $('#material-chart').innerHTML=!valid?empty('Проверьте период','Дата начала позже окончания.'):groups.length?groups.map(g=>`<div class="chart-item"><strong>${E(g.name)}</strong><div class="chart-values"><span>План</span><span>${fmtNum(g.plan)} м³</span></div><div class="chart-track"><div class="chart-fill" style="width:${100*g.plan/max}%"></div></div><div class="chart-values"><span>Факт · ${g.known}/${g.count}</span><span>${g.known?fmtNum(g.actual)+' м³':'—'}</span></div><div class="chart-track"><div class="chart-fill fact" style="width:${100*g.actual/max}%"></div></div></div>`).join(''):empty('Нет данных','Выберите другой период или создайте заявку.');
  $('#report-table').innerHTML=groups.map(g=>`<tr><td>${E(g.name)}</td><td class="num">${g.count}</td><td class="num">${fmtNum(g.plan)}</td><td class="num">${g.known?fmtNum(g.actual):'—'}</td><td class="num">${g.known}/${g.count}</td><td class="num">${textNum(g.variance)}</td></tr>`).join('')||'<tr><td colspan="6">Нет данных за период</td></tr>';
  const statuses=[['Выполнено',s.done,'var(--good)'],['В работе',s.count-s.done-s.overdue,'#d49b3f'],['Просрочено',s.overdue,'var(--danger)']];
  $('#status-chart').innerHTML='<div class="status-segments">'+statuses.map(([n,v,c])=>`<span title="${E(n)}: ${v}" style="width:${s.count?100*v/s.count:0}%;background:${c}"></span>`).join('')+'</div>'+statuses.map(([n,v,c])=>`<div class="status-line"><span><i class="legend-dot" style="background:${c}"></i> ${n}</span><strong>${v}</strong></div>`).join('');
}
$('#report-from').onchange=$('#report-to').onchange=renderAnalytics;
$('#report-month').onclick=()=>{const d=new Date();$('#report-from').value=localDate(new Date(d.getFullYear(),d.getMonth(),1));$('#report-to').value=localDate(new Date(d.getFullYear(),d.getMonth()+1,0));renderAnalytics()};
$('#report-all').onclick=()=>{$('#report-from').value=$('#report-to').value='';renderAnalytics()};
$('#report-export').onclick=e=>{if(!reportPeriod().valid){e.preventDefault();toast('Проверьте даты отчёта.',true)}};

// Administrator-only audit and backups.
const actionNames={login:'Вход',logout:'Выход',create:'Создание',edit:'Редактирование',copy:'Копирование',status:'Смена статуса',delete:'Удаление заявки',ttn_review:'Проверка ТТН',ttn_add:'Загрузка ТТН',ttn_delete:'Удаление ТТН',export:'Экспорт Excel',user_add:'Новый пользователь',user_delete:'Удаление пользователя',password:'Смена пароля',backup:'Резервная копия',backup_auto:'Автоматический архив',backup_download:'Скачивание архива'};
function renderAudit(){
  const q=$('#audit-search').value.toLowerCase().trim();
  const rows=auditRows.filter(r=>[r.actor,actionNames[r.action]||r.action,r.request_n,r.detail].some(v=>String(v??'').toLowerCase().includes(q)));
  $('#audit-list').innerHTML=rows.length?rows.map(r=>`<tr><td>${E(new Date(r.at).toLocaleString('ru-RU'))}</td><td>${E(r.actor)}</td><td>${E(actionNames[r.action]||r.action)}</td><td>${r.request_n!=null?'№'+E(r.request_n):'—'}</td><td>${E(r.detail||'—')}</td></tr>`).join(''):'<tr><td colspan="5">Нет записей</td></tr>';
}
async function loadAudit(){
  if(!canDelete())return;
  try{const [events,backups]=await Promise.all([api('/audit'),api('/backups')]);if(!canDelete())return;auditRows=events;renderAudit();$('#backup-list').innerHTML=backups.length?backups.map(b=>`<div class="request-row"><div class="request-info"><strong>${b.name.startsWith('auto-')?'Автоматическая':'Ручная'} · ${E(new Date(b.created).toLocaleString('ru-RU'))}</strong><small>${E(b.name)} · ${fmtNum(b.size/1024)} КБ</small></div><a class="btn secondary compact" href="/api/backups/${encodeURIComponent(b.name)}" download>↓ Скачать ZIP</a></div>`).join(''):empty('Архивов пока нет','Создайте резервную копию.')}
  catch(e){toast(e.message,true)}
}
$('#audit-search').oninput=renderAudit;$('#audit-refresh').onclick=loadAudit;
$('#make-backup').onclick=async()=>{if(!canDelete())return;const b=$('#make-backup');b.disabled=true;try{await post('/backups',{});toast('Резервная копия создана.');await loadAudit()}catch(e){toast(e.message,true)}finally{b.disabled=false}};

