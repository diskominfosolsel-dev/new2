import os
import json
import time
import re
import random
import pickle
import requests
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI
from GoogleNews import GoogleNews
from fake_useragent import UserAgent
from difflib import SequenceMatcher

load_dotenv()
client = OpenAI(api_key=os.environ.get("DEEPSEEK_API_KEY"), base_url="https://api.deepseek.com")

CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(exist_ok=True)
CACHE_DURATION = 10800  # 3 jam

ua = UserAgent()

# ====================== SOCIAVAULT CONFIG ======================
SOCIAVAULT_API_KEY = os.environ.get("SOCIAVAULT_API_KEY")
SOCIAVAULT_BASE_URL = "https://api.sociavault.com/v1/scrape"  # base sesuai contoh

# ====================== FUNGSI BANTU ======================

def get_cache_key(section):
    now = datetime.now()
    hour_block = now.hour // 3
    return f"{now.strftime('%Y%m%d')}_{hour_block}_{section}"

def load_from_cache(cache_key):
    cache_file = CACHE_DIR / f"{cache_key}.pkl"
    if cache_file.exists():
        if time.time() - cache_file.stat().st_mtime < CACHE_DURATION:
            with open(cache_file, 'rb') as f:
                return pickle.load(f)
    return None

def save_to_cache(cache_key, data):
    cache_file = CACHE_DIR / f"{cache_key}.pkl"
    with open(cache_file, 'wb') as f:
        pickle.dump(data, f)

def normalize_title(title):
    title = re.sub(r'[^\w\s]', ' ', title)
    title = re.sub(r'\s+', ' ', title).strip().lower()
    return title

def is_duplicate(title, existing_titles, threshold=0.8):
    norm_title = normalize_title(title)
    for et in existing_titles:
        norm_et = normalize_title(et)
        if SequenceMatcher(None, norm_title, norm_et).ratio() > threshold:
            return True
    return False

def fetch_with_backoff(query, lang='id', region=None, period='1d', max_retries=4):
    base_delay = 8
    for attempt in range(max_retries):
        try:
            time.sleep(random.uniform(3, 6) * (attempt + 0.5))
            googlenews = GoogleNews(lang=lang, region=region, period=period)
            googlenews.search(query)
            results = googlenews.results()
            if results:
                return results
            return []
        except Exception as e:
            if "429" in str(e):
                wait = base_delay * (2 ** attempt) + random.uniform(5, 15)
                print(f"⚠️  Rate limit, tunggu {wait:.0f} dtk (percobaan {attempt+1}/{max_retries})")
                time.sleep(wait)
            else:
                print(f"⚠️  Error: {e}")
                if attempt == max_retries - 1:
                    return []
                time.sleep(base_delay)
    return []

def fetch_concurrently(queries, lang='id', region=None, period='1d', max_per_query=6):
    results = []
    seen_titles = set()
    for i, query in enumerate(queries):
        print(f"  → Query {i+1}/{len(queries)}: {query[:30]}...", end='')
        if i > 0:
            time.sleep(random.uniform(5, 10))
        q_results = fetch_with_backoff(query, lang, region, period)
        new_count = 0
        for r in q_results[:max_per_query]:
            if not is_duplicate(r['title'], seen_titles):
                seen_titles.add(normalize_title(r['title']))
                results.append({
                    'title': r['title'],
                    'media': r['media'],
                    'link': r['link'],
                    'date': r.get('date', ''),
                    'snippet': r.get('desc', '')[:200]
                })
                new_count += 1
        print(f" {len(q_results)} hasil, {new_count} baru")
    return results

# ====================== KOLEKTOR BERITA (SITUS WEB) ======================

def collect_domestic_news():
    queries = [
        "politik indonesia terkini",
        "kebijakan pemerintah terkini",
        "ekonomi indonesia hari ini",
        "sosial budaya indonesia terkini",
        "hankam indonesia terkini",
        "pilkada terkini",
        "isu nasional terkini"
    ]
    articles = fetch_concurrently(queries, lang='id', region='ID', period='2d')
    print(f"✓ Total dalam negeri: {len(articles)} artikel")
    return articles

