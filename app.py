import os
import uuid
import re
import hashlib
import secrets
import unicodedata
import json
from datetime import datetime, timedelta
from functools import wraps
from difflib import SequenceMatcher
from flask import Flask, render_template, redirect, url_for, flash, request, Response, jsonify, abort, send_from_directory
from sqlalchemy import text
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import login_user, logout_user, login_required, current_user
from flask_wtf.csrf import generate_csrf
from forms import PersonneForm, UnionForm, SourceForm, DocumentForm, GedcomImportForm, InscriptionForm, ConnexionForm, ProfilForm
from extensions import db, login_manager, csrf
from models import (
    User, Arbre, ArbreMembre, Invitation, Personne, Union, CorrespondanceStatut, ValeurRejetee, Source, Document,
    FusionHistorique, ROLES_ARBRE, ROLES_INVITATION, DUREE_INVITATION, hash_token_invitation,
)
from migrations import migrer_arbres, appliquer_migrations
from services.permissions import (
    DROITS_PAR_ROLE,
    arbre_pour_utilisateur,
    arbre_id_pour_user_id,
    arbre_courant,
    role_dans_arbre,
    peut,
    extract_year_from_string,
    is_personne_contemporaine,
    should_anonymize_person_for_public,
    admin_required,
)
from services.arbre import (
    creer_arbre_par_defaut,
    get_or_create_union,
    cleanup_duplicate_unions,
    serialize_personne,
    creer_admin_par_defaut,
    creer_demo_par_defaut,
)
from services.gedcom import (
    MONTHS_EN_TO_FR,
    KEYWORDS_EN_TO_FR,
    MONTHS_FR_TO_EN,
    KEYWORDS_FR_TO_EN,
    convert_gedcom_date_to_french,
    GEDCOM_MONTHS_ORDER,
    convert_french_date_to_gedcom,
    format_gedcom_note,
    parse_and_import_gedcom,
    generate_gedcom_content,
)
from routes.auth import register_routes as register_auth_routes
from routes.arbre import register_routes as register_arbre_routes
from routes.correspondances import register_routes as register_correspondances_routes
from routes.arbre import get_person_choices, build_family_tree_data

app = Flask(__name__)
csrf.init_app(app)

