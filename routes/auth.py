from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from extensions import db
from forms import ConnexionForm, InscriptionForm, ProfilForm
from models import User
from services.arbre import creer_arbre_par_defaut

def redirection_suivante():
    """URL `next` si elle est locale (refuse //hote et \\hote), sinon l'accueil."""
    next_page = request.args.get('next', '')
    if next_page.startswith('/') and not next_page.startswith(('//', '/\\')):
        return redirect(next_page)
    return redirect(url_for('home'))


def register_routes(app):
    @app.route('/inscription', methods=['GET', 'POST'])
    def inscription():
        if current_user.is_authenticated:
            return redirect(url_for('home'))

        form = InscriptionForm()
        if form.validate_on_submit():
            email = form.email.data.strip().lower()
            user_exist = User.query.filter_by(email=email).first()
            if user_exist:
                flash("Un compte existe déjà avec cette adresse e-mail.", "danger")
                return render_template('inscription.html', form=form)

            user = User(
                email=email,
                nom_affichage=form.nom_affichage.data.strip()
            )
            user.set_password(form.mot_de_passe.data)
            db.session.add(user)
            db.session.flush()
            creer_arbre_par_defaut(user)
            db.session.commit()

            login_user(user)
            flash(f"✨ Bienvenue {user.nom_affichage} ! Votre espace généalogique est prêt.", "success")
            if request.args.get('next'):
                return redirection_suivante()
            return redirect(url_for('arbre_vue'))

        return render_template('inscription.html', form=form)

    @app.route('/connexion', methods=['GET', 'POST'])
    def connexion():
        if current_user.is_authenticated:
            return redirect(url_for('home'))

        form = ConnexionForm()
        if form.validate_on_submit():
            email = form.email.data.strip().lower()
            user = User.query.filter_by(email=email).first()

            if user and user.check_password(form.mot_de_passe.data):
                login_user(user, remember=form.se_souvenir.data)
                flash(f"Ravi de vous revoir, {user.nom_affichage} !", "success")
                return redirection_suivante()
            else:
                flash("Adresse e-mail ou mot de passe incorrect.", "danger")

        return render_template('connexion.html', form=form)

    @app.route('/deconnexion')
    @login_required
    def deconnexion():
        logout_user()
        flash("Vous avez été déconnecté avec succès.", "success")
        return redirect(url_for('connexion'))

    @app.route('/profil', methods=['GET', 'POST'])
    @login_required
    def profil():
        form = ProfilForm(obj=current_user)
        if request.method == 'GET':
            form.confidentialite_arbre.data = current_user.confidentialite_arbre_effective

        if form.validate_on_submit():
            current_user.nom_affichage = form.nom_affichage.data.strip()
            current_user.partage_correspondances = form.partage_correspondances.data

            mode_vis = form.confidentialite_arbre.data
            current_user.confidentialite_arbre = mode_vis
            current_user.mode_confidentialite = mode_vis

            if mode_vis == 'prive':
                current_user.arbre_tout_prive = True
                current_user.masquer_contemporains = False
            elif mode_vis == 'contemporains_masques':
                current_user.arbre_tout_prive = False
                current_user.masquer_contemporains = True
            elif mode_vis == 'public':
                current_user.arbre_tout_prive = False
                current_user.masquer_contemporains = False

            db.session.commit()
            flash("Vos préférences de profil ont été enregistrées avec succès.", "success")
            return redirect(url_for('profil'))

        return render_template('profil.html', form=form)
