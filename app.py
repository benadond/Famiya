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
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event, text
from sqlalchemy.orm import Session
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect, generate_csrf
from forms import PersonneForm, UnionForm, SourceForm, DocumentForm, GedcomImportForm, InscriptionForm, ConnexionForm, ProfilForm

app = Flask(__name__)
csrf = CSRFProtect(app)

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

db = SQLAlchemy(app)


@event.listens_for(Session, 'before_flush')
def renseigner_arbre_id(session, flush_context, instances):
    arbres = {}
    for objet in list(session.new):
        if not hasattr(objet, 'arbre_id') or getattr(objet, 'arbre_id', None) is not None or not getattr(objet, 'user_id', None):
            continue
        arbre = arbres.get(objet.user_id) or Arbre.query.filter_by(proprietaire_id=objet.user_id).order_by(Arbre.id).first()
        if arbre is None:
            user = session.get(User, objet.user_id)
            arbre = Arbre(nom=f"Arbre de {user.nom_affichage}", proprietaire_id=user.id)
            arbre.membres.append(ArbreMembre(user_id=user.id, role='proprietaire'))
            session.add(arbre)
        arbres[objet.user_id] = arbre
        objet.arbre = arbre


login_manager = LoginManager(app)
login_manager.login_view = 'connexion'
login_manager.login_message = "Veuillez vous connecter pour accéder à cette page."
login_manager.login_message_category = "warning"

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# Modèle Utilisateur
class User(db.Model, UserMixin):
    __tablename__ = 'user'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    nom_affichage = db.Column(db.String(100), nullable=False)
    partage_correspondances = db.Column(db.Boolean, default=False, nullable=False)
    arbre_tout_prive = db.Column(db.Boolean, default=False, nullable=False)
    masquer_contemporains = db.Column(db.Boolean, default=False, nullable=False)
    mode_confidentialite = db.Column(db.String(30), default='prive', nullable=False)
    confidentialite_arbre = db.Column(db.String(30), default='prive', nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    date_creation = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def confidentialite_arbre_effective(self):
        val = getattr(self, 'confidentialite_arbre', None) or getattr(self, 'mode_confidentialite', None)
        if val in ['public', 'contemporains_masques', 'prive']:
            return val
        if getattr(self, 'arbre_tout_prive', False):
            return 'prive'
        if getattr(self, 'masquer_contemporains', False):
            return 'contemporains_masques'
        return 'public'

    @property
    def mode_confidentialite_effective(self):
        return self.confidentialite_arbre_effective

    personnes = db.relationship('Personne', back_populates='user', lazy=True, foreign_keys='Personne.user_id')
    unions = db.relationship('Union', back_populates='user', lazy=True)
    sources = db.relationship('Source', back_populates='user', lazy=True)
    documents = db.relationship('Document', back_populates='user', lazy=True)
    fusions = db.relationship('FusionHistorique', back_populates='user', lazy=True)
    arbres_possedes = db.relationship('Arbre', back_populates='proprietaire', lazy=True, cascade='all, delete-orphan', foreign_keys='Arbre.proprietaire_id')
    arbres_membres = db.relationship('ArbreMembre', back_populates='user', lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.email}>'

ROLES_ARBRE = ('proprietaire', 'validateur', 'contributeur', 'lecteur')
DROITS_PAR_ROLE = {
    'proprietaire': {'lecture', 'ajout', 'modification', 'suppression', 'validation_fusions', 'gestion_membres', 'suppression_arbre'},
    'validateur': {'lecture', 'ajout', 'modification', 'suppression', 'validation_fusions'},
    'contributeur': {'lecture', 'ajout', 'modification'},
    'lecteur': {'lecture'},
}


class Arbre(db.Model):
    __tablename__ = 'arbre'

    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(150), nullable=False)
    proprietaire_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    proprietaire = db.relationship('User', back_populates='arbres_possedes', foreign_keys=[proprietaire_id])
    membres = db.relationship('ArbreMembre', back_populates='arbre', lazy=True, cascade='all, delete-orphan')
    personnes = db.relationship('Personne', back_populates='arbre', lazy=True, cascade='all, delete-orphan')
    unions = db.relationship('Union', back_populates='arbre', lazy=True, cascade='all, delete-orphan')
    sources = db.relationship('Source', back_populates='arbre', lazy=True, cascade='all, delete-orphan')
    documents = db.relationship('Document', back_populates='arbre', lazy=True, cascade='all, delete-orphan')
    fusions = db.relationship('FusionHistorique', back_populates='arbre', lazy=True, cascade='all, delete-orphan')
    correspondance_statuts = db.relationship('CorrespondanceStatut', back_populates='arbre', lazy=True, cascade='all, delete-orphan')


class ArbreMembre(db.Model):
    __tablename__ = 'arbre_membre'

    id = db.Column(db.Integer, primary_key=True)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    arbre = db.relationship('Arbre', back_populates='membres')
    user = db.relationship('User', back_populates='arbres_membres')

    __table_args__ = (
        db.UniqueConstraint('arbre_id', 'user_id', name='_arbre_user_uc'),
        db.CheckConstraint("role IN ('proprietaire', 'validateur', 'contributeur', 'lecteur')", name='_arbre_role_ck'),
    )


ROLES_INVITATION = ('validateur', 'contributeur', 'lecteur')
DUREE_INVITATION = timedelta(days=7)


def hash_token_invitation(token):
    return hashlib.sha256(token.encode('utf-8')).hexdigest()


class Invitation(db.Model):
    __tablename__ = 'invitation'

    id = db.Column(db.Integer, primary_key=True)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)
    token_hash = db.Column(db.String(64), nullable=False, unique=True, index=True)
    cree_par_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    expire_le = db.Column(db.DateTime, default=lambda: datetime.utcnow() + DUREE_INVITATION, nullable=False)
    utilisee_par_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    utilisee_le = db.Column(db.DateTime)
    revoquee = db.Column(db.Boolean, default=False, nullable=False)

    arbre = db.relationship('Arbre', backref=db.backref('invitations', cascade='all, delete-orphan', lazy=True))
    cree_par = db.relationship('User', foreign_keys=[cree_par_id])
    utilisee_par = db.relationship('User', foreign_keys=[utilisee_par_id])

    __table_args__ = (
        db.CheckConstraint("role IN ('validateur', 'contributeur', 'lecteur')", name='_invitation_role_ck'),
    )

    @property
    def valide(self):
        return not self.revoquee and self.utilisee_par_id is None and self.expire_le > datetime.utcnow()

    @classmethod
    def creer(cls, arbre, role, cree_par):
        """Crée l'invitation et renvoie (invitation, token en clair) ; le token n'est jamais stocké."""
        token = secrets.token_urlsafe(32)
        invitation = cls(arbre_id=arbre.id, role=role, cree_par_id=cree_par.id, token_hash=hash_token_invitation(token))
        db.session.add(invitation)
        return invitation, token

    @classmethod
    def par_token(cls, token):
        return cls.query.filter_by(token_hash=hash_token_invitation(token)).first()


# Modèle Personne
class Personne(db.Model):
    __tablename__ = 'personne'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, default=1)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    user = db.relationship('User', back_populates='personnes', foreign_keys=[user_id])
    arbre = db.relationship('Arbre', back_populates='personnes')

    modifie_par_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    modifie_par = db.relationship('User', foreign_keys=[modifie_par_id])
    date_modification = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    nom = db.Column(db.String(100), nullable=False)
    prenom = db.Column(db.String(100), nullable=False)
    nom_jeune_fille = db.Column(db.String(100), nullable=True)
    surnom = db.Column(db.String(100), nullable=True)
    profession = db.Column(db.String(150), nullable=True)
    sexe = db.Column(db.String(20), nullable=True)
    statut_vital = db.Column(db.String(20), nullable=True, default='inconnu')
    confidentialite = db.Column(db.String(20), nullable=False, default='publique')
    date_naissance = db.Column(db.String(100), nullable=True)
    lieu_naissance = db.Column(db.String(150), nullable=True)
    date_deces = db.Column(db.String(100), nullable=True)
    lieu_deces = db.Column(db.String(150), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    photo = db.Column(db.String(255), nullable=True)

    @property
    def is_private(self):
        val = (self.confidentialite or '').lower().strip()
        return val in ['privee', 'privée', 'private']

    @property
    def photo_url(self):
        if self.photo:
            return f"/static/uploads/{self.photo}"
        if self.sexe == 'F':
            return "/static/img/avatar_female.svg"
        elif self.sexe == 'M':
            return "/static/img/avatar_male.svg"
        return "/static/img/avatar_neutral.svg"

    # Filiation basée sur l'Union parentale
    union_parentale_id = db.Column(db.Integer, db.ForeignKey('union.id'), nullable=True)
    union_parentale = db.relationship('Union', foreign_keys=[union_parentale_id])

    @property
    def pere(self):
        if self.union_parentale:
            c1 = self.union_parentale.conjoint1
            c2 = self.union_parentale.conjoint2
            if c1 and c1.sexe == 'M': return c1
            if c2 and c2.sexe == 'M': return c2
            if c1 and c1.sexe != 'F': return c1
            if c2 and c2.sexe != 'F': return c2
        return None

    @property
    def mere(self):
        if self.union_parentale:
            c1 = self.union_parentale.conjoint1
            c2 = self.union_parentale.conjoint2
            if c1 and c1.sexe == 'F': return c1
            if c2 and c2.sexe == 'F': return c2
            if c1 and c1.sexe != 'M': return c1
            if c2 and c2.sexe != 'M': return c2
        return None

    @property
    def pere_id(self):
        p = self.pere
        return p.id if p else None

    @property
    def mere_id(self):
        m = self.mere
        return m.id if m else None

    @property
    def ne_accord(self):
        if self.sexe == 'F':
            return 'née'
        elif self.sexe == 'M':
            return 'né'
        return 'né(e)'

    @property
    def enfants(self):
        unions_ids = [u.id for u in self.unions]
        if not unions_ids:
            return []
        return Personne.query.filter(
            (Personne.arbre_id == self.arbre_id) &
            (Personne.union_parentale_id.in_(unions_ids))
        ).all()

    @property
    def unions(self):
        raw_unions = Union.query.filter(
            (Union.arbre_id == self.arbre_id) &
            ((Union.conjoint1_id == self.id) | (Union.conjoint2_id == self.id))
        ).all()

        seen_couples = set()
        unique_unions = []

        for u in raw_unions:
            c1 = u.conjoint1_id or 0
            c2 = u.conjoint2_id or 0
            pair_key = tuple(sorted([c1, c2]))
            if pair_key not in seen_couples:
                seen_couples.add(pair_key)
                unique_unions.append(u)

        return unique_unions

    def __repr__(self):
        return f'<Personne {self.prenom} {self.nom}>'


# Modèle Union
class Union(db.Model):
    __tablename__ = 'union'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, default=1)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    user = db.relationship('User', back_populates='unions')
    arbre = db.relationship('Arbre', back_populates='unions')

    conjoint1_id = db.Column(db.Integer, db.ForeignKey('personne.id'), nullable=True)
    conjoint2_id = db.Column(db.Integer, db.ForeignKey('personne.id'), nullable=True)

    type_union = db.Column(db.String(50), nullable=True, default='mariage')
    date_union = db.Column(db.String(100), nullable=True)
    lieu_union = db.Column(db.String(150), nullable=True)
    notes = db.Column(db.Text, nullable=True)

    conjoint1 = db.relationship('Personne', foreign_keys=[conjoint1_id])
    conjoint2 = db.relationship('Personne', foreign_keys=[conjoint2_id])

    @property
    def enfants(self):
        return Personne.query.filter_by(arbre_id=self.arbre_id, union_parentale_id=self.id).all()

    @property
    def label_couple(self):
        c1 = f"{self.conjoint1.prenom} {self.conjoint1.nom}" if self.conjoint1 else "Inconnu"
        c2 = f"{self.conjoint2.prenom} {self.conjoint2.nom}" if self.conjoint2 else "Inconnu"
        if not self.conjoint1 and not self.conjoint2:
            return f"Union #{self.id}"
        return f"{c1} & {c2}"

    def autre_conjoint(self, personne_id):
        if self.conjoint1_id == personne_id:
            return self.conjoint2
        elif self.conjoint2_id == personne_id:
            return self.conjoint1
        return None

    def __repr__(self):
        return f'<Union {self.id}: {self.conjoint1} & {self.conjoint2}>'


class CorrespondanceStatut(db.Model):
    __tablename__ = 'correspondance_statut'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    my_person_id = db.Column(db.Integer, db.ForeignKey('personne.id'), nullable=False, index=True)
    other_person_id = db.Column(db.Integer, db.ForeignKey('personne.id'), nullable=False, index=True)
    statut = db.Column(db.String(20), nullable=False, default='nouveau')  # 'nouveau', 'confirme', 'decline'
    date_mise_a_jour = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', backref='correspondance_statuts')
    arbre = db.relationship('Arbre', back_populates='correspondance_statuts')
    my_person = db.relationship('Personne', foreign_keys=[my_person_id])
    other_person = db.relationship('Personne', foreign_keys=[other_person_id])

    __table_args__ = (
        db.UniqueConstraint('arbre_id', 'my_person_id', 'other_person_id', name='_arbre_match_uc'),
    )


class ValeurRejetee(db.Model):
    __tablename__ = 'valeur_rejetee'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    personne_id = db.Column(db.Integer, db.ForeignKey('personne.id'), nullable=False, index=True)
    champ = db.Column(db.String(50), nullable=False)
    valeur_rejetee = db.Column(db.String(255), nullable=False)
    date_rejet = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref='valeurs_rejetees')
    personne = db.relationship('Personne', backref='valeurs_rejetees')


def arbre_pour_utilisateur(user):
    if not user or not getattr(user, 'is_authenticated', True):
        return None
    return Arbre.query.filter_by(proprietaire_id=user.id).order_by(Arbre.id).first()


def arbre_id_pour_user_id(user_id):
    arbre = Arbre.query.filter_by(proprietaire_id=user_id).order_by(Arbre.id).first()
    return arbre.id if arbre else None


def arbre_courant():
    return arbre_pour_utilisateur(current_user)


def role_dans_arbre(user, arbre):
    if not user or not arbre:
        return None
    membre = ArbreMembre.query.filter_by(user_id=user.id, arbre_id=arbre.id).first()
    return membre.role if membre else None


def peut(user, arbre, action):
    return action in DROITS_PAR_ROLE.get(role_dans_arbre(user, arbre), set())


def creer_arbre_par_defaut(user):
    arbre = arbre_pour_utilisateur(user)
    if arbre:
        return arbre
    arbre = Arbre(nom=f"Arbre de {user.nom_affichage}", proprietaire_id=user.id)
    db.session.add(arbre)
    db.session.flush()
    db.session.add(ArbreMembre(arbre_id=arbre.id, user_id=user.id, role='proprietaire'))
    return arbre


