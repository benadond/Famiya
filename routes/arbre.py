import os
import uuid
from datetime import datetime

from flask import (
    Response, abort, flash, jsonify, redirect, render_template, request,
    send_from_directory, url_for, has_request_context,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from extensions import db
from forms import (
    DocumentForm, GedcomImportForm, PersonneForm, SourceForm, UnionForm,
)
from models import (
    CorrespondanceStatut, Document, FusionHistorique, Personne, Source, Union, ValeurRejetee, utcnow,
)
from services.arbre import (
    actions_autorisees_pour_personne, get_or_create_union,
    get_tree_chronology, get_tree_places,
)
from services.gedcom import generate_gedcom_content, parse_and_import_gedcom
from services.permissions import (
    admin_required, arbre_courant, arbre_id_pour_user_id,
    is_personne_contemporaine, peut, should_anonymize_person_for_public,
)
from services.scoring import normalize_text
from services.transcription import transcrire_acte_image

def get_person_choices(exclude_id=None, user_id=None, arbre_id=None):
    if arbre_id is None:
        if current_user.is_authenticated:
            cur = arbre_courant()
            arbre_id = cur.id if cur else arbre_id_pour_user_id(current_user.id)
        elif user_id:
            arbre_id = arbre_id_pour_user_id(user_id)
    personnes = Personne.query.filter_by(arbre_id=arbre_id).order_by(Personne.nom, Personne.prenom).all() if arbre_id else []
    choices = [(0, '-- Aucun / Inconnu --')]
    for p in personnes:
        if exclude_id is None or p.id != exclude_id:
            choices.append((p.id, f"{p.prenom} {p.nom} (ID: {p.id})"))
    return choices


def build_family_tree_data(target_person, gen_haut=2, gen_bas=2, user=None, arbre=None):
    if user is None and has_request_context() and getattr(current_user, 'is_authenticated', False):
        user = current_user
    if arbre is None and user and has_request_context():
        arbre = arbre_courant()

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

            actions = []
            if user:
                actions = [dict(a) for a in actions_autorisees_pour_personne(person, user, arbre)]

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
                'actions': actions,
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


def register_routes(app):
    @app.route('/api/arbre/data')
    @login_required
    def api_arbre_data():
        personne_id = request.args.get('id', type=int)
        user_id = request.args.get('user_id', type=int)
        gen_haut = request.args.get('gen_haut', default=2, type=int)
        gen_bas = request.args.get('gen_bas', default=2, type=int)

        if current_user.is_admin and user_id:
            arbre_id = arbre_id_pour_user_id(user_id)
            arbre = db.session.get(Arbre, arbre_id)
        else:
            arbre = arbre_courant()
            if not arbre or not peut(current_user, arbre, 'lecture'):
                abort(403)
            arbre_id = arbre.id
        if personne_id:
            personne = Personne.query.filter_by(id=personne_id, arbre_id=arbre_id).first()
        else:
            personne = Personne.query.filter_by(arbre_id=arbre_id).first()

        if not personne:
            return jsonify({'error': 'Personne introuvable', 'tree_persons': []}), 404

        tree_persons = build_family_tree_data(personne, gen_haut, gen_bas, user=current_user, arbre=arbre)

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
        personne_id = id or request.args.get('id', type=int) or request.args.get('racine', type=int)
        arbre = arbre_courant()
        if not arbre or not peut(current_user, arbre, 'lecture'):
            abort(403)

        if personne_id:
            if current_user.is_admin:
                personne = db.session.get(Personne, personne_id)
                if personne and personne.user_id != current_user.id:
                    return redirect(url_for('admin_user_tree', user_id=personne.user_id, id=personne.id))
            personne = Personne.query.filter_by(id=personne_id, arbre_id=arbre.id).first_or_404()
        else:
            personne = Personne.query.filter_by(arbre_id=arbre.id).first()

        if not personne:
            toutes_personnes = Personne.query.filter_by(arbre_id=arbre.id).order_by(Personne.nom, Personne.prenom).all()
            return render_template('index.html', toutes_personnes=toutes_personnes)

        gen_haut = request.args.get('gen_haut', 2, type=int)
        gen_bas = request.args.get('gen_bas', 2, type=int)
        gen_haut = max(1, min(4, gen_haut))
        gen_bas = max(1, min(4, gen_bas))

        tree_persons = build_family_tree_data(personne, gen_haut, gen_bas, user=current_user, arbre=arbre)
        tree_actions = {str(p['id']): p.get('actions', []) for p in tree_persons}
        toutes_personnes = Personne.query.filter_by(arbre_id=arbre.id).order_by(Personne.nom, Personne.prenom).all()

        return render_template(
            'arbre.html',
            personne=personne,
            toutes_personnes=toutes_personnes,
            gen_haut=gen_haut,
            gen_bas=gen_bas,
            tree_persons=tree_persons,
            tree_actions=tree_actions
        )

    @app.route('/personnes')
    @login_required
    def liste_personnes():
        arbre = arbre_courant()
        if not arbre or not peut(current_user, arbre, 'lecture'):
            abort(403)
        personnes = Personne.query.filter_by(arbre_id=arbre.id).order_by(Personne.nom, Personne.prenom).all()
        return render_template('personnes.html', personnes=personnes)

    @app.route('/mon-arbre/recherche')
    @login_required
    def recherche_mon_arbre():
        arbre = arbre_courant()
        if not arbre or not peut(current_user, arbre, 'lecture'):
            abort(403)
        q = normalize_text(request.args.get('q', ''))
        lieu = normalize_text(request.args.get('lieu', ''))
        statut = request.args.get('statut', '')
        sexe = request.args.get('sexe', '')
        avec_source = request.args.get('avec_source') == '1'

        query = Personne.query.filter_by(arbre_id=arbre.id)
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

    @app.route('/chronologie')
    @login_required
    def chronologie():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        chrono_data = get_tree_chronology(arbre)
        return render_template('chronologie.html', chrono=chrono_data, arbre=arbre)

    @app.route('/carte')
    @login_required
    def carte():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        lieux = get_tree_places(arbre)
        return render_template('carte.html', lieux=lieux, arbre=arbre)

    @app.route('/personne/<int:id>')
    @login_required
    def fiche_personne(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if current_user.is_admin:
            personne = db.get_or_404(Personne, id)
            if personne.user_id != current_user.id:
                return redirect(url_for('admin_user_personne_detail', user_id=personne.user_id, personne_id=personne.id))
            return render_template('personne.html', personne=personne)
        personne = Personne.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        return render_template('personne.html', personne=personne)

    @app.route('/personne/<int:id>/parents', methods=['GET', 'POST'])
    @login_required
    def definir_parents(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if request.method == 'POST':
            if not peut(current_user, arbre, 'modification'):
                abort(403)
        else:
            if not peut(current_user, arbre, 'lecture'):
                abort(403)
        personne = Personne.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()

        if request.method == 'POST':
            action = request.form.get('action')

            if action == 'retirer':
                personne.union_parentale_id = None
                personne.modifie_par_id = current_user.id
                personne.date_modification = utcnow()
                db.session.commit()
                flash(f"La filiation parentale de {personne.prenom} {personne.nom} a été retirée.", "success")
                return redirect(url_for('fiche_personne', id=id))

            elif action == 'rattacher_union':
                union_id = request.form.get('union_id', type=int)
                if union_id:
                    u = Union.query.filter_by(id=union_id, arbre_id=arbre.id).first()
                    if u:
                        personne.union_parentale_id = u.id
                        personne.modifie_par_id = current_user.id
                        personne.date_modification = utcnow()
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
                    parents_ids = [parent_id for parent_id in (pere_id, mere_id) if parent_id]
                    if Personne.query.filter(Personne.id.in_(parents_ids), Personne.arbre_id == arbre.id).count() != len(set(parents_ids)):
                        abort(404)
                    existing_union = get_or_create_union(pere_id, mere_id, type_u, user_id=current_user.id, arbre_id=arbre.id)
                    personne.union_parentale_id = existing_union.id
                    personne.modifie_par_id = current_user.id
                    personne.date_modification = utcnow()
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
                        arbre_id=arbre.id,
                        modifie_par_id=current_user.id,
                        prenom=nouveau_pere_prenom,
                        nom=nouveau_pere_nom,
                        sexe='M'
                    )
                    db.session.add(pere_obj)

                if nouveau_mere_prenom and nouveau_mere_nom:
                    mere_obj = Personne(
                        user_id=current_user.id,
                        arbre_id=arbre.id,
                        modifie_par_id=current_user.id,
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
                        user_id=current_user.id,
                        arbre_id=arbre.id
                    )
                    personne.union_parentale_id = new_union.id
                    personne.modifie_par_id = current_user.id
                    personne.date_modification = utcnow()
                    db.session.commit()

                    noms_crees = []
                    if pere_obj: noms_crees.append(f"{pere_obj.prenom} {pere_obj.nom}")
                    if mere_obj: noms_crees.append(f"{mere_obj.prenom} {mere_obj.nom}")

                    flash(f"Profil(s) créé(s) ({' et '.join(noms_crees)}) et rattaché(s) comme parents de {personne.prenom} {personne.nom}.", "success")
                    return redirect(url_for('fiche_personne', id=id))

        toutes_unions = Union.query.filter_by(arbre_id=arbre.id).all()
        toutes_personnes = Personne.query.filter(Personne.arbre_id == arbre.id, Personne.id != id).order_by(Personne.nom, Personne.prenom).all()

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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'ajout'):
            abort(403)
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
                nb_p, nb_f, nb_u, nb_s = parse_and_import_gedcom(temp_path, user_id=current_user.id, arbre_id=arbre.id)
            except Exception as e:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                flash(f"Erreur lors de l'analyse du fichier GEDCOM : {e}", "danger")
                return render_template('import.html', form=form)

            if os.path.exists(temp_path):
                os.remove(temp_path)

            return render_template('import_result.html', nb_personnes=nb_p, nb_filiations=nb_f, nb_unions=nb_u, nb_sources=nb_s)

        return render_template('import.html', form=form)

    # Route : Export GEDCOM
    @app.route('/export')
    @login_required
    def exporter_gedcom():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        masquer_vivants = request.args.get('masquer_vivants') in ['1', 'true', 'True', 'on']
        gedcom_data = generate_gedcom_content(user_id=current_user.id, masquer_vivants=masquer_vivants, arbre_id=arbre.id)
        filename = datetime.now().strftime('famiya-%Y-%m-%d.ged')
        return Response(
            gedcom_data,
            mimetype='application/x-gedcom; charset=utf-8',
            headers={'Content-Disposition': f'attachment; filename="{filename}"'}
        )

    # Route : Vider un arbre
    @app.route('/vider-mon-arbre', methods=['POST'])
    @app.route('/reinitialiser-base', methods=['POST'])
    @login_required
    def vider_mon_arbre():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not (current_user.is_admin or peut(current_user, arbre, 'suppression_arbre')):
            abort(403)
        try:
            user_sources = Source.query.filter_by(arbre_id=arbre.id).all()
            for src in user_sources:
                for doc in src.documents:
                    fpath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
                    if os.path.exists(fpath):
                        try:
                            os.remove(fpath)
                        except Exception:
                            pass

            CorrespondanceStatut.query.filter_by(arbre_id=arbre.id).delete()
            FusionHistorique.query.filter_by(arbre_id=arbre.id).delete()
            ValeurRejetee.query.filter(
                ValeurRejetee.personne_id.in_(
                    Personne.query.with_entities(Personne.id).filter_by(arbre_id=arbre.id)
                )
            ).delete(synchronize_session=False)
            Document.query.filter_by(arbre_id=arbre.id).delete()
            Source.query.filter_by(arbre_id=arbre.id).delete()
            Union.query.filter_by(arbre_id=arbre.id).delete()
            Personne.query.filter_by(arbre_id=arbre.id).delete()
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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'ajout'):
            abort(403)

        is_modal = (
            request.args.get('modal') in ('1', 'true') or
            request.form.get('modal') in ('1', 'true') or
            request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        )

        relation = request.args.get('relation') or request.form.get('relation')
        de_raw = request.args.get('de') or request.form.get('de')
        union_id_raw = request.args.get('union_id') or request.form.get('union_id')
        racine_raw = request.args.get('racine') or request.form.get('racine')

        racine = None
        if racine_raw:
            try:
                racine_id = int(racine_raw)
                if Personne.query.filter_by(id=racine_id, arbre_id=arbre.id).first():
                    racine = racine_id
            except (ValueError, TypeError):
                pass

        ref_personne = None
        target_union = None
        unions_disponibles = []
        contexte = None

        form = PersonneForm()

        if relation or de_raw:
            if not relation or not de_raw:
                abort(400)
            if relation not in ('parent', 'conjoint', 'frere_soeur', 'enfant'):
                abort(400)
            try:
                de_id = int(de_raw)
            except (ValueError, TypeError):
                abort(400)

            ref_personne = Personne.query.filter_by(id=de_id, arbre_id=arbre.id).first()
            if not ref_personne:
                abort(404)

            # Validation des règles métier
            if relation == 'parent':
                contexte = f"Ajouter un parent de {ref_personne.prenom} {ref_personne.nom}"
                up = ref_personne.union_parentale
                if up and up.conjoint1_id and up.conjoint2_id:
                    flash(f"{ref_personne.prenom} {ref_personne.nom} a déjà deux parents enregistrés.", "danger")
                    status_code = 422 if is_modal else 200
                    return render_template(
                        'personne_form.html',
                        form=form,
                        title=contexte,
                        contexte=contexte,
                        relation=relation,
                        ref_personne=ref_personne,
                        unions_disponibles=unions_disponibles,
                        union_id=None,
                        racine=racine,
                        is_modal=is_modal
                    ), status_code

            elif relation == 'conjoint':
                contexte = f"Ajouter un conjoint de {ref_personne.prenom} {ref_personne.nom}"

            elif relation == 'frere_soeur':
                contexte = f"Ajouter un frère ou une sœur de {ref_personne.prenom} {ref_personne.nom}"
                if not ref_personne.union_parentale_id:
                    flash("Ajoutez d'abord ses parents.", "danger")
                    status_code = 422 if is_modal else 200
                    return render_template(
                        'personne_form.html',
                        form=form,
                        title=contexte,
                        contexte=contexte,
                        relation=relation,
                        ref_personne=ref_personne,
                        unions_disponibles=unions_disponibles,
                        union_id=None,
                        racine=racine,
                        is_modal=is_modal
                    ), status_code

            elif relation == 'enfant':
                unions_disponibles = ref_personne.unions
                contexte = f"Ajouter un enfant de {ref_personne.prenom} {ref_personne.nom}"

            if union_id_raw:
                try:
                    u_id = int(union_id_raw)
                except (ValueError, TypeError):
                    abort(400)
                target_union = Union.query.filter_by(id=u_id, arbre_id=arbre.id).first()
                if not target_union or (target_union.conjoint1_id != ref_personne.id and target_union.conjoint2_id != ref_personne.id):
                    abort(400)
            elif relation == 'enfant':
                if len(unions_disponibles) == 1:
                    target_union = unions_disponibles[0]

        # Préremplissage GET
        if request.method == 'GET' and ref_personne:
            if relation in ('enfant', 'frere_soeur') and not form.nom.data:
                form.nom.data = ref_personne.nom

        if form.validate_on_submit():
            if relation == 'enfant' and ref_personne and len(unions_disponibles) > 1 and not target_union:
                flash("Veuillez sélectionner avec quel conjoint cet enfant a été conçu.", "danger")
                title = contexte or "Ajouter une personne"
                status_code = 422 if is_modal else 200
                return render_template(
                    'personne_form.html',
                    form=form,
                    title=title,
                    contexte=contexte,
                    relation=relation,
                    ref_personne=ref_personne,
                    unions_disponibles=unions_disponibles,
                    union_id=target_union.id if target_union else None,
                    racine=racine,
                    is_modal=is_modal
                ), status_code

            photo_filename = None
            if form.photo.data and hasattr(form.photo.data, 'filename') and form.photo.data.filename:
                f = form.photo.data
                ext = f.filename.rsplit('.', 1)[1].lower() if '.' in f.filename else ''
                if ext in ['jpg', 'jpeg', 'png', 'webp']:
                    s_name = secure_filename(f.filename)
                    photo_filename = f"photo_{uuid.uuid4().hex[:8]}_{s_name}"
                    f.save(os.path.join(app.config['UPLOAD_FOLDER'], photo_filename))

            try:
                personne = Personne(
                    user_id=current_user.id,
                    arbre_id=arbre.id,
                    modifie_par_id=current_user.id,
                    date_modification=utcnow(),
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
                db.session.flush()

                if relation and ref_personne:
                    if relation == 'parent':
                        up = ref_personne.union_parentale
                        if up:
                            p_ex = up.conjoint1 or up.conjoint2
                            if p_ex and p_ex.sexe == 'F' and personne.sexe == 'M':
                                up.conjoint1_id = personne.id
                                up.conjoint2_id = p_ex.id
                            elif up.conjoint1_id is None:
                                up.conjoint1_id = personne.id
                            else:
                                up.conjoint2_id = personne.id
                        else:
                            up = get_or_create_union(
                                c1_id=personne.id,
                                c2_id=None,
                                user_id=current_user.id,
                                arbre_id=arbre.id
                            )
                            ref_personne.union_parentale_id = up.id
                        ref_personne.modifie_par_id = current_user.id
                        ref_personne.date_modification = utcnow()

                    elif relation == 'conjoint':
                        type_u = request.form.get('type_union', 'mariage')
                        if type_u not in ('mariage', 'union_libre', 'pacte', 'autre'):
                            type_u = 'mariage'
                        date_u = request.form.get('date_union') or None
                        lieu_u = request.form.get('lieu_union') or None

                        if ref_personne.sexe == 'F' and personne.sexe == 'M':
                            c1_id = personne.id
                            c2_id = ref_personne.id
                        else:
                            c1_id = ref_personne.id
                            c2_id = personne.id

                        get_or_create_union(
                            c1_id=c1_id,
                            c2_id=c2_id,
                            type_union=type_u,
                            date_union=date_u,
                            lieu_union=lieu_u,
                            user_id=current_user.id,
                            arbre_id=arbre.id
                        )

                    elif relation == 'frere_soeur':
                        personne.union_parentale_id = ref_personne.union_parentale_id

                    elif relation == 'enfant':
                        if not target_union:
                            target_union = get_or_create_union(
                                c1_id=ref_personne.id,
                                c2_id=None,
                                user_id=current_user.id,
                                arbre_id=arbre.id
                            )
                        personne.union_parentale_id = target_union.id

                db.session.commit()

                if is_modal:
                    label_rel = {
                        'parent': 'Parent ajouté',
                        'conjoint': 'Conjoint ajouté',
                        'frere_soeur': 'Frère/sœur ajouté(e)',
                        'enfant': 'Enfant ajouté'
                    }.get(relation, 'Personne ajoutée')
                    return jsonify({
                        'success': True,
                        'message': f"{label_rel} : {personne.prenom} {personne.nom}",
                        'personne_id': personne.id,
                        'ref_personne_id': ref_personne.id if ref_personne else None,
                        'racine_id': racine or (ref_personne.id if ref_personne else personne.id)
                    })

                if ref_personne:
                    if racine:
                        return redirect(url_for('arbre_vue', id=ref_personne.id, racine=racine))
                    return redirect(url_for('arbre_vue', id=ref_personne.id))
                return redirect(url_for('fiche_personne', id=personne.id))

            except Exception:
                db.session.rollback()
                if photo_filename:
                    p_path = os.path.join(app.config['UPLOAD_FOLDER'], photo_filename)
                    if os.path.exists(p_path):
                        os.remove(p_path)
                raise

        title = contexte or "Ajouter une personne"
        status_code = 422 if (is_modal and request.method == 'POST') else 200
        return render_template(
            'personne_form.html',
            form=form,
            title=title,
            contexte=contexte,
            relation=relation,
            ref_personne=ref_personne,
            unions_disponibles=unions_disponibles,
            union_id=target_union.id if target_union else None,
            racine=racine,
            is_modal=is_modal
        ), status_code

    # Route : Modifier une personne
    @app.route('/personne/<int:id>/modifier', methods=['GET', 'POST'])
    @login_required
    def modifier_personne(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        personne = Personne.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()
        if not peut(current_user, arbre, 'modification'):
            abort(403)

        is_modal = (
            request.args.get('modal') in ('1', 'true') or
            request.form.get('modal') in ('1', 'true') or
            request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        )

        form = PersonneForm(obj=personne)

        if form.validate_on_submit():
            photo_filename = None
            if form.photo.data and hasattr(form.photo.data, 'filename') and form.photo.data.filename:
                f = form.photo.data
                ext = f.filename.rsplit('.', 1)[1].lower() if '.' in f.filename else ''
                if ext in ['jpg', 'jpeg', 'png', 'webp']:
                    s_name = secure_filename(f.filename)
                    photo_filename = f"photo_{uuid.uuid4().hex[:8]}_{s_name}"
                    f.save(os.path.join(app.config['UPLOAD_FOLDER'], photo_filename))

            try:
                if photo_filename:
                    if personne.photo:
                        old_path = os.path.join(app.config['UPLOAD_FOLDER'], personne.photo)
                        if os.path.exists(old_path):
                            try:
                                os.remove(old_path)
                            except Exception:
                                pass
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
                personne.date_modification = utcnow()
                db.session.commit()

                if is_modal:
                    return jsonify({
                        'success': True,
                        'message': f"Fiche modifiée : {personne.prenom} {personne.nom}",
                        'personne_id': personne.id,
                        'ref_personne_id': personne.id,
                        'racine_id': personne.id
                    })

                return redirect(url_for('fiche_personne', id=personne.id))

            except Exception:
                db.session.rollback()
                if photo_filename:
                    p_path = os.path.join(app.config['UPLOAD_FOLDER'], photo_filename)
                    if os.path.exists(p_path):
                        os.remove(p_path)
                raise

        status_code = 422 if (is_modal and request.method == 'POST') else 200
        return render_template(
            'personne_form.html',
            form=form,
            title=f"Modifier {personne.prenom} {personne.nom}",
            is_modal=is_modal
        ), status_code

    # Route : Supprimer une personne
    @app.route('/personne/<int:id>/supprimer', methods=['POST'])
    @login_required
    def supprimer_personne(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'suppression'):
            abort(403)
        personne = Personne.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()
        db.session.delete(personne)
        db.session.commit()
        return redirect(url_for('liste_personnes'))

    # Route : Ajouter une union
    @app.route('/personne/<int:id>/union/ajouter', methods=['GET', 'POST'])
    @login_required
    def ajouter_union(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'ajout'):
            abort(403)
        personne = Personne.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()
        form = UnionForm()
        form.conjoint_id.choices = get_person_choices(exclude_id=id, user_id=current_user.id, arbre_id=arbre.id)

        if form.validate_on_submit():
            conjoint2_id = form.conjoint_id.data if form.conjoint_id.data and form.conjoint_id.data > 0 else None

            union = get_or_create_union(
                c1_id=personne.id,
                c2_id=conjoint2_id,
                type_union=form.type_union.data,
                date_union=form.date_union.data,
                lieu_union=form.lieu_union.data,
                user_id=current_user.id,
                arbre_id=arbre.id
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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'suppression'):
            abort(403)
        union = Union.query.filter_by(id=union_id, arbre_id=arbre.id).first_or_404()
        redirect_id = request.args.get('redirect_personne_id')
        Personne.query.filter_by(arbre_id=arbre.id, union_parentale_id=union.id).update({'union_parentale_id': None})
        db.session.delete(union)
        db.session.commit()

        if redirect_id:
            return redirect(url_for('fiche_personne', id=redirect_id))
        return redirect(url_for('liste_personnes'))

    # Route : Ajouter une source
    @app.route('/personne/<int:id>/source/ajouter', methods=['GET', 'POST'])
    @login_required
    def ajouter_source(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'ajout'):
            abort(403)
        personne = Personne.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()
        form = SourceForm()

        if form.validate_on_submit():
            url_val = (form.url_acte.data or '').strip() or None
            source = Source(
                user_id=current_user.id,
                arbre_id=arbre.id,
                personne_id=personne.id,
                titre=form.titre.data,
                type_source=form.type_source.data,
                reference=form.reference.data,
                date_consultation=form.date_consultation.data,
                notes=form.notes.data,
                url_acte=url_val,
                created_at=utcnow()
            )
            db.session.add(source)
            db.session.commit()
            return redirect(url_for('fiche_personne', id=personne.id))

        return render_template('source_form.html', form=form, personne=personne)

    # Route : Modifier une source
    @app.route('/source/<int:id>/modifier', methods=['GET', 'POST'])
    @login_required
    def modifier_source(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        source = Source.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()
        if not peut(current_user, arbre, 'modification'):
            abort(403)
        form = SourceForm(obj=source)

        if form.validate_on_submit():
            source.titre = form.titre.data
            source.type_source = form.type_source.data
            source.reference = form.reference.data
            source.date_consultation = form.date_consultation.data
            source.notes = form.notes.data
            source.url_acte = (form.url_acte.data or '').strip() or None
            db.session.commit()
            return redirect(url_for('fiche_personne', id=source.personne_id))

        return render_template('source_form.html', form=form, personne=source.personne, source=source)

    # Route : Supprimer une source
    @app.route('/source/<int:source_id>/supprimer', methods=['POST'])
    @login_required
    def supprimer_source(source_id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'suppression'):
            abort(403)
        source = Source.query.filter_by(id=source_id, arbre_id=arbre.id).first_or_404()
        personne_id = source.personne_id
        for doc in source.documents:
            fpath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
            if os.path.exists(fpath):
                try:
                    os.remove(fpath)
                except Exception:
                    pass
        db.session.delete(source)
        db.session.commit()
        return redirect(url_for('fiche_personne', id=personne_id))

    # Route : Joindre un document à une source
    @app.route('/source/<int:id>/document/ajouter', methods=['GET', 'POST'])
    @login_required
    def ajouter_document(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'ajout'):
            abort(403)
        source = Source.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()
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
                arbre_id=arbre.id,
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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'suppression'):
            abort(403)
        doc = Document.query.filter_by(id=doc_id, arbre_id=arbre.id).first_or_404()
        source = doc.source
        personne_id = source.personne_id if source else None

        filepath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
        if os.path.exists(filepath):
            try:
                os.remove(filepath)
            except Exception:
                pass

        db.session.delete(doc)
        if source and getattr(source, 'personne_id', None) == 0 and len(source.documents) <= 1:
            db.session.delete(source)
        db.session.commit()
        flash("Acte supprimé avec succès.", "success")

        next_page = request.form.get('next')
        if next_page and next_page.startswith('/'):
            return redirect(next_page)
        if personne_id and personne_id > 0:
            return redirect(url_for('fiche_personne', id=personne_id))
        return redirect(url_for('atelier_transcription'))

    # Route : Atelier de transcription d'un document
    @app.route('/document/<int:doc_id>/transcription', methods=['GET', 'POST'])
    @login_required
    def transcription_document(doc_id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        doc = Document.query.filter_by(id=doc_id, arbre_id=arbre.id).first_or_404()

        if request.method == 'POST':
            if not peut(current_user, arbre, 'modification'):
                abort(403)
            doc.transcription = request.form.get('transcription', '').strip()
            db.session.commit()
            flash("Transcription enregistrée avec succès.", "success")
            return redirect(url_for('transcription_document', doc_id=doc.id))

        if not peut(current_user, arbre, 'lecture'):
            abort(403)

        source = doc.source
        personne = source.personne if source and source.personne_id and source.personne_id > 0 else None
        peut_modifier = peut(current_user, arbre, 'modification')
        peut_supprimer = peut(current_user, arbre, 'suppression')
        toutes_personnes = Personne.query.filter_by(arbre_id=arbre.id).order_by(Personne.nom, Personne.prenom).all()

        return render_template(
            'transcription.html',
            doc=doc,
            source=source,
            personne=personne,
            arbre=arbre,
            peut_modifier=peut_modifier,
            peut_supprimer=peut_supprimer,
            toutes_personnes=toutes_personnes
        )

    # Route : Rattacher ou dissocier un document d'une personne
    @app.route('/document/<int:doc_id>/rattacher', methods=['POST'])
    @login_required
    def rattacher_document(doc_id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'modification'):
            abort(403)
        doc = Document.query.filter_by(id=doc_id, arbre_id=arbre.id).first_or_404()

        action = request.form.get('action')
        if action == 'creer':
            nom = (request.form.get('nom') or '').strip()
            prenom = (request.form.get('prenom') or '').strip()
            if not nom and not prenom:
                flash("Veuillez renseigner au moins un nom ou un prénom.", "danger")
                return redirect(url_for('transcription_document', doc_id=doc.id))

            sexe = request.form.get('sexe', 'M')
            if sexe not in ['M', 'F']:
                sexe = 'M'
            date_naissance = (request.form.get('date_naissance') or '').strip() or None
            lieu_naissance = (request.form.get('lieu_naissance') or '').strip() or None

            nouvelle_personne = Personne(
                user_id=current_user.id,
                arbre_id=arbre.id,
                modifie_par_id=current_user.id,
                date_modification=utcnow(),
                nom=nom or 'Inconnu',
                prenom=prenom or 'Inconnu',
                sexe=sexe,
                date_naissance=date_naissance,
                lieu_naissance=lieu_naissance,
                statut_vital='decede' if (date_naissance and any(c.isdigit() for c in date_naissance)) else 'vivant'
            )
            db.session.add(nouvelle_personne)
            db.session.flush()

            doc.source.personne_id = nouvelle_personne.id
            doc.source.titre = f"Acte d'archive — {nouvelle_personne.prenom} {nouvelle_personne.nom}"
            db.session.commit()
            flash(f"La fiche de {nouvelle_personne.prenom} {nouvelle_personne.nom} a été créée dans l'arbre et l'acte y est rattaché.", "success")
            return redirect(url_for('transcription_document', doc_id=doc.id))

        personne_id = request.form.get('personne_id')

        if personne_id and personne_id.isdigit() and int(personne_id) > 0:
            personne = Personne.query.filter_by(id=int(personne_id), arbre_id=arbre.id).first_or_404()
            doc.source.personne_id = personne.id
            doc.source.titre = f"Acte d'archive — {personne.prenom} {personne.nom}"
            flash(f"L'acte a été rattaché à {personne.prenom} {personne.nom}.", "success")
        else:
            doc.source.personne_id = 0
            doc.source.titre = f"Acte d'archive — {doc.nom_original}"
            flash("L'acte est désormais un document autonome (non rattaché).", "info")

        db.session.commit()
        return redirect(url_for('transcription_document', doc_id=doc.id))

    # Route AJAX : Transcrire un document avec l'IA
    @app.route('/document/<int:doc_id>/transcrire-ia', methods=['POST'])
    @login_required
    def transcrire_ia_document(doc_id):
        arbre = arbre_courant()
        if not arbre:
            return jsonify({'success': False, 'error': "Arbre introuvable."}), 404
        doc = Document.query.filter_by(id=doc_id, arbre_id=arbre.id).first()
        if not doc:
            return jsonify({'success': False, 'error': "Document introuvable."}), 404
        if not peut(current_user, arbre, 'modification'):
            return jsonify({'success': False, 'error': "Vous n'avez pas le droit de modifier cet arbre."}), 403

        req_data = request.get_json(silent=True) or {}
        mode = req_data.get('mode', 'equilibre')
        user_indices = (req_data.get('indices') or '').strip()

        # Repères généalogiques pour enrichir et fiabiliser la transcription
        contexte_parts = []
        if user_indices:
            contexte_parts.append(f"Indices / repères saisis par l'utilisateur : {user_indices}")

        source = doc.source
        personne = source.personne if source and source.personne_id and source.personne_id > 0 else None
        if personne:
            contexte_parts.append(f"Individu rattaché : {personne.nom} {personne.prenom}")
            if personne.date_naissance or personne.lieu_naissance:
                contexte_parts.append(f"Naissance estimée : {personne.date_naissance or ''} à {personne.lieu_naissance or ''}".strip())
            if personne.date_deces or personne.lieu_deces:
                contexte_parts.append(f"Décès estimé : {personne.date_deces or ''} à {personne.lieu_deces or ''}".strip())
            if personne.pere:
                contexte_parts.append(f"Père : {personne.pere.nom} {personne.pere.prenom}")
            if personne.mere:
                contexte_parts.append(f"Mère : {personne.mere.nom} {personne.mere.prenom}")
            for u in getattr(personne, 'unions', []):
                conjoint = u.conjoint_de(personne)
                if conjoint:
                    contexte_parts.append(f"Conjoint(e) dans l'arbre : {conjoint.nom} {conjoint.prenom}")
        if source:
            if source.titre:
                contexte_parts.append(f"Titre de l'acte : {source.titre}")
            if source.reference:
                contexte_parts.append(f"Cote / registre d'archives : {source.reference}")

        contexte = "\n".join(contexte_parts) if contexte_parts else None

        filepath = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
        res = transcrire_acte_image(filepath, doc.mimetype, contexte=contexte, mode=mode)

        if res.get('success'):
            doc.transcription = res['transcription']
            db.session.commit()
            return jsonify({'success': True, 'transcription': doc.transcription})
        else:
            return jsonify({'success': False, 'error': res.get('error', "Erreur de transcription.")}), 400

    # Route : Transcrire un acte (upload direct ou test)
    @app.route('/transcription', methods=['GET', 'POST'])
    @login_required
    def atelier_transcription():
        arbre = arbre_courant()
        if not arbre:
            abort(404)

        if request.method == 'POST':
            if not peut(current_user, arbre, 'ajout'):
                abort(403)

            f = request.files.get('fichier')
            if not f or not f.filename:
                flash("Veuillez sélectionner une image d'acte.", "danger")
                return redirect(url_for('atelier_transcription'))

            nom_original = secure_filename(f.filename)
            ext = os.path.splitext(nom_original)[1].lower()
            if ext not in ('.jpg', '.jpeg', '.png', '.webp'):
                flash("Format d'image non supporté (utilisez JPG, PNG ou WebP).", "danger")
                return redirect(url_for('atelier_transcription'))

            personne_id = request.form.get('personne_id')
            personne = None
            if personne_id and personne_id.isdigit() and int(personne_id) > 0:
                personne = Personne.query.filter_by(id=int(personne_id), arbre_id=arbre.id).first()

            unique_name = f"{uuid.uuid4().hex[:10]}{ext}"
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_name)
            f.save(filepath)

            # Créer la source d'archive (rattachée à une personne ou autonome)
            titre_source = f"Acte d'archive — {personne.prenom} {personne.nom}" if personne else f"Acte autonome — {nom_original}"
            personne_id_val = personne.id if personne else 0

            source = Source(
                user_id=current_user.id,
                arbre_id=arbre.id,
                personne_id=personne_id_val,
                titre=titre_source,
                type_source='acte',
                notes="Document importé pour transcription paléographique."
            )
            db.session.add(source)
            db.session.flush()

            doc = Document(
                user_id=current_user.id,
                arbre_id=arbre.id,
                source_id=source.id,
                nom_fichier=unique_name,
                nom_original=nom_original,
                mimetype=f.mimetype or 'image/jpeg',
                date_upload=datetime.now().strftime("%d/%m/%Y à %H:%M")
            )
            db.session.add(doc)
            db.session.commit()

            flash("Acte ajouté avec succès. Vous pouvez maintenant le transcrire.", "success")
            return redirect(url_for('transcription_document', doc_id=doc.id))

        if not peut(current_user, arbre, 'lecture'):
            abort(403)

        personnes = Personne.query.filter_by(arbre_id=arbre.id).order_by(Personne.nom, Personne.prenom).all()
        # Documents récents avec image
        docs_recents = (
            Document.query.filter_by(arbre_id=arbre.id)
            .join(Source)
            .order_by(Document.id.desc())
            .limit(12)
            .all()
        )
        docs_images = [d for d in docs_recents if d.is_image]

        return render_template(
            'transcription_hub.html',
            arbre=arbre,
            personnes=personnes,
            docs_images=docs_images,
            peut_ajouter=peut(current_user, arbre, 'ajout'),
            peut_supprimer=peut(current_user, arbre, 'suppression')
        )

    # Route : Servir les fichiers uploadés (photos, documents)
    @app.route('/uploads/<path:filename>')
    def servir_upload(filename):
        # Sécurisation anti-path-traversal
        clean_name = os.path.basename(filename)
        if not clean_name or '..' in filename or filename.startswith('/') or filename.startswith('\\'):
            abort(404)

        upload_folder = app.config['UPLOAD_FOLDER']
        safe_path = os.path.abspath(os.path.join(upload_folder, clean_name))
        safe_prefix = os.path.abspath(upload_folder) + os.sep
        if not safe_path.startswith(safe_prefix) or not os.path.isfile(safe_path):
            abort(404)

        personne = Personne.query.filter_by(photo=clean_name).first()
        doc = Document.query.filter_by(nom_fichier=clean_name).first() if not personne else None

        if not personne and not doc:
            abort(404)

        arbre = personne.arbre if personne else doc.arbre

        # (a) Utilisateur connecté et membre de l'arbre avec droit de lecture
        if current_user.is_authenticated:
            if current_user.is_admin or (arbre and peut(current_user, arbre, 'lecture')):
                return send_from_directory(upload_folder, clean_name)

        # Les documents sources sont des pièces d'archives privées (seuls les membres y accèdent)
        if doc:
            abort(404)

        # (b) Visiteur public : réservé aux photos de profil de fiches publiques
        if not personne:
            abort(404)

        if personne.statut_vital == 'vivant' or is_personne_contemporaine(personne):
            abort(404)

        if should_anonymize_person_for_public(personne):
            abort(404)

        return send_from_directory(upload_folder, clean_name)

    @app.route('/static/uploads/<path:filename>')
    def rediriger_ancien_upload(filename):
        return redirect(url_for('servir_upload', filename=filename))