def collect_international_news():
    queries = [
        "geopolitics international relations",
        "global economy trade war",
        "world news conflict crisis",
        "asean southeast asia news",
        "us china tension",
        "middle east conflict",
        "climate change global",
        "indonesia foreign policy"
    ]
    articles = fetch_concurrently(queries, lang='en', region=None, period='7d')
    for a in articles:
        text = a['title'] + " " + a['snippet']
        a['category'] = categorize_news(text)
        a['region'] = detect_region(text)
    print(f"✓ Total internasional: {len(articles)} artikel")
    return articles

def categorize_news(text):
    text = text.lower()
    if any(k in text for k in ['war','conflict','military','tension']):
        return 'Geopolitik & Keamanan'
    elif any(k in text for k in ['economy','trade','market','inflation']):
        return 'Ekonomi & Perdagangan'
    elif any(k in text for k in ['climate','environment']):
        return 'Lingkungan'
    elif any(k in text for k in ['tech','ai','digital']):
        return 'Teknologi'
    return 'Umum'

def detect_region(text):
    text = text.lower()
    if any(k in text for k in ['china','japan','korea']):
        return 'Asia Timur'
    elif any(k in text for k in ['asean','indonesia','malaysia']):
        return 'Asia Tenggara'
    elif any(k in text for k in ['middle east','israel','iran']):
        return 'Timur Tengah'
    elif any(k in text for k in ['europe','ukraine','russia']):
        return 'Eropa'
    elif any(k in text for k in ['us','usa','america']):
        return 'Amerika'
    return 'Global'

# ====================== KOLEKTOR MEDIA SOSIAL DENGAN SOCIAVAULT ======================
# Berdasarkan contoh: endpoint /v1/scrape/tiktok/profile?handle=...
# Maka kita gunakan base URL https://api.sociavault.com/v1/scrape

