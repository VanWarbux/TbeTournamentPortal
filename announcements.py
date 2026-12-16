"""Local-only announcement discovery and conservative schedule extraction."""
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse, urljoin

import requests
from bs4 import BeautifulSoup
from schedules import apply_schedule, schedules

DBV = 'https://turniere.badminton.de/'
REVIEWED = json.loads(Path(__file__).with_name('reviewed_pdfs.json').read_text(encoding='utf-8-sig'))
HOSTS = {'www.dbv-mitte.de', 'turniere.badminton.de', 'www.badminton.nrw', 'cloud.badminton.de'}


def download(url, params=None, redirects=3):
    if urlparse(url).netloc not in HOSTS or not url.startswith('https://'):
        raise ValueError('Unbekannte PDF-Quelle')
    with requests.get(url, params=params, timeout=(5, 15), stream=True, allow_redirects=False) as response:
        if response.is_redirect and redirects:
            target = urljoin(url, response.headers['Location'])
            if urlparse(target).netloc == urlparse(url).netloc:
                return download(target, redirects=redirects-1)
        if response.status_code != 200:
            raise ValueError('Kein direkter Download')
        data = bytearray()
        for block in response.iter_content(65536):
            data.extend(block)
            if len(data) > 12_000_000:
                raise ValueError('Datei zu groß')
        return bytes(data)


def calendar(year):
    params = {'year': year, 'form[search]': 1, 'jws': 0}
    form = BeautifulSoup(download(DBV, {'year': year}), 'html.parser')
    for key in ('federation[]','category[]','agegroup[]','discipline[]'):
        params[key] = [x['value'] for x in form.select('input[value]') if x.get('name') == key]
    page = BeautifulSoup(download(DBV, params), 'html.parser')
    for tr in page.select('tr[data-target]'):
        cells = tr.select('td')
        a = tr.select_one('a[href^="/uploads/"]')
        if a and len(cells) >= 3 and re.fullmatch(r'/uploads/\d+\.pdf', a['href']):
            yield (cells[0].get_text(strip=True)[:6], cells[1].get_text(' ',strip=True),
                   cells[2].get_text(' ',strip=True), DBV + a['href'][1:])


def discover(rows, warnings):
    missing = defaultdict(list)
    for t in rows:
        key = (t['dates'][:10], t['place'], t['name'])
        if not t['pdf'] and t.get('has_pdf'):
            t['pdf'] = schedules().get(key, (None,))[0]
            if t['place']:
                missing[t['start'].year].append(t)
    for year, events in missing.items():
        try:
            links = list(calendar(year))
        except (requests.RequestException, ValueError):
            warnings.append(f'DBV-Kalender {year} nicht erreichbar')
            continue
        for t in events:
            matches = {url for day,name,place,url in links if day == t['dates'][:6]
                       and ' '.join(t['name'].split()) == ' '.join(name.split())
                       and t['place'].split(' (')[0].casefold() in place.casefold()}
            if len(matches) == 1:
                t['pdf'] = matches.pop()
            if not t['pdf']:
                warnings.append('PDF-Link fehlt: ' + t['name'])


def extract(pages, event):
    """Only explicit age, discipline and time on a single schedule line."""
    found = defaultdict(set)
    days = ['Montag','Dienstag','Mittwoch','Donnerstag','Freitag','Samstag','Sonntag']
    start = event['start']
    end = datetime.strptime(event['dates'][-10:], '%d.%m.%Y').date()
    if not 0 <= (end-start).days < 7:
        return
    dates = [start+timedelta(days=n) for n in range((end-start).days+1)]
    for page, text in enumerate(pages, 1):
        for line in text.splitlines():
            line = ' '.join(line.split())
            match = re.fullmatch(
                r'(?:(?:Spielbeginn|Startzeit|Beginn|Start)\s*:?\s*)?'
                r'(?:(?P<day>Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag|Mo|Di|Mi|Do|Fr|Sa|So)\.?[ ,]*)?'
                r'(?:(?P<date>\d{1,2}\.\d{1,2}\.\d{4})[ ,]*)?'
                r'(?P<body>(?:[UO]\d{1,2}|Einzel|Doppel|Mixed|(?:[01]?\d|2[0-3])[:.][0-5]\d|Uhr|[- :,])+)', line, re.I)
            if not match:
                continue
            body = match['body']
            age = re.findall(r'[UO]\d{1,2}', body, re.I)
            disc = re.findall(r'Einzel|Doppel|Mixed', body, re.I)
            times = re.findall(r'\b([01]?\d|2[0-3])[:.]([0-5]\d)\b', body)
            if len(age)!=1 or len(disc)!=1 or len(times)!=1:
                continue
            if '.' in body and 'uhr' not in body.lower():
                continue
            selected = dates
            if match['day']:
                selected = [d for d in selected if days[d.weekday()].lower().startswith(match['day'].lower())]
            if match['date']:
                selected = [d for d in selected if d.strftime('%d.%m.%Y') == match['date']]
            if len(selected) == 1:
                h,m = times[0]
                found[age[0].upper(),disc[0].title()].add((selected[0], f'{int(h):02}:{m}', page))
    for c in event['competitions']:
        hits = found[c['age'], c['discipline']]
        if len(hits)==1:
            date,time,page = hits.pop()
            c.update(day=days[date.weekday()][:2]+date.strftime(' %d.%m.%Y'),
                     start=time,page=page,timing='Startzeit')


def read_pdf(url):
    import pymupdf
    if urlparse(url).hostname == 'cloud.badminton.de':
        url = url.rstrip('/') + '/download'
    data = download(url)
    if not data.startswith(b'%PDF'):
        raise ValueError('Kein PDF')
    digest = hashlib.sha256(data).hexdigest()
    if digest == REVIEWED.get(url.removesuffix('/download')):
        return digest, []
    with pymupdf.open(stream=data, filetype='pdf') as doc:
        if len(doc)>30:
            raise ValueError('Zu viele Seiten')
        return digest, [p.get_text(sort=True)[:40000] for p in doc]


def enrich(event, old, cache, warnings):
    url = event['pdf']
    if not url:
        return ''
    if url not in cache:
        try:
            cache[url] = read_pdf(url)
        except Exception:
            cache[url] = None
    if cache[url] is None:
        warnings.append('PDF nicht abrufbar: '+event['name'])
        if not old and url in REVIEWED and apply_schedule(event):
            return REVIEWED[url]
        if old.get('pdf') == url and old.get('dates') == event['dates']:
            previous = old['competitions']
            event['competitions'] = [item for c in event['competitions'] for item in
                ([x for x in previous if (x.get('age'),x.get('discipline'))==(c['age'],c['discipline'])] or [c])]
            return old.get('fingerprint','')
        return ''
    digest, pages = cache[url]
    if REVIEWED.get(url) == digest and apply_schedule(event):
        return digest
    extract(pages, event)
    if not any(c.get('start') for c in event['competitions']):
        warnings.append('Keine eindeutige Startzeit: '+event['name'])
    return digest
