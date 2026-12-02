import os
import sqlite3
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

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE = os.path.join(BASE_DIR, "database.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-prod")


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
    categories = ["Korepetycje", "Naprawy", "Oddam za darmo"]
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


def query_listings(category_id=None, search_query=""):
    """Pobiera ogłoszenia z bazy z opcjonalnym filtrowaniem po kategorii i frazie."""
    db = get_db()
    sql = """
        SELECT
            l.id,
            l.title,
            l.description,
            l.price,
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

    if category_id:
        sql += " AND l.category_id = ?"
        params.append(category_id)

    if search_query:
        like_pattern = f"%{search_query}%"
        sql += " AND (l.title LIKE ? OR l.description LIKE ?)"
        params.extend([like_pattern, like_pattern])

    sql += " ORDER BY l.created_at DESC, l.id DESC"
    return db.execute(sql, params).fetchall()


@app.route("/")
@app.route("/listings")
def index():
    """Strona główna z listą ogłoszeń, filtrowaniem i panelem moderatora."""
    db = get_db()
    category_id = request.args.get("category_id", type=int)
    search_query = request.args.get("q", "").strip()

    categories = db.execute("SELECT id, name FROM categories ORDER BY name ASC").fetchall()
    listings = query_listings(category_id=category_id, search_query=search_query)

    return render_template(
        "index.html",
        listings=listings,
        categories=categories,
        selected_category=category_id,
        search_query=search_query,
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
        price = request.form.get("price", "").strip()
        category_id = request.form.get("category_id", type=int)

        if not title or not description or not category_id:
            flash("Tytuł, opis oraz kategoria są wymagane.", "error")
            return render_template("form.html", categories=categories, listing=None), 400

        category = db.execute("SELECT id FROM categories WHERE id = ?", (category_id,)).fetchone()
        if category is None:
            flash("Wybrana kategoria nie istnieje.", "error")
            return render_template("form.html", categories=categories, listing=None), 400

        db.execute(
            """
            INSERT INTO listings (title, description, price, status, category_id, author_id)
            VALUES (?, ?, ?, 'aktywne', ?, ?)
            """,
            (title, description, price or "Do uzgodnienia", category_id, session["user_id"]),
        )
        db.commit()
        flash("Ogłoszenie zostało dodane.", "success")
        return redirect(url_for("index"))

    return render_template("form.html", categories=categories, listing=None)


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

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        price = request.form.get("price", "").strip()
        category_id = request.form.get("category_id", type=int)

        if not title or not description or not category_id:
            flash("Tytuł, opis oraz kategoria są wymagane.", "error")
            return render_template("form.html", categories=categories, listing=listing), 400

        db.execute(
            """
            UPDATE listings
            SET title = ?, description = ?, price = ?, category_id = ?
            WHERE id = ?
            """,
            (title, description, price or "Do uzgodnienia", category_id, listing_id),
        )
        db.commit()
        flash("Ogłoszenie zostało zaktualizowane.", "success")
        return redirect(url_for("index"))

    return render_template("form.html", categories=categories, listing=listing)


@app.route("/api/listings", methods=["GET"])
def api_get_listings():
    """Zwraca przefiltrowaną listę ogłoszeń w formacie JSON."""
    category_id = request.args.get("category_id", type=int)
    search_query = request.args.get("q", "").strip()

    rows = query_listings(category_id=category_id, search_query=search_query)
    current_user_id = session.get("user_id")
    current_role = session.get("role")

    result = []
    for row in rows:
        is_author = current_user_id is not None and row["author_id"] == current_user_id
        is_moderator = current_role == "moderator"
        result.append(
            {
                "id": row["id"],
                "title": row["title"],
                "description": row["description"],
                "price": row["price"],
                "status": row["status"],
                "category_id": row["category_id"],
                "category_name": row["category_name"],
                "author_id": row["author_id"],
                "author_name": row["author_name"],
                "created_at": row["created_at"],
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

    db.execute("DELETE FROM listings WHERE id = ?", (listing_id,))
    db.commit()

    return jsonify({"deleted": True, "id": listing_id})


init_db()

if __name__ == "__main__":
    app.run(debug=True)
