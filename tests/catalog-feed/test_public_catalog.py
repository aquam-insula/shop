"""Load the shop against a mocked public FBM catalogue and check routing, prices, and quotes.

The fixture is synthetic. It is not a copy of the live catalogue.
"""
import json
import os
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
PORT = int(os.environ.get('SHOP_TEST_PORT', '8766'))
BASE = f'http://127.0.0.1:{PORT}/'

MOCK = [
    {
        'productNumber': 'S0001',
        'description': 'Test beach set',
        'brand': 'Island',
        'variant': 'M',
        'material': 'Spandex',
        'storageLocation': '22 B',
        'superCategory': 'Maritime Lifestyle',
        'subCategory': "Women's Beachwear",
        'categoryDisplayOrder': 1,
        'productDisplayOrder': 1,
        'price': 80,
        'imageUrl': '',
        'source': '',
        'supplier': '',
        'stockOnHand': 4,
        'sheetName': 'Secret sheet',
    },
    {
        'productNumber': 'J0001',
        'description': 'Test necklace',
        'brand': 'Island',
        'variant': '',
        'material': 'Sterling Silver',
        'storageLocation': 'B 17',
        'superCategory': 'Maritime Lifestyle',
        'subCategory': 'Necklaces',
        'categoryDisplayOrder': 2,
        'productDisplayOrder': 1,
        'price': 10,
        'imageUrl': '',
        'source': 'stock',
        'supplier': '',
    },
    {
        'productNumber': 'M1001',
        'description': 'Test electrical fitting',
        'brand': 'Aquam',
        'variant': '',
        'material': 'Brass',
        'storageLocation': 'Do not show',
        'superCategory': 'Marine Chandlery',
        'subCategory': 'Electrical',
        'categoryDisplayOrder': 3,
        'productDisplayOrder': 1,
        'price': 67.56,
        'imageUrl': '',
        'source': 'stock',
        'supplier': '',
        'stockOnHand': 12,
        'sheetName': 'Secret sheet',
    },
    {
        'productNumber': 'B4400',
        'description': 'Test winch',
        'brand': 'BLA',
        'variant': '',
        'material': 'Should hide',
        'storageLocation': 'No',
        'superCategory': 'Marine Chandlery',
        'subCategory': 'Anchors & Chains',
        'categoryDisplayOrder': 4,
        'productDisplayOrder': 1,
        'price': 40,
        'imageUrl': '',
        'source': 'bla',
        'supplier': 'BLA',
        'topCategory': 'Anchoring & Mooring',
        'categoryName': 'Anchoring & Mooring',
        'subCategoryName': 'Anchors',
        'productWebSearchImageUrl': '',
    },
    {
        'productNumber': '8800',
        'description': 'Supplier lamp',
        'brand': 'BLA',
        'variant': '',
        'material': '',
        'storageLocation': '',
        'superCategory': 'Marine Chandlery',
        'subCategory': '',
        'categoryDisplayOrder': 5,
        'productDisplayOrder': 1,
        'price': 8,
        'imageUrl': '',
        'source': '',
        'supplier': 'BLA',
        'topCategory': 'Lighting',
        'categoryName': 'Lighting',
        'subCategoryName': 'General Lighting',
    },
    {
        'productNumber': 'X0001',
        'description': 'Hidden internal row',
        'brand': '',
        'variant': '',
        'material': 'Secret',
        'storageLocation': 'Nowhere',
        'superCategory': 'Marine Chandlery',
        'subCategory': 'Electrical',
        'categoryDisplayOrder': 3,
        'productDisplayOrder': 2,
        'price': 1,
        'imageUrl': '',
        'source': 'stock',
        'supplier': '',
    },
]

results = []


def check(name, cond, detail=''):
    results.append((name, bool(cond), detail))
    print(('PASS ' if cond else 'FAIL ') + name + (f'  [{detail}]' if detail and not cond else ''), flush=True)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=REPO, **kwargs)

    def log_message(self, fmt, *args):
        return


def serve():
    httpd = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


