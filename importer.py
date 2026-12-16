from announcements import discover, enrich
from routing import calculate, destination
from collections import Counter
import csv, hashlib, io, json
from datetime import datetime, timezone


AGES = ('U9','U11','U13','U15','U17','U19','U22','O19','O35')

def allowed_event(kind, organizer):
    return kind.strip().casefold() != 'meisterschaft' or organizer.strip().upper() == 'HES'


def parse(data):
    try:
        content = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        content = data.decode('cp1252')
    reader = csv.DictReader(io.StringIO(content, newline=''), delimiter=';', strict=True)
    required = {'Turnierart','Veranstalter','Start-Datum','End-Datum','Name','Ort','Turnier-Link','Ausschreibung-Link'}
    required.update('AK_' + age for age in AGES)
    missing = required.difference(reader.fieldnames or [])
    if missing:
        raise ValueError('Fehlende CSV-Spalten: ' + ', '.join(sorted(missing)))
    rows = {}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f'Zeile {reader.line_num}: falsche Spaltenzahl')
        row = {k:v.strip() for k,v in row.items()}
        name, place = row['Name'], row['Ort']
        try:
            start, end = [datetime.strptime(row[k], '%d.%m.%Y').date() for k in ('Start-Datum','End-Datum')]
            deadline = datetime.strptime(row['Meldeschluss'], '%d.%m.%Y').date() if row.get('Meldeschluss') else None
            if not name or end < start:
                raise ValueError
        except ValueError:
            raise ValueError(f'Zeile {reader.line_num}: Name oder Datum ungültig')
        dates = start.strftime('%d.%m.%Y')
        if end != start:
            dates += end.strftime(' – %d.%m.%Y')
        comps = []
        for age in AGES:
            for disc in row['AK_'+age].split('/'):
                disc = disc.strip()
                if not disc:
                    continue
                if disc not in ('Einzel','Doppel','Mixed'):
                    raise ValueError(f'Zeile {reader.line_num}: unbekannte Disziplin {disc}')
                comps.append(dict(age=age, discipline=disc))
        key = json.dumps([str(start),name.casefold(),place.casefold()])
        source = 'csv:' + hashlib.sha256(key.encode()).hexdigest()
        if source in rows:
            raise ValueError(f'Zeile {reader.line_num}: doppeltes Turnier {name}')
        rows[source] = dict(source=source,name=name,place=place,postcode=row.get('Postleitzahl',''),dates=dates,start=start,
                            category=row.get('Kategorie','').split('-')[0].upper(),deadline=deadline,
                            link=row['Turnier-Link'] or None,pdf=row['Ausschreibung-Link'] or None,
                            event_type=row['Turnierart'],organizer=row['Veranstalter'].upper(),has_pdf=row.get('Ausschreibung-PDF','').casefold()=='ja',competitions=comps)
    if not rows:
        raise ValueError('Keine Turniere in der CSV')
    return list(rows.values())


def run_import(q, rows, digest):
    ignored = [t for t in rows if not allowed_event(t['event_type'], t['organizer'])]
    for t in ignored:
        # Keep existing IDs and registrations if the organizer changes later.
        q("UPDATE tournaments SET event_type=:kind, organizer=:org WHERE source=:source",
          kind=t['event_type'], org=t['organizer'], source=t['source'])
    rows = [t for t in rows if allowed_event(t['event_type'], t['organizer'])]
    warnings, states, cache = [], {}, {}
    if ignored:
        warnings.append(f'{len(ignored)} Meisterschaften ohne Veranstalter HES ignoriert')
    routes = calculate(rows, warnings, states)
    discover(rows, warnings)
    missing = sum(not destination(t) for t in rows)
    if missing:
        warnings.append(f'{missing} Turniere ohne bekannten Ort')
    existing = {r['source']:r for r in q("SELECT * FROM tournaments WHERE source LIKE 'csv:%'")}
    # A previously open venue can be resolved without changing the tournament ID.
    incoming = Counter((t['name'], t['start']) for t in rows)
    known = Counter((t['name'], t['start_date']) for t in existing.values())
    unknown = {(t['name'], t['start_date']): t for t in existing.values() if not destination(t)}
    for t in rows:
        key = (t['name'], t['start'])
        if (destination(t) and t['source'] not in existing and key in unknown
                and incoming[key] == known[key] == 1):
            prior = unknown[key]
            q("UPDATE tournaments SET source=:new WHERE source=:old",
              new=t['source'], old=prior['source'])
        old = existing.get(t['source'], {})
        address = destination(t)
        minutes, km = routes.get(address, (old.get('minutes'), old.get('distance_km')))
        state = states.get(address) or old.get('state')
        fp = enrich(t,old,cache,warnings)
        comps = t['competitions']
        q("""INSERT INTO tournaments(source,name,place,dates,minutes,pdf,competitions,fingerprint,tournament_link,start_date,category,deadline,distance_km,state,event_type,organizer)
             VALUES (:source,:name,:place,:dates,:minutes,:pdf,CAST(:comps AS jsonb),:fp,:link,:start,:category,:deadline,:km,:state,:event_type,:organizer)
             ON CONFLICT(source) DO UPDATE SET name=excluded.name,place=excluded.place,dates=excluded.dates,
             minutes=excluded.minutes,pdf=excluded.pdf,competitions=excluded.competitions,
             fingerprint=excluded.fingerprint,tournament_link=excluded.tournament_link,start_date=excluded.start_date,
             category=excluded.category,deadline=excluded.deadline,distance_km=excluded.distance_km,state=excluded.state,event_type=excluded.event_type,organizer=excluded.organizer""",
          **t,state=state,km=km,minutes=minutes,comps=json.dumps(comps),fp=fp)
    q("""INSERT INTO settings VALUES ('import_status',:message),('last_import',:stamp),('last_start',:latest),('csv_digest',:digest)
         ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
      digest=digest,message=f'{len(rows)} Turniere importiert. {sum(bool(v) for v in cache.values())} PDFs geprüft. '+' · '.join(warnings)[:4000],
      stamp=datetime.now(timezone.utc).isoformat(),latest=max(t['start'] for t in rows).strftime('%d.%m.%Y') if rows else '')
