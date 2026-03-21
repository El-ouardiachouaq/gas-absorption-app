from flask import Flask, render_template, request, send_file, redirect, url_for, session, flash
from calculations.absorption_solver import solve_absorption, sensitivity_analysis
from calculations.desorption_solver import solve_desorption
from calculations.report import create_report
import plotly.graph_objs as go
import plotly
import json
import os
import re
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'dev-secret-key-1234')
USER_DB = os.path.join(os.path.dirname(__file__), "users.json")
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "static", "user_uploads")


def load_users():
    if not os.path.exists(USER_DB):
        return {}
    with open(USER_DB, "r", encoding="utf-8") as f:
        return json.load(f)


def save_users(users):
    with open(USER_DB, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=2)


def password_valid(pw):
    if len(pw) < 6:
        return False
    if not re.search(r"[A-Za-z]", pw):
        return False
    if not re.search(r"\d", pw):
        return False
    if not re.search(r"[^A-Za-z0-9]", pw):
        return False
    return True


@app.route("/")
def home():
    return render_template("home.html")


@app.route("/theory")
def theory():
    return render_template("theory.html")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        last_name = request.form.get("last_name", "").strip()
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if not first_name or not last_name or not username or not password or not confirm:
            flash("Tous les champs sont requis.", "danger")
            return render_template("signup.html")

        if password != confirm:
            flash("Les mots de passe ne correspondent pas.", "danger")
            return render_template("signup.html")

        if not password_valid(password):
            flash("Le mot de passe doit contenir >=6 caractères, lettres, chiffres et symboles.", "danger")
            return render_template("signup.html")

        users = load_users()
        if username in users:
            flash("Ce nom d'utilisateur existe déjà.", "danger")
            return render_template("signup.html")

        users[username] = {
            "first_name": first_name,
            "last_name": last_name,
            "password": generate_password_hash(password)
        }
        save_users(users)
        flash("Inscription réussie. Connectez-vous.", "success")
        return redirect(url_for("login"))

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")

        users = load_users()
        user = users.get(username)
        if not user or not check_password_hash(user["password"], password):
            flash("Identifiants incorrects.", "danger")
            return render_template("login.html")

        session["user"] = username
        session["name"] = f"{user['first_name']} {user['last_name']}"
        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Déconnecté.", "info")
    return redirect(url_for("login"))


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
                stage_details, x_values, y_plot, S, Gi, stages = solve_desorption(x0, G, L, m, n_stages, mode=mode)
                
                table = [(step["stage"], step["x_in"], step["y_out"]) for step in stage_details]
                final_x = x_values[-1] if len(x_values) > 0 else x0
                
                # -------- Desorption Graph --------
                fig_des = go.Figure()
                stages_arr = list(range(stages + 1))
                
                fig_des.add_trace(go.Scatter(
                    x=stages_arr,
                    y=x_values,
                    mode="lines+markers",
                    name="Liquid Comp. (x)",
                    line=dict(color="#00CFFF", width=3)
                ))

                fig_des.add_trace(go.Scatter(
                    x=stages_arr,
                    y=y_plot,
                    mode="lines+markers",
                    name="Gas Comp. (y)",
                    line=dict(color="#FF4500", width=3)
                ))

                fig_des.update_layout(
                    title="Desorption Composition Profile",
                    xaxis_title="Stage Number",
                    yaxis_title="Mole Fraction",
                    template="plotly_dark",
                    paper_bgcolor="#001128",
                    plot_bgcolor="#001128",
                    font=dict(color="#E9F4FF"),
                    xaxis=dict(
                        gridcolor="#1F4B7A", zerolinecolor="#1F4B7A",
                        linecolor="#4EA4FF", tickcolor="#4EA4FF", 
                        tickmode="linear", dtick=1
                    ),
                    yaxis=dict(
                        gridcolor="#1F4B7A", zerolinecolor="#1F4B7A",
                        linecolor="#4EA4FF", tickcolor="#4EA4FF"
                    ),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
                    hovermode="x unified"
                )

                graphJSON = json.dumps(fig_des, cls=plotly.utils.PlotlyJSONEncoder)
                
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
                    y0=0, ytarget=0, absorption_rate=0, graphJSON=graphJSON, stage_sens_JSON="{}"
                )

            y0 = float(request.form.get("y0", 0.06))
            ytarget = float(request.form.get("ytarget", 0.004))
            mode = request.form.get("mode", "cross")

            # -------- solve absorption --------
            eq_x, eq_y, op_x, op_y, stair_x, stair_y, stages, stage_details, ratio = solve_absorption(
                y0=y0,
                x0=x0,
                G=G,
                L=L,
                m=m,
                ytarget=ytarget,
                mode=mode
            )
        except ValueError as e:
            return render_template("calculate.html", error_message=str(e))



        # -------- absorption rate --------
        Y0 = y0 / (1 - y0)
        Ytarget = ytarget / (1 - ytarget)

        absorption_rate = ((Y0 - Ytarget) / Y0) * 100

        # -------- McCabe Thiele Graph --------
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

        # cross-flow has usually very small X/Y values after first stage; zoom to show the actual step levels.
        if mode == "cross":
            fig.update_xaxes(range=[0, max(0.04, max_stage_x * 1.2)])
            fig.update_yaxes(range=[0, max(0.02, max_stage_y * 1.2)])
        else:
            # keep the full range for counter/co when steps may cover more area
            fig.update_xaxes(range=[0, max(0.1, max_stage_x * 1.2, x0 * 1.2)])
            fig.update_yaxes(range=[0, max(0.1, max_stage_y * 1.2, Y0 * 1.2)])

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
            absorption_rate=absorption_rate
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