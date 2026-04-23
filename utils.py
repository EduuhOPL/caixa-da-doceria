import os
import logging
from dotenv import load_dotenv
import sqlite3

load_dotenv()

# Config logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', handlers=[logging.FileHandler('automation.log'), logging.StreamHandler()])
logger = logging.getLogger(__name__)

# Configs
ML_AFFILIATE_ID = os.getenv('ML_AFFILIATE_ID')
IG_ACCESS_TOKEN = os.getenv('IG_ACCESS_TOKEN')
IG_BUSINESS_ID = os.getenv('IG_BUSINESS_ID')
TWITTER_BEARER_TOKEN = os.getenv('TWITTER_BEARER_TOKEN')
DB_PATH = os.getenv('DATABASE_URL', 'products.db')

# Init DB
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS products
                 (id INTEGER PRIMARY KEY, category TEXT, title TEXT, price REAL, image_url TEXT, link TEXT, aff_link TEXT, scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    c.execute('''CREATE TABLE IF NOT EXISTS posts
                 (id INTEGER PRIMARY KEY, product_id INTEGER, platform TEXT, post_id TEXT, posted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, clicks INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS metrics
                 (id INTEGER PRIMARY KEY, date TEXT, platform TEXT, clicks INTEGER, conversions INTEGER)''')
    conn.commit()
    conn.close()
    logger.info('DB initialized')
