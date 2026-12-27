import os
import sqlite3
import uuid
from functools import wraps
from datetime import datetime

from flask import (
    Flask, request, redirect, url_for,
    session, flash, render_template_string
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)

app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "marketplace.db")
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


# Product categories and selling options
PRODUCT_CATEGORIES = ['Food & Groceries', 'Pasta & Macaroni', 'Flour & Sugar', 'Rice & Grains', 'Pulses & Legumes', 'Nuts & Snacks', 'Spices & Seasonings', 'Cooking Oil', 'Bath & Body Soap', 'Laundry & Cleaning', 'Agriculture & Seeds', 'Livestock & Animal Products', 'Electronics', 'Phones', 'Computers', 'Cars & Motorcycles', 'Houses & Buildings', 'Land', 'Clothing', 'Shoes', 'Furniture & Household', 'Machinery & Equipment', 'Construction Materials', 'Beauty & Personal Care', 'Other']
PRODUCT_UNITS = ["Piece", "kg", "gram", "quintal", "ton", "liter", "ml",
                 "pack", "carton", "bag", "bottle", "set", "meter", "pair"]
SALE_TYPES = ["Retail / ችርቻሮ", "Wholesale / ጅምላ", "Both / ሁለቱም"]


# ---------------- DATABASE ----------------

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def add_column_if_missing(conn, table, column, definition):
    columns = [
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
    ]

    if column not in columns:
        conn.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
        )


def init_db():
    with get_db() as conn:

        # ---------------- USERS ----------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE,
                name TEXT,
                email TEXT,
                phone TEXT,
                password TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        add_column_if_missing(conn, "users", "name", "TEXT")
        add_column_if_missing(conn, "users", "email", "TEXT")
        add_column_if_missing(conn, "users", "phone", "TEXT")

        # ---------------- PRODUCTS ----------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_code TEXT,
                seller_id INTEGER,
                user_id INTEGER,
                name TEXT NOT NULL,
                category TEXT,
                description TEXT,
                price REAL DEFAULT 0,
                wholesale_price REAL DEFAULT 0,
                stock REAL DEFAULT 0,
                stock_quantity REAL DEFAULT 0,
                unit TEXT DEFAULT 'Piece',
                selling_type TEXT DEFAULT 'Retail',
                sale_type TEXT DEFAULT 'Retail',
                min_wholesale_qty REAL DEFAULT 1,
                wholesale_min_quantity REAL DEFAULT 1,
                pricing_method TEXT DEFAULT 'Unit',
                status TEXT DEFAULT 'Active',
                image TEXT,
                location TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        product_columns = {
            "product_code": "TEXT",
            "seller_id": "INTEGER",
            "user_id": "INTEGER",
            "name": "TEXT",
            "category": "TEXT",
            "description": "TEXT",
            "price": "REAL DEFAULT 0",
            "wholesale_price": "REAL DEFAULT 0",
            "stock": "REAL DEFAULT 0",
            "stock_quantity": "REAL DEFAULT 0",
            "unit": "TEXT DEFAULT 'Piece'",
            "selling_type": "TEXT DEFAULT 'Retail'",
            "sale_type": "TEXT DEFAULT 'Retail'",
            "min_wholesale_qty": "REAL DEFAULT 1",
            "wholesale_min_quantity": "REAL DEFAULT 1",
            "pricing_method": "TEXT DEFAULT 'Unit'",
            "status": "TEXT DEFAULT 'Active'",
            "image": "TEXT",
            "location": "TEXT",
            "created_at": "TEXT"
        }

        for column, definition in product_columns.items():
            add_column_if_missing(conn, "products", column, definition)

        # የቀድሞውን መረጃ ከአሮጌ Columns ወደ አዲሶቹ ማስተላለፍ
        conn.execute("""
            UPDATE products
            SET user_id = seller_id
            WHERE user_id IS NULL AND seller_id IS NOT NULL
        """)

        conn.execute("""
            UPDATE products
            SET seller_id = user_id
            WHERE seller_id IS NULL AND user_id IS NOT NULL
        """)

        conn.execute("""
            UPDATE products
            SET stock_quantity = stock
            WHERE stock_quantity = 0 AND stock != 0
        """)

        conn.execute("""
            UPDATE products
            SET stock = stock_quantity
            WHERE stock = 0 AND stock_quantity != 0
        """)

        conn.execute("""
            UPDATE products
            SET sale_type = selling_type
            WHERE sale_type IS NULL OR sale_type = ''
        """)

        conn.execute("""
            UPDATE products
            SET wholesale_min_quantity = min_wholesale_qty
            WHERE wholesale_min_quantity IS NULL
               OR wholesale_min_quantity = 1
        """)

        # ---------------- ORDERS ----------------
        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_number TEXT,
                product_id INTEGER,
                buyer_id INTEGER,
                seller_id INTEGER,
                quantity REAL DEFAULT 1,
                unit_price REAL DEFAULT 0,
                total_price REAL DEFAULT 0,
                total_amount REAL DEFAULT 0,
                message TEXT,
                buyer_name TEXT,
                buyer_phone TEXT,
                status TEXT DEFAULT 'Pending',
                stock_returned INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        order_columns = {
            "order_number": "TEXT",
            "product_id": "INTEGER",
            "buyer_id": "INTEGER",
            "seller_id": "INTEGER",
            "quantity": "REAL DEFAULT 1",
            "unit_price": "REAL DEFAULT 0",
            "total_price": "REAL DEFAULT 0",
            "total_amount": "REAL DEFAULT 0",
            "message": "TEXT",
            "buyer_name": "TEXT",
            "buyer_phone": "TEXT",
            "status": "TEXT DEFAULT 'Pending'",
            "stock_returned": "INTEGER DEFAULT 0",
            "created_at": "TEXT"
        }

        for column, definition in order_columns.items():
            add_column_if_missing(conn, "orders", column, definition)

        conn.execute("""
            UPDATE orders
            SET total_amount = total_price
            WHERE total_amount = 0 AND total_price != 0
        """)

        conn.execute("""
            UPDATE orders
            SET total_price = total_amount
            WHERE total_price = 0 AND total_amount != 0
        """)

        # ---------------- INDEXES ----------------
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_orders_order_number
            ON orders(order_number)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_products_user_id
            ON products(user_id)
        """)

        conn.commit()

# ---------------- HELPERS ----------------
# ---------------- HELPERS ----------------

def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please login first / እባክዎ Login ያድርጉ።")
            return redirect(url_for("login"))
        return func(*args, **kwargs)
    return wrapper


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )



STYLE = """
<style>
* {
    box-sizing: border-box;
}