class SociaVaultCollector:
    def __init__(self):
        self.api_key = SOCIAVAULT_API_KEY
        self.base_url = SOCIAVAULT_BASE_URL
        self.headers = {
            "X-API-Key": self.api_key  # header sesuai contoh
        }
    
    def _call_api(self, endpoint, params, platform_name):
        if not self.api_key:
            print(f"⚠️  SOCIAVAULT_API_KEY tidak ditemukan, lewati {platform_name}")
            return None
        
        url = f"{self.base_url}{endpoint}"
        try:
            response = requests.get(url, headers=self.headers, params=params, timeout=30)
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            print(f"⚠️  {platform_name}: Gagal - {e}")
            return None

    def get_tiktok_hashtag(self, hashtag='viral', region='ID', limit=4):
        """Ambil video TikTok berdasarkan hashtag"""
        # Asumsi endpoint: /tiktok/hashtag?name=...&count=...
        # (karena profile pakai handle, hashtag mungkin pakai name)
        data = self._call_api(
            endpoint="/tiktok/hashtag",
            params={"name": hashtag, "count": limit},
            platform_name="TikTok"
        )
        if not data:
            return []
        # Asumsi response berisi list di key 'data' atau langsung array
        items = data if isinstance(data, list) else data.get('data', [])
        posts = []
        for item in items:
            posts.append({
                'platform': 'TikTok',
                'title': item.get('desc', '')[:150],
                'media': 'TikTok',
                'link': item.get('video_url', ''),
                'snippet': item.get('desc', ''),
                'engagement': {
                    'views': item.get('play_count', 0),
                    'likes': item.get('digg_count', 0),
                    'comments': item.get('comment_count', 0),
                    'shares': item.get('share_count', 0)
                },
                'author': item.get('author', {}).get('unique_id', 'Unknown'),
                'hashtags': item.get('hashtags', []),
                'timestamp': item.get('create_time', ''),
                'region': 'Nasional' if region == 'ID' else 'Internasional'
            })
        return posts[:limit]

    def get_twitter_search(self, query='indonesia', limit=4):
        """Cari tweet berdasarkan query"""
        data = self._call_api(
            endpoint="/twitter/search",
            params={"query": query, "count": limit},
            platform_name="Twitter"
        )
        if not data:
            return []
        items = data if isinstance(data, list) else data.get('data', [])
        tweets = []
        for item in items:
            tweets.append({
                'platform': 'X',
                'title': item.get('full_text', '')[:100],
                'media': 'X',
                'link': f"https://twitter.com/i/web/status/{item.get('id_str', '')}",
                'snippet': item.get('full_text', ''),
                'engagement': {
                    'likes': item.get('favorite_count', 0),
                    'retweets': item.get('retweet_count', 0),
                    'replies': item.get('reply_count', 0)
                },
                'hashtags': [h.get('text') for h in item.get('entities', {}).get('hashtags', [])],
                'timestamp': item.get('created_at', ''),
                'region': 'Nasional'
            })
        return tweets[:limit]

    def get_instagram_hashtag(self, hashtag='viralindonesia', limit=4):
        """Ambil post Instagram berdasarkan hashtag"""
        data = self._call_api(
            endpoint="/instagram/hashtag",
            params={"name": hashtag, "count": limit},
            platform_name="Instagram"
        )
        if not data:
            return []
        items = data if isinstance(data, list) else data.get('data', [])
        posts = []
        for item in items:
            posts.append({
                'platform': 'Instagram',
                'title': item.get('caption', '')[:150],
                'media': 'Instagram',
                'link': f"https://instagram.com/p/{item.get('shortcode', '')}",
                'snippet': item.get('caption', ''),
                'engagement': {
                    'likes': item.get('like_count', 0),
                    'comments': item.get('comment_count', 0)
                },
                'author': item.get('owner', {}).get('username', 'Unknown'),
                'hashtags': item.get('hashtags', []),
                'timestamp': item.get('taken_at', ''),
                'region': 'Nasional'
            })
        return posts[:limit]

    def get_facebook_page_posts(self, page='komikita', limit=2):
        """Ambil postingan dari halaman Facebook"""
        data = self._call_api(
            endpoint="/facebook/page/posts",
            params={"page": page, "count": limit},
            platform_name=f"Facebook/{page}"
        )
        if not data:
            return []
        items = data if isinstance(data, list) else data.get('data', [])
        posts = []
        for item in items:
            posts.append({
                'platform': 'Facebook',
                'title': item.get('message', '')[:150],
                'media': 'Facebook',
                'link': item.get('url', '#'),
                'snippet': item.get('message', ''),
                'engagement': {
                    'likes': item.get('like_count', 0),
                    'comments': item.get('comment_count', 0),
                    'shares': item.get('share_count', 0)
                },
                'author': item.get('page_name', ''),
                'timestamp': item.get('created_time', ''),
                'region': 'Nasional'
            })
        return posts[:limit]

    async def collect_all_viral(self):
        print("🔥 Mengumpulkan data viral real-time dari SociaVault...")
        # Gunakan hashtag yang relevan
        tiktok = self.get_tiktok_hashtag('viral', 'ID', 4)
        twitter = self.get_twitter_search('indonesia lang:id min_faves:100', 4)
        instagram = self.get_instagram_hashtag('viralindonesia', 4)
        facebook = self.get_facebook_page_posts('komikita', 2)
        tiktok_global = self.get_tiktok_hashtag('trending', 'US', 2)
        all_posts = tiktok + twitter + instagram + facebook + tiktok_global
        if not all_posts:
            print("⚠️ Tidak ada data real-time dari platform manapun.")
            return []
        max_eng = 20000000
        for p in all_posts:
            eng = p.get('engagement', {})
            total = sum(eng.values()) if isinstance(eng, dict) else 0
            p['viral_score'] = round(min(100, (total / max_eng) * 100), 1)
        all_posts.sort(key=lambda x: x.get('viral_score', 0), reverse=True)
        print(f"✓ Total {len(all_posts)} konten viral (SociaVault)")
        return all_posts[:15]

def collect_viral_news():
    import asyncio
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    collector = SociaVaultCollector()
    try:
        return loop.run_until_complete(collector.collect_all_viral())
    finally:
        loop.close()

