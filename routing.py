import math
import os
import re
import time

import requests

BASE = 'https://api.heigit.org'

def destination(t):
    place = t['place'].strip()
    if re.sub(r'[. ]', '', place.upper()) in ('', 'NN', 'OFFEN'):
        return None
    place = re.sub(r' \([A-ZÄÖÜ]+\)$', '', place).replace('(OT Fischbach)', 'Fischbach')
    address = (t.get('postcode', '') + ' ' + place).strip()
    return {
        '95469 Speicherdorf': '95469 Speichersdorf',
        '86179 Haunstetten': 'Augsburg Haunstetten',
        'Schwäb. Hall / Gnadental': 'Schwäbisch Hall',
        'Bitburg': '54634 Bitburg',
    }.get(address, address)

def request(session, method, path, **kwargs):
    for attempt in range(4):
        response = session.request(method, BASE + path, timeout=30, **kwargs)
        if response.status_code not in (429, 502, 503, 504) or attempt == 3:
            response.raise_for_status()
            return response.json()
        delay = response.headers.get('Retry-After', '')
        time.sleep(min(int(delay), 65) if delay.isdigit() else (61 if response.status_code == 429 else 2**attempt))

def calculate(rows, warnings, report=None):
    targets = list(dict.fromkeys(filter(None, map(destination, rows))))
    if not targets:
        return {}
    key = os.getenv('ORS_API_KEY', '').strip()
    if not key:
        warnings.append('ORS_API_KEY fehlt')
        return {}
    locations = {}
    results = {}
    with requests.Session() as session:
        session.headers['Authorization'] = key
        try:
            origin = '65343 Eltville am Rhein'
            for address in [origin] + targets:
                features = request(session, 'GET', '/pelias/v1/search', params={
                    'text': address, 'boundary.country':'DE', 'size':8, 'lang':'de'})['features']
                features = [f for f in features if not f['properties']['label'].startswith('Landkreis ')]
                if not features:
                    warnings.append('Ort nicht gefunden: ' + address)
                    continue
                city = re.sub(r'^\d{5} ', '', address).casefold()
                def rank(feature):
                    props = feature['properties']
                    label = props['label'].casefold()
                    return (props['name'].casefold() == city,
                            all(word in label for word in city.split()))
                point = max(features, key=rank)
                locations[address] = point['geometry']['coordinates']
                if report:
                    report(address, point['properties']['label'], locations[address])
            start = locations.pop(origin)
            for i in range(0, len(locations), 40):
                names = list(locations)[i:i+40]
                matrix = request(session, 'POST', '/openrouteservice/v2/matrix/driving-car', json={
                    'metrics':['duration','distance'], 'units':'m',
                    'locations':[start]+[locations[n] for n in names], 'sources':[0],
                    'destinations':list(range(1,len(names)+1))})
                for name, seconds, meters in zip(names, matrix['durations'][0], matrix['distances'][0], strict=True):
                    if seconds and meters and seconds > 0 and meters > 0:
                        results[name] = (math.ceil(seconds/60), round(meters/1000, 1))
                    else:
                        warnings.append('Keine Route: '+name)
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
            status = getattr(getattr(exc, 'response', None), 'status_code', '')
            warnings.append(f'HeiGIT: {type(exc).__name__} {status}')
    return results