body {
    margin: 0;
    font-family: Arial, sans-serif;
    background: #e8edf3;
    color: #203047;
}

/* Navigation */
nav {
    background: #17365d;
    color: white;
    padding: 16px 22px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    border-bottom: 4px solid #70ad47;
}

nav a {
    color: white;
    text-decoration: none;
    margin: 5px;
}

nav a:hover {
    text-decoration: underline;
}

.logo {
    font-size: 21px;
    font-weight: bold;
    color: #70e0b0;
}

/* Main worksheet */
.container {
    max-width: 1450px;
    margin: 20px auto;
    padding: 12px;
}

.card {
    background: white;
    border: 1px solid #b8c5d1;
    border-radius: 2px;
    padding: 18px;
    margin-bottom: 18px;
    box-shadow: 0 1px 3px #00000012;
}

h1, h2, h3 {
    color: #17365d;
}

h2 {
    border-bottom: 2px solid #70ad47;
    padding-bottom: 10px;
}

/* Excel-like tables on every page */
table {
    width: 100%;
    border-collapse: collapse;
    background: white;
    font-size: 14px;
}

th {
    background: #d9eaf7;
    color: #17365d;
    font-weight: bold;
    text-align: left;
    padding: 12px;
    border: 1px solid #a6b9c9;
    white-space: nowrap;
}

td {
    padding: 11px;
    border: 1px solid #c7d2dc;
    vertical-align: middle;
}

tbody tr:nth-child(even) {
    background: #f2f7fb;
}

tbody tr:hover {
    background: #e2f0d9;
}

tfoot td {
    background: #e2f0d9;
    font-weight: bold;
    border: 1px solid #a6b9c9;
}

/* Form worksheet appearance */
label {
    display: block;
    font-weight: bold;
    color: #17365d;
    margin: 12px 0 5px;
}

input, select, textarea {
    width: 100%;
    min-height: 43px;
    padding: 10px;
    margin: 4px 0 12px;
    border: 1px solid #aabaca;
    border-radius: 2px;
    background: #ffffff;
    font-size: 15px;
    color: #203047;
}

input:focus, select:focus, textarea:focus {
    outline: 2px solid #70ad47;
    border-color: #70ad47;
}

textarea {
    min-height: 100px;
}

/* Buttons */
button, .btn {
    background: #217346;
    color: white;
    padding: 11px 17px;
    border: 1px solid #185c37;
    border-radius: 2px;
    text-decoration: none;
    display: inline-block;
    cursor: pointer;
    font-weight: bold;
}

button:hover, .btn:hover {
    background: #185c37;
}

.price {
    color: #217346;
    font-weight: bold;
    font-size: 19px;
}

.muted {
    color: #718096;
}

.flash {
    background: #e2f0d9;
    border: 1px solid #70ad47;
    padding: 12px;
    margin-bottom: 12px;
    border-radius: 2px;
}

/* Product cards: spreadsheet-style cells */
.grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    gap: 0;
    border-top: 1px solid #aabaca;
    border-left: 1px solid #aabaca;
}

.grid .card {
    margin: 0;
    border-radius: 0;
    border: none;
    border-right: 1px solid #aabaca;
    border-bottom: 1px solid #aabaca;
    box-shadow: none;
}

.product img {
    width: 100%;
    height: 190px;
    object-fit: contain;
    background: #f2f5f8;
    border: 1px solid #d5dfe8;
}

/* Add Product page */
.add-product-card {
    max-width: 1200px;
    margin: 20px auto;
    padding: 22px;
    border: 1px solid #aabaca;
    border-radius: 2px;
}

.add-product-card h2 {
    font-size: 25px;
    margin-bottom: 15px;
}

.form-table {
    width: 100%;
    border-collapse: collapse;
    margin-top: 20px;
}

.form-table td {
    padding: 12px;
    border: 1px solid #c7d2dc;
}

.form-table .field-label {
    background: #d9eaf7;
    font-weight: bold;
    width: 22%;
}

.form-table input,
.form-table select,
.form-table textarea {
    width: 100%;
    min-height: 45px;
    margin: 0;
    border-radius: 2px;
}

.publish-btn {
    width: 100%;
    min-height: 55px;
    font-size: 18px;
    margin-top: 20px;
}

.image-preview {
    display: none;
    max-width: 220px;
    max-height: 180px;
    object-fit: contain;
    margin-top: 12px;
    border: 1px solid #ccc;
}

/* Search form */
form:has(input[name="search"]) {
    display: grid;
    grid-template-columns: 2fr 1fr auto;
    gap: 10px;
    align-items: center;
}

form:has(input[name="search"]) input,
form:has(input[name="search"]) select {
    margin: 0;
}

/* Order action forms */
form[onsubmit] {
    margin-top: 10px;
}

/* Footer */
footer {
    text-align: center;
    padding: 25px;
    color: #718096;
    background: #e0e7ef;
    border-top: 1px solid #b8c5d1;
}

/* Links */
a {
    color: #217346;
}

