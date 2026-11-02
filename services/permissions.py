import re
from datetime import datetime, timezone
from functools import wraps

from flask import abort
from flask_login import current_user

from models import Arbre, ArbreMembre


DROITS_PAR_ROLE = {
    'proprietaire': {'lecture', 'ajout', 'modification', 'suppression', 'validation_fusions', 'gestion_membres', 'suppression_arbre'},
    'validateur': {'lecture', 'ajout', 'modification', 'suppression', 'validation_fusions'},
    'contributeur': {'lecture', 'ajout', 'modification'},
    'lecteur': {'lecture'},
}


def arbre_pour_utilisateur(user):
    if not user or not getattr(user, 'is_authenticated', True):
        return None
    return Arbre.query.filter_by(proprietaire_id=user.id).order_by(Arbre.id).first()


def arbre_id_pour_user_id(user_id):
    arbre = Arbre.query.filter_by(proprietaire_id=user_id).order_by(Arbre.id).first()
    return arbre.id if arbre else None


def arbre_courant():
    if not current_user or not getattr(current_user, 'is_authenticated', False):
        return None
    from flask import has_request_context, session
    if has_request_context():
        arbre_id = session.get('arbre_id')
        if arbre_id:
            try:
                membre = ArbreMembre.query.filter_by(user_id=current_user.id, arbre_id=arbre_id).first()
                if membre and membre.arbre:
                    return membre.arbre
            except Exception:
                pass
            session.pop('arbre_id', None)
    arbre = arbre_pour_utilisateur(current_user)
    if not arbre:
        from services.arbre import creer_arbre_par_defaut
        arbre = creer_arbre_par_defaut(current_user)
    return arbre


def role_dans_arbre(user, arbre):
    if not user or not arbre:
        return None
    membre = ArbreMembre.query.filter_by(user_id=user.id, arbre_id=arbre.id).first()
    return membre.role if membre else None


def peut(user, arbre, action):
    return action in DROITS_PAR_ROLE.get(role_dans_arbre(user, arbre), set())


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
    current_year = datetime.now(timezone.utc).year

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


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, 'is_admin', False):
            abort(403)
        return f(*args, **kwargs)
    return decorated_function
