from flask import Flask, render_template, request, send_file, redirect, url_for, session, flash
from calculations.absorption_solver import solve_absorption, sensitivity_analysis
from calculations.desorption_solver import solve_desorption
from calculations.report import create_report
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from flask_bcrypt import Bcrypt
from flask_mail import Mail, Message
import logging
import numpy as np
import plotly.graph_objs as go
import plotly
import json
import os
import secrets
import time
import tracemalloc
from werkzeug.security import check_password_hash

load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or os.environ.get("FLASK_SECRET_KEY", "dev-secret-key-1234")
app.config["MAIL_SERVER"] = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
app.config["MAIL_PORT"] = int(os.environ.get("MAIL_PORT", 587))
app.config["MAIL_USE_TLS"] = str(os.environ.get("MAIL_USE_TLS", "true")).strip().lower() in {"1", "true", "yes", "on"}
app.config["MAIL_USERNAME"] = os.environ.get("MAIL_USERNAME")
app.config["MAIL_PASSWORD"] = os.environ.get("MAIL_PASSWORD")
app.config["MAIL_DEFAULT_SENDER"] = os.environ.get("MAIL_DEFAULT_SENDER") or os.environ.get("MAIL_USERNAME")
USER_DB = os.path.join(os.path.dirname(__file__), "users.json")
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "static", "user_uploads")
CODE_EXPIRY_MINUTES = 15

mail = Mail(app)
bcrypt = Bcrypt(app)


def load_users():
    if not os.path.exists(USER_DB):
        return {}
    with open(USER_DB, "r", encoding="utf-8") as f:
        return json.load(f)


def save_users(users):
    with open(USER_DB, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)


def normalize_email(email):
    return email.strip().lower()


def find_user_by_username(username, users=None):
    users = users if users is not None else load_users()
    normalized_username = username.strip().lower()
    if not normalized_username:
        return None, None

    if normalized_username in users:
        return normalized_username, users[normalized_username]

    for stored_username, user in users.items():
        if stored_username.strip().lower() == normalized_username:
            return stored_username, user

    return None, None


def find_user_by_email(email, users=None):
    users = users if users is not None else load_users()
    normalized_email = normalize_email(email)
    if not normalized_email:
        return None, None

    for stored_username, user in users.items():
        stored_email = normalize_email(user.get("email", "")) if user.get("email") else ""
        if stored_email == normalized_email:
            return stored_username, user

    return None, None


def find_user_by_identifier(identifier, users=None):
    users = users if users is not None else load_users()
    stored_username, user = find_user_by_username(identifier, users)
    if user:
        return stored_username, user
    return find_user_by_email(identifier, users)


def generate_code():
    return f"{secrets.randbelow(1000000):06d}"


def build_expiry(minutes=CODE_EXPIRY_MINUTES):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def parse_expiry(value):
    if not value:
        return None

    expiry = datetime.fromisoformat(value)
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return expiry


def is_code_expired(value):
    expiry = parse_expiry(value)
    if expiry is None:
        return True
    return datetime.now(timezone.utc) > expiry


def password_valid(pw):
    return len(pw) >= 8


def hash_password(password):
    return bcrypt.generate_password_hash(password).decode("utf-8")


def verify_password(stored_password, password):
    if not stored_password or not password:
        return False

    if stored_password.startswith("$2"):
        try:
            return bcrypt.check_password_hash(stored_password, password)
        except ValueError:
            return False

    try:
        return check_password_hash(stored_password, password)
    except (TypeError, ValueError):
        try:
            return bcrypt.check_password_hash(stored_password, password)
        except ValueError:
            return False


def is_user_verified(user):
    return user.get("verified", True)


def get_display_name(user, username=None):
    first_name = user.get("first_name", "").strip()
    last_name = user.get("last_name", "").strip()
    full_name = " ".join(part for part in [first_name, last_name] if part)
    return full_name or username or user.get("username", "")


def send_verification_email(recipient_email, code):
    msg = Message(
        "Your verification code - Gas Absorption Analysis",
        recipients=[recipient_email],
        body=(
            "Hello,\n"
            f"Your verification code is: {code}\n"
            "This code expires in 15 minutes."
        ),
    )
    mail.send(msg)


