import os
import re
import sqlite3
import uuid
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from cities import CITY_NAMES, POLISH_CITIES, haversine_km

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "database.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-prod")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


def get_db():
    """Zwraca połączenie z bazą SQLite dla bieżącego żądania."""
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    """Zamyka połączenie z bazą po zakończeniu żądania."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Tworzy tabele i dodaje dane startowe, jeśli baza jeszcze nie istnieje."""
    if os.path.exists(DATABASE):
        return

    conn = sqlite3.connect(DATABASE)
    conn.execute("PRAGMA foreign_keys = ON")

    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())

    # Dane startowe: kategorie
    categories = ["Korepetycje", "Naprawy", "Oddam za darmo", "Inne"]
    for name in categories:
        conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))

    # Dane startowe: użytkownicy testowi
    conn.execute(
        "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, ?)",
        ("user", "user@example.com", generate_password_hash("user123"), "user"),
    )
    conn.execute(
        "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, ?)",
        ("moderator", "moderator@example.com", generate_password_hash("mod123"), "moderator"),
    )

    # Przykładowe ogłoszenia startowe
    conn.execute(
        """
        INSERT INTO listings (title, description, price, status, category_id, author_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "Korepetycje z matematyki (szkoła średnia)",
            "Pomoc w przygotowaniu do matury podstawowej i rozszerzonej. Zajęcia online lub stacjonarnie.",
            "60 zł / godz.",
            "aktywne",
            1,
            1,
        ),
    )
    conn.execute(
        """
        INSERT INTO listings (title, description, price, status, category_id, author_id)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            "Oddam biurko komputerowe",
            "Stan bardzo dobry, wymiary 120x60 cm. Odbiór osobisty.",
            "Za darmo",
            "aktywne",
            3,
            1,
        ),
    )

    conn.commit()
    conn.close()


