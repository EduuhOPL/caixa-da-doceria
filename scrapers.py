import requests
from bs4 import BeautifulSoup
import time
import random
from utils import logger, ML_AFFILIATE_ID, init_db

CATEGORIES = {
    'casa': 'casa',
    'moda': 'moda',
    'eletronicos': 'eletronicos'
}

def scrape_ml(category, num_products=5):
    try:
        url = f'https://lista.mercadolivre.com.br/{CATEGORIES[category]}#D[A:{CATEGORIES[category]}]'
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        response = requests.get(url, headers=headers)
        soup = BeautifulSoup(response.content, 'html.parser')
        products = []
        items = soup.find_all('div', {'class': 'ui-search-result__content'})[:num_products]
        for item in items:
            title_elem = item.find('h2', {'class': 'ui-search-item__title'})
            price_elem = item.find('span', {'class': 'andes-money-amount__fraction'})
            link_elem = item.find('a', {'class': 'ui-search-link'})
            img_elem = item.find('img', {'class': 'ui-search-result-image__element'})
            if title_elem and price_elem and link_elem:
                title = title_elem.text.strip()
                price_str = price_elem.text.strip().replace(',', '.')
                price = float(price_str) if price_str else 0
                link = 'https://www.mercadolivre.com.br' + link_elem['href']
                aff_link = link + f'?affiliate_id={ML_AFFILIATE_ID}'
                img_url = img_elem['data-src'] if img_elem and img_elem.get('data-src') else ''
                products.append({'category': category, 'title': title, 'price': price, 'image_url': img_url, 'link': link, 'aff_link': aff_link})
        # Save to DB
        conn = sqlite3.connect('products.db')
        c = conn.cursor()
        for p in products:
            c.execute('INSERT INTO products (category, title, price, image_url, link, aff_link) VALUES (?, ?, ?, ?, ?, ?)',
                      (p['category'], p['title'], p['price'], p['image_url'], p['link'], p['aff_link']))
        conn.commit()
        conn.close()
        logger.info(f'Scraped {len(products)} products from {category}')
        return products
    except Exception as e:
        logger.error(f'Error scraping {category}: {e}')
        return []
