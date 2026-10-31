from datetime import datetime

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from extensions import db
from models import ArbreMembre, Invitation, ROLES_INVITATION
from services.permissions import arbre_courant, peut, role_dans_arbre

def arbre_gerable():
    """Arbre courant si l'utilisateur a le droit 'gestion_membres', sinon 404 (n'en révèle rien)."""
    arbre = arbre_courant()
    if not arbre or not peut(current_user, arbre, 'gestion_membres'):
        abort(404)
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
    def injecter_droit_membres():
        if not current_user.is_authenticated:
            return {'peut_gerer_membres': False}
        return {'peut_gerer_membres': peut(current_user, arbre_courant(), 'gestion_membres')}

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
            maintenant = datetime.utcnow()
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

    @app.route('/arbres-partages/<int:arbre_id>/quitter', methods=['POST'])
    @login_required
    def quitter_arbre(arbre_id):
        membre = ArbreMembre.query.filter_by(arbre_id=arbre_id, user_id=current_user.id).first_or_404()
        if membre.role == 'proprietaire':
            abort(403)
        db.session.delete(membre)
        db.session.commit()
        flash("Vous avez quitté cet arbre.", "success")
        return redirect(url_for('arbres_partages'))