def login_required(view):
    """Wymaga zalogowanego użytkownika; zwraca 401 dla API lub przekierowuje dla widoków HTML."""
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Wymagane uwierzytelnienie."}), 401
            flash("Musisz się zalogować, aby wykonać tę operację.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


def query_listings(category_id=None, search_query="", author_id=None, location="", radius_km=0, active_only=False):
    """Pobiera ogłoszenia z bazy z opcjonalnym filtrowaniem po kategorii, frazie, autorze, lokalizacji i statusie."""
    db = get_db()
    sql = """
        SELECT
            l.id,
            l.title,
            l.description,
            l.price,
            l.address,
            l.phone,
            l.status,
            l.category_id,
            l.author_id,
            l.created_at,
            c.name AS category_name,
            u.username AS author_name
        FROM listings l
        JOIN categories c ON l.category_id = c.id
        JOIN users u ON l.author_id = u.id
        WHERE 1 = 1
    """
    params = []

    if active_only:
        sql += " AND l.status = 'aktywne'"

    if category_id:
        sql += " AND l.category_id = ?"
        params.append(category_id)

    if author_id:
        sql += " AND l.author_id = ?"
        params.append(author_id)

    if search_query:
        like_pattern = f"%{search_query}%"
        sql += " AND (l.title LIKE ? OR l.description LIKE ?)"
        params.extend([like_pattern, like_pattern])

    use_radius = bool(location and location in POLISH_CITIES and radius_km and radius_km > 0)
    if location and not use_radius:
        if location in POLISH_CITIES:
            sql += " AND l.address = ?"
            params.append(location)
        else:
            sql += " AND l.address LIKE ?"
            params.append(f"%{location}%")

    sql += " ORDER BY l.created_at DESC, l.id DESC"
    rows = db.execute(sql, params).fetchall()

    results = []
    if use_radius:
        origin_lat, origin_lon = POLISH_CITIES[location]
        for row in rows:
            addr = row["address"]
            if addr and addr in POLISH_CITIES:
                target_lat, target_lon = POLISH_CITIES[addr]
                dist = haversine_km(origin_lat, origin_lon, target_lat, target_lon)
                if dist <= radius_km:
                    item = dict(row)
                    item["distance_km"] = round(dist)
                    results.append(item)
        results.sort(key=lambda x: (x["distance_km"], -x["id"]))
    else:
        for row in rows:
            item = dict(row)
            item["distance_km"] = None
            results.append(item)

    return results


@app.template_filter("format_price")
def format_price(price):
    """Formatuje cenę ogłoszenia, dopisując 'zł' do samych wartości liczbowych."""
    if not price:
        return "Do uzgodnienia"
    cleaned = str(price).strip()
    if re.fullmatch(r"\d+(?:[.,]\d+)?", cleaned):
        return f"{cleaned} zł"
    return cleaned


def resolve_form_price(price_raw, is_free):
    """Ustala wartość pola price na podstawie formularza (checkbox 'Za darmo' lub kwota)."""
    if is_free:
        return "Za darmo"
    cleaned = price_raw.strip()
    if not cleaned:
        return "Do uzgodnienia"
    return format_price(cleaned)


def allowed_file(filename):
    """Sprawdza, czy plik ma dozwolone rozszerzenie graficzne."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_uploaded_images(db, listing_id, files):
    """Zapisuje przesłane obrazy na dysku i rejestruje je w bazie danych."""
    for file in files:
        if not file or not file.filename:
            continue
        if not allowed_file(file.filename):
            continue
        safe_name = secure_filename(file.filename)
        unique_name = f"{uuid.uuid4().hex}_{safe_name}"
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], unique_name))
        db.execute(
            "INSERT INTO listing_images (listing_id, filename) VALUES (?, ?)",
            (listing_id, unique_name),
        )


def delete_image_file(filename):
    """Usuwa plik obrazu z katalogu uploads, jeśli istnieje."""
    file_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    if os.path.isfile(file_path):
        os.remove(file_path)


def get_images_map(listing_ids):
    """Zwraca słownik {listing_id: [filename, ...]} dla podanych ID ogłoszeń."""
    if not listing_ids:
        return {}
    db = get_db()
    placeholders = ",".join("?" for _ in listing_ids)
    rows = db.execute(
        f"SELECT listing_id, filename FROM listing_images WHERE listing_id IN ({placeholders}) ORDER BY id ASC",
        tuple(listing_ids),
    ).fetchall()
    images_map = {lid: [] for lid in listing_ids}
    for row in rows:
        images_map[row["listing_id"]].append(row["filename"])
    return images_map


@app.route("/")
@app.route("/listings")
def index():
    """Strona główna z listą ogłoszeń, filtrowaniem i panelem moderatora."""
    db = get_db()
    category_id = request.args.get("category_id", type=int)
    search_query = request.args.get("q", "").strip()
    location = request.args.get("location", "").strip()
    radius_km = request.args.get("radius", default=0, type=int)

    categories = db.execute("SELECT id, name FROM categories ORDER BY name ASC").fetchall()
    listings = query_listings(
        category_id=category_id,
        search_query=search_query,
        location=location,
        radius_km=radius_km,
        active_only=True,
    )
    images_map = get_images_map([row["id"] for row in listings])

    return render_template(
        "index.html",
        listings=listings,
        images_map=images_map,
        categories=categories,
        cities=CITY_NAMES,
        selected_category=category_id,
        search_query=search_query,
        selected_location=location,
        selected_radius=radius_km,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    """Rejestracja nowego użytkownika z domyślną rolą 'user'."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not username or not email or not password:
            flash("Wszystkie pola są wymagane.", "error")
            return render_template("register.html"), 400

        db = get_db()
        existing = db.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?",
            (username, email),
        ).fetchone()
        if existing:
            flash("Użytkownik o takiej nazwie lub adresie e-mail już istnieje.", "error")
            return render_template("register.html"), 400

        db.execute(
            "INSERT INTO users (username, email, password_hash, role) VALUES (?, ?, ?, 'user')",
            (username, email, generate_password_hash(password)),
        )
        db.commit()
        flash("Konto zostało utworzone. Możesz się teraz zalogować.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Logowanie użytkownika i zapis danych w sesji."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute(
            "SELECT id, username, password_hash, role FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Nieprawidłowa nazwa użytkownika lub hasło.", "error")
            return render_template("login.html"), 401

        session.clear()
        session["user_id"] = user["id"]
        session["username"] = user["username"]
        session["role"] = user["role"]
        flash(f"Zalogowano jako {user['username']}.", "success")
        return redirect(url_for("index"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    """Wylogowanie użytkownika i wyczyszczenie sesji."""
    session.clear()
    flash("Wylogowano pomyślnie.", "success")
    return redirect(url_for("index"))


def _render_profile(user):
    """Renderuje stronę profilu użytkownika z jego danymi i listą ogłoszeń."""
    listings = query_listings(author_id=user["id"])
    images_map = get_images_map([row["id"] for row in listings])
    is_own_profile = session.get("user_id") == user["id"]

    return render_template(
        "account.html",
        user=user,
        listings=listings,
        images_map=images_map,
        is_own_profile=is_own_profile,
    )


@app.route("/account")
@login_required
def account():
    """Strona konta zalogowanego użytkownika z jego danymi i ogłoszeniami."""
    db = get_db()
    user = db.execute(
        "SELECT id, username, email, role FROM users WHERE id = ?",
        (session["user_id"],),
    ).fetchone()
    if user is None:
        session.clear()
        flash("Nie znaleziono konta użytkownika.", "error")
        return redirect(url_for("login"))

    return _render_profile(user)


@app.route("/users/<int:user_id>")
def user_profile(user_id):
    """Publiczna strona profilu wybranego użytkownika i jego ogłoszeń."""
    db = get_db()
    user = db.execute(
        "SELECT id, username, email, role FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if user is None:
        abort(404)

    return _render_profile(user)


@app.route("/categories", methods=["POST"])
@login_required
def add_category():
    """Dodawanie nowej kategorii (tylko dla moderatora)."""
    if session.get("role") != "moderator":
        abort(403)

    name = request.form.get("name", "").strip()
    if not name:
        flash("Nazwa kategorii nie może być pusta.", "error")
        return redirect(url_for("index"))

    db = get_db()
    existing = db.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()
    if existing:
        flash("Taka kategoria już istnieje.", "error")
        return redirect(url_for("index"))

    db.execute("INSERT INTO categories (name) VALUES (?)", (name,))
    db.commit()
    flash(f"Dodano kategorię: {name}.", "success")
    return redirect(url_for("index"))


@app.route("/listings/new", methods=["GET", "POST"])
@login_required
def new_listing():
    """Dodawanie nowego ogłoszenia (tylko zalogowani użytkownicy)."""
    db = get_db()
    categories = db.execute("SELECT id, name FROM categories ORDER BY name ASC").fetchall()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        price = resolve_form_price(
            request.form.get("price", ""),
            request.form.get("is_free") == "1",
        )
        address = request.form.get("address", "").strip()
        phone = request.form.get("phone", "").strip()
        category_id = request.form.get("category_id", type=int)

        if not title or not description or not category_id:
            flash("Tytuł, opis oraz kategoria są wymagane.", "error")
            return render_template("form.html", categories=categories, cities=CITY_NAMES, listing=None, images=[]), 400

        if address and address not in POLISH_CITIES:
            flash("Wybierz miejscowość z dostępnej listy.", "error")
            return render_template("form.html", categories=categories, cities=CITY_NAMES, listing=None, images=[]), 400

        category = db.execute("SELECT id FROM categories WHERE id = ?", (category_id,)).fetchone()
        if category is None:
            flash("Wybrana kategoria nie istnieje.", "error")
            return render_template("form.html", categories=categories, cities=CITY_NAMES, listing=None, images=[]), 400

        cursor = db.execute(
            """
            INSERT INTO listings (title, description, price, address, phone, status, category_id, author_id)
            VALUES (?, ?, ?, ?, ?, 'aktywne', ?, ?)
            """,
            (title, description, price, address or None, phone or None, category_id, session["user_id"]),
        )
        listing_id = cursor.lastrowid
        save_uploaded_images(db, listing_id, request.files.getlist("images"))
        db.commit()
        flash("Ogłoszenie zostało dodane.", "success")
        return redirect(url_for("listing_detail", listing_id=listing_id))

    return render_template("form.html", categories=categories, cities=CITY_NAMES, listing=None, images=[])


@app.route("/listings/<int:listing_id>")
def listing_detail(listing_id):
    """Dedykowana podstrona pojedynczego ogłoszenia."""
    db = get_db()
    listing = db.execute(
        """
        SELECT
            l.id,
            l.title,
            l.description,
            l.price,
            l.address,
            l.phone,
            l.status,
            l.category_id,
            l.author_id,
            l.created_at,
            c.name AS category_name,
            u.username AS author_name
        FROM listings l
        JOIN categories c ON l.category_id = c.id
        JOIN users u ON l.author_id = u.id
        WHERE l.id = ?
        """,
        (listing_id,),
    ).fetchone()
    if listing is None:
        abort(404)

    images = db.execute(
        "SELECT id, filename FROM listing_images WHERE listing_id = ? ORDER BY id ASC",
        (listing_id,),
    ).fetchall()

    return render_template("detail.html", listing=listing, images=images)


@app.route("/listings/<int:listing_id>/edit", methods=["GET", "POST"])
@login_required
def edit_listing(listing_id):
    """Edycja ogłoszenia (wyłącznie autor)."""
    db = get_db()
    listing = db.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if listing is None:
        abort(404)

    if listing["author_id"] != session["user_id"]:
        abort(403)

    categories = db.execute("SELECT id, name FROM categories ORDER BY name ASC").fetchall()
    existing_images = db.execute(
        "SELECT id, filename FROM listing_images WHERE listing_id = ? ORDER BY id ASC",
        (listing_id,),
    ).fetchall()

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        price = resolve_form_price(
            request.form.get("price", ""),
            request.form.get("is_free") == "1",
        )
        address = request.form.get("address", "").strip()
        phone = request.form.get("phone", "").strip()
        category_id = request.form.get("category_id", type=int)

        if not title or not description or not category_id:
            flash("Tytuł, opis oraz kategoria są wymagane.", "error")
            return (
                render_template(
                    "form.html",
                    categories=categories,
                    cities=CITY_NAMES,
                    listing=listing,
                    images=existing_images,
                ),
                400,
            )

        if address and address not in POLISH_CITIES and address != listing["address"]:
            flash("Wybierz miejscowość z dostępnej listy.", "error")
            return (
                render_template(
                    "form.html",
                    categories=categories,
                    cities=CITY_NAMES,
                    listing=listing,
                    images=existing_images,
                ),
                400,
            )

        db.execute(
            """
            UPDATE listings
            SET title = ?, description = ?, price = ?, address = ?, phone = ?, category_id = ?
            WHERE id = ?
            """,
            (title, description, price, address or None, phone or None, category_id, listing_id),
        )

        delete_ids = request.form.getlist("delete_images")
        for img_id in delete_ids:
            img_row = db.execute(
                "SELECT id, filename FROM listing_images WHERE id = ? AND listing_id = ?",
                (img_id, listing_id),
            ).fetchone()
            if img_row:
                delete_image_file(img_row["filename"])
                db.execute("DELETE FROM listing_images WHERE id = ?", (img_row["id"],))

        save_uploaded_images(db, listing_id, request.files.getlist("images"))
        db.commit()
        flash("Ogłoszenie zostało zaktualizowane.", "success")
        return redirect(url_for("listing_detail", listing_id=listing_id))

    return render_template(
        "form.html",
        categories=categories,
        cities=CITY_NAMES,
        listing=listing,
        images=existing_images,
    )


@app.route("/api/listings", methods=["GET"])
def api_get_listings():
    """Zwraca przefiltrowaną listę ogłoszeń w formacie JSON."""
    category_id = request.args.get("category_id", type=int)
    search_query = request.args.get("q", "").strip()
    location = request.args.get("location", "").strip()
    radius_km = request.args.get("radius", default=0, type=int)

    rows = query_listings(
        category_id=category_id,
        search_query=search_query,
        location=location,
        radius_km=radius_km,
        active_only=True,
    )
    images_map = get_images_map([row["id"] for row in rows])
    current_user_id = session.get("user_id")
    current_role = session.get("role")

    result = []
    for row in rows:
        is_author = current_user_id is not None and row["author_id"] == current_user_id
        is_moderator = current_role == "moderator"
        image_urls = [
            url_for("static", filename=f"uploads/{fname}")
            for fname in images_map.get(row["id"], [])
        ]
        result.append(
            {
                "id": row["id"],
                "title": row["title"],
                "description": row["description"],
                "price": format_price(row["price"]),
                "address": row["address"],
                "distance_km": row["distance_km"],
                "phone": row["phone"],
                "status": row["status"],
                "category_id": row["category_id"],
                "category_name": row["category_name"],
                "author_id": row["author_id"],
                "author_name": row["author_name"],
                "created_at": row["created_at"],
                "images": image_urls,
                "thumbnail": image_urls[0] if image_urls else None,
                "can_edit": is_author,
                "can_toggle_status": is_author,
                "can_delete": is_author or is_moderator,
            }
        )

    return jsonify({"listings": result})


@app.route("/api/listings/<int:listing_id>/status", methods=["PATCH"])
@login_required
def api_toggle_status(listing_id):
    """Przełącza status ogłoszenia między 'aktywne' a 'nieaktualne' (tylko autor)."""
    db = get_db()
    listing = db.execute("SELECT id, author_id, status FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if listing is None:
        return jsonify({"error": "Ogłoszenie nie zostało znalezione."}), 404

    if listing["author_id"] != session["user_id"]:
        return jsonify({"error": "Brak uprawnień do zmiany statusu tego ogłoszenia."}), 403

    new_status = "nieaktualne" if listing["status"] == "aktywne" else "aktywne"
    db.execute("UPDATE listings SET status = ? WHERE id = ?", (new_status, listing_id))
    db.commit()

    return jsonify({"id": listing_id, "status": new_status})


@app.route("/api/listings/<int:listing_id>", methods=["DELETE"])
@login_required
def api_delete_listing(listing_id):
    """Usuwa ogłoszenie z bazy (tylko autor lub moderator)."""
    db = get_db()
    listing = db.execute("SELECT id, author_id FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if listing is None:
        return jsonify({"error": "Ogłoszenie nie zostało znalezione."}), 404

    is_author = listing["author_id"] == session["user_id"]
    is_moderator = session.get("role") == "moderator"
    if not (is_author or is_moderator):
        return jsonify({"error": "Brak uprawnień do usunięcia tego ogłoszenia."}), 403

    images = db.execute(
        "SELECT filename FROM listing_images WHERE listing_id = ?",
        (listing_id,),
    ).fetchall()
    for img in images:
        delete_image_file(img["filename"])

    db.execute("DELETE FROM listings WHERE id = ?", (listing_id,))
    db.commit()

    return jsonify({"deleted": True, "id": listing_id})


init_db()

if __name__ == "__main__":
    app.run(debug=True)
