const levels=['E','D','C','B','A'], selectedLevels=new Set();
function level(t){return levels.includes(t.category?.[0])?t.category[0]:''}
function toggleLevel(box){
    if(box.checked)selectedLevels.add(box.value);
    else selectedLevels.delete(box.value);
    render();
}
function categories(){
    return `<fieldset class="levels"><legend>Kategorie · Mehrfachauswahl</legend>
        ${levels.map(l=>`<label class="tag level-${l}"><input type="checkbox" value="${l}" onchange="toggleLevel(this)" ${selectedLevels.has(l)?'checked':''}>${l}</label>`).join('')}
        <button type="button" class="secondary" onclick="selectedLevels.clear();render()">Alle Kategorien</button>
        <button type="button" class="secondary" aria-expanded="false" aria-controls="levelHelp"
            onclick="const help=document.getElementById('levelHelp');help.hidden=!help.hidden;this.setAttribute('aria-expanded',String(!help.hidden))">Level erklärt</button>
        <div id="levelHelp" hidden>Die Level reichen von E bis A.
            <ul><li><strong>E und D</strong> für Einsteiger</li>
            <li><strong>C</strong> für Fortgeschrittene</li>
            <li><strong>B und A</strong> für Profis</li></ul>
        </div></fieldset>`;
}
function deadlineLabel(date,now=new Date()){
    if(!date)return '<span class="tag">Meldeschluss unbekannt</span>';
    const today=berlinToday(now);
    const days=(Date.parse(date)-Date.parse(today))/86400000;
    const hint=days<0?'abgelaufen':days===0?'heute':days===1?'morgen':`noch ${days} Tage`;
    const color=days<3?'urgent':days<=7?'soon':'early';
    return `<span class="tag ${color}">Meldeschluss ${esc(date.split('-').reverse().join('.'))} · ${hint}</span>`;
}
function trip(t){
    const duration=t.minutes==null?'Fahrzeit unbekannt':t.minutes+' Min.';
    const distance=t.distance_km==null?'':' · '+t.distance_km.toLocaleString('de-DE')+' km';
    return `<span title="Ab Eltville">${esc(duration+distance)}</span>`;
}
function disciplines(t,age){
    return discs.filter(d=>t.competitions.some(c=>c.age===age&&c.discipline===d));
}
function updateDisciplines(form,id){
    const choices=disciplines(ts.find(t=>t.id===id),form.elements.age.value);
    const select=form.elements.discipline;
    select.innerHTML='<option value="">Disziplin wählen</option>'+opts(choices);
    select.disabled=!choices.length;
    updatePartner(form);
}
function updatePartner(form){
    const {discipline,partner}=form.elements;
    const paired=['Doppel','Mixed'].includes(discipline.value);
    partner.hidden=partner.disabled=!paired;
    partner.required=paired;
    if(!paired)partner.value='';
    form.querySelector('button').disabled=!discipline.value;
}
function closed(until,now=Date.now()){
    return !!until && Date.parse(until)<=now;
}
const contactCoach='Bitte melde dich direkt per WhatsApp beim Trainer.';
function withdrawal(r,i,t){
    if(!me.admin && (r.status==='Gemeldet'||closed(t.withdraw_until)))
        return '<small>Abmeldung nur über den Trainer. '+contactCoach+'</small>';
    return `<button class="withdraw" onclick="changeReg(${i},true)" data-withdraw="${me.admin?'':esc(t.withdraw_until)}" aria-label="${esc(r.age)} ${esc(r.discipline)} entfernen">Entfernen</button>`;
}
function refreshCutoffs(){
    for(const el of document.querySelectorAll('[data-signup],[data-withdraw]')){
        if(closed(el.dataset.signup||el.dataset.withdraw)){
            const info=document.createElement('p');
            info.textContent=(el.dataset.signup?'Online-Anmeldung geschlossen. ':'Abmeldung nur über den Trainer. ')+contactCoach;
            el.replaceWith(info);
        }
    }
}
setInterval(refreshCutoffs,15000);
document.addEventListener('visibilitychange',refreshCutoffs);
function registrationForm(t){
    if(closed(t.signup_until))return '<p>Online-Anmeldung geschlossen. '+contactCoach+'</p>';
    const available=ages.filter(a=>disciplines(t,a).length);
    if(!available.length)return '<p>Keine Konkurrenzen für einen Teilnahmewunsch verfügbar.</p>';
    return `<form class="wish" data-signup="${esc(t.signup_until)}" onsubmit="event.preventDefault();register(this,${t.id})">
        <select required aria-label="Altersklasse" name="age" onchange="updateDisciplines(this.form,${t.id})"><option value="">Altersklasse wählen</option>${opts(available)}</select>
        <select required aria-label="Disziplin" name="discipline" disabled onchange="updatePartner(this.form)"><option value="">Disziplin wählen</option></select>
        <input hidden disabled name="partner" aria-label="Partner" placeholder="Vorname des Partners (Verein bei fremden Spielern)" maxlength="150" pattern=".*\\S.*" title="Bitte gib den Vornamen des Partners an."><button disabled>Teilnahmewunsch</button></form>`;
}
function matches(t){
    return (me.admin||!t.hidden) && (!selectedLevels.size||selectedLevels.has(level(t))) &&
        (!mine||rs.some(r=>r.status!=='Entfernt'&&r.user_id===me.id&&r.tournament_id===t.id)) &&
        `${t.name} ${t.place}`.toLowerCase().includes(filter.toLowerCase()) &&
        (t.minutes===null?me.admin:t.minutes<limit) &&
        ((!ageFilter&&!discFilter)||t.competitions.some(c=>(!ageFilter||c.age===ageFilter)&&(!discFilter||c.discipline===discFilter)));
}
function registrationList(regs,tid){
    const pending=regs.filter(r=>r.status==='Möchte spielen').length;
    const action=me.admin?`<button onclick="markRegistered(this,${tid})" ${pending?'':'disabled'}>Alle offenen Meldungen als gemeldet markieren (${pending})</button><span role="status"></span>`:'';
    const active=regs.filter(r=>r.status!=='Entfernt');
    const own=active.filter(r=>r.user_id===me.id);
    const others=active.filter(r=>r.user_id!==me.id);
    const removed=me.admin?regs.filter(r=>r.status==='Entfernt'):[];
    function row(r){
        const i=rs.indexOf(r);
        const status=me.admin
            ?`<select aria-label="Meldestatus" onchange="changeReg(${i},false,this.value)">${opts(statuses,r.status)}</select>`
            :`<strong>${esc(r.status)}</strong>`;
        const remove=r.status!=='Entfernt' && (me.admin||r.user_id===me.id)
            ?withdrawal(r,i,ts.find(t=>t.id===tid)):'';
        const name=r.user_id===me.id&&!removed.includes(r)?'':esc(r.first)+' '+esc(r.last)+' · ';
        const partner=r.discipline!=='Einzel'&&r.partner?' mit '+esc(r.partner):'';
        return `<div class="signup-row"><span>${name}${esc(r.age)} · ${esc(r.discipline)}${partner}</span>${status}${remove}</div>`;
    }
    return `<div class="signups"><h4>Meine Anmeldungen (${own.length})</h4>
        ${own.map(row).join('')||'<small>Noch keine eigene Anmeldung.</small>'}</div>
        <details class="other-signups" open><summary>Meldungen anderer Spieler (${others.length})</summary>
        ${others.map(row).join('')||'<small>Keine weiteren Meldungen.</small>'}</details>
        ${removed.length?`<details><summary>Entfernte Meldungen (${removed.length})</summary>${removed.map(row).join('')}</details>`:''}
        ${action}`;
}
function markRegistered(button,tid){
    act(async()=>{
        button.disabled=true;
        try{
            const result=await api(`admin/tournaments/${tid}/mark-registered`,{});
            const regs=rs.filter(r=>r.tournament_id===tid);
            for(const r of regs){
                if(result.updated.some(u=>u.user_id===r.user_id&&u.age===r.age&&u.discipline===r.discipline)){
                    r.status='Gemeldet';
                }
            }
            const overview=document.getElementById('pendingRequests');
            if(overview){
                rs=await api('registrations');
                overview.innerHTML=openRequests();
                return;
            }
            const count=document.getElementById('pendingCount');
            if(count)count.textContent=pendingCount();
            const list=document.getElementById('meldungen-'+tid);
            if(!list)return;
            list.innerHTML=registrationList(regs,tid);
            list.querySelector('[role=status]').textContent=`Als gemeldet markiert: ${result.count}`;
        }finally{button.disabled=false}
    });
}