def send_reset_password_email(recipient_email, code):
    msg = Message(
        "Your password reset code - Gas Absorption Analysis",
        recipients=[recipient_email],
        body=(
            "Hello,\n"
            f"Your password reset code is: {code}\n"
            "This code expires in 15 minutes."
        ),
    )
    mail.send(msg)


@app.route("/")
def home():
    return render_template("home.html")


@app.route("/theory")
def theory():
    return render_template("theory.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        username = request.form.get("username", "").strip().lower()
        email = normalize_email(request.form.get("email", ""))
        confirm_email = normalize_email(request.form.get("confirm_email", ""))
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", request.form.get("confirm", ""))

        logger.info("Signup attempt for username=%s email=%s", username or "<empty>", email or "<empty>")

        if not first_name or not last_name or not username or not email or not confirm_email or not password or not confirm_password:
            flash("All fields are required.", "danger")
            return render_template("signup.html")

        if email != confirm_email:
            flash("Email and confirm email must match.", "danger")
            return render_template("signup.html")

        if password != confirm_password:
            flash("Password and confirm password must match.", "danger")
            return render_template("signup.html")

        if not password_valid(password):
            flash("Password must contain at least 8 characters.", "danger")
            return render_template("signup.html")

        users = load_users()
        existing_username, _ = find_user_by_username(username, users)
        if existing_username:
            flash("This username already exists.", "danger")
            return render_template("signup.html")

        _, existing_email_user = find_user_by_email(email, users)
        if existing_email_user:
            flash("This email is already registered.", "danger")
            return render_template("signup.html")

        verification_code = generate_code()
        users[username] = {
            "first_name": first_name,
            "last_name": last_name,
            "username": username,
            "email": email,
            "password": hash_password(password),
            "verified": False,
            "verification_code": verification_code,
            "verification_expiry": build_expiry(),
            "reset_code": None,
            "reset_expiry": None
        }
        save_users(users)

        try:
            send_verification_email(email, verification_code)
            logger.info("Verification code sent for username=%s email=%s", username, email)
        except Exception:
            logger.exception("Failed to send verification code for username=%s email=%s", username, email)
            flash("Account created, but the verification email could not be sent right now.", "warning")
            return redirect(url_for("verify", email=email))

        flash("Account created. Please check your email for your verification code.", "success")
        return redirect(url_for("verify", email=email))

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        identifier = (
            request.form.get("username")
            or request.form.get("email")
            or request.form.get("identifier", "")
        ).strip().lower()
        password = request.form.get("password", "")

        users = load_users()
        username, user = find_user_by_identifier(identifier, users)
        if not user or not verify_password(user.get("password", ""), password):
            flash("Incorrect credentials.", "danger")
            return render_template("login.html")

        if not is_user_verified(user):
            flash("Please verify your account using the code sent to your email.", "warning")
            return redirect(url_for("verify", email=user.get("email", "")))

        session.clear()
        session["user"] = username
        session["name"] = get_display_name(user, username)
        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.route("/verify", methods=["GET", "POST"])
def verify():
    email = normalize_email(request.args.get("email", ""))

    if request.method == "POST":
        email = normalize_email(request.form.get("email", ""))
        verification_code = request.form.get("verification_code", "").strip()

        if not email or not verification_code:
            flash("Email and verification code are required.", "danger")
            return render_template("verify.html", email=email)

        users = load_users()
        username, user = find_user_by_email(email, users)

        if not user:
            logger.warning("Verification failed for email=%s because no account was found", email)
            flash("No account was found for that email.", "danger")
            return render_template("verify.html", email=email)

        if is_user_verified(user):
            flash("Your account is already verified. Please log in.", "info")
            return redirect(url_for("login"))

        if user.get("verification_code") != verification_code:
            logger.warning("Verification failed for username=%s email=%s because the code did not match", username, email)
            flash("Invalid verification code.", "danger")
            return render_template("verify.html", email=email)

        if is_code_expired(user.get("verification_expiry")):
            logger.warning("Verification failed for username=%s email=%s because the code expired", username, email)
            flash("This verification code has expired. Please request a new code.", "warning")
            return render_template("verify.html", email=email)

        user["verified"] = True
        user["verification_code"] = None
        user["verification_expiry"] = None
        save_users(users)

        logger.info("Verification succeeded for username=%s email=%s", username, email)
        flash("Your account has been verified. You can now log in.", "success")
        return redirect(url_for("login"))

    return render_template("verify.html", email=email)


@app.route("/resend-verification", methods=["GET", "POST"])
def resend_verification():
    email = normalize_email(request.args.get("email", ""))

    if request.method == "POST":
        email = normalize_email(request.form.get("email", ""))
        logger.info("Resend verification attempt for email=%s", email or "<empty>")

        if not email:
            flash("Email is required.", "danger")
            return render_template("resend_verification.html", email=email)

        users = load_users()
        username, user = find_user_by_email(email, users)

        if not user:
            flash("If an unverified account with that email exists, a new verification code has been sent.", "info")
            return render_template("resend_verification.html", email=email)

        if is_user_verified(user):
            flash("This account is already verified. Please log in.", "info")
            return render_template("resend_verification.html", email=email)

        verification_code = generate_code()
        user["verification_code"] = verification_code
        user["verification_expiry"] = build_expiry()
        save_users(users)

        try:
            send_verification_email(email, verification_code)
            logger.info("Verification code resent for username=%s email=%s", username, email)
            flash("A new verification code has been sent to your email.", "success")
        except Exception:
            logger.exception("Failed to resend verification code for username=%s email=%s", username, email)
            flash("A new verification code was generated, but the email could not be sent right now.", "warning")

        return render_template("resend_verification.html", email=email)

    return render_template("resend_verification.html", email=email)


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    email = normalize_email(request.args.get("email", ""))

    if request.method == "POST":
        email = normalize_email(request.form.get("email", ""))

        if not email:
            flash("Email is required.", "danger")
            return render_template("forgot_password.html", email=email)

        users = load_users()
        username, user = find_user_by_email(email, users)

        if user:
            reset_code = generate_code()
            user["reset_code"] = reset_code
            user["reset_expiry"] = build_expiry()
            save_users(users)

            try:
                send_reset_password_email(email, reset_code)
                logger.info("Password reset code sent for username=%s email=%s", username, email)
            except Exception:
                logger.exception("Failed to send password reset code for username=%s email=%s", username, email)

        flash("If this email exists, a reset code has been sent.", "info")
        return render_template("forgot_password.html", email=email)

    return render_template("forgot_password.html", email=email)


@app.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    email = normalize_email(request.args.get("email", ""))

    if request.method == "POST":
        email = normalize_email(request.form.get("email", ""))
        reset_code = request.form.get("reset_code", "").strip()
        new_password = request.form.get("new_password", "")
        confirm_new_password = request.form.get("confirm_new_password", "")

        if not email or not reset_code or not new_password or not confirm_new_password:
            flash("All fields are required.", "danger")
            return render_template("reset_password.html", email=email)

        if new_password != confirm_new_password:
            logger.warning("Password reset failed for email=%s because passwords did not match", email)
            flash("New password and confirm new password must match.", "danger")
            return render_template("reset_password.html", email=email)

        if not password_valid(new_password):
            logger.warning("Password reset failed for email=%s because the new password was too short", email)
            flash("New password must contain at least 8 characters.", "danger")
            return render_template("reset_password.html", email=email)

        users = load_users()
        username, user = find_user_by_email(email, users)

        if not user or user.get("reset_code") != reset_code:
            logger.warning("Password reset failed for email=%s because the code was invalid", email)
            flash("Invalid email or reset code.", "danger")
            return render_template("reset_password.html", email=email)

        if is_code_expired(user.get("reset_expiry")):
            logger.warning("Password reset failed for username=%s email=%s because the code expired", username, email)
            flash("This reset code has expired. Please request a new one.", "warning")
            return render_template("reset_password.html", email=email)

        user["password"] = hash_password(new_password)
        user["reset_code"] = None
        user["reset_expiry"] = None
        save_users(users)

        logger.info("Password reset succeeded for username=%s email=%s", username, email)
        flash("Your password has been reset. Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("reset_password.html", email=email)


@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user" not in session:
        return redirect(url_for("login"))

    username = session["user"]
    user_dir = os.path.join(UPLOAD_DIR, username)
    os.makedirs(user_dir, exist_ok=True)

    if request.method == "POST":
        uploaded = request.files.get("graph_image")
        if uploaded and uploaded.filename:
            ext = os.path.splitext(uploaded.filename)[1].lower()
            if ext not in [".png", ".jpg", ".jpeg", ".gif"]:
                flash("Format d'image non supporté. PNG/JPG/GIF seulement.", "danger")
            else:
                file_path = os.path.join(user_dir, uploaded.filename)
                uploaded.save(file_path)
                flash("Image sauvegardée.", "success")
        else:
            flash("Aucune image sélectionnée.", "warning")

    user_images = []
    for f in os.listdir(user_dir):
        if f.lower().endswith((".png", ".jpg", ".jpeg", ".gif")):
            user_images.append(url_for("static", filename=f"user_uploads/{username}/{f}"))

    return render_template("dashboard.html", username=username, name=session.get("name"), images=user_images)


@app.route("/calculate", methods=["GET", "POST"])
def calculate():
    if "user" not in session:
        return redirect(url_for("login"))

    if request.method == "POST":

        try:
            process_type = request.form.get("process_type", "absorption")
            
            x0 = float(request.form.get("x0", 0.0))
            G = float(request.form.get("G", 150))
            L = float(request.form.get("L", 200))
            m = float(request.form.get("m", 0.5))
            show_steps = request.form.get("show_steps") == "on"

            if process_type == "desorption":
                n_stages = int(request.form.get("n_stages", 3))
                mode = request.form.get("mode", "cross")
                
                # Start measurement
                tracemalloc.start()
                start_time = time.time()
                
                stage_details, x_values, y_plot, S, Gi, stages = solve_desorption(x0, G, L, m, n_stages, mode=mode)
                
                # Stop measurement
                end_time = time.time()
                current, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                
                computation_time = round(end_time - start_time, 4)
                memory_used_kb = peak / 1024
                if memory_used_kb > 1024:
                    memory_used = round(memory_used_kb / 1024, 2)
                    memory_unit = "MB"
                else:
                    memory_used = round(memory_used_kb, 2)
                    memory_unit = "KB"
                
                table = [(step["stage"], step["x_in"], step["y_out"]) for step in stage_details]
                final_x = x_values[-1] if len(x_values) > 0 else x0
                
                # -------- Desorption Graph --------
                stages_arr = list(range(stages + 1))

                fig_des_x = go.Figure()
                fig_des_x.add_trace(go.Scatter(
                    x=stages_arr,
                    y=x_values,
                    mode="lines+markers",
                    name="Liquid Comp. (x)",
                    line=dict(color="#00CFFF", width=3)
                ))
                fig_des_x.update_layout(
                    title="Desorption Liquid Composition",
                    xaxis_title="Stage Number",
                    yaxis_title="Liquid Mole Fraction",
                    template="plotly_dark",
                    paper_bgcolor="#001128",
                    plot_bgcolor="#001128",
                    font=dict(color="#E9F4FF")
                )

                fig_des_y = go.Figure()
                fig_des_y.add_trace(go.Scatter(
                    x=stages_arr,
                    y=y_plot,
                    mode="lines+markers",
                    name="Gas Comp. (y)",
                    line=dict(color="#FF4500", width=3)
                ))
                fig_des_y.update_layout(
                    title="Desorption Gas Composition",
                    xaxis_title="Stage Number",
                    yaxis_title="Gas Mole Fraction",
                    template="plotly_dark",
                    paper_bgcolor="#001128",
                    plot_bgcolor="#001128",
                    font=dict(color="#E9F4FF")
                )

                graphJSON_x = json.dumps(fig_des_x, cls=plotly.utils.PlotlyJSONEncoder)
                graphJSON_y = json.dumps(fig_des_y, cls=plotly.utils.PlotlyJSONEncoder)

                return render_template(
                    "results.html",
                    process_type="desorption",
                    stages=stages,
                    x0=x0,
                    G=G,
                    L=L,
                    m=m,
                    S=S,
                    Gi=Gi,
                    final_x=final_x,
                    table=table,
                    stage_details=stage_details,
                    show_steps=show_steps,
                    ratio=L/G,
                    mode=mode,
                    y0=0, ytarget=0, absorption_rate=0,
                    graphJSON_x=graphJSON_x,
                    graphJSON_y=graphJSON_y,
                    stage_sens_JSON="{}",
                    computation_time=computation_time,
                    memory_used=memory_used,
                    memory_unit=memory_unit
                )

            y0 = float(request.form.get("y0", 0.06))
            ytarget = float(request.form.get("ytarget", 0.004))
            mode = request.form.get("mode", "cross")

            # -------- solve absorption --------
            # Start measurement
            tracemalloc.start()
            start_time = time.time()
            
            eq_x, eq_y, op_x, op_y, stair_x, stair_y, stages, stage_details, ratio = solve_absorption(
                y0=y0,
                x0=x0,
                G=G,
                L=L,
                m=m,
                ytarget=ytarget,
                mode=mode
            )
            
            # Stop measurement
            end_time = time.time()
            current, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            
            computation_time = round(end_time - start_time, 4)
            memory_used_kb = peak / 1024
            if memory_used_kb > 1024:
                memory_used = round(memory_used_kb / 1024, 2)
                memory_unit = "MB"
            else:
                memory_used = round(memory_used_kb, 2)
                memory_unit = "KB"
        except ValueError as e:
            return render_template("calculate.html", error_message=str(e))



        # -------- absorption rate --------
        Y0 = y0 / (1 - y0)
        Ytarget = ytarget / (1 - ytarget)

        absorption_rate = ((Y0 - Ytarget) / Y0) * 100

        # -------- McCabe Thiele Graph --------
        # dynamic range based on actual computed staircase values
        stage_x_points = [step["X"] for step in stage_details] if stage_details else []
        stage_y_points = [step["Y"] for step in stage_details] if stage_details else []

        x_data_max = max(stage_x_points + [x0, 0.01])
        y_data_max = max(stage_y_points + [Y0, 0.01])

        x_plot_max = max(x_data_max * 1.2, 0.01)
        y_plot_max = max(y_data_max * 1.2, 0.01)

        eq_x = np.linspace(0, x_plot_max, 200)
        eq_y = m * eq_x

        if mode == "counter":
            op_y = ratio * eq_x + Ytarget
        elif mode == "co":
            op_y = ratio * eq_x + Y0
        elif mode == "cross":
            op_y = Y0 - ratio * eq_x
        else:
            op_y = ratio * eq_x + Ytarget

        op_x = eq_x

        fig = go.Figure()

        # Équilibre
        fig.add_trace(go.Scatter(
            x=eq_x,
            y=eq_y,
            mode="lines",
            name="Équilibre Y = mX",
            line=dict(color="#00CFFF", dash="dash", width=3)
        ))

        # Droite opératoire (pour tous modes; cross-profile via op_x, op_y)
        fig.add_trace(go.Scatter(
            x=op_x,
            y=op_y,
            mode="lines",
            name="Droite opératoire",
            line=dict(color="#00FF00", dash="dot", width=2)
        ))

        # Escaliers McCabe-Thiele (même logique que plot_mccabe)
        staircase_x = []
        staircase_y = []
        current_Y = Y0

        for step in stage_details:
            stage_X = step["X"]
            stage_Y = step["Y"]
            eq_X = current_Y / m

            # horizontal depuis l'équilibre vers le point d'étape
            staircase_x += [eq_X, stage_X, None]
            staircase_y += [current_Y, current_Y, None]

            # vertical vers le point suivant
            staircase_x += [stage_X, stage_X, None]
            staircase_y += [current_Y, stage_Y, None]

            current_Y = stage_Y

        fig.add_trace(go.Scatter(
            x=staircase_x,
            y=staircase_y,
            mode="lines",
            name="Étages (escalier)",
            line=dict(color="#FF4500", width=3)
        ))

        # Try to zoom on relevant stage range, especially for cross-flow where equilibrium X is far higher.
        stage_x_points = [step["X"] for step in stage_details] if stage_details else []
        stage_y_points = [step["Y"] for step in stage_details] if stage_details else []
        max_stage_x = max(stage_x_points + [x0], default=0)
        max_stage_y = max(stage_y_points + [Y0], default=0)

        fig.update_layout(
            title="McCabe-Thiele Diagram",
            xaxis_title="X (liquid molar ratio)",
            yaxis_title="Y (gas molar ratio)",
            template="plotly_dark",
            paper_bgcolor="#001128",
            plot_bgcolor="#001128",
            font=dict(color="#E9F4FF"),
            xaxis=dict(
                gridcolor="#1F4B7A",
                zerolinecolor="#1F4B7A",
                linecolor="#4EA4FF",
                tickcolor="#4EA4FF"
            ),
            yaxis=dict(
                gridcolor="#1F4B7A",
                zerolinecolor="#1F4B7A",
                linecolor="#4EA4FF",
                tickcolor="#4EA4FF"
            ),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            hovermode="closest"
        )

        # x/y axes are based on actual staircase range, with a small minimum for visibility.
        fig.update_xaxes(range=[0, x_plot_max])
        fig.update_yaxes(range=[0, y_plot_max])

        graphJSON = json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder)

        # -------- sensitivity analysis --------
        ratio_range, stage_curve = sensitivity_analysis(
            y0=y0,
            ytarget=ytarget,
            m=m,
            mode=mode
        )

        sens_fig = go.Figure()

        sens_fig.add_trace(go.Scatter(
            x=ratio_range,
            y=stage_curve,
            mode="lines+markers",
            name="Stages vs L/G"
        ))

        sens_fig.update_layout(
            title="Sensitivity Analysis (L/G vs Stages)",
            xaxis_title="L/G",
            yaxis_title="Number of Stages",
            template="plotly_dark"
        )

        stage_sens_JSON = json.dumps(
            sens_fig,
            cls=plotly.utils.PlotlyJSONEncoder
        )

        # -------- matplotlib pour tracer très proche du code fourni --------
        from calculations.absorption_solver import plot_mccabe
        try:
            plot_mccabe(G=G, L=L, m=m, y0=y0, N=stages, stage_details=stage_details, output_path="static/mccabe.png")
        except Exception as e:
            # ne bloque pas le calcul principal
            print('Erreur plot_mccabe:', e)

        # -------- table --------
        table = [(step["stage"], step["X"], step["Y"]) for step in stage_details]

        return render_template(
            "results.html",
            process_type="absorption",
            graphJSON=graphJSON,
            stage_sens_JSON=stage_sens_JSON,
            table=table,
            stages=stages,
            y0=y0,
            x0=x0,
            ytarget=ytarget,
            G=G,
            L=L,
            m=m,
            ratio=ratio,
            mode=mode,
            show_steps=show_steps,
            stage_details=stage_details,
            absorption_rate=absorption_rate,
            computation_time=computation_time,
            memory_used=memory_used,
            memory_unit=memory_unit
        )

    return render_template("calculate.html")


@app.route("/download_report")
def download_report():

    y0 = float(request.args.get("y0", 0))
    x0 = float(request.args.get("x0", 0))
    ytarget = float(request.args.get("ytarget", 0))
    G = float(request.args.get("G", 0))
    L = float(request.args.get("L", 0))
    m = float(request.args.get("m", 0))
    mode = request.args.get("mode")
    stages = int(request.args.get("stages", 0))
    ratio = float(request.args.get("ratio", 0))

    report_path = create_report(
        stages,
        y0,
        ytarget,
        x0=x0,
        G=G,
        L=L,
        m=m,
        mode=mode,
        ratio=ratio
    )

    return send_file(
        report_path,
        as_attachment=True,
        download_name="absorption_report.pdf"
    )


if __name__ == "__main__":
    app.run(debug=True)