def get_or_create_union(c1_id, c2_id, type_union='mariage', date_union=None, lieu_union=None, user_id=None, arbre_id=None, notes=None):
    if not c1_id and not c2_id:
        return None

    if c1_id and c2_id and c1_id == c2_id:
        c2_id = None

    if user_id is None:
        user_id = current_user.id if current_user.is_authenticated else 1
    if arbre_id is None:
        user = db.session.get(User, user_id)
        arbre = arbre_pour_utilisateur(user) or creer_arbre_par_defaut(user)
        arbre_id = arbre.id

    existing = None
    if c1_id and c2_id:
        existing = Union.query.filter(
            (Union.arbre_id == arbre_id) &
            (((Union.conjoint1_id == c1_id) & (Union.conjoint2_id == c2_id)) |
             ((Union.conjoint1_id == c2_id) & (Union.conjoint2_id == c1_id)))
        ).first()
    elif c1_id:
        existing = Union.query.filter(
            (Union.arbre_id == arbre_id) &
            (Union.conjoint1_id == c1_id) & (Union.conjoint2_id == None)
        ).first()
    elif c2_id:
        existing = Union.query.filter(
            (Union.arbre_id == arbre_id) &
            (Union.conjoint1_id == c2_id) & (Union.conjoint2_id == None)
        ).first()

    if existing:
        if date_union and not existing.date_union:
            existing.date_union = date_union
        if lieu_union and not existing.lieu_union:
            existing.lieu_union = lieu_union
        if type_union and existing.type_union == 'mariage' and type_union != 'mariage':
            existing.type_union = type_union
        if notes and not existing.notes:
            existing.notes = notes
        return existing

    new_u = Union(
        user_id=user_id,
        arbre_id=arbre_id,
        conjoint1_id=c1_id,
        conjoint2_id=c2_id,
        type_union=type_union or 'mariage',
        date_union=date_union,
        lieu_union=lieu_union,
        notes=notes
    )
    db.session.add(new_u)
    db.session.flush()
    return new_u


def cleanup_duplicate_unions():
    try:
        all_unions = Union.query.all()
        grouped = {}

        for u in all_unions:
            c1 = u.conjoint1_id or 0
            c2 = u.conjoint2_id or 0
            pair_key = (u.user_id, tuple(sorted([c1, c2])))
            if pair_key not in grouped:
                grouped[pair_key] = []
            grouped[pair_key].append(u)

        deleted_count = 0
        for pair_key, union_list in grouped.items():
            if len(union_list) > 1:
                union_list.sort(key=lambda x: x.id)
                primary_union = union_list[0]
                dup_unions = union_list[1:]

                for dup in dup_unions:
                    enfants = Personne.query.filter_by(arbre_id=dup.arbre_id, union_parentale_id=dup.id).all()
                    for child in enfants:
                        child.union_parentale_id = primary_union.id

                    db.session.delete(dup)
                    deleted_count += 1

        if deleted_count > 0:
            db.session.commit()
    except Exception:
        db.session.rollback()


# Modèle Source
class Source(db.Model):
    __tablename__ = 'source'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, default=1)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    user = db.relationship('User', back_populates='sources')
    arbre = db.relationship('Arbre', back_populates='sources')

    personne_id = db.Column(db.Integer, db.ForeignKey('personne.id'), nullable=False)

    titre = db.Column(db.String(200), nullable=False)
    type_source = db.Column(db.String(50), nullable=True, default='acte')
    reference = db.Column(db.String(255), nullable=True)
    date_consultation = db.Column(db.String(100), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    personne = db.relationship('Personne', backref=db.backref('sources', cascade='all, delete-orphan', lazy=True))

    @property
    def created_by(self):
        return self.user

    def __repr__(self):
        return f'<Source {self.titre}>'


# Modèle Document
class Document(db.Model):
    __tablename__ = 'document'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, default=1)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    user = db.relationship('User', back_populates='documents')
    arbre = db.relationship('Arbre', back_populates='documents')

    source_id = db.Column(db.Integer, db.ForeignKey('source.id'), nullable=False)

    nom_fichier = db.Column(db.String(255), nullable=False)
    nom_original = db.Column(db.String(255), nullable=False)
    mimetype = db.Column(db.String(100), nullable=True)
    date_upload = db.Column(db.String(100), nullable=True)

    source = db.relationship('Source', backref=db.backref('documents', cascade='all, delete-orphan', lazy=True))

    @property
    def is_image(self):
        return self.mimetype and self.mimetype.startswith('image/')

    @property
    def is_pdf(self):
        return self.mimetype and 'pdf' in self.mimetype

    def __repr__(self):
        return f'<Document {self.nom_original}>'