function scheduleCell(c){
    const labels={'Nur Spieltag':'Uhrzeit offen','Platzhalter':'Ausschreibung folgt','Unklar':'Unklar','Prüfen':'Bitte prüfen'};
    const kind=c.timing;
    const uncertain=['Prüfen','Unklar'].includes(kind);
    const time=c.start||c.time_hint;
    const info=kind==='Startzeit'?'':(labels[kind]||kind);
    const note=kind==='Platzhalter'?'':c.schedule_note;
    return `<div class="schedule">
        ${c.day?esc(c.day):''}
        ${time?`<strong>${esc(time)}${/^\d{2}:\d{2}$/.test(time)?' Uhr':''}</strong>`:''}
        ${info?`<small class="tag ${uncertain?'urgent':time?'soon':''}">${esc(info)}</small>`:''}
        ${!kind&&!time?'Uhrzeit offen':''}
        ${note?`<small>${esc(note)}</small>`:''}
    </div>`;
}

function personalView(){
    const groups=new Map();
    rs.forEach((r,i)=>{
        if(r.user_id!==me.id||r.status==='Entfernt')return;
        if(!groups.has(r.tournament_id))groups.set(r.tournament_id,[]);
        groups.get(r.tournament_id).push({r,i});
    });
    const events=ts.filter(t=>groups.has(t.id));
    const cards=events.map(t=>{
        const entries=groups.get(t.id).map(({r,i})=>{
            const partner=r.discipline==='Einzel'?'':r.partner?.trim()?' mit '+esc(r.partner):' · Partner offen';
            return `<li><div><strong>${esc(r.age)} · ${esc(r.discipline)}</strong>${partner}</div>
                <span class="tag ${r.status==='Gemeldet'?'early':'soon'}">${esc(r.status)}</span>
                ${withdrawal(r,i,t)}</li>`;
        }).join('');
        const links=[link(t.tournament_link||t.source,'DBV (turnier.de)'),link(t.pdf,'Ausschreibung')].filter(Boolean);
        return `<article class="personal"><h3>${levelBadge(t)}${esc(t.name)}</h3>
            <div class="journey"><strong>${esc(t.dates)}</strong>
            <span>${esc(t.place||'Ort offen')}${t.state?' ('+esc(t.state)+')':''}</span>
            <span>${trip(t)}</span></div>
            <div class="references">${links.join(' · ')} ${deadlineLabel(t.deadline)}</div>
            <ul>${entries}</ul></article>`;
    }).join('');
    return `<h2>Meine Turniere (${events.length})</h2>${cards||'<section>Du hast aktuell keine aktiven Meldungen. Unter „Alle Turniere“ kannst du einen Teilnahmewunsch eintragen.</section>'}`;
}

