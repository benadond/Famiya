import hashlib
import secrets
from datetime import datetime, timedelta

from flask_login import UserMixin
from sqlalchemy import event
from sqlalchemy.orm import Session
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db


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
            return f"/uploads/{self.photo}"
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

    @property
    def timeline(self):
        from services.arbre import get_person_timeline
        return get_person_timeline(self)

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
    transcription = db.Column(db.Text, nullable=True)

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
