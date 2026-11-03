from datetime import datetime

from flask import url_for
from flask_login import current_user

from extensions import db
from models import Arbre, ArbreMembre, Personne, Source, Union, User, utcnow
from services.permissions import arbre_pour_utilisateur, peut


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
        date_modification=utcnow()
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
        date_modification=utcnow()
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
        date_modification=utcnow()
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
        date_modification=utcnow()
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
        date_modification=utcnow()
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
        date_modification=utcnow()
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
        created_at=utcnow()
    )
    s2 = Source(
        user_id=demo_user.id,
        personne_id=p3.id,
        titre="Recensement de la population de Nantes 1911",
        type_source="recensement",
        reference="Archives de Loire-Atlantique - 6M 214",
        date_consultation="18/01/2026",
        notes="Famille Martin domiciliée rue de la Fosse.",
        created_at=utcnow()
    )
    db.session.add_all([s1, s2])
    db.session.commit()


def get_person_timeline(personne):
    """Génère la chronologie ordonnée des événements de vie d'une personne."""
    from services.scoring import parse_fuzzy_date
    events = []

    if personne.date_naissance or personne.lieu_naissance:
        p_date = parse_fuzzy_date(personne.date_naissance)
        events.append({
            'type': 'naissance',
            'titre': 'Naissance',
            'date_str': personne.date_naissance or '',
            'lieu': personne.lieu_naissance or '',
            'annee': p_date['year'] if p_date else None,
            'mois': p_date['month'] if p_date else 0,
            'jour': p_date['day'] if p_date else 0,
            'icone': '🌱',
            'badge': 'Naissance',
            'badge_color': '#10b981',
            'ordre': 1
        })

    for u in personne.unions:
        conjoint = u.conjoint2 if u.conjoint1_id == personne.id else u.conjoint1
        conjoint_nom = f"{conjoint.prenom} {conjoint.nom}" if conjoint else "Conjoint inconnu"
        p_date = parse_fuzzy_date(u.date_union)
        type_u = (u.type_union or 'mariage').capitalize()
        events.append({
            'type': 'union',
            'titre': f"{type_u} avec {conjoint_nom}",
            'conjoint_id': conjoint.id if conjoint else None,
            'conjoint_nom': conjoint_nom,
            'date_str': u.date_union or '',
            'lieu': u.lieu_union or '',
            'annee': p_date['year'] if p_date else None,
            'mois': p_date['month'] if p_date else 0,
            'jour': p_date['day'] if p_date else 0,
            'icone': '💍',
            'badge': type_u,
            'badge_color': '#f59e0b',
            'ordre': 2
        })

    for enfant in personne.enfants:
        if enfant.date_naissance or enfant.lieu_naissance:
            p_date = parse_fuzzy_date(enfant.date_naissance)
            events.append({
                'type': 'enfant',
                'titre': f"Naissance de {enfant.prenom} {enfant.nom}",
                'personne_id': enfant.id,
                'personne_nom': f"{enfant.prenom} {enfant.nom}",
                'date_str': enfant.date_naissance or '',
                'lieu': enfant.lieu_naissance or '',
                'annee': p_date['year'] if p_date else None,
                'mois': p_date['month'] if p_date else 0,
                'jour': p_date['day'] if p_date else 0,
                'icone': '👶',
                'badge': 'Enfant',
                'badge_color': '#38bdf8',
                'ordre': 3
            })

    if personne.pere and (personne.pere.date_deces or personne.pere.lieu_deces):
        p_date = parse_fuzzy_date(personne.pere.date_deces)
        events.append({
            'type': 'deces_parent',
            'titre': f"Décès de son père {personne.pere.prenom} {personne.pere.nom}",
            'personne_id': personne.pere.id,
            'date_str': personne.pere.date_deces or '',
            'lieu': personne.pere.lieu_deces or '',
            'annee': p_date['year'] if p_date else None,
            'mois': p_date['month'] if p_date else 0,
            'jour': p_date['day'] if p_date else 0,
            'icone': '🕯️',
            'badge': 'Famille',
            'badge_color': '#94a3b8',
            'ordre': 4
        })

    if personne.mere and (personne.mere.date_deces or personne.mere.lieu_deces):
        p_date = parse_fuzzy_date(personne.mere.date_deces)
        events.append({
            'type': 'deces_parent',
            'titre': f"Décès de sa mère {personne.mere.prenom} {personne.mere.nom}",
            'personne_id': personne.mere.id,
            'date_str': personne.mere.date_deces or '',
            'lieu': personne.mere.lieu_deces or '',
            'annee': p_date['year'] if p_date else None,
            'mois': p_date['month'] if p_date else 0,
            'jour': p_date['day'] if p_date else 0,
            'icone': '🕯️',
            'badge': 'Famille',
            'badge_color': '#94a3b8',
            'ordre': 4
        })

    if personne.date_deces or personne.lieu_deces or (personne.statut_vital in ['decede', 'décédé']):
        p_date = parse_fuzzy_date(personne.date_deces)
        events.append({
            'type': 'deces',
            'titre': 'Décès',
            'date_str': personne.date_deces or '',
            'lieu': personne.lieu_deces or '',
            'annee': p_date['year'] if p_date else None,
            'mois': p_date['month'] if p_date else 0,
            'jour': p_date['day'] if p_date else 0,
            'icone': '🕯️',
            'badge': 'Décès',
            'badge_color': '#ef4444',
            'ordre': 5
        })

    birth_year = None
    for ev in events:
        if ev['type'] == 'naissance' and ev['annee']:
            birth_year = ev['annee']
            break

    for ev in events:
        if birth_year and ev['annee'] is not None and ev['annee'] >= birth_year:
            ev['age'] = ev['annee'] - birth_year
        else:
            ev['age'] = None

    def sort_key(e):
        an = e['annee'] if e['annee'] is not None else 9999
        return (an, e['mois'] or 0, e['jour'] or 0, e['ordre'])

    events.sort(key=sort_key)
    return events


