"""Generate static JSON-LD from visible HTML. Run after editing page content."""
import json, re, xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://redstaragency.ru/'
LD = re.compile(r'<script\b[^>]*type=[\"\x27]application/ld\+json[\"\x27][^>]*>.*?</script>\s*', re.S | re.I)
class Node:
    def __init__(self, tag='', attrs=(), parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, dict(attrs), parent, []
    def all(self, predicate):
        result = []
        for c in self.children:
            if isinstance(c, Node):
                if predicate(c): result.append(c)
                result.extend(c.all(predicate))
        return result
    def raw_text(self):
        if self.tag in ('script', 'style'): return ''
        if self.tag == 'br': return ' '
        text = ''.join(c.raw_text() if isinstance(c, Node) else c for c in self.children)
        return text + (' ' if self.tag in ('p','div','li','ul','ol','section','dt','dd') else '')
    def text(self):
        return re.sub(r'\s+', ' ', self.raw_text()).strip()
    def hasclass(self, name): return name in self.attrs.get('class','').split()
class Document(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True); self.root=Node(); self.current=self.root; self.feed(source)
    def handle_starttag(self, tag, attrs):
        n=Node(tag,attrs,self.current);self.current.children.append(n)
        if tag=='br': n.children.append(' ')
        if tag not in ('area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'): self.current=n
    def handle_endtag(self,tag):
        n=self.current
        while n.parent:
            if n.tag==tag: self.current=n.parent;return
            n=n.parent
    def handle_data(self,data): self.current.children.append(data)
def meta(doc,key):
    nodes=doc.all(lambda n:n.tag=='meta' and (n.attrs.get('name')==key or n.attrs.get('property')==key))
    return nodes[0].attrs.get('content','') if nodes else ''
def clean_url(value):
    u=urljoin(BASE,value);u=u.replace('https://redstar.agency/','https://redstaragency.ru/').replace('https://kapustina-ann.github.io/redstar-site/','https://redstaragency.ru/')
    return re.sub(r'/index\.html(?=$|#)','/',re.sub(r'\.html(?=$|#)','',u)) if '/index.html' not in u else u.replace('/index.html','/')
def faq_pairs(doc):
    pairs=[]
    for item in doc.all(lambda n:n.hasclass('faq__item')):
        q=item.all(lambda n:n.hasclass('faq__q')); a=item.all(lambda n:n.hasclass('faq__a'))
        if q and a:pairs.append((q[0].text(),a[0].text()))
    for item in doc.all(lambda n:n.tag=='details'):
        parent=item.parent; in_faq=False
        while parent:
            if 'faq' in (parent.attrs.get('class','')+' '+parent.attrs.get('id','')).lower(): in_faq=True
            parent=parent.parent
        if not in_faq: continue
        q=item.all(lambda n:n.tag=='summary')
        if q:
            answer=' '.join(c.text() if isinstance(c,Node) else c for c in item.children if c not in q).strip()
            pairs.append((q[0].text(),re.sub(r'\s+',' ',answer)))
    assert len(pairs)==len(set(q for q,a in pairs)), 'Duplicate FAQ question'
    assert all(q and a for q,a in pairs)
    return pairs
ORG={'@type':'Organization','@id':BASE+'#organization','name':'Редстар','url':BASE,'telephone':'+7-4852-31-94-04','email':'rodin@redstaragency.ru','address':{'@type':'PostalAddress','addressCountry':'RU','addressLocality':'Ярославль','streetAddress':'Октябрьский переулок, 3, офис 207'}}
MONTHS='января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split()
def publication(doc):
    for dt in doc.all(lambda n:n.tag=='dt' and n.text()=='Опубликовано'):
        dd=dt.parent.all(lambda n:n.tag=='dd')
        if dd:
            m=re.fullmatch(r'(\d{1,2}) (\w+) (\d{4})',dd[0].text())
            if m:return f'{m[3]}-{MONTHS.index(m[2])+1:02d}-{int(m[1]):02d}'
def build(source,url,modified):
    old=[]
    for block in LD.findall(source):
        value=json.loads(re.search(r'>(.*?)</script>',block,re.S)[1]);old.extend(value.get('@graph',[value]))
    source=LD.sub('',source);doc=Document(source).root
    h1=doc.all(lambda n:n.tag=='h1');assert len(h1)==1,url
    title=h1[0].text();description=meta(doc,'description');slug=urlsplit(url).path.strip('/')
    org=json.loads(json.dumps(ORG));site={'@type':'WebSite','@id':BASE+'#website','url':BASE,'name':'Редстар','inLanguage':'ru-RU','publisher':{'@id':org['@id']}}
    page={'@type':'WebPage','@id':url+'#webpage','url':url,'name':title,'description':description,'inLanguage':'ru-RU','isPartOf':{'@id':site['@id']},'publisher':{'@id':org['@id']},'dateModified':modified}
    graph=[org,site,page]
    if slug=='kontakty':page['@type']='ContactPage'
    if slug=='o-kompanii':page['@type']='AboutPage';page['about']={'@id':org['@id']}
    if slug in ('keysy','zhurnal','uslugi'):page['@type']='CollectionPage'
    crumbs=doc.all(lambda n:n.hasclass('crumbs'))
    if crumbs:
        nav=crumbs[0];items=[{'@type':'ListItem','position':i+1,'name':a.text(),'item':clean_url(a.attrs['href'])} for i,a in enumerate(nav.all(lambda n:n.tag=='a' and 'href' in n.attrs))]
        label=nav.text().split('/')[-1].strip() or title
        items.append({'@type':'ListItem','position':len(items)+1,'name':label,'item':url})
        crumb={'@type':'BreadcrumbList','@id':url+'#breadcrumb','itemListElement':items};graph.append(crumb);page['breadcrumb']={'@id':crumb['@id']}
    if slug.startswith('uslugi-'):
        service=next((x for x in old if x.get('@type')=='Service'),{})
        service.update({'@type':'Service','@id':url+'#service','url':url,'name':title,'serviceType':title,'description':description,'provider':{'@id':org['@id']},'mainEntityOfPage':{'@id':page['@id']}})
        graph.append(service);page['mainEntity']={'@id':service['@id']}
    if slug.startswith(('keys-','zhurnal-')):
        article=next((x for x in old if x.get('@type') in ('Article','BlogPosting')),{});article.pop('@context',None)
        article.update({'@type':'BlogPosting' if slug.startswith('zhurnal-') else 'Article','@id':url+'#article','url':url,'headline':title,'description':description,'inLanguage':'ru-RU','publisher':{'@id':org['@id']},'mainEntityOfPage':{'@id':page['@id']},'dateModified':modified})
        date=publication(doc)
        if date:article['datePublished']=date
        author=meta(doc,'author')
        if author:
            existing=article.get('author',{});existing=next((x for x in old if x.get('@id')==existing.get('@id')),existing) if '@id' in existing else existing;person={'@type':'Person','@id':BASE+'#person-'+author.replace(' ','-').lower(),'name':author,'worksFor':{'@id':org['@id']}}
            for key in ('jobTitle','url'):
                if key in existing:person[key]=existing[key]
            graph.append(person);article['author']={'@id':person['@id']}
        image=meta(doc,'og:image')
        if image and not article.get('image'):article['image']=clean_url(image)
        graph.append(article);page['mainEntity']={'@id':article['@id']}
    pairs=faq_pairs(doc)
    if pairs:
        faq={'@type':'FAQPage','@id':url+'#faq','isPartOf':{'@id':page['@id']},'mainEntity':[{'@type':'Question','name':q,'acceptedAnswer':{'@type':'Answer','text':a}} for q,a in pairs]};graph.append(faq);page['hasPart']={'@id':faq['@id']}
    def normalize(value):
        if isinstance(value, dict): return {k:normalize(v) for k,v in value.items()}
        if isinstance(value, list): return [normalize(v) for v in value]
        if isinstance(value, str) and value.startswith(('https://kapustina-ann.github.io/redstar-site/', 'https://redstar.agency/')): return clean_url(value)
        return value
    graph=normalize(graph)
    payload=json.dumps({'@context':'https://schema.org','@graph':graph},ensure_ascii=False,indent=2).replace('</','<\\/')
    assert 'redstar.agency' not in payload
    return source.replace('</head>','<script type="application/ld+json" id="site-structured-data">\n'+payload+'\n</script>\n</head>',1),graph,pairs

def main():
    for entry in ET.parse(ROOT/'sitemap.xml').getroot():
        url=entry.find('{*}loc').text;modified=entry.find('{*}lastmod').text;name=(urlsplit(url).path.strip('/') or 'index')+'.html'
        for folder in (ROOT,ROOT/'glass'):
            path=folder/name
            if not path.exists():continue
            source=path.read_text(encoding='utf-8');result,graph,pairs=build(source,url,modified);path.write_text(result,encoding='utf-8')
        print(name,len(pairs),'FAQ')
if __name__=='__main__':main()