# Modèle FusionHistorique
class FusionHistorique(db.Model):
    __tablename__ = 'fusion_historique'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, default=1)
    arbre_id = db.Column(db.Integer, db.ForeignKey('arbre.id'), nullable=False, index=True)
    user = db.relationship('User', back_populates='fusions')
    arbre = db.relationship('Arbre', back_populates='fusions')

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    keep_personne_id = db.Column(db.Integer, nullable=False)
    keep_nom = db.Column(db.String(200), nullable=False)
    remove_nom = db.Column(db.String(200), nullable=False)
    score = db.Column(db.Integer, default=0)
    confiance_code = db.Column(db.String(50), default='orange')

    snapshot_json = db.Column(db.Text, nullable=False)
    statut = db.Column(db.String(20), default='active', nullable=False)  # 'active' ou 'annulee'
    date_annulation = db.Column(db.DateTime, nullable=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        if self.statut is None:
            self.statut = 'active'
        if self.created_at is None:
            self.created_at = datetime.utcnow()

    @property
    def est_annulable(self):
        if (self.statut or 'active') != 'active':
            return False
        c_at = self.created_at or datetime.utcnow()
        delta = datetime.utcnow() - c_at
        return delta.days <= 30

    @property
    def jours_restants(self):
        c_at = self.created_at or datetime.utcnow()
        delta = datetime.utcnow() - c_at
        return max(0, 30 - delta.days)

    def __repr__(self):
        return f'<FusionHistorique #{self.id} {self.keep_nom} + {self.remove_nom}>'


def serialize_personne(p):
    return {
        'id': p.id,
        'user_id': p.user_id,
        'arbre_id': p.arbre_id,
        'nom': p.nom,
        'prenom': p.prenom,
        'nom_jeune_fille': p.nom_jeune_fille,
        'surnom': p.surnom,
        'profession': p.profession,
        'sexe': p.sexe,
        'statut_vital': p.statut_vital,
        'confidentialite': p.confidentialite,
        'date_naissance': p.date_naissance,
        'lieu_naissance': p.lieu_naissance,
        'date_deces': p.date_deces,
        'lieu_deces': p.lieu_deces,
        'notes': p.notes,
        'photo': p.photo,
        'union_parentale_id': p.union_parentale_id,
        'created_by_id': getattr(p, 'created_by_id', None),
        'created_at': p.created_at.isoformat() if getattr(p, 'created_at', None) else None,
        'modifie_par_id': p.modifie_par_id,
        'date_modification': p.date_modification.isoformat() if getattr(p, 'date_modification', None) else None,
    }


def migrer_arbres():
    db.create_all()
    for table_name in ('personne', 'union', 'source', 'document', 'fusion_historique', 'correspondance_statut'):
        columns = {row[1] for row in db.session.execute(text(f'PRAGMA table_info("{table_name}")'))}
        if 'arbre_id' not in columns:
            db.session.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN arbre_id INTEGER REFERENCES arbre(id)'))
    db.session.commit()

    for user in User.query.order_by(User.id):
        arbre = Arbre.query.filter_by(proprietaire_id=user.id).order_by(Arbre.id).first()
        if arbre is None:
            arbre = Arbre(nom=f"Arbre de {user.nom_affichage}", proprietaire_id=user.id)
            db.session.add(arbre)
            db.session.flush()
        membre = ArbreMembre.query.filter_by(arbre_id=arbre.id, user_id=user.id).first()
        if membre is None:
            db.session.add(ArbreMembre(arbre_id=arbre.id, user_id=user.id, role='proprietaire'))
        for table_name in ('personne', 'union', 'source', 'document', 'fusion_historique', 'correspondance_statut'):
            db.session.execute(
                text(f'UPDATE "{table_name}" SET arbre_id = :arbre_id WHERE user_id = :user_id AND arbre_id IS NULL'),
                {'arbre_id': arbre.id, 'user_id': user.id},
            )
    db.session.commit()


with app.app_context():
    migrer_arbres()
    try:
        db.session.execute(text("ALTER TABLE personne ADD COLUMN photo VARCHAR(255)"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN arbre_tout_prive BOOLEAN DEFAULT 0"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN masquer_contemporains BOOLEAN DEFAULT 0"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN mode_confidentialite VARCHAR(30) DEFAULT 'prive'"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN confidentialite_arbre VARCHAR(30) DEFAULT 'prive'"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE source ADD COLUMN created_at DATETIME"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE personne ADD COLUMN modifie_par_id INTEGER REFERENCES user(id)"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE personne ADD COLUMN date_modification DATETIME"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("UPDATE source SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("UPDATE personne SET modifie_par_id = user_id WHERE modifie_par_id IS NULL"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("UPDATE personne SET date_modification = CURRENT_TIMESTAMP WHERE date_modification IS NULL"))
        db.session.commit()
    except Exception:
        db.session.rollback()



def creer_admin_par_defaut():
    """Crée le compte administrateur par défaut s'il n'existe pas."""
    if User.query.filter_by(email="admin@famiya.fr").first() is None:
        admin = User(email="admin@famiya.fr", nom_affichage="Administrateur", is_admin=True)
        admin.set_password("password")
        db.session.add(admin)
        db.session.flush()
        creer_arbre_par_defaut(admin)
        db.session.commit()

def creer_demo_par_defaut():
    """Crée le compte démo et son arbre d'exemple s'il n'existe pas."""
    if User.query.filter_by(email="demo@famiya.fr").first() is not None:
        return

    # Création d'un utilisateur démo avec le partage d'arbre activé
    demo_user = User(
        email="demo@famiya.fr",
        nom_affichage="Famille Martin",
        partage_correspondances=True
    )
    demo_user.set_password("demo1234")
    db.session.add(demo_user)
    db.session.flush()
    creer_arbre_par_defaut(demo_user)
    db.session.commit()

    # 1. Grands-parents (parents de Jean Martin)
    p0_pere = Personne(
        user_id=demo_user.id,
        nom="Martin",
        prenom="François",
        nom_jeune_fille=None,
        surnom=None,
        profession="Charpentier",
        sexe="M",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="1852",
        lieu_naissance="Paris",
        date_deces="1920",
        lieu_deces="Paris",
        notes="Arrière-grand-père, artisan parisien.",
        modifie_par_id=demo_user.id,
        date_modification=datetime.utcnow()
    )
    p0_mere = Personne(
        user_id=demo_user.id,
        nom="Martin",
        prenom="Jeanne",
        nom_jeune_fille="Leroy",
        surnom=None,
        profession="Lingère",
        sexe="F",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="1855",
        lieu_naissance="Paris",
        date_deces="1925",
        lieu_deces="Paris",
        notes="Arrière-grand-mère.",
        modifie_par_id=demo_user.id,
        date_modification=datetime.utcnow()
    )
    db.session.add_all([p0_pere, p0_mere])
    db.session.commit()

    u0 = Union(
        user_id=demo_user.id,
        conjoint1_id=p0_pere.id,
        conjoint2_id=p0_mere.id,
        type_union="mariage",
        date_union="1878",
        lieu_union="Paris"
    )
    db.session.add(u0)
    db.session.commit()

    # 2. Parents
    p1 = Personne(
        user_id=demo_user.id,
        nom="Martin",
        prenom="Jean",
        nom_jeune_fille=None,
        surnom="Le Grand Jean",
        profession="Artisan menuisier",
        sexe="M",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="15 mai 1880",
        lieu_naissance="Paris",
        date_deces="vers 1945",
        lieu_deces="Lyon",
        notes="Grand-père passionné par le travail du bois.",
        union_parentale_id=u0.id,
        modifie_par_id=demo_user.id,
        date_modification=datetime.utcnow()
    )
    p2 = Personne(
        user_id=demo_user.id,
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
        notes="A vécu à Bordeaux puis Paris.",
        modifie_par_id=demo_user.id,
        date_modification=datetime.utcnow()
    )

    db.session.add_all([p1, p2])
    db.session.commit()

    # 2. Union (Mariage) entre Jean et Marie Louise
    u1 = Union(
        user_id=demo_user.id,
        conjoint1_id=p1.id,
        conjoint2_id=p2.id,
        type_union="mariage",
        date_union="20 octobre 1908",
        lieu_union="Bordeaux",
        notes="Mariage célébré à la mairie de Bordeaux."
    )
    db.session.add(u1)
    db.session.commit()

    # 3. Enfants
    p3 = Personne(
        user_id=demo_user.id,
        nom="Martin",
        prenom="Pierre",
        nom_jeune_fille=None,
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
        union_parentale_id=u1.id,
        modifie_par_id=demo_user.id,
        date_modification=datetime.utcnow()
    )

    p4 = Personne(
        user_id=demo_user.id,
        nom="Dupont",
        prenom="Anne",
        nom_jeune_fille="Martin",
        surnom=None,
        profession="Institutrice",
        sexe="F",
        statut_vital="vivant",
        confidentialite="publique",
        date_naissance="4 juin 1915",
        lieu_naissance="Nantes",
        date_deces=None,
        lieu_deces=None,
        notes="Fille de Jean et Marie Louise.",
        union_parentale_id=u1.id,
        modifie_par_id=demo_user.id,
        date_modification=datetime.utcnow()
    )

    db.session.add_all([p3, p4])
    db.session.commit()

    # 4. Sources d'exemple
    s1 = Source(
        user_id=demo_user.id,
        personne_id=p1.id,
        titre="Acte de naissance de Jean Martin",
        type_source="acte",
        reference="Archives de Paris - V4E 4512, acte n° 142",
        date_consultation="15/01/2026",
        notes="Acte original conservé aux archives départementales.",
        created_at=datetime.utcnow()
    )
    s2 = Source(
        user_id=demo_user.id,
        personne_id=p3.id,
        titre="Recensement de la population de Nantes 1911",
        type_source="recensement",
        reference="Archives de Loire-Atlantique - 6M 214",
        date_consultation="18/01/2026",
        notes="Famille Martin domiciliée rue de la Fosse.",
        created_at=datetime.utcnow()
    )
    db.session.add_all([s1, s2])
    db.session.commit()

with app.app_context():
    creer_admin_par_defaut()
    creer_demo_par_defaut()


def get_person_choices(exclude_id=None, user_id=None):
    if user_id is None and current_user.is_authenticated:
        user_id = current_user.id

    personnes = Personne.query.filter_by(arbre_id=arbre_id_pour_user_id(user_id)).order_by(Personne.nom, Personne.prenom).all()
    choices = [(0, '-- Aucun / Inconnu --')]
    for p in personnes:
        if exclude_id is None or p.id != exclude_id:
            choices.append((p.id, f"{p.prenom} {p.nom} (ID: {p.id})"))
    return choices




def build_family_tree_data(target_person, gen_haut=2, gen_bas=2):
    persons = {}
    allowed_ancestor_spouses = {}  # ancestor_id -> set of allowed spouse_ids in direct lineage

    def collect_ancestor_lineage(person, depth):
        if not person or depth > gen_haut:
            return
        if depth < gen_haut:
            if person.pere:
                if person.mere_id:
                    allowed_ancestor_spouses.setdefault(person.pere.id, set()).add(person.mere_id)
                collect_ancestor_lineage(person.pere, depth + 1)
            if person.mere:
                if person.pere_id:
                    allowed_ancestor_spouses.setdefault(person.mere.id, set()).add(person.pere_id)
                collect_ancestor_lineage(person.mere, depth + 1)

    collect_ancestor_lineage(target_person, 0)

    def add_person(person, gen_depth, is_target=False):
        if person.id not in persons:
            # Pour les ancêtres (gen_depth < 0), ne garder que le conjoint de la lignée directe
            if gen_depth < 0:
                allowed_spouses = allowed_ancestor_spouses.get(person.id, set())
                valid_unions = [
                    u for u in person.unions
                    if u.autre_conjoint(person.id) and u.autre_conjoint(person.id).id in allowed_spouses
                ]
            else:
                valid_unions = [u for u in person.unions if u.autre_conjoint(person.id)]

            persons[person.id] = {
                'id': person.id,
                'nom': person.nom,
                'prenom': person.prenom,
                'nom_jeune_fille': person.nom_jeune_fille,
                'ne_accord': person.ne_accord,
                'sexe': person.sexe or '',
                'date_naissance': person.date_naissance or '',
                'lieu_naissance': person.lieu_naissance or '',
                'date_deces': person.date_deces or '',
                'lieu_deces': person.lieu_deces or '',
                'statut_vital': person.statut_vital,
                'pere_id': person.pere_id,
                'mere_id': person.mere_id,
                'photo_url': person.photo_url,
                'gen': gen_depth,
                'is_target': is_target,
                'unions': [
                    {
                        'id': u.autre_conjoint(person.id).id,
                        'type': u.type_union or 'mariage',
                        'date': u.date_union or '',
                        'lieu': u.lieu_union or ''
                    }
                    for u in valid_unions
                ]
            }

            # Inclure les conjoints autorisés s'ils n'y sont pas encore
            for u in valid_unions:
                conj = u.autre_conjoint(person.id)
                if conj and conj.id not in persons:
                    add_person(conj, gen_depth, is_target=False)

    def get_ancestors(person, depth):
        if not person or depth > gen_haut:
            return
        add_person(person, -depth, is_target=(person.id == target_person.id))
        if depth < gen_haut:
            if person.pere:
                get_ancestors(person.pere, depth + 1)
            if person.mere:
                get_ancestors(person.mere, depth + 1)

    def get_descendants(person, depth):
        if not person or depth > gen_bas:
            return
        add_person(person, depth, is_target=(person.id == target_person.id))
        if depth < gen_bas:
            for enfant in person.enfants:
                get_descendants(enfant, depth + 1)

    get_ancestors(target_person, 0)
    get_descendants(target_person, 0)

    return list(persons.values())


def extract_year_from_string(date_str):
    if not date_str:
        return None
    match = re.search(r'\b(1[0-9]{3}|20[0-9]{2})\b', str(date_str))
    if match:
        return int(match.group(1))
    return None

def is_personne_contemporaine(personne):
    if not personne:
        return False

    # Une personne clairement décédée (date de décès présente ou statut décédé) n'est pas contemporaine
    if personne.date_deces or (personne.statut_vital == 'decede') or (personne.statut_vital == 'décédé'):
        return False

    birth_year = extract_year_from_string(personne.date_naissance)
    current_year = datetime.utcnow().year

    # Pas de date de décès ET (née il y a moins de 80 ans OU date de naissance inconnue) -> masquée
    if birth_year is None:
        return True

    age = current_year - birth_year

    # Naissance il y a plus de ~110 ans -> clairement décédée -> visible
    if age >= 110:
        return False

    # Née il y a moins de 80 ans -> masquée
    if age < 80:
        return True

    return False


def should_anonymize_person_for_public(personne):
    if not personne or not personne.arbre or not personne.arbre.proprietaire:
        return True

    owner = personne.arbre.proprietaire
    mode = getattr(owner, 'mode_confidentialite_effective', 'prive')

    # 1. Mode 100% privé
    if mode == 'prive' or not owner.partage_correspondances or getattr(owner, 'arbre_tout_prive', False):
        return True

    # 2. Réglage individuel de confidentialité de la personne
    if personne.is_private:
        return True

    # 3. Mode "Masquer les personnes contemporaines"
    if mode == 'contemporains_masques' or getattr(owner, 'masquer_contemporains', False):
        if is_personne_contemporaine(personne):
            return True

    return False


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


MONTHS_EN_TO_FR = {
    'JAN': 'janvier', 'FEB': 'février', 'MAR': 'mars', 'APR': 'avril',
    'MAY': 'mai', 'JUN': 'juin', 'JUL': 'juillet', 'AUG': 'août',
    'SEP': 'septembre', 'OCT': 'octobre', 'NOV': 'novembre', 'DEC': 'décembre'
}
KEYWORDS_EN_TO_FR = {
    'ABT': 'vers', 'EST': 'vers', 'CAL': 'vers', 'BEF': 'avant', 'AFT': 'après'
}

MONTHS_FR_TO_EN = {
    'janvier': 'JAN', 'janv': 'JAN', 'février': 'FEB', 'fevrier': 'FEB', 'févr': 'FEB',
    'fevr': 'FEB', 'mars': 'MAR', 'avril': 'APR', 'avr': 'APR', 'mai': 'MAY',
    'juin': 'JUN', 'juillet': 'JUL', 'juill': 'JUL', 'août': 'AUG', 'aout': 'AUG',
    'septembre': 'SEP', 'sept': 'SEP', 'octobre': 'OCT', 'oct': 'OCT',
    'novembre': 'NOV', 'nov': 'NOV', 'décembre': 'DEC', 'decembre': 'DEC', 'déc': 'DEC'
}
KEYWORDS_FR_TO_EN = {
    'vers': 'ABT', 'environ': 'ABT', 'avant': 'BEF', 'après': 'AFT', 'apres': 'AFT'
}

def convert_gedcom_date_to_french(date_str):
    """Convertit une date GEDCOM (10 MAR 1910, ABT 1945, (vers 1900)) en français lisible."""
    if not date_str:
        return ''
    raw = str(date_str).strip()
    if raw.startswith('(') and raw.endswith(')'):
        return raw[1:-1].strip()
    tokens = raw.split()
    res = []
    for t in tokens:
        u = t.upper()
        if u in KEYWORDS_EN_TO_FR:
            res.append(KEYWORDS_EN_TO_FR[u])
        elif u == 'BET':
            res.append('entre')
        elif u == 'AND':
            res.append('et')
        elif u in MONTHS_EN_TO_FR:
            res.append(MONTHS_EN_TO_FR[u])
        else:
            res.append(t)
    return ' '.join(res)

GEDCOM_MONTHS_ORDER = ['', 'JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']

def convert_french_date_to_gedcom(date_str):
    """Convertit une date en texte libre en format standard GEDCOM 5.5.1.
    Si non interprétable, l'encadre entre parenthèses (date phrase GEDCOM)."""
    if not date_str:
        return ''
    raw = str(date_str).strip()
    norm = normalize_text(raw)
    prefix = ''
    if re.search(r'\b(vers|environ|env|ca|circa|autour|approx)\b', norm):
        prefix = 'ABT '
    elif re.search(r'\bavant\b', norm):
        prefix = 'BEF '
    elif re.search(r'\b(apres|après)\b', norm):
        prefix = 'AFT '

    parsed = parse_fuzzy_date(raw)
    if parsed and parsed.get('year'):
        year = parsed['year']
        month = parsed.get('month')
        day = parsed.get('day')
        prec = parsed.get('precision')
        if prec == 'exact' and day and month:
            return f'{prefix}{day} {GEDCOM_MONTHS_ORDER[month]} {year}'
        elif prec == 'month' and month:
            return f'{prefix}{GEDCOM_MONTHS_ORDER[month]} {year}'
        else:
            return f'{prefix}{year}'

    if raw.startswith('(') and raw.endswith(')'):
        return raw
    return f'({raw})'


def format_gedcom_note(level, text):
    """Formate une note GEDCOM multiligne avec balises CONT."""
    if not text:
        return []
    lines = str(text).replace('\r\n', '\n').replace('\r', '\n').split('\n')
    res = [f"{level} NOTE {lines[0]}"]
    for l in lines[1:]:
        res.append(f"{level + 1} CONT {l}")
    return res


def parse_and_import_gedcom(filepath, user_id=None):
    """Analyse un fichier GEDCOM (.ged) avec python-gedcom
    et importe personnes, filiations, unions et sources dans SQLite pour un utilisateur."""
    if user_id is None:
        user_id = current_user.id if current_user.is_authenticated else 1
    arbre = arbre_pour_utilisateur(db.session.get(User, user_id))
    if arbre is None:
        arbre = creer_arbre_par_defaut(db.session.get(User, user_id))
        db.session.flush()
    arbre_id = arbre.id

    from gedcom.parser import Parser
    from gedcom.element.individual import IndividualElement
    from gedcom.element.family import FamilyElement

    # 1. Lecture du fichier avec python-gedcom
    gedcom_parser = Parser()
    gedcom_parser.parse_file(filepath, False)
    root_elements = gedcom_parser.get_root_child_elements()

    # 2. Catalogue préalable des sources de premier niveau (0 @S... SOUR)
    sources_catalog = {}
    for element in root_elements:
        if element.get_tag() == 'SOUR':
            pointer = element.get_pointer()
            if not pointer:
                continue
            titre = ''
            reference = ''
            date_consult = ''
            notes_lines = []
            for child in element.get_child_elements():
                tag = child.get_tag()
                if tag == 'TITL':
                    titre = child.get_value() or ''
                elif tag == 'PUBL':
                    val = child.get_value() or ''
                    for sub in child.get_child_elements():
                        if sub.get_tag() == 'CONT':
                            val += '\n' + (sub.get_value() or '')
                        elif sub.get_tag() == 'CONC':
                            val += (sub.get_value() or '')
                    reference = val
                elif tag in ['REFN', 'REPO']:
                    if not reference:
                        reference = child.get_value() or ''
                elif tag == 'DATA':
                    for sub in child.get_child_elements():
                        if sub.get_tag() == 'DATE':
                            date_consult = sub.get_value() or ''
                elif tag == 'NOTE':
                    val = child.get_value() or ''
                    if val.strip():
                        notes_lines.append(val)
                    for sub in child.get_child_elements():
                        if sub.get_tag() == 'CONT':
                            notes_lines.append(sub.get_value() or '')
                        elif sub.get_tag() == 'CONC':
                            if notes_lines:
                                notes_lines[-1] += (sub.get_value() or '')
                            else:
                                notes_lines.append(sub.get_value() or '')

            final_notes = []
            for line in notes_lines:
                m = re.match(r'^[Cc]onsult[eé]\s+le\s+(.+)$', line.strip())
                if m and not date_consult:
                    date_consult = m.group(1).strip()
                elif m and date_consult:
                    pass
                else:
                    final_notes.append(line)

            sources_catalog[pointer] = {
                'titre': titre.strip() or 'Source GEDCOM',
                'reference': reference.strip() or None,
                'date_consultation': convert_gedcom_date_to_french(date_consult) if date_consult else None,
                'notes': '\n'.join(final_notes).strip() or None
            }

    # 3. Création des Personnes à partir des enregistrements INDI
    gedcom_map = {}  # pointer GEDCOM (@I1@) -> id en base
    nb_personnes = 0
    nb_sources = 0

    for element in root_elements:
        if not isinstance(element, IndividualElement):
            continue

        pointer = element.get_pointer()

        # Nom et prénom
        try:
            (prenom, nom) = element.get_name()
        except Exception:
            prenom, nom = 'Inconnu', 'Inconnu'
        prenom = (prenom or '').strip()
        nom = (nom or '').strip()

        # Si le nom de famille était sans slash dans le GEDCOM (ex. 'Jean Dupont' dans prenom)
        if not nom and prenom:
            parts = prenom.rsplit(' ', 1)
            if len(parts) == 2:
                prenom, nom = parts[0], parts[1]
            else:
                nom = prenom

        prenom = prenom or 'Inconnu'
        nom = nom or 'Inconnu'

        # Détection du nom de jeune fille via sous-balise _MARNM sous NAME
        nom_jeune_fille = None
        for child in element.get_child_elements():
            if child.get_tag() == 'NAME':
                for sub in child.get_child_elements():
                    if sub.get_tag() == '_MARNM' and sub.get_value():
                        # Le nom extrait dans /.../ est le nom de naissance
                        nom_jeune_fille = nom
                        nom = sub.get_value().strip()

        # Nettoyage des slashes résiduels
        nom = nom.replace('/', '').strip()
        prenom = prenom.replace('/', '').strip()
        if nom_jeune_fille:
            nom_jeune_fille = nom_jeune_fille.replace('/', '').strip()

        # Sexe
        try:
            sexe = element.get_gender() or ''
        except Exception:
            sexe = ''

        # Naissance
        try:
            birth_data = element.get_birth_data()
            birt_date = birth_data[0] if len(birth_data) > 0 else ''
            birt_plac = birth_data[1] if len(birth_data) > 1 else ''
        except Exception:
            birt_date, birt_plac = '', ''

        # Décès
        try:
            death_data = element.get_death_data()
            deat_date = death_data[0] if len(death_data) > 0 else ''
            deat_plac = death_data[1] if len(death_data) > 1 else ''
        except Exception:
            deat_date, deat_plac = '', ''

        birt_date_fr = convert_gedcom_date_to_french(birt_date)
        deat_date_fr = convert_gedcom_date_to_french(deat_date)
        statut_vital = 'décédé' if deat_date_fr or deat_plac else 'inconnu'

        # Profession (OCCU)
        profession = None
        for child in element.get_child_elements():
            if child.get_tag() == 'OCCU':
                profession = (child.get_value() or '').strip() or None
                break

        # Notes (NOTE avec CONT/CONC)
        notes_lines = []
        for child in element.get_child_elements():
            if child.get_tag() == 'NOTE':
                notes_lines.append(child.get_value() or '')
                for sub in child.get_child_elements():
                    if sub.get_tag() == 'CONT':
                        notes_lines.append(sub.get_value() or '')
                    elif sub.get_tag() == 'CONC':
                        if notes_lines:
                            notes_lines[-1] += (sub.get_value() or '')
                        else:
                            notes_lines.append(sub.get_value() or '')
        person_notes = '\n'.join(notes_lines).strip() or None

        p = Personne(
            user_id=user_id,
            arbre_id=arbre_id,
            nom=nom,
            prenom=prenom,
            nom_jeune_fille=nom_jeune_fille,
            sexe=sexe,
            profession=profession,
            statut_vital=statut_vital,
            confidentialite='publique',
            date_naissance=birt_date_fr,
            lieu_naissance=birt_plac,
            date_deces=deat_date_fr,
            lieu_deces=deat_plac,
            notes=person_notes
        )
        db.session.add(p)
        db.session.flush()  # Récupère p.id immédiatement
        gedcom_map[pointer] = p.id
        nb_personnes += 1

        # Sources rattachées à la personne (SOUR)
        for child in element.get_child_elements():
            if child.get_tag() == 'SOUR':
                sour_val = (child.get_value() or '').strip()
                if sour_val in sources_catalog:
                    s_data = sources_catalog[sour_val]
                    s_obj = Source(
                        user_id=user_id,
                        arbre_id=arbre_id,
                        personne_id=p.id,
                        titre=s_data['titre'],
                        reference=s_data['reference'],
                        date_consultation=s_data['date_consultation'],
                        notes=s_data['notes']
                    )
                    db.session.add(s_obj)
                    nb_sources += 1
                elif sour_val and not sour_val.startswith('@'):
                    s_obj = Source(
                        user_id=user_id,
                        arbre_id=arbre_id,
                        personne_id=p.id,
                        titre=sour_val,
                        reference=None,
                        date_consultation=None,
                        notes=None
                    )
                    db.session.add(s_obj)
                    nb_sources += 1

    # 4. Création des filiations et des unions d'après les enregistrements FAM
    nb_filiations = 0
    nb_unions = 0

    for element in root_elements:
        if not isinstance(element, FamilyElement):
            continue

        # Récupérer les conjoints
        try:
            husbands = gedcom_parser.get_family_members(element, "HUSB")
            husb_pointer = husbands[0].get_pointer() if husbands else None
        except Exception:
            husb_pointer = None

        try:
            wives = gedcom_parser.get_family_members(element, "WIFE")
            wife_pointer = wives[0].get_pointer() if wives else None
        except Exception:
            wife_pointer = None

        if not husb_pointer:
            for c in element.get_child_elements():
                if c.get_tag() == 'HUSB':
                    husb_pointer = (c.get_value() or '').strip()
                    break

        if not wife_pointer:
            for c in element.get_child_elements():
                if c.get_tag() == 'WIFE':
                    wife_pointer = (c.get_value() or '').strip()
                    break

        try:
            children = gedcom_parser.get_family_members(element, "CHIL")
        except Exception:
            children = []

        husb_db_id = gedcom_map.get(husb_pointer) if husb_pointer else None
        wife_db_id = gedcom_map.get(wife_pointer) if wife_pointer else None

        # Données du mariage et notes de l'union
        marr_date = ''
        marr_plac = ''
        fam_notes_lines = []
        for child_el in element.get_child_elements():
            if child_el.get_tag() == 'MARR':
                for marr_child in child_el.get_child_elements():
                    if marr_child.get_tag() == 'DATE':
                        marr_date = marr_child.get_value() or ''
                    elif marr_child.get_tag() == 'PLAC':
                        marr_plac = marr_child.get_value() or ''
            elif child_el.get_tag() == 'NOTE':
                fam_notes_lines.append(child_el.get_value() or '')
                for sub in child_el.get_child_elements():
                    if sub.get_tag() == 'CONT':
                        fam_notes_lines.append(sub.get_value() or '')
                    elif sub.get_tag() == 'CONC':
                        if fam_notes_lines:
                            fam_notes_lines[-1] += (sub.get_value() or '')
                        else:
                            fam_notes_lines.append(sub.get_value() or '')

        marr_date_fr = convert_gedcom_date_to_french(marr_date)
        fam_notes = '\n'.join(fam_notes_lines).strip() or None

        # Création ou récupération de l'union
        if husb_db_id or wife_db_id:
            u = get_or_create_union(
                c1_id=husb_db_id,
                c2_id=wife_db_id,
                type_union='mariage',
                date_union=marr_date_fr,
                lieu_union=marr_plac,
                user_id=user_id,
                arbre_id=arbre_id,
                notes=fam_notes
            )
            nb_unions += 1

            # Lier les enfants
            child_pointers = []
            for child_element in children:
                child_pointers.append(child_element.get_pointer())
            for c in element.get_child_elements():
                if c.get_tag() == 'CHIL':
                    c_ptr = (c.get_value() or '').strip()
                    if c_ptr and c_ptr not in child_pointers:
                        child_pointers.append(c_ptr)

            for child_ptr in child_pointers:
                child_db_id = gedcom_map.get(child_ptr)
                if child_db_id:
                    child = db.session.get(Personne, child_db_id)
                    if child:
                        child.union_parentale_id = u.id
                        nb_filiations += 1

    db.session.commit()

    return nb_personnes, nb_filiations, nb_unions, nb_sources


# --- ROUTES AUTHENTIFICATION ---

def redirection_suivante():
    """URL `next` si elle est locale (refuse //hote et \\hote), sinon l'accueil."""
    next_page = request.args.get('next', '')
    if next_page.startswith('/') and not next_page.startswith(('//', '/\\')):
        return redirect(next_page)
    return redirect(url_for('home'))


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


@app.route('/deconnexion')
@login_required
def deconnexion():
    logout_user()
    flash("Vous avez été déconnecté avec succès.", "success")
    return redirect(url_for('connexion'))


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, 'is_admin', False):
            abort(403)
        return f(*args, **kwargs)
    return decorated_function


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


# --- MOTEUR DE DÉTECTION DES CORRESPONDANCES ENTRE ARBRES ---

def strip_accents(s):
    if not s:
        return ""
    return "".join(c for c in unicodedata.normalize('NFD', str(s)) if unicodedata.category(c) != 'Mn')

def normalize_text(text):
    if not text:
        return ""
    return strip_accents(text).lower().strip()

def text_similarity(str1, str2):
    n1 = normalize_text(str1)
    n2 = normalize_text(str2)
    if not n1 and not n2:
        return 0.0
    if not n1 or not n2:
        return 0.0
    if n1 == n2:
        return 1.0
    return SequenceMatcher(None, n1, n2).ratio()

MONTHS_FR = {
    'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6,
    'juillet': 7, 'aout': 8, 'septembre': 9, 'octobre': 10, 'novembre': 11, 'decembre': 12,
    'janv': 1, 'fevr': 2, 'avr': 4, 'juil': 7, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12
}

def parse_fuzzy_date(d_str):
    if not d_str:
        return None
    s = strip_accents(str(d_str)).lower().strip()
    s = re.sub(r'\b(vers|environ|env|ca|circa|avant|apres|autour|de|le|du|en|approx|\?)\b', ' ', s)
    s = s.replace('?', '').strip()

    # 1. YYYY-MM-DD
    m = re.search(r'\b(1\d{3}|20\d{2})[-/.](0?[1-9]|1[0-2])[-/.](0?[1-9]|[12]\d|3[01])\b', s)
    if m:
        return {'year': int(m.group(1)), 'month': int(m.group(2)), 'day': int(m.group(3)), 'precision': 'exact'}

    # 2. DD/MM/YYYY
    m = re.search(r'\b(0?[1-9]|[12]\d|3[01])[-/.](0?[1-9]|1[0-2])[-/.](1\d{3}|20\d{2})\b', s)
    if m:
        return {'year': int(m.group(3)), 'month': int(m.group(2)), 'day': int(m.group(1)), 'precision': 'exact'}

    # 3. DD <mois> YYYY
    m = re.search(r'\b(0?[1-9]|[12]\d|3[01])(?:er)?\s+([a-z]+)\s+(1\d{3}|20\d{2})\b', s)
    if m and m.group(2) in MONTHS_FR:
        return {'year': int(m.group(3)), 'month': MONTHS_FR[m.group(2)], 'day': int(m.group(1)), 'precision': 'exact'}

    # 4. <mois> YYYY
    m = re.search(r'\b([a-z]+)\s+(1\d{3}|20\d{2})\b', s)
    if m and m.group(1) in MONTHS_FR:
        return {'year': int(m.group(2)), 'month': MONTHS_FR[m.group(1)], 'day': None, 'precision': 'month'}

    # 5. MM/YYYY
    m = re.search(r'\b(0?[1-9]|1[0-2])[-/.](1\d{3}|20\d{2})\b', s)
    if m:
        return {'year': int(m.group(2)), 'month': int(m.group(1)), 'day': None, 'precision': 'month'}

    # 6. YYYY
    m = re.search(r'\b(1\d{3}|20\d{2})\b', s)
    if m:
        return {'year': int(m.group(1)), 'month': None, 'day': None, 'precision': 'year'}

    return None

def extract_year(date_str):
    parsed = parse_fuzzy_date(date_str)
    return parsed['year'] if parsed else None

def dates_match(d1, d2):
    if not d1 and not d2:
        return True, "non renseigné", None
    if not d1 or not d2:
        return False, "partiel", ("other" if d2 else "my")
    p1 = parse_fuzzy_date(d1)
    p2 = parse_fuzzy_date(d2)
    if not p1 or not p2:
        if normalize_text(d1) == normalize_text(d2):
            return True, "concorde", None
        return False, "diffère", None

    dy = abs(p1['year'] - p2['year'])
    if dy == 0:
        if p1['precision'] == 'exact' and p2['precision'] == 'exact':
            if p1['month'] == p2['month'] and p1['day'] == p2['day']:
                return True, "concorde", None
            else:
                return False, "diffère", None
        if p1['month'] and p2['month']:
            if p1['month'] == p2['month']:
                plus_precis = 'my' if (p1['day'] and not p2['day']) else ('other' if (p2['day'] and not p1['day']) else None)
                return True, "concorde", plus_precis
            else:
                return False, "diffère", None
        plus_precis = 'my' if (p1['precision'] != 'year' and p2['precision'] == 'year') else ('other' if (p2['precision'] != 'year' and p1['precision'] == 'year') else None)
        return True, "concorde", plus_precis
    elif dy in (1, 2):
        return True, "proche", None
    else:
        return False, "diffère", None

def normalize_place(p):
    if not p:
        return ""
    p = re.sub(r'\(.*?\)', '', str(p))
    p = p.split(',')[0].split(';')[0]
    p = re.sub(r'\b\d+(?:er|e|eme|ème)?\b', '', p, flags=re.IGNORECASE)
    p = strip_accents(p).lower().strip()
    p = re.sub(r'[^\w\s-]', ' ', p)
    return ' '.join(p.split())

def places_match(l1, l2):
    if not l1 and not l2:
        return True, "non renseigné", None
    if not l1 or not l2:
        return False, "partiel", ("other" if l2 else "my")
    n1 = normalize_place(l1)
    n2 = normalize_place(l2)
    if n1 == n2 and n1 != "":
        plus_precis = None
        if len(l1) > len(l2) + 2:
            plus_precis = "my"
        elif len(l2) > len(l1) + 2:
            plus_precis = "other"
        return True, "concorde", plus_precis
    sim = text_similarity(n1, n2)
    if sim >= 0.80:
        return True, "similaire", None
    return False, "diffère", None

def normalize_prenom(p):
    if not p:
        return ""
    s = strip_accents(str(p)).lower()
    s = re.sub(r'[^a-z0-9]', ' ', s)
    return ' '.join(s.split())

def compare_prenoms(p1, p2):
    n1 = normalize_prenom(p1)
    n2 = normalize_prenom(p2)
    if not n1 and not n2:
        return 0.0, True, False
    if not n1 or not n2:
        return 0.0, False, False
    if n1 == n2:
        return 1.0, True, False
    t1 = n1.split()
    t2 = n2.split()
    s1 = set(t1)
    s2 = set(t2)
    ratio_full = SequenceMatcher(None, n1, n2).ratio()
    if s1 == s2:
        return 1.0, True, False
    if s1.issubset(s2) or s2.issubset(s1):
        overlap = len(s1 & s2) / max(len(s1), len(s2))
        sim = max(ratio_full, 0.70 + 0.20 * overlap)
        return sim, True, False
    max_token_sim = 0.0
    for w1 in s1:
        for w2 in s2:
            max_token_sim = max(max_token_sim, SequenceMatcher(None, w1, w2).ratio())
    sim = max(ratio_full, max_token_sim if len(s1) == 1 and len(s2) == 1 else ratio_full)
    incompatible = (sim < 0.55 and max_token_sim < 0.65)
    match = (sim >= 0.75)
    return sim, match, incompatible

def compare_persons(p1, p2):
    nom_cands_1 = [p1.nom] + ([p1.nom_jeune_fille] if p1.nom_jeune_fille else [])
    nom_cands_2 = [p2.nom] + ([p2.nom_jeune_fille] if p2.nom_jeune_fille else [])
    sim_nom = max(text_similarity(n1, n2) for n1 in nom_cands_1 for n2 in nom_cands_2)
    sim_prenom, prenom_match, prenom_incompatible = compare_prenoms(p1.prenom, p2.prenom)

    if (sim_nom < 0.50 and sim_prenom < 0.50) or (sim_nom < 0.30 or sim_prenom < 0.20):
        return None

    nom_match = sim_nom >= 0.85
    sexe_divergent = bool(p1.sexe and p2.sexe and p1.sexe != p2.sexe)

    date_naiss_match, date_naiss_status, date_naiss_precis = dates_match(p1.date_naissance, p2.date_naissance)
    lieu_naiss_match, lieu_naiss_status, lieu_naiss_precis = places_match(p1.lieu_naissance, p2.lieu_naissance)

    date_deces_match, date_deces_status, date_deces_precis = dates_match(p1.date_deces, p2.date_deces)
    lieu_deces_match, lieu_deces_status, lieu_deces_precis = places_match(p1.lieu_deces, p2.lieu_deces)

    pere1_name = f"{p1.pere.prenom} {p1.pere.nom}" if p1.pere else ""
    pere2_name = f"{p2.pere.prenom} {p2.pere.nom}" if p2.pere else ""
    pere_match = bool(pere1_name and pere2_name and text_similarity(pere1_name, pere2_name) >= 0.75)

    mere1_name = f"{p1.mere.prenom} {p1.mere.nom}" if p1.mere else ""
    mere2_name = f"{p2.mere.prenom} {p2.mere.nom}" if p2.mere else ""
    mere_match = bool(mere1_name and mere2_name and text_similarity(mere1_name, mere2_name) >= 0.75)

    # Détection de fratrie possible (parents identiques mais prénoms différents)
    is_potential_sibling = bool((pere_match or mere_match) and sim_nom >= 0.75 and prenom_incompatible)

    # Calcul du score d'identité propre
    score = (sim_nom * 30) + (sim_prenom * 25)

    if p1.sexe and p2.sexe and p1.sexe == p2.sexe:
        score += 5

    # Naissance
    if date_naiss_match and date_naiss_status in ["concorde", "identique"]:
        score += 15
    elif date_naiss_status == "proche":
        score += 10
    elif date_naiss_status == "diffère":
        score -= 15

    if lieu_naiss_match and lieu_naiss_status in ["concorde", "similaire"]:
        score += 10
    elif lieu_naiss_status == "diffère":
        score -= 10

    # Décès
    if date_deces_match and date_deces_status in ["concorde", "identique"]:
        score += 10
    elif date_deces_status == "proche":
        score += 6
    elif date_deces_status == "diffère":
        score -= 10

    if lieu_deces_match and lieu_deces_status in ["concorde", "similaire"]:
        score += 5
    elif lieu_deces_status == "diffère":
        score -= 5

    # Les parents ne comptent que si l'identité propre est déjà au moins partiellement concordante
    identity_concordant = (sim_prenom >= 0.65 or (prenom_match and sim_nom >= 0.75)) and not prenom_incompatible
    if identity_concordant:
        if pere_match:
            score += 10
        elif pere1_name and pere2_name and not pere_match:
            score -= 10
        if mere_match:
            score += 10
        elif mere1_name and mere2_name and not mere_match:
            score -= 10

    # Plafonnements de sécurité (Défaut 2)
    birth_diverges = (date_naiss_status == "diffère" or lieu_naiss_status == "diffère")
    if sexe_divergent:
        score = min(score, 38)
    elif prenom_incompatible and birth_diverges:
        score = min(score, 38)
    elif prenom_incompatible:
        score = min(score, 45)

    # Vérification des valeurs rejetées enregistrées pour p1
    rejetees = ValeurRejetee.query.filter_by(personne_id=p1.id).all()
    conflits_rejet = []
    penalite_rejet = 0

    FIELD_LABELS = {
        'prenom': 'Prénom',
        'nom': 'Nom',
        'nom_jeune_fille': 'Nom de jeune fille',
        'surnom': 'Surnom',
        'profession': 'Profession',
        'date_naissance': 'Date de naissance',
        'lieu_naissance': 'Lieu de naissance',
        'date_deces': 'Date de décès',
        'lieu_deces': 'Lieu de décès'
    }

    for r in rejetees:
        val_other = getattr(p2, r.champ, None)
        if val_other:
            if text_similarity(str(val_other), r.valeur_rejetee) >= 0.75:
                penalite_rejet += 30
                lbl = FIELD_LABELS.get(r.champ, r.champ)
                conflits_rejet.append(f"{lbl} : « {r.valeur_rejetee} »")

    score = max(0, min(100, round(score - penalite_rejet)))

    if score < 35 and not conflits_rejet:
        return None

    if score >= 80:
        confiance_label = "Très probable"
        confiance_code = "vert"
        confiance_badge_class = "badge-vert badge-fort"
    elif score >= 55:
        confiance_label = "Incertain"
        confiance_code = "orange"
        confiance_badge_class = "badge-orange badge-moyen"
    else:
        confiance_label = "Peu probable (Valeur rejetée)" if conflits_rejet else "Peu probable"
        confiance_code = "rouge"
        confiance_badge_class = "badge-rouge badge-faible"

    # Construction du dictionnaire détaillé pour chaque champ (pour vue détaillée & divergences)
    field_info = {
        'prenom': {
            'is_conforme': prenom_match,
            'status': 'concorde' if prenom_match else ('partiel' if (not p1.prenom or not p2.prenom) else 'diffère'),
            'plus_precis': 'other' if (p2.prenom and p1.prenom and len(p2.prenom) > len(p1.prenom) + 2 and p1.prenom.lower() in p2.prenom.lower()) else None,
            'show_actions': bool(p2.prenom and not prenom_match)
        },
        'nom': {
            'is_conforme': nom_match,
            'status': 'concorde' if nom_match else ('partiel' if (not p1.nom or not p2.nom) else 'diffère'),
            'plus_precis': None,
            'show_actions': bool(p2.nom and not nom_match)
        },
        'nom_jeune_fille': {
            'is_conforme': bool(not p1.nom_jeune_fille and not p2.nom_jeune_fille) or bool(p1.nom_jeune_fille and p2.nom_jeune_fille and text_similarity(p1.nom_jeune_fille, p2.nom_jeune_fille) >= 0.85),
            'status': 'concorde' if (p1.nom_jeune_fille and p2.nom_jeune_fille and text_similarity(p1.nom_jeune_fille, p2.nom_jeune_fille) >= 0.85) else ('non renseigné' if not p1.nom_jeune_fille and not p2.nom_jeune_fille else 'partiel'),
            'plus_precis': 'other' if (p2.nom_jeune_fille and not p1.nom_jeune_fille) else None,
            'show_actions': bool(p2.nom_jeune_fille and (not p1.nom_jeune_fille or text_similarity(p1.nom_jeune_fille, p2.nom_jeune_fille) < 0.85))
        },
        'sexe': {
            'is_conforme': not sexe_divergent,
            'status': 'diffère' if sexe_divergent else ('concorde' if (p1.sexe and p2.sexe) else 'partiel'),
            'plus_precis': None,
            'show_actions': bool(p2.sexe and (sexe_divergent or not p1.sexe))
        },
        'date_naissance': {
            'is_conforme': (date_naiss_status in ['concorde', 'identique', 'non renseigné']),
            'status': date_naiss_status,
            'plus_precis': date_naiss_precis,
            'show_actions': bool(p2.date_naissance and date_naiss_status not in ['concorde', 'identique'])
        },
        'lieu_naissance': {
            'is_conforme': (lieu_naiss_status in ['concorde', 'similaire', 'non renseigné']),
            'status': lieu_naiss_status,
            'plus_precis': lieu_naiss_precis,
            'show_actions': bool(p2.lieu_naissance and lieu_naiss_status not in ['concorde', 'similaire'])
        },
        'date_deces': {
            'is_conforme': (date_deces_status in ['concorde', 'identique', 'non renseigné']),
            'status': date_deces_status,
            'plus_precis': date_deces_precis,
            'show_actions': bool(p2.date_deces and date_deces_status not in ['concorde', 'identique'])
        },
        'lieu_deces': {
            'is_conforme': (lieu_deces_status in ['concorde', 'similaire', 'non renseigné']),
            'status': lieu_deces_status,
            'plus_precis': lieu_deces_precis,
            'show_actions': bool(p2.lieu_deces and lieu_deces_status not in ['concorde', 'similaire'])
        },
        'profession': {
            'is_conforme': bool(not p1.profession and not p2.profession) or bool(p1.profession and p2.profession and text_similarity(p1.profession, p2.profession) >= 0.80),
            'status': 'concorde' if (p1.profession and p2.profession and text_similarity(p1.profession, p2.profession) >= 0.80) else ('non renseigné' if not p1.profession and not p2.profession else 'partiel'),
            'plus_precis': 'other' if (p2.profession and not p1.profession) else None,
            'show_actions': bool(p2.profession and (not p1.profession or text_similarity(p1.profession, p2.profession) < 0.80))
        },
        'pere': {
            'is_conforme': pere_match or (not p1.pere and not p2.pere),
            'status': 'concorde' if pere_match else ('non renseigné' if not p1.pere and not p2.pere else 'diffère'),
            'plus_precis': None,
            'show_actions': bool(p2.pere and not p1.pere)
        },
        'mere': {
            'is_conforme': mere_match or (not p1.mere and not p2.mere),
            'status': 'concorde' if mere_match else ('non renseigné' if not p1.mere and not p2.mere else 'diffère'),
            'plus_precis': None,
            'show_actions': bool(p2.mere and not p1.mere)
        }
    }

    # Liste des vraies divergences uniquement
    differences = []
    if not field_info['nom']['is_conforme'] and p1.nom and p2.nom:
        differences.append(f"Nom : « {p1.nom} » ≠ « {p2.nom} »")
    if not field_info['prenom']['is_conforme'] and p1.prenom and p2.prenom:
        differences.append(f"Prénom : « {p1.prenom} » ≠ « {p2.prenom} »")
    if sexe_divergent:
        differences.append(f"Sexe opposé : « {p1.sexe} » ≠ « {p2.sexe} »")
    if p1.date_naissance and p2.date_naissance and not field_info['date_naissance']['is_conforme']:
        differences.append(f"Date de naissance : « {p1.date_naissance} » ≠ « {p2.date_naissance} »")
    elif (p1.date_naissance and not p2.date_naissance) or (p2.date_naissance and not p1.date_naissance):
        differences.append(f"Date de naissance renseignée sur une seule fiche : {p1.date_naissance or p2.date_naissance}")
    if p1.lieu_naissance and p2.lieu_naissance and not field_info['lieu_naissance']['is_conforme']:
        differences.append(f"Lieu de naissance : « {p1.lieu_naissance} » ≠ « {p2.lieu_naissance} »")
    if p1.date_deces and p2.date_deces and not field_info['date_deces']['is_conforme']:
        differences.append(f"Date de décès : « {p1.date_deces} » ≠ « {p2.date_deces} »")
    if p1.lieu_deces and p2.lieu_deces and not field_info['lieu_deces']['is_conforme']:
        differences.append(f"Lieu de décès : « {p1.lieu_deces} » ≠ « {p2.lieu_deces} »")
    if pere1_name and pere2_name and not pere_match:
        differences.append(f"Père : « {pere1_name} » ≠ « {pere2_name} »")
    if mere1_name and mere2_name and not mere_match:
        differences.append(f"Mère : « {mere1_name} » ≠ « {mere2_name} »")
    if is_potential_sibling:
        differences.append("Même fratrie possible (parents concordants mais prénoms différents)")

    return {
        'my_person': p1,
        'other_person': p2,
        'other_owner': p2.user.nom_affichage if p2.user else "Utilisateur anonyme",
        'score': score,
        'confiance_label': confiance_label,
        'confiance_code': confiance_code,
        'confiance_badge_class': confiance_badge_class,
        'is_potential_sibling': is_potential_sibling,
        'has_rejected_clash': len(conflits_rejet) > 0,
        'rejected_clashes': conflits_rejet,
        'valeurs_rejetees_p1': rejetees,
        'differences': differences,
        'field_info': field_info,
        'matches': {
            'nom': field_info['nom']['is_conforme'],
            'prenom': field_info['prenom']['is_conforme'],
            'date_naissance': field_info['date_naissance']['is_conforme'],
            'lieu_naissance': field_info['lieu_naissance']['is_conforme'],
            'date_deces': field_info['date_deces']['is_conforme'],
            'lieu_deces': field_info['lieu_deces']['is_conforme'],
            'pere': pere_match,
            'mere': mere_match,
        },
        'details': {
            'pere1': pere1_name or "Non renseigné",
            'pere2': pere2_name or "Non renseigné",
            'mere1': mere1_name or "Non renseigné",
            'mere2': mere2_name or "Non renseigné",
        }
    }

def find_tree_matches(user):
    arbre = arbre_pour_utilisateur(user)
    if not arbre or not arbre.proprietaire.partage_correspondances:
        return []

    autres_arbres = Arbre.query.join(User, Arbre.proprietaire_id == User.id).filter(
        Arbre.id != arbre.id,
        User.partage_correspondances == True,
    ).all()
    if not autres_arbres:
        return []

    my_persons = Personne.query.filter_by(arbre_id=arbre.id).all()
    other_persons = Personne.query.filter(Personne.arbre_id.in_([a.id for a in autres_arbres])).all()

    statuts_saved = {
        (s.my_person_id, s.other_person_id): s.statut
        for s in CorrespondanceStatut.query.filter_by(arbre_id=arbre.id).all()
    }

    matches = []
    for p1 in my_persons:
        for p2 in other_persons:
            match_res = compare_persons(p1, p2)
            if match_res:
                match_res['statut'] = statuts_saved.get((p1.id, p2.id), 'nouveau')
                matches.append(match_res)

    matches.sort(key=lambda x: x['score'], reverse=True)
    return matches


@app.route('/correspondances')
@login_required
def correspondances():
    matches = find_tree_matches(current_user)
    nouveaux_matches = [m for m in matches if m['statut'] == 'nouveau']
    anciens_matches = [m for m in matches if m['statut'] != 'nouveau']
    return render_template('correspondances.html', nouveaux_matches=nouveaux_matches, anciens_matches=anciens_matches, total_matches=len(matches))


@app.route('/correspondance/<int:my_person_id>/<int:other_person_id>')
@login_required
def correspondance_detail(my_person_id, other_person_id):
    my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre_courant().id).first_or_404()
    other_person = Personne.query.get_or_404(other_person_id)

    if other_person.arbre_id == arbre_courant().id or not other_person.arbre.proprietaire.partage_correspondances:
        flash("Cet arbre ne participe pas au partage des correspondances.", "danger")
        return redirect(url_for('correspondances'))

    match_res = compare_persons(my_person, other_person)
    if not match_res:
        flash("Correspondance introuvable ou trop éloignée.", "warning")
        return redirect(url_for('correspondances'))

    statut_record = CorrespondanceStatut.query.filter_by(
        arbre_id=arbre_courant().id,
        my_person_id=my_person.id,
        other_person_id=other_person.id
    ).first()

    match_res['statut'] = statut_record.statut if statut_record else 'nouveau'
    return render_template('correspondance_detail.html', m=match_res)


@app.route('/correspondance/statut', methods=['POST'])
@login_required
def changer_statut_correspondance():
    my_person_id = request.form.get('my_person_id', type=int)
    other_person_id = request.form.get('other_person_id', type=int)
    statut = request.form.get('statut', '').strip()

    if not my_person_id or not other_person_id or statut not in ['nouveau', 'confirme', 'decline']:
        flash("Mise à jour de statut invalide.", "danger")
        return redirect(url_for('correspondances'))

    my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre_courant().id).first_or_404()

    record = CorrespondanceStatut.query.filter_by(
        arbre_id=arbre_courant().id,
        my_person_id=my_person_id,
        other_person_id=other_person_id
    ).first()

    if not record:
        record = CorrespondanceStatut(
            user_id=current_user.id,
            arbre_id=arbre_courant().id,
            my_person_id=my_person_id,
            other_person_id=other_person_id,
            statut=statut
        )
        db.session.add(record)
    else:
        record.statut = statut

    db.session.commit()

    statut_labels = {'nouveau': 'Nouveau', 'confirme': 'Confirmée', 'decline': 'Déclinée'}
    flash(f"La correspondance a été marquée comme '{statut_labels.get(statut, statut)}'.", "success")

    redirect_to_detail = request.form.get('redirect_to_detail')
    if redirect_to_detail:
        return redirect(url_for('correspondance_detail', my_person_id=my_person_id, other_person_id=other_person_id))

    return redirect(url_for('correspondances'))


