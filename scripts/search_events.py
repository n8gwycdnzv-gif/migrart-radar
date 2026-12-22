import os, re, time, unicodedata, html, xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import requests

BASE = os.environ['SUPABASE_URL'].rstrip('/')
KEY = os.environ['SUPABASE_SECRET_KEY']
HEADERS = {'apikey': KEY, 'Content-Type': 'application/json'}
if KEY.startswith('eyJ'):
    HEADERS['Authorization'] = 'Bearer ' + KEY

def norm(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', s.casefold()) if not unicodedata.combining(c))

terms = re.compile(r'exhibition|concert|performance|festival|theatre|theater|gallery|opening|premiere|screening|wystaw|wernisaz|koncert|spektakl|festiwal|premier|pokaz|ausstellung|exposition|exposicion|mostra|konzert')
exclude = re.compile(r'open call|call for artists|nabor|casting|applications open')

def main():
    r = requests.get(BASE+'/rest/v1/artist_profiles', headers=HEADERS, params={'select':'id,name,alternative_names','is_active':'eq.true','limit':1000}, timeout=25, allow_redirects=False)
    if r.status_code != 200: raise RuntimeError(f'Artist read HTTP {r.status_code}')
    artists = r.json(); found = added = failures = successful = items = rejected = 0
    for a in artists:
        names = [a['name']] + (a.get('alternative_names') or [])[:2]
        for name in names:
            name = name.replace('"','').strip()
            if not name: continue
            try:
                r = requests.get('https://news.google.com/rss/search', params={'q':f'"{name}" when:90d','hl':'pl','gl':'PL','ceid':'PL:pl'}, timeout=15)
                r.raise_for_status()
                root = ET.fromstring(r.content)
                successful += 1
            except (requests.RequestException, ET.ParseError):
                failures += 1; time.sleep(2); continue
            for item in root.findall('./channel/item')[:30]:
                title = item.findtext('title','').strip(); url = item.findtext('link','').strip()
                if not title or not url.startswith('https://news.google.com/'): continue
                items += 1
                description = html.unescape(item.findtext('description', ''))
                combined = norm(title + ' ' + re.sub(r'<[^>]+>', ' ', description))
                # Exact-name RSS query supplies context, but does not prove identity.
                if exclude.search(combined):
                    rejected += 1
                    continue
                try:
                    date = parsedate_to_datetime(item.findtext('pubDate',''))
                    if date.tzinfo is None: date = date.replace(tzinfo=timezone.utc)
                    if date < datetime.now(timezone.utc)-timedelta(days=90): continue
                except (ValueError, TypeError): continue
                found += 1
                payload = {'p_artist':a['id'],'p_title':title[:500],'p_url':url,'p_notes':f'Google News RSS. Article date: {date.date()}. Broad name search; relevance, identity, event date and participation unverified.'}
                result = requests.post(BASE+'/rest/v1/rpc/radar_add_rss_candidate',headers=HEADERS,json=payload,timeout=25,allow_redirects=False)
                if result.status_code != 200: raise RuntimeError(f'Candidate write HTTP {result.status_code}')
                added += int(result.json() is True)
            time.sleep(1)
    print(f'Artists: {len(artists)} | RSS successful: {successful} | RSS errors: {failures} | RSS items: {items} | Open calls excluded: {rejected} | Candidates: {found} | New: {added}')
    if not successful: raise RuntimeError('No RSS requests succeeded')

if __name__ == '__main__': main()
