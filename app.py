
import time
import os
import sqlite3
from functools import wraps

from flask import (
    Flask, render_template, request,
    jsonify, redirect, url_for, session
)
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from google import genai
from google.genai import types
from io import BytesIO
from pypdf import PdfReader
from werkzeug.utils import secure_filename

load_dotenv()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

app.secret_key = os.getenv("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY missing in environment variables")

DATABASE = os.getenv(
    "DATABASE_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "tar_ai.db")
)

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_NAME = os.getenv("ADMIN_NAME", "Tarun Upadhyay").strip()

api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key) if api_key else None


# DATABASE CONNECTION
def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


# DATABASE SETUP
def init_db():
    with get_db() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                is_blocked INTEGER NOT NULL DEFAULT 0
            )
        """)

        columns = [
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(users)"
            ).fetchall()
        ]

        if "role" not in columns:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN role TEXT NOT NULL DEFAULT 'user'
            """)

        if "is_blocked" not in columns:
            conn.execute("""
                ALTER TABLE users
                ADD COLUMN is_blocked INTEGER NOT NULL DEFAULT 0
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS chat_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL DEFAULT 'New Chat',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id)
            )
        """)

        # FIXED ADMIN SETUP
        if not ADMIN_EMAIL or not ADMIN_PASSWORD:
            raise RuntimeError(
                "ADMIN_EMAIL and ADMIN_PASSWORD must be set."
            )

        if len(ADMIN_PASSWORD) < 8:
            raise RuntimeError(
                "ADMIN_PASSWORD must be at least 8 characters."
            )

        # Remove admin role from every other account
        conn.execute("""
            UPDATE users
            SET role = 'user'
            WHERE role = 'admin'
            AND lower(email) != ?
        """, (ADMIN_EMAIL,))

        admin_user = conn.execute("""
            SELECT id FROM users
            WHERE lower(email) = ?
        """, (ADMIN_EMAIL,)).fetchone()

        admin_password_hash = generate_password_hash(
            ADMIN_PASSWORD
        )

        if admin_user:
            conn.execute("""
                UPDATE users
                SET name = ?,
                    password = ?,
                    role = 'admin',
                    is_blocked = 0
                WHERE id = ?
            """, (
                ADMIN_NAME or "Tarun Upadhyay",
                admin_password_hash,
                admin_user["id"]
            ))
        else:
            conn.execute("""
                INSERT INTO users
                (name, email, password, role, is_blocked)
                VALUES (?, ?, ?, 'admin', 0)
            """, (
                ADMIN_NAME or "Tarun Upadhyay",
                ADMIN_EMAIL,
                admin_password_hash
            ))


init_db()


# AUTHENTICATION DECORATORS
def login_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("login"))

        with get_db() as conn:
            user = conn.execute(
                "SELECT is_blocked FROM users WHERE id = ?",
                (session["user_id"],)
            ).fetchone()

        if not user or user["is_blocked"]:
            session.clear()
            return redirect(url_for("login"))

        return func(*args, **kwargs)

    return wrapper


def admin_required(func):
    @wraps(func)
    def wrapper(*args, **kwargs):

        if "user_id" not in session:
            return redirect(url_for("admin_login"))

        if session.get("role") != "admin":
            return "Access Denied: Admin only", 403

        with get_db() as conn:
            user = conn.execute("""
                SELECT role, is_blocked
                FROM users
                WHERE id = ?
            """, (session["user_id"],)).fetchone()

        if (
            not user
            or user["role"] != "admin"
            or user["is_blocked"]
        ):
            session.clear()
            return redirect(url_for("admin_login"))

        return func(*args, **kwargs)

    return wrapper


# HOME
@app.route("/")
def home():
    if "user_id" not in session:
        return redirect(url_for("login"))

    return render_template(
        "index.html",
        username=session.get("name")
    )