@app.route('/correspondance/copier-champ', methods=['POST'])
@login_required
def copier_champ_correspondance():
    my_person_id = request.form.get('my_person_id', type=int)
    other_person_id = request.form.get('other_person_id', type=int)
    field_name = request.form.get('field_name', '').strip()

    ALLOWED_FIELDS = {
        'prenom': 'Prénom(s)',
        'nom': 'Nom de famille',
        'nom_jeune_fille': 'Nom de jeune fille',
        'surnom': 'Surnom',
        'profession': 'Profession',
        'date_naissance': 'Date de naissance',
        'lieu_naissance': 'Lieu de naissance',
        'date_deces': 'Date de décès',
        'lieu_deces': 'Lieu de décès',
        'notes': 'Notes'
    }

    if not my_person_id or not other_person_id or field_name not in ALLOWED_FIELDS:
        flash("Demande de copie invalide.", "danger")
        return redirect(url_for('correspondances'))

    my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre_courant().id).first()
    if not my_person:
        flash("Personne non trouvée dans votre arbre.", "danger")
        return redirect(url_for('correspondances'))

    other_person = Personne.query.get(other_person_id)
    if not other_person or other_person.arbre_id == arbre_courant().id or not other_person.arbre or not other_person.arbre.proprietaire.partage_correspondances:
        flash("Accès non autorisé aux données de l'autre arbre.", "danger")
        return redirect(url_for('correspondances'))

    new_value = getattr(other_person, field_name)
    if new_value is None or new_value == '':
        flash("Le champ cible est vide.", "warning")
        return redirect(url_for('correspondances'))

    setattr(my_person, field_name, new_value)
    my_person.modifie_par_id = current_user.id
    my_person.date_modification = datetime.utcnow()
    db.session.commit()

    field_label = ALLOWED_FIELDS[field_name]
    flash(f"✅ Le champ '{field_label}' (valeur : \"{new_value}\") a été copié vers {my_person.prenom} {my_person.nom} dans votre arbre.", "success")
    return redirect(url_for('correspondance_detail', my_person_id=my_person.id, other_person_id=other_person.id))


