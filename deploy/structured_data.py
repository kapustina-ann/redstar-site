"""Build static JSON-LD from published HTML. Run after content edits, before commit.

Dependency: beautifulsoup4. --check fails when generated markup is out of date.
Only sitemap pages in the approved scope are processed; source HTML is preserved.
"""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://redstaragency.ru/'
ORG = BASE + '#organization'
SITE = BASE + '#website'
SERVICES = {
    'uslugi-razrabotka': 'Разработка веб-сайтов',
    'uslugi-razrabotka-bitrix': 'Разработка сайтов на CMS 1С-Битрикс',
    'uslugi-razrabotka-tilda': 'Разработка сайтов на Tilda',
    'uslugi-podderzhka': 'Техническая поддержка и сопровождение сайтов',
    'uslugi-seo': 'Поисковая оптимизация сайтов',
    'uslugi-geo': 'Оптимизация присутствия в генеративном поиске',
    'uslugi-kontekst': 'Настройка и ведение контекстной рекламы',
}
AUTHORS = {'Ксения Виноградова': 'ksenia-vinogradova',
           'Анна Капустина': 'anna-kapustina',
           'Александр Ислантьев': 'alexander-islantyev'}
# Editorial associations verified against the case text, not navigation links.
CASE_SERVICES = {
    'keys-cmyk': ['uslugi-seo'],
    'keys-fid-vrachey': ['uslugi-podderzhka'],
    'keys-glosaniko': ['uslugi-razrabotka-tilda'],
    'keys-offroad': ['uslugi-razrabotka-bitrix'],
    'keys-volkov': ['uslugi-razrabotka', 'uslugi-podderzhka'],
    'keys-nordberg': ['uslugi-razrabotka-bitrix', 'uslugi-podderzhka'],
    'keys-novye-vysoka': ['uslugi-razrabotka-tilda'],
    'keys-dom-v-razreze': ['uslugi-razrabotka'],
}
BLOCK = re.compile(r'\n?<script type="application/ld\+json" id="redstar-schema">.*?</script>\n?', re.S)
LEGACY = re.compile(r'<script\b[^>]*type=[\"\']application/ld\+json[\"\'][^>]*>.*?</script>\s*', re.S)
# Confirmed publication dates from existing editorial metadata and the brief.
PUBLISHED = {'keys-dom-v-razreze': '2026-12-04', 'keys-fid-vrachey': '2026-10-09',
             'keys-novye-vysoka': '2026-11-10'}

def text(node):
    if node is None:
        return ''
    return re.sub(r'\s+', ' ', node.get_text(' ', strip=True)).replace('- ', '-').strip()

def absolute(href):
    return urljoin(BASE, href.removeprefix('../')).replace('/index.html', '/').replace('.html', '')

def load(stem):
    return BeautifulSoup((ROOT / (stem + '.html')).read_text(encoding='utf-8'), 'html.parser')

def ref(identifier):
    return {'@id': identifier}

def heading(soup):
    # Home has two responsive copies inside its H1.
    h = soup.select_one('h1')
    if h and h.select_one('.home-intro__desktop'):
        return text(h.select_one('.home-intro__desktop'))
    if h and h.select_one('[aria-hidden="true"]'):
        h = BeautifulSoup(str(h), 'html.parser')
        for item in h.select('[aria-hidden="true"]'):
            item.decompose()
    return text(h)

def money(raw):
    raw = raw.replace('\xa0', ' ')
    value = raw.split('₽')[0].strip()
    chunks = re.split('[–—]', value)
    def amount(part, multiplier=1):
        nums = re.search(r'\d[\d\s]*(?:[.,]\d+)?', part)
        if not nums:
            raise ValueError('Unrecognized price: ' + raw)
        factor = 1000000 if 'млн' in part else 1000 if 'тыс' in part else multiplier
        return int(float(nums[0].replace(' ', '').replace(',', '.')) * factor)
    if len(chunks) == 2:
        high = amount(chunks[1])
        low = amount(chunks[0], 1000 if 'тыс' in chunks[1] else 1)
        return {'priceSpecification': {'@type': 'PriceSpecification', 'minPrice': low, 'maxPrice': high, 'priceCurrency': 'RUB'}}
    if 'от ' in value:
        return {'priceSpecification': {'@type': 'PriceSpecification', 'minPrice': amount(value), 'priceCurrency': 'RUB'}}
    return {'price': amount(value), 'priceCurrency': 'RUB'}