# Configuration
app.config['SECRET_KEY'] = os.environ.get('FAMIYA_SECRET_KEY', 'dev-secret-key-famiya-2026-CHANGE-EN-PROD')
database_path = os.environ.get('FAMIYA_DATABASE_PATH')
app.config['SQLALCHEMY_DATABASE_URI'] = (
    os.environ.get('FAMIYA_DATABASE_URL')  # utilisé par les tests pour une base temporaire
    or (f'sqlite:///{database_path}' if database_path else 'sqlite:///famiya.db')
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Sécurité des cookies de session
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
# True en production (HTTPS), False en local (HTTP)
app.config['SESSION_COOKIE_SECURE'] = not bool(os.environ.get('FLASK_DEBUG', ''))

# Dossier d'upload pour les fichiers dans static/uploads
UPLOAD_FOLDER = os.path.join(app.root_path, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

db.init_app(app)


login_manager.init_app(app)
login_manager.login_view = 'connexion'
login_manager.login_message = "Veuillez vous connecter pour accéder à cette page."
login_manager.login_message_category = "warning"

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

with app.app_context():
    appliquer_migrations()


with app.app_context():
    creer_admin_par_defaut()
    creer_demo_par_defaut()


# Enregistrement des routes
register_auth_routes(app)
register_arbre_routes(app)
register_correspondances_routes(app)


def build_public_family_tree_data(target_person, gen_haut=2, gen_bas=2):
    if not target_person or not target_person.arbre or not target_person.arbre.proprietaire:
        return []

    owner = target_person.arbre.proprietaire
    if not owner.partage_correspondances or getattr(owner, 'arbre_tout_prive', False):
        return []

    raw_tree = build_family_tree_data(target_person, gen_haut, gen_bas)
    
    # Anonymiser strictement côté serveur les personnes masquées / protégées
    public_tree = []
    for p_data in raw_tree:
        p_obj = Personne.query.get(p_data['id'])
        if p_obj and should_anonymize_person_for_public(p_obj):
            anonymized_p = {
                'id': p_data['id'],
                'nom': 'Personne',
                'prenom': 'privée',
                'nom_jeune_fille': None,
                'ne_accord': '',
                'sexe': p_data.get('sexe', ''),
                'date_naissance': '',
                'lieu_naissance': '',
                'date_deces': '',
                'lieu_deces': '',
                'statut_vital': '',
                'pere_id': p_data.get('pere_id'),
                'mere_id': p_data.get('mere_id'),
                'photo_url': '/static/img/avatar_neutral.svg',
                'gen': p_data.get('gen', 0),
                'is_target': p_data.get('is_target', False),
                'is_private': True,
                'unions': [
                    {
                        'id': u['id'],
                        'type': u.get('type', 'mariage'),
                        'date': '',
                        'lieu': ''
                    }
                    for u in p_data.get('unions', [])
                ]
            }
            public_tree.append(anonymized_p)
        else:
            if isinstance(p_data, dict):
                p_data['is_private'] = False
            public_tree.append(p_data)
            
    return public_tree


# --- ROUTES AUTHENTIFICATION ---

# --- MEMBRES ET INVITATIONS ---

@app.context_processor
def injecter_droit_membres():
    if not current_user.is_authenticated:
        return {'peut_gerer_membres': False}
    return {'peut_gerer_membres': peut(current_user, arbre_courant(), 'gestion_membres')}


def arbre_gerable():
    """Arbre courant si l'utilisateur a le droit 'gestion_membres', sinon 404 (n'en révèle rien)."""
    arbre = arbre_courant()
    if not arbre or not peut(current_user, arbre, 'gestion_membres'):
        abort(404)
    return arbre


def page_membres(arbre, lien=None):
    membres = ArbreMembre.query.filter_by(arbre_id=arbre.id).order_by(ArbreMembre.created_at, ArbreMembre.id).all()
    invitations = [i for i in Invitation.query.filter_by(arbre_id=arbre.id).order_by(Invitation.created_at.desc()) if i.valide]
    return render_template('membres.html', arbre=arbre, membres=membres, invitations=invitations,
                           roles=ROLES_INVITATION, lien=lien)


@app.route('/arbre/membres')
@login_required
def membres_arbre():
    return page_membres(arbre_gerable())


@app.route('/arbre/membres/inviter', methods=['POST'])
@login_required
def inviter_membre():
    arbre = arbre_gerable()
    role = request.form.get('role')
    if role not in ROLES_INVITATION:
        flash("Rôle invalide.", "danger")
        return redirect(url_for('membres_arbre'))
    _, token = Invitation.creer(arbre, role, current_user)
    db.session.commit()
    # Rendu direct (pas de redirection) : le lien en clair n'est ni stocké ni rejouable.
    return page_membres(arbre, lien=url_for('accepter_invitation', token=token, _external=True))


@app.route('/arbre/membres/invitations/<int:invitation_id>/revoquer', methods=['POST'])
@login_required
def revoquer_invitation(invitation_id):
    arbre = arbre_gerable()
    invitation = Invitation.query.filter_by(id=invitation_id, arbre_id=arbre.id).first_or_404()
    invitation.revoquee = True
    db.session.commit()
    flash("Invitation révoquée.", "success")
    return redirect(url_for('membres_arbre'))


def membre_modifiable(arbre, membre_id):
    membre = ArbreMembre.query.filter_by(id=membre_id, arbre_id=arbre.id).first_or_404()
    if membre.role == 'proprietaire':
        abort(403)
    return membre


@app.route('/arbre/membres/<int:membre_id>/role', methods=['POST'])
@login_required
def changer_role_membre(membre_id):
    membre = membre_modifiable(arbre_gerable(), membre_id)
    role = request.form.get('role')
    if role not in ROLES_INVITATION:
        flash("Rôle invalide.", "danger")
    else:
        membre.role = role
        db.session.commit()
        flash("Rôle mis à jour.", "success")
    return redirect(url_for('membres_arbre'))


@app.route('/arbre/membres/<int:membre_id>/retirer', methods=['POST'])
@login_required
def retirer_membre(membre_id):
    membre = membre_modifiable(arbre_gerable(), membre_id)
    db.session.delete(membre)
    db.session.commit()
    flash("Membre retiré de l'arbre.", "success")
    return redirect(url_for('membres_arbre'))


@app.route('/invitation/<token>', methods=['GET', 'POST'])
@login_required
def accepter_invitation(token):
    invitation = Invitation.par_token(token)
    if not invitation or not invitation.valide:
        # Même réponse pour inexistant, expiré, utilisé ou révoqué.
        return render_template('invitation.html', erreur="Ce lien d'invitation est invalide ou a expiré."), 404
    arbre = invitation.arbre
    if arbre.proprietaire_id == current_user.id:
        return render_template('invitation.html', erreur="Vous êtes le propriétaire de cet arbre."), 400
    if role_dans_arbre(current_user, arbre):
        return render_template('invitation.html', erreur="Vous êtes déjà membre de cet arbre."), 400

    if request.method == 'POST':
        # UPDATE conditionnel : deux acceptations simultanées ne peuvent pas toutes deux réussir.
        maintenant = datetime.utcnow()
        pris = Invitation.query.filter(
            Invitation.id == invitation.id, Invitation.utilisee_par_id.is_(None),
            Invitation.revoquee.is_(False), Invitation.expire_le > maintenant,
        ).update({'utilisee_par_id': current_user.id, 'utilisee_le': maintenant}, synchronize_session=False)
        if pris != 1:
            db.session.rollback()
            return render_template('invitation.html', erreur="Ce lien d'invitation est invalide ou a expiré."), 404
        db.session.add(ArbreMembre(arbre_id=arbre.id, user_id=current_user.id, role=invitation.role))
        db.session.commit()
        flash(f"Vous avez rejoint « {arbre.nom} » en tant que {invitation.role}.", "success")
        return redirect(url_for('arbres_partages'))

    return render_template('invitation.html', invitation=invitation, arbre=arbre)


@app.route('/arbres-partages')
@login_required
def arbres_partages():
    membres = (ArbreMembre.query.filter(ArbreMembre.user_id == current_user.id, ArbreMembre.role != 'proprietaire')
               .order_by(ArbreMembre.created_at).all())
    return render_template('arbres_partages.html', membres=membres)


@app.route('/arbres-partages/<int:arbre_id>/quitter', methods=['POST'])
@login_required
def quitter_arbre(arbre_id):
    membre = ArbreMembre.query.filter_by(arbre_id=arbre_id, user_id=current_user.id).first_or_404()
    if membre.role == 'proprietaire':
        abort(403)
    db.session.delete(membre)
    db.session.commit()
    flash("Vous avez quitté cet arbre.", "success")
    return redirect(url_for('arbres_partages'))


# --- ESPACE ADMINISTRATION (RÉSERVÉ AUX ADMINS) ---

@app.route('/admin')
@login_required
@admin_required
def admin_dashboard():
    users = User.query.order_by(User.id).all()
    stats = {
        'total_users': User.query.count(),
        'total_personnes': Personne.query.count(),
        'total_unions': Union.query.count(),
        'total_sources': Source.query.count(),
        'total_documents': Document.query.count()
    }
    return render_template('admin.html', users=users, stats=stats)


@app.route('/admin/user/<int:user_id>/arbre')
@login_required
@admin_required
def admin_user_tree(user_id):
    target_user = User.query.get_or_404(user_id)
    arbre_id = arbre_id_pour_user_id(target_user.id)
    personne_id = request.args.get('id', type=int)

    if personne_id:
        personne = Personne.query.filter_by(id=personne_id, arbre_id=arbre_id).first()
    else:
        personne = Personne.query.filter_by(arbre_id=arbre_id).first()

    if not personne:
        flash(f"L'utilisateur {target_user.nom_affichage} ({target_user.email}) n'a encore aucune personne dans son arbre.", "info")
        return redirect(url_for('admin_dashboard'))

    gen_haut = request.args.get('gen_haut', 2, type=int)
    gen_bas = request.args.get('gen_bas', 2, type=int)
    gen_haut = max(1, min(4, gen_haut))
    gen_bas = max(1, min(4, gen_bas))

    tree_persons = build_family_tree_data(personne, gen_haut, gen_bas)
    toutes_personnes = Personne.query.filter_by(arbre_id=arbre_id).order_by(Personne.nom, Personne.prenom).all()

    return render_template(
        'arbre.html',
        personne=personne,
        toutes_personnes=toutes_personnes,
        gen_haut=gen_haut,
        gen_bas=gen_bas,
        tree_persons=tree_persons,
        admin_view_user=target_user
    )


@app.route('/admin/user/<int:user_id>/personnes')
@login_required
@admin_required
def admin_user_personnes(user_id):
    target_user = User.query.get_or_404(user_id)
    personnes = Personne.query.filter_by(arbre_id=arbre_id_pour_user_id(target_user.id)).order_by(Personne.nom, Personne.prenom).all()
    return render_template('personnes.html', personnes=personnes, admin_view_user=target_user)


@app.route('/admin/user/<int:user_id>/export')
@login_required
@admin_required
def admin_user_export_gedcom(user_id):
    target_user = User.query.get_or_404(user_id)
    masquer_vivants = request.args.get('masquer_vivants') in ['1', 'true', 'True', 'on']
    gedcom_data = generate_gedcom_content(user_id=target_user.id, masquer_vivants=masquer_vivants)
    filename = datetime.now().strftime(f'famiya-user{target_user.id}-%Y-%m-%d.ged')
    return Response(
        gedcom_data,
        mimetype='application/x-gedcom; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'}
    )


@app.route('/admin/user/<int:user_id>/personne/<int:personne_id>')
@login_required
@admin_required
def admin_user_personne_detail(user_id, personne_id):
    target_user = User.query.get_or_404(user_id)
    personne = Personne.query.filter_by(id=personne_id, arbre_id=arbre_id_pour_user_id(target_user.id)).first_or_404()
    return render_template('personne.html', personne=personne, admin_view_user=target_user)


@app.route('/admin/user/<int:user_id>/supprimer', methods=['POST'])
@login_required
@admin_required
def admin_supprimer_user(user_id):
    target_user = User.query.get_or_404(user_id)

    if target_user.id == current_user.id:
        flash("Action impossible : vous ne pouvez pas supprimer votre propre compte administrateur.", "danger")
        return redirect(url_for('admin_dashboard'))

    email_del = target_user.email
    nom_del = target_user.nom_affichage

    CorrespondanceStatut.query.filter_by(user_id=target_user.id).delete()
    ValeurRejetee.query.filter_by(user_id=target_user.id).delete()
    Document.query.filter_by(user_id=target_user.id).delete()
    Source.query.filter_by(user_id=target_user.id).delete()
    Personne.query.filter_by(user_id=target_user.id).delete()
    Union.query.filter_by(user_id=target_user.id).delete()

    db.session.delete(target_user)
    db.session.commit()

    flash(f"✅ L'utilisateur {nom_del} ({email_del}) et l'intégralité de ses données ont été supprimés de la base de données.", "success")
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/user/<int:user_id>/vider-arbre', methods=['POST'])
@login_required
@admin_required
def admin_vider_user_tree(user_id):
    target_user = User.query.get_or_404(user_id)
    arbre_id = arbre_id_pour_user_id(target_user.id)

    user_sources = Source.query.filter_by(arbre_id=arbre_id).all()
    for src in user_sources:
        for doc in src.documents:
            fpath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
            if os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except Exception:
                    pass

    CorrespondanceStatut.query.filter_by(arbre_id=arbre_id).delete()
    ValeurRejetee.query.filter(ValeurRejetee.personne_id.in_(Personne.query.with_entities(Personne.id).filter_by(arbre_id=arbre_id))).delete(synchronize_session=False)
    Document.query.filter_by(arbre_id=arbre_id).delete()
    Source.query.filter_by(arbre_id=arbre_id).delete()
    Union.query.filter_by(arbre_id=arbre_id).delete()
    Personne.query.filter_by(arbre_id=arbre_id).delete()
    db.session.commit()

    flash(f"🧹 L'arbre de l'utilisateur {target_user.nom_affichage} ({target_user.email}) a été entièrement vidé par l'administrateur.", "success")
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/user/<int:user_id>/toggle-admin', methods=['POST'])
@login_required
@admin_required
def admin_toggle_admin_user(user_id):
    target_user = User.query.get_or_404(user_id)

    if target_user.id == current_user.id:
        flash("Action impossible : vous ne pouvez pas modifier votre propre rôle admin.", "danger")
        return redirect(url_for('admin_dashboard'))

    target_user.is_admin = not target_user.is_admin
    db.session.commit()

    status_str = "Administrateur" if target_user.is_admin else "Utilisateur standard"
    flash(f"Le rôle de {target_user.nom_affichage} ({target_user.email}) a été changé en : {status_str}.", "success")
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/vider-toute-la-base', methods=['POST'])
@login_required
@admin_required
def admin_vider_toute_la_base():
    confirm_code = request.form.get('confirm_code', '').strip()
    if confirm_code != 'VIDER':
        flash("Code de confirmation incorrect. Veuillez saisir 'VIDER' pour confirmer la réinitialisation globale.", "danger")
        return redirect(url_for('admin_dashboard'))

    try:
        all_docs = Document.query.all()
        for doc in all_docs:
            fpath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
            if os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except Exception:
                    pass

        CorrespondanceStatut.query.delete()
        ValeurRejetee.query.delete()
        Document.query.delete()
        Source.query.delete()
        Union.query.delete()
        Personne.query.delete()
        db.session.commit()

        flash("🚨 L'intégralité de la base de données (tous les arbres de tous les utilisateurs) a été réinitialisée avec succès par l'administrateur.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Erreur lors de la réinitialisation de la base : {e}", "danger")

    return redirect(url_for('admin_dashboard'))


# --- MOTEUR DE DÉTECTION DES CORRESPONDANCES ENTRE ARBRES ---

from services.scoring import (
    strip_accents, normalize_text, text_similarity, MONTHS_FR, parse_fuzzy_date, extract_year, dates_match,
    normalize_place, places_match, normalize_prenom, compare_prenoms, compare_persons,
)


# --- MOTEUR DE DÉTECTION ET FUSION DES DOUBLONS INTERNES ---

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.root_path, 'static'), 'favicon.ico', mimetype='image/vnd.microsoft.icon')


