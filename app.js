'use strict';
const $=s=>document.querySelector(s), F=['dz','di','mat','vol','tr','qty','inf','adr','cp','ph','sup','dp','cus','ini'];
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
let me=null,R=[],flt='all',last='',defaults={},loading=false,toastTimer,epoch=0;
const media=matchMedia('(prefers-color-scheme: dark)');
function applyTheme(name){
  if(!themes.some(t=>t.id===name))name='emco';
  try{localStorage.setItem('vgk-theme',name)}catch{}
  document.documentElement.dataset.theme=name==='system'?(media.matches?'graphite':'light'):name;
  $('#theme').value=name;$('#login-theme').value=name;
  document.querySelectorAll('.theme-option').forEach(b=>{b.classList.toggle('selected',b.dataset.theme===name);b.setAttribute('aria-pressed',String(b.dataset.theme===name))});
}
for(const selector of ['#theme','#login-theme'])$(selector).innerHTML=themes.map(t=>`<option value="${t.id}">${t.name}</option>`).join('');
$('#theme-options').innerHTML=themes.map(t=>`<button class="theme-option" data-theme="${t.id}" aria-pressed="false"><span class="swatch">${t.colors.map(c=>`<i style="background:${c}"></i>`).join('')}</span>${t.name}</button>`).join('');
let initialTheme='emco';try{initialTheme=localStorage.getItem('vgk-theme')||'emco'}catch{}
applyTheme(initialTheme);
$('#theme').onchange=$('#login-theme').onchange=e=>applyTheme(e.target.value);
$('#theme-options').onclick=e=>{const b=e.target.closest('[data-theme]');if(b)applyTheme(b.dataset.theme)};
media.addEventListener('change',()=>{if($('#theme').value==='system')applyTheme('system')});

