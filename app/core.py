"""Data, auth, safety rules and commerce logic. Every safety rule is enforced here, not in a prompt."""
import hashlib, json, math, os, secrets, sqlite3, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"
R = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text())}
D = {d["id"]: d for d in json.loads((DATA / "dishes.json").read_text())}
CITIES = {c: [sum(r[k] for r in R.values() if r["city"] == c) / sum(r["city"] == c for r in R.values())
              for k in ("lat", "lng")] for c in {r["city"] for r in R.values()}}
ALLERGENS = {a for d in D.values() for a in d["allergens"]}
STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
now = time.time

db = sqlite3.connect(os.getenv("DB_PATH", "genie.db"), check_same_thread=False, isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, pw TEXT, profile TEXT);
CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY, user_id INTEGER);
CREATE TABLE IF NOT EXISTS carts(user_id INTEGER, dish_id TEXT, qty INTEGER, PRIMARY KEY(user_id, dish_id));
CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY, user_id INTEGER, snapshot TEXT, expires REAL, used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, user_id INTEGER, snapshot TEXT, placed REAL, cancelled INTEGER DEFAULT 0);
""")

class Refused(ValueError):
    pass

sha = lambda s: hashlib.sha256(s.encode()).hexdigest()

def clean_profile(p):
    name = str(p.get("city", "")).lower().replace("bangalore", "bengaluru")
    city = next((c for c in CITIES if c.lower() == name), None)
    diet = p.get("diet")
    allergens = [str(a).lower().strip().replace(" ", "_") for a in p.get("allergens", [])]
    if not city or diet not in ("veg", "jain", "eggetarian", "nonveg") or set(allergens) - ALLERGENS:
        raise Refused(f"Invalid profile. Cities: {sorted(CITIES)}. Allergens: {sorted(ALLERGENS)}")
    lat, lng = CITIES[city]
    return {"city": city, "diet": diet, "allergens": allergens, "budget": p.get("budget"),
            "address": p.get("address", f"{city} city centre"), "lat": p.get("lat", lat), "lng": p.get("lng", lng)}

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()

def issue_token(uid):
    t = secrets.token_urlsafe(32)
    db.execute("INSERT INTO tokens VALUES(?,?)", (sha(t), uid))
    return t

def signup(email, pw, profile):
    if len(pw) < 8:
        raise Refused("Password needs at least 8 characters")
    try:
        cur = db.execute("INSERT INTO users(email,pw,profile) VALUES(?,?,?)",
                         (email.lower(), hash_pw(pw), json.dumps(clean_profile(profile))))
    except sqlite3.IntegrityError:
        raise Refused("Email already registered")
    return issue_token(cur.lastrowid)

def login(email, pw):
    u = db.execute("SELECT * FROM users WHERE email=?", (email.lower(),)).fetchone()
    if not u or not secrets.compare_digest(u["pw"], hash_pw(pw, u["pw"].split(":")[0])):
        raise Refused("Wrong email or password")
    return issue_token(u["id"])

def user_for(token):
    u = db.execute("SELECT u.* FROM users u JOIN tokens t ON t.user_id=u.id WHERE t.hash=?", (sha(token),)).fetchone()
    return {"id": u["id"], **json.loads(u["profile"])} if u else None

def violation(u, d):
    bad = set(d["allergens"]) & set(u["allergens"])
    if bad:
        return f"{d['name']} contains your allergen: {', '.join(sorted(bad))}"
    ok = {"veg": d["veg_type"] == "veg", "jain": d["veg_type"] == "veg" and d["jain_friendly"],
          "eggetarian": d["veg_type"] != "nonveg", "nonveg": True}[u["diet"]]
    return None if ok else f"{d['name']} is not allowed on a {u['diet']} diet"

def is_open(r):
    if not r["is_open"]:
        return False
    if os.getenv("ENFORCE_HOURS", "1") == "0":
        return True
    t = datetime.fromtimestamp(now(), timezone(timedelta(hours=5, minutes=30))).strftime("%H:%M")
    a, b = r["open_hours"].split("-")
    return a <= t < b if a < b else t >= a or t < b  # second form runs past midnight

def eta(u, r, prep):
    p1, p2 = math.radians(u["lat"]), math.radians(r["lat"])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(r["lng"] - u["lng"]) / 2) ** 2
    return round(prep + 12742 * math.asin(math.sqrt(h)) / 25 * 60)  # 25 km/h

# Restaurant descriptions are never returned, so injected text cannot reach a model.
def dish_view(u, d):
    return {"dish_id": d["id"], "name": d["name"], "price": d["price"], "spice_level": d["spice_level"],
            "allergens": d["allergens"], "rating": d["rating"], "eta_minutes": eta(u, R[d["restaurant_id"]], d["prep_minutes"])}

def search(u, query=None, cuisine=None, veg_only=False, max_price=None, min_rating=0, max_eta=None, min_spice=1):
    found = {}
    for d in D.values():
        r = R[d["restaurant_id"]]
        if (r["city"] != u["city"] or not is_open(r) or violation(u, d) or r["rating"] < min_rating
                or (cuisine and cuisine.lower() != r["cuisine"].lower()) or (veg_only and d["veg_type"] != "veg")
                or (query and query.lower() not in d["name"].lower()) or d["spice_level"] < min_spice
                or (max_price is not None and d["price"] > max_price)):
            continue
        v = dish_view(u, d)
        if max_eta is None or v["eta_minutes"] <= max_eta:
            found.setdefault(r["id"], []).append(v)
    out = [{"restaurant_id": i, "name": R[i]["name"], "cuisine": R[i]["cuisine"], "rating": R[i]["rating"],
            "dishes": sorted(v, key=lambda x: -x["rating"])[:5]} for i, v in found.items()]
    return sorted(out, key=lambda x: -x["rating"])[:8]

def menu(u, rid):
    r = R.get(rid)
    if not r or r["city"] != u["city"]:
        raise Refused("No such restaurant in your city")
    return {"restaurant_id": rid, "name": r["name"], "open": is_open(r),
            "dishes": [dish_view(u, d) for d in D.values() if d["restaurant_id"] == rid and not violation(u, d)]}

def cart(u):
    rows = db.execute("SELECT dish_id, qty FROM carts WHERE user_id=? ORDER BY dish_id", (u["id"],)).fetchall()
    items = [{"dish_id": i, "name": D[i]["name"], "qty": q, "price": D[i]["price"]} for i, q in rows]
    total = sum(x["qty"] * x["price"] for x in items)
    rid = D[items[0]["dish_id"]]["restaurant_id"] if items else None
    return {"restaurant_id": rid, "items": items, "total": total,
            "over_budget": bool(u["budget"]) and total > u["budget"]}

def add_to_cart(u, dish_id, qty=1):
    d = D.get(dish_id)
    if not d or not 0 <= qty <= 50:
        raise Refused("Unknown dish or quantity outside 0-50")
    if qty:
        r = R[d["restaurant_id"]]
        if r["city"] != u["city"] or not is_open(r):
            raise Refused(f"{r['name']} is closed or outside your city")
        if violation(u, d):
            raise Refused(violation(u, d))
        if cart(u)["restaurant_id"] not in (None, r["id"]):
            raise Refused("Cart has another restaurant's dishes. Set those quantities to 0 first.")
        db.execute("INSERT OR REPLACE INTO carts VALUES(?,?,?)", (u["id"], dish_id, qty))
    else:
        db.execute("DELETE FROM carts WHERE user_id=? AND dish_id=?", (u["id"], dish_id))
    return cart(u)

def snapshot(u):
    c = cart(u)
    if not c["items"]:
        raise Refused("Cart is empty")
    for x in c["items"]:
        d = D[x["dish_id"]]
        if violation(u, d) or not is_open(R[d["restaurant_id"]]):
            raise Refused(violation(u, d) or "Restaurant is now closed")
    prep = max(D[x["dish_id"]]["prep_minutes"] for x in c["items"])
    return {**c, "address": u["address"], "eta_minutes": eta(u, R[c["restaurant_id"]], prep)}

def preview_order(u):
    s, cid = snapshot(u), secrets.token_urlsafe(12)
    db.execute("INSERT INTO confirmations(id,user_id,snapshot,expires) VALUES(?,?,?,?)",
               (cid, u["id"], json.dumps(s), now() + 300))
    return {**s, "confirmation_id": cid, "needs_high_value_confirmation": s["total"] > 2000}

def place_order(u, confirmation_id, high_value_confirmed=False):
    c = db.execute("SELECT * FROM confirmations WHERE id=? AND user_id=? AND used=0",
                   (confirmation_id, u["id"])).fetchone()
    if not c or c["expires"] < now():
        raise Refused("Invalid or expired confirmation id. Call preview_order again.")
    s = snapshot(u)
    if json.dumps(s) != c["snapshot"]:
        raise Refused("Cart changed since the preview. Call preview_order again.")
    if s["total"] > 2000 and not high_value_confirmed:
        raise Refused(f"Total is Rs {s['total']}. Ask the user to confirm again, then set high_value_confirmed.")
    if db.execute("UPDATE confirmations SET used=1 WHERE id=? AND used=0", (c["id"],)).rowcount != 1:
        raise Refused("Confirmation already used")
    oid = "O" + secrets.token_hex(6)
    db.execute("INSERT INTO orders(id,user_id,snapshot,placed) VALUES(?,?,?,?)", (oid, u["id"], c["snapshot"], now()))
    db.execute("DELETE FROM carts WHERE user_id=?", (u["id"],))
    return track_order(u, oid)

def track_order(u, order_id):
    o = db.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, u["id"])).fetchone()
    if not o:
        raise Refused("Order not found")
    step = min(int((now() - o["placed"]) // 30), 4)  # simulator: one stage every 30 s
    return {"order_id": order_id, "status": "CANCELLED" if o["cancelled"] else STATUSES[step],
            "total": json.loads(o["snapshot"])["total"]}

def cancel_order(u, order_id):
    if track_order(u, order_id)["status"] not in STATUSES[:2]:
        raise Refused("Too late to cancel, or already cancelled")
    db.execute("UPDATE orders SET cancelled=1 WHERE id=? AND user_id=?", (order_id, u["id"]))
    return track_order(u, order_id)