@app.route('/correspondance/copier-parent', methods=['POST'])
@login_required
def copier_parent_correspondance():
    my_person_id = request.form.get('my_person_id', type=int)
    target_parent_id = request.form.get('target_parent_id', type=int)
    role = request.form.get('role', '').strip()

    if not my_person_id or not target_parent_id or role not in ['pere', 'mere']:
        flash("Demande d'ajout de parent invalide.", "danger")
        return redirect(url_for('correspondances'))

    my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre_courant().id).first()
    if not my_person:
        flash("Personne non trouvée dans votre arbre.", "danger")
        return redirect(url_for('correspondances'))

    target_parent = Personne.query.get(target_parent_id)
    if not target_parent or target_parent.arbre_id == arbre_courant().id or not target_parent.arbre or not target_parent.arbre.proprietaire.partage_correspondances:
        flash("Accès non autorisé aux données de l'autre arbre.", "danger")
        return redirect(url_for('correspondances'))

    new_parent = Personne(
        user_id=current_user.id,
        nom=target_parent.nom,
        prenom=target_parent.prenom,
        nom_jeune_fille=target_parent.nom_jeune_fille,
        surnom=target_parent.surnom,
        profession=target_parent.profession,
        sexe=target_parent.sexe or ('M' if role == 'pere' else 'F'),
        statut_vital=target_parent.statut_vital or 'inconnu',
        confidentialite='publique',
        date_naissance=target_parent.date_naissance,
        lieu_naissance=target_parent.lieu_naissance,
        date_deces=target_parent.date_deces,
        lieu_deces=target_parent.lieu_deces,
        notes=target_parent.notes
    )
    db.session.add(new_parent)
    db.session.flush()

    existing_union = my_person.union_parentale
    if existing_union:
        if role == 'pere':
            if not existing_union.conjoint1_id:
                existing_union.conjoint1_id = new_parent.id
            elif not existing_union.conjoint2_id:
                existing_union.conjoint2_id = new_parent.id
            else:
                existing_union.conjoint1_id = new_parent.id
        elif role == 'mere':
            if not existing_union.conjoint2_id:
                existing_union.conjoint2_id = new_parent.id
            elif not existing_union.conjoint1_id:
                existing_union.conjoint1_id = new_parent.id
            else:
                existing_union.conjoint2_id = new_parent.id
    else:
        c1_id = new_parent.id if role == 'pere' else None
        c2_id = new_parent.id if role == 'mere' else None

        new_union = Union(
            user_id=current_user.id,
            conjoint1_id=c1_id or c2_id,
            conjoint2_id=c2_id if c1_id else None,
            type_union='mariage'
        )
        db.session.add(new_union)
        db.session.flush()
        my_person.union_parentale_id = new_union.id

    db.session.commit()

    role_str = "père" if role == 'pere' else "mère"
    flash(f"✅ Le profil de {new_parent.prenom} {new_parent.nom} a été créé dans votre arbre et rattaché comme {role_str} de {my_person.prenom} {my_person.nom} !", "success")
    return redirect(url_for('correspondances'))