# ====================== ANALISIS AI ======================
def analyze_ipoleksosbudhankam(articles, section, context):
    json_format = {
        "kategori": {
            "IDEOLOGI": {"fakta": "", "analisa": ""},
            "POLITIK": {"fakta": "", "analisa": ""},
            "EKONOMI": {"fakta": "", "analisa": ""},
            "SOSIAL": {"fakta": "", "analisa": ""},
            "BUDAYA": {"fakta": "", "analisa": ""},
            "HANKAM": {"fakta": "", "analisa": ""}
        }
    }
    articles_text = ""
    sources = []
    for i, a in enumerate(articles[:10], 1):
        articles_text += f"{i}. {a['title']} ({a.get('media','Unknown')})\n"
        if a.get('snippet'):
            articles_text += f"   {a['snippet']}\n"
        if a.get('viral_score'):
            articles_text += f"   🔥 Viral {a['viral_score']}% | {a.get('sentiment','')}\n"
        sources.append({
            'media': a.get('media', a.get('platform','Unknown')),
            'link': a.get('link', '#'),
            'viral_score': a.get('viral_score', 0),
            'timestamp': a.get('timestamp', datetime.now().isoformat()[:10])
        })
    prompt = f"""SEKTOR: {section}
KONTEKS: {context}

DATA BERITA:
{articles_text}

TUGAS ANALISIS IPOLEKSOSBUDHANKAM:
1. Isi FAKTA dengan poin-poin faktual (gunakan format "1. ...\\n\\n2. ...")
2. Isi ANALISA dengan interpretasi mendalam, implikasi strategis
3. Untuk LUAR_NEGERI, kaitkan dengan kepentingan Indonesia
4. Untuk MEDIA_SOSIAL, fokus pada sentimen publik dan dampak viral

Format JSON yang diharapkan:
{json.dumps(json_format, indent=2)}

Hanya balas JSON valid, tanpa teks lain."""
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[
                {"role": "system", "content": "Anda analis intelijen senior Ipoleksosbudhankam."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=3000,
            timeout=90
        )
        raw = response.choices[0].message.content
        match = re.search(r'```json\s*(.*?)\s*```', raw, re.DOTALL)
        if match:
            raw = match.group(1)
        parsed = json.loads(raw)
        parsed['metadata'] = {
            'sources': sources,
            'total_articles': len(articles),
            'analysis_time': datetime.now().isoformat()
        }
        return parsed
    except Exception as e:
        print(f"❌ Error analisis {section}: {e}")
        return {"kategori": {}, "metadata": {"sources": sources, "error": str(e)}}

# ====================== FUNGSI UTAMA ======================

def fetch_indonesia_update(force_refresh=False):
    print("\n" + "="*60)
    print("📡 INTELIJEN UPDATE - IPOLEKSOSBUDHANKAM (SociaVault)")
    print("="*60)
    sections = {
        'DALAM_NEGERI': {
            'collector': collect_domestic_news,
            'context': 'Fokus pada isu nasional Indonesia terkini'
        },
        'LUAR_NEGERI': {
            'collector': collect_international_news,
            'context': 'Fokus pada isu internasional yang berdampak ke Indonesia'
        },
        'MEDIA_SOSIAL': {
            'collector': collect_viral_news,
            'context': 'Fokus pada trending topic viral dan opini publik di media sosial'
        }
    }
    final = {}
    for section_name, config in sections.items():
        cache_key = get_cache_key(section_name)
        cached = load_from_cache(cache_key)
        if cached and not force_refresh:
            print(f"⚡ Cache {section_name} (masih < 3 jam)")
            final[section_name] = cached
        else:
            print(f"\n⏳ Mengumpulkan {section_name}...")
            articles = config['collector']()
            if articles:
                analyzed = analyze_ipoleksosbudhankam(articles, section_name, config['context'])
                final[section_name] = analyzed
                save_to_cache(cache_key, analyzed)
            else:
                print(f"⚠️ Tidak ada artikel untuk {section_name}")
                final[section_name] = {"kategori": {}, "metadata": {"sources": []}}
    final['RINGKASAN'] = generate_summary(final)
    return final

def generate_summary(data):
    summary = {"timestamp": datetime.now().isoformat(), "viral_top": []}
    if 'MEDIA_SOSIAL' in data and 'metadata' in data['MEDIA_SOSIAL']:
        sources = data['MEDIA_SOSIAL']['metadata'].get('sources', [])
        viral_top = sorted(sources, key=lambda x: x.get('viral_score', 0), reverse=True)[:3]
        summary['viral_top'] = viral_top
    return summary