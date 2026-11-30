"""Update sitemap dates from committed page content, not deployment time."""
import argparse, re, subprocess
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args]).decode('utf-8')
def fingerprint(html):
    main = re.search(r'<main\b[^>]*>(.*?)</main>', html, re.S | re.I)
    body = main.group(1) if main else html
    seo = re.findall(r'<title\b.*?</title>|<meta\b[^>]*(?:description|robots)[^>]*>|<link\b[^>]*canonical[^>]*>|<script\b[^>]*application/ld\+json[^>]*>.*?</script>', html, re.S | re.I)
    return re.sub(r'\s+', ' ', body + ''.join(seo)).strip()
def modified(filename):
    history = git('log', '--format=%H %cs', '--', filename).splitlines()
    if not history:
        raise ValueError('No committed history: ' + filename)
    target = fingerprint(git('show', 'HEAD:' + filename))
    date = None
    for line in history:
        rev, day = line.split()
        try:
            value = fingerprint(git('show', rev + ':' + filename))
        except subprocess.CalledProcessError:
            break
        if value != target:
            break
        date = day
    return date

def update(output):
    source = (ROOT / 'sitemap.xml').read_text(encoding='utf-8')
    def replace(match):
        url, previous = match.group(1), match.group(2)
        path = urlsplit(url).path.strip('/')
        filename = (path or 'index') + '.html'
        date = modified(filename)
        if not date:
            raise ValueError('Cannot determine modification date: ' + filename)
        return '<loc>' + url + '</loc><lastmod>' + date + '</lastmod>'
    result = re.sub(r'<loc>(.*?)</loc>\s*<lastmod>(.*?)</lastmod>', replace, source)
    output.write_text(result, encoding='utf-8')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=ROOT / 'sitemap.xml')
    update(parser.parse_args().output)