@app.route('/correspondance/rejeter-valeur', methods=['POST'])
@login_required
def rejeter_valeur_correspondance():
    my_person_id = request.form.get('my_person_id', type=int)
    other_person_id = request.form.get('other_person_id', type=int)
    field_name = request.form.get('field_name', '').strip()
    rejected_value = request.form.get('rejected_value', '').strip()

    FIELD_LABELS = {
        'prenom': 'Prénom',
        'nom': 'Nom',
        'nom_jeune_fille': 'Nom de jeune fille',
        'surnom': 'Surnom',
        'profession': 'Profession',
        'date_naissance': 'Date de naissance',
        'lieu_naissance': 'Lieu de naissance',
        'date_deces': 'Date de décès',
        'lieu_deces': 'Lieu de décès'
    }

    if not my_person_id or not field_name or not rejected_value or field_name not in FIELD_LABELS:
        flash("Demande de rejet de valeur invalide.", "danger")
        return redirect(url_for('correspondances'))

    my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre_courant().id).first_or_404()

    existing = ValeurRejetee.query.filter_by(
        user_id=current_user.id,
        personne_id=my_person_id,
        champ=field_name,
        valeur_rejetee=rejected_value
    ).first()

    if not existing:
        new_rej = ValeurRejetee(
            user_id=current_user.id,
            personne_id=my_person_id,
            champ=field_name,
            valeur_rejetee=rejected_value
        )
        db.session.add(new_rej)
        db.session.commit()
        flash(f"🚫 La valeur \"{rejected_value}\" ({FIELD_LABELS[field_name]}) a été enregistrée comme REJETÉE pour {my_person.prenom} {my_person.nom}. Les futurs matches proposant cette valeur seront pénalisés.", "success")
    else:
        flash(f"La valeur \"{rejected_value}\" était déjà enregistrée comme rejetée.", "info")

    if other_person_id:
        return redirect(url_for('correspondance_detail', my_person_id=my_person_id, other_person_id=other_person_id))

    return redirect(url_for('correspondances'))


@app.route('/valeur-rejetee/supprimer/<int:id>', methods=['POST'])
@login_required
def supprimer_valeur_rejetee(id):
    rejet = ValeurRejetee.query.filter_by(id=id, user_id=current_user.id).first_or_404()
    p_id = rejet.personne_id
    val = rejet.valeur_rejetee
    db.session.delete(rejet)
    db.session.commit()
    flash(f"Le rejet de la valeur \"{val}\" a été annulé.", "success")
    return redirect(request.referrer or url_for('fiche_personne', id=p_id))


# --- MOTEUR DE DÉTECTION ET FUSION DES DOUBLONS INTERNES ---

def find_internal_duplicates(user):
    my_persons = Personne.query.filter_by(arbre_id=arbre_pour_utilisateur(user).id).order_by(Personne.id).all()
    if len(my_persons) < 2:
        return []

    duplicates = []
    n = len(my_persons)
    for i in range(n):
        for j in range(i + 1, n):
            p1 = my_persons[i]
            p2 = my_persons[j]
            match_res = compare_persons(p1, p2)
            if match_res:
                duplicates.append(match_res)

    duplicates.sort(key=lambda x: x['score'], reverse=True)
    return duplicates


@app.route('/doublons')
@login_required
def liste_doublons():
    duplicates = find_internal_duplicates(current_user)
    return render_template('doublons.html', duplicates=duplicates)


@app.route('/doublon/fusionner', methods=['GET', 'POST'])
@login_required
def fusionner_doublon():
    p1_id = request.args.get('p1_id', type=int) or request.form.get('p1_id', type=int)
    p2_id = request.args.get('p2_id', type=int) or request.form.get('p2_id', type=int)

    if not p1_id or not p2_id or p1_id == p2_id:
        flash("Sélection de doublons invalide.", "danger")
        return redirect(url_for('liste_doublons'))

    p1 = Personne.query.filter_by(id=p1_id, arbre_id=arbre_courant().id).first_or_404()
    p2 = Personne.query.filter_by(id=p2_id, arbre_id=arbre_courant().id).first_or_404()

    match_info = compare_persons(p1, p2)
    if not match_info:
        match_info = {
            'score': 25,
            'confiance_code': 'rouge',
            'confiance_label': 'Peu probable',
            'confiance_badge_class': 'badge-rouge badge-faible',
            'differences': ["Faible similarité générale entre les fiches."],
            'matches': {}
        }

    if request.method == 'POST':
        # Confirmation explicite obligatoire si niveau Orange ou Rouge
        if match_info['confiance_code'] in ['orange', 'rouge'] and not request.form.get('confirm_differences'):
            flash("⚠️ Veuillez cocher la case attestant que vous avez vérifié les points qui diffèrent avant de valider la fusion.", "warning")
            return render_template('fusion_form.html', p1=p1, p2=p2, match_info=match_info)

        keep_id = request.form.get('keep_id', type=int)
        keep_p = p1 if keep_id == p1.id else p2
        remove_p = p2 if keep_p == p1 else p1

        # 1. Sauvegarde du snapshot pour possibilité d'annulation future (30 jours)
        sources_p2 = Source.query.filter_by(personne_id=remove_p.id).all()
        unions_p2 = Union.query.filter((Union.conjoint1_id == remove_p.id) | (Union.conjoint2_id == remove_p.id)).all()

        snapshot_data = {
            'keep_person': serialize_personne(keep_p),
            'remove_person': serialize_personne(remove_p),
            'transferred_source_ids': [s.id for s in sources_p2],
            'unions_remove': [
                {
                    'id': u.id,
                    'conjoint1_id': u.conjoint1_id,
                    'conjoint2_id': u.conjoint2_id,
                    'type_union': u.type_union,
                    'date_union': u.date_union,
                    'lieu_union': u.lieu_union,
                    'role': 'conjoint1' if u.conjoint1_id == remove_p.id else 'conjoint2'
                }
                for u in unions_p2
            ],
            'score': match_info['score'],
            'confiance_code': match_info['confiance_code'],
            'confiance_label': match_info['confiance_label']
        }

        fusion_hist = FusionHistorique(
            user_id=current_user.id,
            arbre_id=arbre_courant().id,
            keep_personne_id=keep_p.id,
            keep_nom=f"{keep_p.prenom} {keep_p.nom}",
            remove_nom=f"{remove_p.prenom} {remove_p.nom}",
            score=match_info['score'],
            confiance_code=match_info['confiance_code'],
            snapshot_json=json.dumps(snapshot_data, ensure_ascii=False)
        )
        db.session.add(fusion_hist)

        # 2. Application des choix de l'utilisateur sur les champs
        fields = ['nom', 'prenom', 'nom_jeune_fille', 'surnom', 'profession', 'sexe',
                  'statut_vital', 'confidentialite', 'date_naissance', 'lieu_naissance',
                  'date_deces', 'lieu_deces', 'notes']

        for f in fields:
            val_choice = request.form.get(f"field_{f}")
            if val_choice is not None:
                setattr(keep_p, f, val_choice)

        # 3. Transférer les unions de remove_p vers keep_p
        for u in unions_p2:
            if u.conjoint1_id == remove_p.id:
                u.conjoint1_id = keep_p.id
            if u.conjoint2_id == remove_p.id:
                u.conjoint2_id = keep_p.id

        # 4. Transférer la filiation des enfants de remove_p vers l'union de keep_p si nécessaire
        if remove_p.union_parentale_id and not keep_p.union_parentale_id:
            keep_p.union_parentale_id = remove_p.union_parentale_id

        # 5. Transférer les sources de remove_p vers keep_p
        for s in sources_p2:
            s.personne_id = keep_p.id

        db.session.flush()

        # 6. Nettoyer les éventuelles unions en doublon créées après transfert
        cleanup_duplicate_unions()

        keep_p.modifie_par_id = current_user.id
        keep_p.date_modification = datetime.utcnow()

        # 7. Supprimer la personne doublon
        db.session.delete(remove_p)
        db.session.commit()

        flash(f"✅ La personne {keep_p.prenom} {keep_p.nom} a été fusionnée avec succès ! Vous pouvez annuler cette opération pendant 30 jours dans l'historique des fusions.", "success")
        return redirect(url_for('fiche_personne', id=keep_p.id))

    return render_template('fusion_form.html', p1=p1, p2=p2, match_info=match_info)


@app.route('/fusions-recentes')
@login_required
def fusions_recentes():
    fusions = FusionHistorique.query.filter_by(arbre_id=arbre_courant().id).order_by(FusionHistorique.created_at.desc()).all()
    return render_template('fusions_recentes.html', fusions=fusions)


@app.route('/fusion/<int:id>/annuler', methods=['POST'])
@login_required
def annuler_fusion(id):
    fusion = FusionHistorique.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()

    if fusion.statut == 'annulee':
        flash("Cette fusion a déjà été annulée.", "info")
        return redirect(url_for('fusions_recentes'))

    if not fusion.est_annulable:
        flash("Le délai d'annulation de 30 jours pour cette fusion est expiré.", "warning")
        return redirect(url_for('fusions_recentes'))

    try:
        snapshot = json.loads(fusion.snapshot_json)
        remove_data = snapshot['remove_person']
        keep_data = snapshot['keep_person']

        fields_to_copy = ['nom', 'prenom', 'nom_jeune_fille', 'surnom', 'profession', 'sexe',
                          'statut_vital', 'confidentialite', 'date_naissance', 'lieu_naissance',
                          'date_deces', 'lieu_deces', 'notes', 'photo', 'union_parentale_id']

        remove_id = remove_data.get('id')
        existing = Personne.query.get(remove_id) if remove_id else None

        if existing:
            restored_p = Personne(user_id=current_user.id)
            for f in fields_to_copy:
                if f in remove_data:
                    setattr(restored_p, f, remove_data[f])
        else:
            restored_p = Personne(id=remove_id, user_id=current_user.id)
            for f in fields_to_copy:
                if f in remove_data:
                    setattr(restored_p, f, remove_data[f])

        restored_p.modifie_par_id = current_user.id
        restored_p.date_modification = datetime.utcnow()
        db.session.add(restored_p)
        db.session.flush()

        # Rétablir les valeurs de keep_p
        keep_p = Personne.query.filter_by(id=keep_data['id'], arbre_id=arbre_courant().id).first()
        if keep_p:
            for f in fields_to_copy:
                if f in keep_data:
                    setattr(keep_p, f, keep_data[f])
            keep_p.modifie_par_id = current_user.id
            keep_p.date_modification = datetime.utcnow()

        # Rétablir les sources rattachées à remove_p
        for s_id in snapshot.get('transferred_source_ids', []):
            source = Source.query.filter_by(id=s_id, arbre_id=arbre_courant().id).first()
            if source:
                source.personne_id = restored_p.id

        # Rétablir les unions de remove_p
        for u_info in snapshot.get('unions_remove', []):
            u = Union.query.filter_by(id=u_info['id'], arbre_id=arbre_courant().id).first()
            if u:
                if u_info['role'] == 'conjoint1':
                    u.conjoint1_id = restored_p.id
                else:
                    u.conjoint2_id = restored_p.id
            else:
                c1 = restored_p.id if u_info['role'] == 'conjoint1' else u_info['conjoint1_id']
                c2 = restored_p.id if u_info['role'] == 'conjoint2' else u_info['conjoint2_id']
                new_u = Union(
                    user_id=current_user.id,
                    conjoint1_id=c1,
                    conjoint2_id=c2,
                    type_union=u_info.get('type_union', 'mariage'),
                    date_union=u_info.get('date_union'),
                    lieu_union=u_info.get('lieu_union')
                )
                db.session.add(new_u)

        fusion.statut = 'annulee'
        fusion.date_annulation = datetime.utcnow()

        db.session.commit()
        flash(f"↩️ La fusion a été annulée avec succès ! Les fiches de {fusion.keep_nom} et {fusion.remove_nom} ont été rétablies séparément avec leurs sources et unions d'origine.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Erreur lors de l'annulation de la fusion : {str(e)}", "danger")

    return redirect(url_for('fusions_recentes'))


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


