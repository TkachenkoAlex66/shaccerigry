# -*- coding: utf-8 -*-
"""
shaccerigry — веб-платформа игр
Flask-приложение: каталог, загрузка, модерация.
Запуск локально:  python app.py
На Render:        gunicorn app:app
"""

import os
import json
import uuid
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, send_from_directory, abort
)
from werkzeug.utils import secure_filename

# ─────────────────── Настройки ───────────────────

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "shaccerigry-dev-key-change-me")

# Секретная команда для доступа в ADMIN (регистр и дефис важны!)
SECRET_COMMAND = "/insort gunicorn in:secret_2027 openS-"

# Пути
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "games.json")
UPLOAD_ROOT = os.path.join(BASE_DIR, "static", "uploads")

# Лимиты
MAX_FILES = 80
ALLOWED_COVER = {"png", "jpg", "jpeg", "gif", "webp"}

# Создаём папки, если их нет
os.makedirs(UPLOAD_ROOT, exist_ok=True)
os.makedirs(os.path.join(BASE_DIR, "data"), exist_ok=True)
if not os.path.exists(DATA_FILE):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump([], f)


# ─────────────────── Работа с данными ───────────────────

def load_games():
    """Читает список игр из JSON."""
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return []


def save_games(games):
    """Сохраняет список игр в JSON."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(games, f, ensure_ascii=False, indent=2)


def get_game(game_id):
    """Находит игру по id."""
    for g in load_games():
        if g["id"] == game_id:
            return g
    return None


# ─────────────────── Декоратор админа ───────────────────

def admin_required(f):
    """Пускает только если session['is_admin'] == True."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("is_admin"):
            flash("Нет доступа. Введите секретную команду в Настройках.", "err")
            return redirect(url_for("settings"))
        return f(*args, **kwargs)
    return decorated


# ─────────────────── Маршруты ───────────────────

@app.route("/")
def index():
    """Главная: список одобренных игр."""
    games = [g for g in load_games() if g.get("status") == "approved"]
    # новые сверху
    games.sort(key=lambda x: x.get("created", ""), reverse=True)
    return render_template("index.html", games=games)


@app.route("/upload", methods=["GET", "POST"])
def upload():
    """Загрузка новой игры → статус pending."""
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        rules = request.form.get("rules", "").strip()

        if not title or not description:
            flash("Название и описание обязательны.", "err")
            return redirect(url_for("upload"))

        # Уникальный id игры
        game_id = uuid.uuid4().hex[:12]
        game_dir = os.path.join(UPLOAD_ROOT, game_id)
        os.makedirs(game_dir, exist_ok=True)

        # Обложка
        cover_name = None
        cover = request.files.get("cover")
        if cover and cover.filename:
            ext = cover.filename.rsplit(".", 1)[-1].lower()
            if ext in ALLOWED_COVER:
                cover_name = "cover." + ext
                cover.save(os.path.join(game_dir, cover_name))

        # Файлы игры (до 80)
        files = request.files.getlist("files")
        saved_files = []
        for f in files[:MAX_FILES]:
            if f and f.filename:
                fname = secure_filename(f.filename)
                if fname:
                    f.save(os.path.join(game_dir, fname))
                    saved_files.append(fname)

        # Запись в базу
        game = {
            "id": game_id,
            "title": title[:80],
            "description": description[:500],
            "rules": rules[:1000],
            "cover": cover_name,
            "files": saved_files,
            "file_count": len(saved_files),
            "status": "pending",   # pending | approved | rejected
            "errors": "",
            "created": datetime.utcnow().strftime("%Y-%m-%d %H:%M"),
        }
        games = load_games()
        games.append(game)
        save_games(games)

        flash("Игра отправлена на модерацию. Спасибо!", "ok")
        return redirect(url_for("index"))

    return render_template("upload.html")


@app.route("/settings", methods=["GET", "POST"])
def settings():
    """
    Настройки → i → admin → command.
    При совпадении с SECRET_COMMAND открывается доступ ADMIN.
    """
    if request.method == "POST":
        cmd = request.form.get("command", "")
        # Сравнение строгое: регистр и дефис важны
        if cmd == SECRET_COMMAND:
            session["is_admin"] = True
            flash("Доступ ADMIN открыт.", "ok")
        else:
            session.pop("is_admin", None)
            flash("Неверная команда.", "err")
        return redirect(url_for("settings"))

    return render_template("settings.html")


@app.route("/admin/moderation")
@admin_required
def admin_moderation():
    """ADMIN → in → modyracya: очередь на проверку."""
    pending = [g for g in load_games() if g.get("status") == "pending"]
    pending.sort(key=lambda x: x.get("created", ""))
    return render_template("admin_moderation.html", pending=pending)


@app.route("/admin/moderate/<game_id>", methods=["POST"])
@admin_required
def admin_moderate(game_id):
    """Одобрить или отклонить игру."""
    action = request.form.get("action")
    errors = request.form.get("errors", "").strip()

    games = load_games()
    found = False
    for g in games:
        if g["id"] == game_id:
            found = True
            if action == "approve":
                g["status"] = "approved"
                g["errors"] = ""
                flash(f"Игра «{g['title']}» одобрена.", "ok")
            elif action == "reject":
                g["status"] = "rejected"
                g["errors"] = errors
                flash(f"Игра «{g['title']}» отклонена.", "info")
            break

    if found:
        save_games(games)
    else:
        flash("Игра не найдена.", "err")

    return redirect(url_for("admin_moderation"))


@app.route("/uploads/<game_id>/<path:filename>")
def uploaded_file(game_id, filename):
    """Отдаёт файлы из static/uploads/<id>/."""
    folder = os.path.join(UPLOAD_ROOT, game_id)
    if not os.path.isdir(folder):
        abort(404)
    return send_from_directory(folder, filename)


# ─────────────────── Точка входа ───────────────────

if __name__ == "__main__":
    # Локальный запуск (на Render используется gunicorn app:app)
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
