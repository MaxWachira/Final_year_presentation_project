from flask import render_template, request, redirect, url_for, flash, make_response
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db
from app.models.user import User
from sqlalchemy import or_
from . import auth
import re
import os
import hmac
import hashlib

ADMIN_SECRET_KEY = os.getenv("ADMIN_SECRET_KEY", "default_admin_key_change_me")

@auth.after_request
def set_no_cache_headers(response):
    if request.endpoint and 'auth.' in request.endpoint:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "-1"
    return response

@auth.route('/login', methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        # If already logged in, redirect based on role immediately
        if current_user.role == 'admin':
            return redirect(url_for('index'))
        else:
            return redirect(url_for('search.search_views.chat_page'))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        remember = request.form.get("remember", False)
        
        if not identifier or not password:
            flash("Please enter both username/email and password.", "error")
            return render_template("login.html")

        user = User.query.filter(
            or_(User.username == identifier, User.email == identifier)
        ).first()
        
        if user and user.check_password(password):
            login_user(user, remember=remember)
            next_page = request.args.get("next")
            flash("Login successful!", "success")
            
            if next_page:
                return redirect(next_page)
            elif user.role == 'admin':
                return redirect(url_for('index'))
            else:
                return redirect(url_for('search.search_views.chat_page'))
        else:
            flash("Invalid username/email or password", "error")
    
    return render_template("login.html")

@auth.route('/register', methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        if current_user.role == 'admin':
            return redirect(url_for('index'))
        else:
            return redirect(url_for('search.search_views.chat_page'))
    
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        role = request.form.get("role", "user")
        admin_key = request.form.get("admin_key", "").strip()
        
        errors = []

        # Validation (Same as before)
        if len(username) < 3:
            errors.append("Username must be at least 3 characters")
        if not re.match(r"^[a-zA-Z][a-zA-Z0-9_]*$", username):
            errors.append("Username must start with a letter and contain only letters, numbers, or underscores")
        if username.isdigit():
            errors.append("Username cannot be numbers only")
        if not re.match(r"[^@]+@[^@]+\.[^@]+", email):
            errors.append("Invalid email address")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters")
        if password != confirm_password:
            errors.append("Passwords do not match")
        if not re.search(r"[A-Z]", password):
            errors.append("Password must include at least one uppercase letter")
        if not re.search(r"[a-z]", password):
            errors.append("Password must include at least one lowercase letter")
        if not re.search(r"\d", password):
            errors.append("Password must include at least one number")
        if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
            errors.append("Password must include at least one special character")
        if role not in ['user', 'admin']:
            errors.append("Invalid role selected")
        if role == 'admin':
            if not admin_key:
                errors.append("Admin registration key is required")
            else:
                if not hmac.compare_digest(admin_key.encode(), ADMIN_SECRET_KEY.encode()):
                    errors.append("Invalid admin registration key")
        if User.query.filter_by(username=username).first():
            errors.append("Username already exists")
        if User.query.filter_by(email=email).first():
            errors.append("Email already registered")

        if errors:
            for error in errors:
                flash(error, "error")
            return render_template("register.html", role=role)

        try:
            user = User(username=username, email=email, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash("Registration successful! Please login.", "success")
            return redirect(url_for("auth.login"))
        except Exception as e:
            db.session.rollback()
            print(f"Registration error: {e}")
            flash("An unexpected error occurred.", "error")
            return render_template("register.html", role=role)
    
    return render_template("register.html")

@auth.route('/logout', methods=["GET", "POST"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out", "info")
    return redirect(url_for("auth.login"))