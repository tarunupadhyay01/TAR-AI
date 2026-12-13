
from app import app, get_db, init_db
from werkzeug.security import generate_password_hash
from getpass import getpass

email = "upadhyaytarun636@gmail.com"
name = "Tarun Upadhyay"

init_db()

password = getpass("Create Admin Password: ")

if len(password) < 8:
    print("Password must be at least 8 characters.")
    raise SystemExit

hashed_password = generate_password_hash(password)

with app.app_context():
    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?",
            (email,)
        ).fetchone()

        if existing:
            conn.execute("""
                UPDATE users
                SET name = ?, password = ?, role = 'admin',
                    is_blocked = 0
                WHERE email = ?
            """, (name, hashed_password, email))
        else:
            conn.execute("""
                INSERT INTO users (name, email, password, role)
                VALUES (?, ?, ?, 'admin')
            """, (name, email, hashed_password))

print("TAR AI Admin Account Created Successfully!")
