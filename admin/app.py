import csv
import io
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import (
    LoginManager,
    current_user,
    login_required,
    login_user,
    logout_user,
)

from config import Config
from database import init_database

from services.auth_service import (
    authenticate_user,
    create_password_reset_token,
    get_user_by_id,
    register_user,
    reset_password,
)

from services.client_service import (
    count_clients,
    create_client,
    delete_client,
    get_client,
    get_client_history,
    get_clients,
    update_client,
)

from services.stock_service import (
    add_stock_movement,
    count_low_stock_products,
    count_products,
    create_product,
    delete_product,
    get_categories,
    get_movements,
    get_product,
    get_products,
    get_stock_value,
    update_product,
)


# ============================================================
# APPLICATION
# ============================================================

app = Flask(__name__)
app.config.from_object(Config)

# Création / vérification des tables de la base admin uniquement
init_database()


# ============================================================
# FLASK LOGIN
# ============================================================

login_manager = LoginManager()
login_manager.init_app(app)

login_manager.login_view = "login"
login_manager.login_message = "Connectez-vous pour accéder à cette page."
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id):
    return get_user_by_id(user_id)


# ============================================================
# ADMIN REQUIRED
# ============================================================

def admin_required(function):
    @wraps(function)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)

        return function(*args, **kwargs)

    return wrapped


# ============================================================
# ACCUEIL
# ============================================================

@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