/* Mobile */
@media (max-width: 700px) {
    .container {
        padding: 7px;
    }

    .card {
        padding: 12px;
    }

    nav {
        padding: 12px;
    }

    nav div {
        display: flex;
        flex-wrap: wrap;
    }

    form:has(input[name="search"]) {
        grid-template-columns: 1fr;
    }

    table {
        min-width: 650px;
    }

    .card {
        overflow-x: auto;
    }

    .grid {
        grid-template-columns: 1fr;
    }

    .form-table,
    .form-table tbody,
    .form-table tr,
    .form-table td {
        display: block;
        width: 100%;
    }

    .form-table tr {
        margin-bottom: 12px;
        border: 1px solid #c7d2dc;
    }

    .form-table td {
        border: none;
    }

    .form-table .field-label {
        width: 100%;
    }
}
</style>
"""



def page(title, template, **data):
    body = render_template_string(template, **data)
    return render_template_string("""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="UTF-8">
      <meta name="viewport" content="width=device-width,initial-scale=1">
      <title>{{ title }} - FAST EXCHANGE ADDIS</title>
    </head>
    <body>
      {{ style|safe }}
      <nav>
        <a class="logo" href="/">FAST EXCHANGE ADDIS</a>
        <div>
          <a href="/">Home / መነሻ</a>
          {% if user %}
            <a href="/add-product">Sell / ሽጥ</a>
            <a href="/my-orders">My Orders</a>
            <a href="/seller-orders">Seller Orders</a>
            <a href="/logout">Logout</a>
          {% else %}
            <a href="/login">Login</a>
            <a href="/register">Register</a>
          {% endif %}
        </div>
      </nav>
      <main class="container">
        {% with messages = get_flashed_messages() %}
          {% for message in messages %}
            <div class="flash">{{ message }}</div>
          {% endfor %}
        {% endwith %}
        {{ body|safe }}
      </main>
      <footer>FAST EXCHANGE ADDIS | Buy • Sell • Exchange
      <br>© 2026</footer>
    </body>
    </html>
    """, title=title, body=body, style=STYLE,
       user=session.get("user_id"))



# ---------------- HOME ----------------

@app.route("/")
def home():

    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()

    sql = """
        SELECT products.*,
               COALESCE(users.name, users.username, 'Seller') AS seller_name,
               users.phone AS seller_phone
        FROM products
        LEFT JOIN users
            ON COALESCE(products.user_id, products.seller_id) = users.id
        WHERE products.status IN ('Available', 'Active')
    """

    params = []

    if search:
        sql += """
            AND (
                products.name LIKE ?
                OR products.description LIKE ?
                OR products.category LIKE ?
            )
        """
        params.extend([
            f"%{search}%",
            f"%{search}%",
            f"%{search}%"
        ])

    if category:
        sql += " AND products.category = ?"
        params.append(category)

    sql += " ORDER BY products.id DESC"

    with get_db() as db:

        products = db.execute(sql, params).fetchall()

        # All available products price summary
        summary_products = db.execute("""
            SELECT id, name, unit, price,
                   COALESCE(stock_quantity, stock, 0) AS available_stock
            FROM products
            WHERE status IN ('Available', 'Active')
            ORDER BY id ASC
        """).fetchall()

    # Calculate total value of all available stock
    total_whole_item_price = sum(
        (row["price"] or 0) * (row["available_stock"] or 0)
        for row in summary_products
    )

    return page("Home", """

    <div class="card">
      <h1>FAST EXCHANGE ADDIS</h1>
      <h3>Buy and Sell Anything in Addis Ababa</h3>
      <h3>በቀላሉ ይግዙ፤ ይሽጡ፤ ይለዋወጡ!</h3>
      <p>Find products from sellers around Ethiopia.</p>

      <a class="btn" href="/add-product">
        Sell Your Product / ዕቃዎን ይሽጡ
      </a>
    </div>

    <!-- SEARCH -->
    <div class="card">
      <form method="GET">

        <input
          name="search"
          placeholder="Search products / ዕቃ ይፈልጉ"
          value="{{ request.args.get('search','') }}">

        <select name="category">
          <option value="">All Categories / ሁሉም</option>

          {% for c in categories %}
            <option value="{{ c }}"
              {% if request.args.get('category') == c %}selected{% endif %}>
              {{ c }}
            </option>
          {% endfor %}

        </select>

        <button type="submit">Search / ፈልግ</button>

        <a href="/" class="btn">Clear / አጽዳ</a>

      </form>
    </div>

    <!-- PRICE SUMMARY -->
    <div class="card">

      <h2>
        All Products Price Summary /
        የሁሉም ዕቃዎች ዋጋ ማጠቃለያ
      </h2>

      <p>
        Each Whole Item Price = Unit Price × Available Stock.
      </p>

      <div style="overflow-x:auto">

        <table style="width:100%;border-collapse:collapse;min-width:620px">

          <thead>
            <tr style="background:#edf3f8">
              <th style="padding:10px;text-align:left">No.</th>
              <th style="padding:10px;text-align:left">Product Name</th>
              <th style="padding:10px;text-align:right">Stock</th>
              <th style="padding:10px;text-align:right">Unit Price (ETB)</th>
              <th style="padding:10px;text-align:right">
                Whole Item Price (ETB)
              </th>
            </tr>
          </thead>

          <tbody>

            {% for item in summary_products %}

              <tr style="border-bottom:1px solid #e3eaf0">

                <td style="padding:10px">
                  {{ "%03d" % loop.index }}
                </td>

                <td style="padding:10px">
                  {{ item.name }}
                </td>

                <td style="padding:10px;text-align:right">
                  {{ "{:,.2f}".format(item.available_stock or 0) }}
                  {{ item.unit or "Piece" }}
                </td>

                <td style="padding:10px;text-align:right">
                  {{ "{:,.2f}".format(item.price or 0) }}
                </td>

                <td style="padding:10px;text-align:right">
                  {{ "{:,.2f}".format(
                    (item.price or 0) * (item.available_stock or 0)
                  ) }}
                </td>

              </tr>

            {% else %}

              <tr>
                <td colspan="5" style="padding:12px;text-align:center">
                  No products available yet.
                </td>
              </tr>

            {% endfor %}

          </tbody>

          <tfoot>

            <tr style="background:#e8f7f1;font-weight:bold">

              <td colspan="4" style="padding:12px;text-align:right">
                TOTAL PRICE / ጠቅላላ ዋጋ
              </td>

              <td style="padding:12px;text-align:right">
                {{ "{:,.2f}".format(total_whole_item_price) }} ETB
              </td>

            </tr>

          </tfoot>

        </table>

      </div>

    </div>

    <!-- LATEST PRODUCTS -->

    <h2>Latest Products / አዳዲስ ዕቃዎች</h2>

    <div class="grid">

      {% for p in products %}

        <div class="card product">

          {% if p.image %}
            <img
              src="{{ url_for('static', filename='uploads/' + p.image) }}"
              alt="{{ p.name }}"
              style="width:100%;height:200px;object-fit:cover">
          {% endif %}

          <h3>{{ p.name }}</h3>

          <p class="price">
            Unit Price:
            {{ "{:,.2f}".format(p.price or 0) }}
            ETB / {{ p.unit or "Piece" }}
          </p>

          <p>
            <b>Whole Item Price (all stock):</b>
            {{ "{:,.2f}".format(
                (p.price or 0) *
                (p.stock_quantity or p.stock or 0)
            ) }} ETB
          </p>

          {% if p.wholesale_price and p.wholesale_price > 0 %}

            <p>
              Wholesale:
              {{ "{:,.2f}".format(p.wholesale_price) }}
              ETB / {{ p.unit or "Piece" }}
            </p>

            <p>
              Minimum wholesale quantity:
              {{ p.wholesale_min_quantity or p.min_wholesale_qty or 1 }}
              {{ p.unit or "Piece" }}
            </p>

          {% endif %}

          <p>Category: {{ p.category }}</p>

          <p>
            Unit: {{ p.unit or "Piece" }}
            |
            Stock: {{ p.stock_quantity or p.stock or 0 }}
          </p>

          <p>
            {{ p.sale_type or p.selling_type or "Retail" }}
          </p>

          <p class="muted">
            {{ p.location }}
          </p>

          <a class="btn" href="/product/{{ p.id }}">
            View Details
          </a>

        </div>

      {% else %}

        <p>
          No products found. / እስካሁን ዕቃ አልተገኘም።
        </p>

      {% endfor %}

    </div>

    """,

    products=products,
    categories=PRODUCT_CATEGORIES,
    summary_products=summary_products,
    total_whole_item_price=total_whole_item_price
    )


# ---------------- REGISTER ----------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")

        if not all([name, email, phone, password]):
            flash("Please complete all fields.")

        elif len(password) < 8:
            flash("Password must be at least 8 characters.")

        else:
            try:
                username = email

                with get_db() as db:
                    db.execute("""
                        INSERT INTO users
                        (username, name, email, phone, password)
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        username,
                        name,
                        email,
                        phone,
                        generate_password_hash(password)
                    ))

                flash("Registration successful. Please login.")
                return redirect(url_for("login"))

            except sqlite3.IntegrityError:
                flash("This email is already registered.")

    return page("Register", """
    <div class="card">
      <h2>Create Account / መለያ ይፍጠሩ</h2>

      <form method="POST">

        <label>Full Name / ሙሉ ስም</label>
        <input name="name" required>

        <label>Email</label>
        <input type="email" name="email" required>

        <label>Phone Number / ስልክ ቁጥር</label>
        <input name="phone" required>

        <label>Password / የይለፍ ቃል</label>
        <input type="password" name="password"
               minlength="8" required>

        <button type="submit">Register / ተመዝገብ</button>

      </form>

      <p>Already registered? <a href="/login">Login</a></p>
    </div>
    """)


# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as db:
            user = db.execute(
                "SELECT * FROM users WHERE email=?",
                (email,)
            ).fetchone()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"] or user["username"]

            return redirect(url_for("home"))

        flash("Incorrect email or password.")

    return page("Login", """
    <div class="card">
      <h2>Login / ግባ</h2>

      <form method="POST">

        <label>Email</label>
        <input type="email" name="email" required>

        <label>Password</label>
        <input type="password" name="password" required>

        <button type="submit">Login / ግባ</button>

      </form>

      <p>New user? <a href="/register">Create Account</a></p>
    </div>
    """)


# ---------------- LOGOUT ----------------

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("home"))


# ---------------- ADD PRODUCT ----------------

@app.route("/add-product", methods=["GET", "POST"])
@login_required
def add_product():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        unit = request.form.get("unit", "Piece").strip()
        sale_type = request.form.get("sale_type", SALE_TYPES[0]).strip()
        pricing_method = request.form.get("pricing_method", "per_unit")

        if not name or category not in PRODUCT_CATEGORIES or not location:
            flash("Please complete all required fields.")
            return redirect(url_for("add_product"))

        if unit not in PRODUCT_UNITS or sale_type not in SALE_TYPES:
            flash("Invalid product options.")
            return redirect(url_for("add_product"))

        if pricing_method not in ["per_unit", "total_stock"]:
            flash("Invalid pricing method.")
            return redirect(url_for("add_product"))

        try:
            stock_quantity = float(request.form.get("stock_quantity", ""))
            entered_price = float(request.form.get("price", ""))

            wholesale_price = float(
                request.form.get("wholesale_price", "0") or 0
            )

            wholesale_min_quantity = float(
                request.form.get("wholesale_min_quantity", "1") or 1
            )

            if stock_quantity <= 0 or entered_price <= 0:
                raise ValueError()

            if wholesale_price < 0 or wholesale_min_quantity <= 0:
                raise ValueError()

        except (ValueError, TypeError):
            flash("Enter valid quantity and prices.")
            return redirect(url_for("add_product"))

        # ---------------- PRICE CALCULATION ----------------

        if pricing_method == "total_stock":
            price = entered_price / stock_quantity
            total_stock_price = entered_price
        else:
            price = entered_price
            total_stock_price = price * stock_quantity

        # ---------------- WHOLESALE VALIDATION ----------------

        if "Wholesale" in sale_type and wholesale_price <= 0:
            flash("Enter a valid wholesale price.")
            return redirect(url_for("add_product"))

        if "Both" in sale_type and wholesale_price <= 0:
            flash("For Retail and Wholesale, enter wholesale price too.")
            return redirect(url_for("add_product"))

        if wholesale_price > 0 and wholesale_price > price:
            flash("Wholesale price should not be higher than retail price.")
            return redirect(url_for("add_product"))

        # ---------------- IMAGE UPLOAD ----------------

        file = request.files.get("image")
        filename = None

        if file and file.filename:

            if not allowed_file(file.filename):
                flash("Only JPG, PNG and WEBP images are allowed.")
                return redirect(url_for("add_product"))

            safe_name = secure_filename(file.filename)
            filename = str(uuid.uuid4()) + "_" + safe_name

            file.save(os.path.join(UPLOAD_FOLDER, filename))

        # ---------------- SAVE PRODUCT ----------------

        user_id = session["user_id"]

        with get_db() as db:

            db.execute("""
                INSERT INTO products
                (
                    user_id,
                    seller_id,
                    name,
                    category,
                    description,
                    price,
                    location,
                    image,
                    unit,
                    sale_type,
                    selling_type,
                    stock_quantity,
                    stock,
                    wholesale_price,
                    wholesale_min_quantity,
                    min_wholesale_qty,
                    pricing_method
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                user_id,
                user_id,
                name,
                category,
                description,
                price,
                location,
                filename,
                unit,
                sale_type,
                sale_type,
                stock_quantity,
                stock_quantity,
                wholesale_price,
                wholesale_min_quantity,
                wholesale_min_quantity,
                pricing_method
            ))

        flash(
            f"Product added successfully! "
            f"Unit price: {price:.2f} ETB. "
            f"Total stock value: {total_stock_price:.2f} ETB."
        )

        return redirect(url_for("home"))

    return page("Add Product", """

    <div class="card add-product-card">

      <h2>Add Product / ዕቃ ያስገቡ</h2>

      <form method="POST" enctype="multipart/form-data">

        <label>Product Name / የዕቃ ስም</label>
        <input name="name" required placeholder="Flour, Sugar, Teff...">

        <label>Category / የዕቃ አይነት</label>
        <select name="category" required>
          <option value="">Select Category</option>
          {% for c in categories %}
            <option value="{{ c }}">{{ c }}</option>
          {% endfor %}
        </select>

        <label>Unit / መለኪያ</label>
        <select name="unit" required>
          {% for u in units %}
            <option value="{{ u }}">{{ u }}</option>
          {% endfor %}
        </select>

        <label>Selling Type / የሽያጭ አይነት</label>
        <select name="sale_type" id="saleType" required>
          {% for t in sale_types %}
            <option value="{{ t }}">{{ t }}</option>
          {% endfor %}
        </select>

        <label>Pricing Method / የዋጋ አስገባገብ ዘዴ</label>
        <select name="pricing_method" id="pricingMethod">
          <option value="per_unit">
            Price per Unit / የአንድ መለኪያ ዋጋ
          </option>
          <option value="total_stock">
            Total Stock Price / የጠቅላላ ዕቃ ዋጋ
          </option>
        </select>

        <label>Available Stock / የዕቃ መጠን</label>
        <input
          type="number"
          name="stock_quantity"
          id="stockQuantity"
          min="0.01"
          step="0.01"
          value="1"
          required>

        <label id="priceLabel">Retail Price per Unit (ETB)</label>
        <input
          type="number"
          name="price"
          id="retailPrice"
          min="0.01"
          step="0.01"
          required>

        <div id="wholesaleFields" style="display:none">

          <h3>Wholesale Settings / የጅምላ ሽያጭ</h3>

          <label>Wholesale Price per Unit (ETB)</label>
          <input
            type="number"
            name="wholesale_price"
            id="wholesalePrice"
            min="0"
            step="0.01"
            value="0">

          <label>Minimum Wholesale Quantity</label>
          <input
            type="number"
            name="wholesale_min_quantity"
            min="0.01"
            step="0.01"
            value="1">

        </div>

        <div class="card">
          <h3>Automatic Price Preview / የዋጋ ስሌት</h3>
          <p id="pricePreview">Enter quantity and price.</p>
        </div>

        <label>Location / አካባቢ</label>
        <input name="location" placeholder="Addis Ababa, Bole..." required>

        <label>Description / መግለጫ</label>
        <textarea name="description" rows="4"></textarea>

        <label>Product Photo / የዕቃ ፎቶ</label>
        <input
          type="file"
          name="image"
          accept=".jpg,.jpeg,.png,.webp">

        <button class="publish-btn" type="submit">
          Publish Product / ዕቃውን አስገባ
        </button>

      </form>
    </div>

    <script>
    const saleType = document.getElementById("saleType");
    const pricingMethod = document.getElementById("pricingMethod");
    const stockQuantity = document.getElementById("stockQuantity");
    const retailPrice = document.getElementById("retailPrice");
    const wholesaleFields = document.getElementById("wholesaleFields");
    const pricePreview = document.getElementById("pricePreview");
    const priceLabel = document.getElementById("priceLabel");

    function updateProductPreview() {

        const type = saleType.value;
        const method = pricingMethod.value;

        wholesaleFields.style.display =
            (type.includes("Wholesale") || type.includes("Both"))
            ? "block" : "none";

        priceLabel.textContent =
            method === "total_stock"
            ? "Total Price for All Stock (ETB)"
            : "Retail Price per Unit (ETB)";

        const quantity = parseFloat(stockQuantity.value);
        const enteredPrice = parseFloat(retailPrice.value);

        if (quantity > 0 && enteredPrice > 0) {

            const unitPrice = method === "total_stock"
                ? enteredPrice / quantity
                : enteredPrice;

            const wholeItemPrice = unitPrice * quantity;

            pricePreview.innerHTML =
                "<b>Unit Price:</b> " +
                unitPrice.toFixed(2) + " ETB / unit<br>" +

                "<b>Whole Item Price:</b> " +
                wholeItemPrice.toFixed(2) + " ETB<br>" +

                "<b>Total Stock Value:</b> " +
                wholeItemPrice.toFixed(2) + " ETB";

        } else {
            pricePreview.textContent = "Enter quantity and price.";
        }
    }

    saleType.addEventListener("change", updateProductPreview);
    pricingMethod.addEventListener("change", updateProductPreview);
    stockQuantity.addEventListener("input", updateProductPreview);
    retailPrice.addEventListener("input", updateProductPreview);

    updateProductPreview();
    </script>

    """,
    categories=PRODUCT_CATEGORIES,
    units=PRODUCT_UNITS,
    sale_types=SALE_TYPES
    )

    # ---------------- SHOPPING CART ----------------

@app.route("/add-to-cart/<int:product_id>", methods=["POST"])
@login_required
def add_to_cart(product_id):

    with get_db() as db:
        product = db.execute("""
            SELECT id, name, stock_quantity, status, user_id
            FROM products
            WHERE id = ?
        """, (product_id,)).fetchone()

    if not product or product["status"] != "Available":
        flash("Product is unavailable.")
        return redirect(url_for("home"))

    if product["user_id"] == session["user_id"]:
        flash("You cannot buy your own product.")
        return redirect(url_for("product_detail", product_id=product_id))

    try:
        quantity = float(request.form.get("quantity", "1"))
        if quantity <= 0:
            raise ValueError()
    except ValueError:
        flash("Enter a valid quantity.")
        return redirect(url_for("product_detail", product_id=product_id))

    cart = session.get("cart", {})
    key = str(product_id)

    new_quantity = float(cart.get(key, 0)) + quantity

    if new_quantity > product["stock_quantity"]:
        flash("Quantity exceeds available stock.")
        return redirect(url_for("product_detail", product_id=product_id))

    cart[key] = new_quantity
    session["cart"] = cart
    session.modified = True

    flash(product["name"] + " added to cart.")
    return redirect(url_for("cart"))


@app.route("/cart")
@login_required
def cart():

    cart_data = session.get("cart", {})
    items = []
    grand_total = 0

    with get_db() as db:
        for product_id, quantity in cart_data.items():

            p = db.execute("""
                SELECT * FROM products
                WHERE id = ? AND status = 'Available'
            """, (int(product_id),)).fetchone()

            if not p:
                continue

            quantity = float(quantity)

            if quantity > p["stock_quantity"]:
                quantity = p["stock_quantity"]

            sale_type = p["sale_type"] or ""

            if "Wholesale" in sale_type and "Both" not in sale_type:
                unit_price = p["wholesale_price"] or p["price"]
            elif (
                "Both" in sale_type
                and quantity >= p["wholesale_min_quantity"]
            ):
                unit_price = p["wholesale_price"] or p["price"]
            else:
                unit_price = p["price"]

            total = quantity * unit_price
            grand_total += total

            items.append({
                "id": p["id"],
                "name": p["name"],
                "code": p["product_code"] or f"{p['id']:03d}",
                "unit": p["unit"],
                "quantity": quantity,
                "stock": p["stock_quantity"],
                "unit_price": unit_price,
                "total": total
            })

    return page("Shopping Cart", """
    <div class="card">
      <h2>Shopping Cart / የግዢ ዕቃዎች</h2>

      <div style="overflow-x:auto">
      <table>
        <thead>
          <tr>
            <th>Product ID</th>
            <th>Product</th>
            <th>Quantity</th>
            <th>Unit Price</th>
            <th>Total</th>
            <th>Action</th>
          </tr>
        </thead>
        <tbody>
        {% for item in items %}
          <tr>
            <td>{{ item.code }}</td>
            <td>{{ item.name }}</td>
            <td>{{ item.quantity }} {{ item.unit }}</td>
            <td>{{ "{:,.2f}".format(item.unit_price) }} ETB</td>
            <td>{{ "{:,.2f}".format(item.total) }} ETB</td>
            <td>
              <form method="POST"
                    action="/remove-from-cart/{{ item.id }}">
                <button style="background:#b42318">Remove</button>
              </form>
            </td>
          </tr>
        {% else %}
          <tr><td colspan="6">Your cart is empty.</td></tr>
        {% endfor %}
        </tbody>
        <tfoot>
          <tr>
            <td colspan="4">GRAND TOTAL</td>
            <td colspan="2" class="price">
              {{ "{:,.2f}".format(grand_total) }} ETB
            </td>
          </tr>
        </tfoot>
      </table>
      </div>

      <p>
        <a class="btn" href="/">Continue Shopping</a>
      </p>

      {% if items %}
        <form method="POST" action="/checkout">
          <label>Message to Seller</label>
          <textarea name="message"></textarea>
          <button class="publish-btn">
            Place All Orders / ሁሉንም አዝዝ
          </button>
        </form>
      {% endif %}
    </div>
    """, items=items, grand_total=grand_total)


@app.route("/remove-from-cart/<int:product_id>", methods=["POST"])
@login_required
def remove_from_cart(product_id):

    cart = session.get("cart", {})
    cart.pop(str(product_id), None)

    session["cart"] = cart
    session.modified = True

    flash("Product removed from cart.")
    return redirect(url_for("cart"))



# ---------------- PRODUCT DETAILS ----------------

@app.route("/product/<int:product_id>")
def product_detail(product_id):

    with get_db() as db:

        p = db.execute("""
            SELECT products.*,
                   COALESCE(users.name, users.username, 'Seller')
                       AS seller_name,
                   users.phone AS seller_phone
            FROM products
            LEFT JOIN users
                ON COALESCE(products.user_id, products.seller_id) = users.id
            WHERE products.id = ?
        """, (product_id,)).fetchone()

    if not p:
        return "Product not found", 404

    if p["status"] not in ("Available", "Active"):
        return "This product is no longer available.", 404

    stock = p["stock_quantity"] or p["stock"] or 0
    unit = p["unit"] or "Piece"
    price = p["price"] or 0
    whole_item_price = price * stock

    return page("Product Details", """

    <div class="card">

      {% if p.image %}
        <img
          style="width:100%;max-height:400px;object-fit:contain"
          src="{{ url_for('static', filename='uploads/' + p.image) }}"
          alt="{{ p.name }}">
      {% endif %}

      <h1>{{ p.name }}</h1>

      <p>
        <b>Unit Price:</b>
        {{ "{:,.2f}".format(p.price or 0) }}
        ETB / {{ p.unit or "Piece" }}
      </p>

      <p class="price">
        <b>Whole Item Price (all available stock):</b>
        {{ "{:,.2f}".format(
            (p.price or 0) *
            (p.stock_quantity or p.stock or 0)
        ) }} ETB
      </p>

      {% if p.wholesale_price and p.wholesale_price > 0 %}

        <p>
          <b>Wholesale Price:</b>
          {{ "{:,.2f}".format(p.wholesale_price) }}
          ETB / {{ p.unit or "Piece" }}
        </p>

        <p>
          <b>Minimum Wholesale Quantity:</b>
          {{ p.wholesale_min_quantity or p.min_wholesale_qty or 1 }}
          {{ p.unit or "Piece" }}
        </p>

      {% endif %}

      <p><b>Category:</b> {{ p.category }}</p>

      <p><b>Unit:</b> {{ p.unit or "Piece" }}</p>

      <p>
        <b>Selling type:</b>
        {{ p.sale_type or p.selling_type or "Retail" }}
      </p>

      <p>
        <b>Available stock:</b>
        {{ p.stock_quantity or p.stock or 0 }}
        {{ p.unit or "Piece" }}
      </p>

      <p><b>Description:</b> {{ p.description }}</p>

      <p><b>Location:</b> {{ p.location }}</p>

      <hr>

      <h3>Seller Information / የሻጭ መረጃ</h3>

      <p>{{ p.seller_name }}</p>

      {% if p.seller_phone %}

        <p>{{ p.seller_phone }}</p>

        <a class="btn"
           href="tel:{{ p.seller_phone }}">
           Call Seller
        </a>

        <a class="btn"
           href="https://wa.me/{{ p.seller_phone|replace('+','')|replace(' ','') }}">
           WhatsApp Seller
        </a>

      {% else %}

        <p>Seller phone number not available.</p>

      {% endif %}

      {% if session.get('user_id')
            and session.get('user_id') != (p.user_id or p.seller_id) %}

        <p>
          <a class="btn" href="/order/{{ p.id }}">
            Order Now / አዝዝ
          </a>
        </p>

      {% endif %}

      <p>
        <a href="/" class="btn">Back to Products</a>
      </p>

    </div>

    """, p=p)


# ---------------- PLACE ORDER ----------------

@app.route("/order/<int:product_id>", methods=["GET", "POST"])
@login_required
def place_order(product_id):

    with get_db() as db:
        p = db.execute("""
            SELECT * FROM products
            WHERE id=? AND status='Available'
        """, (product_id,)).fetchone()

    if not p:
        return "Product unavailable", 404

    if p["user_id"] == session["user_id"]:
        flash("You cannot order your own product.")
        return redirect(url_for("home"))

    if request.method == "POST":

        message = request.form.get("message", "").strip()

        try:
            quantity = float(request.form.get("quantity", "1"))

            if quantity <= 0 or quantity > p["stock_quantity"]:
                raise ValueError()

        except (ValueError, TypeError):
            flash("Enter a valid quantity within available stock.")
            return redirect(url_for("place_order", product_id=product_id))

        sale_type = p["sale_type"] or "Retail / ችርቻሮ"

        # Select the correct price
        if "Wholesale" in sale_type and "Both" not in sale_type:
            unit_price = p["wholesale_price"] or p["price"]

        elif "Both" in sale_type and quantity >= p["wholesale_min_quantity"]:
            unit_price = p["wholesale_price"] or p["price"]

        else:
            unit_price = p["price"]

        total_price = unit_price * quantity

        with get_db() as db:

            # Reduce stock only if enough stock remains
            result = db.execute("""
                UPDATE products
                SET stock_quantity = stock_quantity - ?
                WHERE id = ?
                AND status = 'Available'
                AND stock_quantity >= ?
            """, (quantity, product_id, quantity))

            if result.rowcount != 1:
                flash("Not enough stock available.")
                return redirect(url_for("home"))

            buyer = db.execute(
                "SELECT name, phone FROM users WHERE id = ?",
                (session["user_id"],)
            ).fetchone()

            order_cursor = db.execute("""
                INSERT INTO orders
                (
                    product_id, buyer_id, seller_id,
                    quantity, message, unit_price,
                    buyer_name, buyer_phone, total_amount
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                product_id,
                session["user_id"],
                p["user_id"],
                quantity,
                message,
                unit_price,
                buyer["name"],
                buyer["phone"],
                total_price
            ))
            order_id = order_cursor.lastrowid
            order_number = f"ORD-{order_id:06d}"
            db.execute(
                "UPDATE orders SET order_number = ? WHERE id = ?",
                (order_number, order_id)
            )

        flash(
            "Order " + order_number + " submitted! Total: "
            + format(total_price, ",.2f")
            + " ETB"
        )

        return redirect(url_for("my_orders"))

    return page("Place Order", """
    <div class="card">

      <h2>Place Order / ትዕዛዝ ያስገቡ</h2>

      <h3>{{ p.name }}</h3>

      <p>Unit Price:
        <b>{{ "{:,.2f}".format(p.price) }} ETB / {{ p.unit or "Piece" }}</b>
      </p>
      <p>Whole Item Price (all available stock):
        <b>{{ "{:,.2f}".format((p.price or 0) * (p.stock_quantity or 0)) }} ETB</b>
      </p>

      {% if p.wholesale_price and p.wholesale_price > 0 %}
        <p>Wholesale price:
          <b>{{ "{:,.2f}".format(p.wholesale_price) }} ETB / {{ p.unit }}</b>
        </p>
        <p>Minimum wholesale quantity:
          {{ p.wholesale_min_quantity }} {{ p.unit }}
        </p>
      {% endif %}

      <p>Available stock:
        <b>{{ p.stock_quantity }} {{ p.unit }}</b>
      </p>

      <form method="POST">

        <label>Quantity / የሚፈልጉት መጠን</label>

        <input
          type="number"
          name="quantity"
          id="orderQuantity"
          min="0.01"
          max="{{ p.stock_quantity }}"
          step="0.01"
          value="1"
          required>

        <p id="orderTotal" class="price"></p>

        <label>Message to Seller / ለሻጩ መልዕክት</label>
        <textarea name="message"></textarea>

        <button type="submit">
          Confirm Order / ትዕዛዝ አረጋግጥ
        </button>

      </form>
    </div>

    <script>
    const quantityInput = document.getElementById("orderQuantity");
    const totalDisplay = document.getElementById("orderTotal");

    const retailPrice = {{ p.price|tojson }};
    const wholesalePrice = {{ p.wholesale_price|default(0)|tojson }};
    const minimumWholesale = {{ p.wholesale_min_quantity|default(1)|tojson }};
    const saleType = {{ (p.sale_type or "")|tojson }};
    const unit = {{ (p.unit or "Piece")|tojson }};

    function calculateOrder() {

        const quantity = parseFloat(quantityInput.value);

        let price = retailPrice;

        if (saleType.includes("Wholesale") && !saleType.includes("Both")) {
            price = wholesalePrice > 0 ? wholesalePrice : retailPrice;
        } else if (
            saleType.includes("Both") &&
            quantity >= minimumWholesale
        ) {
            price = wholesalePrice > 0 ? wholesalePrice : retailPrice;
        }

        if (quantity > 0) {
            totalDisplay.textContent =
                "Unit Price: " + price.toFixed(2) + " ETB / " + unit +
                " | Total Price: " + (quantity * price).toFixed(2) + " ETB";
        } else {
            totalDisplay.textContent = "";
        }
    }

    quantityInput.addEventListener("input", calculateOrder);
    calculateOrder();
    </script>

    """, p=p)

