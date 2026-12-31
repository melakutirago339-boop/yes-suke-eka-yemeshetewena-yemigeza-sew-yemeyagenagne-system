import os
import sqlite3
import uuid
import math
from contextlib import contextmanager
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
PRODUCT_CATEGORIES = [
    'Food & Groceries', 'Pasta & Macaroni', 'Flour & Sugar',
    'Rice & Grains', 'Pulses & Legumes', 'Nuts & Snacks',
    'Spices & Seasonings', 'Cooking Oil', 'Salt & Seasonings',
    'Bath & Body Soap', 'Laundry & Cleaning', 'Laundry Soap',
    'Shampoo', 'Hair Care', 'Soft Drinks', 'Juice & Beverages',
    'Agriculture & Seeds', 'Livestock & Animal Products',
    'Electronics', 'Phones', 'Computers', 'Cars & Motorcycles',
    'Houses & Buildings', 'Land', 'Clothing', 'Shoes',
    'Furniture & Household', 'Machinery & Equipment',
    'Construction Materials', 'Beauty & Personal Care', 'Other'
]
PRODUCT_UNITS = ["Piece", "kg", "gram", "quintal", "ton", "liter", "ml",
                 "pack", "carton", "bag", "bottle", "set", "meter", "pair"]
SALE_TYPES = ["Retail / ችርቻሮ", "Wholesale / ጅምላ", "Both / ሁለቱም"]
PACKAGE_UNITS = ["liter", "ml", "kg", "gram", "piece"]



# ---------------- DATABASE ----------------


from contextlib import contextmanager