@app.route('/api/arbre/data')
@login_required
def api_arbre_data():
    personne_id = request.args.get('id', type=int)
    user_id = request.args.get('user_id', type=int)
    gen_haut = request.args.get('gen_haut', default=2, type=int)
    gen_bas = request.args.get('gen_bas', default=2, type=int)

    target_user_id = current_user.id
    if current_user.is_admin and user_id:
        target_user_id = user_id

    arbre_id = arbre_id_pour_user_id(target_user_id)
    if personne_id:
        personne = Personne.query.filter_by(id=personne_id, arbre_id=arbre_id).first()
    else:
        personne = Personne.query.filter_by(arbre_id=arbre_id).first()

    if not personne:
        return jsonify({'error': 'Personne introuvable', 'tree_persons': []}), 404

    tree_persons = build_family_tree_data(personne, gen_haut, gen_bas)

    return jsonify({
        'personne': {
            'id': personne.id,
            'prenom': personne.prenom,
            'nom': personne.nom,
            'nom_jeune_fille': personne.nom_jeune_fille,
            'ne_accord': personne.ne_accord
        },
        'gen_haut': gen_haut,
        'gen_bas': gen_bas,
        'tree_persons': tree_persons
    })


@app.route('/arbre')
@app.route('/personne/<int:id>/arbre')
@login_required
def arbre_vue(id=None):
    personne_id = id or request.args.get('id', type=int)

    if personne_id:
        if current_user.is_admin:
            personne = Personne.query.get(personne_id)
            if personne and personne.user_id != current_user.id:
                return redirect(url_for('admin_user_tree', user_id=personne.user_id, id=personne.id))
        else:
            personne = Personne.query.filter_by(id=personne_id, arbre_id=arbre_courant().id).first()
    else:
        personne = Personne.query.filter_by(arbre_id=arbre_courant().id).first()

    if not personne:
        toutes_personnes = Personne.query.filter_by(arbre_id=arbre_courant().id).order_by(Personne.nom, Personne.prenom).all()
        return render_template('index.html', toutes_personnes=toutes_personnes)

    gen_haut = request.args.get('gen_haut', 2, type=int)
    gen_bas = request.args.get('gen_bas', 2, type=int)
    gen_haut = max(1, min(4, gen_haut))
    gen_bas = max(1, min(4, gen_bas))

    tree_persons = build_family_tree_data(personne, gen_haut, gen_bas)
    toutes_personnes = Personne.query.filter_by(arbre_id=arbre_courant().id).order_by(Personne.nom, Personne.prenom).all()

    return render_template(
        'arbre.html',
        personne=personne,
        toutes_personnes=toutes_personnes,
        gen_haut=gen_haut,
        gen_bas=gen_bas,
        tree_persons=tree_persons
    )

@app.route('/personnes')
@login_required
def liste_personnes():
    personnes = Personne.query.filter_by(arbre_id=arbre_courant().id).order_by(Personne.nom, Personne.prenom).all()
    return render_template('personnes.html', personnes=personnes)

@app.route('/mon-arbre/recherche')
@login_required
def recherche_mon_arbre():
    q = normalize_text(request.args.get('q', ''))
    lieu = normalize_text(request.args.get('lieu', ''))
    statut = request.args.get('statut', '')
    sexe = request.args.get('sexe', '')
    avec_source = request.args.get('avec_source') == '1'

    query = Personne.query.filter_by(arbre_id=arbre_courant().id)
    if statut == 'décédé':
        query = query.filter(Personne.statut_vital.in_(['décédé', 'decede']))
    elif statut == 'inconnu':
        query = query.filter((Personne.statut_vital == 'inconnu') | Personne.statut_vital.is_(None))
    elif statut == 'vivant':
        query = query.filter(Personne.statut_vital == 'vivant')
    if sexe in ('M', 'F'):
        query = query.filter(Personne.sexe == sexe)
    elif sexe == 'inconnu':
        query = query.filter((Personne.sexe.is_(None)) | (Personne.sexe == ''))
    if avec_source:
        query = query.filter(Personne.sources.any())

    # Texte et lieu filtrés en Python : insensible aux accents et à la casse, comme normalize_text ailleurs.
    # shortcut: filtrage en mémoire, à passer en SQL si un arbre dépasse quelques milliers de personnes.
    resultats = []
    for p in query.order_by(Personne.nom, Personne.prenom).all():
        if q and not all(t in normalize_text(f'{p.nom} {p.prenom} {p.surnom or ""}') for t in q.split()):
            continue
        if lieu and lieu not in normalize_text(f'{p.lieu_naissance or ""} {p.lieu_deces or ""}'):
            continue
        resultats.append(p)

    return render_template('recherche_mon_arbre.html', resultats=resultats,
                           q=request.args.get('q', ''), lieu=request.args.get('lieu', ''),
                           statut=statut, sexe=sexe, avec_source=avec_source)

@app.route('/personne/<int:id>')
@login_required
def fiche_personne(id):
    if current_user.is_admin:
        personne = Personne.query.get_or_404(id)
        if personne.user_id != current_user.id:
            return redirect(url_for('admin_user_personne_detail', user_id=personne.user_id, personne_id=personne.id))
        return render_template('personne.html', personne=personne)
    personne = Personne.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()
    return render_template('personne.html', personne=personne)

@app.route('/personne/<int:id>/parents', methods=['GET', 'POST'])
@login_required
def definir_parents(id):
    personne = Personne.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'retirer':
            personne.union_parentale_id = None
            db.session.commit()
            flash(f"La filiation parentale de {personne.prenom} {personne.nom} a été retirée.", "success")
            return redirect(url_for('fiche_personne', id=id))

        elif action == 'rattacher_union':
            union_id = request.form.get('union_id', type=int)
            if union_id:
                u = Union.query.filter_by(id=union_id, arbre_id=arbre_courant().id).first()
                if u:
                    personne.union_parentale_id = u.id
                    db.session.commit()
                    flash(f"{personne.prenom} {personne.nom} est maintenant rattaché(e) à l'union {u.label_couple}.", "success")
                    return redirect(url_for('fiche_personne', id=id))
            flash("Veuillez sélectionner une union valide.", "danger")

        elif action == 'creer_union':
            pere_id = request.form.get('pere_id', type=int)
            mere_id = request.form.get('mere_id', type=int)
            type_u = request.form.get('type_union', 'mariage')

            if not pere_id and not mere_id:
                flash("Veuillez sélectionner au moins un parent (père et/ou mère).", "danger")
            else:
                arbre_id = arbre_courant().id
                parents_ids = [parent_id for parent_id in (pere_id, mere_id) if parent_id]
                if Personne.query.filter(Personne.id.in_(parents_ids), Personne.arbre_id == arbre_id).count() != len(set(parents_ids)):
                    abort(404)
                existing_union = get_or_create_union(pere_id, mere_id, type_u, user_id=current_user.id, arbre_id=arbre_id)
                personne.union_parentale_id = existing_union.id
                db.session.commit()
                flash(f"Union parentale enregistrée. {personne.prenom} {personne.nom} y a été rattaché(e).", "success")
                return redirect(url_for('fiche_personne', id=id))

        elif action == 'creer_nouveaux_parents':
            nouveau_pere_prenom = request.form.get('nouveau_pere_prenom', '').strip()
            nouveau_pere_nom = request.form.get('nouveau_pere_nom', '').strip()

            nouveau_mere_prenom = request.form.get('nouveau_mere_prenom', '').strip()
            nouveau_mere_nom = request.form.get('nouveau_mere_nom', '').strip()
            nouveau_mere_jeune_fille = request.form.get('nouveau_mere_jeune_fille', '').strip()

            type_u = request.form.get('type_union', 'mariage')

            pere_obj = None
            mere_obj = None

            if nouveau_pere_prenom and nouveau_pere_nom:
                pere_obj = Personne(
                    user_id=current_user.id,
                    prenom=nouveau_pere_prenom,
                    nom=nouveau_pere_nom,
                    sexe='M'
                )
                db.session.add(pere_obj)

            if nouveau_mere_prenom and nouveau_mere_nom:
                mere_obj = Personne(
                    user_id=current_user.id,
                    prenom=nouveau_mere_prenom,
                    nom=nouveau_mere_nom,
                    nom_jeune_fille=nouveau_mere_jeune_fille if nouveau_mere_jeune_fille else None,
                    sexe='F'
                )
                db.session.add(mere_obj)

            if not pere_obj and not mere_obj:
                flash("Veuillez remplir au moins le nom et le prénom d'un nouveau parent.", "danger")
            else:
                db.session.flush()

                new_union = get_or_create_union(
                    c1_id=pere_obj.id if pere_obj else mere_obj.id,
                    c2_id=mere_obj.id if pere_obj else None,
                    type_union=type_u,
                    user_id=current_user.id
                )
                personne.union_parentale_id = new_union.id
                db.session.commit()

                noms_crees = []
                if pere_obj: noms_crees.append(f"{pere_obj.prenom} {pere_obj.nom}")
                if mere_obj: noms_crees.append(f"{mere_obj.prenom} {mere_obj.nom}")

                flash(f"Profil(s) créé(s) ({' et '.join(noms_crees)}) et rattaché(s) comme parents de {personne.prenom} {personne.nom}.", "success")
                return redirect(url_for('fiche_personne', id=id))

    toutes_unions = Union.query.filter_by(arbre_id=arbre_courant().id).all()
    toutes_personnes = Personne.query.filter(Personne.arbre_id == arbre_courant().id, Personne.id != id).order_by(Personne.nom, Personne.prenom).all()

    return render_template(
        'parents_form.html',
        personne=personne,
        toutes_unions=toutes_unions,
        toutes_personnes=toutes_personnes
    )

# Route : Import GEDCOM
@app.route('/import', methods=['GET', 'POST'])
@login_required
def importer_gedcom():
    form = GedcomImportForm()
    if form.validate_on_submit():
        f = form.fichier.data
        filename = secure_filename(f.filename)
        if not filename:
            flash("Nom de fichier invalide.", "danger")
            return render_template('import.html', form=form)

        temp_path = os.path.join(app.config['UPLOAD_FOLDER'], f"temp_{uuid.uuid4().hex[:6]}_{filename}")

        try:
            f.save(temp_path)
        except Exception as e:
            flash(f"Impossible de sauvegarder le fichier temporaire : {e}", "danger")
            return render_template('import.html', form=form)

        try:
            nb_p, nb_f, nb_u, nb_s = parse_and_import_gedcom(temp_path, user_id=current_user.id)
        except Exception as e:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            flash(f"Erreur lors de l'analyse du fichier GEDCOM : {e}", "danger")
            return render_template('import.html', form=form)

        if os.path.exists(temp_path):
            os.remove(temp_path)

        return render_template('import_result.html', nb_personnes=nb_p, nb_filiations=nb_f, nb_unions=nb_u, nb_sources=nb_s)

    return render_template('import.html', form=form)


