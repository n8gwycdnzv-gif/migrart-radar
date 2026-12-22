"""MigrArt Radar: read-only pilot for public artist websites."""
import json
import re
import time
from datetime import date
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

SITES = [
 ('Alena Pliutava','https://pliutava.art'),
 ('Alesia Martynovich','https://alesiamartynovich.com/'),
 ('Aliaksandr Biruk','https://www.aleksandrbiruk.com/'),
 ('Anjeline de Dios','https://anjeline.net/'),
 ('Diana Akhadzade','https://disyncvj.univer.se/'),
 ('Ilya Semashkevich','https://semashkevich.com'),
 ('Marie Serren','https://marieserren.com'),
 ('Marina Kuharczuk','https://www.marinak.pl'),
 ('Maryja Basalai','https://basalaimarya.com/'),
 ('Miguel Rossette Ferreira Ferreira','https://impactwarsaw.com/'),
 ('Neil Milton','https://neilmilton.scot'),
 ('Pavel Tavares','https://www.paveltavares.com'),
 ('Razan Rahama','https://razanrahama.com'),
 ('senamie paul amusa','https://www.senamie.com/'),
 ('Viktor Pinchuk','https://iatervictor.wixsite.com/vip-artstudio'),
 ('Anna Wardejn','https://annawardejn.com/'),
]
AGENT = 'MigrArtRadar/0.1'
KEYWORDS = re.compile(r'news|events?|upcoming|agenda|exhibition|concert|performance|festival|aktualno|wydarzeni|wystaw|spektakl|ausstellung|actualit|exposici', re.I)
EXCLUDE = re.compile(r'open.call|call for (artists|applications)|nab[oó]r|application deadline', re.I)
SESSION = requests.Session()
SESSION.headers['User-Agent'] = AGENT
ROBOTS = {}

def origin(url):
    p = urlsplit(url)
    return p.scheme + '://' + p.netloc

def allowed(url):
    base = origin(url)
    if base not in ROBOTS:
        try:
            r = SESSION.get(base+'/robots.txt', timeout=10, allow_redirects=False)
            if r.status_code == 404:
                ROBOTS[base] = True
            elif r.status_code == 200:
                rp = RobotFileParser(); rp.parse(r.text.splitlines()); ROBOTS[base] = rp
            else:
                ROBOTS[base] = False
        except requests.RequestException:
            ROBOTS[base] = False
    rule = ROBOTS[base]
    return rule if isinstance(rule,bool) else rule.can_fetch(AGENT,url)

def fetch(url, hosts):
    for _ in range(4):
        p = urlsplit(url)
        if p.scheme != 'https' or p.hostname not in hosts or p.username or p.password or p.port not in (None,443):
            return None, url
        if not allowed(url):
            return None, url
        time.sleep(1)
        with SESSION.get(url, timeout=12, allow_redirects=False, stream=True) as r:
            if r.is_redirect:
                url = urljoin(url,r.headers['Location']); continue
            if r.status_code != 200 or 'html' not in r.headers.get('Content-Type','').lower():
                return None,url
            data = bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data)>2_000_000: return None,url
            return BeautifulSoup(bytes(data),'html.parser'),url
    return None,url

def objects(x):
    if isinstance(x,dict):
        yield x
        for v in x.values(): yield from objects(v)
    elif isinstance(x,list):
        for v in x: yield from objects(v)

def scan(soup,url,artist):
    for script in soup.select('script[type="application/ld+json"]'):
        try: data=json.loads(script.get_text())
        except (ValueError,TypeError): continue
        for obj in objects(data):
            types=obj.get('@type',[])
            if isinstance(types,str): types=[types]
            if not isinstance(types,list) or not any(isinstance(t,str) and t.endswith('Event') for t in types): continue
            title=obj.get('name'); start=obj.get('startDate'); end=obj.get('endDate') or start
            if not isinstance(title,str) or not isinstance(start,str) or not isinstance(end,str): continue
            try:
                start_day=date.fromisoformat(start[:10]); end_day=date.fromisoformat(end[:10])
            except ValueError: continue
            if end_day < date.today() or end_day < start_day or EXCLUDE.search(title): continue
            if str(obj.get('eventStatus','')).endswith(('EventCancelled','EventPostponed')): continue
            yield {'artist_source':artist,'title':title,'start_date':str(start_day),'end_date':str(end_day),'source_url':url,'status':'to_verify'}

def main():
    events=[]; candidates=[]; seen=set()
    for artist,home in SITES:
        host=urlsplit(home).hostname; bare=host.removeprefix('www.'); hosts={bare,'www.'+bare}
        print('\nSITE:',artist,home,flush=True)
        try:
            soup,url=fetch(home,hosts)
            if soup is None:
                print('SKIPPED: unavailable or access not permitted'); continue
            pages=[(soup,url)]; links=[]
            for a in soup.select('a[href]'):
                target=urljoin(url,a['href']).split('#')[0]
                if urlsplit(target).hostname in hosts and target!=url and KEYWORDS.search(a.get_text(' ',strip=True)+' '+urlsplit(target).path) and target not in links:
                    links.append(target)
            for link in links[:4]:
                candidates.append({'artist_source':artist,'url':link})
                print('REVIEW LINK:',link)
                try:
                    sub,actual=fetch(link,hosts)
                    if sub is not None: pages.append((sub,actual))
                except (requests.RequestException,ValueError) as e: print('SKIPPED PAGE:',type(e).__name__)
            for page,actual in pages:
                for event in scan(page,actual,artist):
                    key=(artist,event['title'],event['start_date'],actual)
                    if key not in seen:
                        seen.add(key); events.append(event); print('EVENT CANDIDATE:',json.dumps(event,ensure_ascii=False))
        except (requests.RequestException,ValueError) as e: print('SKIPPED SITE:',type(e).__name__)
    print('\nSUMMARY:',len(events),'dated event candidates;',len(candidates),'review links')
    print('All candidates require manual verification of artist participation. No database writes.')
    with open('monitor_report.json','w',encoding='utf-8') as f: json.dump({'events':events,'review_links':candidates},f,ensure_ascii=False,indent=2)

if __name__=='__main__': main()
