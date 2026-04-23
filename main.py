from utils import init_db, logger
from dashboard import app as flask_app
from scheduler import scheduler
import time

if __name__ == '__main__':
    init_db()
    scheduler.start()
    logger.info('Starting Flask dashboard on http://localhost:5000')
    flask_app.run(debug=True)
