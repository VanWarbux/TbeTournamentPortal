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
        <button type="button" class="secondary" onclick="selectedLevels.clear();render()">Alle Kategorien</button></fieldset>`;
}
function deadlineLabel(date,now=new Date()){
    if(!date)return '<span class="tag">Meldeschluss unbekannt</span>';
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin'}).format(now);
    const days=(Date.parse(date)-Date.parse(today))/86400000;
    const hint=days<0?'abgelaufen':days===0?'heute':days===1?'morgen':`noch ${days} Tage`;
    const color=days<3?'urgent':days<=7?'soon':'early';
    return `<span class="tag ${color}">Meldeschluss ${esc(date.split('-').reverse().join('.'))} · ${hint}</span>`;
}
function trip(t){
    if(t.minutes==null)return 'Fahrzeit unbekannt';
    return `${t.minutes} Min.${t.distance_km==null?'':' · '+t.distance_km.toLocaleString('de-DE')+' km'}`;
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
    if(!paired)partner.value='';
    form.querySelector('button').disabled=!discipline.value;
}
function registrationForm(t){
    const available=ages.filter(a=>disciplines(t,a).length);
    if(!available.length)return '<p>Keine Konkurrenzen für einen Teilnahmewunsch verfügbar.</p>';
    return `<form class="wish" onsubmit="event.preventDefault();register(this,${t.id})">
        <select required aria-label="Altersklasse" name="age" onchange="updateDisciplines(this.form,${t.id})"><option value="">Altersklasse wählen</option>${opts(available)}</select>
        <select required aria-label="Disziplin" name="discipline" disabled onchange="updatePartner(this.form)"><option value="">Disziplin wählen</option></select>
        <input hidden disabled name="partner" placeholder="Partner (optional)"><button disabled>Teilnahmewunsch</button></form>`;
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
    const active=regs.filter(r=>r.status!=='Entfernt').length;
    return `<details open><summary>${active} aktive Meldungen</summary>${action}${regs.map(r=>{
        const i=rs.indexOf(r);
        const status=me.admin
            ?`<select aria-label="Meldestatus" onchange="changeReg(${i},false,this.value)">${opts(statuses,r.status)}</select>`
            :`<strong>${esc(r.status)}</strong>`;
        const remove=r.status!=='Entfernt' && (me.admin||r.user_id===me.id)
            ?`<button onclick="changeReg(${i},true)">Entfernen</button>`:'';
        return `<p>${esc(r.first)} ${esc(r.last)} · ${esc(r.age)} ${esc(r.discipline)} ${esc(r.partner)} · ${status} ${remove}</p>`;
    }).join('')}</details>`;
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

function scheduleCell(t,c){
    const labels={'Nur Spieltag':'Uhrzeit offen','Platzhalter':'Ausschreibung folgt','Unklar':'Unklar','Prüfen':'Bitte prüfen'};
    const kind=c.timing;
    const uncertain=['Prüfen','Unklar'].includes(kind);
    const time=c.start||c.time_hint;
    const info=kind==='Startzeit'?'':(labels[kind]||kind);
    const note=kind==='Platzhalter'?'':c.schedule_note;
    const source=t.pdf&&Number.isInteger(c.page)?link(t.pdf.split('#')[0]+'#page='+c.page,'PDF S. '+c.page):'';
    return `<div class="schedule">
        ${c.day?esc(c.day):''}
        ${time?`<strong>${esc(time)}${/^\d{2}:\d{2}$/.test(time)?' Uhr':''}</strong>`:''}
        ${info?`<small class="tag ${uncertain?'urgent':time?'soon':''}">${esc(info)}</small>`:''}
        ${!kind&&!time?'Uhrzeit offen':''}
        ${note?`<small>${esc(note)}</small>`:''}
        ${source}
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
                <button class="withdraw" onclick="changeReg(${i},true)" aria-label="${esc(r.age)} ${esc(r.discipline)} entfernen">Entfernen</button></li>`;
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
function upcomingRankings(now=new Date()){
    const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Berlin'}).format(now);
    const last=new Date(Date.parse(today)+21*86400000).toISOString().slice(0,10);
    const events=ts.filter(t=>!t.hidden && (me.admin||(t.minutes!=null&&t.minutes<120))
        && t.event_type==='Rangliste' && t.start_date>=today && t.start_date<=last && t.deadline>=today);
    const items=events.map(t=>`<li><button class="event-jump" onclick="jumpToEvent(${t.id})">
        <time datetime="${t.start_date}">${esc(t.start_date.split('-').reverse().join('.'))}</time>
        <span>${levelBadge(t)}${esc(t.name)} · ${esc(t.place||'Ort offen')}</span>
        ${deadlineLabel(t.deadline,now)}</button></li>`).join('');
    return `<section class="upcoming"><h3>Ranglisten der nächsten 3 Wochen</h3>
        ${items?`<ul>${items}</ul>`:'<small>Keine Ranglisten mit bekanntem, noch offenem Meldeschluss.</small>'}</section>`;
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
            ${deadlineLabel(t.deadline)}</button><ul>${entries}</ul>
            <button onclick="markRegistered(this,${t.id})">Als gemeldet markieren (${wishes.length})</button></div>`;
    }).join('');
    return `<h3>Offene Anmeldewünsche (${pendingCount()})</h3>${cards||'<small>Keine offenen Anmeldewünsche.</small>'}`;
}
function pendingCount(){
    return rs.filter(r=>r.status==='Möchte spielen').length;
}
