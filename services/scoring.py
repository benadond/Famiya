import re
import unicodedata
from difflib import SequenceMatcher

from models import ValeurRejetee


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