@contextmanager
def get_db():

    conn = sqlite3.connect(
        DB_PATH,
        timeout=30
    )

    conn.row_factory = sqlite3.Row

    try:
        yield conn
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def add_column_if_missing(conn, table, column, definition):
    columns = [
        row["name"]
        for row in conn.execute(
            f"PRAGMA table_info({table})"
        ).fetchall()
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

        user_columns = {
            "username": "TEXT",
            "name": "TEXT",
            "email": "TEXT",
            "phone": "TEXT",
            "password": "TEXT",
            "created_at": "TEXT"
        }

        for column, definition in user_columns.items():
            add_column_if_missing(
                conn, "users", column, definition
            )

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
                package_size REAL DEFAULT 1,
                package_unit TEXT DEFAULT '',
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
            "package_size": "REAL DEFAULT 1",
            "package_unit": "TEXT DEFAULT ''",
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
            add_column_if_missing(
                conn, "products", column, definition
            )

        # Migrate seller IDs without deleting old data.
        conn.execute("""
            UPDATE products
            SET user_id = seller_id
            WHERE user_id IS NULL
              AND seller_id IS NOT NULL
        """)

        conn.execute("""
            UPDATE products
            SET seller_id = user_id
            WHERE seller_id IS NULL
              AND user_id IS NOT NULL
        """)

        # Synchronize old and new stock columns.
        conn.execute("""
            UPDATE products
            SET stock_quantity = stock
            WHERE COALESCE(stock_quantity, 0) = 0
              AND COALESCE(stock, 0) > 0
        """)

        conn.execute("""
            UPDATE products
            SET stock = stock_quantity
            WHERE COALESCE(stock, 0) = 0
              AND COALESCE(stock_quantity, 0) > 0
        """)

        # Migrate old sale type values.
        conn.execute("""
            UPDATE products
            SET sale_type = selling_type
            WHERE selling_type IS NOT NULL
              AND selling_type != ''
              AND (
                  sale_type IS NULL
                  OR sale_type = ''
                  OR (
                      sale_type = 'Retail'
                      AND selling_type != 'Retail'
                  )
              )
        """)

        conn.execute("""
            UPDATE products
            SET selling_type = sale_type
            WHERE sale_type IS NOT NULL
              AND sale_type != ''
              AND (
                  selling_type IS NULL
                  OR selling_type = ''
              )
        """)

        # Migrate wholesale minimum quantity.
        conn.execute("""
            UPDATE products
            SET wholesale_min_quantity = min_wholesale_qty
            WHERE min_wholesale_qty IS NOT NULL
              AND min_wholesale_qty > 0
              AND (
                  wholesale_min_quantity IS NULL
                  OR wholesale_min_quantity <= 1
              )
        """)

        conn.execute("""
            UPDATE products
            SET min_wholesale_qty = wholesale_min_quantity
            WHERE wholesale_min_quantity IS NOT NULL
              AND wholesale_min_quantity > 0
              AND (
                  min_wholesale_qty IS NULL
                  OR min_wholesale_qty <= 1
              )
        """)

        # Normalize missing product values.
        conn.execute("""
            UPDATE products
            SET status = 'Active'
            WHERE status IS NULL OR status = ''
        """)

        conn.execute("""
            UPDATE products
            SET stock = 0
            WHERE stock IS NULL
        """)

        conn.execute("""
            UPDATE products
            SET stock_quantity = 0
            WHERE stock_quantity IS NULL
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
            add_column_if_missing(
                conn, "orders", column, definition
            )

        # Synchronize old and new total columns.
        conn.execute("""
            UPDATE orders
            SET total_amount = total_price
            WHERE COALESCE(total_amount, 0) = 0
              AND COALESCE(total_price, 0) > 0
        """)

        conn.execute("""
            UPDATE orders
            SET total_price = total_amount
            WHERE COALESCE(total_price, 0) = 0
              AND COALESCE(total_amount, 0) > 0
        """)

        # Restore missing order numbers for old orders.
        conn.execute("""
            UPDATE orders
            SET order_number = 'ORD-' || printf('%06d', id)
            WHERE order_number IS NULL
               OR order_number = ''
        """)

        conn.execute("""
            UPDATE orders
            SET status = 'Pending'
            WHERE status IS NULL OR status = ''
        """)

        conn.execute("""
            UPDATE orders
            SET stock_returned = 0
            WHERE stock_returned IS NULL
        """)

        conn.execute("""
            UPDATE orders
            SET quantity = 1
            WHERE quantity IS NULL OR quantity <= 0
        """)

        # ---------------- INDEXES ----------------

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_orders_order_number
            ON orders(order_number)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_orders_buyer_id
            ON orders(buyer_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_orders_seller_id
            ON orders(seller_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_products_user_id
            ON products(user_id)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_products_seller_id
            ON products(seller_id)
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


def is_finite_positive(value):
    """Return True only for a finite number greater than zero."""
    try:
        number = float(value)
        return math.isfinite(number) and number > 0
    except (TypeError, ValueError, OverflowError):
        return False


def calculate_product_unit_price(product, quantity):
    """Calculate a safe retail/wholesale unit price for an order."""
    if not is_finite_positive(quantity):
        raise ValueError("Please enter a valid quantity.")

    sale_type = (
        product["sale_type"]
        or product["selling_type"]
        or "Retail"
    )
    minimum_qty = float(
        product["wholesale_min_quantity"]
        or product["min_wholesale_qty"]
        or 1
    )
    retail_price = float(product["price"] or 0)
    wholesale_price = float(product["wholesale_price"] or 0)

    if not math.isfinite(retail_price) or retail_price <= 0:
        raise ValueError("This product has an invalid retail price.")
    if not math.isfinite(minimum_qty) or minimum_qty <= 0:
        raise ValueError("This product has an invalid wholesale minimum.")

    if "Wholesale" in sale_type and "Both" not in sale_type:
        if quantity < minimum_qty:
            raise ValueError(
                f"Minimum wholesale quantity is {minimum_qty:g}."
            )
        if not math.isfinite(wholesale_price) or wholesale_price <= 0:
            raise ValueError("Wholesale price is not configured correctly.")
        return wholesale_price

    if "Both" in sale_type and quantity >= minimum_qty:
        if wholesale_price > 0 and math.isfinite(wholesale_price):
            return wholesale_price

    return retail_price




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
    padding: 8px 10px;
    display: inline-block;
    border-radius: 4px;
}

nav a:hover {
    background: #28527f;
    text-decoration: none;
}

.logo {
    font-size: 21px;
    font-weight: bold;
    color: #70e0b0;
}

/* Cart navigation link */
.cart-link {
    background: #217346;
    color: white !important;
    font-weight: bold;
    border: 1px solid #70ad47;
}

.cart-link:hover {
    background: #185c37;
}

/* Main container */
.container {
    max-width: 1450px;
    margin: 20px auto;
    padding: 12px;
}

.card {
    background: white;
    border: 1px solid #b8c5d1;
    border-radius: 4px;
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

/* Tables */
.table-responsive {
    width: 100%;
    overflow-x: auto;
}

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

/* Forms */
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
    border-radius: 4px;
    background: white;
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
    border-radius: 4px;
    text-decoration: none;
    display: inline-block;
    cursor: pointer;
    font-weight: bold;
    font-size: 14px;
}

button:hover, .btn:hover {
    background: #185c37;
}

.btn-danger {
    background: #c0392b;
    border-color: #962d22;
}

.btn-danger:hover {
    background: #962d22;
}

.btn-secondary {
    background: #526579;
    border-color: #394b5c;
}

.btn-secondary:hover {
    background: #394b5c;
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
    border-radius: 4px;
}

/* Product cards */
.grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
    gap: 12px;
}

.grid .card {
    margin: 0;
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
    border-radius: 4px;
    background: white;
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

/* Order forms */
form[onsubmit] {
    margin-top: 10px;
}

/* Cart */
.cart-total {
    background: #e2f0d9;
    padding: 18px;
    border: 1px solid #70ad47;
    border-radius: 4px;
    margin-top: 18px;
    font-size: 20px;
    font-weight: bold;
}

.cart-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 15px;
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
        overflow-x: auto;
    }

    nav {
        padding: 12px;
        align-items: flex-start;
    }

    nav div {
        display: flex;
        flex-wrap: wrap;
        gap: 5px;
    }

    nav a {
        margin: 2px;
        padding: 7px;
    }

    form:has(input[name="search"]) {
        grid-template-columns: 1fr;
    }

    table {
        min-width: 650px;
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

    .cart-actions button,
    .cart-actions .btn {
        width: 100%;
        text-align: center;
    }
}
</style>
"""




def page(title, template, **data):
    body = render_template_string(template, **data)

    cart = session.get("cart", {})
    cart_count = len(cart)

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

            <a href="/cart" class="cart-link">
              🛒 Cart ({{ cart_count }})
            </a>

            <a href="/my-orders">My Orders</a>
            <a href="/seller-orders">Seller Orders</a>
            <a href="/logout">Logout</a>
          {% else %}
            <a href="/cart" class="cart-link">
              🛒 Cart ({{ cart_count }})
            </a>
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

      <footer>
        FAST EXCHANGE ADDIS | Buy • Sell • Exchange
        <br>© 2026
      </footer>

    </body>
    </html>
    """,
    title=title,
    body=body,
    style=STYLE,
    user=session.get("user_id"),
    cart_count=cart_count
    )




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
            SELECT
                id,
                name,
                unit,
                price,
                COALESCE(
                    NULLIF(stock_quantity, 0),
                    stock,
                    0
                ) AS available_stock
            FROM products
            WHERE status IN ('Available', 'Active')
            ORDER BY id ASC
        """).fetchall()

    # Calculate total stock quantity
    total_stock_quantity = sum(
        row["available_stock"] or 0
        for row in summary_products
    )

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

      <p>Whole Item Price = Unit Price × Stock.</p>

      <div style="overflow-x:auto">

        <table style="width:100%;border-collapse:collapse">

          <thead>
            <tr style="background:#edf3f8">
              <th style="padding:12px;text-align:left">
                Product / ዕቃ
              </th>

              <th style="padding:12px;text-align:right">
                Stock / ክምችት
              </th>

              <th style="padding:12px;text-align:right">
                Unit Price (ETB)
              </th>

              <th style="padding:12px;text-align:right">
                Whole Price (ETB)
              </th>
            </tr>
          </thead>

          <tbody>

            {% for item in summary_products %}

              <tr style="border-bottom:1px solid #e3eaf0">

                <td style="padding:12px">
                  {{ item.name }}
                </td>

                <td style="padding:12px;text-align:right">
                  {{ "{:,.2f}".format(item.available_stock or 0) }}
                  {{ item.unit or "Piece" }}
                </td>

                <td style="padding:12px;text-align:right">
                  {{ "{:,.2f}".format(item.price or 0) }}
                </td>

                <td style="padding:12px;text-align:right">
                  {{ "{:,.2f}".format(
                    (item.price or 0) * (item.available_stock or 0)
                  ) }}
                </td>

              </tr>

            {% else %}

              <tr>
                <td colspan="4" style="padding:12px;text-align:center">
                  No products available yet.
                </td>
              </tr>

            {% endfor %}

          </tbody>

          <tfoot>

            <tr style="background:#e8f7f1;font-weight:bold">

              <td style="padding:12px">
                TOTAL / ጠቅላላ
              </td>

              <td style="padding:12px;text-align:right">
                {{ "{:,.2f}".format(total_stock_quantity) }}
              </td>

              <td style="padding:12px;text-align:right">—</td>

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

          <p>
            Package size:
            {{ p.package_size or 1 }}
            {{ p.package_unit or p.unit or "Piece" }}
            per {{ p.unit or "Piece" }}
          </p>

          <p>Category: {{ p.category }}</p>

          <p>
            Unit: {{ p.unit or "Piece" }}
            |
            Stock: {{ p.stock_quantity or p.stock or 0 }}
          </p>

          <p>
            {{ p.sale_type or p.selling_type or "Retail" }}
          </p>

          <p class="muted">{{ p.location }}</p>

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
    total_stock_quantity=total_stock_quantity,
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




# ---------------- ADD MULTIPLE PRODUCTS - TABLE FORM ----------------

@app.route("/add-product", methods=["GET", "POST"])
@login_required
def add_product():

    if request.method == "POST":

        names = request.form.getlist("name[]")
        categories = request.form.getlist("category[]")
        units = request.form.getlist("unit[]")
        sale_types = request.form.getlist("sale_type[]")
        pricing_methods = request.form.getlist("pricing_method[]")
        quantities = request.form.getlist("stock_quantity[]")
        package_sizes = request.form.getlist("package_size[]")
        package_units = request.form.getlist("package_unit[]")
        prices = request.form.getlist("price[]")
        wholesale_prices = request.form.getlist("wholesale_price[]")
        wholesale_minimums = request.form.getlist("wholesale_min_quantity[]")
        locations = request.form.getlist("location[]")
        descriptions = request.form.getlist("description[]")
        images = request.files.getlist("image[]")

        row_count = len(names)

        if row_count == 0:
            flash("Please add at least one product.")
            return redirect(url_for("add_product"))

        all_lists = [
            categories, units, sale_types, pricing_methods,
            quantities, package_sizes, package_units, prices, wholesale_prices,
            wholesale_minimums, locations, descriptions
        ]

        if any(len(items) != row_count for items in all_lists):
            flash("Product information is incomplete.")
            return redirect(url_for("add_product"))

        if len(images) != row_count:
            flash("Product image information is invalid.")
            return redirect(url_for("add_product"))

        products_to_save = []
        total_value = 0

        # Validate every product before saving.
        try:
            for i in range(row_count):

                name = names[i].strip()
                category = categories[i].strip()
                unit = units[i].strip()
                sale_type = sale_types[i].strip()
                method = pricing_methods[i].strip()
                location = locations[i].strip()
                description = descriptions[i].strip()

                if not name or not location:
                    raise ValueError(
                        f"Row {i + 1}: Product name and location are required."
                    )

                if category not in PRODUCT_CATEGORIES:
                    raise ValueError(f"Row {i + 1}: Invalid category.")

                if unit not in PRODUCT_UNITS:
                    raise ValueError(f"Row {i + 1}: Invalid unit.")

                if sale_type not in SALE_TYPES:
                    raise ValueError(f"Row {i + 1}: Invalid selling type.")

                if method not in ["per_unit", "total_stock"]:
                    raise ValueError(f"Row {i + 1}: Invalid pricing method.")

                quantity = float(quantities[i])
                package_size = float(package_sizes[i] or 1)
                package_unit = package_units[i].strip()
                entered_price = float(prices[i])

                wholesale_price = float(
                    wholesale_prices[i] or 0
                )

                wholesale_minimum = float(
                    wholesale_minimums[i] or 1
                )

                numeric_values = (
                    quantity, package_size, entered_price, wholesale_price, wholesale_minimum
                )
                if not all(math.isfinite(value) for value in numeric_values):
                    raise ValueError(
                        f"Row {i + 1}: Enter valid finite numbers only."
                    )

                if package_size <= 0 or package_unit not in PACKAGE_UNITS:
                    raise ValueError(
                        f"Row {i + 1}: Enter a valid package size and package unit."
                    )

                if category == "Cooking Oil" and (package_unit != "liter" or not 1 <= package_size <= 5):
                    raise ValueError(
                        f"Row {i + 1}: Cooking oil container size must be 1–5 liters."
                    )

                if category in ("Juice & Beverages", "Soft Drinks") and (package_unit != "liter" or package_size > 20):
                    raise ValueError(
                        f"Row {i + 1}: Juice and soft-drink package size must be in liters and no more than 20 liters."
                    )

                if quantity <= 0 or entered_price <= 0:
                    raise ValueError(
                        f"Row {i + 1}: Quantity and price must be positive."
                    )

                if wholesale_price < 0 or wholesale_minimum <= 0:
                    raise ValueError(
                        f"Row {i + 1}: Invalid wholesale information."
                    )

                # Calculate actual unit price.
                if method == "total_stock":
                    unit_price = entered_price / quantity
                    stock_total = entered_price
                else:
                    unit_price = entered_price
                    stock_total = unit_price * quantity

                if "Wholesale" in sale_type and wholesale_price <= 0:
                    raise ValueError(
                        f"Row {i + 1}: Enter wholesale price."
                    )

                if "Both" in sale_type and wholesale_price <= 0:
                    raise ValueError(
                        f"Row {i + 1}: Enter wholesale price."
                    )

                # Retail-only products do not use a wholesale price.
                if "Retail" in sale_type and "Both" not in sale_type:
                    wholesale_price = 0.0

                # Compare wholesale and retail prices only when both selling
                # options are enabled. Wholesale-only products have no retail
                # selling price to compare against.
                if "Both" in sale_type and wholesale_price > unit_price:
                    raise ValueError(
                        f"Row {i + 1}: For Both selling, wholesale price "
                        f"must not exceed the retail unit price "
                        f"({unit_price:,.2f} ETB)."
                    )

                # Validate image.
                file = images[i]
                filename = None

                if file and file.filename:

                    if not allowed_file(file.filename):
                        raise ValueError(
                            f"Row {i + 1}: Only JPG, PNG and WEBP images allowed."
                        )

                    safe_name = secure_filename(file.filename)
                    filename = str(uuid.uuid4()) + "_" + safe_name

                products_to_save.append({
                    "name": name,
                    "category": category,
                    "unit": unit,
                    "sale_type": sale_type,
                    "method": method,
                    "quantity": quantity,
                    "package_size": package_size,
                    "package_unit": package_unit,
                    "price": unit_price,
                    "wholesale_price": wholesale_price,
                    "wholesale_minimum": wholesale_minimum,
                    "location": location,
                    "description": description,
                    "filename": filename,
                    "file": file,
                    "stock_total": stock_total
                })

                total_value += stock_total

        except (ValueError, TypeError, ZeroDivisionError) as error:
            flash("Product validation failed: " + str(error))
            return redirect(url_for("add_product"))

        # Save all products.
        user_id = session["user_id"]

        saved_image_paths = []
        try:
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)

            with get_db() as db:

                for p in products_to_save:

                    # Save image if provided.
                    if p["filename"]:
                        image_path = os.path.join(
                            UPLOAD_FOLDER,
                            p["filename"]
                        )
                        p["file"].save(image_path)
                        saved_image_paths.append(image_path)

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
                            package_size,
                            package_unit,
                            wholesale_price,
                            wholesale_min_quantity,
                            min_wholesale_qty,
                            pricing_method
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        user_id,
                        user_id,
                        p["name"],
                        p["category"],
                        p["description"],
                        p["price"],
                        p["location"],
                        p["filename"],
                        p["unit"],
                        p["sale_type"],
                        p["sale_type"],
                        p["quantity"],
                        p["quantity"],
                        p["package_size"],
                        p["package_unit"],
                        p["wholesale_price"],
                        p["wholesale_minimum"],
                        p["wholesale_minimum"],
                        p["method"]
                    ))

        except (sqlite3.Error, OSError, ValueError, TypeError) as error:
            # Database writes are rolled back by get_db(); remove any images
            # saved for this batch so orphan files are not left behind.
            for image_path in saved_image_paths:
                try:
                    if os.path.isfile(image_path):
                        os.remove(image_path)
                except OSError:
                    app.logger.exception("Could not remove orphan image: %s", image_path)

            flash("Could not save products: " + str(error))
            return redirect(url_for("add_product"))

        flash(
            f"{row_count} products published successfully! "
            f"Total stock value: {total_value:,.2f} ETB."
        )

        return redirect(url_for("home"))

    return page("Add Products", """

    <div class="card" style="max-width:100%;">

      <h2>Add Multiple Products / ብዙ ዕቃዎችን ያስገቡ</h2>

      <p>
        Enter each product in one row.
        Add more rows whenever needed.
      </p>

      <div style="overflow-x:auto;">

        <table id="productTable"
               style="min-width:1250px;width:100%;">

          <thead>
            <tr>
              <th>No.</th>
              <th>Product Name</th>
              <th>Category</th>
              <th>Unit</th>
              <th>Selling Type</th>
              <th>Pricing Method</th>
              <th>Stock (Packages)</th>
              <th>Package Size</th>
              <th>Package Unit</th>
              <th>Unit Price / Entered Price</th>
              <th>Wholesale Price</th>
              <th>Retail Total</th>
              <th>Wholesale Total</th>
              <th>Location</th>
              <th>Description</th>
              <th>Photo</th>
              <th>Action</th>
            </tr>
          </thead>

          <tbody id="productRows">

            <tr class="product-row">

              <td class="row-number">1</td>

              <td>
                <input name="name[]"
                       placeholder="Rice"
                       required>
              </td>

              <td>
                <select name="category[]" required>
                  <option value="">Select</option>
                  {% for c in categories %}
                    <option value="{{ c }}">{{ c }}</option>
                  {% endfor %}
                </select>
              </td>

              <td>
                <select name="unit[]" required>
                  {% for u in units %}
                    <option value="{{ u }}">{{ u }}</option>
                  {% endfor %}
                </select>
              </td>

              <td>
                <select name="sale_type[]" class="sale-type" required>
                  {% for t in sale_types %}
                    <option value="{{ t }}">{{ t }}</option>
                  {% endfor %}
                </select>
              </td>

              <td>
                <select name="pricing_method[]" class="pricing-method">
                  <option value="per_unit">Per Unit</option>
                  <option value="total_stock">Total Stock</option>
                </select>
              </td>

              <td>
                <input name="stock_quantity[]"
                       class="stock-quantity"
                       type="number"
                       min="0.01"
                       step="any"
                       value="1"
                       required>
              </td>

              <td>
                <input name="package_size[]"
                       type="number"
                       min="0.01"
                       step="any"
                       value="1"
                       required>
              </td>

              <td>
                <select name="package_unit[]" required>
                  {% for pu in package_units %}
                    <option value="{{ pu }}">{{ pu }}</option>
                  {% endfor %}
                </select>
              </td>

              <td>
                <input name="price[]"
                       class="entered-price"
                       type="number"
                       min="0.01"
                       step="any"
                       placeholder="Price"
                       required>
              </td>

              <td>
                <input name="wholesale_price[]"
                       class="wholesale-price"
                       type="number"
                       min="0"
                       step="any"
                       value="0">
                <input name="wholesale_min_quantity[]"
                       type="hidden"
                       value="1">
              </td>

              <td class="row-total">0.00 ETB</td>
              <td class="row-wholesale-total">0.00 ETB</td>

              <td>
                <input name="location[]"
                       placeholder="Addis Ababa"
                       required>
              </td>

              <td>
                <textarea name="description[]"
                          rows="2"
                          placeholder="Description"></textarea>
              </td>

              <td>
                <input name="image[]"
                       type="file"
                       accept=".jpg,.jpeg,.png,.webp">
              </td>

              <td>
                <button type="button"
                        class="btn-danger remove-row">
                  Delete
                </button>
              </td>

            </tr>

          </tbody>

        </table>

      </div>

      
<div class="card" style="margin-top:15px;">

    <h3>Price Summary / የዋጋ ማጠቃለያ</h3>

    <div style="overflow-x:auto;">
        <table style="width:100%; min-width:650px;">
            <thead>
                <tr>
                    <th>Product / ዕቃ</th>
                    <th>Stock / ብዛት</th>
                    <th>Unit Price / የአንድ ዋጋ</th>
                    <th>Whole Item Price / የሙሉ ዕቃ ዋጋ</th>
                </tr>
            </thead>

            <tbody id="productSummaryRows">
                <tr>
                    <td colspan="4">No products yet</td>
                </tr>
            </tbody>
        </table>
    </div>

    <hr>

    <table style="width:100%;">
        <tbody>
            <tr>
                <th>Total Products / ጠቅላላ ዕቃ</th>
                <td id="totalProducts">1</td>
            </tr>

            <tr>
                <th>Total Stock Quantity / ጠቅላላ ብዛት</th>
                <td id="totalStock">1</td>
            </tr>

            <tr>
                <th>Total Stock Value / የአክሲዮን ጠቅላላ ዋጋ</th>
                <td id="grandTotal">0.00 ETB</td>
            </tr>

            <tr>
                <th>Grand Wholesale Total / የጅምላ ጠቅላላ ዋጋ</th>
                <td id="grandWholesaleTotal">0.00 ETB</td>
            </tr>
        </tbody>
    </table>

</div>

      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:15px;">

        <button type="button"
                id="addRow"
                class="btn">
          + Add Row / ዕቃ ጨምር
        </button>

        <button type="submit"
                form="multipleProductForm"
                class="publish-btn">
          Publish All Products / ሁሉንም ዕቃዎች አስገባ
        </button>

      </div>

    </div>

    <form id="multipleProductForm"
          method="POST"
          enctype="multipart/form-data"
          style="display:none;">
    </form>

    <script>

    const table = document.getElementById("productTable");
    const rows = document.getElementById("productRows");
    const form = document.getElementById("multipleProductForm");

    // Connect table fields to the submission form
// without moving or hiding the product table.
table.querySelectorAll("input, select, textarea").forEach(field => {
    field.setAttribute("form", form.id);
});

    function formatMoney(value) {
        return Number(value || 0).toLocaleString(
            "en-US",
            {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            }
        ) + " ETB";
    }


function updateTable() {

    let grandTotal = 0;
    let grandWholesaleTotal = 0;
    let totalStock = 0;

    const allRows = rows.querySelectorAll(".product-row");

    const summaryRows = document.getElementById("productSummaryRows");

    summaryRows.innerHTML = "";

    allRows.forEach((row, index) => {

        row.querySelector(".row-number").textContent = index + 1;

        const productName =
            row.querySelector('input[name="name[]"]').value.trim()
            || "Product " + (index + 1);

        const quantity = parseFloat(
            row.querySelector(".stock-quantity").value
        ) || 0;

        const enteredPrice = parseFloat(
            row.querySelector(".entered-price").value
        ) || 0;

        const method = row.querySelector(".pricing-method").value;

        // Calculate unit price.
        const unitPrice = method === "total_stock"
            ? (quantity > 0 ? enteredPrice / quantity : 0)
            : enteredPrice;

        // Whole item price = quantity × unit price.
        const retailTotal = quantity * unitPrice;

        const saleType = row.querySelector(".sale-type").value;

        const wholesaleInput =
            row.querySelector(".wholesale-price");

        const needsWholesale =
            saleType.includes("Wholesale") ||
            saleType.includes("Both");

        wholesaleInput.required = needsWholesale;
        wholesaleInput.disabled = false;

        if (!needsWholesale) {
            wholesaleInput.value = "0";
        }

        const wholesaleUnitPrice =
            parseFloat(wholesaleInput.value) || 0;

        const wholesaleTotal = needsWholesale
            ? quantity * wholesaleUnitPrice
            : 0;

        // Update product table totals.
        row.querySelector(".row-total").textContent =
            formatMoney(retailTotal);

        row.querySelector(".row-wholesale-total").textContent =
            formatMoney(wholesaleTotal);

        // Add product to Price Summary.
        const tr = document.createElement("tr");

        const values = [
            productName,
            quantity.toLocaleString("en-US"),
            formatMoney(unitPrice),
            formatMoney(retailTotal)
        ];

        values.forEach(value => {
            const td = document.createElement("td");
            td.textContent = value;
            tr.appendChild(td);
        });

        summaryRows.appendChild(tr);

        // Calculate grand totals.
        grandTotal += retailTotal;
        grandWholesaleTotal += wholesaleTotal;
        totalStock += quantity;

    });

    // Update summary.
    document.getElementById("totalProducts").textContent =
        allRows.length;

    document.getElementById("totalStock").textContent =
        totalStock.toLocaleString("en-US");

    document.getElementById("grandTotal").textContent =
        formatMoney(grandTotal);

    document.getElementById("grandWholesaleTotal").textContent =
        formatMoney(grandWholesaleTotal);

}


    document.getElementById("addRow").addEventListener("click", function() {

        const firstRow = rows.querySelector(".product-row");
        const newRow = firstRow.cloneNode(true);

        newRow.querySelectorAll("input").forEach(input => {

            if (input.type === "file") {
                input.value = "";
            } else if (input.name === "stock_quantity[]" || input.name === "package_size[]") {
                input.value = "1";
            } else if (input.name === "wholesale_price[]") {
                input.value = "0";
            } else if (input.name === "wholesale_min_quantity[]") {
                input.value = "1";
            } else {
                input.value = "";
            }
        });

        newRow.querySelectorAll("select").forEach(select => {
            select.selectedIndex = 0;
        });

        newRow.querySelector("textarea").value = "";
       newRow.querySelector(".row-total").textContent = "0.00 ETB";

newRow.querySelector(".row-wholesale-total").textContent =
    "0.00 ETB";
        rows.appendChild(newRow);

        updateTable();
    });

    rows.addEventListener("click", function(event) {

        if (event.target.classList.contains("remove-row")) {

            const allRows = rows.querySelectorAll(".product-row");

            if (allRows.length <= 1) {
                alert("At least one product row is required.");
                return;
            }

            event.target.closest(".product-row").remove();

            updateTable();
        }
    });

    rows.addEventListener("input", updateTable);
    rows.addEventListener("change", updateTable);

    form.addEventListener("submit", function(event) {

        const allRows = rows.querySelectorAll(".product-row");

        if (allRows.length === 0) {
            event.preventDefault();
            alert("Please add a product.");
        }

    });

    updateTable();

    </script>

    """,
    categories=PRODUCT_CATEGORIES,
    units=PRODUCT_UNITS,
    sale_types=SALE_TYPES,
    package_units=PACKAGE_UNITS
    )


    
