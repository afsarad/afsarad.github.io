#!/usr/bin/env python3
"""Reject publication when a Turkish page lacks an up-to-date English pair."""
from pathlib import Path
from html.parser import HTMLParser
import hashlib,json,sys
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
EXCLUDED={'index-english.html','google6aae26d58307514f.html'}
def pages():
 return {str(p.relative_to(ROOT)) for p in ROOT.rglob('*.html') if not any(x in p.relative_to(ROOT).parts for x in ('.git','en','.preview','.openai')) and p.relative_to(ROOT).parts[0]!='_drafts' and p.name not in EXCLUDED}
def digest(path):return hashlib.sha256((ROOT/path).read_bytes()).hexdigest()
class Page(HTMLParser):
 def __init__(self,text):
  super().__init__();self.language='';self.direction='';self.alternates={};self.canonical='';self.links=set();self.robots='';self.refresh='';self.nav_depth=0;self.details_depth=0;self.unfolded_language_links=0;self.feed(text)
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if tag=='nav':self.nav_depth+=1
  if tag=='details':self.details_depth+=1
  if tag=='a' and a.get('hreflang') and self.nav_depth and not self.details_depth:self.unfolded_language_links+=1
  if tag=='html':self.language=a.get('lang','');self.direction=a.get('dir','')
  if tag=='a' and a.get('href'):self.links.add(a['href'])
  if tag=='meta' and a.get('name')=='robots':self.robots=a.get('content','')
  if tag=='meta' and a.get('http-equiv','').lower()=='refresh':self.refresh=a.get('content','')
  if tag=='link' and a.get('rel')=='alternate':self.alternates[a.get('hreflang')]=a.get('href')
  if tag=='link' and a.get('rel')=='canonical':self.canonical=a.get('href')
 def handle_endtag(self,tag):
  if tag=='nav':self.nav_depth=max(0,self.nav_depth-1)
  if tag=='details':self.details_depth=max(0,self.details_depth-1)