def get_tree_chronology(arbre):
    """Génère la chronologie de tous les événements datés de l'arbre groupés par décennie."""
    from services.scoring import parse_fuzzy_date
    events = []

    personnes = Personne.query.filter_by(arbre_id=arbre.id).all()
    for p in personnes:
        if p.date_naissance:
            parsed = parse_fuzzy_date(p.date_naissance)
            if parsed and parsed.get('year'):
                events.append({
                    'type': 'naissance',
                    'titre': f"Naissance de {p.prenom} {p.nom}",
                    'personne_id': p.id,
                    'personne_nom': f"{p.prenom} {p.nom}",
                    'date_str': p.date_naissance,
                    'lieu': p.lieu_naissance or '',
                    'annee': parsed['year'],
                    'mois': parsed.get('month', 0) or 0,
                    'jour': parsed.get('day', 0) or 0,
                    'icone': '🌱',
                    'badge': 'Naissance',
                    'badge_color': '#10b981'
                })
        if p.date_deces:
            parsed = parse_fuzzy_date(p.date_deces)
            if parsed and parsed.get('year'):
                events.append({
                    'type': 'deces',
                    'titre': f"Décès de {p.prenom} {p.nom}",
                    'personne_id': p.id,
                    'personne_nom': f"{p.prenom} {p.nom}",
                    'date_str': p.date_deces,
                    'lieu': p.lieu_deces or '',
                    'annee': parsed['year'],
                    'mois': parsed.get('month', 0) or 0,
                    'jour': parsed.get('day', 0) or 0,
                    'icone': '🕯️',
                    'badge': 'Décès',
                    'badge_color': '#ef4444'
                })

    unions = Union.query.filter_by(arbre_id=arbre.id).all()
    for u in unions:
        if u.date_union:
            parsed = parse_fuzzy_date(u.date_union)
            if parsed and parsed.get('year'):
                c1 = u.conjoint1
                c2 = u.conjoint2
                c1_nom = f"{c1.prenom} {c1.nom}" if c1 else "Inconnu"
                c2_nom = f"{c2.prenom} {c2.nom}" if c2 else "Inconnu"
                type_u = (u.type_union or 'mariage').capitalize()
                events.append({
                    'type': 'union',
                    'titre': f"{type_u} : {c1_nom} & {c2_nom}",
                    'personne_id': c1.id if c1 else (c2.id if c2 else None),
                    'personne_nom': f"{c1_nom} & {c2_nom}",
                    'date_str': u.date_union,
                    'lieu': u.lieu_union or '',
                    'annee': parsed['year'],
                    'mois': parsed.get('month', 0) or 0,
                    'jour': parsed.get('day', 0) or 0,
                    'icone': '💍',
                    'badge': type_u,
                    'badge_color': '#f59e0b'
                })

    events.sort(key=lambda e: (e['annee'], e['mois'], e['jour']))

    groupes = {}
    for ev in events:
        decennie = (ev['annee'] // 10) * 10
        label = f"Années {decennie}"
        if label not in groupes:
            groupes[label] = {
                'decennie': decennie,
                'label': label,
                'events': []
            }
        groupes[label]['events'].append(ev)

    groupes_tries = sorted(groupes.values(), key=lambda g: g['decennie'])
    return {
        'total_events': len(events),
        'groupes': groupes_tries,
        'annees_min': events[0]['annee'] if events else None,
        'annees_max': events[-1]['annee'] if events else None,
    }


def get_tree_places(arbre):
    """Agrège tous les lieux de naissance, union et décès de l'arbre."""
    places_map = {}

    def ajouter_lieu(nom_lieu, ev_data):
        if not nom_lieu or not str(nom_lieu).strip():
            return
        propre = str(nom_lieu).strip()
        cle = propre.lower()
        if cle not in places_map:
            places_map[cle] = {
                'nom': propre,
                'total': 0,
                'naissances': 0,
                'unions': 0,
                'deces': 0,
                'evenements': []
            }
        p = places_map[cle]
        p['total'] += 1
        if ev_data['type'] == 'naissance':
            p['naissances'] += 1
        elif ev_data['type'] == 'union':
            p['unions'] += 1
        elif ev_data['type'] == 'deces':
            p['deces'] += 1
        p['evenements'].append(ev_data)

    personnes = Personne.query.filter_by(arbre_id=arbre.id).all()
    for p in personnes:
        if p.lieu_naissance:
            ajouter_lieu(p.lieu_naissance, {
                'type': 'naissance',
                'description': f"🌱 Naissance de {p.prenom} {p.nom}",
                'date': p.date_naissance or '',
                'personne_id': p.id,
                'personne_nom': f"{p.prenom} {p.nom}"
            })
        if p.lieu_deces:
            ajouter_lieu(p.lieu_deces, {
                'type': 'deces',
                'description': f"🕯️ Décès de {p.prenom} {p.nom}",
                'date': p.date_deces or '',
                'personne_id': p.id,
                'personne_nom': f"{p.prenom} {p.nom}"
            })

    unions = Union.query.filter_by(arbre_id=arbre.id).all()
    for u in unions:
        if u.lieu_union:
            c1_nom = f"{u.conjoint1.prenom} {u.conjoint1.nom}" if u.conjoint1 else ""
            c2_nom = f"{u.conjoint2.prenom} {u.conjoint2.nom}" if u.conjoint2 else ""
            type_u = (u.type_union or 'mariage').capitalize()
            ajouter_lieu(u.lieu_union, {
                'type': 'union',
                'description': f"💍 {type_u} : {c1_nom} & {c2_nom}".strip(),
                'date': u.date_union or '',
                'personne_id': u.conjoint1_id or u.conjoint2_id,
                'personne_nom': f"{c1_nom} & {c2_nom}".strip()
            })

    return sorted(places_map.values(), key=lambda x: x['total'], reverse=True)


class ListeActions(list):
    def __contains__(self, item):
        if isinstance(item, str):
            return any(a.get('action') == item or a.get('nom') == item for a in self)
        return super().__contains__(item)

    def get(self, key, default=None):
        for a in self:
            if a.get('action') == key or a.get('nom') == key:
                return a
        return default

    def to_dict(self):
        return {a['action']: a['url'] for a in self}


def actions_autorisees_pour_personne(personne, user, arbre=None):
    """Renvoie la liste des actions autorisées pour une personne et un utilisateur donnés, avec leur URL."""
    if not personne or not user:
        return ListeActions()

    if arbre is None:
        arbre = getattr(personne, 'arbre', None)
        if arbre is None and getattr(personne, 'arbre_id', None):
            arbre = db.session.get(Arbre, personne.arbre_id)

    if not arbre or not peut(user, arbre, 'lecture'):
        return ListeActions()

    if getattr(personne, 'arbre_id', None) and arbre.id != personne.arbre_id:
        return ListeActions()

    actions = ListeActions()

    def _url(endpoint, **values):
        try:
            return url_for(endpoint, **values)
        except RuntimeError:
            params = '&'.join(f"{k}={v}" for k, v in values.items() if k not in ('id',))
            path = f"/{endpoint.replace('_', '/')}"
            if 'id' in values:
                path = f"/personne/{values['id']}" if 'personne' in endpoint else f"/{endpoint}/{values['id']}"
            return f"{path}?{params}" if params else path

    # 1. voir_fiche
    actions.append({
        'action': 'voir_fiche',
        'nom': 'voir_fiche',
        'label': 'Voir la fiche',
        'url': _url('fiche_personne', id=personne.id)
    })

    # 2. modifier
    if peut(user, arbre, 'modification'):
        actions.append({
            'action': 'modifier',
            'nom': 'modifier',
            'label': 'Modifier',
            'url': _url('modifier_personne', id=personne.id)
        })

    # 3. ajouter_parent (refusé s'il y a déjà deux parents)
    if peut(user, arbre, 'ajout'):
        up = personne.union_parentale
        deux_parents = bool(up and up.conjoint1_id and up.conjoint2_id)
        if not deux_parents:
            actions.append({
                'action': 'ajouter_parent',
                'nom': 'ajouter_parent',
                'label': 'Ajouter un parent',
                'url': _url('ajouter_personne', relation='parent', de=personne.id)
            })

        # 4. ajouter_conjoint
        actions.append({
            'action': 'ajouter_conjoint',
            'nom': 'ajouter_conjoint',
            'label': 'Ajouter un conjoint',
            'url': _url('ajouter_personne', relation='conjoint', de=personne.id)
        })

        # 5. ajouter_frere_soeur (refusé si pas de parents connus)
        if personne.union_parentale_id is not None:
            actions.append({
                'action': 'ajouter_frere_soeur',
                'nom': 'ajouter_frere_soeur',
                'label': 'Ajouter un frère ou une sœur',
                'url': _url('ajouter_personne', relation='frere_soeur', de=personne.id)
            })

        # 6. ajouter_enfant
        actions.append({
            'action': 'ajouter_enfant',
            'nom': 'ajouter_enfant',
            'label': 'Ajouter un enfant',
            'url': _url('ajouter_personne', relation='enfant', de=personne.id)
        })

    # 7. ajouter_photo (modification de la personne)
    if peut(user, arbre, 'modification'):
        actions.append({
            'action': 'ajouter_photo',
            'nom': 'ajouter_photo',
            'label': 'Ajouter une photo',
            'url': _url('modifier_personne', id=personne.id)
        })

    # 8. fusionner (nécessite validation_fusions)
    if peut(user, arbre, 'validation_fusions'):
        actions.append({
            'action': 'fusionner',
            'nom': 'fusionner',
            'label': 'Fusionner',
            'url': _url('fusionner_doublon', p1_id=personne.id)
        })

    return actions