# ============================================================
# FAST EXCHANGE ADDIS
# SHOPPING CART + CHECKOUT + ORDERS
# ============================================================


# ---------------- COMMON HELPERS ----------------

def get_available_stock(product):
    """Return the correct available stock from either stock column."""
    try:
        stock_quantity = float(product["stock_quantity"] or 0)
    except (TypeError, ValueError, OverflowError):
        stock_quantity = 0

    try:
        stock = float(product["stock"] or 0)
    except (TypeError, ValueError, OverflowError):
        stock = 0

    return stock_quantity if stock_quantity > 0 else stock


def get_actual_seller_id(product):
    """Support both old and new seller ID columns."""
    return product["user_id"] or product["seller_id"]


def get_order_number(order):
    return order["order_number"] or f"ORD-{order['id']:06d}"


def restore_product_stock(db, order_item):
    """Restore stock once when an order is cancelled or rejected."""

    if order_item["stock_returned"]:
        return

    product_id = order_item["product_id"]

    if not product_id:
        db.execute("""
            UPDATE orders
            SET stock_returned = 1
            WHERE id = ?
        """, (order_item["id"],))
        return

    quantity = float(order_item["quantity"] or 0)

    if not is_finite_positive(quantity):
        raise ValueError("Invalid order quantity. Stock was not restored.")

    stock_expression = """
        CASE
            WHEN COALESCE(stock_quantity, 0) > 0
            THEN stock_quantity
            ELSE COALESCE(stock, 0)
        END
    """

    result = db.execute(f"""
        UPDATE products
        SET
            stock_quantity = ({stock_expression}) + ?,
            stock = ({stock_expression}) + ?
        WHERE id = ?
    """, (
        quantity,
        quantity,
        product_id
    ))

    if result.rowcount != 1:
        raise ValueError(
            "Product stock could not be restored. "
            "/ የዕቃውን ክምችት መመለስ አልተቻለም።"
        )

    db.execute("""
        UPDATE orders
        SET stock_returned = 1
        WHERE id = ?
          AND COALESCE(stock_returned, 0) = 0
    """, (order_item["id"],))


def get_order_items(db, order_number, selected_id, user_id, user_column):
    """Get all items belonging to one order."""

    if order_number:
        query = f"""
            SELECT id, order_number, product_id, quantity,
                   status, stock_returned
            FROM orders
            WHERE {user_column} = ?
              AND order_number = ?
            ORDER BY id
        """
        return db.execute(
            query, (user_id, order_number)
        ).fetchall()

    query = f"""
        SELECT id, order_number, product_id, quantity,
               status, stock_returned
        FROM orders
        WHERE {user_column} = ?
          AND id = ?
    """
    return db.execute(
        query, (user_id, selected_id)
    ).fetchall()


# ---------------- ADD PRODUCT TO CART ----------------

@app.route("/add-to-cart/<int:product_id>", methods=["POST"])
@login_required
def add_to_cart(product_id):

    with get_db() as db:
        product = db.execute("""
            SELECT *,
                   COALESCE(user_id, seller_id) AS actual_seller_id,
                   COALESCE(
                       NULLIF(stock_quantity, 0),
                       stock,
                       0
                   ) AS available_stock
            FROM products
            WHERE id = ?
              AND status IN ('Available', 'Active')
        """, (product_id,)).fetchone()

    if not product or float(product["available_stock"] or 0) <= 0:
        flash(
            "Product is unavailable or out of stock. "
            "/ ዕቃው አይገኝም ወይም ክምችቱ አልቋል።"
        )
        return redirect(url_for("home"))

    if product["actual_seller_id"] == session["user_id"]:
        flash(
            "You cannot buy your own product. "
            "/ የራስዎን ዕቃ መግዛት አይችሉም።"
        )
        return redirect(url_for(
            "product_detail", product_id=product_id
        ))

    try:
        quantity = float(request.form.get("quantity", "1"))

        if not is_finite_positive(quantity):
            raise ValueError()

        sale_type = (
            product["sale_type"]
            or product["selling_type"]
            or "Retail"
        )

        minimum_qty = float(
            product["wholesale_min_quantity"]
            or product["min_wholesale_qty"]
            or 1
        )

        if (
            "Wholesale" in sale_type
            and "Both" not in sale_type
            and quantity < minimum_qty
        ):
            raise ValueError(
                f"Minimum wholesale quantity is {minimum_qty:g}. "
                f"/ ዝቅተኛው የጅምላ መጠን {minimum_qty:g} ነው።"
            )

    except (ValueError, TypeError, OverflowError) as error:
        flash(str(error) or "Enter a valid quantity.")
        return redirect(url_for(
            "product_detail", product_id=product_id
        ))

    cart_data = session.get("cart", {})

    if not isinstance(cart_data, dict):
        cart_data = {}

    # One cart can contain products from one seller only.
    with get_db() as db:

        for existing_id in list(cart_data.keys()):

            try:
                existing_id = int(existing_id)
            except (TypeError, ValueError):
                continue

            existing = db.execute("""
                SELECT COALESCE(user_id, seller_id) AS seller_id
                FROM products
                WHERE id = ?
            """, (existing_id,)).fetchone()

            if (
                existing
                and existing["seller_id"] != product["actual_seller_id"]
            ):
                flash(
                    "Please checkout your current seller's products first. "
                    "One cart can contain products from one seller only. "
                    "/ እባክዎ የአሁኑን ሻጭ ዕቃዎች መጀመሪያ ይጨርሱ።"
                )
                return redirect(url_for("cart"))

    key = str(product_id)

    try:
        old_quantity = float(cart_data.get(key, 0) or 0)
        new_quantity = old_quantity + quantity
    except (TypeError, ValueError, OverflowError):
        new_quantity = quantity

    if not is_finite_positive(new_quantity):
        flash("Invalid cart quantity.")
        return redirect(url_for(
            "product_detail", product_id=product_id
        ))

    if new_quantity > float(product["available_stock"] or 0):
        flash(
            "Quantity exceeds available stock. "
            "/ ያስገቡት ብዛት ከቀረው ክምችት በላይ ነው።"
        )
        return redirect(url_for(
            "product_detail", product_id=product_id
        ))

    cart_data[key] = new_quantity

    session["cart"] = cart_data
    session.modified = True

    flash(
        product["name"]
        + " added to cart. / ወደ ቅርጫት ተጨምሯል።"
    )

    return redirect(url_for("cart"))


# ---------------- SHOPPING CART PAGE ----------------

@app.route("/cart")
@login_required
def cart():

    cart_data = session.get("cart", {})
    cart_items = []
    grand_total = 0.0

    if not isinstance(cart_data, dict):
        cart_data = {}

    with get_db() as db:

        for product_id, saved_quantity in cart_data.items():

            try:
                product_id = int(product_id)
                quantity = float(saved_quantity or 0)
            except (TypeError, ValueError, OverflowError):
                continue

            if not is_finite_positive(quantity):
                continue

            product = db.execute("""
                SELECT *,
                       COALESCE(
                           NULLIF(stock_quantity, 0),
                           stock,
                           0
                       ) AS available_stock
                FROM products
                WHERE id = ?
                  AND status IN ('Available', 'Active')
            """, (product_id,)).fetchone()

            if not product:
                continue

            available_stock = float(
                product["available_stock"] or 0
            )

            if available_stock <= 0:
                continue

            if quantity > available_stock:
                quantity = available_stock

            try:
                unit_price = calculate_product_unit_price(
                    product, quantity
                )
            except (ValueError, TypeError, OverflowError):
                unit_price = float(product["price"] or 0)

            if (
                not math.isfinite(unit_price)
                or unit_price <= 0
            ):
                continue

            line_total = unit_price * quantity

            if not math.isfinite(line_total):
                continue

            grand_total += line_total

            cart_items.append({
                "id": product["id"],
                "name": product["name"],
                "image": product["image"],
                "quantity": quantity,
                "unit": product["unit"] or "Piece",
                "package_size": product["package_size"] or 1,
                "package_unit": (
                    product["package_unit"]
                    or product["unit"]
                    or "Piece"
                ),
                "price": unit_price,
                "total": line_total,
                "stock": available_stock
            })

    return page("Shopping Cart / የግዢ ቅርጫት", """

    <div class="card">

      <h2>Shopping Cart / የግዢ ቅርጫት</h2>

      {% if cart_items %}

      <div class="table-responsive">
        <table>
          <thead>
            <tr>
              <th>Product / ዕቃ</th>
              <th>Image / ምስል</th>
              <th>Unit Price / የአንድ መለኪያ ዋጋ</th>
              <th>Package Size / የጥቅል መጠን</th>
              <th>Quantity / ብዛት</th>
              <th>Total / ጠቅላላ</th>
              <th>Action / ተግባር</th>
            </tr>
          </thead>

          <tbody>
            {% for item in cart_items %}
            <tr>

              <td><b>{{ item.name }}</b></td>

              <td>
                {% if item.image %}
                  <img
                    src="{{ url_for(
                        'static',
                        filename='uploads/' + item.image
                    ) }}"
                    style="width:75px;height:65px;object-fit:contain">
                {% else %}
                  No Image / ምስል የለም
                {% endif %}
              </td>

              <td>
                {{ "{:,.2f}".format(item.price) }} ETB
                / {{ item.unit }}
              </td>

              <td>
                {{ item.package_size }} {{ item.package_unit }}
                / {{ item.unit }}
              </td>

              <td>
                <form method="POST"
                      action="{{ url_for(
                          'update_cart',
                          product_id=item.id
                      ) }}">

                  <input
                    type="number"
                    name="quantity"
                    value="{{ item.quantity }}"
                    min="0.01"
                    max="{{ item.stock }}"
                    step="any"
                    required>

                  <button type="submit">
                    Update / አዘምን
                  </button>
                </form>
              </td>

              <td class="price">
                {{ "{:,.2f}".format(item.total) }} ETB
              </td>

              <td>
                <form method="POST"
                      action="{{ url_for(
                          'remove_from_cart',
                          product_id=item.id
                      ) }}"
                      onsubmit="return confirm(
                        'Remove this product? / ይህን ዕቃ ማስወገድ ይፈልጋሉ?'
                      );">

                  <button type="submit" class="btn-danger">
                    Remove / አስወግድ
                  </button>
                </form>
              </td>

            </tr>
            {% endfor %}
          </tbody>
        </table>
      </div>

      <div class="cart-total">
        Grand Total / ጠቅላላ ዋጋ:
        {{ "{:,.2f}".format(grand_total) }} ETB
      </div>

      <div class="cart-actions">
        <a href="/" class="btn btn-secondary">
          Continue Shopping / ግዢውን ቀጥል
        </a>
      </div>

      <hr>

      <h3>Checkout / ትዕዛዝ ማስገባት</h3>

      <form method="POST" action="{{ url_for('checkout') }}">

        <label>
          Message to Seller / ለሻጩ መልዕክት
        </label>

        <textarea
          name="message"
          placeholder="Write your message here... / መልዕክትዎን እዚህ ይጻፉ..."></textarea>

        <button type="submit"
                onclick="return confirm(
                  'Confirm your order? / ትዕዛዝዎን ያረጋግጡ?'
                );">
          Confirm Checkout / ትዕዛዝ አረጋግጥ
        </button>

      </form>

      {% else %}

        <h3>
          Your Cart is Empty! / የግዢ ቅርጫትዎ ባዶ ነው!
        </h3>

        <p>
          Start shopping and add products.
          / ግዢ ይጀምሩና ዕቃዎችን ወደ ቅርጫት ይጨምሩ።
        </p>

        <a href="/" class="btn">
          Browse Products / ዕቃዎችን ይመልከቱ
        </a>

      {% endif %}

    </div>

    """, cart_items=cart_items, grand_total=grand_total)


