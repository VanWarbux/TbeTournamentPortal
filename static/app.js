const root=document.querySelector('#app');let me,ts=[],rs=[],mine=false,filter='',ageFilter='',discFilter='',limit=120;
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ages=['U9','U11','U13','U15','U17','U19','U22','O19','O35'], discs=['Einzel','Doppel','Mixed'], statuses=['Möchte spielen','Gemeldet','Entfernt'];
const opts=(a,v)=>a.map(x=>`<option ${x===v?'selected':''}>${esc(x)}</option>`).join('');
async function api(path,data){let r=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Portal':'1'},body:JSON.stringify(data)});let j=await r.json();if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:'Anfrage fehlgeschlagen');return j}
async function act(fn){try{await fn()}catch(e){alert(e.message)}}
function auth(reg=false){root.innerHTML=`<section><h2>${reg?'Registrierung':'Anmelden'}</h2><form id="auth"><input name="first" placeholder="Vorname" required><input name="last" placeholder="Nachname" required><input name="password" type="password" placeholder="Passwort" required>${reg?'<input name="repeat" type="password" placeholder="Passwort wiederholen" required><input name="code" type="password" placeholder="Vereinscode" required>':''}<button>${reg?'Registrieren':'Anmelden'}</button></form><button class="secondary" onclick="auth(${!reg})">${reg?'Zur Anmeldung':'Konto erstellen'}</button></section>`;document.querySelector('#auth').onsubmit=e=>{e.preventDefault();act(async()=>{let d=Object.fromEntries(new FormData(e.target));if(reg){if(d.password!==d.repeat)throw Error('Passwörter stimmen nicht überein');await api('register',d)}await api('login',d);await boot()})}}
async function boot(){try{me=await api('me')}catch{auth();return}await refresh()}
async function refresh(){[ts,rs]=await Promise.all([api('tournaments'),api('registrations')]);render()}
function link(url,label){try{let u=new URL(url);if(!['http:','https:'].includes(u.protocol))return '';return `<a target="_blank" rel="noopener" href="${esc(u.href)}">${label}</a>`}catch{return ''}}
const berlinHour = new Intl.DateTimeFormat('de-DE', {
    timeZone: 'Europe/Berlin', hour: '2-digit', hourCycle: 'h23'
});
function greeting(now = new Date()) {
    const hour = Number(berlinHour.formatToParts(now).find(part => part.type === 'hour').value);
    if (hour < 5 || hour >= 18) return 'Guten Abend';
    return hour < 11 ? 'Guten Morgen' : 'Guten Tag';
}
function refreshGreeting() {
    const label = document.getElementById('greeting');
    if (label) label.textContent = greeting();
}
setInterval(refreshGreeting, 60000);
document.addEventListener('visibilitychange', refreshGreeting);

function render(focusId){root.innerHTML=`<section><span id="greeting">${greeting()}</span> <strong>${esc(me.first)} ${esc(me.last)}</strong> <button onclick="mine=false;render()">Alle Turniere</button><button onclick="mine=true;render()">Meine Turniere</button><button class="secondary" onclick="act(async()=>{await api('logout',{});auth()})">Abmelden</button>${me.admin?`<button onclick="admin()">Administration · <span id="pendingCount">${pendingCount()}</span> offen</button>`:''}<nav class="references" aria-label="Badminton-Links">
<a href="https://www.turnier.de/find/player?${new URLSearchParams({q:[me.first.trim(),me.last.trim()].join(" ").trim()})}" target="_blank" rel="noopener noreferrer">Mein Profil auf turnier.de suchen</a>
<a href="https://www.badminton.de/fileadmin/user_upload/drlrl_u19_punktetabelle_20231108_u09-bis-o19.pdf" target="_blank" rel="noopener noreferrer">DBV-Punktetabelle (PDF)</a>
<a href="https://tbe.widomo.de/" target="_blank" rel="noopener noreferrer">Rundenspiele (Widomo)</a>
</nav></section><p class="disclaimer">Alle Angaben ohne Gewähr, im Zweifelsfall die Auschreibung anschauen. Fahrzeit und Entfernung ohne Verkehr. Fahrzeiten und Entfernung ab Eltville.</p>`;if(mine){root.insertAdjacentHTML('beforeend',personalView());return}root.insertAdjacentHTML('beforeend',`${upcomingDeadlines()}<section><input placeholder="Name oder Ort" value="${esc(filter)}" onchange="filter=this.value;render()"><select onchange="ageFilter=this.value;render()"><option value="">Alle Altersklassen</option>${opts(ages,ageFilter)}</select><select onchange="discFilter=this.value;render()"><option value="">Alle Disziplinen</option>${opts(discs,discFilter)}</select><label>Fahrzeit unter <input type="number" min="1" max="120" value="${limit}" onchange="limit=Math.min(120,Number(this.value));render()" style="width:65px"> Min.</label>${categories()}</section><div id="list"></div>`);
let visible=ts.filter(t=>t.id===focusId||matches(t));
document.querySelector('#list').innerHTML=visible.map(t=>{let regs=rs.filter(r=>r.tournament_id===t.id);return `<article id="event-${t.id}" tabindex="-1"><h3>${levelBadge(t)}${esc(t.name)} ${t.recommended?'★':''}</h3><div class="meta"><small>${esc(t.dates)} · ${esc(t.place)} · ${trip(t)} ${t.hidden?'· Ausgeblendet':''}</small>${deadlineLabel(t.deadline)}</div><p>${link(t.tournament_link||t.source,'DBV')} ${link(t.pdf,'Ausschreibung')} ${esc(t.note)} ${singleButton(t)}</p><div id="meldungen-${t.id}" tabindex="-1">${registrationList(regs,t.id)}</div><details class="event-details"><summary>Disziplinen und Anmeldung</summary><div class="scroll"><table><tr><th>AK</th><th>Disziplin</th><th>Tag / Start</th></tr>${t.competitions.filter(c=>(!ageFilter||c.age===ageFilter)&&(!discFilter||c.discipline===discFilter)).map(c=>`<tr title="${esc(c.evidence)}"><td>${esc(c.age)}</td><td>${esc(c.discipline)} ${esc(c.gender)}</td><td>${scheduleCell(c)}</td></tr>`).join('')}</table></div>${registrationForm(t)}</details>${me.admin?`<button onclick="edit(${t.id})">Bearbeiten</button>`:''}</article>`}).join('')||'<section>Keine passenden Turniere. Der Import kann noch ausstehen.</section>'}
function register(form,id){act(async()=>{await api('registration',{...Object.fromEntries(new FormData(form)),tournament_id:id});await refresh()})}
function changeReg(i,remove,status){act(async()=>{await api('registration',{...rs[i],remove,status});await refresh()})}
async function saveLimits(form){
    const button=form.querySelector('button'),notice=form.querySelector('output');
    button.disabled=true;
    try{
        const values=await api('admin/limits',{signup:Number(form.elements.signup.value),withdraw:Number(form.elements.withdraw.value)});
        notice.textContent=`Gespeichert. Anmeldung bis ${values.signup} h, Abmeldung bis ${values.withdraw} h vor Meldeschluss.`;
        ts=await api('tournaments');
        document.getElementById('pendingRequests').innerHTML=openRequests();
    }catch(error){notice.textContent=error.message}
    finally{button.disabled=false}
}
async function showImport(){
    const panel=document.querySelector('#importStatus');
    if(!panel)return;
    const status=await api('admin/status');
    if(!panel.isConnected)return;
    const form=document.getElementById('limits');
    if(form&&!form.dataset.loaded){
        form.elements.signup.value=status.limits.signup;
        form.elements.withdraw.value=status.limits.withdraw;
        form.dataset.loaded='1';
        form.hidden=false;
    }
    const mail=document.getElementById('mailControls');
    if(mail && !mail.childElementCount){
        mail.innerHTML=`<form onsubmit="event.preventDefault();saveRecipient(this)">
            <label>Empfänger für Test- und Sammelmails<br>
            <input name="recipient" type="email" required maxlength="254" size="32" value="${esc(status.mail_to)}" oninput="updateMailButtons(this.form)"></label>
            <button>Empfänger speichern</button></form>
            <p role="status"></p>`+(status.mail_ready?`
            <button onclick="sendAdminMail(this,'test')">Testmail senden</button>
            <button class="secondary" onclick="sendAdminMail(this,'reminder')">Fällige Sammelmail senden</button>
            <br><small>Die Testmail enthält keine Teilnehmerdaten. Bei offenen Wünschen geht am Vortag um 0 Uhr und am letzten Meldetag um 22 Uhr jeweils eine Sammelmail raus. Der manuelle Versand betrifft den Meldeschluss morgen.</small>`:'E-Mail-Versand nicht eingerichtet.');
        updateMailButtons(mail.querySelector('form'));
    }
    const last=status.last_import?new Date(status.last_import).toLocaleString('de-DE',{timeZone:'Europe/Berlin'}):'Noch kein erfolgreicher Import';
    panel.innerHTML=`<p>Letzter erfolgreicher Import: <strong>${esc(last)}</strong></p>
        <p>Spätestes Startdatum im letzten Import: ${esc(status.last_start||'–')}</p>
        <p>${status.running?'Import läuft …':esc(status.import_status)}</p>`;

    if(status.running)setTimeout(()=>act(showImport),2000);
}
async function admin(){await act(async()=>{let users;[users,ts,rs]=await Promise.all([api('admin/users'),api('tournaments'),api('registrations')]);root.innerHTML=`<section><button onclick="act(refresh)">Zurück</button><h2>Administration</h2><div id="pendingRequests">${openRequests()}</div></section><section>
<h3>Vereinscode</h3>
<div id="clubCode" aria-live="polite"></div>
<form id="confirmCode" hidden onsubmit="event.preventDefault();saveClubCode(this,true)">
<label>Aktueller Vereinscode <input name="code" autocomplete="off" required></label><button>Code bestätigen</button></form>
<details><summary>Vereinscode ändern</summary>
<form onsubmit="event.preventDefault();saveClubCode(this,false)"><input name="code" autocomplete="off" placeholder="Neuer Vereinscode" minlength="8" required><button>Code ändern</button></form></details>
</section><section><h3>Meldefristen</h3>
<p>Der Meldeschluss liegt am Ende des angegebenen Tages (deutsche Zeit). Gib an, wie viele Stunden vorher die Online-Anmeldung und die Abmeldung schließen. 0 erlaubt Änderungen bis zum Meldeschluss. Bestätigte Meldungen kann nur der Trainer ändern.</p>
<form hidden id="limits" onsubmit="event.preventDefault();saveLimits(this)">
<label>Anmeldung (Stunden) <input name="signup" type="number" min="0" max="8760" required></label>
<label>Abmeldung (Stunden) <input name="withdraw" type="number" min="0" max="8760" required></label>
<button>Fristen speichern</button><output role="status"></output></form></section>
<section><h3>E-Mail-Versand</h3><div id="mailControls"></div></section><section><h3>Turnierimport</h3><div id="importStatus" aria-live="polite"></div>
<p>Automatische Aktualisierung bei einer geänderten Turniere.csv auf GitHub (main).</p>
<button onclick="edit()">Turnier manuell anlegen</button></section><section><h3>Benutzer</h3>${users.map(u=>`<p>${esc(u.first)} ${esc(u.last)} ${u.admin?'(Admin)':''} <button onclick="resetUser(${u.id})">Passwort setzen</button>${!u.admin?`<button onclick="deleteUser(${u.id})">Löschen</button>`:''}</p>`).join('')}</section>`;await Promise.all([showImport(),showClubCode()])})}
function resetUser(id){let password=prompt('Neues Passwort');if(password)act(async()=>{await api('admin/user',{id,password});alert('Passwort gesetzt')})}
function deleteUser(id){if(confirm('Konto und Teilnahmen löschen?'))act(async()=>{await api('admin/user',{id,delete:true});await admin()})}
function edit(id){let t=ts.find(x=>x.id===id)||{source:'manual:'+crypto.randomUUID(),competitions:[]};root.innerHTML=`<section><button onclick="render()">Zurück</button><h2>Turnier bearbeiten</h2><form id="edit">${['source','name','place','dates','minutes','distance_km','category','organizer','pdf','note'].map(k=>`<label>${({dates:'Datum (TT.MM.JJJJ)',organizer:'Veranstalter (bei Meisterschaften HES)',category:'Kategorie (z. B. C1)',distance_km:'Entfernung in km',minutes:'Fahrzeit in Minuten'})[k]||k}<br><input name="${k}" value="${esc(t[k])}" ${k==='source'?'readonly':''}></label><br>`).join('')}<label>Turnierart<br><select name="event_type">${opts(['','Rangliste','Meisterschaft'],t.event_type)}</select></label><br><label>Meldeschluss<br><input type="date" name="deadline" value="${esc(t.deadline)}"></label><br><label><input type="checkbox" name="recommended" ${t.recommended?'checked':''}>Empfohlen</label><label><input type="checkbox" name="hidden" ${t.hidden?'checked':''}>Ausgeblendet</label><p>Konkurrenzen (JSON)</p><textarea name="competitions">${esc(JSON.stringify(t.competitions,null,2))}</textarea><button>Speichern</button></form></section>`;document.querySelector('#edit').onsubmit=e=>{e.preventDefault();act(async()=>{let d=Object.fromEntries(new FormData(e.target));d.minutes=d.minutes===''?null:Number(d.minutes);d.competitions=JSON.parse(d.competitions);d.recommended=!!d.recommended;d.hidden=!!d.hidden;await api('admin/tournament',d);await refresh()})}}
boot().catch(e=>root.textContent=e.message);

async function showClubCode(){
    const panel=document.querySelector('#clubCode');
    const {code}=await api('admin/code');
    if(!panel.isConnected)return;
    document.querySelector('#confirmCode').hidden=code!==null;
    panel.innerHTML=code===null
        ?'<p>Der bisherige Code ist nur als Prüfwert gespeichert. Bestätige ihn einmal oder warte auf die nächste erfolgreiche Registrierung.</p>'
        :`<p>Aktueller Vereinscode <strong style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(code)}</strong></p>`;
}
function saveClubCode(form,confirmOnly){
    act(async()=>{
        await api('admin/code',{code:form.elements.code.value,confirm_only:confirmOnly});
        form.reset();
        if(!confirmOnly)form.closest('details').open=false;
        await showClubCode();
    });
}