# ============================================================
# AUTHENTIFICATION
# ============================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        ok, result = register_user(
            request.form.get("first_name", ""),
            request.form.get("last_name", ""),
            request.form.get("email", ""),
            request.form.get("password", ""),
        )

        if ok:
            login_user(result)

            flash(
                "Votre compte a été créé.",
                "success",
            )

            return redirect(url_for("dashboard"))

        flash(result, "error")

    return render_template(
        "auth/register.html",
        title="Créer un compte",
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        user = authenticate_user(
            request.form.get("email", ""),
            request.form.get("password", ""),
        )

        if user:
            login_user(user)

            return redirect(url_for("dashboard"))

        flash(
            "Email ou mot de passe incorrect.",
            "error",
        )

    return render_template(
        "auth/login.html",
        title="Connexion",
    )


@app.route("/logout")
@login_required
def logout():
    logout_user()

    return redirect(url_for("login"))


@app.route(
    "/forgot-password",
    methods=["GET", "POST"],
)
def forgot_password():
    reset_link = None

    if request.method == "POST":
        email = request.form.get("email", "")

        token = create_password_reset_token(email)

        if token:
            reset_link = url_for(
                "reset_password_route",
                token=token,
                _external=True,
            )

        flash(
            "Si cette adresse existe, un lien de réinitialisation a été généré.",
            "success",
        )

    return render_template(
        "auth/forgot_password.html",
        title="Mot de passe oublié",
        reset_link=reset_link,
    )


@app.route(
    "/reset-password/<token>",
    methods=["GET", "POST"],
)
def reset_password_route(token):
    if request.method == "POST":
        ok, message = reset_password(
            token,
            request.form.get("password", ""),
        )

        flash(
            message,
            "success" if ok else "error",
        )

        if ok:
            return redirect(url_for("login"))

    return render_template(
        "auth/reset_password.html",
        title="Nouveau mot de passe",
    )


# ============================================================
# DASHBOARD
# ============================================================

@app.route("/dashboard")
@login_required
def dashboard():
    stats = {
        "product_count": count_products(),
        "low_stock": count_low_stock_products(),
        "stock_value": get_stock_value(),
    }

    return render_template(
        "dashboard.html",
        title="Tableau de bord",
        client_count=count_clients(),
        stats=stats,
        recent=get_movements(6),
    )


# ============================================================
# CLIENTS
# ============================================================

@app.route("/clients")
@admin_required
def clients():
    search = request.args.get(
        "search",
        "",
    )

    sort = request.args.get(
        "sort",
        "newest",
    )

    client_list = get_clients(
        search=search,
        sort=sort,
    )

    return render_template(
        "clients.html",
        title="Clients",
        clients=client_list,
        search=search,
        sort=sort,
    )


@app.route(
    "/clients/new",
    methods=["GET", "POST"],
)
@admin_required
def new_client():
    if request.method == "POST":
        ok, result = create_client(
            request.form.get("first_name", ""),
            request.form.get("last_name", ""),
            request.form.get("email", ""),
            request.form.get("phone", ""),
            request.form.get("address", ""),
            request.form.get("notes", ""),
        )

        if ok:
            flash(
                "Client ajouté.",
                "success",
            )

            return redirect(
                url_for("clients")
            )

        flash(result, "error")

    return render_template(
        "client_form.html",
        title="Nouveau client",
        client=None,
        history=[],
    )


@app.route(
    "/clients/<int:cid>/edit",
    methods=["GET", "POST"],
)
@admin_required
def edit_client(cid):
    client = get_client(cid)

    if not client:
        abort(404)

    if request.method == "POST":
        ok, result = update_client(
            cid,
            request.form.get("first_name", ""),
            request.form.get("last_name", ""),
            request.form.get("email", ""),
            request.form.get("phone", ""),
            request.form.get("address", ""),
            request.form.get("notes", ""),
        )

        if ok:
            flash(
                "Client modifié.",
                "success",
            )

            return redirect(
                url_for(
                    "edit_client",
                    cid=cid,
                )
            )

        flash(result, "error")

    return render_template(
        "client_form.html",
        title="Modifier le client",
        client=get_client(cid),
        history=get_client_history(cid),
    )


@app.route(
    "/clients/<int:cid>/delete",
    methods=["POST"],
)
@admin_required
def remove_client(cid):
    ok, message = delete_client(cid)

    flash(
        message,
        "success" if ok else "error",
    )

    return redirect(
        url_for("clients")
    )


# ============================================================
# EXPORT CSV CLIENTS
# ============================================================

@app.route("/clients/export.csv")
@admin_required
def export_clients():
    output = io.StringIO()

    writer = csv.writer(output)

    writer.writerow(
        [
            "Prénom",
            "Nom",
            "Email",
            "Téléphone",
            "Adresse",
            "Notes",
            "Créé le",
        ]
    )

    for client in get_clients(
        sort="name_asc"
    ):
        writer.writerow(
            [
                client["first_name"],
                client["last_name"],
                client["email"],
                client["phone"],
                client["address"],
                client["notes"],
                client["created_at"],
            ]
        )

    response = make_response(
        output.getvalue()
    )

    response.headers[
        "Content-Type"
    ] = "text/csv; charset=utf-8"

    response.headers[
        "Content-Disposition"
    ] = "attachment; filename=clients.csv"

    return response


# ============================================================
# STOCK
# ============================================================

@app.route("/stock")
@admin_required
def stock():
    search = request.args.get(
        "search",
        "",
    )

    category = request.args.get(
        "category",
        "",
    )

    return render_template(
        "stock.html",
        title="Stock",
        products=get_products(
            search=search,
            category=category,
        ),
        categories=get_categories(),
        search=search,
        category=category,
    )


# ============================================================
# AJOUT PRODUIT
# ============================================================

@app.route(
    "/stock/new",
    methods=["GET", "POST"],
)
@admin_required
def new_product():
    if request.method == "POST":
        ok, result = create_product(
            request.form.get("name", ""),
            request.form.get("reference", ""),
            request.form.get("quantity", "0"),
            request.form.get("price", "0"),
            request.form.get("category", ""),
            request.form.get(
                "alert_threshold",
                "0",
            ),
        )

        if ok:
            flash(
                "Produit ajouté.",
                "success",
            )

            return redirect(
                url_for("stock")
            )

        flash(result, "error")

    return render_template(
        "product_form.html",
        title="Nouveau produit",
        product=None,
    )


# ============================================================
# MODIFICATION PRODUIT
# ============================================================

@app.route(
    "/stock/<int:pid>/edit",
    methods=["GET", "POST"],
)
@admin_required
def edit_product(pid):
    product = get_product(pid)

    if not product:
        abort(404)

    if request.method == "POST":
        ok, result = update_product(
            pid,
            request.form.get("name", ""),
            request.form.get("reference", ""),
            request.form.get("price", "0"),
            request.form.get("category", ""),
            request.form.get(
                "alert_threshold",
                "0",
            ),
        )

        if ok:
            flash(
                "Produit modifié.",
                "success",
            )

            return redirect(
                url_for(
                    "edit_product",
                    pid=pid,
                )
            )

        flash(result, "error")

    return render_template(
        "product_form.html",
        title="Modifier le produit",
        product=get_product(pid),
    )


# ============================================================
# MOUVEMENT DE STOCK
# ============================================================

@app.route(
    "/stock/<int:pid>/move",
    methods=["POST"],
)
@admin_required
def stock_move(pid):
    ok, message = add_stock_movement(
        pid,
        request.form.get(
            "movement_type",
            "",
        ),
        request.form.get(
            "quantity",
            "",
        ),
        request.form.get(
            "note",
            "",
        ),
    )

    flash(
        message,
        "success" if ok else "error",
    )

    return redirect(
        url_for(
            "edit_product",
            pid=pid,
        )
    )


# ============================================================
# SUPPRESSION PRODUIT
# ============================================================

@app.route(
    "/stock/<int:pid>/delete",
    methods=["POST"],
)
@admin_required
def remove_product(pid):
    delete_product(pid)

    flash(
        "Produit supprimé.",
        "success",
    )

    return redirect(
        url_for("stock")
    )


# ============================================================
# HISTORIQUE DES MOUVEMENTS
# ============================================================

@app.route("/movements")
@admin_required
def movement_history():
    return render_template(
        "movements.html",
        title="Mouvements",
        movements=get_movements(),
    )


# ============================================================
# ERREUR 403
# ============================================================

@app.errorhandler(403)
def forbidden(error):
    return (
        render_template(
            "403.html",
            title="Accès refusé",
        ),
        403,
    )


# ============================================================
# LANCEMENT LOCAL
# ============================================================

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5001,
        debug=True,
    )