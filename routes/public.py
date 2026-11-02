import os

from flask import (
    abort, flash, jsonify, redirect, render_template, request,
    send_from_directory, url_for,
)
from extensions import db
from models import Arbre, Personne, User
from routes.arbre import build_family_tree_data
from services.permissions import should_anonymize_person_for_public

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
        p_obj = db.session.get(Personne, p_data['id'])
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


def register_routes(app):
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
        personne = db.get_or_404(Personne, id)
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

        personne = db.session.get(Personne, personne_id)

        # Sécurité stricte : Vérifier que le propriétaire de l'arbre autorise le partage public et n'a pas rendu tout son arbre privé
        if not personne or not personne.arbre or not personne.arbre.proprietaire.partage_correspondances or getattr(personne.arbre.proprietaire, 'arbre_tout_prive', False):
            flash("Cet arbre est privé ou le propriétaire n'a pas activé le partage public.", "danger")
            return redirect(url_for('recherche_publique'))

        if should_anonymize_person_for_public(personne):
            flash("Cette personne est confidentielle ou contemporaine et ne peut pas être affichée publiquement.", "warning")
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

        personne = db.session.get(Personne, personne_id)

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