def generate_gedcom_content(user_id=None, masquer_vivants=False):
    """Génère une chaîne au format GEDCOM 5.5.1 contenant l'ensemble des données d'un utilisateur."""
    if user_id is None:
        user_id = current_user.id if current_user.is_authenticated else 1

    lines = []
    lines.append("0 HEAD")
    lines.append("1 SOUR Famiya")
    lines.append("2 VERS 1.0")
    lines.append("1 SUBM @U1@")
    lines.append("1 GEDC")
    lines.append("2 VERS 5.5.1")
    lines.append("2 FORM LINEAGE-LINKED")
    lines.append("1 CHAR UTF-8")
    lines.append("0 @U1@ SUBM")
    lines.append("1 NAME Famiya")

    arbre_id = arbre_id_pour_user_id(user_id)
    personnes = Personne.query.filter_by(arbre_id=arbre_id).order_by(Personne.id).all()
    unions = Union.query.filter_by(arbre_id=arbre_id).order_by(Union.id).all()
    sources = Source.query.filter_by(arbre_id=arbre_id).order_by(Source.id).all()

    fam_dict = {}
    fam_counter = 1

    # 1. Regrouper les unions explicites
    for u in unions:
        c1 = db.session.get(Personne, u.conjoint1_id) if u.conjoint1_id else None
        c2 = db.session.get(Personne, u.conjoint2_id) if u.conjoint2_id else None

        husb_id = None
        wife_id = None

        if c1 and c1.sexe == 'F':
            wife_id = c1.id
            husb_id = c2.id if c2 else None
        elif c2 and c2.sexe == 'F':
            wife_id = c2.id
            husb_id = c1.id if c1 else None
        elif c1 and c1.sexe == 'M':
            husb_id = c1.id
            wife_id = c2.id if c2 else None
        elif c2 and c2.sexe == 'M':
            husb_id = c2.id
            wife_id = c1.id if c1 else None
        else:
            husb_id = c1.id if c1 else None
            wife_id = c2.id if c2 else None

        fid = f"F{fam_counter}"
        fam_counter += 1
        fam_dict[u.id] = {
            'id': fid,
            'husb_id': husb_id,
            'wife_id': wife_id,
            'marr_date': u.date_union,
            'marr_plac': u.lieu_union,
            'notes': u.notes,
            'children': []
        }

    # 2. Associer les enfants d'après union_parentale_id ou pere_id / mere_id
    for p in personnes:
        if p.union_parentale_id and p.union_parentale_id in fam_dict:
            if p.id not in fam_dict[p.union_parentale_id]['children']:
                fam_dict[p.union_parentale_id]['children'].append(p.id)
        elif p.pere_id or p.mere_id:
            found_uid = None
            for uid, f_info in fam_dict.items():
                if (f_info['husb_id'] == p.pere_id and f_info['wife_id'] == p.mere_id) or \
                   (f_info['husb_id'] == p.mere_id and f_info['wife_id'] == p.pere_id):
                    found_uid = uid
                    break
            if found_uid:
                if p.id not in fam_dict[found_uid]['children']:
                    fam_dict[found_uid]['children'].append(p.id)

    # Maps pour associer les identifiants de familles aux individus
    famc_map = {}
    fams_map = {}

    for uid, fam in fam_dict.items():
        fid = fam['id']
        if fam['husb_id']:
            fams_map.setdefault(fam['husb_id'], []).append(fid)
        if fam['wife_id']:
            fams_map.setdefault(fam['wife_id'], []).append(fid)
        for child_id in fam['children']:
            famc_map.setdefault(child_id, []).append(fid)

    # 3. Écrire les individus (INDI)
    for p in personnes:
        lines.append(f"0 @I{p.id}@ INDI")
        is_anonymized = masquer_vivants and (p.is_private or is_personne_contemporaine(p))

        if is_anonymized:
            lines.append("1 NAME Privé /PRIVÉ/")
            sexe_code = (p.sexe or '').strip().upper()[:1]
            lines.append(f"1 SEX {sexe_code if sexe_code in ['M', 'F'] else 'U'}")
        else:
            prenom_clean = (p.prenom or 'Inconnu').strip()
            nom_clean = (p.nom or 'Inconnu').strip()

            if p.nom_jeune_fille and p.nom_jeune_fille.strip() and p.nom_jeune_fille.strip() != nom_clean:
                lines.append(f"1 NAME {prenom_clean} /{p.nom_jeune_fille.strip()}/")
                lines.append(f"2 _MARNM {nom_clean}")
            else:
                lines.append(f"1 NAME {prenom_clean} /{nom_clean}/")

            if p.sexe:
                sexe_code = p.sexe.strip().upper()[:1]
                lines.append(f"1 SEX {sexe_code if sexe_code in ['M', 'F'] else 'U'}")
            else:
                lines.append("1 SEX U")

            if p.date_naissance or p.lieu_naissance:
                lines.append("1 BIRT")
                if p.date_naissance:
                    date_ged = convert_french_date_to_gedcom(p.date_naissance)
                    lines.append(f"2 DATE {date_ged}")
                if p.lieu_naissance:
                    lines.append(f"2 PLAC {p.lieu_naissance.strip()}")

            if p.date_deces or p.lieu_deces or p.statut_vital in ['décédé', 'decede']:
                lines.append("1 DEAT")
                if p.date_deces:
                    date_ged = convert_french_date_to_gedcom(p.date_deces)
                    lines.append(f"2 DATE {date_ged}")
                if p.lieu_deces:
                    lines.append(f"2 PLAC {p.lieu_deces.strip()}")

            if p.profession:
                lines.append(f"1 OCCU {p.profession.strip()}")

            if p.notes:
                for nl in format_gedcom_note(1, p.notes):
                    lines.append(nl)

            for s in p.sources:
                lines.append(f"1 SOUR @S{s.id}@")

        for fid in famc_map.get(p.id, []):
            lines.append(f"1 FAMC @{fid}@")
        for fid in fams_map.get(p.id, []):
            lines.append(f"1 FAMS @{fid}@")

    # 4. Écrire les familles (FAM)
    for uid, fam in fam_dict.items():
        lines.append(f"0 @{fam['id']}@ FAM")
        if fam['husb_id']:
            lines.append(f"1 HUSB @I{fam['husb_id']}@")
        if fam['wife_id']:
            lines.append(f"1 WIFE @I{fam['wife_id']}@")
        for child_id in fam['children']:
            lines.append(f"1 CHIL @I{child_id}@")
        if fam['marr_date'] or fam['marr_plac']:
            lines.append("1 MARR")
            if fam['marr_date']:
                date_ged = convert_french_date_to_gedcom(fam['marr_date'])
                lines.append(f"2 DATE {date_ged}")
            if fam['marr_plac']:
                lines.append(f"2 PLAC {fam['marr_plac'].strip()}")
        if fam.get('notes'):
            for nl in format_gedcom_note(1, fam['notes']):
                lines.append(nl)

    # 5. Écrire les sources (SOUR)
    for s in sources:
        p_owner = db.session.get(Personne, s.personne_id) if s.personne_id else None
        if masquer_vivants and p_owner and (p_owner.is_private or is_personne_contemporaine(p_owner)):
            continue

        lines.append(f"0 @S{s.id}@ SOUR")
        lines.append(f"1 TITL {s.titre.strip()}")
        if s.reference:
            lines.append(f"1 PUBL {s.reference.strip()}")

        note_parts = []
        if s.date_consultation:
            note_parts.append(f"Consulté le {convert_french_date_to_gedcom(s.date_consultation)}")
        if s.notes:
            note_parts.append(s.notes.strip())
        if s.documents:
            doc_names = ", ".join(d.nom_original for d in s.documents)
            note_parts.append(f"Documents rattachés : {doc_names}")

        source_notes = "\n".join(note_parts).strip()
        if source_notes:
            for nl in format_gedcom_note(1, source_notes):
                lines.append(nl)

    lines.append("0 TRLR")
    return "\n".join(lines)


# Route : Export GEDCOM
@app.route('/export')
@login_required
def exporter_gedcom():
    masquer_vivants = request.args.get('masquer_vivants') in ['1', 'true', 'True', 'on']
    gedcom_data = generate_gedcom_content(user_id=current_user.id, masquer_vivants=masquer_vivants)
    filename = datetime.now().strftime('famiya-%Y-%m-%d.ged')
    return Response(
        gedcom_data,
        mimetype='application/x-gedcom; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'}
    )

# Route : Vider un arbre (Accès réservé aux administrateurs)
@app.route('/vider-mon-arbre', methods=['POST'])
@app.route('/reinitialiser-base', methods=['POST'])
@login_required
@admin_required
def vider_mon_arbre():
    try:
        user_sources = Source.query.filter_by(arbre_id=arbre_courant().id).all()
        for src in user_sources:
            for doc in src.documents:
                fpath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
                if os.path.exists(fpath):
                    try:
                        os.remove(fpath)
                    except Exception:
                        pass

        CorrespondanceStatut.query.filter_by(arbre_id=arbre_courant().id).delete()
        ValeurRejetee.query.filter_by(user_id=current_user.id).delete()
        Document.query.filter_by(arbre_id=arbre_courant().id).delete()
        Source.query.filter_by(arbre_id=arbre_courant().id).delete()
        Union.query.filter_by(arbre_id=arbre_courant().id).delete()
        Personne.query.filter_by(arbre_id=arbre_courant().id).delete()
        db.session.commit()

        flash("🗑️ Votre arbre généalogique personnel a été réinitialisé avec succès.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Erreur lors de la réinitialisation de votre arbre : {e}", "danger")

    return redirect(url_for('home'))

# Route : Ajouter une personne
@app.route('/personne/ajouter', methods=['GET', 'POST'])
@login_required
def ajouter_personne():
    form = PersonneForm()

    if form.validate_on_submit():
        photo_filename = None
        if form.photo.data and hasattr(form.photo.data, 'filename') and form.photo.data.filename:
            f = form.photo.data
            ext = f.filename.rsplit('.', 1)[1].lower() if '.' in f.filename else ''
            if ext in ['jpg', 'jpeg', 'png', 'webp']:
                s_name = secure_filename(f.filename)
                photo_filename = f"photo_{uuid.uuid4().hex[:8]}_{s_name}"
                f.save(os.path.join(app.config['UPLOAD_FOLDER'], photo_filename))

        personne = Personne(
            user_id=current_user.id,
            modifie_par_id=current_user.id,
            date_modification=datetime.utcnow(),
            nom=form.nom.data,
            prenom=form.prenom.data,
            nom_jeune_fille=form.nom_jeune_fille.data,
            surnom=form.surnom.data,
            profession=form.profession.data,
            sexe=form.sexe.data,
            statut_vital=form.statut_vital.data,
            confidentialite=form.confidentialite.data,
            date_naissance=form.date_naissance.data,
            lieu_naissance=form.lieu_naissance.data,
            date_deces=form.date_deces.data,
            lieu_deces=form.lieu_deces.data,
            notes=form.notes.data,
            photo=photo_filename
        )
        db.session.add(personne)
        db.session.commit()
        return redirect(url_for('fiche_personne', id=personne.id))

    return render_template('personne_form.html', form=form, title="Ajouter une personne")

# Route : Modifier une personne
@app.route('/personne/<int:id>/modifier', methods=['GET', 'POST'])
@login_required
def modifier_personne(id):
    personne = Personne.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()
    form = PersonneForm(obj=personne)

    if form.validate_on_submit():
        if form.photo.data and hasattr(form.photo.data, 'filename') and form.photo.data.filename:
            f = form.photo.data
            ext = f.filename.rsplit('.', 1)[1].lower() if '.' in f.filename else ''
            if ext in ['jpg', 'jpeg', 'png', 'webp']:
                if personne.photo:
                    old_path = os.path.join(app.config['UPLOAD_FOLDER'], personne.photo)
                    if os.path.exists(old_path):
                        try: os.remove(old_path)
                        except Exception: pass

                s_name = secure_filename(f.filename)
                photo_filename = f"photo_{uuid.uuid4().hex[:8]}_{s_name}"
                f.save(os.path.join(app.config['UPLOAD_FOLDER'], photo_filename))
                personne.photo = photo_filename

        personne.nom = form.nom.data
        personne.prenom = form.prenom.data
        personne.nom_jeune_fille = form.nom_jeune_fille.data
        personne.surnom = form.surnom.data
        personne.profession = form.profession.data
        personne.sexe = form.sexe.data
        personne.statut_vital = form.statut_vital.data
        personne.confidentialite = form.confidentialite.data
        personne.date_naissance = form.date_naissance.data
        personne.lieu_naissance = form.lieu_naissance.data
        personne.date_deces = form.date_deces.data
        personne.lieu_deces = form.lieu_deces.data
        personne.notes = form.notes.data
        personne.modifie_par_id = current_user.id
        personne.date_modification = datetime.utcnow()
        db.session.commit()
        return redirect(url_for('fiche_personne', id=personne.id))

    return render_template('personne_form.html', form=form, title=f"Modifier {personne.prenom} {personne.nom}")

# Route : Supprimer une personne
@app.route('/personne/<int:id>/supprimer', methods=['POST'])
@login_required
def supprimer_personne(id):
    personne = Personne.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()
    db.session.delete(personne)
    db.session.commit()
    return redirect(url_for('liste_personnes'))

# Route : Ajouter une union
@app.route('/personne/<int:id>/union/ajouter', methods=['GET', 'POST'])
@login_required
def ajouter_union(id):
    personne = Personne.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()
    form = UnionForm()
    form.conjoint_id.choices = get_person_choices(exclude_id=id, user_id=current_user.id)

    if form.validate_on_submit():
        conjoint2_id = form.conjoint_id.data if form.conjoint_id.data and form.conjoint_id.data > 0 else None
        
        union = get_or_create_union(
            c1_id=personne.id,
            c2_id=conjoint2_id,
            type_union=form.type_union.data,
            date_union=form.date_union.data,
            lieu_union=form.lieu_union.data,
            user_id=current_user.id,
            arbre_id=arbre_courant().id
        )
        if form.notes.data:
            union.notes = form.notes.data
        db.session.commit()
        return redirect(url_for('fiche_personne', id=personne.id))

    return render_template('union_form.html', form=form, personne=personne)

# Route : Supprimer une union
@app.route('/union/<int:union_id>/supprimer', methods=['POST'])
@login_required
def supprimer_union(union_id):
    union = Union.query.filter_by(id=union_id, arbre_id=arbre_courant().id).first_or_404()
    redirect_id = request.args.get('redirect_personne_id')
    db.session.delete(union)
    db.session.commit()

    if redirect_id:
        return redirect(url_for('fiche_personne', id=redirect_id))
    return redirect(url_for('liste_personnes'))

# Route : Ajouter une source
@app.route('/personne/<int:id>/source/ajouter', methods=['GET', 'POST'])
@login_required
def ajouter_source(id):
    personne = Personne.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()
    form = SourceForm()

    if form.validate_on_submit():
        source = Source(
            user_id=current_user.id,
            arbre_id=arbre_courant().id,
            personne_id=personne.id,
            titre=form.titre.data,
            type_source=form.type_source.data,
            reference=form.reference.data,
            date_consultation=form.date_consultation.data,
            notes=form.notes.data,
            created_at=datetime.utcnow()
        )
        db.session.add(source)
        db.session.commit()
        return redirect(url_for('fiche_personne', id=personne.id))

    return render_template('source_form.html', form=form, personne=personne)

# Route : Supprimer une source
@app.route('/source/<int:source_id>/supprimer', methods=['POST'])
@login_required
def supprimer_source(source_id):
    source = Source.query.filter_by(id=source_id, arbre_id=arbre_courant().id).first_or_404()
    personne_id = source.personne_id
    db.session.delete(source)
    db.session.commit()
    return redirect(url_for('fiche_personne', id=personne_id))

# Route : Joindre un document à une source
@app.route('/source/<int:id>/document/ajouter', methods=['GET', 'POST'])
@login_required
def ajouter_document(id):
    source = Source.query.filter_by(id=id, arbre_id=arbre_courant().id).first_or_404()
    form = DocumentForm()

    if form.validate_on_submit():
        f = form.fichier.data
        nom_original = secure_filename(f.filename)
        ext = os.path.splitext(nom_original)[1].lower()
        unique_name = f"{uuid.uuid4().hex[:10]}{ext}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
        
        f.save(filepath)

        doc = Document(
            user_id=current_user.id,
            arbre_id=arbre_courant().id,
            source_id=source.id,
            nom_fichier=unique_name,
            nom_original=nom_original,
            mimetype=f.mimetype,
            date_upload=datetime.now().strftime("%d/%m/%Y à %H:%M")
        )
        db.session.add(doc)
        db.session.commit()
        return redirect(url_for('fiche_personne', id=source.personne_id))

    return render_template('document_form.html', form=form, source=source)

# Route : Supprimer un document
@app.route('/document/<int:doc_id>/supprimer', methods=['POST'])
@login_required
def supprimer_document(doc_id):
    doc = Document.query.filter_by(id=doc_id, arbre_id=arbre_courant().id).first_or_404()
    personne_id = doc.source.personne_id

    filepath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
    if os.path.exists(filepath):
        try:
            os.remove(filepath)
        except Exception:
            pass

    db.session.delete(doc)
    db.session.commit()
    return redirect(url_for('fiche_personne', id=personne_id))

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