@app.route('/')
@app.route('/accueil')
def home():
    return render_template('landing.html')


@app.route('/recherche')
def recherche_publique():
    q_nom = request.args.get('nom', '').strip()
    q_prenom = request.args.get('prenom', '').strip()

    search_performed = bool(q_nom or q_prenom)
    results = []

    if search_performed:
        query = Personne.query.join(Arbre, Personne.arbre_id == Arbre.id)\
            .join(User, Arbre.proprietaire_id == User.id)\
            .filter(User.partage_correspondances == True)\
            .filter((User.arbre_tout_prive == False) | (User.arbre_tout_prive.is_(None)))\
            .filter(Personne.confidentialite.in_(['publique', 'public']))

        if q_nom:
            query = query.filter(
                (Personne.nom.ilike(f'%{q_nom}%')) | 
                (Personne.nom_jeune_fille.ilike(f'%{q_nom}%'))
            )
        if q_prenom:
            query = query.filter(Personne.prenom.ilike(f'%{q_prenom}%'))

        candidates = query.order_by(Personne.nom, Personne.prenom).limit(100).all()
        results = [p for p in candidates if not should_anonymize_person_for_public(p)][:50]

    return render_template('recherche.html', 
                           q_nom=q_nom, 
                           q_prenom=q_prenom, 
                           search_performed=search_performed, 
                           results=results)