# USER REGISTRATION
@app.route("/register", methods=["GET", "POST"])
def register():

    error = None

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            error = "All fields are required."

        elif email == ADMIN_EMAIL:
            error = "This email is reserved for the administrator."

        elif len(password) < 8:
            error = "Password must be at least 8 characters."

        else:
            hashed_password = generate_password_hash(password)

            try:
                with get_db() as conn:
                    conn.execute("""
                        INSERT INTO users
                        (name, email, password, role)
                        VALUES (?, ?, ?, 'user')
                    """, (name, email, hashed_password))

                return redirect(url_for("login"))

            except sqlite3.IntegrityError:
                error = "Email already registered."

    return render_template("register.html", error=error)


# CREATE NEW CHAT
@app.route("/api/conversations", methods=["POST"])
@login_required
def create_conversation():

    data = request.get_json() or {}
    title = data.get("title", "New Chat").strip()[:100]

    with get_db() as conn:
        cursor = conn.execute("""
            INSERT INTO conversations (user_id, title)
            VALUES (?, ?)
        """, (session["user_id"], title or "New Chat"))

        conversation_id = cursor.lastrowid

    return jsonify({
        "success": True,
        "conversation_id": conversation_id,
        "title": title or "New Chat"
    })


# GET CHAT HISTORY
@app.route("/api/conversations", methods=["GET"])
@login_required
def get_conversations():

    with get_db() as conn:
        conversations = conn.execute("""
            SELECT id, title, created_at, updated_at
            FROM conversations
            WHERE user_id = ?
            ORDER BY updated_at DESC
        """, (session["user_id"],)).fetchall()

    return jsonify([
        dict(chat) for chat in conversations
    ])


# GET MESSAGES OF ONE CHAT
@app.route("/api/conversations/<int:conversation_id>", methods=["GET"])
@login_required
def get_conversation(conversation_id):

    with get_db() as conn:

        chat = conn.execute("""
            SELECT id, title
            FROM conversations
            WHERE id = ? AND user_id = ?
        """, (conversation_id, session["user_id"])).fetchone()

        if not chat:
            return jsonify({"error": "Chat not found"}), 404

        messages = conn.execute("""
            SELECT role, content, created_at
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id ASC
        """, (conversation_id,)).fetchall()

    return jsonify({
        "conversation": dict(chat),
        "messages": [dict(msg) for msg in messages]
    })


# USER LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    error = None

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with get_db() as conn:
            user = conn.execute(
                "SELECT * FROM users WHERE email = ?",
                (email,)
            ).fetchone()

        if user and check_password_hash(user["password"], password):

            if user["is_blocked"]:
                error = "Your account has been blocked."

            elif user["role"] == "admin":
                error = "Please use the Admin Login page."

            else:
                session.clear()
                session["user_id"] = user["id"]
                session["name"] = user["name"]
                session["role"] = user["role"]

                return redirect(url_for("home"))

        else:
            error = "Invalid email or password."

    return render_template("login.html", error=error)


# ADMIN LOGIN
@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():

    error = None

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # Only configured admin email is allowed
        if email != ADMIN_EMAIL:
            error = "Invalid admin credentials."

        else:
            with get_db() as conn:
                user = conn.execute("""
                    SELECT * FROM users
                    WHERE email = ? AND role = 'admin'
                """, (ADMIN_EMAIL,)).fetchone()

            if user and check_password_hash(
                user["password"], password
            ):

                if user["is_blocked"]:
                    error = "Admin account is blocked."

                else:
                    session.clear()
                    session["user_id"] = user["id"]
                    session["name"] = user["name"]
                    session["role"] = "admin"

                    return redirect(url_for("admin_dashboard"))

            else:
                error = "Invalid admin credentials."

    return render_template("admin_login.html", error=error)


