import unittest
import uuid
from datetime import datetime, timedelta, timezone

import tests.db_isolee  # noqa: F401  (doit précéder l'import de app)
from flask import g
from flask.testing import FlaskClient
from sqlalchemy.exc import IntegrityError

from app import (
    Arbre,
    ArbreMembre,
    Invitation,
    User,
    app,
    creer_arbre_par_defaut,
    db,
    hash_token_invitation,
    role_dans_arbre,
)

MSG_INVALIDE = "invalide ou a expiré"


class ClientIsole(FlaskClient):
    """setUp garde un contexte d'app ouvert : Flask le réutilise pour chaque requête, donc `g`
    (où Flask-Login met l'utilisateur en cache) fuit d'une requête à l'autre. On le vide à chaque appel."""

    def open(self, *args, **kwargs):
        g.pop('_login_user', None)
        return super().open(*args, **kwargs)


class TestInvitations(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.client_class = app.test_client_class
        app.test_client_class = ClientIsole
        self.csrf_enabled = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False
        self.users = []
        self.proprio = self.creer_user('proprio')
        self.arbre = Arbre.query.filter_by(proprietaire_id=self.proprio.id).one()

    def tearDown(self):
        db.session.rollback()
        ids = [u.id for u in self.users]
        arbre_ids = [a.id for a in Arbre.query.filter(Arbre.proprietaire_id.in_(ids))]
        Invitation.query.filter(Invitation.arbre_id.in_(arbre_ids)).delete(synchronize_session=False)
        ArbreMembre.query.filter(
            (ArbreMembre.arbre_id.in_(arbre_ids)) | (ArbreMembre.user_id.in_(ids))
        ).delete(synchronize_session=False)
        Arbre.query.filter(Arbre.id.in_(arbre_ids)).delete(synchronize_session=False)
        User.query.filter(User.id.in_(ids)).delete(synchronize_session=False)
        db.session.commit()
        app.config['WTF_CSRF_ENABLED'] = self.csrf_enabled
        app.test_client_class = self.client_class
        self.app_ctx.pop()

    def creer_user(self, nom):
        user = User(email=f'inv_{nom}_{uuid.uuid4().hex[:8]}@famiya.fr', nom_affichage=f'Inv {nom}')
        user.set_password('test1234')
        db.session.add(user)
        db.session.flush()
        creer_arbre_par_defaut(user)
        db.session.commit()
        self.users.append(user)
        return user

    def client_de(self, user):
        client = app.test_client()
        with client.session_transaction() as s:
            s['_user_id'] = str(user.id)
            s['_fresh'] = True
        return client

    def inviter(self, role='lecteur'):
        invitation, token = Invitation.creer(self.arbre, role, self.proprio)
        db.session.commit()
        return invitation, token

    # --- création et validité du lien ---

    def test_token_stocke_uniquement_en_hash(self):
        invitation, token = self.inviter()
        self.assertNotEqual(invitation.token_hash, token)
        self.assertEqual(invitation.token_hash, hash_token_invitation(token))
        self.assertEqual(len(invitation.token_hash), 64)
        self.assertEqual(Invitation.par_token(token).id, invitation.id)
        self.assertIsNone(Invitation.par_token(token + 'x'))
        self.assertTrue(invitation.valide)
        delai = invitation.expire_le - invitation.created_at
        self.assertAlmostEqual(delai.total_seconds(), timedelta(days=7).total_seconds(), delta=5)

    def test_route_inviter_affiche_le_lien_une_seule_fois(self):
        client = self.client_de(self.proprio)
        rep = client.post('/arbre/membres/inviter', data={'role': 'contributeur'})
        self.assertEqual(rep.status_code, 200)
        html = rep.get_data(as_text=True)
        self.assertIn('/invitation/', html)
        token = html.split('/invitation/')[1].split('"')[0]
        self.assertEqual(Invitation.par_token(token).role, 'contributeur')
        # Une nouvelle consultation de la page ne ré-affiche pas le lien.
        self.assertNotIn(token, client.get('/arbre/membres').get_data(as_text=True))

    def test_role_proprietaire_interdit(self):
        with self.assertRaises(IntegrityError):
            Invitation.creer(self.arbre, 'proprietaire', self.proprio)
            db.session.commit()
        db.session.rollback()
        rep = self.client_de(self.proprio).post('/arbre/membres/inviter', data={'role': 'proprietaire'})
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(Invitation.query.filter_by(arbre_id=self.arbre.id).count(), 0)

    # --- acceptation ---

    def test_acceptation_cree_le_membre_et_marque_utilisee(self):
        invitee = self.creer_user('invitee')
        _, token = self.inviter('contributeur')
        client = self.client_de(invitee)
        page = client.get(f'/invitation/{token}')
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn(self.arbre.nom, html)
        self.assertIn(self.proprio.nom_affichage, html)
        self.assertIn('contributeur', html)
        self.assertEqual(client.post(f'/invitation/{token}').status_code, 302)
        self.assertEqual(role_dans_arbre(invitee, self.arbre), 'contributeur')
        invitation = Invitation.par_token(token)
        self.assertEqual(invitation.utilisee_par_id, invitee.id)
        self.assertIsNotNone(invitation.utilisee_le)

    def test_usage_unique(self):
        premier, second = self.creer_user('un'), self.creer_user('deux')
        _, token = self.inviter()
        self.assertEqual(self.client_de(premier).post(f'/invitation/{token}').status_code, 302)
        rep = self.client_de(second).post(f'/invitation/{token}')
        self.assertEqual(rep.status_code, 404)
        self.assertIsNone(role_dans_arbre(second, self.arbre))

    def test_expiration(self):
        invitee = self.creer_user('invitee')
        invitation, token = self.inviter()
        invitation.expire_le = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
        db.session.commit()
        client = self.client_de(invitee)
        self.assertEqual(client.get(f'/invitation/{token}').status_code, 404)
        self.assertEqual(client.post(f'/invitation/{token}').status_code, 404)
        self.assertIsNone(role_dans_arbre(invitee, self.arbre))

    def test_revocation(self):
        invitee = self.creer_user('invitee')
        invitation, token = self.inviter()
        rep = self.client_de(self.proprio).post(f'/arbre/membres/invitations/{invitation.id}/revoquer')
        self.assertEqual(rep.status_code, 302)
        db.session.refresh(invitation)
        self.assertTrue(invitation.revoquee)
        self.assertEqual(self.client_de(invitee).post(f'/invitation/{token}').status_code, 404)
        self.assertIsNone(role_dans_arbre(invitee, self.arbre))

    def test_messages_identiques_token_inexistant_ou_invalide(self):
        invitee = self.creer_user('invitee')
        invitation, token = self.inviter()
        invitation.revoquee = True
        db.session.commit()
        client = self.client_de(invitee)
        revoque = client.get(f'/invitation/{token}')
        inconnu = client.get('/invitation/inexistant-' + uuid.uuid4().hex)
        self.assertEqual(revoque.status_code, inconnu.status_code)
        self.assertEqual(revoque.get_data(), inconnu.get_data())
        self.assertIn(MSG_INVALIDE, inconnu.get_data(as_text=True))

    def test_connexion_requise_puis_retour_sur_le_lien(self):
        _, token = self.inviter()
        rep = app.test_client().get(f'/invitation/{token}')
        self.assertEqual(rep.status_code, 302)
        self.assertIn('/connexion', rep.headers['Location'])
        self.assertIn(f'/invitation/{token}'.replace('/', '%2F'), rep.headers['Location'])
        # Après connexion, `next` local est suivi ; un `next` externe est refusé.
        data = {'email': self.proprio.email, 'mot_de_passe': 'test1234'}
        ok = app.test_client().post(f'/connexion?next=/invitation/{token}', data=data)
        self.assertEqual(ok.headers['Location'], f'/invitation/{token}')
        for hostile in ('//evil.example', '/\\evil.example'):
            rep = app.test_client().post('/connexion', query_string={'next': hostile}, data=data)
            self.assertNotIn('evil', rep.headers['Location'])

    def test_double_adhesion_et_proprietaire_refuses(self):
        invitee = self.creer_user('invitee')
        _, token1 = self.inviter()
        _, token2 = self.inviter('validateur')
        client = self.client_de(invitee)
        self.assertEqual(client.post(f'/invitation/{token1}').status_code, 302)
        self.assertEqual(client.post(f'/invitation/{token2}').status_code, 400)
        self.assertEqual(role_dans_arbre(invitee, self.arbre), 'lecteur')
        self.assertEqual(ArbreMembre.query.filter_by(arbre_id=self.arbre.id, user_id=invitee.id).count(), 1)
        self.assertTrue(Invitation.par_token(token2).valide)  # non consommée par le refus
        self.assertEqual(self.client_de(self.proprio).post(f'/invitation/{token2}').status_code, 400)

    # --- droit « gestion_membres » ---

    def test_refus_sans_droit_gestion_membres(self):
        simple = self.creer_user('simple')  # a son propre arbre mais n'est pas membre du nôtre
        invitation, _ = self.inviter()
        client = self.client_de(simple)
        # Il est propriétaire de son arbre : les routes agissent sur SON arbre, jamais sur le nôtre.
        rep = client.post(f'/arbre/membres/invitations/{invitation.id}/revoquer')
        self.assertEqual(rep.status_code, 404)
        db.session.refresh(invitation)
        self.assertFalse(invitation.revoquee)
        # Un membre non propriétaire (arbre_courant reste le sien) n'agit pas non plus sur le nôtre.
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=simple.id, role='validateur'))
        db.session.commit()
        membre = ArbreMembre.query.filter_by(arbre_id=self.arbre.id, user_id=simple.id).one()
        self.assertEqual(client.post(f'/arbre/membres/{membre.id}/retirer').status_code, 404)
        self.assertEqual(client.post(f'/arbre/membres/{membre.id}/role', data={'role': 'lecteur'}).status_code, 404)
        self.assertEqual(db.session.get(ArbreMembre, membre.id).role, 'validateur')
        # Anonyme : redirigé vers la connexion.
        self.assertEqual(app.test_client().get('/arbre/membres').status_code, 302)

    def test_arbre_courant_sans_droit_donne_403(self):
        from app import peut
        db.session.query(ArbreMembre).filter_by(arbre_id=self.arbre.id, user_id=self.proprio.id).update({'role': 'lecteur'})
        db.session.commit()
        self.assertFalse(peut(self.proprio, self.arbre, 'gestion_membres'))
        client = self.client_de(self.proprio)
        self.assertEqual(client.get('/arbre/membres').status_code, 403)
        self.assertEqual(client.post('/arbre/membres/inviter', data={'role': 'lecteur'}).status_code, 403)

    # --- gestion des membres ---

    def test_changer_role_et_retirer_un_membre(self):
        invitee = self.creer_user('invitee')
        _, token = self.inviter()
        self.client_de(invitee).post(f'/invitation/{token}')
        membre = ArbreMembre.query.filter_by(arbre_id=self.arbre.id, user_id=invitee.id).one()
        client = self.client_de(self.proprio)
        client.post(f'/arbre/membres/{membre.id}/role', data={'role': 'validateur'})
        self.assertEqual(role_dans_arbre(invitee, self.arbre), 'validateur')
        client.post(f'/arbre/membres/{membre.id}/role', data={'role': 'proprietaire'})
        self.assertEqual(role_dans_arbre(invitee, self.arbre), 'validateur')
        client.post(f'/arbre/membres/{membre.id}/retirer')
        self.assertIsNone(role_dans_arbre(invitee, self.arbre))

    def test_proprietaire_intouchable(self):
        membre = ArbreMembre.query.filter_by(arbre_id=self.arbre.id, user_id=self.proprio.id).one()
        client = self.client_de(self.proprio)
        self.assertEqual(client.post(f'/arbre/membres/{membre.id}/retirer').status_code, 403)
        self.assertEqual(client.post(f'/arbre/membres/{membre.id}/role', data={'role': 'lecteur'}).status_code, 403)
        self.assertEqual(role_dans_arbre(self.proprio, self.arbre), 'proprietaire')

    # --- départ d'un arbre ---

    def test_quitter_un_arbre(self):
        invitee = self.creer_user('invitee')
        _, token = self.inviter()
        client = self.client_de(invitee)
        client.post(f'/invitation/{token}')
        page = client.get('/arbres-partages').get_data(as_text=True)
        self.assertIn(self.arbre.nom, page)
        self.assertIn('Ouvrir', page)
        self.assertNotIn('arrive bientôt', page)
        self.assertEqual(client.post(f'/arbres-partages/{self.arbre.id}/quitter').status_code, 302)
        self.assertIsNone(role_dans_arbre(invitee, self.arbre))

    def test_proprietaire_ne_peut_pas_quitter_et_arbre_inconnu_donne_404(self):
        client = self.client_de(self.proprio)
        self.assertEqual(client.post(f'/arbres-partages/{self.arbre.id}/quitter').status_code, 403)
        self.assertEqual(role_dans_arbre(self.proprio, self.arbre), 'proprietaire')
        etranger = self.creer_user('etranger')
        self.assertEqual(self.client_de(etranger).post(f'/arbres-partages/{self.arbre.id}/quitter').status_code, 404)

    def test_toutes_les_nouvelles_routes_exigent_la_connexion(self):
        endpoints = ('membres_arbre', 'inviter_membre', 'revoquer_invitation', 'changer_role_membre',
                     'retirer_membre', 'accepter_invitation', 'arbres_partages', 'quitter_arbre',
                     'selectionner_arbre')
        self.assertFalse(app.config.get('LOGIN_DISABLED', False))
        args = {'invitation_id': 1, 'membre_id': 1, 'arbre_id': 1, 'token': 'x'}
        for regle in app.url_map.iter_rules():
            if regle.endpoint not in endpoints:
                continue
            url = '/' + '/'.join(
                str(args[p[1:-1].split(':')[-1]]) if p.startswith('<') else p
                for p in regle.rule.strip('/').split('/'))
            for methode in sorted(regle.methods & {'GET', 'POST'}):
                with self.subTest(route=url, methode=methode):
                    rep = app.test_client().open(url, method=methode)
                    self.assertEqual(rep.status_code, 302)
                    self.assertIn('/connexion', rep.headers['Location'])

    def test_csrf_actif_sur_les_formulaires(self):
        app.config['WTF_CSRF_ENABLED'] = True
        client = self.client_de(self.proprio)
        invitation, _ = self.inviter()
        self.assertEqual(client.post('/arbre/membres/inviter', data={'role': 'lecteur'}).status_code, 400)
        self.assertEqual(client.post(f'/arbre/membres/invitations/{invitation.id}/revoquer').status_code, 400)
        self.assertEqual(client.post(f'/arbres-partages/{self.arbre.id}/quitter').status_code, 400)


if __name__ == '__main__':
    unittest.main()
