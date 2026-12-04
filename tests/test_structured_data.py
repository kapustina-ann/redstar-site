"""Validate emitted schema against visible content, plus production packaging."""
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'deploy'))
import structured_data as sd

class StructuredDataTest(unittest.TestCase):
    def test_all_pages(self):
        ids = set()
        references = set()
        def walk(value):
            if isinstance(value, dict):
                self.assertNotIn(value.get('@type'), ['Review', 'AggregateRating'])
                for k, v in value.items():
                    self.assertNotIn(v, [None, ''], k)
                    if k == '@id':
                        references.add(v)
                    if k in ['@id', 'url', 'image', 'logo'] and isinstance(v, str):
                        self.assertTrue(v.startswith('https://'), v)
                        self.assertNotIn('redstar.agency', v)
                    walk(v)
            elif isinstance(value, list):
                for item in value:
                    walk(item)
        for stem in ['index', 'uslugi', 'keysy'] + list(sd.SERVICES) + list(sd.CASE_SERVICES):
            with self.subTest(page=stem):
                soup = sd.load(stem)
                scripts = soup.select('script[type="application/ld+json"]')
                self.assertEqual(len(scripts), 1)
                self.assertEqual(scripts[0].parent.name, 'head')
                nodes = json.loads(scripts[0].string)['@graph']
                local_ids = [n['@id'] for n in nodes]
                self.assertEqual(len(local_ids), len(set(local_ids)))
                ids.update(local_ids)
                walk(nodes)
                page = next(n for n in nodes if n['@id'].endswith('#webpage'))
                self.assertEqual(page['name'], sd.heading(soup))
                if stem in sd.SERVICES:
                    questions = sd.faq(soup)
                    self.assertTrue(questions, stem)
                    self.assertEqual(page['mainEntity'], questions)
                for node in nodes:
                    if node['@type'] == 'Article':
                        self.assertGreater(len(node['articleBody']), 200)
                        self.assertIn('image', node)
                    if node['@type'] in ['ItemList', 'OfferCatalog']:
                        self.assertTrue(node['itemListElement'])
                self.assertIsNotNone(soup.select_one('meta[data-preview-only=true]'))
        self.assertEqual(references - ids, set(), 'Dangling cross-page graph references')

    def test_price_semantics(self):
        self.assertEqual(sd.money('700 тыс.–1 млн ₽')['priceSpecification']['maxPrice'], 1000000)
        self.assertEqual(sd.money('100–150 тыс. ₽')['priceSpecification']['minPrice'], 100000)
        self.assertNotIn('price', sd.money('от 40 000 ₽ в месяц'))
        self.assertEqual(sd.money('11 100 ₽')['price'], 11100)

    def test_idempotent(self):
        sd.run(check=True)

    def test_case_editorial_metadata(self):
        def article(stem):
            data = json.loads(sd.load(stem).select_one('#redstar-schema').string)
            return next(n for n in data['@graph'] if n['@type'] == 'Article')
        fid = article('keys-fid-vrachey')
        self.assertEqual(fid['image'], sd.BASE + 'assets/cases/doctor-feed/desktop.png')
        museum = article('keys-dom-v-razreze')
        self.assertEqual(museum['mentions']['name'], 'Ярославский художественный музей')
        self.assertEqual(museum['articleSection'], 'Редизайн, разработка, адаптивная версия')

if __name__ == '__main__':
    unittest.main()