def route_shop(context, catalog_status=200, catalog_body=None):
    body = json.dumps(MOCK if catalog_body is None else catalog_body)
    quotes = []

    def stub_gas(route):
        url = route.request.url
        if 'getVatRate' in url:
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({'rate': 0.125}))
        if 'getAiDescription' in url:
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({'text': 'Test description.'}))
        return route.fulfill(status=200, content_type='application/json', body=json.dumps({'productNumbers': []}))

    def stub_fbm(route):
        url = route.request.url
        if 'shop-inhouse-catalog' in url:
            return route.fulfill(status=catalog_status, content_type='application/json', body=body)
        if 'shop-quotation' in url:
            quotes.append({'url': url, 'body': route.request.post_data or ''})
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({'quotationNr': 'TEST'}))
        return route.fulfill(status=200, content_type='application/json', body='{}')

    context.route(re.compile(r'https://script\.google(usercontent)?\.com/.*'), stub_gas)
    context.route(re.compile(r'https://aqiml-search\..*'), stub_gas)
    context.route(re.compile(r'https://fbm\.framesoft\.com/.*'), stub_fbm)
    return quotes


def card_meta(page, code):
    card = page.locator('#productGrid > article').filter(has_text=code).first
    card.wait_for(state='visible', timeout=15000)
    return card.locator('.variant-count').inner_text(), card.locator('.product-price strong').inner_text()


def open_category(page, name):
    card = page.locator('#categoryGrid > article').filter(has_text=name).first
    card.wait_for(state='visible', timeout=15000)
    card.click()
    page.wait_for_timeout(300)


def test_index(browser):
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    quotes = route_shop(context)
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda err: errors.append(str(err)))
    page.goto(BASE + 'index.html?section=lifestyle')
    page.wait_for_function("() => document.getElementById('loadingPanel').classList.contains('hidden')", timeout=20000)
    page.wait_for_function("() => document.querySelectorAll('#categoryGrid > article').length > 0", timeout=20000)
    open_category(page, "Women's Beachwear")
    page.wait_for_function("() => document.querySelectorAll('#productGrid > article').length > 0", timeout=15000)
    meta, price = card_meta(page, 'S0001')
    check('index S product meta is material - storage location', meta == 'M - Spandex - 22 B', meta)
    check('index S product VIP is price x 1.125', price == '90.00', price)
    open_category_from_back = page.locator('#backToCategories')
    open_category_from_back.click()
    page.wait_for_timeout(300)
    open_category(page, 'Necklaces')
    meta, price = card_meta(page, 'J0001')
    check('index J product meta is material - storage location', meta == 'Sterling Silver - B 17', meta)
    check('index J product VIP is price x 1.125', price == '11.25', price)
    page.goto(BASE + 'index.html')
    page.wait_for_function("() => document.querySelectorAll('#categoryGrid > article').length > 1", timeout=20000)
    body_text = page.locator('body').inner_text()
    check('index hides stock quantity and sheet name', 'Secret sheet' not in body_text and 'Do not show' not in body_text, body_text[:200])
    open_category(page, 'Electrical')
    if page.locator('#productGrid > article').count() == 0:
        open_category(page, 'General Electrical')
    meta, price = card_meta(page, 'M1001')
    check('index non S/J meta omits storage location', meta == 'Brass' and 'Do not show' not in meta, meta)
    check('index VIP rounding stays 76.00', price == '76.00', price)
    check('index hides X products', page.locator('#productGrid').inner_text().find('X0001') < 0 and 'Hidden internal' not in page.locator('body').inner_text())
    page.goto(BASE + 'index.html')
    page.wait_for_function("() => document.querySelectorAll('#categoryGrid > article').length > 1", timeout=20000)
    open_category(page, 'Anchoring & Mooring')
    if page.locator('#productGrid > article').count() == 0:
        open_category(page, 'Anchors')
    winch = page.locator('#productGrid > article').filter(has_text='4400').first
    check('index BLA number drops the leading B', winch.count() == 1 and 'B4400' not in winch.inner_text(), winch.inner_text() if winch.count() else 'missing')
    winch.click()
    page.wait_for_function("() => !document.getElementById('productModal').classList.contains('hidden')")
    check('index BLA detail is the BLA range', page.locator('#detailSource').inner_text() == 'BLA range' and page.locator('#detailCode').inner_text() == '4400',
          page.locator('#detailSource').inner_text() + ' ' + page.locator('#detailCode').inner_text())
    page.locator('#detailAdd').click()
    page.locator('#productModal [data-close-modal]').click()
    page.locator('#basketButton').click()
    basket = page.locator('#basketItems').inner_text()
    check('index basket keeps BLA fulfilment label', 'BLA range' in basket, basket)
    page.locator('#reviewQuote').click()
    page.fill('#quoteName', 'Feed Test')
    page.fill('#quoteEmail', 'feed.test@example.com')
    page.locator('#validateQuote').click()
    page.wait_for_function("() => document.getElementById('quoteStatus').textContent.includes('TEST')", timeout=10000)
    check('index quote posts the existing JSON shape to FBM', len(quotes) == 1 and 'shop-quotation' in quotes[0]['url'])
    payload = json.loads(quotes[0]['body'])
    product = payload['products'][0]
    check('index quote payload keeps customer and product fields',
          payload.get('customerName') == 'Feed Test'
          and payload.get('customerEmail') == 'feed.test@example.com'
          and product.get('productNumber') == 'B4400'
          and product.get('quantity') == 1
          and 'price' in product
          and product.get('source') == 'bla',
          payload)
    check('index has no page errors', not errors, errors[:2])
    context.close()


