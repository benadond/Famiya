import os
from datetime import datetime

from flask import Response, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from extensions import db
from models import (
    Arbre, ArbreMembre, CorrespondanceStatut, Document, Invitation, Personne,
    Source, Union, User, ValeurRejetee,
)
from routes.arbre import build_family_tree_data
from services.gedcom import generate_gedcom_content
from services.permissions import admin_required, arbre_id_pour_user_id

def register_routes(app):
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
        target_user = db.get_or_404(User, user_id)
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

        target_arbre = db.session.get(Arbre, arbre_id)
        tree_persons = build_family_tree_data(personne, gen_haut, gen_bas, user=current_user, arbre=target_arbre)
        tree_actions = {str(p['id']): p.get('actions', []) for p in tree_persons}
        toutes_personnes = Personne.query.filter_by(arbre_id=arbre_id).order_by(Personne.nom, Personne.prenom).all()

        return render_template(
            'arbre.html',
            personne=personne,
            toutes_personnes=toutes_personnes,
            gen_haut=gen_haut,
            gen_bas=gen_bas,
            tree_persons=tree_persons,
            tree_actions=tree_actions,
            admin_view_user=target_user
        )

    @app.route('/admin/user/<int:user_id>/personnes')
    @login_required
    @admin_required
    def admin_user_personnes(user_id):
        target_user = db.get_or_404(User, user_id)
        personnes = Personne.query.filter_by(arbre_id=arbre_id_pour_user_id(target_user.id)).order_by(Personne.nom, Personne.prenom).all()
        return render_template('personnes.html', personnes=personnes, admin_view_user=target_user)

    @app.route('/admin/user/<int:user_id>/export')
    @login_required
    @admin_required
    def admin_user_export_gedcom(user_id):
        target_user = db.get_or_404(User, user_id)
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
        target_user = db.get_or_404(User, user_id)
        personne = Personne.query.filter_by(id=personne_id, arbre_id=arbre_id_pour_user_id(target_user.id)).first_or_404()
        return render_template('personne.html', personne=personne, admin_view_user=target_user)

    @app.route('/admin/user/<int:user_id>/supprimer', methods=['POST'])
    @login_required
    @admin_required
    def admin_supprimer_user(user_id):
        target_user = db.get_or_404(User, user_id)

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

        arbres_possedes = Arbre.query.filter_by(proprietaire_id=target_user.id).all()
        arbres_ids = [a.id for a in arbres_possedes]
        if arbres_ids:
            Invitation.query.filter(Invitation.arbre_id.in_(arbres_ids)).delete(synchronize_session=False)
            ArbreMembre.query.filter(ArbreMembre.arbre_id.in_(arbres_ids)).delete(synchronize_session=False)
        Invitation.query.filter((Invitation.cree_par_id == target_user.id) | (Invitation.utilisee_par_id == target_user.id)).delete(synchronize_session=False)
        ArbreMembre.query.filter_by(user_id=target_user.id).delete(synchronize_session=False)
        if arbres_ids:
            Arbre.query.filter(Arbre.id.in_(arbres_ids)).delete(synchronize_session=False)

        db.session.delete(target_user)
        db.session.commit()

        flash(f"✅ L'utilisateur {nom_del} ({email_del}) et l'intégralité de ses données ont été supprimés de la base de données.", "success")
        return redirect(url_for('admin_dashboard'))

    @app.route('/admin/user/<int:user_id>/vider-arbre', methods=['POST'])
    @login_required
    @admin_required
    def admin_vider_user_tree(user_id):
        target_user = db.get_or_404(User, user_id)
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
        target_user = db.get_or_404(User, user_id)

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