@app.route('/arbre/public/personne/<int:id>')
def fiche_publique(id):
    personne = Personne.query.get_or_404(id)
    if should_anonymize_person_for_public(personne):
        abort(403)
    # Les proches masqués ne sont ni nommés ni liés : le gabarit teste chacun avec ce même contrôle.
    return render_template('personne_publique.html', personne=personne,
                           visible=lambda p: not should_anonymize_person_for_public(p))

@app.route('/arbre/public')
@app.route('/arbre/public/<int:id>')
def arbre_public_vue(id=None):
    personne_id = id or request.args.get('id', type=int)

    if not personne_id:
        flash("Aucune personne spécifiée pour la consultation publique.", "warning")
        return redirect(url_for('recherche_publique'))

    personne = Personne.query.get(personne_id)

    # Sécurité stricte : Vérifier que le propriétaire de l'arbre autorise le partage public et n'a pas rendu tout son arbre privé
    if not personne or not personne.arbre or not personne.arbre.proprietaire.partage_correspondances or getattr(personne.arbre.proprietaire, 'arbre_tout_prive', False):
        flash("Cet arbre est privé ou le propriétaire n'a pas activé le partage public.", "danger")
        return redirect(url_for('recherche_publique'))

    gen_haut = request.args.get('gen_haut', 2, type=int)
    gen_bas = request.args.get('gen_bas', 2, type=int)
    gen_haut = max(1, min(4, gen_haut))
    gen_bas = max(1, min(4, gen_bas))

    # Récupérer uniquement les personnes non anonymisées pour le sélecteur de racine
    candidate_personnes = Personne.query.filter_by(
        arbre_id=personne.arbre_id
    ).order_by(Personne.nom, Personne.prenom).all()

    toutes_personnes = [p for p in candidate_personnes if not should_anonymize_person_for_public(p)]

    tree_persons = build_public_family_tree_data(personne, gen_haut, gen_bas)

    return render_template(
        'arbre_public.html',
        personne=personne,
        owner=personne.arbre.proprietaire,
        toutes_personnes=toutes_personnes,
        gen_haut=gen_haut,
        gen_bas=gen_bas,
        tree_persons=tree_persons
    )


