import sqlite3
from utils import logger, DB_PATH
from flask import request

def track_click(platform, post_id):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('UPDATE posts SET clicks = clicks + 1 WHERE platform=? AND post_id=?', (platform, post_id))
        conn.commit()
        conn.close()
        logger.info(f'Click tracked for {platform}:{post_id}')
    except Exception as e:
        logger.error(f'Tracking error: {e}')

# Fake conversion
def track_conversion(platform, post_id):
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('INSERT INTO metrics (date, platform, clicks, conversions) VALUES (date(), ?, 0, 1) ON CONFLICT DO NOTHING')
        conn.commit()
        conn.close()
    except Exception as e:
        logger.error(f'Conversion error: {e}')