function toast(message,error=false){
  const t=$('#toast');t.textContent=message;t.classList.toggle('error',error);t.hidden=false;
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>{t.hidden=true},3800);
}
function showLogin(message=''){
  epoch++;me=null;R=[];last='';defaults={};loading=false;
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
  F.forEach(k=>$('#'+k).value=defaults[k]??'');
  const now=new Date(),tomorrow=new Date();tomorrow.setDate(now.getDate()+1);
  $('#dz').value=localDate(now);$('#di').value=localDate(tomorrow);prev();
}
async function showWorkspace(account){
  const current=++epoch;
  me=account;R=[];last='';flt='all';$('#search').value='';$('#ttn-search').value='';
  $('#account-name').textContent=me.username;$('#account-role').textContent=roles[me.role]||me.role;$('#avatar').textContent=me.username.slice(0,1).toUpperCase();
  $('#users-card').hidden=me.role!=='admin';$('#save').disabled=me.role==='viewer';$('#viewer-message').hidden=me.role!=='viewer';
  try{defaults=await api('/defaults')}catch{defaults={vol:'200',qty:'1',tr:'Самосвал'}}
  if(!me||current!==epoch)return;
  resetForm();$('#login').hidden=true;$('#workspace').hidden=false;go('new');render();await load();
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
function prev(){$('#prev').innerHTML=doc(get())}
F.forEach(k=>$('#'+k).addEventListener('input',prev));
function printDoc(r){
  if(!r)return;
  const w=window.open('','_blank');
  if(w){
    w.document.open();w.document.write(full(r));w.document.close();w.focus();
    setTimeout(()=>{try{w.print()}catch{toast('Не удалось открыть печать.',true)}},250);return
  }
  const f=document.createElement('iframe');f.style.cssText='position:fixed;width:0;height:0;border:0';document.body.appendChild(f);
  f.contentDocument.open();f.contentDocument.write(full(r));f.contentDocument.close();
  setTimeout(()=>{try{f.contentWindow.focus();f.contentWindow.print()}catch{toast('Разрешите всплывающие окна для печати.',true)}setTimeout(()=>f.remove(),2000)},250)
}
$('#prn').onclick=$('#preview-print').onclick=()=>printDoc(get());
function status(ok){$('#bn').className='connection '+(ok?'ok':'error');$('#bn span').textContent=ok?'Сервер подключён':'Нет связи с сервером'}
async function load(){
  if(!me||loading)return;
  loading=true;const current=epoch;
  try{const d=await api('/requests');if(!me||current!==epoch)return;status(true);const s=JSON.stringify(d);if(s!==last){last=s;R=d;render()}}
  catch{if(me&&current===epoch)status(false)}finally{if(current===epoch)loading=false}
}
setInterval(load,8000);
$('#request-form').onsubmit=async e=>{
  e.preventDefault();if(!me||me.role==='viewer')return;const b=$('#save');b.disabled=true;
  try{const r=await post('/requests',{r:get()});await load();resetForm();go('list');toast('Заявка №'+r.n+' сохранена.')}
  catch(e){toast('Не удалось сохранить: '+e.message,true)}
  finally{b.disabled=!me||me.role==='viewer'}
};
const pages={new:['Новая заявка','Заполните данные — документ сформируется автоматически.'],list:['Реестр заявок','Отслеживайте исполнение и печатайте сохранённые заявки.'],ttn:['Подписанные ТТН','Загружайте PDF и находите документы по номеру заявки.'],settings:['Настройки','Управляйте оформлением и доступом к системе.']};
function go(t){
  if(!pages[t])return;
  document.querySelectorAll('.tab').forEach(x=>x.classList.toggle('on',x.id===t));
  document.querySelectorAll('#nav button').forEach(b=>{b.classList.toggle('on',b.dataset.t===t);if(b.dataset.t===t)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
  $('#crumb').textContent=$('#page-title').textContent=pages[t][0];$('#page-subtitle').textContent=pages[t][1];
  $('#metrics').hidden=t==='settings';$('#new-shortcut').hidden=t==='new'||t==='settings'||!me||me.role==='viewer';
  if(t==='settings'&&me?.role==='admin')loadUsers();
}
$('#new-shortcut').onclick=()=>go('new');
$('#nav').onclick=e=>{const b=e.target.closest('[data-t]');if(b)go(b.dataset.t)};
$('#flt').onclick=e=>{const b=e.target.closest('[data-f]');if(b){flt=b.dataset.f;document.querySelectorAll('#flt button').forEach(x=>x.classList.toggle('on',x===b));render()}};
$('#search').oninput=$('#ttn-search').oninput=render;
function matches(r,q){return [r.n,r.mat,r.adr,r.di,r.sup,r.cus,...(r.files||[])].some(v=>String(v??'').toLowerCase().includes(q.toLowerCase().trim()))}
const empty=(title,desc)=>`<div class="empty"><strong>${title}</strong>${desc}</div>`;
const canWrite=()=>me&&me.role!=='viewer', canDelete=()=>me&&me.role==='admin';
function render(){
  const done=R.filter(r=>r.done).length;
  $('#nav-count').textContent=$('#total').textContent=R.length;$('#pending').textContent=R.length-done;$('#completed').textContent=done;$('#with-files').textContent=R.filter(r=>r.files?.length).length;
  document.querySelectorAll('#flt button').forEach(b=>b.classList.toggle('on',b.dataset.f===flt));
  const l=R.filter(r=>(flt==='all'||(flt==='d')===Boolean(r.done))&&matches(r,$('#search').value));
  $('#lc').innerHTML=l.length?l.map(r=>`<div class="request-row" data-id="${E(r.id)}">
    <div class="request-info"><strong>№${E(r.n)} · ${E(r.mat)} · ${E(r.vol)} м³</strong><small>Исполнение: ${fd(r.di)} · ${E(r.adr)}${r.created_by?' · '+E(r.created_by):''}</small></div>
    <button class="badge ${r.done?'done':''}" data-action="status" ${canWrite()?'':'disabled'}>${r.done?'✓ Выполнена':'В работе'}</button>
    <button class="btn secondary compact" data-action="print">Печать</button>
    ${canDelete()?'<button class="btn secondary compact danger" data-action="delete">Удалить</button>':''}</div>`).join(''):empty('Заявки не найдены',R.length?'Измените фильтр или поисковый запрос.':'Создайте первую заявку в разделе «Новая заявка».');
  const t=R.filter(r=>matches(r,$('#ttn-search').value));
  $('#tc').innerHTML=t.length?t.map(r=>`<div class="request-row" data-id="${E(r.id)}"><div class="request-info"><strong>№${E(r.n)} · ${E(r.mat)} · ${E(r.vol)} м³</strong><small>${fd(r.di)} · ${(r.files||[]).length} PDF</small>
    <div class="files">${(r.files||[]).map((name,i)=>`<span class="file-chip"><a href="/api/requests/${encodeURIComponent(r.id)}/ttn/${i}" target="_blank" rel="noopener">${E(name)}</a>${canDelete()?`<button data-action="delete-file" data-index="${i}" aria-label="Удалить ТТН">×</button>`:''}</span>`).join('')||'<small>ТТН ещё не прикреплены</small>'}</div></div>
    ${canWrite()?'<label class="btn primary compact">＋ Прикрепить PDF<input type="file" accept="application/pdf,.pdf" multiple hidden></label>':''}</div>`).join(''):empty('Документы не найдены',R.length?'Измените поисковый запрос.':'Сначала создайте заявку.');
}
$('#lc').onclick=async e=>{
  const b=e.target.closest('[data-action]'),row=e.target.closest('[data-id]');if(!b||!row)return;
  const r=R.find(x=>String(x.id)===row.dataset.id);if(!r)return;
  const id=encodeURIComponent(r.id);b.disabled=true;
  try{
    if(b.dataset.action==='print'){printDoc(r);return}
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
  const b=e.target.closest('[data-action="delete-file"]'),row=e.target.closest('[data-id]');if(!b||!row||!confirm('Удалить этот PDF?'))return;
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
if(location.protocol==='file:')showLogin('Запустите start.bat, затем откройте адрес сервера.');else init();