@app.route('/api/arbre/public/data')
def api_arbre_public_data():
    personne_id = request.args.get('id', type=int)
    gen_haut = request.args.get('gen_haut', default=2, type=int)
    gen_bas = request.args.get('gen_bas', default=2, type=int)

    if not personne_id:
        return jsonify({'error': 'ID personne requis', 'tree_persons': []}), 400

    personne = Personne.query.get(personne_id)

    # Sécurité stricte : rejet si l'arbre n'est pas partagé publiquement ou rendu totalement privé
    if not personne or not personne.arbre or not personne.arbre.proprietaire.partage_correspondances or getattr(personne.arbre.proprietaire, 'arbre_tout_prive', False):
        return jsonify({'error': 'Cet arbre est privé ou n\'a pas été partagé publiquement.', 'tree_persons': []}), 403

    gen_haut = max(1, min(4, gen_haut))
    gen_bas = max(1, min(4, gen_bas))

    tree_persons = build_public_family_tree_data(personne, gen_haut, gen_bas)
    is_target_anon = should_anonymize_person_for_public(personne)

    return jsonify({
        'personne': {
            'id': personne.id,
            'prenom': 'privée' if is_target_anon else personne.prenom,
            'nom': 'Personne' if is_target_anon else personne.nom,
            'nom_jeune_fille': None if is_target_anon else personne.nom_jeune_fille,
            'ne_accord': '' if is_target_anon else personne.ne_accord
        },
        'owner': {
            'id': personne.arbre.proprietaire.id,
            'nom_affichage': personne.arbre.proprietaire.nom_affichage
        },
        'gen_haut': gen_haut,
        'gen_bas': gen_bas,
        'tree_persons': tree_persons
    })


