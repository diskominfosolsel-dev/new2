import sqlite3
import json
from datetime import datetime, timedelta

class NewsDatabase:
    def __init__(self, db_path='news_cache.db'):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.cursor = self.conn.cursor()
        self._create_tables()

    def _create_tables(self):
        # Tabel untuk menyimpan artikel yang sudah diambil, dengan hash unik
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                media TEXT,
                link TEXT UNIQUE,
                section TEXT,
                snippet TEXT,
                date TEXT,
                category TEXT,
                region TEXT,
                viral_score INTEGER,
                sentiment TEXT,
                platform TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        # Tabel untuk menyimpan hasil analisis per section
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS analysis (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                section TEXT UNIQUE,
                data TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        self.conn.commit()

    def article_exists(self, link):
        self.cursor.execute("SELECT id FROM articles WHERE link = ?", (link,))
        return self.cursor.fetchone() is not None

    def insert_article(self, article):
        try:
            self.cursor.execute('''
                INSERT INTO articles 
                (title, media, link, section, snippet, date, category, region, viral_score, sentiment, platform)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                article.get('title'),
                article.get('media'),
                article.get('link'),
                article.get('section'),
                article.get('snippet'),
                article.get('date'),
                article.get('category'),
                article.get('region'),
                article.get('viral_score', 0),
                article.get('sentiment'),
                article.get('platform')
            ))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def get_articles_by_section(self, section, limit=50):
        self.cursor.execute('''
            SELECT title, media, link, snippet, date, category, region, viral_score, sentiment, platform
            FROM articles
            WHERE section = ?
            ORDER BY created_at DESC
            LIMIT ?
        ''', (section, limit))
        rows = self.cursor.fetchall()
        articles = []
        for row in rows:
            articles.append({
                'title': row[0],
                'media': row[1],
                'link': row[2],
                'snippet': row[3],
                'date': row[4],
                'category': row[5],
                'region': row[6],
                'viral_score': row[7],
                'sentiment': row[8],
                'platform': row[9]
            })
        return articles

    def save_analysis(self, section, data):
        data_json = json.dumps(data, ensure_ascii=False)
        self.cursor.execute('''
            INSERT INTO analysis (section, data, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(section) DO UPDATE SET data=excluded.data, updated_at=CURRENT_TIMESTAMP
        ''', (section, data_json))
        self.conn.commit()

    def load_analysis(self, section):
        self.cursor.execute("SELECT data, updated_at FROM analysis WHERE section = ?", (section,))
        row = self.cursor.fetchone()
        if row:
            return json.loads(row[0]), row[1]
        return None, None

    def clean_old_articles(self, days=1):
        cutoff = (datetime.now() - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')
        self.cursor.execute("DELETE FROM articles WHERE created_at < ?", (cutoff,))
        self.conn.commit()