import csv, io
from functools import wraps
from flask import Flask, abort, flash, make_response, redirect, render_template, request, url_for
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from config import Config
from database import init_database
from services.auth_service import authenticate_user, create_password_reset_token, get_user_by_id, register_user, reset_password
from services.client_service import count_clients, delete_client, get_client, history, list_clients, save_client
from services.stock_service import categories, delete_product, get_product, list_products, move_stock, movements, save_product, stock_stats

app=Flask(__name__); app.config.from_object(Config); init_database()
login_manager=LoginManager(); login_manager.init_app(app); login_manager.login_view='login'; login_manager.login_message='Connectez-vous pour accéder à cette page.'; login_manager.login_message_category='warning'
@login_manager.user_loader
def load_user(uid): return get_user_by_id(uid)
def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*a,**k):
        if not current_user.is_admin: abort(403)
        return fn(*a,**k)
    return wrapped
@app.route('/')
def index(): return redirect(url_for('dashboard' if current_user.is_authenticated else 'login'))
@app.route('/register',methods=['GET','POST'])
def register():
    if current_user.is_authenticated:return redirect(url_for('dashboard'))
    if request.method=='POST':
        ok,res=register_user(request.form.get('first_name',''),request.form.get('last_name',''),request.form.get('email',''),request.form.get('password',''))
        if ok: login_user(res); flash('Votre compte a été créé.','success'); return redirect(url_for('dashboard'))
        flash(res,'error')
    return render_template('auth/register.html',title='Créer un compte')
@app.route('/login',methods=['GET','POST'])
def login():
    if current_user.is_authenticated:return redirect(url_for('dashboard'))
    if request.method=='POST':
        u=authenticate_user(request.form.get('email',''),request.form.get('password',''))
        if u:login_user(u);return redirect(url_for('dashboard'))
        flash('Email ou mot de passe incorrect.','error')
    return render_template('auth/login.html',title='Connexion')
@app.route('/logout')
@login_required
def logout(): logout_user(); return redirect(url_for('login'))
@app.route('/forgot-password',methods=['GET','POST'])
def forgot_password():
    link=None
    if request.method=='POST':
        token=create_password_reset_token(request.form.get('email','')); link=url_for('reset_password_route',token=token,_external=True) if token else None; flash("Si cette adresse existe, un lien a été généré.",'success')
    return render_template('auth/forgot_password.html',title='Mot de passe oublié',reset_link=link)
@app.route('/reset-password/<token>',methods=['GET','POST'])
def reset_password_route(token):
    if request.method=='POST':
        ok,msg=reset_password(token,request.form.get('password','')); flash(msg,'success' if ok else 'error')
        if ok:return redirect(url_for('login'))
    return render_template('auth/reset_password.html',title='Nouveau mot de passe')
@app.route('/dashboard')
@login_required
def dashboard(): return render_template('dashboard.html',title='Tableau de bord',client_count=count_clients(),stats=stock_stats(),recent=movements(6))
@app.route('/clients')
@admin_required
def clients(): return render_template('clients.html',title='Clients',clients=list_clients(request.args.get('search',''),request.args.get('sort','newest')),search=request.args.get('search',''),sort=request.args.get('sort','newest'))
@app.route('/clients/new',methods=['GET','POST'])
@admin_required
def new_client():
    if request.method=='POST':
        ok,res=save_client(None,*[request.form.get(x,'') for x in ('first_name','last_name','email','phone','address','notes')])
        if ok:flash('Client ajouté.','success');return redirect(url_for('clients'))
        flash(res,'error')
    return render_template('client_form.html',title='Nouveau client',client=None,history=[])
@app.route('/clients/<int:cid>/edit',methods=['GET','POST'])
@admin_required
def edit_client(cid):
    client=get_client(cid)
    if not client:abort(404)
    if request.method=='POST':
        ok,res=save_client(cid,*[request.form.get(x,'') for x in ('first_name','last_name','email','phone','address','notes')])
        if ok:flash('Client modifié.','success');return redirect(url_for('edit_client',cid=cid))
        flash(res,'error')
    return render_template('client_form.html',title='Modifier le client',client=get_client(cid),history=history(cid))
@app.route('/clients/<int:cid>/delete',methods=['POST'])
@admin_required
def remove_client(cid): delete_client(cid);flash('Client supprimé définitivement.','success');return redirect(url_for('clients'))
@app.route('/clients/export.csv')
@admin_required
def export_clients():
    out=io.StringIO();w=csv.writer(out);w.writerow(['Prénom','Nom','Email','Téléphone','Adresse','Notes','Créé le'])
    for c in list_clients():w.writerow([c['first_name'],c['last_name'],c['email'],c['phone'],c['address'],c['notes'],c['created_at']])
    resp=make_response(out.getvalue());resp.headers['Content-Type']='text/csv; charset=utf-8';resp.headers['Content-Disposition']='attachment; filename=clients.csv';return resp
@app.route('/stock')
@admin_required
def stock(): return render_template('stock.html',title='Stock',products=list_products(request.args.get('search',''),request.args.get('category','')),categories=categories(),search=request.args.get('search',''),category=request.args.get('category',''))
@app.route('/stock/new',methods=['GET','POST'])
@admin_required
def new_product():
    if request.method=='POST':
        ok,res=save_product(None,*[request.form.get(x,'') for x in ('name','reference','quantity','price','category','alert_threshold')])
        if ok:flash('Produit ajouté.','success');return redirect(url_for('stock'))
        flash(res,'error')
    return render_template('product_form.html',title='Nouveau produit',product=None)
@app.route('/stock/<int:pid>/edit',methods=['GET','POST'])
@admin_required
def edit_product(pid):
    p=get_product(pid)
    if not p:abort(404)
    if request.method=='POST':
        ok,res=save_product(pid,*[request.form.get(x,'') for x in ('name','reference','quantity','price','category','alert_threshold')])
        if ok:flash('Produit modifié.','success');return redirect(url_for('edit_product',pid=pid))
        flash(res,'error')
    return render_template('product_form.html',title='Modifier le produit',product=get_product(pid))
@app.route('/stock/<int:pid>/move',methods=['POST'])
@admin_required
def stock_move(pid):
    ok,msg=move_stock(pid,request.form.get('movement_type',''),request.form.get('quantity',''),request.form.get('note',''));flash(msg,'success' if ok else 'error');return redirect(url_for('edit_product',pid=pid))
@app.route('/stock/<int:pid>/delete',methods=['POST'])
@admin_required
def remove_product(pid):delete_product(pid);flash('Produit supprimé.','success');return redirect(url_for('stock'))
@app.route('/movements')
@admin_required
def movement_history():return render_template('movements.html',title='Mouvements',movements=movements())
@app.errorhandler(403)
def forbidden(e):return render_template('403.html',title='Accès refusé'),403
if __name__=='__main__': app.run(host='127.0.0.1',port=5001,debug=True)
