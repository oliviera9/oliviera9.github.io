"""Check language pages after running `bundle exec jekyll build`."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from check_calendar import validate_activities
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids, self.links, self.canonical, self.alternates = set(), [], [], {}
        self.language = None
        self.forms, self.fields, self.labels, self.robots = [], {}, set(), []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.forms.append(attrs)
        if tag in ('input', 'select', 'textarea'):
            self.fields[attrs.get('name')] = attrs
        if tag == 'label':
            self.labels.add(attrs.get('for'))
        if tag == 'meta' and attrs.get('name') == 'robots':
            self.robots.append(attrs.get('content', ''))
        if tag == 'html':
            self.language = attrs.get('lang')
        if 'id' in attrs:
            self.ids.add(attrs['id'])
        if tag == 'a':
            self.links.append(attrs.get('href', ''))
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.canonical.append(attrs['href'])
        if tag == 'link' and attrs.get('rel') == 'alternate':
            self.alternates[attrs['hreflang']] = attrs['href']

validate_activities(json.loads((ROOT / '_data/activities.json').read_text()))
calendar_enabled = bool(re.search(r'^calendar_enabled:\s*true\s*$', (ROOT / '_config.yml').read_text(), re.M))
translations = json.loads((ROOT / '_data/translations.json').read_text())
routes = json.loads((ROOT / '_data/routes.json').read_text())
details = json.loads((ROOT / '_data/contact.json').read_text())
assert translations['it'].keys() == translations['en'].keys()
origin = re.search(r'^Sitemap: (.+)/sitemap.xml$', (ROOT / '_site/robots.txt').read_text(), re.M)[1]
expected_urls = set()
titles, descriptions = set(), set()
for language in ('it', 'en'):
    home_html = (ROOT / '_site' / language / 'index.html').read_text()
    thanks_html = (ROOT / '_site' / language / 'thanks/index.html').read_text()
    for page_type in routes:
        route = routes[page_type][language]
        html = (ROOT / '_site' / route.lstrip('/') / 'index.html').read_text()
        page = Page()
        page.feed(html)
        assert page.language == language
        assert page.canonical == [origin + route]
        expected_urls.add(origin + route)
        assert not page.robots
        assert html.count('<h1') == 1
        titles.add(re.search(r'<title>(.*?)</title>', html)[1])
        descriptions.add(re.search(r'<meta name="description" content="([^"]+)"', html)[1])
        schemas = [json.loads(data) for data in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        nodes = {item['@type']: item for item in schemas[0]['@graph']}
        assert nodes['WebPage']['@id'] == origin + route
        assert {'Person', 'WebSite'} <= nodes.keys()
        if page_type != 'home':
            assert nodes['Service']['url'] == origin + route
            assert nodes['BreadcrumbList']['itemListElement'][-1]['item'] == origin + route
            assert f'href="{route}"' in home_html
            assert f'<option value="{page_type}" selected>' in html
            assert '#contact' in page.links
        assert set(page.alternates) == {'it', 'en', 'x-default'}
        assert page.alternates['x-default'] == page.alternates['it']
        for target_language in ('it', 'en'):
            assert page.alternates[target_language] == origin + routes[page_type][target_language]
        assert '{{' not in html and '{%' not in html
        assert 'aria-current="page"' in html
        assert len(page.forms) == 1
        assert page.forms[0]['method'] == 'post'
        assert page.forms[0]['action'] == 'https://formsubmit.co/oliviera9@gmail.com'
        for name in ('name', 'email', 'message'):
            assert 'required' in page.fields[name]
            assert page.fields[name]['id'] in page.labels
        assert page.fields['email']['type'] == 'email'
        assert page.fields['group_size']['min'] == '1'
        assert page.fields['group_size']['step'] == '1'
        assert page.fields['_next']['value'].endswith('/' + language + '/thanks/')
        assert page.fields['language']['value'] == language
        assert page.fields['_honey']['tabindex'] == '-1'
        assert '_captcha' not in page.fields
        for name in ('activity', 'dates', 'group_size'):
            assert page.fields[name]['id'] in page.labels
        # Validate same-site links against the actual destination page, including
        # links from Contacts back to sections of the homepage.
        for href in page.links:
            if href.startswith('/') or href.startswith('#'):
                path, _, fragment = href.partition('#')
                destination = ROOT / '_site' / (path or route).lstrip('/')
                if destination.is_dir():
                    destination = destination / 'index.html'
                assert destination.exists(), href
                if fragment:
                    target = Page()
                    target.feed(destination.read_text())
                    assert fragment in target.ids, href
        if page_type != "home":
            continue
        assert html.count('<article class="experience">') == 5
        for key in ('professional_register_number', 'vat_number', 'pec', 'instagram', 'whatsapp'):
            assert details[key] in html, key
        assert ('calendar' in page.ids) == calendar_enabled
        assert ('calendar-title' in page.ids) == calendar_enabled
        assert 'contact-name' in page.ids
        assert routes['home'][language] + '#contact' in page.links
    legacy_slug = 'contatti' if language == 'it' else 'contact'
    legacy_html = (ROOT / '_site' / language / legacy_slug / 'index.html').read_text()
    legacy = Page()
    legacy.feed(legacy_html)
    assert legacy.canonical[0].endswith(routes['home'][language])
    assert any('noindex' in value for value in legacy.robots)
    assert routes['home'][language] + '#contact' in legacy.links
    assert 'window.location.replace' in legacy_html
    thanks = Page()
    thanks.feed(thanks_html)
    assert thanks.language == language
    assert any('noindex' in value for value in thanks.robots)
    combined_html = home_html + thanks_html
    for key, value in translations[language].items():
        if key.startswith(('not_found', 'calendar_')) or key == 'contact_location' or (key == 'nav_calendar' and not calendar_enabled):
            continue
        assert value in combined_html or value.replace('&', '&amp;') in combined_html, (language, key)

sitemap = ET.parse(ROOT / '_site/sitemap.xml')
ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
locations = [loc.text for loc in sitemap.findall('s:url/s:loc', ns)]
assert set(locations) == expected_urls
assert len(locations) == len(titles) == len(descriptions) == len(routes) * 2
redirect = (ROOT / '_site/index.html').read_text()
assert 'window.location.hash' in redirect and 'window.location.replace' in redirect
print('Italian and English pages, contact details, SEO, links, enquiry forms and sitemap passed.')