# ---------------- BUYER ORDERS ----------------

@app.route("/my-orders")
@login_required
def my_orders():

    with get_db() as db:
        orders = db.execute("""
            SELECT orders.*,
                   products.name AS product_name,
                   products.price AS product_price,
                   products.unit,
                   users.name AS seller_name
            FROM orders
            JOIN products ON orders.product_id = products.id
            JOIN users ON orders.seller_id = users.id
            WHERE orders.buyer_id = ?
            ORDER BY orders.id DESC
        """, (session["user_id"],)).fetchall()

    return page("My Orders", """
    <div class="card">
      <h2>My Orders / የእኔ ትዕዛዞች</h2>
      {% for o in orders %}
        {% set unit_price = o.unit_price if o.unit_price and o.unit_price > 0 else o.product_price %}
        <hr>
        <h3>{{ o.product_name }}</h3>
        <p><b>Order Number:</b> {{ o.order_number or ("ORD-%06d"|format(o.id)) }}</p>
        <p><b>Order Date:</b> {{ o.created_at }}</p>
        <p>Seller: {{ o.seller_name }}</p>
        <p>Quantity: {{ o.quantity }} {{ o.unit or "Piece" }}</p>
        <p>Unit Price: {{ "{:,.2f}".format(unit_price) }} ETB</p>
        <p><b>Order Total: {{ "{:,.2f}".format(o.total_amount if o.total_amount and o.total_amount > 0 else unit_price * o.quantity) }} ETB</b></p>
        <p>Status: <b>{{ o.status }}</b></p>
        {% if o.status == 'Pending' %}
          <form method="POST" action="/cancel-order/{{ o.id }}"
                onsubmit="return confirm('Cancel this order?');">
            <button type="submit" style="background:#b42318">Cancel Order</button>
          </form>
        {% endif %}
      {% else %}
        <p>No orders yet.</p>
      {% endfor %}
    </div>
    """, orders=orders)