# CLI init-db
@app.cli.command('init-db')
def init_db():
    db.drop_all()
    db.create_all()

    p1 = Personne(
        nom="Martin",
        prenom="Jean",
        surnom="Le Grand Jean",
        profession="Artisan menuisier",
        sexe="M",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="15 mai 1880",
        lieu_naissance="Paris",
        date_deces="vers 1945",
        lieu_deces="Lyon",
        notes="Grand-père passionné par le travail du bois."
    )
    p2 = Personne(
        nom="Martin",
        prenom="Marie Louise",
        nom_jeune_fille="Bernard",
        surnom="Louison",
        profession="Couturière",
        sexe="F",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="vers 1885",
        lieu_naissance="Bordeaux",
        date_deces="12 décembre 1960",
        lieu_deces="Paris",
        notes="A vécu à Bordeaux puis Paris."
    )
    db.session.add_all([p1, p2])
    db.session.commit()

    u1 = Union(
        conjoint1_id=p1.id,
        conjoint2_id=p2.id,
        type_union="mariage",
        date_union="20 octobre 1908",
        lieu_union="Bordeaux",
        notes="Mariage célébré à la mairie de Bordeaux."
    )
    db.session.add(u1)
    db.session.commit()

    p3 = Personne(
        nom="Martin",
        prenom="Pierre",
        surnom="Pierrot",
        profession="Cultivateur",
        sexe="M",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="10 mars 1910",
        lieu_naissance="Nantes",
        date_deces="1985",
        lieu_deces="Nantes",
        notes="Fils aîné de Jean et Marie Louise.",
        union_parentale_id=u1.id
    )

    p4 = Personne(
        nom="Dupont",
        prenom="Anne",
        nom_jeune_fille="Martin",
        profession="Institutrice",
        sexe="F",
        statut_vital="vivant",
        confidentialite="publique",
        date_naissance="4 juin 1915",
        lieu_naissance="Nantes",
        notes="Fille de Jean et Marie Louise.",
        union_parentale_id=u1.id
    )
    db.session.add_all([p3, p4])
    db.session.commit()

    s1 = Source(
        personne_id=p1.id,
        titre="Acte de naissance de Jean Martin",
        type_source="acte",
        reference="Archives de Paris - V4E 4512, acte n° 142",
        date_consultation="15/01/2026",
        notes="Acte original conservé aux archives départementales."
    )
    db.session.add(s1)
    db.session.commit()

    print("Base de données initialisée !")

with app.app_context():
    cleanup_duplicate_unions()

if __name__ == '__main__':
    # debug=True uniquement en local (ne jamais mettre True en production)
    debug_mode = bool(os.environ.get('FLASK_DEBUG', 'true').lower() in ('1', 'true', 'yes'))
    app.run(debug=debug_mode)