function levelBadge(t){
    return level(t)?`<span class="tag level-${level(t)}">${esc(t.category)}</span> `:'';
}
function berlinToday(now){
    return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin'}).format(now);
}
function plusDays(date,days){
    return new Date(Date.parse(date)+days*86400000).toISOString().slice(0,10);
}
function openEvents(today,publicOnly=false){
    return ts.filter(t=>!t.hidden && t.start_date>=today && t.deadline>=today &&
        ((!publicOnly && me.admin)||(t.minutes!=null && t.minutes<120)));
}
function upcomingDeadlines(now=new Date()){
    const today=berlinToday(now), last=plusDays(today,3);
    const events=openEvents(today).filter(t=>t.deadline<=last)
        .sort((a,b)=>a.deadline.localeCompare(b.deadline));
    const items=events.map(t=>`<li><button class="event-jump" onclick="jumpToEvent(${t.id})">
        <time datetime="${t.start_date}">${esc(t.start_date.split('-').reverse().join('.'))}</time>
        <span>${levelBadge(t)}${esc(t.name)} · ${esc(t.place||'Ort offen')}</span>
        ${deadlineLabel(t.deadline,now)}</button>${singleButton(t)}</li>`).join('');
    return `<section class="upcoming"><div class="deadline-head"><h3>Meldeschluss in den nächsten 3 Tagen</h3>
        ${me.admin?templateButton(now):''}</div>
        ${me.admin?'<div id="whatsapp" role="status"></div>':''}
        ${items?`<ul>${items}</ul>`:'<small>Heute und in den nächsten drei Tagen endet keine bekannte Meldefrist.</small>'}
        </section>`;
}
function templateEvents(now=new Date()){
    const today=berlinToday(now),last=plusDays(today,30);
    const open=openEvents(today,true).filter(t=>!closed(t.signup_until,now)).sort((a,b)=>a.start_date.localeCompare(b.start_date));
    const events=open.filter(t=>t.start_date<=last);
    if(events.length||!open.length)return {events,next:false};
    return {events:open.filter(t=>t.start_date===open[0].start_date),next:true};
}
function templateButton(now){
    const {events,next}=templateEvents(now);
    if(!events.length)return '<small>Keine offenen Turniere für die WhatsApp-Vorlage.</small>';
    const date=events[0].start_date.split('-').reverse().join('.');
    const label=next?'Nächster Termin am '+date:'30 Tage';
    return `<div class="copy-action">${next?'<small>Keine offenen Turniere für Mitglieder in den nächsten 30 Tagen.</small>':''}
        <button type="button" onclick="copyTemplate()">WhatsApp-Vorlage kopieren · ${label}</button></div>`;
}
function whatsappText(now=new Date()){
    const {events,next}=templateEvents(now);
    if(!events.length)return '';
    const title=next?'🏸 *Nächster Turniertermin*':'🏸 *Offene Turniere der nächsten 30 Tage*';
    const lines=events.map(t=>`• ${t.dates} · ${t.name} · ${t.place||'Ort offen'}\n  Meldeschluss: ${t.deadline.split('-').reverse().join('.')}`);
    return [title,...lines,
        'Wer möchte mitspielen? Tragt euren Wunsch bitte rechtzeitig im Turnierportal ein: '+location.origin+'/'].join('\n\n');
}
function singleTemplate(t){
    return `⚠️ Meldefrist für folgendes Turnier endet bald:

• ${t.dates} · ${t.name} · ${t.place||'Ort offen'}
  Meldeschluss: *${t.deadline.split('-').reverse().join('.')}*

Wer möchte mitspielen? Tragt euren Wunsch bitte noch im Turnierportal ein.`;
}
function singleButton(t){
    if(!me.admin||!t.deadline||closed(t.signup_until))return '';
    return `<span><button type="button" class="secondary" onclick="copyTemplate(this,${t.id})">WhatsApp-Vorlage kopieren</button><span role="status"></span></span>`;
}
async function copyTemplate(button,id){
    if(!me.admin)return;
    const panel=button?button.nextElementSibling:document.getElementById('whatsapp');
    const t=button&&ts.find(event=>event.id===id);
    if(button&&(!t||closed(t.signup_until))){
        panel.textContent='Online-Anmeldung geschlossen.';
        return;
    }
    const text=button?singleTemplate(t):whatsappText();
    if(!text){
        panel.textContent='Keine offenen Turniere für Mitglieder in den nächsten 30 Tagen. Zwischenablage unverändert.';
        return;
    }
    try{
        await navigator.clipboard.writeText(text);
        panel.textContent='WhatsApp-Vorlage in die Zwischenablage kopiert.';
    }catch{
        panel.innerHTML='<label>Automatisches Kopieren blockiert. Bitte den markierten Text manuell kopieren.<textarea class="draft" readonly></textarea></label>';
        const draft=panel.querySelector('textarea');
        draft.value=text;
        draft.focus();
        draft.select();
    }
}
function jumpToEvent(id,registrations=false){
    mine=false;
    render(id);
    const target=document.getElementById((registrations?'meldungen-':'event-')+id);
    target?.scrollIntoView({block:'start'});
    target?.focus({preventScroll:true});
}
function openRequests(){
    const groups=new Map();
    for(const r of rs){
        if(r.status!=='Möchte spielen')continue;
        if(!groups.has(r.tournament_id))groups.set(r.tournament_id,[]);
        groups.get(r.tournament_id).push(r);
    }
    const events=ts.filter(t=>groups.has(t.id))
        .sort((a,b)=>(a.deadline||'9999').localeCompare(b.deadline||'9999'));
    const cards=events.map(t=>{
        const wishes=groups.get(t.id);
        const entries=wishes.map(r=>`<li><strong>${esc(r.first)} ${esc(r.last)}</strong>
            <span>${esc(r.age)} · ${esc(r.discipline)}${r.partner?' mit '+esc(r.partner):''}</span></li>`).join('');
        return `<div class="pending-group"><button class="event-jump" onclick="jumpToEvent(${t.id},true)">
            <span>${levelBadge(t)}${esc(t.name)} · ${esc(t.place)} · ${esc(t.dates)}</span>
            ${deadlineLabel(t.deadline)}</button>
            ${link(t.tournament_link||t.source,"DBV (turnier.de)")} ${singleButton(t)}<ul>${entries}</ul>
            <button onclick="markRegistered(this,${t.id})">Als gemeldet markieren (${wishes.length})</button></div>`;
    }).join('');
    return `<h3>Offene Anmeldewünsche (${pendingCount()})</h3>${cards||'<small>Keine offenen Anmeldewünsche.</small>'}`;
}
function pendingCount(){
    return rs.filter(r=>r.status==='Möchte spielen').length;
}

