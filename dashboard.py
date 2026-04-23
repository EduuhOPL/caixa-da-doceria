from flask import Flask, render_template_string, jsonify
from utils import init_db, logger, DB_PATH
import sqlite3
app = Flask(__name__)

HTML_TEMPLATE = '''
<!DOCTYPE html>
<html><body>
<h1>Dashboard ML Afiliados</h1>
<div id="metrics"></div>
<script>
fetch('/api/metrics').then(r=>r.json()).then(data=>{
  document.getElementById('metrics').innerHTML = JSON.stringify(data, null, 2);
});
</script>
</body></html>
'''

@app.route('/')
def dashboard():
    return render_template_string(HTML_TEMPLATE)

@app.route('/api/metrics')
def metrics():
    try:
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('SELECT * FROM products LIMIT 10')
        products = c.fetchall()
        c.execute('SELECT platform, SUM(clicks) as total_clicks FROM posts GROUP BY platform')
        clicks = c.fetchall()
        c.execute('SELECT * FROM metrics')
        convs = c.fetchall()
        conn.close()
        return jsonify({'products': products, 'clicks': clicks, 'conversions': convs})
    except Exception as e:
        logger.error(f'Dashboard error: {e}')
        return jsonify({'error': str(e)})

if __name__ == '__main__':
    init_db()
    app.run(debug=True, port=5000)