@app.route("/cancel-order/<int:order_id>", methods=["POST"])
@login_required
def cancel_order(order_id):
    with get_db() as db:
        order = db.execute("""
            SELECT id, product_id, quantity, status, stock_returned
            FROM orders
            WHERE id = ? AND buyer_id = ?
        """, (order_id, session["user_id"])).fetchone()

        if not order:
            flash("Order not found.")
            return redirect(url_for("my_orders"))

        if order["status"] != "Pending":
            flash("Only Pending orders can be cancelled by the customer.")
            return redirect(url_for("my_orders"))

        db.execute(
            "UPDATE orders SET status='Cancelled' WHERE id=? AND buyer_id=?",
            (order_id, session["user_id"])
        )
        if not order["stock_returned"]:
            db.execute("""
                UPDATE products
                SET stock_quantity = COALESCE(stock_quantity, 0) + ?
                WHERE id = ?
            """, (order["quantity"], order["product_id"]))
            db.execute(
                "UPDATE orders SET stock_returned=1 WHERE id=?",
                (order_id,)
            )

    flash("Order cancelled and stock returned.")
    return redirect(url_for("my_orders"))


# ---------------- SELLER ORDERS ----------------

@app.route("/seller-orders")
@login_required
def seller_orders():

    with get_db() as db:
        orders = db.execute("""
            SELECT orders.*,
                   products.name AS product_name,
                   products.price AS product_price,
                   products.unit,
                   COALESCE(orders.buyer_name, users.name) AS buyer_name,
                   COALESCE(orders.buyer_phone, users.phone) AS buyer_phone
            FROM orders
            JOIN products ON orders.product_id = products.id
            JOIN users ON orders.buyer_id = users.id
            WHERE orders.seller_id = ?
            ORDER BY orders.id DESC
        """, (session["user_id"],)).fetchall()

    return page("Seller Orders", """
    <div class="card">
      <h2>Customer Orders / የደንበኞች ትዕዛዝ</h2>
      {% for o in orders %}
        {% set unit_price = o.unit_price if o.unit_price and o.unit_price > 0 else o.product_price %}
        <hr>
        <h3>{{ o.product_name }}</h3>
        <p><b>Order Number:</b> {{ o.order_number or ("ORD-%06d"|format(o.id)) }}</p>
        <p><b>Order Date:</b> {{ o.created_at }}</p>
        <p>Buyer: {{ o.buyer_name }}</p>
        <p>Phone: {{ o.buyer_phone }}</p>
        <p>Quantity: {{ o.quantity }} {{ o.unit or "Piece" }}</p>
        <p>Unit Price: {{ "{:,.2f}".format(unit_price) }} ETB</p>
        <p><b>Order Total: {{ "{:,.2f}".format(o.total_amount if o.total_amount and o.total_amount > 0 else unit_price * o.quantity) }} ETB</b></p>
        <p>Message: {{ o.message or "No message" }}</p>
        <p>Status: <b>{{ o.status }}</b></p>

        {% if o.status == 'Pending' %}
          <form method="POST" action="/update-order/{{ o.id }}" style="display:inline">
            <input type="hidden" name="status" value="Accepted">
            <button type="submit">Accept Order</button>
          </form>
          <form method="POST" action="/update-order/{{ o.id }}" style="display:inline">
            <input type="hidden" name="status" value="Rejected">
            <button type="submit" style="background:#b42318">Reject Order</button>
          </form>
        {% elif o.status == 'Accepted' %}
          <form method="POST" action="/update-order/{{ o.id }}">
            <input type="hidden" name="status" value="Processing">
            <button type="submit">Start Processing</button>
          </form>
        {% elif o.status == 'Processing' %}
          <form method="POST" action="/update-order/{{ o.id }}">
            <input type="hidden" name="status" value="Shipped">
            <button type="submit">Mark as Shipped</button>
          </form>
        {% elif o.status == 'Shipped' %}
          <form method="POST" action="/update-order/{{ o.id }}">
            <input type="hidden" name="status" value="Delivered">
            <button type="submit">Mark as Delivered</button>
          </form>
        {% endif %}
      {% else %}
        <p>No customer orders yet.</p>
      {% endfor %}
    </div>
    """, orders=orders)


