# Schema.org

Source brief: https://docs.google.com/document/d/1FNLPEt-oy-iymnTfAUkWXsv1CQBvXOjNm2KGEH_M9nM/edit

The site is static HTML, not a CMS. `structured_data.py` is the shared build
template for 18 published pages and their glass copies. JSON-LD is committed
into head, requires no client JavaScript/cookies and does not change the body.

After changing page content:

```sh
python -m pip install -r deploy/requirements.txt
python deploy/structured_data.py
python -m unittest discover -s tests -p test_structured_data.py
```

Commit generated HTML together with content changes. The production deployment
checks freshness before uploading. Partial deployments must run the same check
and `public_links.py` as usual. Preview noindex remains intact.

Names, descriptions, FAQs, tariffs, breadcrumbs, case body, people and catalogue
order are read from HTML. Case-to-service associations and confirmed publication
dates are editorial settings in the generator. Update them when adding a case.
Legal name, tax ID, address and opening hours match kontakty.html. The logo file
is the existing favicon mark exported as SVG, not a newly invented identity.
Only the agency Maps listing is in sameAs; personal messenger profiles are not
agency profiles. Organization and LocalBusiness share a single ID.

Do not invent missing fields: no unverified dateModified, foundingDate (brand
history and incorporation date are distinct), author profiles, office photograph,
or service hero image when the only images belong to client cases. Confirmed
publication dates are retained for Dom v razreze, Fid vrachey and Novye Vysoka.
Case pages with no named author use the agency. No self-serving rating markup.

FAQ uses the same #webpage ID as WebPage, mainEntity contains the questions and
about points to Service. Service links back through mainEntityOfPage.

Validation: JSON parse, unique/resolving graph IDs, canonical URLs, prices,
visible FAQ equality, nonempty articles, catalogue contents and idempotence.
Search engine rich-result appearance is not guaranteed. External validator
acceptance is separate from these local consistency checks.