# ---------------- UPDATE CART QUANTITY ----------------

@app.route("/update-cart/<int:product_id>", methods=["POST"])
@login_required
def update_cart(product_id):

    try:
        quantity = float(request.form.get("quantity", "0"))

        if not is_finite_positive(quantity):
            raise ValueError()

    except (ValueError, TypeError, OverflowError):
        flash(
            "Invalid quantity / የተሳሳተ ብዛት አስገብተዋል።"
        )
        return redirect(url_for("cart"))

    with get_db() as db:
        product = db.execute("""
            SELECT
                sale_type,
                selling_type,
                wholesale_min_quantity,
                min_wholesale_qty,
                COALESCE(
                    NULLIF(stock_quantity, 0),
                    stock,
                    0
                ) AS available_stock
            FROM products
            WHERE id = ?
              AND status IN ('Available', 'Active')
        """, (product_id,)).fetchone()

    if not product:
        flash(
            "Product unavailable / ዕቃው አይገኝም።"
        )
        return redirect(url_for("cart"))

    if quantity > float(product["available_stock"] or 0):
        flash(
            "Quantity exceeds stock / ያስገቡት ብዛት ከክምችቱ በላይ ነው።"
        )
        return redirect(url_for("cart"))

    sale_type = (
        product["sale_type"]
        or product["selling_type"]
        or "Retail"
    )

    try:
        minimum_qty = float(
            product["wholesale_min_quantity"]
            or product["min_wholesale_qty"]
            or 1
        )
    except (TypeError, ValueError, OverflowError):
        minimum_qty = 1

    if (
        "Wholesale" in sale_type
        and "Both" not in sale_type
        and quantity < minimum_qty
    ):
        flash(
            f"Minimum wholesale quantity is {minimum_qty:g}. "
            f"/ ዝቅተኛው የጅምላ መጠን {minimum_qty:g} ነው።"
        )
        return redirect(url_for("cart"))

    cart_data = session.get("cart", {})
    key = str(product_id)

    if not isinstance(cart_data, dict) or key not in cart_data:
        flash(
            "Product not in cart / ዕቃው በቅርጫት ውስጥ የለም።"
        )
        return redirect(url_for("cart"))

    cart_data[key] = quantity
    session["cart"] = cart_data
    session.modified = True

    flash(
        "Cart updated successfully / ቅርጫቱ በተሳካ ሁኔታ ተዘምኗል።"
    )

    return redirect(url_for("cart"))


# ---------------- REMOVE PRODUCT FROM CART ----------------

@app.route("/remove-from-cart/<int:product_id>", methods=["POST"])
@login_required
def remove_from_cart(product_id):

    cart_data = session.get("cart", {})
    key = str(product_id)

    if not isinstance(cart_data, dict) or key not in cart_data:
        flash(
            "Product not found in cart / ዕቃው በቅርጫት ውስጥ አልተገኘም።"
        )
        return redirect(url_for("cart"))

    cart_data.pop(key, None)

    session["cart"] = cart_data
    session.modified = True

    flash(
        "Product removed / ዕቃው ከቅርጫት ተወግዷል።"
    )

    return redirect(url_for("cart"))


# ---------------- CHECKOUT ALL CART ITEMS ----------------

@app.route("/checkout", methods=["POST"])
@login_required
def checkout():

    cart_data = session.get("cart", {})

    if not isinstance(cart_data, dict) or not cart_data:
        flash(
            "Your shopping cart is empty. / የግዢ ቅርጫትዎ ባዶ ነው።"
        )
        return redirect(url_for("cart"))

    message = request.form.get("message", "").strip()

    if len(message) > 2000:
        flash("Message is too long. / መልዕክቱ በጣም ረጅም ነው።")
        return redirect(url_for("cart"))

    stock_expression = """
        CASE
            WHEN COALESCE(stock_quantity, 0) > 0
            THEN stock_quantity
            ELSE COALESCE(stock, 0)
        END
    """

    try:
        with get_db() as db:

            # Lock the SQLite database for this checkout transaction.
            db.execute("BEGIN IMMEDIATE")

            buyer = db.execute("""
                SELECT id, name, phone
                FROM users
                WHERE id = ?
            """, (session["user_id"],)).fetchone()

            if not buyer:
                raise ValueError(
                    "Please login again. / እባክዎ እንደገና ይግቡ።"
                )

            products_to_order = []
            seller_id = None
            grand_total = 0.0

            # Validate every product before changing stock.
            for saved_id, saved_quantity in cart_data.items():

                try:
                    product_id = int(saved_id)
                    quantity = float(saved_quantity)
                except (TypeError, ValueError, OverflowError):
                    raise ValueError(
                        "Invalid product or quantity. / "
                        "የዕቃ ወይም የብዛት መረጃ ትክክል አይደለም።"
                    )

                if not is_finite_positive(quantity):
                    raise ValueError(
                        "Invalid quantity. / የዕቃው ብዛት ትክክል አይደለም።"
                    )

                product = db.execute("""
                    SELECT *,
                           COALESCE(user_id, seller_id) AS actual_seller_id,
                           COALESCE(
                               NULLIF(stock_quantity, 0),
                               stock,
                               0
                           ) AS available_stock
                    FROM products
                    WHERE id = ?
                      AND status IN ('Available', 'Active')
                """, (product_id,)).fetchone()

                if not product:
                    raise ValueError(
                        "A cart product is unavailable. / "
                        "በጋሪው ውስጥ ያለ አንድ ዕቃ አይገኝም።"
                    )

                if product["actual_seller_id"] == session["user_id"]:
                    raise ValueError(
                        "You cannot order your own product. / "
                        "የራስዎን ዕቃ ማዘዝ አይችሉም።"
                    )

                available_stock = float(
                    product["available_stock"] or 0
                )

                if quantity > available_stock:
                    raise ValueError(
                        str(product["name"])
                        + " does not have enough stock. / "
                        "ይህ ዕቃ በቂ ክምችት የለውም።"
                    )

                # One checkout can contain products from one seller.
                if seller_id is None:
                    seller_id = product["actual_seller_id"]

                elif seller_id != product["actual_seller_id"]:
                    raise ValueError(
                        "One order can contain products from one seller only. / "
                        "በአንድ ትዕዛዝ ከአንድ ሻጭ ብቻ መግዛት ይቻላል።"
                    )

                unit_price = calculate_product_unit_price(
                    product, quantity
                )

                total_price = unit_price * quantity

                if (
                    not math.isfinite(unit_price)
                    or not math.isfinite(total_price)
                    or unit_price <= 0
                    or total_price <= 0
                ):
                    raise ValueError(
                        "Invalid order price. / የትዕዛዙ ዋጋ ትክክል አይደለም።"
                    )

                grand_total += total_price

                products_to_order.append({
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "total_price": total_price
                })

            if not products_to_order:
                raise ValueError(
                    "Your cart has no valid products. / "
                    "በጋሪው ውስጥ ትክክለኛ ዕቃ የለም።"
                )

            if not math.isfinite(grand_total) or grand_total <= 0:
                raise ValueError("Invalid checkout total.")

            order_number = None

            # Reduce stock and insert all order items.
            for item in products_to_order:

                result = db.execute(f"""
                    UPDATE products
                    SET
                        stock_quantity = ({stock_expression}) - ?,
                        stock = ({stock_expression}) - ?
                    WHERE id = ?
                      AND status IN ('Available', 'Active')
                      AND ({stock_expression}) >= ?
                """, (
                    item["quantity"],
                    item["quantity"],
                    item["product_id"],
                    item["quantity"]
                ))

                if result.rowcount != 1:
                    raise ValueError(
                        "Stock changed. Please check your cart again. / "
                        "የዕቃው ክምችት ተቀይሯል። ጋሪዎን እንደገና ያረጋግጡ።"
                    )

                cursor = db.execute("""
                    INSERT INTO orders
                    (
                        order_number,
                        product_id,
                        buyer_id,
                        seller_id,
                        quantity,
                        unit_price,
                        total_price,
                        total_amount,
                        message,
                        buyer_name,
                        buyer_phone,
                        status,
                        stock_returned
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', 0)
                """, (
                    order_number,
                    item["product_id"],
                    session["user_id"],
                    seller_id,
                    item["quantity"],
                    item["unit_price"],
                    item["total_price"],
                    item["total_price"],
                    message,
                    buyer["name"],
                    buyer["phone"]
                ))

                # Create one order number from the first inserted item.
                if order_number is None:
                    order_id = cursor.lastrowid
                    order_number = f"ORD-{order_id:06d}"

                    db.execute("""
                        UPDATE orders
                        SET order_number = ?
                        WHERE id = ?
                    """, (order_number, order_id))

        # Transaction committed successfully.
        session["cart"] = {}
        session.modified = True

        flash(
            f"Order submitted successfully! / ትዕዛዝዎ ተልኳል! "
            f"Order Number: {order_number} | "
            f"Grand Total: {grand_total:,.2f} ETB"
        )

        return redirect(url_for("my_orders"))

    except (ValueError, TypeError, OverflowError, sqlite3.Error) as error:
        flash(
            "Checkout failed / ትዕዛዙ አልተሳካም: " + str(error)
        )
        return redirect(url_for("cart"))


# ---------------- PRODUCT DETAILS ----------------