def offers(soup, url):
    result = []
    def add(name, price, description=''):
        item = {'@type': 'Offer', 'name': name, 'url': url, 'seller': ref(ORG), **money(price)}
        if description:
            item['description'] = description
        result.append(item)
    for row in soup.select('.bitrix-price-row'):
        block = row.find_parent('article')
        values = row.select_one('.bitrix-price-row__values')
        add(text(row.select_one('h4')) + ' — ' + text(block.select_one('h3')),
            text(values), text(row))
    for card in soup.select('.seo-tariffs__card'):
        add(text(card.select_one('h3')), text(card.select_one('.seo-tariffs__price')), text(card.select_one('.seo-tariffs__price')))
    for card in soup.select('.support-price'):
        add(text(card.select_one('h3')), text(card.select_one('.support-price__payment strong')),
            ' · '.join(text(card.select_one(s)) for s in ['.support-price__hours', '.support-price__rate', '.support-price__payment']))
    for price in soup.select('.context-cost__price'):
        add(text(price.parent.select_one('h3')), text(price), text(price.parent.select_one('p:not([class])')))
    for promo in soup.select('.support-promo, .landing-promo'):
        price = promo.select_one('.promo-strip__amount strong, .landing-promo__amount strong')
        if price:
            add(text(promo.select_one('h2')), text(price), text(promo))
    for table in soup.select('.dev-matrix'):
        columns = [text(x) for x in table.select('thead th')]
        for row in table.select('tbody tr'):
            for i, cell in enumerate(row.select('td'), 1):
                price = cell.select_one('.dev-price-value')
                if price:
                    add(text(row.select_one('th')) + ' — ' + columns[i], text(price), text(cell))
    return result

def faq(soup):
    pairs = [(text(x.select_one('.faq__q')), text(x.select_one('.faq__a'))) for x in soup.select('.faq__item')]
    for x in soup.select('.support-info__faq details, .dev-faq details'):
        pairs.append((text(x.select_one('summary')), ' '.join(text(p) for p in x.select('p'))))
    return [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
            for q, a in dict(pairs).items() if q and a]

