from datetime import datetime

from flask_login import current_user

from extensions import db
from models import Arbre, ArbreMembre, Personne, Source, Union, User
from services.permissions import arbre_pour_utilisateur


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
            pair_key = (u.arbre_id, tuple(sorted([c1, c2])))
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