def check():
 manifest=json.loads((ROOT/'translations.json').read_text());errors=[]
 records=manifest['pages'];landings=manifest.get('localized_landings',{});localized=manifest.get('localized_articles',{});sections=manifest.get('localized_sections',{})
 localized_paths=[entry['path'] for variants in localized.values() for entry in variants.values()]
 if len(localized_paths)!=len(set(localized_paths)):errors.append('Duplicate localized article path')
 section_paths=[entry['path'] for section in sections.values() for entry in section['editions'].values()]+[path for section in sections.values() for path in section.get('aliases',{})]+[entry['path'] for section in sections.values() for subsection in section.get('subsections',{}).values() for entry in subsection['editions'].values()]
 if len(section_paths)!=len(set(section_paths)) or set(section_paths)&(set(records)|set(landings)|set(localized_paths)):
  errors.append('Duplicate localized section path or overlapping translation record')
 actual=pages()-set(landings)-set(localized_paths)-set(section_paths)
 if actual!=set(records):errors.append('Update translations.json: new or removed Turkish page detected: '+str(actual.symmetric_difference(records)))
 for source,entry in records.items():
  target=entry['english']
  for path,key in [(source,'source_sha256'),(target,'english_sha256')]:
   if not (ROOT/path).is_file():errors.append('Missing '+path)
   elif digest(path)!=entry[key]:errors.append('Unreviewed change: '+path+'; update both editions and their translation record together.')
  if not (ROOT/source).exists() or not (ROOT/target).exists():continue
  tr=Page((ROOT/source).read_text());en=Page((ROOT/target).read_text());url='https://afsarad.github.io/'
  if en.language!='en':errors.append('Wrong language: '+target)
  # The Turkish home page has a root canonical; other pages keep their explicit paths.
  tr_url=url if source=='index.html' and tr.canonical==url else url+source
  if tr.alternates.get('en')!=url+target or en.alternates.get('tr')!=tr_url:errors.append('Missing reciprocal language links: '+source)
  if en.canonical!=url+target:errors.append('Wrong canonical: '+target)
 # Localized landing pages are distinct from full TR–EN article pairs.
 # Verify each registered file, declared language, canonical, and reciprocal home links.
 url='https://afsarad.github.io/'
 homes={'tr':url,'en':url+'en/index.html'}
 for path,entry in landings.items():
  lang=entry['language']
  if path!=lang+'/index.html' or lang in homes:
   errors.append('Invalid localized landing record: '+path);continue
  homes[lang]=url+path
  p=ROOT/path
  if not p.is_file():errors.append('Missing localized landing: '+path);continue
  if digest(path)!=entry['sha256']:errors.append('Unreviewed localized landing: '+path)
  page=Page(p.read_text())
  if page.language!=lang or page.canonical!=url+path:errors.append('Wrong localized landing language or canonical: '+path)
 for path in ['index.html','en/index.html',*landings]:
  if not (ROOT/path).is_file():continue
  page=Page((ROOT/path).read_text())
  for lang,href in homes.items():
   if page.alternates.get(lang)!=href:errors.append('Missing reciprocal localized home link: '+path+' '+lang)
 # Full multilingual article editions are reviewed separately; require registered language,
 # canonical, matching content digest and reciprocal alternates across every edition.
 for source,variants in localized.items():
  if source not in records:
   errors.append('Localized article has no Turkish–English pair: '+source);continue
  editions={'tr':source,'en':records[source]['english']}
  for lang,entry in variants.items():
   path=entry['path']
   if lang not in homes or lang in ('tr','en') or not path.startswith(lang+'/') or path in landings or path in records:
    errors.append('Invalid localized article record: '+path);continue
   editions[lang]=path
   if not (ROOT/path).is_file():errors.append('Missing localized article: '+path)
   elif digest(path)!=entry['sha256']:errors.append('Unreviewed localized article: '+path)
  for lang,path in editions.items():
   if not (ROOT/path).is_file():continue
   page=Page((ROOT/path).read_text())
   if page.language!=lang or page.canonical!=url+path:errors.append('Wrong localized article language or canonical: '+path)
   if page.unfolded_language_links>=14:errors.append('Use a closed details selector for the article languages: '+path)
   for other,target in editions.items():
    if page.alternates.get(other)!=url+target:errors.append('Missing reciprocal localized article link: '+path+' '+other)
   if page.alternates.get('x-default')!=url+source:errors.append('Missing x-default for localized article: '+path)
 # Full multilingual sections use directory URLs. English lives under en/<section>/,
 # with optional explicitly registered redirects from previous paths. Every edition and
 # redirect remains hash-checked, and all languages must be present and reciprocal.
 sitemap={e.text for e in ET.parse(ROOT/'sitemap.xml').getroot().iter('{http://www.sitemaps.org/schemas/sitemap/0.9}loc')}
 for name,section in sections.items():
  if not name or '/' in name or name.startswith('.'):
   errors.append('Invalid localized section name: '+name);continue
  editions=section['editions'];aliases=section.get('aliases',{})
  if set(editions)!=set(homes):errors.append('Incomplete localized section languages: '+name)
  declared={lang:entry['canonical'] for lang,entry in editions.items()}
  expected_paths=set()
  for lang,entry in editions.items():
   path=entry['path'];expected=name+'/index.html' if lang=='tr' else 'en/'+name+'/index.html' if lang=='en' else name+'/'+lang+'/index.html'
   expected_paths.add(expected)
   canonical=url+expected.removesuffix('index.html')
   if path!=expected or entry['canonical']!=canonical:errors.append('Invalid localized section path or URL: '+path)
   if canonical not in sitemap:errors.append('Localized section missing from sitemap: '+canonical)
   if not (ROOT/path).is_file():errors.append('Missing localized section page: '+path);continue
   if digest(path)!=entry['sha256']:errors.append('Unreviewed localized section: '+path)
   page=Page((ROOT/path).read_text())
   if page.language!=lang or page.canonical!=canonical or page.direction!=('rtl' if lang in ('ar','ur') else 'ltr') or 'noindex' in page.robots:
    errors.append('Wrong localized section language, canonical, direction or indexing: '+path)
   if page.alternates!={**declared,'x-default':declared.get('tr')}:errors.append('Missing or wrong localized section alternates: '+path)
   if not set(declared.values())<=page.links:errors.append('Incomplete localized section language navigation: '+path)
   hp='index.html' if lang=='tr' else lang+'/index.html'
   home_rel='/' if lang=='tr' else '/'+hp
   if home_rel not in page.links:errors.append('Missing academic home link: '+path)
   if (ROOT/hp).is_file():
    home_page=Page((ROOT/hp).read_text())
    if '/'+canonical.removeprefix(url) not in home_page.links and canonical not in home_page.links:errors.append('Missing home link to localized section: '+hp)
  for path,entry in aliases.items():
   expected_alias=name+'/en/index.html'
   if path!=expected_alias or entry['target']!=declared.get('en'):
    errors.append('Invalid localized section redirect: '+path);continue
   expected_paths.add(path)
   if url+path.removesuffix('index.html') in sitemap:errors.append('Redirect must not appear in sitemap: '+path)
   if not (ROOT/path).is_file():errors.append('Missing section redirect: '+path);continue
   page=Page((ROOT/path).read_text())
   if digest(path)!=entry['sha256'] or page.language!='en' or page.canonical!=entry['target'] or 'noindex' not in page.robots or page.refresh!='0;url='+entry['target'] or entry['target'] not in page.links:
    errors.append('Invalid or unreviewed localized section redirect: '+path)
  # Nested sections retain their parent's locale URL layout. The parent page,
  # rather than the academic homepage, must link to each corresponding edition.
  for slug,subsection in section.get('subsections',{}).items():
   if not slug or '/' in slug or slug.startswith('.') or slug in homes:
    errors.append('Invalid localized subsection slug: '+str(slug));continue
   subeditions=subsection['editions']
   if set(subeditions)!=set(editions):errors.append('Incomplete localized subsection languages: '+name+'/'+slug)
   subdeclared={lang:entry['canonical'] for lang,entry in subeditions.items()}
   for lang,entry in subeditions.items():
    if lang not in editions:
     errors.append('Unknown parent edition: '+lang);continue
    parent=editions[lang]
    expected=str(Path(parent['path']).parent/slug/'index.html')
    expected_paths.add(expected)
    canonical=url+expected.removesuffix('index.html')
    path=entry['path']
    if path!=expected or entry['canonical']!=canonical:errors.append('Invalid localized subsection path or URL: '+path)
    if canonical not in sitemap:errors.append('Localized subsection missing from sitemap: '+canonical)
    if not (ROOT/path).is_file():errors.append('Missing localized subsection page: '+path);continue
    if digest(path)!=entry['sha256']:errors.append('Unreviewed localized subsection: '+path)
    page=Page((ROOT/path).read_text())
    if page.language!=lang or page.canonical!=canonical or page.direction!=('rtl' if lang in ('ar','ur') else 'ltr') or 'noindex' in page.robots:
     errors.append('Wrong localized subsection language, canonical, direction or indexing: '+path)
    if page.alternates!={**subdeclared,'x-default':subdeclared.get('tr')}:errors.append('Missing or wrong localized subsection alternates: '+path)
    if not set(subdeclared.values())<=page.links:errors.append('Incomplete localized subsection language navigation: '+path)
    if parent['canonical'] not in page.links:errors.append('Missing localized subsection parent link: '+path)
    if (ROOT/parent['path']).is_file() and canonical not in Page((ROOT/parent['path']).read_text()).links:
     errors.append('Missing parent link to localized subsection: '+parent['path'])
  actual_section={str(p.relative_to(ROOT)) for folder in (ROOT/name,ROOT/'en'/name) for p in folder.rglob('*.html')}
  if actual_section!=expected_paths:errors.append('Unregistered or missing localized section files: '+str(actual_section.symmetric_difference(expected_paths)))
 if errors:
  print('\n'.join(errors));return 1
 print(f'Validated {len(records)} Turkish–English page pairs; both editions match their reviewed content; {sum(len(s["editions"]) for s in sections.values())} localized section editions and {sum(len(sub["editions"]) for s in sections.values() for sub in s.get("subsections",{}).values())} localized subsection editions validated.');return 0
if __name__=='__main__':sys.exit(check())
