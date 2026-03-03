from flask import Flask, render_template, jsonify, request, abort
from get_news import fetch_indonesia_update, CACHE_DIR, CACHE_DURATION
from datetime import datetime
import time
from pathlib import Path

app = Flask(__name__)

cached_data = None
last_update = None

@app.route('/')
def home():
    global cached_data, last_update
    now = datetime.now()
    if not cached_data or not last_update or (now - last_update).total_seconds() > CACHE_DURATION:
        cached_data = fetch_indonesia_update(force_refresh=True)
        last_update = now

    remaining_seconds = get_remaining_seconds('DALAM_NEGERI')
    return render_template('dashboard.html', data=cached_data, remaining_seconds=remaining_seconds, last_update=last_update)

@app.route('/refresh')
def refresh():
    global cached_data, last_update
    cached_data = fetch_indonesia_update(force_refresh=True)
    last_update = datetime.now()
    return jsonify({"status": "ok", "message": "Data diperbarui"})

@app.route('/share-wa')
def share_wa():
    section = request.args.get('section', '')
    kategori = request.args.get('kategori', '')
    global cached_data
    if not cached_data or section not in cached_data:
        abort(404)
    section_data = cached_data[section]
    if 'kategori' not in section_data or kategori not in section_data['kategori']:
        abort(404)
    detail = section_data['kategori'][kategori]
    fakta = detail.get('fakta', '').replace('\\n', '\n').replace('\n\n', '\n\n')
    analisa = detail.get('analisa', '')
    sources = section_data['metadata'].get('sources', [])
    source_text = "\n".join([f"• {s.get('media','')}" for s in sources[:3]])
    message = f"""📊 *ANALISIS IPOLEKSOSBUDHANKAM*
🏷️ *{kategori}* - {section.replace('_',' ')}

📋 *FAKTA:*
{fakta}

🔍 *ANALISA:*
{analisa}

📰 *SUMBER:*
{source_text}

⏱️ {datetime.now().strftime('%d %b %Y %H:%M')}
🔄 Update setiap 3 jam"""
    import urllib.parse
    encoded = urllib.parse.quote(message)
    wa_link = f"https://wa.me/?text={encoded}"
    return jsonify({"link": wa_link})

def get_remaining_seconds(section):
    from get_news import get_cache_key
    cache_key = get_cache_key(section)
    cache_file = Path(CACHE_DIR) / f"{cache_key}.pkl"
    if cache_file.exists():
        mod_time = cache_file.stat().st_mtime
        elapsed = time.time() - mod_time
        remaining = max(0, CACHE_DURATION - elapsed)
        return int(remaining)
    return CACHE_DURATION

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=4000, debug=False)