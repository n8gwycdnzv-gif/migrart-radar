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
AGENT = 'MigrArtRadar/0.2'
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

MONTHS = ["january janvier januar stycznia styczeń enero", "february février februar lutego luty febrero", "march mars märz marca marzec marzo", "april avril kwietnia kwiecień abril", "may mai maja maj mayo", "june juin juni czerwca czerwiec junio", "july juillet juli lipca lipiec julio", "august août sierpnia sierpień agosto", "september septembre września wrzesień septiembre", "october octobre oktober października październik octubre", "november novembre listopada listopad noviembre", "december décembre dezember grudnia grudzień diciembre"]
MONTH_MAP = {m: i for i, group in enumerate(MONTHS, 1) for m in group.split()}
M = '|'.join(MONTH_MAP)
DATE_PATTERNS = [
    (re.compile(r'\b(20\d{2})-(\d{1,2})-(\d{1,2})\b'), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(r'\b(\d{1,2})[./](\d{1,2})[./](20\d{2})\b'), lambda m: (int(m[3]), int(m[2]), int(m[1]))),
    (re.compile(r'\b(\d{1,2})\.?\s+(%s)\s*,?\s*(20\d{2})\b' % M, re.I), lambda m: (int(m[3]), MONTH_MAP[m[2].lower()], int(m[1]))),
    (re.compile(r'\b(%s)\s+(\d{1,2}),?\s+(20\d{2})\b' % M, re.I), lambda m: (int(m[3]), MONTH_MAP[m[1].lower()], int(m[2]))),
]
EVENT_WORD = re.compile(r'exhibition|concert|performance|festival|screening|vernissage|wystaw|koncert|spektakl|wernisa|festiwal|pokaz|ausstellung|exposition|exposici|premier', re.I)

def text_candidates(soup, url, artist):
    title = soup.title.get_text(' ', strip=True) if soup.title else url
    for node in soup.select('script,style,nav,footer,header'):
        node.decompose()
    root = soup.select_one('main, article, [role="main"]') or soup.body or soup
    content = ' '.join(root.stripped_strings)
    seen = set()
    for pattern, convert in DATE_PATTERNS:
        for match in pattern.finditer(content):
            try: day = date(*convert(match))
            except ValueError: continue
            if not 0 <= (day-date.today()).days <= 730: continue
            excerpt = content[max(0,match.start()-220):match.end()+220]
            if not EVENT_WORD.search(excerpt+' '+title) or EXCLUDE.search(excerpt+' '+title): continue
            key = (str(day), excerpt)
            if key in seen: continue
            seen.add(key)
            yield {'artist_source':artist,'page_title':title,'date_mentioned':str(day),'date_literal':match[0],'source_url':url,'evidence':excerpt,'artist_name_in_text':artist.casefold() in content.casefold(),'status':'to_verify','warning':'Date may be publication or another date; artist participation and event dates unverified.'}
            if len(seen)>=12: return

def main():
    events=[]; candidates=[]; text_hits=[]; diagnostics=[]; seen=set()
    for artist,home in SITES:
        host=urlsplit(home).hostname; bare=host.removeprefix('www.'); hosts={bare,'www.'+bare}
        queue=[(home,0)]; visited=set(); count=0
        print('SITE:',artist,flush=True)
        while queue and count<10:
            link,depth=queue.pop(0)
            if link in visited: continue
            visited.add(link); count+=1
            try:
                soup,actual=fetch(link,hosts)
                diagnostics.append({'artist':artist,'url':link,'result':'read' if soup is not None else 'unavailable_or_disallowed'})
                if soup is None: continue
                if depth<2:
                    links=[]
                    for a in soup.select('a[href]'):
                        target=urljoin(actual,a['href']).split('#')[0]
                        path=urlsplit(target)
                        if path.scheme!='https' or path.hostname not in hosts or target in visited or target==actual: continue
                        label=a.get_text(' ',strip=True)+' '+path.path
                        if KEYWORDS.search(label) and not EXCLUDE.search(label) and target not in links:
                            links.append(target)
                    for target in links[:6]:
                        if not any(t==target for t,d in queue):
                            queue.append((target,depth+1)); candidates.append({'artist_source':artist,'url':target})
                for event in scan(soup,actual,artist):
                    key=(artist,event['title'],event['start_date'],actual)
                    if key not in seen: seen.add(key); events.append(event)
                text_hits.extend(text_candidates(soup,actual,artist))
            except (requests.RequestException,ValueError) as e:
                diagnostics.append({'artist':artist,'url':link,'result':type(e).__name__})
        print('Pages attempted:',count,flush=True)
    report={'events':events,'text_candidates':text_hits,'review_links':candidates,'diagnostics':diagnostics}
    print('SUMMARY:',{k:len(v) for k,v in report.items()},flush=True)
    with open('monitor_report.json','w',encoding='utf-8') as f: json.dump(report,f,ensure_ascii=False,indent=2)

if __name__=='__main__': main()