@app.route("/product/<int:product_id>")
def product_detail(product_id):

    with get_db() as db:
        product = db.execute("""
            SELECT products.*,
                   COALESCE(
                       users.name,
                       users.username,
                       'Seller'
                   ) AS seller_name,
                   users.phone AS seller_phone
            FROM products
            LEFT JOIN users
                ON COALESCE(
                    products.user_id,
                    products.seller_id
                ) = users.id
            WHERE products.id = ?
        """, (product_id,)).fetchone()

    if not product:
        return "Product not found", 404

    if product["status"] not in ("Available", "Active"):
        return "This product is no longer available.", 404

    stock = get_available_stock(product)

    return page("Product Details / የዕቃ ዝርዝር", """

    <div class="card">

      {% if p.image %}
        <img
          style="width:100%;max-height:400px;object-fit:contain"
          src="{{ url_for('static', filename='uploads/' + p.image) }}"
          alt="{{ p.name }}">
      {% endif %}

      <h1>{{ p.name }}</h1>

      <p>
        <b>Unit Price / የአንድ መለኪያ ዋጋ:</b>
        {{ "{:,.2f}".format(p.price or 0) }}
        ETB / {{ p.unit or "Piece" }}
      </p>

      <p class="price">
        <b>Whole Item Price / የሁሉም ክምችት ዋጋ:</b>
        {{ "{:,.2f}".format(
            (p.price or 0) * stock
        ) }} ETB
      </p>

      {% if p.wholesale_price and p.wholesale_price > 0 %}
        <p>
          <b>Wholesale Price / የጅምላ ዋጋ:</b>
          {{ "{:,.2f}".format(p.wholesale_price) }}
          ETB / {{ p.unit or "Piece" }}
        </p>

        <p>
          <b>Minimum Wholesale Quantity / ዝቅተኛ የጅምላ ብዛት:</b>
          {{ p.wholesale_min_quantity or p.min_wholesale_qty or 1 }}
          {{ p.unit or "Piece" }}
        </p>
      {% endif %}

      <p>
        <b>Category / ምድብ:</b>
        {{ p.category }}
      </p>

      <p>
        <b>Unit / መለኪያ:</b>
        {{ p.unit or "Piece" }}
      </p>

      <p>
        <b>Package Size / የጥቅል መጠን:</b>
        {{ p.package_size or 1 }}
        {{ p.package_unit or p.unit or "Piece" }}
        / {{ p.unit or "Piece" }}
      </p>

      <p>
        <b>Selling Type / የሽያጭ አይነት:</b>
        {{ p.sale_type or p.selling_type or "Retail" }}
      </p>

      <p>
        <b>Available Stock / ያለው ክምችት:</b>
        {{ stock }} {{ p.unit or "Piece" }}
      </p>

      <p><b>Description / መግለጫ:</b> {{ p.description }}</p>
      <p><b>Location / አካባቢ:</b> {{ p.location }}</p>

      <hr>

      <h3>Seller Information / የሻጭ መረጃ</h3>

      <p>{{ p.seller_name }}</p>

      {% if p.seller_phone %}
        <p>{{ p.seller_phone }}</p>

        <a class="btn" href="tel:{{ p.seller_phone }}">
          Call Seller / ሻጩን ይደውሉ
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

        {% if stock > 0 %}

          <hr>
          <h3>Shopping Cart / የግዢ ቅርጫት</h3>

          <form method="POST"
                action="{{ url_for('add_to_cart', product_id=p.id) }}">

            <label>
              Number of packages / የጥቅል ብዛት
              ({{ p.unit or "Piece" }})
            </label>

            <input
              type="number"
              id="buyerPackageQuantity"
              name="quantity"
              min="0.01"
              max="{{ stock }}"
              value="1"
              step="any"
              required>

            <p id="buyerPackageTotal" class="price"></p>

            <button type="submit" class="btn">
              🛒 Add to Cart / ወደ ቅርጫት ጨምር
            </button>

          </form>

          <script>
          (function () {
            const q = document.getElementById("buyerPackageQuantity");
            const out = document.getElementById("buyerPackageTotal");

            const size = {{ (p.package_size or 1)|tojson }};
            const unit = {{ (p.package_unit or p.unit or "Piece")|tojson }};

            function showPackageTotal() {
              const count = Number(q.value || 0);

              out.textContent = count > 0
                ? "Total quantity: "
                  + (count * size).toLocaleString()
                  + " " + unit
                : "";
            }

            q.addEventListener("input", showPackageTotal);
            showPackageTotal();
          })();
          </script>

          <p>
            <a class="btn"
               href="{{ url_for('place_order', product_id=p.id) }}">
              Order Now / አሁን አዝዝ
            </a>
          </p>

        {% else %}
          <p class="flash">
            This product is out of stock. / ዕቃው አልቋል።
          </p>
        {% endif %}

      {% elif not session.get('user_id') %}
        <p>
          <a class="btn" href="{{ url_for('login') }}">
            Login to Buy / ለመግዛት Login ያድርጉ
          </a>
        </p>
      {% endif %}

      <p>
        <a href="/" class="btn">
          Back to Products / ወደ ዕቃዎች ተመለስ
        </a>
      </p>

    </div>

    """, p=product, stock=stock)


# ---------------- PLACE ORDER: SINGLE PRODUCT ----------------

@app.route("/order/<int:product_id>", methods=["GET", "POST"])
@login_required
def place_order(product_id):

    if request.method == "POST":

        message = request.form.get("message", "").strip()

        try:
            quantity = float(request.form.get("quantity", "1"))

            if not is_finite_positive(quantity):
                raise ValueError("Enter a valid quantity.")

            if len(message) > 2000:
                raise ValueError("Message is too long.")

            with get_db() as db:

                db.execute("BEGIN IMMEDIATE")

                product = db.execute("""
                    SELECT *,
                           COALESCE(user_id, seller_id) AS actual_seller_id,
                           COALESCE(
                               NULLIF(stock_quantity, 0),
                               stock,
                               0
                           ) AS available_stock
                    FROM products
                    WHERE id = ?
                      AND status IN ('Available', 'Active')
                """, (product_id,)).fetchone()

                if not product:
                    raise ValueError("Product unavailable.")

                if product["actual_seller_id"] == session["user_id"]:
                    raise ValueError("You cannot order your own product.")

                if quantity > float(product["available_stock"] or 0):
                    raise ValueError("Not enough stock available.")

                buyer = db.execute("""
                    SELECT id, name, phone
                    FROM users
                    WHERE id = ?
                """, (session["user_id"],)).fetchone()

                if not buyer:
                    raise ValueError("Please login again.")

                unit_price = calculate_product_unit_price(
                    product, quantity
                )

                total_price = unit_price * quantity

                if (
                    not math.isfinite(total_price)
                    or total_price <= 0
                ):
                    raise ValueError("Invalid order total.")

                stock_expression = """
                    CASE
                        WHEN COALESCE(stock_quantity, 0) > 0
                        THEN stock_quantity
                        ELSE COALESCE(stock, 0)
                    END
                """

                result = db.execute(f"""
                    UPDATE products
                    SET
                        stock_quantity = ({stock_expression}) - ?,
                        stock = ({stock_expression}) - ?
                    WHERE id = ?
                      AND status IN ('Available', 'Active')
                      AND ({stock_expression}) >= ?
                """, (
                    quantity,
                    quantity,
                    product_id,
                    quantity
                ))

                if result.rowcount != 1:
                    raise ValueError(
                        "Stock changed. Please try again."
                    )

                cursor = db.execute("""
                    INSERT INTO orders
                    (
                        product_id,
                        buyer_id,
                        seller_id,
                        quantity,
                        message,
                        unit_price,
                        total_price,
                        total_amount,
                        buyer_name,
                        buyer_phone,
                        status,
                        stock_returned
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', 0)
                """, (
                    product_id,
                    session["user_id"],
                    product["actual_seller_id"],
                    quantity,
                    message,
                    unit_price,
                    total_price,
                    total_price,
                    buyer["name"],
                    buyer["phone"]
                ))

                order_id = cursor.lastrowid
                order_number = f"ORD-{order_id:06d}"

                db.execute("""
                    UPDATE orders
                    SET order_number = ?
                    WHERE id = ?
                """, (order_number, order_id))

            flash(
                f"Order {order_number} submitted! / ትዕዛዝዎ ተልኳል! "
                f"Total: {total_price:,.2f} ETB"
            )

            return redirect(url_for("my_orders"))

        except (ValueError, TypeError, OverflowError, sqlite3.Error) as error:
            flash("Order failed / ትዕዛዝ አልተሳካም: " + str(error))
            return redirect(url_for(
                "place_order", product_id=product_id
            ))

    with get_db() as db:
        product = db.execute("""
            SELECT *,
                   COALESCE(user_id, seller_id) AS actual_seller_id,
                   COALESCE(
                       NULLIF(stock_quantity, 0),
                       stock,
                       0
                   ) AS available_stock
            FROM products
            WHERE id = ?
              AND status IN ('Available', 'Active')
        """, (product_id,)).fetchone()

    if not product or float(product["available_stock"] or 0) <= 0:
        flash("Product unavailable or out of stock.")
        return redirect(url_for("home"))

    if product["actual_seller_id"] == session["user_id"]:
        flash("You cannot order your own product.")
        return redirect(url_for("home"))

    return page("Place Order / ትዕዛዝ ያስገቡ", """

    <div class="card">

      <h2>Place Order / ትዕዛዝ ያስገቡ</h2>

      <h3>{{ p.name }}</h3>

      <p>
        Unit Price / የአንድ መለኪያ ዋጋ:
        <b>{{ "{:,.2f}".format(p.price or 0) }} ETB / {{ p.unit or "Piece" }}</b>
      </p>

      <p>
        Available Stock / ያለው ክምችት:
        <b>{{ p.available_stock }} {{ p.unit or "Piece" }}</b>
      </p>

      {% if p.wholesale_price and p.wholesale_price > 0 %}
        <p>
          Wholesale Price / የጅምላ ዋጋ:
          <b>{{ "{:,.2f}".format(p.wholesale_price) }} ETB / {{ p.unit or "Piece" }}</b>
        </p>

        <p>
          Minimum Wholesale Quantity / ዝቅተኛ የጅምላ ብዛት:
          {{ p.wholesale_min_quantity or p.min_wholesale_qty or 1 }}
          {{ p.unit or "Piece" }}
        </p>
      {% endif %}

      <p>
        Package Size / የጥቅል መጠን:
        <b>{{ p.package_size or 1 }} {{ p.package_unit or p.unit or "Piece" }}</b>
        per {{ p.unit or "Piece" }}
      </p>

      <form method="POST">

        <label>Quantity / የሚፈልጉት ብዛት</label>

        <input
          type="number"
          name="quantity"
          id="orderQuantity"
          min="0.01"
          max="{{ p.available_stock }}"
          step="any"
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
    (function () {
      const quantityInput = document.getElementById("orderQuantity");
      const totalDisplay = document.getElementById("orderTotal");

      const retailPrice = {{ (p.price or 0)|tojson }};
      const wholesalePrice = {{ (p.wholesale_price or 0)|tojson }};
      const minimumWholesale = {{
        (p.wholesale_min_quantity or p.min_wholesale_qty or 1)|tojson
      }};
      const saleType = {{
        (p.sale_type or p.selling_type or "Retail")|tojson
      }};
      const unit = {{ (p.unit or "Piece")|tojson }};
      const packageSize = {{ (p.package_size or 1)|tojson }};
      const packageUnit = {{
        (p.package_unit or p.unit or "Piece")|tojson
      }};

      function calculateOrder() {
        const quantity = Number(quantityInput.value);
        let price = retailPrice;

        if (
          saleType.includes("Wholesale")
          && !saleType.includes("Both")
        ) {
          price = wholesalePrice > 0
            ? wholesalePrice
            : retailPrice;

        } else if (
          saleType.includes("Both")
          && quantity >= minimumWholesale
          && wholesalePrice > 0
        ) {
          price = wholesalePrice;
        }

        if (quantity > 0) {
          totalDisplay.textContent =
            "Unit Price: " + price.toFixed(2) + " ETB / " + unit
            + " | Total Price: " + (quantity * price).toFixed(2) + " ETB"
            + " | Total Quantity: "
            + (quantity * packageSize).toLocaleString()
            + " " + packageUnit;
        } else {
          totalDisplay.textContent = "";
        }
      }

      quantityInput.addEventListener("input", calculateOrder);
      calculateOrder();
    })();
    </script>

    """, p=product)


# ---------------- BUYER ORDERS ----------------

@app.route("/my-orders")
@login_required
def my_orders():

    with get_db() as db:
        rows = db.execute("""
            SELECT orders.*,
                   products.name AS product_name,
                   products.price AS product_price,
                   products.unit,
                   products.package_size,
                   products.package_unit,
                   users.name AS seller_name
            FROM orders
            LEFT JOIN products
                ON orders.product_id = products.id
            LEFT JOIN users
                ON orders.seller_id = users.id
            WHERE orders.buyer_id = ?
            ORDER BY orders.id DESC
        """, (session["user_id"],)).fetchall()

    grouped = {}

    for order in rows:

        number = get_order_number(order)

        # Legacy orders without order_number remain separate.
        group_key = (
            order["order_number"]
            if order["order_number"]
            else f"LEGACY-{order['id']}"
        )

        if group_key not in grouped:
            grouped[group_key] = {
                "order_number": number,
                "created_at": order["created_at"],
                "seller_name": order["seller_name"],
                "status": order["status"],
                "items": [],
                "grand_total": 0.0
            }

        unit_price = (
            order["unit_price"]
            if order["unit_price"] and order["unit_price"] > 0
            else (order["product_price"] or 0)
        )

        line_total = (
            order["total_amount"]
            if order["total_amount"] and order["total_amount"] > 0
            else (
                order["total_price"]
                if order["total_price"] and order["total_price"] > 0
                else unit_price * order["quantity"]
            )
        )

        grouped[group_key]["items"].append({
            "id": order["id"],
            "product_name": (
                order["product_name"]
                or "Product no longer available"
            ),
            "quantity": order["quantity"],
            "unit": order["unit"] or "Piece",
            "package_size": order["package_size"] or 1,
            "package_unit": (
                order["package_unit"]
                or order["unit"]
                or "Piece"
            ),
            "unit_price": unit_price,
            "line_total": line_total
        })

        grouped[group_key]["grand_total"] += line_total

    orders = list(grouped.values())

    return page("My Orders / የእኔ ትዕዛዞች", """

    <div class="card">

      <h2>My Orders / የእኔ ትዕዛዞች</h2>

      {% for o in orders %}

        <hr>

        <h3>Order Number: {{ o.order_number }}</h3>
        <p><b>Order Date / ቀን:</b> {{ o.created_at }}</p>
        <p><b>Seller / ሻጭ:</b> {{ o.seller_name or "Seller unavailable" }}</p>

        <div style="overflow-x:auto">
          <table style="width:100%;border-collapse:collapse">
            <tr>
              <th>Product / ዕቃ</th>
              <th>Quantity / ብዛት</th>
              <th>Package Size / የጥቅል መጠን</th>
              <th>Unit Price / ዋጋ</th>
              <th>Total / ጠቅላላ</th>
            </tr>

            {% for item in o.items %}
            <tr>
              <td>{{ item.product_name }}</td>
              <td>{{ item.quantity }} {{ item.unit }}</td>
              <td>{{ item.package_size }} {{ item.package_unit }}</td>
              <td>{{ "{:,.2f}".format(item.unit_price) }} ETB</td>
              <td>{{ "{:,.2f}".format(item.line_total) }} ETB</td>
            </tr>
            {% endfor %}
          </table>
        </div>

        <h3>
          Grand Total / ጠቅላላ:
          {{ "{:,.2f}".format(o.grand_total) }} ETB
        </h3>

        <p>
          Status / ሁኔታ:
          <b>{{ o.status }}</b>
        </p>

        {% if o.status == 'Pending' %}
          <form method="POST"
                action="{{ url_for(
                    'cancel_order',
                    order_id=o.items[0].id
                ) }}"
                onsubmit="return confirm(
                  'Cancel the entire order? / ሙሉ ትዕዛዙን መሰረዝ ይፈልጋሉ?'
                );">

            <button type="submit" class="btn-danger">
              Cancel Entire Order / ሙሉ ትዕዛዙን ሰርዝ
            </button>
          </form>
        {% endif %}

      {% else %}

        <p>No orders yet. / እስካሁን ትዕዛዝ የለም።</p>

      {% endfor %}

    </div>

    """, orders=orders)