# ADMIN DASHBOARD
@app.route("/admin")
@admin_required
def admin_dashboard():

    with get_db() as conn:

        total_users = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'user'"
        ).fetchone()[0]

        blocked_users = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'user' AND is_blocked = 1"
        ).fetchone()[0]

        total_requests = conn.execute(
            "SELECT COUNT(*) FROM chat_logs"
        ).fetchone()[0]

        daily_requests = conn.execute("""
            SELECT COUNT(*) FROM chat_logs
            WHERE date(created_at) = date('now', 'localtime')
        """).fetchone()[0]

        users = conn.execute("""
            SELECT id, name, email, is_blocked
            FROM users
            WHERE role = 'user'
            ORDER BY id DESC
        """).fetchall()

    return render_template(
        "admin.html",
        username=session.get("name"),
        total_users=total_users,
        blocked_users=blocked_users,
        total_requests=total_requests,
        daily_requests=daily_requests,
        users=users
    )


# CHAT API
@app.route("/api/chat", methods=["POST"])
@login_required
def chat():

    try:
        if not client:
            return jsonify({
                "error": "Gemini API key missing."
            }), 500

        data = request.form
        message = data.get("message", "").strip()
        conversation_id = data.get("conversation_id")

        files = request.files.getlist("files")

        pdf_text = ""
        image_parts = []
        attachment_names = []

        if not message and not files:
            return jsonify({
                "error": "Please enter a message or attach a file"
            }), 400

        if not conversation_id:
            return jsonify({
                "error": "Conversation ID is required"
            }), 400

        if len(files) > 5:
            return jsonify({
                "error": "Maximum 5 files allowed"
            }), 400

        allowed_types = [
            "application/pdf",
            "image/jpeg",
            "image/png"
        ]

        for file in files:
            if not file.filename:
                continue

            mime_type = file.mimetype

            if mime_type not in allowed_types:
                return jsonify({
                    "error": f"Unsupported file: {file.filename}"
                }), 400

            file_bytes = file.read()

            if not file_bytes:
                return jsonify({
                    "error": f"Empty file: {file.filename}"
                }), 400

            attachment_names.append(file.filename)

            if mime_type == "application/pdf":
                pdf_reader = PdfReader(BytesIO(file_bytes))

                for page in pdf_reader.pages:
                    pdf_text += page.extract_text() or ""

            else:
                image_parts.append(
                    types.Part.from_bytes(
                        data=file_bytes,
                        mime_type=mime_type
                    )
                )

        with get_db() as conn:

            chat = conn.execute("""
                SELECT id, title
                FROM conversations
                WHERE id = ? AND user_id = ?
            """, (conversation_id, session["user_id"])).fetchone()

            if not chat:
                return jsonify({
                    "error": "Conversation not found"
                }), 404

            saved_message = message

            if attachment_names:
                saved_message += "\n\nAttachments: " + ", ".join(
                    attachment_names
                )

            conn.execute("""
                INSERT INTO messages
                (conversation_id, role, content)
                VALUES (?, ?, ?)
            """, (conversation_id, "user", saved_message))

        prompt = (
            "You are TAR AI, developed by Tarun Upadhyay and powered by Google Gemini. "
            "Never claim Google developed TAR AI. "
            "If asked who developed you, say: "
            "I am TAR AI, developed by Tarun Upadhyay and powered by Google Gemini.\n\n"
            "Answer the user's actual question directly and naturally. "
            "Do not mention uploaded PDFs, images, attachments, or missing files "
            "unless the user specifically asks about them or their contents. "
            "If files are attached and relevant to the user's question, analyze them. "
            "Never add unnecessary notes about empty PDF content.\n\n"
            "User message: " + message +
            "\n\nPDF content:\n" + pdf_text
        )

        gemini_contents = [prompt]
        gemini_contents.extend(image_parts)

        response = None
        max_retries = 3
        gemini_start = time.time()

        for attempt in range(max_retries):
            try:
                response = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=gemini_contents
                )
                break

            except Exception as e:
                error_text = str(e)

                if (
                    "503" in error_text
                    or "UNAVAILABLE" in error_text
                    or "429" in error_text
                ):
                    print(
                        f"Gemini temporary error. Retry {attempt + 1}/{max_retries}"
                    )

                    if attempt < max_retries - 1:
                        time.sleep(2 ** (attempt + 1))
                    else:
                        raise
                else:
                    raise

        print(
            "GEMINI RESPONSE TIME:",
            round(time.time() - gemini_start, 2),
            "seconds"
        )

        reply = response.text or "Sorry, I couldn't generate a response."

        with get_db() as conn:

            conn.execute("""
                INSERT INTO messages
                (conversation_id, role, content)
                VALUES (?, ?, ?)
            """, (conversation_id, "assistant", reply))

            conn.execute("""
                UPDATE conversations
                SET updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (conversation_id,))

            conn.execute("""
                INSERT INTO chat_logs (user_id)
                VALUES (?)
            """, (session["user_id"],))

        return jsonify({
            "reply": reply,
            "conversation_id": conversation_id
        })

    except Exception as e:
        error_text = str(e)
        print("TAR AI ERROR:", error_text)

        if (
            "503" in error_text
            or "UNAVAILABLE" in error_text
            or "429" in error_text
        ):
            return jsonify({
                "error": "TAR AI is receiving too many requests right now. Please try again in a few moments."
            }), 503

        return jsonify({
            "error": "Something went wrong. Please try again."
        }), 500


# BLOCK / UNBLOCK USER
@app.route("/admin/toggle-user/<int:user_id>", methods=["POST"])
@admin_required
def toggle_user(user_id):

    with get_db() as conn:
        conn.execute("""
            UPDATE users
            SET is_blocked = CASE
                WHEN is_blocked = 1 THEN 0
                ELSE 1
            END
            WHERE id = ? AND role = 'user'
        """, (user_id,))

    return redirect(url_for("admin_dashboard"))


# DELETE USER
@app.route("/admin/delete-user/<int:user_id>", methods=["POST"])
@admin_required
def delete_user(user_id):

    with get_db() as conn:
        conn.execute(
            "DELETE FROM chat_logs WHERE user_id = ?",
            (user_id,)
        )

        conn.execute(
            "DELETE FROM users WHERE id = ? AND role = 'user'",
            (user_id,)
        )

    return redirect(url_for("admin_dashboard"))


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# HEALTH CHECK
@app.route("/api/health")
def health():
    return jsonify({
        "status": "success",
        "message": "TAR AI Backend is running!"
    })


# DELETE CONVERSATION
@app.route("/api/conversations/<int:conversation_id>", methods=["DELETE"])
@login_required
def delete_conversation(conversation_id):

    with get_db() as conn:

        chat = conn.execute("""
            SELECT id FROM conversations
            WHERE id = ? AND user_id = ?
        """, (conversation_id, session["user_id"])).fetchone()

        if not chat:
            return jsonify({
                "error": "Conversation not found"
            }), 404

        conn.execute("""
            DELETE FROM messages
            WHERE conversation_id = ?
        """, (conversation_id,))

        conn.execute("""
            DELETE FROM conversations
            WHERE id = ? AND user_id = ?
        """, (conversation_id, session["user_id"]))

    return jsonify({
        "success": True,
        "message": "Conversation deleted"
    })


# RENAME CONVERSATION
@app.route("/api/conversations/<int:conversation_id>", methods=["PATCH"])
@login_required
def rename_conversation(conversation_id):

    data = request.get_json() or {}
    title = data.get("title", "")

    if not isinstance(title, str) or not title.strip():
        return jsonify({
            "error": "Chat title is required"
        }), 400

    title = title.strip()[:100]

    with get_db() as conn:

        chat = conn.execute("""
            SELECT id FROM conversations
            WHERE id = ? AND user_id = ?
        """, (conversation_id, session["user_id"])).fetchone()

        if not chat:
            return jsonify({
                "error": "Conversation not found"
            }), 404

        conn.execute("""
            UPDATE conversations
            SET title = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
        """, (title, conversation_id, session["user_id"]))

    return jsonify({
        "success": True,
        "title": title
    })


if __name__ == "__main__":
    app.run(debug=True)
