"""Reviewed schedule snapshot from the 2027 tournament announcements."""
import csv
import json
from pathlib import Path
from functools import lru_cache


@lru_cache(maxsize=1)
def schedules():
    index = {}
    with Path(__file__).with_name('Startzeiten.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f, delimiter=';'):
            key = (row['Turnierbeginn'], row['Ort'], row['Turnier'])
            pdf, entries = index.setdefault(key, (row['Quelle'], {}))
            if pdf != row['Quelle']:
                raise ValueError(f'Abweichende PDF-Quelle für {key}')
            pair = (row['AK'], row['Disziplin'])
            entries.setdefault(pair, []).append(row)
    return index


def apply_schedule(event):
    key = (event['dates'][:10], event['place'], event['name'])
    source, entries = schedules().get(key, (None, {}))
    if not source or event.get('pdf') not in (None, '', source):
        return False
    result = []
    for c in event['competitions']:
        rows = entries.get((c.get('age'), c.get('discipline')), [])
        if not rows or any(c.get(k) for k in ('day', 'start', 'gender', 'timing')):
            result.append(c)
            continue
        for row in rows:
            item = dict(c, timing=row['Angabe'], schedule_note=row['Hinweis'],
                        page=int(row['PDF-Seite']))
            if row['Gruppe']:
                item['gender'] = row['Gruppe']
            if row['Spieltag']:
                item['day'] = row['Spieltag']
            if row['Uhrzeit']:
                if row['Angabe'] == 'Startzeit':
                    item['start'] = row['Uhrzeit']
                else:
                    item['time_hint'] = row['Uhrzeit']
            result.append(item)
    event.update(pdf=source, competitions=result)
    return True


def backfill_schedules(query):
    if query("SELECT 1 FROM settings WHERE key='pdf_schedule_20261216'"):
        return
    for event in query("SELECT id,name,place,dates,pdf,competitions FROM tournaments WHERE source LIKE 'csv:%'"):
        original = json.dumps(event['competitions'])
        pdf = event['pdf']
        if apply_schedule(event):
            query("""UPDATE tournaments SET pdf=:pdf, competitions=CAST(:data AS jsonb)
                     WHERE id=:id AND competitions=CAST(:original AS jsonb)
                     AND pdf IS NOT DISTINCT FROM :old_pdf""",
                  id=event['id'], pdf=event['pdf'], data=json.dumps(event['competitions']),
                  original=original, old_pdf=pdf)
    query("INSERT INTO settings VALUES ('pdf_schedule_20261216','1') ON CONFLICT DO NOTHING")