# ---------------- CANCEL ENTIRE ORDER ----------------

@app.route("/cancel-order/<int:order_id>", methods=["POST"])
@login_required
def cancel_order(order_id):

    try:
        with get_db() as db:

            db.execute("BEGIN IMMEDIATE")

            selected = db.execute("""
                SELECT id, order_number, status
                FROM orders
                WHERE id = ?
                  AND buyer_id = ?
            """, (
                order_id,
                session["user_id"]
            )).fetchone()

            if not selected:
                raise ValueError(
                    "Order not found. / ትዕዛዙ አልተገኘም።"
                )

            rows = get_order_items(
                db,
                selected["order_number"],
                selected["id"],
                session["user_id"],
                "buyer_id"
            )

            if not rows:
                raise ValueError("Order items not found.")

            if any(row["status"] != "Pending" for row in rows):
                raise ValueError(
                    "Only Pending orders can be cancelled. / "
                    "Pending የሆኑ ትዕዛዞችን ብቻ መሰረዝ ይቻላል።"
                )

            # Change all items to Cancelled.
            for row in rows:
                result = db.execute("""
                    UPDATE orders
                    SET status = 'Cancelled'
                    WHERE id = ?
                      AND buyer_id = ?
                      AND status = 'Pending'
                """, (
                    row["id"],
                    session["user_id"]
                ))

                if result.rowcount != 1:
                    raise ValueError(
                        "Order changed. Please try again."
                    )

            # Restore every item's stock once.
            for row in rows:
                restore_product_stock(db, row)

        flash(
            "Entire order cancelled. All item stocks returned. / "
            "ትዕዛዙ ተሰርዟል። የዕቃዎቹ ክምችት ተመልሷል።"
        )

        return redirect(url_for("my_orders"))

    except (ValueError, TypeError, OverflowError, sqlite3.Error) as error:
        flash(
            "Cancellation failed / መሰረዝ አልተሳካም: " + str(error)
        )
        return redirect(url_for("my_orders"))


# ---------------- SELLER ORDERS ----------------

@app.route("/seller-orders")
@login_required
def seller_orders():

    with get_db() as db:
        rows = db.execute("""
            SELECT orders.*,
                   products.name AS product_name,
                   products.price AS product_price,
                   products.unit,
                   products.package_size,
                   products.package_unit,
                   COALESCE(
                       orders.buyer_name,
                       users.name
                   ) AS buyer_name,
                   COALESCE(
                       orders.buyer_phone,
                       users.phone
                   ) AS buyer_phone
            FROM orders
            LEFT JOIN products
                ON orders.product_id = products.id
            LEFT JOIN users
                ON orders.buyer_id = users.id
            WHERE orders.seller_id = ?
            ORDER BY orders.id DESC
        """, (session["user_id"],)).fetchall()

    grouped = {}

    for order in rows:

        number = get_order_number(order)

        group_key = (
            order["order_number"]
            if order["order_number"]
            else f"LEGACY-{order['id']}"
        )

        if group_key not in grouped:
            grouped[group_key] = {
                "order_number": number,
                "created_at": order["created_at"],
                "buyer_name": order["buyer_name"],
                "buyer_phone": order["buyer_phone"],
                "message": order["message"],
                "status": order["status"],
                "items": [],
                "grand_total": 0.0
            }

        unit_price = (
            order["unit_price"]
            if order["unit_price"] and order["unit_price"] > 0
            else (order["product_price"] or 0)
        )

        line_total = (
            order["total_amount"]
            if order["total_amount"] and order["total_amount"] > 0
            else (
                order["total_price"]
                if order["total_price"] and order["total_price"] > 0
                else unit_price * order["quantity"]
            )
        )

        grouped[group_key]["items"].append({
            "id": order["id"],
            "product_name": (
                order["product_name"]
                or "Product no longer available"
            ),
            "quantity": order["quantity"],
            "unit": order["unit"] or "Piece",
            "package_size": order["package_size"] or 1,
            "package_unit": (
                order["package_unit"]
                or order["unit"]
                or "Piece"
            ),
            "unit_price": unit_price,
            "line_total": line_total
        })

        grouped[group_key]["grand_total"] += line_total

    orders = list(grouped.values())

    return page("Seller Orders / የሻጭ ትዕዛዞች", """

    <div class="card">

      <h2>Customer Orders / የደንበኞች ትዕዛዝ</h2>

      {% for o in orders %}

        <hr>

        <h3>Order Number: {{ o.order_number }}</h3>

        <p><b>Order Date / ቀን:</b> {{ o.created_at }}</p>
        <p><b>Buyer / ገዢ:</b> {{ o.buyer_name or "Buyer unavailable" }}</p>
        <p><b>Phone / ስልክ:</b> {{ o.buyer_phone or "Not provided" }}</p>

        <div style="overflow-x:auto">
          <table style="width:100%;border-collapse:collapse">
            <tr>
              <th>Product / ዕቃ</th>
              <th>Quantity / ብዛት</th>
              <th>Package Size / የጥቅል መጠን</th>
              <th>Unit Price / ዋጋ</th>
              <th>Total / ጠቅላላ</th>
            </tr>

            {% for item in o.items %}
            <tr>
              <td>{{ item.product_name }}</td>
              <td>{{ item.quantity }} {{ item.unit }}</td>
              <td>{{ item.package_size }} {{ item.package_unit }}</td>
              <td>{{ "{:,.2f}".format(item.unit_price) }} ETB</td>
              <td>{{ "{:,.2f}".format(item.line_total) }} ETB</td>
            </tr>
            {% endfor %}
          </table>
        </div>

        <h3>
          Grand Total / ጠቅላላ:
          {{ "{:,.2f}".format(o.grand_total) }} ETB
        </h3>

        <p>
          Message / መልዕክት:
          {{ o.message or "No message" }}
        </p>

        <p>
          Status / ሁኔታ:
          <b>{{ o.status }}</b>
        </p>

        {% if o.status == 'Pending' %}

          <form method="POST"
                action="{{ url_for(
                    'update_order',
                    order_id=o.items[0].id
                ) }}"
                style="display:inline">

            <input type="hidden" name="status" value="Accepted">

            <button type="submit">
              Accept Entire Order / ትዕዛዙን ተቀበል
            </button>
          </form>

          <form method="POST"
                action="{{ url_for(
                    'update_order',
                    order_id=o.items[0].id
                ) }}"
                style="display:inline"
                onsubmit="return confirm(
                  'Reject the entire order? / ሙሉ ትዕዛዙን ውድቅ ያድርጉ?'
                );">

            <input type="hidden" name="status" value="Rejected">

            <button type="submit" class="btn-danger">
              Reject Entire Order / ትዕዛዙን ውድቅ አድርግ
            </button>
          </form>

        {% elif o.status == 'Accepted' %}

          <form method="POST"
                action="{{ url_for(
                    'update_order',
                    order_id=o.items[0].id
                ) }}">
            <input type="hidden" name="status" value="Processing">
            <button type="submit">
              Start Processing / ማዘጋጀት ጀምር
            </button>
          </form>

        {% elif o.status == 'Processing' %}

          <form method="POST"
                action="{{ url_for(
                    'update_order',
                    order_id=o.items[0].id
                ) }}">
            <input type="hidden" name="status" value="Shipped">
            <button type="submit">
              Mark as Shipped / ተልኳል ብለህ ምልክት አድርግ
            </button>
          </form>

        {% elif o.status == 'Shipped' %}

          <form method="POST"
                action="{{ url_for(
                    'update_order',
                    order_id=o.items[0].id
                ) }}">
            <input type="hidden" name="status" value="Delivered">
            <button type="submit">
              Mark as Delivered / ደርሷል ብለህ ምልክት አድርግ
            </button>
          </form>

        {% endif %}

      {% else %}

        <p>No customer orders yet. / እስካሁን የደንበኛ ትዕዛዝ የለም።</p>

      {% endfor %}

    </div>

    """, orders=orders)


# ---------------- UPDATE ENTIRE ORDER STATUS ----------------

@app.route("/update-order/<int:order_id>", methods=["POST"])
@login_required
def update_order(order_id):

    new_status = request.form.get("status", "").strip()

    transitions = {
        "Pending": ["Accepted", "Rejected"],
        "Accepted": ["Processing"],
        "Processing": ["Shipped"],
        "Shipped": ["Delivered"]
    }

    try:
        with get_db() as db:

            db.execute("BEGIN IMMEDIATE")

            selected = db.execute("""
                SELECT id, order_number, status
                FROM orders
                WHERE id = ?
                  AND seller_id = ?
            """, (
                order_id,
                session["user_id"]
            )).fetchone()

            if not selected:
                raise ValueError(
                    "Order not found or you are not allowed to update it."
                )

            rows = get_order_items(
                db,
                selected["order_number"],
                selected["id"],
                session["user_id"],
                "seller_id"
            )

            if not rows:
                raise ValueError("Order items not found.")

            current_status = selected["status"]

            # All products in one order must have the same status.
            if any(row["status"] != current_status for row in rows):
                raise ValueError(
                    "Order items have different statuses. Please review this order."
                )

            if new_status not in transitions.get(current_status, []):
                raise ValueError(
                    "This order status change is not allowed."
                )

            # Update every item in the order.
            for row in rows:

                result = db.execute("""
                    UPDATE orders
                    SET status = ?
                    WHERE id = ?
                      AND seller_id = ?
                      AND status = ?
                """, (
                    new_status,
                    row["id"],
                    session["user_id"],
                    current_status
                ))

                if result.rowcount != 1:
                    raise ValueError(
                        "Order update was incomplete. Please try again."
                    )

            # If seller rejects the order, return all item stocks.
            if new_status == "Rejected":

                for row in rows:
                    restore_product_stock(db, row)

        flash(
            "Entire order updated to "
            + new_status
            + ". / ሙሉ ትዕዛዙ ወደ "
            + new_status
            + " ተቀይሯል።"
        )

        return redirect(url_for("seller_orders"))

    except (ValueError, TypeError, OverflowError, sqlite3.Error) as error:
        flash(
            "Order update failed / የትዕዛዝ ማሻሻያው አልተሳካም: "
            + str(error)
        )
        return redirect(url_for("seller_orders"))
    

# ---------------- UPDATE CART QUANTITY ----------------

@app.route("/update-cart/<int:product_id>", methods=["POST"])
@login_required
def update_cart(product_id):

    try:
        quantity = float(request.form.get("quantity", "0"))

        if not is_finite_positive(quantity):
            raise ValueError()

    except (ValueError, TypeError, OverflowError):
        flash("Invalid quantity / የተሳሳተ ብዛት አስገብተዋል።")
        return redirect(url_for("cart"))

    with get_db() as db:

        product = db.execute("""
            SELECT
                sale_type,
                selling_type,
                wholesale_min_quantity,
                min_wholesale_qty,
                COALESCE(
                    NULLIF(stock_quantity, 0),
                    stock,
                    0
                ) AS available_stock
            FROM products
            WHERE id = ?
              AND status IN ('Available', 'Active')
        """, (product_id,)).fetchone()

    if not product:
        flash("Product unavailable / ዕቃው አይገኝም።")
        return redirect(url_for("cart"))

    if quantity > product["available_stock"]:
        flash("Quantity exceeds stock / ያስገቡት ብዛት ከቀረው እቃ በላይ ነው።")
        return redirect(url_for("cart"))

    sale_type = (
        product["sale_type"]
        or product["selling_type"]
        or "Retail"
    )

    try:
        minimum_qty = float(
            product["wholesale_min_quantity"]
            or product["min_wholesale_qty"]
            or 1
        )
    except (TypeError, ValueError, OverflowError):
        minimum_qty = 1

    if (
        "Wholesale" in sale_type
        and "Both" not in sale_type
        and quantity < minimum_qty
    ):
        flash(
            f"Minimum wholesale quantity is {minimum_qty:g}. "
            f"/ ዝቅተኛው የጅምላ መጠን {minimum_qty:g} ነው።"
        )
        return redirect(url_for("cart"))

    cart_data = session.get("cart", {})
    key = str(product_id)

    if key not in cart_data:
        flash("Product not in cart / ዕቃው በቅርጫት ውስጥ የለም።")
        return redirect(url_for("cart"))

    cart_data[key] = quantity

    session["cart"] = cart_data
    session.modified = True

    flash("Cart updated successfully / ቅርጫቱ በተሳካ ሁኔታ ተዘምኗል።")

    return redirect(url_for("cart"))


# ---------------- REMOVE PRODUCT FROM CART ----------------

@app.route("/remove-from-cart/<int:product_id>", methods=["POST"])
@login_required
def remove_from_cart(product_id):

    cart_data = session.get("cart", {})

    if str(product_id) not in cart_data:
        flash("Product not found in cart / ዕቃው በቅርጫት ውስጥ አልተገኘም።")
        return redirect(url_for("cart"))

    cart_data.pop(str(product_id), None)

    session["cart"] = cart_data
    session.modified = True

    flash("Product removed / ዕቃው ከቅርጫት ተወግዷል።")

    return redirect(url_for("cart"))



# ---------------- CHECKOUT ALL CART ITEMS ----------------

