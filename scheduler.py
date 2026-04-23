from apscheduler.schedulers.background import BackgroundScheduler
import sqlite3
from scrapers import scrape_ml
from content_generator import generate_post
from social_poster import post_instagram, post_twitter
from utils import logger, init_db, DB_PATH

init_db()
scheduler = BackgroundScheduler()

def job_scrape_and_post():
    for cat in ['casa', 'moda', 'eletronicos']:
        products = scrape_ml(cat)
        for p in products[-1:] :  # Post last one
            post_data = generate_post(p)
            if post_data:
                ig_id = post_instagram(post_data)
                tw_id = post_twitter(post_data)
                conn = sqlite3.connect(DB_PATH)
                c = conn.cursor()
                c.execute('INSERT INTO posts (product_id, platform, post_id) VALUES (last_insert_rowid(), ?, ?)', ('ig', ig_id)) if ig_id else None
                c.execute('INSERT INTO posts (product_id, platform, post_id) VALUES (last_insert_rowid(), ?, ?)', ('twitter', tw_id)) if tw_id else None
                conn.commit()
                conn.close()

scheduler.add_job(job_scrape_and_post, 'interval', hours=24)
scheduler.start()
logger.info('Scheduler started')