@app.route("/update-order/<int:order_id>", methods=["POST"])
@login_required
def update_order(order_id):
    new_status = request.form.get("status", "").strip()
    transitions = {
        "Pending": ["Accepted", "Rejected"],
        "Accepted": ["Processing"],
        "Processing": ["Shipped"],
        "Shipped": ["Delivered"],
    }

    with get_db() as db:
        order = db.execute("""
            SELECT id, product_id, quantity, status, stock_returned
            FROM orders
            WHERE id = ? AND seller_id = ?
        """, (order_id, session["user_id"])).fetchone()

        if not order:
            flash("Order not found or you are not allowed to update it.")
            return redirect(url_for("seller_orders"))

        if new_status not in transitions.get(order["status"], []):
            flash("This order status change is not allowed.")
            return redirect(url_for("seller_orders"))

        db.execute("""
            UPDATE orders SET status = ?
            WHERE id = ? AND seller_id = ?
        """, (new_status, order_id, session["user_id"]))

        if new_status == "Rejected" and not order["stock_returned"]:
            db.execute("""
                UPDATE products
                SET stock_quantity = COALESCE(stock_quantity, 0) + ?
                WHERE id = ?
            """, (order["quantity"], order["product_id"]))
            db.execute(
                "UPDATE orders SET stock_returned=1 WHERE id=?",
                (order_id,)
            )

    flash("Order status updated to " + new_status + ".")
    return redirect(url_for("seller_orders"))


# ---------------- ERROR HANDLERS ----------------

@app.errorhandler(413)
def file_too_large(error):
    return "Image is too large. Maximum size is 5 MB.", 413


@app.route("/health")
def health():
    return {"status": "ok", "app": "FAST EXCHANGE ADDIS"}


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
            debug=False)