function updateMailButtons(form){
    const input=form.elements.recipient;
    const changed=input.value!==input.defaultValue;
    form.querySelector('button').disabled=!changed;
    form.parentElement.querySelectorAll(':scope > button').forEach(b=>b.disabled=changed||!input.value);
}
async function saveRecipient(form){
    const input=form.elements.recipient;
    const notice=form.parentElement.querySelector('[role=status]');
    input.readOnly=true;
    form.querySelector('button').disabled=true;
    try{
        const result=await api('admin/mail-recipient',{recipient:input.value});
        input.defaultValue=input.value=result.mail_to;
        notice.textContent='Empfänger gespeichert.';
    }catch(error){notice.textContent=error.message}
    finally{input.readOnly=false;updateMailButtons(form)}
}
async function sendAdminMail(button,mode){
    const panel=button.closest('section');
    const input=panel.querySelector('input[name=recipient]');
    const buttons=panel.querySelectorAll('button');
    const notice=panel.querySelector('[role=status]');
    if(mode==='reminder'&&!confirm('Offene Meldungen mit Meldeschluss morgen jetzt an '+input.defaultValue+' senden?'))return;
    input.readOnly=true;
    buttons.forEach(b=>b.disabled=true);
    notice.textContent='Versand wird geprüft …';
    try{
        const result=await api('admin/mail/'+mode,{recipient:input.defaultValue});
        notice.textContent=result.message;
    }catch(error){
        notice.textContent=error.message;
    }finally{
        input.readOnly=false;
        updateMailButtons(input.form);
    }
}
