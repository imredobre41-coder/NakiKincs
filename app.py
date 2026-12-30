import os, sqlite3, secrets, csv, io, urllib.request, urllib.parse
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from werkzeug.security import generate_password_hash, check_password_hash

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "napikincs.db")
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-before-deploying-" + secrets.token_hex(16))
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")
ADSENSE_CLIENT = os.environ.get("ADSENSE_CLIENT", "")
ADSENSE_SLOT = os.environ.get("ADSENSE_SLOT", "")

TEXTS = {
 "hu": {"tagline":"Jó ajánlatok, egy helyen.","search":"Termék keresése…","all":"Minden ajánlat","latest":"Legújabb ajánlatok","category":"Kategória","price":"Ár","visit":"Ajánlat megnyitása","noitems":"Még nincsenek ajánlatok. Nézz vissza később!","admin":"Admin","login":"Belépés","logout":"Kilépés","dashboard":"Vezérlőpult","add":"Termék hozzáadása","title":"Termék neve","description":"Leírás","url":"Termék / partnerlink URL","image":"Kép URL","currency":"Pénznem","save":"Mentés","feed":"CSV feed URL","import":"Feed importálása","feedhelp":"A feednek CSV formátumúnak kell lennie, ezekkel az oszlopokkal: title, description, price, currency, category, image_url, product_url.","language":"Nyelv"},
 "ro": {"tagline":"Oferte bune, într-un singur loc.","search":"Caută produse…","all":"Toate ofertele","latest":"Oferte recente","category":"Categorie","price":"Preț","visit":"Vezi oferta","noitems":"Nu există încă oferte. Revino mai târziu!","admin":"Admin","login":"Autentificare","logout":"Deconectare","dashboard":"Panou de control","add":"Adaugă produs","title":"Numele produsului","description":"Descriere","url":"URL produs / afiliere","image":"URL imagine","currency":"Monedă","save":"Salvează","feed":"URL feed CSV","import":"Importă feed","feedhelp":"Feed-ul trebuie să fie CSV cu coloanele: title, description, price, currency, category, image_url, product_url.","language":"Limbă"},
 "en": {"tagline":"Great deals, all in one place.","search":"Search products…","all":"All deals","latest":"Latest deals","category":"Category","price":"Price","visit":"View deal","noitems":"No offers yet. Please check back soon!","admin":"Admin","login":"Log in","logout":"Log out","dashboard":"Dashboard","add":"Add product","title":"Product title","description":"Description","url":"Product / affiliate URL","image":"Image URL","currency":"Currency","save":"Save","feed":"CSV feed URL","import":"Import feed","feedhelp":"Feed must be CSV with columns: title, description, price, currency, category, image_url, product_url.","language":"Language"}
}

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT DEFAULT '',
            price TEXT DEFAULT '', currency TEXT DEFAULT 'RON', category TEXT DEFAULT '',
            image_url TEXT DEFAULT '', product_url TEXT NOT NULL, lang TEXT DEFAULT 'all',
            active INTEGER DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(product_url))""")

init_db()

def get_lang():
    lang = request.args.get("lang") or session.get("lang") or "hu"
    if lang not in TEXTS: lang = "hu"
    session["lang"] = lang
    return lang

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin"): return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def ad_block():
    if ADSENSE_CLIENT and ADSENSE_SLOT:
        return f'<ins class="adsbygoogle" style="display:block" data-ad-client="{ADSENSE_CLIENT}" data-ad-slot="{ADSENSE_SLOT}" data-ad-format="auto" data-full-width-responsive="true"></ins><script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script>'
    return '<div class="ad-placeholder">Reklámhely – a hirdetési fiók jóváhagyása után aktiválható</div>'

@app.context_processor
def inject():
    lang = get_lang()
    return {"t": TEXTS[lang], "lang": lang, "is_admin": bool(session.get("admin")),
            "ad_client": ADSENSE_CLIENT, "ad_html": ad_block()}

@app.route("/")
def home():
    q = request.args.get("q","").strip()
    category = request.args.get("category","").strip()
    sql = "SELECT * FROM products WHERE active=1"
    params=[]
    if q:
        sql += " AND (title LIKE ? OR description LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    if category:
        sql += " AND category=?"; params.append(category)
    sql += " ORDER BY datetime(created_at) DESC"
    with db() as c:
        products = c.execute(sql, params).fetchall()
        categories = [r["category"] for r in c.execute("SELECT DISTINCT category FROM products WHERE active=1 AND category<>'' ORDER BY category")]
    return render_template("home.html", products=products, categories=categories, q=q, selected_category=category)

@app.route("/deal/<int:product_id>")
def deal(product_id):
    with db() as c:
        p = c.execute("SELECT * FROM products WHERE id=? AND active=1",(product_id,)).fetchone()
    if not p: abort(404)
    return render_template("deal.html", p=p)

@app.route("/language/<lang>")
def language(lang):
    if lang not in TEXTS: abort(404)
    session["lang"]=lang
    return redirect(request.referrer or url_for("home"))

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        password=request.form.get("password","")
        if ADMIN_PASSWORD_HASH and request.form.get("username")==ADMIN_USER and check_password_hash(ADMIN_PASSWORD_HASH,password):
            session["admin"]=True
            return redirect(url_for("dashboard"))
        flash("Belépés sikertelen. Ellenőrizd a beállításokat.")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def dashboard():
    with db() as c:
        products=c.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("admin.html", products=products)

@app.route("/admin/add", methods=["POST"])
@admin_required
def add_product():
    data=[request.form.get(k,"").strip() for k in ("title","description","price","currency","category","image_url","product_url")]
    if not data[0] or not data[6]:
        flash("A terméknév és a terméklink kötelező.")
    else:
        try:
            with db() as c:
                c.execute("INSERT OR REPLACE INTO products(title,description,price,currency,category,image_url,product_url) VALUES(?,?,?,?,?,?,?)",data)
            flash("Termék elmentve.")
        except Exception as e: flash("Nem sikerült menteni: " + str(e))
    return redirect(url_for("dashboard"))

@app.route("/admin/toggle/<int:product_id>", methods=["POST"])
@admin_required
def toggle_product(product_id):
    with db() as c:
        c.execute("UPDATE products SET active=1-active WHERE id=?",(product_id,))
    return redirect(url_for("dashboard"))

@app.route("/admin/import", methods=["POST"])
@admin_required
def import_feed():
    feed_url=request.form.get("feed_url","").strip()
    try:
        parsed=urllib.parse.urlparse(feed_url)
        if parsed.scheme not in ("https","http"): raise ValueError("Feed URL trebuie să înceapă cu http(s).")
        req=urllib.request.Request(feed_url, headers={"User-Agent":"NapiKincsFeedImporter/1.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw=resp.read(5_000_000).decode("utf-8-sig")
        reader=csv.DictReader(io.StringIO(raw))
        required={"title","product_url"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)): raise ValueError("CSV missing required columns: title, product_url")
        count=0
        with db() as c:
            for row in reader:
                title=(row.get("title") or "").strip()
                product_url=(row.get("product_url") or "").strip()
                if not title or not product_url: continue
                c.execute("""INSERT INTO products(title,description,price,currency,category,image_url,product_url)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(product_url) DO UPDATE SET title=excluded.title,
                description=excluded.description,price=excluded.price,currency=excluded.currency,
                category=excluded.category,image_url=excluded.image_url""",
                (title,row.get("description",""),row.get("price",""),row.get("currency","RON"),
                 row.get("category",""),row.get("image_url",""),product_url))
                count+=1
        flash(f"{count} produse importate / {count} termék importálva.")
    except Exception as e:
        flash("Feed import hiba: "+str(e))
    return redirect(url_for("dashboard"))

@app.route("/privacy")
def privacy(): return render_template("privacy.html")

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT","5000")), debug=False)

@app.route("/hirdetes-feladas", methods=["GET", "POST"])
def hirdetes_feladas():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        price = request.form.get("price", "").strip()
        currency = request.form.get("currency", "RON").strip()
        category = request.form.get("category", "").strip()
        condition = request.form.get("condition", "").strip()
        image_url = request.form.get("image_url", "").strip()

        if not title or not category or condition not in ("Új", "Használt"):
            return "A terméknév, kategória és állapot kötelező!", 400

        description = "Állapot: " + condition + "\n" + description
        product_url = "free-listing-" + secrets.token_urlsafe(16)

        with db() as c:
            c.execute("""
                INSERT INTO products
                (title, description, price, currency, category,
                 image_url, product_url, lang, active)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'all', 1)
            """, (title, description, price, currency, category,
                  image_url, product_url))

        flash("A hirdetésed ingyenesen felkerült!")
        return redirect(url_for("home"))

    return """
    <h1>Ingyenes hirdetésfeladás</h1>
    <form method="POST">
      <p>Termék neve:</p>
      <input name="title" required>
      <p>Leírás:</p>
      <textarea name="description"></textarea>
      <p>Ár:</p>
      <input name="price">
      <select name="currency">
        <option>RON</option>
        <option>EUR</option>
        <option>HUF</option>
        <option>PLN</option>
      </select>
      <p>Kategória:</p>
      <input name="category" required>
      <p>Állapot:</p>
      <select name="condition" required>
        <option value="Új">Új</option>
        <option value="Használt">Használt</option>
      </select>
      <p>Kép URL (nem kötelező):</p>
      <input name="image_url">
      <p><button type="submit">Ingyenes hirdetés feladása</button></p>
    </form>
    <a href="/">Vissza a főoldalra</a>
    """
