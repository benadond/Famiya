import re

from flask_login import current_user
from gedcom.element.family import FamilyElement
from gedcom.element.individual import IndividualElement
from gedcom.parser import Parser

from extensions import db
from forms import valider_url_acte
from models import Personne, Source, Union, User
from services.arbre import creer_arbre_par_defaut, get_or_create_union
from services.permissions import (
    arbre_courant,
    arbre_id_pour_user_id,
    arbre_pour_utilisateur,
    is_personne_contemporaine,
)
from services.scoring import normalize_text, parse_fuzzy_date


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


def parse_and_import_gedcom(filepath, user_id=None, arbre_id=None):
    """Analyse un fichier GEDCOM (.ged) avec python-gedcom
    et importe personnes, filiations, unions et sources dans SQLite pour un utilisateur."""
    is_auth = bool(getattr(current_user, 'is_authenticated', False))
    if user_id is None:
        user_id = current_user.id if is_auth else 1
    if arbre_id is None:
        if is_auth and (user_id == current_user.id or user_id is None):
            arbre = arbre_courant()
        else:
            arbre = arbre_pour_utilisateur(db.session.get(User, user_id))
        if arbre is None:
            arbre = creer_arbre_par_defaut(db.session.get(User, user_id))
            db.session.flush()
        arbre_id = arbre.id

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
            url_acte = ''
            notes_lines = []
            for child in element.get_child_elements():
                tag = child.get_tag()
                if tag in ['_URL', 'URL'] and not url_acte:
                    url_acte = child.get_value() or ''
                for sub in child.get_child_elements():
                    if sub.get_tag() in ['_URL', 'URL'] and not url_acte:
                        url_acte = sub.get_value() or ''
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

            url_valide = None
            if url_acte:
                ok, _ = valider_url_acte(url_acte)
                if ok:
                    url_valide = url_acte.strip() or None

            sources_catalog[pointer] = {
                'titre': titre.strip() or 'Source GEDCOM',
                'reference': reference.strip() or None,
                'date_consultation': convert_gedcom_date_to_french(date_consult) if date_consult else None,
                'notes': '\n'.join(final_notes).strip() or None,
                'url_acte': url_valide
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
                        notes=s_data['notes'],
                        url_acte=s_data.get('url_acte')
                    )
                    db.session.add(s_obj)
                    nb_sources += 1
                elif sour_val and not sour_val.startswith('@'):
                    inline_url = None
                    for sub in child.get_child_elements():
                        if sub.get_tag() in ['_URL', 'URL'] and not inline_url:
                            raw_u = (sub.get_value() or '').strip()
                            if raw_u:
                                ok, _ = valider_url_acte(raw_u)
                                if ok:
                                    inline_url = raw_u
                    s_obj = Source(
                        user_id=user_id,
                        arbre_id=arbre_id,
                        personne_id=p.id,
                        titre=sour_val,
                        reference=None,
                        date_consultation=None,
                        notes=None,
                        url_acte=inline_url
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


def generate_gedcom_content(user_id=None, masquer_vivants=False, arbre_id=None):
    """Génère une chaîne au format GEDCOM 5.5.1 contenant l'ensemble des données d'un utilisateur."""
    is_auth = bool(getattr(current_user, 'is_authenticated', False))
    if arbre_id is None:
        if is_auth and (user_id is None or user_id == current_user.id):
            cur = arbre_courant()
            arbre_id = cur.id if cur else None
        if arbre_id is None and user_id is not None:
            arbre_id = arbre_id_pour_user_id(user_id)

    if user_id is None:
        user_id = current_user.id if is_auth else 1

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
        if s.url_acte:
            val_url = s.url_acte.strip().replace('\r', '').replace('\n', '')
            if val_url:
                lines.append(f"1 _URL {val_url}")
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
