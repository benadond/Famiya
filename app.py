import os

from flask import Flask

from extensions import csrf, db, login_manager
from migrations import appliquer_migrations, migrer_arbres
from models import (
    Arbre, ArbreMembre, Document, Invitation, Personne, ROLES_ARBRE, Source, Union, User,
    hash_token_invitation,
)
from routes.admin import register_routes as register_admin_routes
from routes.arbre import (
    build_family_tree_data, get_person_choices,
    register_routes as register_arbre_routes,
)
from routes.auth import register_routes as register_auth_routes
from routes.correspondances import (
    register_routes as register_correspondances_routes,
)
from routes.partage import register_routes as register_partage_routes
from routes.public import register_routes as register_public_routes
from services.arbre import (
    cleanup_duplicate_unions, creer_admin_par_defaut, creer_arbre_par_defaut,
    creer_demo_par_defaut,
)
from services.gedcom import (
    convert_french_date_to_gedcom, convert_gedcom_date_to_french,
    generate_gedcom_content, parse_and_import_gedcom,
)
from services.permissions import (
    DROITS_PAR_ROLE, arbre_courant, peut, role_dans_arbre,
)
from services.scoring import (
    compare_persons, compare_prenoms, dates_match, normalize_place,
    normalize_prenom, parse_fuzzy_date, places_match,
)

__all__ = [
    'app', 'db', 'User', 'Personne', 'Union', 'Source', 'Document', 'Arbre', 'ArbreMembre',
    'Invitation', 'ROLES_ARBRE', 'hash_token_invitation', 'migrer_arbres',
    'DROITS_PAR_ROLE', 'arbre_courant', 'peut', 'role_dans_arbre',
    'creer_admin_par_defaut', 'creer_arbre_par_defaut', 'creer_demo_par_defaut',
    'convert_french_date_to_gedcom', 'convert_gedcom_date_to_french',
    'generate_gedcom_content', 'parse_and_import_gedcom',
    'compare_persons', 'compare_prenoms', 'dates_match',
    'normalize_place', 'normalize_prenom', 'parse_fuzzy_date', 'places_match',
    'get_person_choices', 'build_family_tree_data',
]

# Chargement automatique des variables d'environnement locales (.env)
env_path = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(env_path):
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip())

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

# Dossier d'upload pour les fichiers (sécurisé, hors de static)
UPLOAD_FOLDER = os.environ.get('FAMIYA_UPLOAD_FOLDER') or os.path.join(app.root_path, 'uploads')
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
register_partage_routes(app)
register_admin_routes(app)
register_public_routes(app)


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

    cleanup_duplicate_unions()
    print("Base de données initialisée !")


if __name__ == '__main__':
    # debug=True uniquement en local (ne jamais mettre True en production)
    debug_mode = bool(os.environ.get('FLASK_DEBUG', 'true').lower() in ('1', 'true', 'yes'))
    app.run(debug=debug_mode)