@app.route("/checkout", methods=["POST"])
@login_required
def checkout():

    cart_data = session.get("cart", {})

    if not cart_data:
        flash("Your shopping cart is empty. / የግዢ ጋሪዎ ባዶ ነው።")
        return redirect(url_for("cart"))

    message = request.form.get("message", "").strip()

    stock_expression = """
        CASE
            WHEN COALESCE(stock_quantity, 0) > 0
            THEN stock_quantity
            ELSE COALESCE(stock, 0)
        END
    """

    try:
        with get_db() as db:

            buyer = db.execute("""
                SELECT id, name, phone
                FROM users
                WHERE id = ?
            """, (session["user_id"],)).fetchone()

            if not buyer:
                flash("Please login again. / እባክዎ እንደገና ይግቡ።")
                return redirect(url_for("login"))

            products_to_order = []
            seller_id = None
            grand_total = 0.0

            # Validate all products before changing stock.
            for product_id, cart_quantity in cart_data.items():

                try:
                    product_id = int(product_id)
                    quantity = float(cart_quantity)
                except (TypeError, ValueError, OverflowError):
                    raise ValueError(
                        "Invalid product or quantity. / "
                        "የዕቃ ወይም የብዛት መረጃ ትክክል አይደለም።"
                    )

                if not is_finite_positive(quantity):
                    raise ValueError(
                        "Invalid quantity. / የዕቃው ብዛት ትክክል አይደለም።"
                    )

                p = db.execute("""
                    SELECT *,
                           COALESCE(user_id, seller_id) AS actual_seller_id,
                           COALESCE(
                               NULLIF(stock_quantity, 0),
                               stock,
                               0
                           ) AS available_stock
                    FROM products
                    WHERE id = ?
                      AND status IN ('Available', 'Active')
                """, (product_id,)).fetchone()

                if not p:
                    raise ValueError(
                        "A cart product is unavailable. / "
                        "በጋሪው ውስጥ ያለ አንድ ዕቃ ከአሁን በኋላ አይገኝም።"
                    )

                if p["actual_seller_id"] == session["user_id"]:
                    raise ValueError(
                        "You cannot order your own product. / "
                        "የራስዎን ዕቃ መግዛት አይችሉም።"
                    )

                if quantity > float(p["available_stock"] or 0):
                    raise ValueError(
                        str(p["name"]) +
                        " does not have enough stock. / "
                        "ይህ ዕቃ በቂ ክምችት የለውም።"
                    )

                # One checkout can contain products from one seller.
                if seller_id is None:
                    seller_id = p["actual_seller_id"]

                elif seller_id != p["actual_seller_id"]:
                    raise ValueError(
                        "One order can contain products from one seller only. / "
                        "በአንድ ትዕዛዝ ከአንድ ሻጭ ብቻ መግዛት ይቻላል።"
                    )

                unit_price = calculate_product_unit_price(p, quantity)
                total_price = unit_price * quantity

                if (
                    not math.isfinite(unit_price)
                    or not math.isfinite(total_price)
                    or unit_price <= 0
                    or total_price <= 0
                ):
                    raise ValueError(
                        "Invalid order price. / የትዕዛዙ ዋጋ ትክክል አይደለም።"
                    )

                grand_total += total_price

                products_to_order.append({
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "total_price": total_price
                })

            if not products_to_order:
                raise ValueError(
                    "Your cart has no valid products. / "
                    "በጋሪው ውስጥ ትክክለኛ ዕቃ የለም።"
                )

            # Update stock and insert orders in one transaction.
            order_number = None

            for item in products_to_order:

                result = db.execute(f"""
                    UPDATE products
                    SET stock_quantity = ({stock_expression}) - ?,
                        stock = ({stock_expression}) - ?
                    WHERE id = ?
                      AND status IN ('Available', 'Active')
                      AND ({stock_expression}) >= ?
                """, (
                    item["quantity"],
                    item["quantity"],
                    item["product_id"],
                    item["quantity"]
                ))

                if result.rowcount != 1:
                    raise ValueError(
                        "Stock changed. Please check your cart again. / "
                        "የዕቃው ክምችት ተቀይሯል። እባክዎ ጋሪዎን እንደገና ያረጋግጡ።"
                    )

                cursor = db.execute("""
                    INSERT INTO orders
                    (
                        order_number,
                        product_id,
                        buyer_id,
                        seller_id,
                        quantity,
                        unit_price,
                        total_price,
                        total_amount,
                        message,
                        buyer_name,
                        buyer_phone,
                        status,
                        stock_returned
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', 0)
                """, (
                    order_number,
                    item["product_id"],
                    session["user_id"],
                    seller_id,
                    item["quantity"],
                    item["unit_price"],
                    item["total_price"],
                    item["total_price"],
                    message,
                    buyer["name"],
                    buyer["phone"]
                ))

                order_id = cursor.lastrowid

                if order_number is None:
                    order_number = f"ORD-{order_id:06d}"

                    db.execute("""
                        UPDATE orders
                        SET order_number = ?
                        WHERE id = ?
                    """, (order_number, order_id))

        # Database transaction has committed successfully.
        session["cart"] = {}
        session.modified = True

        flash(
            f"Order submitted successfully! / ትዕዛዝዎ በተሳካ ሁኔታ ተልኳል! "
            f"Order Number: {order_number} | "
            f"Grand Total: {grand_total:,.2f} ETB"
        )

        return redirect(url_for("my_orders"))

    except (ValueError, TypeError, OverflowError, sqlite3.Error) as error:
        flash(
            "Checkout failed / ትዕዛዙ አልተሳካም: " + str(error)
        )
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

      <p><b>Package size:</b> {{ p.package_size or 1 }} {{ p.package_unit or p.unit or "Piece" }} per {{ p.unit or "Piece" }}</p>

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

        {% if (p.stock_quantity or p.stock or 0) > 0 %}

          <hr>

          <h3>Shopping Cart / የግዢ ቅርጫት</h3>

          <form method="POST" action="/add-to-cart/{{ p.id }}">

            <label>
              Number of packages / የጥቅል ብዛት
              ({{ p.unit or "Piece" }})
            </label>

            <input
              type="number"
              id="buyerPackageQuantity"
              name="quantity"
              min="0.01"
              max="{{ p.stock_quantity or p.stock }}"
              value="1"
              step="any"
              required>

            <p id="buyerPackageTotal" class="price"></p>

            <button type="submit" class="btn">
    🛒 Add to Cart / ወደ ቅርጫት ጨምር