def company():
    return {
        '@type': ['Organization', 'LocalBusiness'], '@id': ORG,
        'name': 'Редстар', 'alternateName': 'Redstar', 'url': BASE,
        'legalName': 'ООО «ЦРВЕНА ЗВЕЗДА»', 'taxID': '7604382475',
        'logo': BASE + 'assets/redstar-mark.svg',
        'description': 'Агентство интернет-маркетинга: разработка сайтов, техническая поддержка, SEO, GEO и контекстная реклама.',
        'telephone': '+74852319404', 'email': 'rodin@redstaragency.ru',
        'address': {'@type': 'PostalAddress', 'addressCountry': 'RU', 'addressRegion': 'Ярославская область',
                    'addressLocality': 'Ярославль', 'streetAddress': 'Октябрьский переулок, д. 3, офис 207'},
        'openingHoursSpecification': {'@type': 'OpeningHoursSpecification',
            'dayOfWeek': ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday'], 'opens': '09:00', 'closes': '18:00'},
        'areaServed': {'@type': 'Country', 'name': 'Россия'},
        'sameAs': ['https://yandex.ru/maps/org/50676462088/'],
        'contactPoint': {'@type': 'ContactPoint', 'telephone': '+74852319404', 'email': 'rodin@redstaragency.ru',
                        'contactType': 'customer service', 'availableLanguage': 'Russian'},
        'knowsAbout': list(SERVICES.values()),
    }

def graph(stem, soup):
    canonical_tag = soup.select_one('link[rel=canonical]')
    canonical = canonical_tag['href'] if canonical_tag else BASE + ('' if stem == 'index' else stem)
    assert canonical == BASE + ('' if stem == 'index' else stem), (stem, canonical)
    name = heading(soup)
    assert name, stem
    description = soup.select_one('meta[name=description]')
    description = description['content'] if description else ''
    org = company()
    website = {'@type': 'WebSite', '@id': SITE, 'url': BASE, 'name': 'Редстар',
               'alternateName': 'Redstar Agency', 'inLanguage': 'ru-RU', 'publisher': ref(ORG)}
    page = {'@type': 'WebPage', '@id': canonical + '#webpage', 'url': canonical, 'name': name,
            'inLanguage': 'ru-RU', 'isPartOf': ref(SITE)}
    if description:
        page['description'] = description
    nodes = [org, website, page]
    crumbs = soup.select_one('.crumbs')
    if crumbs:
        items = [{'@type': 'ListItem', 'position': i + 1, 'name': text(a), 'item': absolute(a['href'])}
                 for i, a in enumerate(crumbs.select('a[href]'))]
        if not items or items[-1]['item'] != canonical:
            items.append({'@type': 'ListItem', 'position': len(items) + 1,
                          'name': text(crumbs).split('/')[-1].strip() or name, 'item': canonical})
        nodes.append({'@type': 'BreadcrumbList', '@id': canonical + '#breadcrumb', 'itemListElement': items})
        page['breadcrumb'] = ref(canonical + '#breadcrumb')
    if stem in SERVICES:
        service = {'@type': 'Service', '@id': canonical + '#service', 'name': name,
                   'serviceType': SERVICES[stem], 'url': canonical, 'provider': ref(ORG),
                   'areaServed': {'@type': 'Country', 'name': 'Россия'}, 'mainEntityOfPage': ref(page['@id'])}
        lead = soup.select_one('.hero__sub, .case-hero__lead')
        service['description'] = text(lead) or description
        prices = offers(soup, canonical)
        if prices:
            service['offers'] = prices
        questions = faq(soup)
        if questions:
            page['@type'] = ['WebPage', 'FAQPage']
            page['mainEntity'] = questions
            page['about'] = ref(service['@id'])
        else:
            page['mainEntity'] = ref(service['@id'])
        nodes.append(service)
    elif stem in CASE_SERVICES:
        article = {'@type': 'Article', '@id': canonical + '#article', 'headline': name, 'url': canonical,
                   'inLanguage': 'ru-RU', 'publisher': ref(ORG), 'mainEntityOfPage': ref(page['@id']),
                   'author': ref(ORG), 'about': [ref(BASE + s + '#service') for s in CASE_SERVICES[stem]]}
        if stem in PUBLISHED:
            article['datePublished'] = PUBLISHED[stem]
        if description:
            article['description'] = description
        card = load('keysy').select_one('a.post-card[href="' + stem + '.html"]')
        if card and card.select_one('.tag'):
            article['keywords'] = [t.strip() for t in text(card.select_one('.tag')).split('·') if t.strip() != 'Кейс']
        author = soup.select_one('.case-author__person')
        if author:
            author_name = text(author.select_one('b'))
            assert author_name in AUTHORS, author_name
            person = {'@type': 'Person', '@id': BASE + '#person-' + AUTHORS[author_name],
                      'name': author_name, 'worksFor': ref(ORG)}
            job = text(author.select_one('p span')).replace(', агентство Редстар', '')
            if job:
                person['jobTitle'] = job
            avatar = author.select_one('img[src]')
            if avatar:
                person['image'] = urljoin(BASE, avatar['src'].removeprefix('../'))
            nodes.append(person)
            article['author'] = ref(person['@id'])
        body = soup.select_one('.vc-article')
        if not body:
            body = soup.select_one('main')
        article['articleBody'] = '\n'.join(text(x) for x in body.select('h2, h3, p, li')
                                          if not x.find_parent(['nav', 'form', 'footer']) and text(x))
        # A testimonial portrait can precede the project image. Prefer the
        # editorial case cover, provided that asset also appears on this page.
        cover = card.select_one('img[src]') if card else None
        image = None
        if cover:
            cover_path = cover['src'].removeprefix('../')
            image = next((img for img in soup.select('main img[src]')
                          if img['src'].removeprefix('../') == cover_path), None)
        if image is None:
            image = soup.select_one('main .vc-figure img[src], main .case-cover img[src]')
        if image is None:
            image = soup.select_one('main img[src]:not(.case-author__avatar)')
        if image:
            article['image'] = urljoin(BASE, image['src'].removeprefix('../'))
        for dt in soup.select('.case-meta dt, .vc-meta dt'):
            dd = dt.find_next_sibling('dd')
            value = text(dd)
            if text(dt) == 'Клиент' and value:
                # The following line often describes geography or industry,
                # which is not part of the client's organization name.
                article['mentions'] = {'@type': 'Organization', 'name': next(dd.stripped_strings)}
            if text(dt) == 'Регион' and value:
                article['spatialCoverage'] = {'@type': 'Place', 'name': value}
            if text(dt) in ['Направление', 'Работы'] and value:
                article['articleSection'] = value
        nodes.append(article)
        page['mainEntity'] = ref(article['@id'])
    elif stem in ['index', 'keysy', 'uslugi']:
        catalog = stem == 'index'
        links = soup.select('main a[href]')
        entries = []
        seen = set()
        for a in links:
            url = absolute(a['href'])
            target = urlsplit(url).path.strip('/')
            valid = target in (CASE_SERVICES if stem == 'keysy' else SERVICES)
            if not valid or target in seen:
                continue
            seen.add(target)
            entity = {'@type': 'Article' if stem == 'keysy' else 'Service',
                      '@id': url + ('#article' if stem == 'keysy' else '#service'), 'url': url,
                      'headline' if stem == 'keysy' else 'name': heading(load(target))}
            if catalog:
                entries.append({'@type': 'Offer', 'itemOffered': entity})
            else:
                entries.append({'@type': 'ListItem', 'position': len(entries) + 1, 'item': entity})
        identifier = BASE + '#catalog' if catalog else canonical + '#itemlist'
        nodes.append({'@type': 'OfferCatalog' if catalog else 'ItemList', '@id': identifier,
                      'name': 'Услуги агентства Редстар' if stem != 'keysy' else 'Реализованные проекты',
                      'itemListElement': entries})
        if catalog:
            org['hasOfferCatalog'] = ref(identifier)
            page['mainEntity'] = ref(ORG)
        else:
            page['@type'] = 'CollectionPage'
            page['mainEntity'] = ref(identifier)
    return {'@context': 'https://schema.org', '@graph': nodes}

def run(check=False):
    sitemap = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
    stems = ['index', 'uslugi', 'keysy'] + list(SERVICES) + list(CASE_SERVICES)
    changed = []
    for stem in stems:
        assert BASE + ('' if stem == 'index' else stem) + '</loc>' in sitemap, stem
        for folder in [ROOT, ROOT / 'glass']:
            path = folder / (stem + '.html')
            if not path.exists():
                continue
            source = path.read_text(encoding='utf-8')
            clean = LEGACY.sub('', BLOCK.sub('\n', source))
            if folder.name == 'glass':
                canonical = BASE + ('' if stem == 'index' else stem)
                clean = re.sub(r'<link\b[^>]*rel="canonical"[^>]*>\n?', '', clean)
                clean = clean.replace('</head>', '<link rel="canonical" href="' + canonical + '">\n</head>', 1)
            soup = BeautifulSoup(clean, 'html.parser')
            assert not soup.select('script[type="application/ld+json"]'), 'Existing schema: ' + str(path)
            data = graph(stem, soup)
            encoded = json.dumps(data, ensure_ascii=False, indent=2).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
            updated = clean.replace('</head>', '<script type="application/ld+json" id="redstar-schema">\n' + encoded + '\n</script>\n</head>', 1)
            if updated != source:
                changed.append(str(path.relative_to(ROOT)))
                if not check:
                    path.write_text(updated, encoding='utf-8')
    if check and changed:
        raise SystemExit('Outdated schema: ' + ', '.join(changed))
    print(('Checked' if check else 'Updated') + ': ' + str(len(changed)) + ' files')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    run(parser.parse_args().check)
