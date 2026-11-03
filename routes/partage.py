from datetime import datetime, timezone

from flask import abort, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required

from extensions import db
from models import Arbre, ArbreMembre, Invitation, ROLES_INVITATION
from services.permissions import arbre_courant, peut, role_dans_arbre

def arbre_gerable():
    """Arbre courant si l'utilisateur a le droit 'gestion_membres' (403 si membre sans droit, 404 si non-membre)."""
    arbre = arbre_courant()
    if not arbre or not role_dans_arbre(current_user, arbre):
        abort(404)
    if not peut(current_user, arbre, 'gestion_membres'):
        abort(403)
    return arbre


def page_membres(arbre, lien=None):
    membres = ArbreMembre.query.filter_by(arbre_id=arbre.id).order_by(ArbreMembre.created_at, ArbreMembre.id).all()
    invitations = [i for i in Invitation.query.filter_by(arbre_id=arbre.id).order_by(Invitation.created_at.desc()) if i.valide]
    return render_template('membres.html', arbre=arbre, membres=membres, invitations=invitations,
                           roles=ROLES_INVITATION, lien=lien)


def membre_modifiable(arbre, membre_id):
    membre = ArbreMembre.query.filter_by(id=membre_id, arbre_id=arbre.id).first_or_404()
    if membre.role == 'proprietaire':
        abort(403)
    return membre