</button>

          </form>

          <script>
          (function () {
            const q = document.getElementById("buyerPackageQuantity");
            const out = document.getElementById("buyerPackageTotal");
            const size = {{ (p.package_size or 1)|tojson }};
            const unit = {{ (p.package_unit or p.unit or "Piece")|tojson }};
            function showPackageTotal() {
              const count = Number(q.value || 0);
              out.textContent = count > 0
                ? "Total quantity: " + (count * size).toLocaleString() + " " + unit
                : "";
            }
            q.addEventListener("input", showPackageTotal);
            showPackageTotal();
          })();
          </script>

          <p>
            <a class="btn" href="/order/{{ p.id }}">
              Order Now / አዝዝ
            </a>
          </p>

        {% else %}

          <p class="flash">
            This product is out of stock.
          </p>

        {% endif %}

      {% elif not session.get('user_id') %}

        <p>
          <a class="btn" href="/login">
            Login to Buy / ለመግዛት Login ያድርጉ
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
            SELECT *,
                   COALESCE(user_id, seller_id) AS actual_seller_id,
                   COALESCE(
                       NULLIF(stock_quantity, 0),
                       stock,
                       0
                   ) AS available_stock
            FROM products
            WHERE id = ?
              AND status IN ('Available', 'Active')
        """, (product_id,)).fetchone()

    if not p or p["available_stock"] <= 0:
        flash("Product unavailable or out of stock.")
        return redirect(url_for("home"))

    if p["actual_seller_id"] == session["user_id"]:
        flash("You cannot order your own product.")
        return redirect(url_for("home"))

    if request.method == "POST":

        message = request.form.get("message", "").strip()

        try:
            quantity = float(request.form.get("quantity", "1"))

            if not is_finite_positive(quantity) or quantity > p["available_stock"]:
                raise ValueError()

        except (ValueError, TypeError, OverflowError):
            flash("Enter a valid quantity within available stock.")
            return redirect(url_for("place_order", product_id=product_id))

        try:
            unit_price = calculate_product_unit_price(p, quantity)
        except ValueError as error:
            flash(str(error))
            return redirect(url_for("place_order", product_id=product_id))

        total_price = unit_price * quantity
        if not math.isfinite(total_price) or total_price <= 0:
            flash("Invalid order total.")
            return redirect(url_for("place_order", product_id=product_id))

        stock_expression = """
            CASE
                WHEN COALESCE(stock_quantity, 0) > 0
                THEN stock_quantity
                ELSE COALESCE(stock, 0)
            END
        """

        try:
            with get_db() as db:

                buyer = db.execute("""
                    SELECT id, name, phone
                    FROM users
                    WHERE id = ?
                """, (session["user_id"],)).fetchone()

                if not buyer:
                    flash("Please login again.")
                    return redirect(url_for("login"))

                # Reduce both stock columns safely.
                result = db.execute(f"""
                    UPDATE products
                    SET stock_quantity = ({stock_expression}) - ?,
                        stock = ({stock_expression}) - ?
                    WHERE id = ?
                      AND status IN ('Available', 'Active')
                      AND ({stock_expression}) >= ?
                """, (
                    quantity,
                    quantity,
                    product_id,
                    quantity
                ))

                if result.rowcount != 1:
                    raise ValueError("Not enough stock available. Please try again.")

                order_cursor = db.execute("""
                    INSERT INTO orders
                    (
                        product_id,
                        buyer_id,
                        seller_id,
                        quantity,
                        message,
                        unit_price,
                        total_price,
                        total_amount,
                        buyer_name,
                        buyer_phone,
                        status,
                        stock_returned
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', 0)
                """, (
                    product_id,
                    session["user_id"],
                    p["actual_seller_id"],
                    quantity,
                    message,
                    unit_price,
                    total_price,
                    total_price,
                    buyer["name"],
                    buyer["phone"]
                ))

                order_id = order_cursor.lastrowid
                order_number = f"ORD-{order_id:06d}"

                db.execute("""
                    UPDATE orders
                    SET order_number = ?
                    WHERE id = ?
                """, (order_number, order_id))

            flash(
                "Order " + order_number + " submitted! Total: "
                + format(total_price, ",.2f") + " ETB"
            )
            return redirect(url_for("my_orders"))

        except (ValueError, TypeError, sqlite3.Error) as error:
            flash("Order failed: " + str(error))
            return redirect(url_for("place_order", product_id=product_id))

    return page("Place Order", """
    <div class="card">

      <h2>Place Order / ትዕዛዝ ያስገቡ</h2>

      <h3>{{ p.name }}</h3>

      <p>Unit Price:
        <b>{{ "{:,.2f}".format(p.price or 0) }} ETB / {{ p.unit or "Piece" }}</b>
      </p>

      <p>Whole Item Price (all available stock):
        <b>{{ "{:,.2f}".format((p.price or 0) * (p.available_stock or 0)) }} ETB</b>
      </p>

      {% if p.wholesale_price and p.wholesale_price > 0 %}
        <p>Wholesale price:
          <b>{{ "{:,.2f}".format(p.wholesale_price) }} ETB / {{ p.unit or "Piece" }}</b>
        </p>
        <p>Minimum wholesale quantity:
          {{ p.wholesale_min_quantity or p.min_wholesale_qty or 1 }}
          {{ p.unit or "Piece" }}
        </p>
      {% endif %}

      <p>Package size: <b>{{ p.package_size or 1 }} {{ p.package_unit or p.unit or "Piece" }}</b> per {{ p.unit or "Piece" }}</p>

      <p>Available stock:
        <b>{{ p.available_stock }} {{ p.unit or "Piece" }}</b>
      </p>

      <form method="POST">

        <label>Quantity / የሚፈልጉት መጠን</label>

        <input
          type="number"
          name="quantity"
          id="orderQuantity"
          min="0.01"
          max="{{ p.available_stock }}"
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

    const retailPrice = {{ (p.price or 0)|tojson }};
    const wholesalePrice = {{ (p.wholesale_price or 0)|tojson }};
    const minimumWholesale = {{
        (p.wholesale_min_quantity or p.min_wholesale_qty or 1)|tojson
    }};
    const saleType = {{
        (p.sale_type or p.selling_type or "Retail")|tojson
    }};
    const unit = {{ (p.unit or "Piece")|tojson }};
    const packageSize = {{ (p.package_size or 1)|tojson }};
    const packageUnit = {{ (p.package_unit or p.unit or "Piece")|tojson }};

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
                " | Total Price: " + (quantity * price).toFixed(2) + " ETB" +
                " | Total Quantity: " + (quantity * packageSize).toLocaleString() + " " + packageUnit;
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
        rows = db.execute("""
            SELECT orders.*,
                   products.name AS product_name,
                   products.price AS product_price,
                   products.unit,
                   products.package_size,
                   products.package_unit,
                   users.name AS seller_name
            FROM orders
            LEFT JOIN products ON orders.product_id = products.id
            LEFT JOIN users ON orders.seller_id = users.id
            WHERE orders.buyer_id = ?
            ORDER BY orders.id DESC
        """, (session["user_id"],)).fetchall()

    # Group products using one order number
    grouped = {}

    for o in rows:
        number = o["order_number"] or ("ORD-%06d" % o["id"])

        if number not in grouped:
            grouped[number] = {
                "order_number": number,
                "created_at": o["created_at"],
                "seller_name": o["seller_name"],
                "status": o["status"],
                "items": [],
                "grand_total": 0
            }

        unit_price = (
            o["unit_price"]
            if o["unit_price"] and o["unit_price"] > 0
            else (o["product_price"] or 0)
        )

        line_total = (
            o["total_amount"]
            if o["total_amount"] and o["total_amount"] > 0
            else (
                o["total_price"]
                if o["total_price"] and o["total_price"] > 0
                else unit_price * o["quantity"]
            )
        )

        grouped[number]["items"].append({
            "id": o["id"],
            "product_name": o["product_name"] or "Product no longer available",
            "quantity": o["quantity"],
            "unit": o["unit"] or "Piece",
            "package_size": o["package_size"] or 1,
            "package_unit": o["package_unit"] or o["unit"] or "Piece",
            "unit_price": unit_price,
            "line_total": line_total
        })

        grouped[number]["grand_total"] += line_total

    orders = list(grouped.values())

    return page("My Orders", """
    <div class="card">
      <h2>My Orders / የእኔ ትዕዛዞች</h2>

      {% for o in orders %}
        <hr>

        <h3>Order Number: {{ o.order_number }}</h3>
        <p><b>Order Date:</b> {{ o.created_at }}</p>
        <p><b>Seller:</b> {{ o.seller_name or "Seller unavailable" }}</p>

        <div style="overflow-x:auto">
          <table style="width:100%;border-collapse:collapse">
            <tr>
              <th>Product</th>
              <th>Packages / Quantity</th>
              <th>Package Size</th>
              <th>Unit Price</th>
              <th>Total</th>
            </tr>

            {% for item in o.items %}
            <tr>
              <td>{{ item.product_name }}</td>
              <td>{{ item.quantity }} {{ item.unit }}</td>
              <td>{{ item.package_size }} {{ item.package_unit }}</td>
              <td>{{ "{:,.2f}".format(item.unit_price) }} ETB</td>
              <td>{{ "{:,.2f}".format(item.line_total) }} ETB</td>
            </tr>
            {% endfor %}
          </table>
        </div>

        <h3>Grand Total: {{ "{:,.2f}".format(o.grand_total) }} ETB</h3>
        <p>Status: <b>{{ o.status }}</b></p>

        {% if o.status == 'Pending' %}
          <form method="POST"
                action="{{ url_for('cancel_order', order_id=o.items[0].id) }}"
                onsubmit="return confirm('Cancel the entire order?');">
            <button type="submit" style="background:#b42318">
              Cancel Entire Order
            </button>
          </form>
        {% endif %}

      {% else %}
        <p>No orders yet.</p>
      {% endfor %}
    </div>
    """, orders=orders)



# ---------------- CANCEL ENTIRE ORDER ----------------

@app.route("/cancel-order/<int:order_id>", methods=["POST"])
@login_required
def cancel_order(order_id):

    try:
        with get_db() as db:

            selected = db.execute("""
                SELECT id, order_number
                FROM orders
                WHERE id = ?
                  AND buyer_id = ?
            """, (
                order_id,
                session["user_id"]
            )).fetchone()

            if not selected:
                flash(
                    "Order not found. / ትዕዛዙ አልተገኘም።"
                )
                return redirect(url_for("my_orders"))

            order_number = selected["order_number"]

            rows = db.execute("""
                SELECT id, product_id, quantity, status, stock_returned
                FROM orders
                WHERE buyer_id = ?
                  AND (
                    order_number = ?
                    OR (order_number IS NULL AND id = ?)
                  )
            """, (
                session["user_id"],
                order_number,
                selected["id"]
            )).fetchall()

            if not rows:
                flash(
                    "Order not found. / ትዕዛዙ አልተገኘም።"
                )
                return redirect(url_for("my_orders"))

            if any(row["status"] != "Pending" for row in rows):
                flash(
                    "Only Pending orders can be cancelled. / "
                    "Pending የሆኑ ትዕዛዞችን ብቻ መሰረዝ ይቻላል።"
                )
                return redirect(url_for("my_orders"))

            # Cancel all rows only if all are still Pending.
            result = db.execute("""
                UPDATE orders
                SET status = 'Cancelled'
                WHERE buyer_id = ?
                  AND status = 'Pending'
                  AND (
                    order_number = ?
                    OR (order_number IS NULL AND id = ?)
                  )
            """, (
                session["user_id"],
                order_number,
                selected["id"]
            ))

            if result.rowcount != len(rows):
                raise ValueError(
                    "Order changed. Please try again. / "
                    "የትዕዛዙ ሁኔታ ተቀይሯል። እንደገና ይሞክሩ።"
                )

            # Return stock only once for each order item.
            for row in rows:

                if row["stock_returned"]:
                    continue

                if not row["product_id"]:
                    continue

                stock_result = db.execute("""
                    UPDATE products
                    SET
                        stock_quantity = (
                            CASE
                                WHEN COALESCE(stock_quantity, 0) > 0
                                THEN stock_quantity
                                ELSE COALESCE(stock, 0)
                            END
                        ) + ?,

                        stock = (
                            CASE
                                WHEN COALESCE(stock_quantity, 0) > 0
                                THEN stock_quantity
                                ELSE COALESCE(stock, 0)
                            END
                        ) + ?

                    WHERE id = ?
                """, (
                    row["quantity"],
                    row["quantity"],
                    row["product_id"]
                ))

                if stock_result.rowcount != 1:
                    raise ValueError(
                        "Product stock could not be restored. / "
                        "የዕቃው ክምችት መመለስ አልተቻለም።"
                    )

                db.execute("""
                    UPDATE orders
                    SET stock_returned = 1
                    WHERE id = ?
                      AND stock_returned = 0
                """, (row["id"],))

        flash(
            "Entire order cancelled. All item stocks returned. / "
            "ትዕዛዙ ተሰርዟል። የዕቃዎቹ ክምችት ተመልሷል።"
        )

        return redirect(url_for("my_orders"))

    except (ValueError, TypeError, sqlite3.Error) as error:
        flash(
            "Cancellation failed / መሰረዝ አልተሳካም: " + str(error)
        )
        return redirect(url_for("my_orders"))


# ---------------- SELLER ORDERS ----------------

@app.route("/seller-orders")
@login_required
def seller_orders():

    with get_db() as db:
        rows = db.execute("""
            SELECT orders.*,
                   products.name AS product_name,
                   products.price AS product_price,
                   products.unit,
                   products.package_size,
                   products.package_unit,
                   COALESCE(orders.buyer_name, users.name) AS buyer_name,
                   COALESCE(orders.buyer_phone, users.phone) AS buyer_phone
            FROM orders
            LEFT JOIN products ON orders.product_id = products.id
            LEFT JOIN users ON orders.buyer_id = users.id
            WHERE orders.seller_id = ?
            ORDER BY orders.id DESC
        """, (session["user_id"],)).fetchall()

    grouped = {}

    for o in rows:
        number = o["order_number"] or ("ORD-%06d" % o["id"])

        if number not in grouped:
            grouped[number] = {
                "order_number": number,
                "created_at": o["created_at"],
                "buyer_name": o["buyer_name"],
                "buyer_phone": o["buyer_phone"],
                "message": o["message"],
                "status": o["status"],
                "items": [],
                "grand_total": 0
            }

        unit_price = (
            o["unit_price"]
            if o["unit_price"] and o["unit_price"] > 0
            else (o["product_price"] or 0)
        )

        line_total = (
            o["total_amount"]
            if o["total_amount"] and o["total_amount"] > 0
            else (
                o["total_price"]
                if o["total_price"] and o["total_price"] > 0
                else unit_price * o["quantity"]
            )
        )

        grouped[number]["items"].append({
            "id": o["id"],
            "product_name": o["product_name"] or "Product no longer available",
            "quantity": o["quantity"],
            "unit": o["unit"] or "Piece",
            "package_size": o["package_size"] or 1,
            "package_unit": o["package_unit"] or o["unit"] or "Piece",
            "unit_price": unit_price,
            "line_total": line_total
        })

        grouped[number]["grand_total"] += line_total

    orders = list(grouped.values())

    return page("Seller Orders", """
    <div class="card">
      <h2>Customer Orders / የደንበኞች ትዕዛዝ</h2>

      {% for o in orders %}
        <hr>

        <h3>Order Number: {{ o.order_number }}</h3>
        <p><b>Order Date:</b> {{ o.created_at }}</p>
        <p><b>Buyer:</b> {{ o.buyer_name or "Buyer unavailable" }}</p>
        <p><b>Phone:</b> {{ o.buyer_phone or "Not provided" }}</p>

        <div style="overflow-x:auto">
          <table style="width:100%;border-collapse:collapse">
            <tr>
              <th>Product</th>
              <th>Packages / Quantity</th>
              <th>Package Size</th>
              <th>Unit Price</th>
              <th>Total</th>
            </tr>

            {% for item in o.items %}
            <tr>
              <td>{{ item.product_name }}</td>
              <td>{{ item.quantity }} {{ item.unit }}</td>
              <td>{{ item.package_size }} {{ item.package_unit }}</td>
              <td>{{ "{:,.2f}".format(item.unit_price) }} ETB</td>
              <td>{{ "{:,.2f}".format(item.line_total) }} ETB</td>
            </tr>
            {% endfor %}
          </table>
        </div>

        <h3>Grand Total: {{ "{:,.2f}".format(o.grand_total) }} ETB</h3>
        <p>Message: {{ o.message or "No message" }}</p>
        <p>Status: <b>{{ o.status }}</b></p>

        {% if o.status == 'Pending' %}
          <form method="POST" action="{{ url_for('update_order', order_id=o.items[0].id) }}" style="display:inline">
            <input type="hidden" name="status" value="Accepted">
            <button type="submit">Accept Entire Order</button>
          </form>

          <form method="POST" action="{{ url_for('update_order', order_id=o.items[0].id) }}" style="display:inline">
            <input type="hidden" name="status" value="Rejected">
            <button type="submit" style="background:#b42318">
              Reject Entire Order
            </button>
          </form>

        {% elif o.status == 'Accepted' %}
          <form method="POST" action="{{ url_for('update_order', order_id=o.items[0].id) }}">
            <input type="hidden" name="status" value="Processing">
            <button type="submit">Start Processing</button>
          </form>

        {% elif o.status == 'Processing' %}
          <form method="POST" action="{{ url_for('update_order', order_id=o.items[0].id) }}">
            <input type="hidden" name="status" value="Shipped">
            <button type="submit">Mark as Shipped</button>
          </form>

        {% elif o.status == 'Shipped' %}
          <form method="POST" action="{{ url_for('update_order', order_id=o.items[0].id) }}">
            <input type="hidden" name="status" value="Delivered">
            <button type="submit">Mark as Delivered</button>
          </form>
        {% endif %}

      {% else %}
        <p>No customer orders yet.</p>
      {% endfor %}
    </div>
    """, orders=orders)





# ---------------- UPDATE ENTIRE ORDER STATUS ----------------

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

        selected = db.execute("""
            SELECT id, order_number, status
            FROM orders
            WHERE id = ? AND seller_id = ?
        """, (order_id, session["user_id"])).fetchone()

        if not selected:
            flash("Order not found or you are not allowed to update it.")
            return redirect(url_for("seller_orders"))

        order_number = selected["order_number"]

        if not order_number:
            order_number = "ORD-%06d" % selected["id"]

        rows = db.execute("""
            SELECT id, product_id, quantity, status, stock_returned
            FROM orders
            WHERE seller_id = ?
              AND (
                  order_number = ?
                  OR (order_number IS NULL AND id = ?)
              )
        """, (
            session["user_id"],
            order_number,
            selected["id"]
        )).fetchall()

        if not rows:
            flash("Order items not found.")
            return redirect(url_for("seller_orders"))

        current_status = selected["status"]

        # All products in one order must have the same status.
        if any(row["status"] != current_status for row in rows):
            flash("Order items have different statuses. Please review this order.")
            return redirect(url_for("seller_orders"))

        if new_status not in transitions.get(current_status, []):
            flash("This order status change is not allowed.")
            return redirect(url_for("seller_orders"))

        # Update all items belonging to this order.
        result = db.execute("""
            UPDATE orders
            SET status = ?
            WHERE seller_id = ?
              AND status = ?
              AND (
                  order_number = ?
                  OR (order_number IS NULL AND id = ?)
              )
        """, (
            new_status,
            session["user_id"],
            current_status,
            order_number,
            selected["id"]
        ))

        if result.rowcount != len(rows):
            raise Exception("Order update was incomplete. Please try again.")

        # Return stock for every item when the entire order is rejected.
        if new_status == "Rejected":

            for row in rows:

                if not row["stock_returned"] and row["product_id"]:

                    db.execute("""
                        UPDATE products
                        SET
                            stock_quantity = (
                                CASE
                                    WHEN COALESCE(stock_quantity, 0) > 0
                                    THEN stock_quantity
                                    ELSE COALESCE(stock, 0)
                                END
                            ) + ?,

                            stock = (
                                CASE
                                    WHEN COALESCE(stock_quantity, 0) > 0
                                    THEN stock_quantity
                                    ELSE COALESCE(stock, 0)
                                END
                            ) + ?

                        WHERE id = ?
                    """, (
                        row["quantity"],
                        row["quantity"],
                        row["product_id"]
                    ))

                    db.execute("""
                        UPDATE orders
                        SET stock_returned = 1
                        WHERE id = ?
                    """, (row["id"],))

    flash("Entire order updated to " + new_status + ".")
    return redirect(url_for("seller_orders"))

# ---------------- ERROR HANDLERS ----------------

@app.errorhandler(413)
def file_too_large(error):
    return "Image is too large. Maximum size is 5 MB.", 413


@app.route("/health")
def health():
    return {"status": "ok", "app": "FAST EXCHANGE ADDIS"}


# Initialize database when application starts
init_db()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )
