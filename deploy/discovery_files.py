"""Generate llms.txt and accurate sitemap dates without editing any HTML.

URL membership comes from the approved sitemap, not filesystem discovery.
lastmod tracks committed main content, SEO metadata and structured data;
navigation-only changes and deployment time do not advance it.
"""
import argparse
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit
from bs4 import BeautifulSoup, Comment

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://redstaragency.ru/'

def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args]).decode('utf-8')

def fingerprint(source):
    soup = BeautifulSoup(source, 'html.parser')
    schemas = [json.loads(s.string) for s in soup.select('script[type="application/ld+json"]')]
    metadata = [str(n) for n in soup.select('title, meta[name=description], link[rel=canonical]')]
    main = soup.select_one('main') or soup.body
    for node in main.select('script, style, nav, header.topbar, footer, .footer'):
        node.decompose()
    # Bundled links and the deployment-only analytics pixel are not page content.
    for link in main.select('link[rel=stylesheet], link[rel=preload]'):
        link.decompose()
    for pixel in main.select('noscript img[src^="https://mc.yandex.ru/watch/"]'):
        pixel.find_parent('noscript').decompose()
    for comment in main.find_all(string=lambda s: isinstance(s, Comment)):
        if comment.strip() in {'production-support-analytics', 'production-analytics', 'Yandex.Metrika counter', '/Yandex.Metrika counter'}:
            comment.extract()
    return json.dumps([re.sub(r'\s+', ' ', str(main)), metadata, schemas], ensure_ascii=False, sort_keys=True)

def last_modified(filename):
    current = fingerprint(git('show', 'HEAD:' + filename))
    result = None
    for entry in git('log', '--format=%H %cs', '--', filename).splitlines():
        rev, day = entry.split()
        if fingerprint(git('show', rev + ':' + filename)) != current:
            break
        result = day
    if not result:
        raise ValueError('No confirmed modification date: ' + filename)
    return result

def generate(check=False):
    source = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
    urls = [e.find('{*}loc').text for e in ET.fromstring(source)]
    assert len(urls) == len(set(urls))
    groups = {name: [] for name in ['Об агентстве', 'Услуги', 'Кейсы', 'Журнал', 'Документы']}
    dates = {}
    for url in urls:
        assert url.startswith(BASE) and not urlsplit(url).query
        stem = urlsplit(url).path.strip('/') or 'index'
        filename = stem + '.html'
        soup = BeautifulSoup(git('show', 'HEAD:' + filename), 'html.parser')
        assert soup.select_one('link[rel=canonical]')['href'] == url
        assert not any('noindex' in m.get('content', '').lower()
                       for m in soup.select('meta[name=robots]:not([data-preview-only])'))
        dates[url] = last_modified(filename)
        h1 = soup.select_one('h1 .home-intro__desktop') or soup.select_one('h1')
        title = re.sub(r'\s+', ' ', h1.get_text(' ', strip=True)).replace('- ', '-')
        desc = soup.select_one('meta[name=description]')
        desc = desc['content'] if desc else ''
        title = title.replace('[', '(').replace(']', ')')
        group = ('Услуги' if stem.startswith('uslugi') else 'Кейсы' if stem.startswith(('keys-', 'keysy'))
                 else 'Журнал' if stem.startswith('zhurnal') else 'Документы' if stem in ['privacy', 'obrabotka'] else 'Об агентстве')
        groups[group].append(f'- [{title}]({url}): {desc}')
    sitemap = re.sub(r'<loc>(.*?)</loc>\s*<lastmod>.*?</lastmod>',
                     lambda m: '<loc>' + m[1] + '</loc><lastmod>' + dates[m[1]] + '</lastmod>', source)
    llms = '# Редстар — агентство интернет-маркетинга\n\n'
    llms += '> Агентство из Ярославля: разработка сайтов, техническая поддержка, SEO, GEO и контекстная реклама. Работаем с проектами по всей России.\n\n'
    llms += 'Официальный сайт: https://redstaragency.ru/\n\n'
    llms += 'Условия, цены и состав работ указаны на страницах услуг. Результаты кейсов относятся к конкретным проектам и не гарантируют аналогичных результатов.\n'
    for name, entries in groups.items():
        llms += '\n## ' + name + '\n\n' + '\n'.join(entries) + '\n'
    llms += '\n## Карта сайта\n\n- [Sitemap](https://redstaragency.ru/sitemap.xml): полный список опубликованных страниц.\n'
    for name, content in [('sitemap.xml', sitemap), ('llms.txt', llms)]:
        path = ROOT / name
        if check:
            assert path.exists() and path.read_text(encoding='utf-8') == content, name + ' needs regeneration'
        else:
            path.write_text(content, encoding='utf-8')
    print(('Checked' if check else 'Generated') + f' discovery files: {len(urls)} URLs')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    generate(parser.parse_args().check)