def register_routes(app):
    @app.context_processor
    def injecter_contexte_arbre():
        from services.arbre import actions_autorisees_pour_personne
        if not current_user.is_authenticated:
            return {
                'arbre_courant': None,
                'role_arbre_courant': None,
                'mes_arbres_membres': [],
                'arbre_proprietaire_id': None,
                'peut_gerer_membres': False,
                'peut': lambda *args: False,
                'actions_autorisees_pour_personne': lambda p, u=None, a=None: [],
            }
        cur_arbre = arbre_courant()
        role_actuel = role_dans_arbre(current_user, cur_arbre) if cur_arbre else None
        membres = (
            ArbreMembre.query.filter_by(user_id=current_user.id)
            .join(Arbre, ArbreMembre.arbre_id == Arbre.id)
            .order_by(
                db.case((ArbreMembre.role == 'proprietaire', 0), else_=1),
                Arbre.nom
            )
            .all()
        )
        arbre_proprio = next((m.arbre for m in membres if m.role == 'proprietaire'), None)

        def peut_helper(action_or_user, arbre=None, action=None):
            if arbre is None and action is None:
                return peut(current_user, cur_arbre, action_or_user)
            return peut(action_or_user, arbre, action)

        return {
            'arbre_courant': cur_arbre,
            'role_arbre_courant': role_actuel,
            'mes_arbres_membres': membres,
            'arbre_proprietaire_id': arbre_proprio.id if arbre_proprio else (cur_arbre.id if cur_arbre else None),
            'peut_gerer_membres': peut(current_user, cur_arbre, 'gestion_membres'),
            'peut': peut_helper,
            'actions_autorisees_pour_personne': lambda p, u=current_user, a=cur_arbre: actions_autorisees_pour_personne(p, u, a),
        }

    @app.route('/arbre/membres')
    @login_required
    def membres_arbre():
        return page_membres(arbre_gerable())

    @app.route('/arbre/membres/inviter', methods=['POST'])
    @login_required
    def inviter_membre():
        arbre = arbre_gerable()
        role = request.form.get('role')
        if role not in ROLES_INVITATION:
            flash("Rôle invalide.", "danger")
            return redirect(url_for('membres_arbre'))
        _, token = Invitation.creer(arbre, role, current_user)
        db.session.commit()
        # Rendu direct (pas de redirection) : le lien en clair n'est ni stocké ni rejouable.
        return page_membres(arbre, lien=url_for('accepter_invitation', token=token, _external=True))

    @app.route('/arbre/membres/invitations/<int:invitation_id>/revoquer', methods=['POST'])
    @login_required
    def revoquer_invitation(invitation_id):
        arbre = arbre_gerable()
        invitation = Invitation.query.filter_by(id=invitation_id, arbre_id=arbre.id).first_or_404()
        invitation.revoquee = True
        db.session.commit()
        flash("Invitation révoquée.", "success")
        return redirect(url_for('membres_arbre'))

    @app.route('/arbre/membres/<int:membre_id>/role', methods=['POST'])
    @login_required
    def changer_role_membre(membre_id):
        membre = membre_modifiable(arbre_gerable(), membre_id)
        role = request.form.get('role')
        if role not in ROLES_INVITATION:
            flash("Rôle invalide.", "danger")
        else:
            membre.role = role
            db.session.commit()
            flash("Rôle mis à jour.", "success")
        return redirect(url_for('membres_arbre'))

    @app.route('/arbre/membres/<int:membre_id>/retirer', methods=['POST'])
    @login_required
    def retirer_membre(membre_id):
        membre = membre_modifiable(arbre_gerable(), membre_id)
        db.session.delete(membre)
        db.session.commit()
        flash("Membre retiré de l'arbre.", "success")
        return redirect(url_for('membres_arbre'))

    @app.route('/invitation/<token>', methods=['GET', 'POST'])
    @login_required
    def accepter_invitation(token):
        invitation = Invitation.par_token(token)
        if not invitation or not invitation.valide:
            # Même réponse pour inexistant, expiré, utilisé ou révoqué.
            return render_template('invitation.html', erreur="Ce lien d'invitation est invalide ou a expiré."), 404
        arbre = invitation.arbre
        if arbre.proprietaire_id == current_user.id:
            return render_template('invitation.html', erreur="Vous êtes le propriétaire de cet arbre."), 400
        if role_dans_arbre(current_user, arbre):
            return render_template('invitation.html', erreur="Vous êtes déjà membre de cet arbre."), 400

        if request.method == 'POST':
            # UPDATE conditionnel : deux acceptations simultanées ne peuvent pas toutes deux réussir.
            maintenant = datetime.now(timezone.utc).replace(tzinfo=None)
            pris = Invitation.query.filter(
                Invitation.id == invitation.id, Invitation.utilisee_par_id.is_(None),
                Invitation.revoquee.is_(False), Invitation.expire_le > maintenant,
            ).update({'utilisee_par_id': current_user.id, 'utilisee_le': maintenant}, synchronize_session=False)
            if pris != 1:
                db.session.rollback()
                return render_template('invitation.html', erreur="Ce lien d'invitation est invalide ou a expiré."), 404
            db.session.add(ArbreMembre(arbre_id=arbre.id, user_id=current_user.id, role=invitation.role))
            db.session.commit()
            flash(f"Vous avez rejoint « {arbre.nom} » en tant que {invitation.role}.", "success")
            return redirect(url_for('arbres_partages'))

        return render_template('invitation.html', invitation=invitation, arbre=arbre)

    @app.route('/arbres-partages')
    @login_required
    def arbres_partages():
        membres = (ArbreMembre.query.filter(ArbreMembre.user_id == current_user.id, ArbreMembre.role != 'proprietaire')
                   .order_by(ArbreMembre.created_at).all())
        return render_template('arbres_partages.html', membres=membres)

    @app.route('/arbre/selectionner', methods=['POST'])
    @login_required
    def selectionner_arbre():
        arbre_id = request.form.get('arbre_id', type=int)
        if not arbre_id:
            abort(404)
        membre = ArbreMembre.query.filter_by(user_id=current_user.id, arbre_id=arbre_id).first()
        if not membre or not membre.arbre:
            abort(404)
        session['arbre_id'] = arbre_id
        flash(f"Arbre actif : {membre.arbre.nom}", "info")
        next_page = request.form.get('next') or request.args.get('next') or ''
        if not next_page and request.referrer:
            from urllib.parse import urlparse
            ref = urlparse(request.referrer)
            if ref.netloc == request.host or not ref.netloc:
                next_page = ref.path + (('?' + ref.query) if ref.query else '')
        if next_page.startswith('/') and not next_page.startswith(('//', '/\\')):
            return redirect(next_page)
        return redirect(url_for('arbre_vue'))

    @app.route('/arbres-partages/<int:arbre_id>/quitter', methods=['POST'])
    @login_required
    def quitter_arbre(arbre_id):
        membre = ArbreMembre.query.filter_by(arbre_id=arbre_id, user_id=current_user.id).first_or_404()
        if membre.role == 'proprietaire':
            abort(403)
        db.session.delete(membre)
        db.session.commit()
        if session.get('arbre_id') == arbre_id:
            session.pop('arbre_id', None)
        flash("Vous avez quitté cet arbre.", "success")
        return redirect(url_for('arbres_partages'))
