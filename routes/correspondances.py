import json
from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from extensions import db
from models import (
    Arbre, CorrespondanceStatut, FusionHistorique, Personne, Source, Union,
    User, ValeurRejetee,
)
from services.arbre import cleanup_duplicate_unions, serialize_personne
from services.permissions import arbre_courant, arbre_pour_utilisateur, peut
from services.scoring import compare_persons

def find_tree_matches(user_or_arbre=None):
    if isinstance(user_or_arbre, Arbre):
        arbre = user_or_arbre
    elif isinstance(user_or_arbre, User):
        arbre = arbre_courant() if arbre_courant() else arbre_pour_utilisateur(user_or_arbre)
    else:
        arbre = arbre_courant()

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


def find_internal_duplicates(user_or_arbre=None):
    if isinstance(user_or_arbre, Arbre):
        arbre = user_or_arbre
    elif isinstance(user_or_arbre, User):
        arbre = arbre_courant() if arbre_courant() else arbre_pour_utilisateur(user_or_arbre)
    else:
        arbre = arbre_courant()

    if not arbre:
        return []

    my_persons = Personne.query.filter_by(arbre_id=arbre.id).order_by(Personne.id).all()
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


def register_routes(app):
    @app.route('/correspondances')
    @login_required
    def correspondances():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        matches = find_tree_matches(arbre)
        nouveaux_matches = [m for m in matches if m['statut'] == 'nouveau']
        anciens_matches = [m for m in matches if m['statut'] != 'nouveau']
        return render_template('correspondances.html', nouveaux_matches=nouveaux_matches, anciens_matches=anciens_matches, total_matches=len(matches))

    @app.route('/correspondance/<int:my_person_id>/<int:other_person_id>')
    @login_required
    def correspondance_detail(my_person_id, other_person_id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre.id).first_or_404()
        other_person = Personne.query.get_or_404(other_person_id)

        if other_person.arbre_id == arbre.id or not other_person.arbre or not other_person.arbre.proprietaire or not other_person.arbre.proprietaire.partage_correspondances:
            flash("Cet arbre ne participe pas au partage des correspondances.", "danger")
            return redirect(url_for('correspondances'))

        match_res = compare_persons(my_person, other_person)
        if not match_res:
            flash("Correspondance introuvable ou trop éloignée.", "warning")
            return redirect(url_for('correspondances'))

        statut_record = CorrespondanceStatut.query.filter_by(
            arbre_id=arbre.id,
            my_person_id=my_person.id,
            other_person_id=other_person.id
        ).first()

        match_res['statut'] = statut_record.statut if statut_record else 'nouveau'
        if not peut(current_user, arbre, 'modification'):
            for k, f in match_res.get('field_info', {}).items():
                if k not in ('pere', 'mere'):
                    f['show_actions'] = False
        if not peut(current_user, arbre, 'ajout'):
            for k in ('pere', 'mere'):
                if k in match_res.get('field_info', {}):
                    match_res['field_info'][k]['show_actions'] = False
        return render_template('correspondance_detail.html', m=match_res)

    @app.route('/correspondance/statut', methods=['POST'])
    @login_required
    def changer_statut_correspondance():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'modification'):
            abort(403)
        my_person_id = request.form.get('my_person_id', type=int)
        other_person_id = request.form.get('other_person_id', type=int)
        statut = request.form.get('statut', '').strip()

        if not my_person_id or not other_person_id or statut not in ['nouveau', 'confirme', 'decline']:
            flash("Mise à jour de statut invalide.", "danger")
            return redirect(url_for('correspondances'))

        Personne.query.filter_by(id=my_person_id, arbre_id=arbre.id).first_or_404()

        record = CorrespondanceStatut.query.filter_by(
            arbre_id=arbre.id,
            my_person_id=my_person_id,
            other_person_id=other_person_id
        ).first()

        if not record:
            record = CorrespondanceStatut(
                user_id=current_user.id,
                arbre_id=arbre.id,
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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'modification'):
            abort(403)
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

        my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre.id).first()
        if not my_person:
            flash("Personne non trouvée dans votre arbre.", "danger")
            return redirect(url_for('correspondances'))

        other_person = Personne.query.get(other_person_id)
        if not other_person or other_person.arbre_id == arbre.id or not other_person.arbre or not other_person.arbre.proprietaire.partage_correspondances:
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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'ajout'):
            abort(403)
        my_person_id = request.form.get('my_person_id', type=int)
        target_parent_id = request.form.get('target_parent_id', type=int)
        role = request.form.get('role', '').strip()

        if not my_person_id or not target_parent_id or role not in ['pere', 'mere']:
            flash("Demande d'ajout de parent invalide.", "danger")
            return redirect(url_for('correspondances'))

        my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre.id).first()
        if not my_person:
            flash("Personne non trouvée dans votre arbre.", "danger")
            return redirect(url_for('correspondances'))

        target_parent = Personne.query.get(target_parent_id)
        if not target_parent or target_parent.arbre_id == arbre.id or not target_parent.arbre or not target_parent.arbre.proprietaire.partage_correspondances:
            flash("Accès non autorisé aux données de l'autre arbre.", "danger")
            return redirect(url_for('correspondances'))

        new_parent = Personne(
            user_id=current_user.id,
            arbre_id=arbre.id,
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
                arbre_id=arbre.id,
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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'modification'):
            abort(403)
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

        my_person = Personne.query.filter_by(id=my_person_id, arbre_id=arbre.id).first_or_404()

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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'modification'):
            abort(403)
        rejet = ValeurRejetee.query.get_or_404(id)
        if not rejet.personne or rejet.personne.arbre_id != arbre.id:
            abort(404)
        p_id = rejet.personne_id
        val = rejet.valeur_rejetee
        db.session.delete(rejet)
        db.session.commit()
        flash(f"Le rejet de la valeur \"{val}\" a été annulé.", "success")
        return redirect(request.referrer or url_for('fiche_personne', id=p_id))

    @app.route('/doublons')
    @login_required
    def liste_doublons():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        duplicates = find_internal_duplicates(arbre)
        return render_template('doublons.html', duplicates=duplicates)

    @app.route('/doublon/fusionner', methods=['GET', 'POST'])
    @login_required
    def fusionner_doublon():
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'validation_fusions'):
            abort(403)
        p1_id = request.args.get('p1_id', type=int) or request.form.get('p1_id', type=int)
        p2_id = request.args.get('p2_id', type=int) or request.form.get('p2_id', type=int)

        if not p1_id or not p2_id or p1_id == p2_id:
            flash("Sélection de doublons invalide.", "danger")
            return redirect(url_for('liste_doublons'))

        p1 = Personne.query.filter_by(id=p1_id, arbre_id=arbre.id).first_or_404()
        p2 = Personne.query.filter_by(id=p2_id, arbre_id=arbre.id).first_or_404()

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
                arbre_id=arbre.id,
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
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'lecture'):
            abort(403)
        fusions = FusionHistorique.query.filter_by(arbre_id=arbre.id).order_by(FusionHistorique.created_at.desc()).all()
        return render_template('fusions_recentes.html', fusions=fusions)

    @app.route('/fusion/<int:id>/annuler', methods=['POST'])
    @login_required
    def annuler_fusion(id):
        arbre = arbre_courant()
        if not arbre:
            abort(404)
        if not peut(current_user, arbre, 'validation_fusions'):
            abort(403)
        fusion = FusionHistorique.query.filter_by(id=id, arbre_id=arbre.id).first_or_404()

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
                restored_p = Personne(user_id=current_user.id, arbre_id=arbre.id)
                for f in fields_to_copy:
                    if f in remove_data:
                        setattr(restored_p, f, remove_data[f])
            else:
                restored_p = Personne(id=remove_id, user_id=current_user.id, arbre_id=arbre.id)
                for f in fields_to_copy:
                    if f in remove_data:
                        setattr(restored_p, f, remove_data[f])

            restored_p.modifie_par_id = current_user.id
            restored_p.date_modification = datetime.utcnow()
            db.session.add(restored_p)
            db.session.flush()

            # Rétablir les valeurs de keep_p
            keep_p = Personne.query.filter_by(id=keep_data['id'], arbre_id=arbre.id).first()
            if keep_p:
                for f in fields_to_copy:
                    if f in keep_data:
                        setattr(keep_p, f, keep_data[f])
                keep_p.modifie_par_id = current_user.id
                keep_p.date_modification = datetime.utcnow()

            # Rétablir les sources rattachées à remove_p
            for s_id in snapshot.get('transferred_source_ids', []):
                source = Source.query.filter_by(id=s_id, arbre_id=arbre.id).first()
                if source:
                    source.personne_id = restored_p.id

            # Rétablir les unions de remove_p
            for u_info in snapshot.get('unions_remove', []):
                u = Union.query.filter_by(id=u_info['id'], arbre_id=arbre.id).first()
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
                        arbre_id=arbre.id,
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