def test_index_failure(browser):
    context = browser.new_context()
    route_shop(context, catalog_status=500, catalog_body={'detail': 'nope'})
    page = context.new_page()
    page.goto(BASE + 'index.html')
    page.wait_for_function("() => !document.getElementById('emptyPanel').classList.contains('hidden')", timeout=20000)
    text = page.locator('#emptyPanel').inner_text()
    count = page.locator('#resultCount').inner_text()
    check('index fetch failure shows the empty error state', 'could not be loaded' in text and count == 'Product feed unavailable', text)
    context.close()


def test_index2(browser):
    context = browser.new_context(viewport={'width': 1280, 'height': 800})
    quotes = route_shop(context)
    page = context.new_page()
    page.goto(BASE + 'Index2.html?section=lifestyle')
    page.wait_for_function("() => document.getElementById('loadingPanel').classList.contains('hidden')", timeout=20000)
    page.wait_for_function("() => document.querySelectorAll('#categoryGrid > article').length > 0", timeout=20000)
    open_category(page, 'Necklaces')
    card = page.locator('#productGrid > article').filter(has_text='J0001').first
    card.wait_for(state='visible', timeout=15000)
    price = card.locator('.product-price strong').inner_text()
    check('Index2 J product VIP is price x 1.125', price == '11.25', price)
    card.click()
    page.wait_for_function("() => !document.getElementById('productModal').classList.contains('hidden')")
    location = page.locator('#detailLocation').inner_text()
    check('Index2 shows S/J location in the product dialog', location == 'Location: B 17', location)
    page.locator('#detailAdd').click()
    page.locator('#productModal [data-close-modal]').click()
    page.locator('#basketButton').click()
    basket = page.locator('#basketItems').inner_text()
    check('Index2 basket shows the S/J location', 'Location: B 17' in basket, basket)
    page.locator('#reviewQuote').click()
    page.fill('#quoteName', 'Feed Test')
    page.fill('#quoteEmail', 'feed.test@example.com')
    page.locator('#validateQuote').click()
    page.wait_for_function("() => document.getElementById('quoteStatus').textContent.includes('TEST')", timeout=10000)
    payload = json.loads(quotes[0]['body']) if quotes else {}
    check('Index2 quote posts the same JSON shape to FBM',
          quotes and 'shop-quotation' in quotes[0]['url']
          and payload.get('customerName') == 'Feed Test'
          and payload['products'][0].get('productNumber') == 'J0001'
          and 'price' in payload['products'][0],
          quotes[0]['url'] if quotes else 'no post')
    context.close()


def test_index2_failure(browser):
    context = browser.new_context()
    route_shop(context, catalog_status=500, catalog_body={'detail': 'nope'})
    page = context.new_page()
    page.goto(BASE + 'Index2.html')
    page.wait_for_function("() => !document.getElementById('emptyPanel').classList.contains('hidden')", timeout=20000)
    text = page.locator('#emptyPanel').inner_text()
    check('Index2 fetch failure shows the empty error state', 'could not be loaded' in text, text)
    context.close()


def main():
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            test_index(browser)
            test_index_failure(browser)
            test_index2(browser)
            test_index2_failure(browser)
            browser.close()
    finally:
        httpd.shutdown()
    failed = [row for row in results if not row[1]]
    print(f'\n{len(results) - len(failed)}/{len(results)} passed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
