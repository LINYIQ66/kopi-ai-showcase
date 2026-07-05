import sqlite3, json, os, re, time, urllib.request, urllib.parse
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__, static_folder='.')
CORS(app)
DB = os.path.join(os.path.dirname(__file__), 'data.db')
MCP_URL = 'http://127.0.0.1:8940/messages/'
MCP_KEY = os.getenv('MCP_API_KEY', 'your-mcp-key')
MIMO_URL = 'https://kopiaiagent.com/v1'
MIMO_KEY = os.getenv('KOPI_API_KEY', 'your-kopi-api-key')
KOPI_URL = MIMO_URL
KOPI_KEY = MIMO_KEY
PEXELS_KEY = None
for line in open(os.path.expanduser('~/.hermes/.env')):
    if line.startswith('PEXELS_API_KEY='):
        PEXELS_KEY = line.strip().split('=',1)[1].strip('"').strip("'")

def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tab TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '新对话',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conv_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            extra TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (conv_id) REFERENCES conversations(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conv_id);
        CREATE INDEX IF NOT EXISTS idx_conv_tab ON conversations(tab);
    ''')
    conn.commit(); conn.close()
init_db()

def mcp_call(tool, args):
    payload = json.dumps({"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":tool,"arguments":args}}).encode()
    req = urllib.request.Request(MCP_URL, data=payload, headers={"Authorization":f"Bearer {MCP_KEY}","Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())

@app.route('/')
def index():
    return send_from_directory('.', 'index.html')
@app.route('/<path:path>')
def static_files(path):
    if path.startswith('api/'):
        from flask import abort
        abort(404)
    return send_from_directory('.', path)

# Conversations
@app.route('/api/conversations', methods=['GET'])
def list_conversations():
    tab = request.args.get('tab', 'chat')
    conn = get_db()
    rows = conn.execute('SELECT c.*, COUNT(m.id) as msg_count FROM conversations c LEFT JOIN messages m ON m.conv_id=c.id WHERE c.tab=? GROUP BY c.id ORDER BY c.updated_at DESC', (tab,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/conversations', methods=['POST'])
def create_conversation():
    data = request.json or {}
    conn = get_db()
    cur = conn.execute('INSERT INTO conversations (tab,title) VALUES (?,?)', (data.get('tab','chat'), data.get('title','新对话')))
    conn.commit(); cid = cur.lastrowid
    row = conn.execute('SELECT * FROM conversations WHERE id=?', (cid,)).fetchone()
    conn.close()
    return jsonify(dict(row)), 201

@app.route('/api/conversations/<int:cid>', methods=['PATCH'])
def update_conversation(cid):
    data = request.json or {}
    conn = get_db()
    if 'title' in data:
        conn.execute('UPDATE conversations SET title=?,updated_at=CURRENT_TIMESTAMP WHERE id=?', (data['title'], cid))
        conn.commit()
    row = conn.execute('SELECT * FROM conversations WHERE id=?', (cid,)).fetchone()
    conn.close()
    return jsonify(dict(row)) if row else ('', 404)

@app.route('/api/conversations/<int:cid>', methods=['DELETE'])
def delete_conversation(cid):
    conn = get_db()
    conn.execute('DELETE FROM messages WHERE conv_id=?', (cid,))
    conn.execute('DELETE FROM conversations WHERE id=?', (cid,))
    conn.commit(); conn.close()
    return jsonify({'ok': True})

@app.route('/api/conversations/<int:cid>/messages', methods=['GET'])
def list_messages(cid):
    conn = get_db()
    rows = conn.execute('SELECT * FROM messages WHERE conv_id=? ORDER BY id', (cid,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route('/api/conversations/<int:cid>/messages', methods=['POST'])
def add_message(cid):
    data = request.json or {}
    conn = get_db()
    conn.execute('INSERT INTO messages (conv_id,role,content,extra) VALUES (?,?,?,?)',
        (cid, data.get('role','user'), data.get('content',''), data.get('extra')))
    conn.execute('UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (cid,))
    conn.commit(); conn.close()
    return jsonify({'ok': True}), 201

# Image Generate (MCP KOPI)
@app.route('/api/image/generate', methods=['POST'])
def image_generate():
    data = request.json or {}
    prompt = data.get('prompt', '')
    n = min(int(data.get('n', 1)), 4)
    size = data.get('size', '1024x1024')
    try:
        result = mcp_call('kopi_image', {'prompt': prompt, 'n': n, 'size': size})
        content = result.get('result', {}).get('content', [])
        urls = []
        for item in content:
            text = item.get('text', '')
            for m in re.finditer(r'\((https?://[^)]+\.(?:jpeg|jpg|png|webp)[^)]*)\)', text):
                urls.append(m.group(1))
        return jsonify({'ok': True, 'urls': urls})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

# Prompt Enhance (MIMO)
@app.route('/api/image/enhance', methods=['POST'])
def image_enhance():
    data = request.json or {}
    prompt = data.get('prompt', '')
    try:
        sys_msg = "You are a professional image prompt engineer. Enhance the brief description into a detailed English prompt. Output ONLY the enhanced prompt, keep under 150 words. Include: subject, details, lighting, style, mood."
        result = json.loads(urllib.request.urlopen(
            urllib.request.Request(f'{MIMO_URL}/chat/completions', 
                data=json.dumps({"model":"kopi-grok","messages":[{"role":"system","content":sys_msg},{"role":"user","content":prompt}],"max_tokens":300}).encode(),
                headers={"Authorization":f"Bearer {MIMO_KEY}","Content-Type":"application/json"}), timeout=30).read())
        enhanced = result['choices'][0]['message']['content']
        return jsonify({'ok': True, 'enhanced': enhanced})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

# Image Analyze (KOPI API Vision)
@app.route('/api/image/analyze', methods=['POST'])
def image_analyze():
    data = request.json or {}
    image_url = data.get('image_url', '')
    prompt = data.get('prompt', 'Describe this image')
    try:
        payload = json.dumps({
            "model": "kopi-nemotron",
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": image_url}}
            ]}],
            "max_tokens": 1000
        }).encode()
        req = urllib.request.Request(KOPI_URL+'/chat/completions', data=payload,
            headers={"Authorization": f"Bearer {KOPI_KEY}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
        text = d['choices'][0]['message'].get('content', '') or d['choices'][0]['message'].get('reasoning_content', '')
        return jsonify({'ok': True, 'analysis': text})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

# Video Search (Pexels)
@app.route('/api/video/search', methods=['POST'])
def video_search():
    data = request.json or {}
    query = data.get('query', '')
    per_page = min(int(data.get('per_page', 6)), 15)
    page = int(data.get('page', 1))
    if not PEXELS_KEY:
        return jsonify({'ok': False, 'error': 'No Pexels key'}), 500
    try:
        url = f'https://api.pexels.com/v1/videos/search?query={urllib.parse.quote(query)}&per_page={per_page}&page={page}'
        req = urllib.request.Request(url, headers={'Authorization': PEXELS_KEY, 'User-Agent': 'KOPI-AI'})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read())
        videos = []
        for v in d.get('videos', []):
            best = None
            for vf in v.get('video_files', []):
                if vf.get('file_type') == 'video/mp4':
                    if not best or (vf.get('width',0) <= 1280 and vf.get('width',0) > best.get('width',0)):
                        best = vf
            if not best and v.get('video_files'): best = v['video_files'][0]
            if best:
                videos.append({'id':v['id'],'duration':v.get('duration',0),'width':v.get('width',0),'height':v.get('height',0),'thumbnail':v.get('image',''),'video_url':best['link'],'quality':f"{best.get('width',0)}x{best.get('height',0)}"})
        return jsonify({'ok': True, 'videos': videos, 'total': d.get('total_results', 0)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

# Chat (KOPI API)
@app.route('/api/chat', methods=['POST'])
def chat():
    data = request.json or {}
    messages = data.get('messages', [])
    model = data.get('model', 'kopi-grok')
    stream = data.get('stream', False)
    if stream:
        def generate():
            body = json.dumps({"model":model,"messages":messages,"stream":True,"max_tokens":4096}).encode()
            try:
                req = urllib.request.Request(f'{MIMO_URL}/chat/completions', data=body,
                    headers={"Authorization":f"Bearer {MIMO_KEY}","Content-Type":"application/json"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    buffer = ""
                    while True:
                        chunk = r.read(4096)
                        if not chunk: break
                        buffer += chunk.decode()
                        while '\n' in buffer:
                            line, buffer = buffer.split('\n', 1)
                            line = line.strip()
                            if line.startswith('data: ') and line != 'data: [DONE]':
                                try:
                                    d = json.loads(line[6:])
                                    delta = d.get('choices',[{}])[0].get('delta',{})
                                    text = delta.get('content','') or delta.get('reasoning_content','')
                                    if text: yield f"data: {json.dumps({'content':text})}\n\n"
                                except: pass
                yield "data: [DONE]\n\n"
            except Exception as e:
                yield f"data: {json.dumps({'error':str(e)})}\n\n"
        return app.response_class(generate(), mimetype='text/event-stream')
    try:
        body = json.dumps({"model":model,"messages":messages,"max_tokens":4096}).encode()
        req = urllib.request.Request(f'{MIMO_URL}/chat/completions', data=body,
            headers={"Authorization":f"Bearer {MIMO_KEY}","Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            d = json.loads(r.read())
        msg = d['choices'][0]['message']
        content = msg.get('content','') or msg.get('reasoning_content','')
        return jsonify({'ok': True, 'content': content})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

# Real-time Stock Quote
@app.route('/api/stock/quote', methods=['GET'])
def stock_quote():
    symbol = request.args.get('symbol', '').upper().strip()
    if not symbol:
        return jsonify({'ok': False, 'error': 'Symbol required'}), 400
    try:
        url = f'https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval=1d&range=1mo'
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read())
        result = d.get('chart', {}).get('result', [{}])[0]
        meta = result.get('meta', {})
        quotes = result.get('indicators', {}).get('quote', [{}])[0]
        closes = quotes.get('close', [])
        prev_close = meta.get('chartPreviousClose') or (closes[-2] if len(closes) > 1 else None)
        price = meta.get('regularMarketPrice') or (closes[-1] if closes else None)
        change = None
        change_pct = None
        if price and prev_close:
            change = round(price - prev_close, 2)
            change_pct = round(change / prev_close * 100, 2)
        return jsonify({
            'ok': True,
            'symbol': symbol,
            'price': price,
            'change': change,
            'change_pct': change_pct,
            'name': meta.get('shortName', symbol),
            'currency': meta.get('currency', 'USD'),
            'prev_close': prev_close,
            'high': quotes.get('high', [None])[-1] if quotes.get('high') else None,
            'low': quotes.get('low', [None])[-1] if quotes.get('low') else None,
            'volume': quotes.get('volume', [None])[-1] if quotes.get('volume') else None
        })
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

# Photo Search (Pexels)
@app.route('/api/photo/search', methods=['POST'])
def photo_search():
    data = request.json or {}
    query = data.get('query', '')
    per_page = min(int(data.get('per_page', 12)), 30)
    page = int(data.get('page', 1))
    if not PEXELS_KEY:
        return jsonify({'ok': False, 'error': 'No Pexels key'}), 500
    try:
        url = f'https://api.pexels.com/v1/search?query={urllib.parse.quote(query)}&per_page={per_page}&page={page}'
        req = urllib.request.Request(url, headers={'Authorization': PEXELS_KEY, 'User-Agent': 'KOPI-AI'})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read())
        photos = [{'id':p['id'],'url':p['src']['large'],'thumb':p['src']['medium'],'small':p['src']['small'],'alt':p.get('alt',''),'width':p.get('width',0),'height':p.get('height',0)} for p in d.get('photos',[])]
        return jsonify({'ok': True, 'photos': photos, 'total': d.get('total_results', 0)})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)}), 500

# KOPI3 — Three Models Concurrent
KOPI3_URL = 'https://kopiaiagent.com/v2/kopi3'
@app.route('/api/kopi3', methods=['POST'])
def kopi3():
    data = request.json or {}
    messages = data.get('messages', [])
    if not messages:
        return jsonify({'ok': False, 'error': 'No messages'}), 400
    try:
        payload = json.dumps({'messages': messages}).encode()
        req = urllib.request.Request(KOPI3_URL, data=payload,
            headers={"Authorization": f"Bearer {KOPI_KEY}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
        results = []
        for m in d.get('models', []):
            resp = m.get('response', {})
            content = ''
            if isinstance(resp, dict):
                choices = resp.get('choices', [])
                if choices:
                    content = choices[0].get('message', {}).get('content', '')
            results.append({
                'name': m.get('name'),
                'upstream': m.get('upstream'),
                'model': m.get('model'),
                'latency_ms': m.get('latency_ms'),
                'content': content,
                'error': m.get('error')
            })
        return jsonify({'ok': True, 'object': 'kopi3', 'models': results})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500

# TTS (edge-tts)
@app.route('/api/tts', methods=['POST'])
def tts():
    data = request.json or {}
    text = data.get('text', '').strip()
    voice = data.get('voice', 'en-US-GuyNeural')
    if not text:
        return jsonify({'ok': False, 'error': 'No text'}), 400
    try:
        import subprocess, tempfile, base64
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
            tmpfile = f.name
        result = subprocess.run(
            ['edge-tts', '--voice', voice, '--text', text, '--write-media', tmpfile],
            capture_output=True, timeout=30)
        if result.returncode != 0:
            return jsonify({'ok': False, 'error': result.stderr.decode()[:200]}), 500
        with open(tmpfile, 'rb') as f:
            audio_b64 = base64.b64encode(f.read()).decode()
        os.unlink(tmpfile)
        size_kb = len(audio_b64) * 3 / 4 / 1024
        return jsonify({'ok': True, 'url': f'data:audio/mp3;base64,{audio_b64}', 'size': f'{size_kb:.1f}KB'})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


# Web Search (DuckDuckGo Instant Answer + HTML scrape)
@app.route('/api/web/search', methods=['POST'])
def web_search():
    import re as _re
    data = request.json or {}
    query = data.get('query', '').strip()
    if not query:
        return jsonify({'ok': False, 'error': 'No query'}), 400
    try:
        results = []
        # 1. DuckDuckGo Instant Answer API
        ddg_url = f'https://api.duckduckgo.com/?q={urllib.parse.quote(query)}&format=json&no_html=1&skip_disambig=1'
        req = urllib.request.Request(ddg_url, headers={'User-Agent': 'KOPI-AI/1.0'})
        with urllib.request.urlopen(req, timeout=8) as r:
            ddg = json.loads(r.read())
        # Abstract
        if ddg.get('AbstractText'):
            results.append({
                'title': ddg.get('Heading', query),
                'snippet': ddg['AbstractText'][:500],
                'url': ddg.get('AbstractURL', ''),
                'source': 'DuckDuckGo'
            })
        # Related topics
        for topic in (ddg.get('RelatedTopics') or [])[:5]:
            if isinstance(topic, dict) and topic.get('Text'):
                results.append({
                    'title': topic.get('Text', '')[:80],
                    'snippet': topic.get('Text', '')[:300],
                    'url': topic.get('FirstURL', ''),
                    'source': 'DuckDuckGo'
                })
        # 2. DuckDuckGo HTML Lite (lite.duckduckgo.com) for more results
        try:
            lite_url = f'https://lite.duckduckgo.com/lite/?q={urllib.parse.quote(query)}&kl=us-en'
            req2 = urllib.request.Request(lite_url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
            with urllib.request.urlopen(req2, timeout=8) as r2:
                html = r2.read().decode('utf-8', errors='ignore')
            # Parse result links from lite DDG HTML
            for m in _re.finditer(r'<a[^>]+href="(https?://[^"]+)"[^>]*class="result-link"[^>]*>([^<]+)</a>', html):
                url, title = m.group(1), _re.sub(r'<[^>]+>', '', m.group(2)).strip()
                if url and title and not url.startswith('https://duckduckgo.com'):
                    results.append({'title': title[:100], 'snippet': '', 'url': url, 'source': 'DuckDuckGo Lite'})
                    if len(results) >= 10:
                        break
        except:
            pass
        return jsonify({'ok': True, 'results': results[:10], 'query': query})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500

# Chat with Web Search (Google News RSS + Wikipedia + DuckDuckGo)
@app.route('/api/chat/web', methods=['POST'])
def chat_with_web():
    import re as _re, xml.etree.ElementTree as _ET
    data = request.json or {}
    messages = data.get('messages', [])
    user_msg = ''
    for m in reversed(messages):
        if m.get('role') == 'user':
            user_msg = m.get('content', '')
            break
    if not user_msg:
        return jsonify({'ok': False, 'error': 'No user message'}), 400

    search_context = ''
    sources = []

    # 1. Google News RSS (best for current events, real-time info)
    try:
        # Extract keywords from user query (strip question words)
        import re as _re2
        keywords = user_msg
        # Remove common question words in CN/EN
        for w in ['最新的','是什么','怎么样','多少','什么是','请问','告诉','帮我','了解','分析',
                   'what','how','why','when','where','who','the','is','are','tell','me','about','latest','news','today']:
            keywords = _re2.sub(w, ' ', keywords, flags=_re2.IGNORECASE)
        keywords = _re2.sub(r'[?？。，！!,.\s]+', ' ', keywords).strip()
        if not keywords or len(keywords) < 2:
            keywords = user_msg[:30]
        
        rss_url = f'https://news.google.com/rss/search?q={urllib.parse.quote(keywords)}&hl=en-US&gl=US&ceid=US:en'
        req = urllib.request.Request(rss_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as r:
            xml_data = r.read()
        # Parse items with regex (avoid namespace issues)
        xml_str = xml_data.decode('utf-8', 'replace')
        items = _re.findall(r'<item>(.*?)</item>', xml_str, _re.S)
        news_items = []
        for item_str in items[:5]:
            title_m = _re.search(r'<title>(.*?)</title>', item_str, _re.S)
            desc_m = _re.search(r'<description>(.*?)</description>', item_str, _re.S)
            src_m = _re.search(r'<source[^>]*>(.*?)</source>', item_str, _re.S)
            title = _re.sub(r'&#\d+;', '', _re.sub(r'<[^>]+>', '', title_m.group(1))).strip() if title_m else ''
            desc = _re.sub(r'&#\d+;', '', _re.sub(r'<[^>]+>', '', desc_m.group(1))).strip() if desc_m else ''
            src = src_m.group(1).strip() if src_m else 'News'
            text = desc if desc and len(desc) > len(title) else title
            if text:
                news_items.append(f'- [{src}] {text[:250]}')
                sources.append(src)
        if news_items:
            search_context += '\n\n[网络搜索结果]\n' + '\n'.join(news_items)
    except Exception:
        pass

    # 2. Wikipedia (good for factual/knowledge queries)
    try:
        # Extract first meaningful word for wiki lookup
        wiki_term = user_msg.split()[0] if ' ' in user_msg else user_msg[:30]
        wiki_term = _re.sub(r'[?？。，！]', '', wiki_term).strip()
        wiki_url = f'https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(wiki_term)}'
        req2 = urllib.request.Request(wiki_url, headers={'User-Agent': 'KOPI-AI/1.0'})
        with urllib.request.urlopen(req2, timeout=5) as r2:
            wiki = json.loads(r2.read())
        if wiki.get('extract') and wiki.get('type') != 'disambiguation':
            search_context += f'\n\n[百科知识]\n{wiki["extract"][:400]}'
            sources.append('Wikipedia')
    except Exception:
        pass

    # 3. DuckDuckGo Instant Answer (fallback)
    try:
        ddg_url = f'https://api.duckduckgo.com/?q={urllib.parse.quote(user_msg[:200])}&format=json&no_html=1&skip_disambig=1'
        req3 = urllib.request.Request(ddg_url, headers={'User-Agent': 'KOPI-AI/1.0'})
        with urllib.request.urlopen(req3, timeout=5) as r3:
            ddg = json.loads(r3.read())
        ddg_snippets = []
        if ddg.get('AbstractText'):
            ddg_snippets.append(ddg['AbstractText'][:300])
        for topic in (ddg.get('RelatedTopics') or [])[:3]:
            if isinstance(topic, dict) and topic.get('Text'):
                ddg_snippets.append(topic['Text'][:200])
        if ddg_snippets:
            search_context += '\n\n[相关信息]\n' + '\n'.join(f'- {s}' for s in ddg_snippets)
            sources.append('DuckDuckGo')
    except Exception:
        pass

    # 4. Inject search context into system message
    if search_context:
        sys_msg = {'role': 'system', 'content': 'You are a helpful AI assistant with web search capability. ' + 
            f'You searched the web and found the following real-time results for the user question. ' +
            f'Use these results to answer. Always cite your sources. ' +
            f'Respond in the same language as the user.{search_context}'}
        messages = [sys_msg] + messages
        has_context = True
    else:
        has_context = False

    # 5. Call LLM
    model = data.get('model', 'kopi-grok')
    try:
        body = json.dumps({"model": model, "messages": messages, "max_tokens": 4096}).encode()
        req4 = urllib.request.Request(f'{MIMO_URL}/chat/completions', data=body,
            headers={"Authorization": f"Bearer {MIMO_KEY}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req4, timeout=120) as r4:
            d = json.loads(r4.read())
        msg = d['choices'][0]['message']
        content = msg.get('content', '') or msg.get('reasoning_content', '')
        return jsonify({
            'ok': True, 
            'content': content, 
            'searched': has_context,
            'sources': list(set(sources))[:5]
        })
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]}), 500


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=8790, debug=False)
