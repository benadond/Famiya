import unittest
import uuid
import re

import tests.db_isolee  # noqa: F401
from app import (
    Arbre,
    ArbreMembre,
    User,
    app,
    arbre_courant,
    db,
)


class TestSelecteurArbre(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.csrf_backup = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False
        self.users = []

        # Créer deux utilisateurs avec chacun leur arbre
        self.user1 = self.creer_user('user1')
        self.user2 = self.creer_user('user2')
        self.arbre1 = Arbre(nom="Arbre 1", proprietaire_id=self.user1.id)
        self.arbre2 = Arbre(nom="Arbre 2", proprietaire_id=self.user2.id)
        db.session.add_all([self.arbre1, self.arbre2])
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre1.id, user_id=self.user1.id, role='proprietaire'))
        db.session.add(ArbreMembre(arbre_id=self.arbre2.id, user_id=self.user2.id, role='proprietaire'))
        # user1 est aussi membre lecteur de arbre2
        db.session.add(ArbreMembre(arbre_id=self.arbre2.id, user_id=self.user1.id, role='lecteur'))
        db.session.commit()

    def tearDown(self):
        db.session.rollback()
        for user in self.users:
            if db.session.get(User, user.id):
                ArbreMembre.query.filter_by(user_id=user.id).delete()
                for a in Arbre.query.filter_by(proprietaire_id=user.id).all():
                    db.session.delete(a)
                db.session.delete(user)
        db.session.commit()
        app.config['WTF_CSRF_ENABLED'] = self.csrf_backup
        self.app_ctx.pop()

    def creer_user(self, suffix):
        user = User(email=f'sel_{suffix}_{uuid.uuid4().hex[:6]}@famiya.fr', nom_affichage=f'Sel {suffix}')
        user.set_password('test1234')
        db.session.add(user)
        db.session.flush()
        self.users.append(user)
        return user

    def client_de(self, user):
        client = app.test_client()
        with client.session_transaction() as sess:
            sess['_user_id'] = str(user.id)
            sess['_fresh'] = True
        return client

    def test_arbre_courant_par_defaut_et_session_valide(self):
        client = self.client_de(self.user1)
        # Par défaut : arbre possédé
        with client:
            client.get('/')
            self.assertEqual(arbre_courant().id, self.arbre1.id)

        # Quand session['arbre_id'] est un arbre dont on est membre
        with client:
            with client.session_transaction() as sess:
                sess['arbre_id'] = self.arbre2.id
            client.get('/')
            self.assertEqual(arbre_courant().id, self.arbre2.id)

    def test_arbre_courant_session_invalide_ou_non_membre_retombe_proprietaire(self):
        client = self.client_de(self.user1)
        # Arbre inexistant en session
        with client:
            with client.session_transaction() as sess:
                sess['arbre_id'] = 999999
            client.get('/')
            self.assertEqual(arbre_courant().id, self.arbre1.id)

        # Arbre d'un tiers dont on n'est pas membre
        tiers = self.creer_user('tiers')
        arbre_tiers = Arbre(nom="Arbre Tiers", proprietaire_id=tiers.id)
        db.session.add(arbre_tiers)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=arbre_tiers.id, user_id=tiers.id, role='proprietaire'))
        db.session.commit()

        with client:
            with client.session_transaction() as sess:
                sess['arbre_id'] = arbre_tiers.id
            client.get('/')
            self.assertEqual(arbre_courant().id, self.arbre1.id)

    def test_changement_arbre_post_membre_et_non_membre(self):
        client = self.client_de(self.user1)
        # Changement vers un arbre membre -> 302 et mise en session
        rep = client.post('/arbre/selectionner', data={'arbre_id': self.arbre2.id, 'next': '/personnes'})
        self.assertEqual(rep.status_code, 302)
        self.assertEqual(rep.headers['Location'], '/personnes')
        with client.session_transaction() as sess:
            self.assertEqual(sess['arbre_id'], self.arbre2.id)

        # Changement vers un arbre non membre -> 404
        tiers = self.creer_user('tiers2')
        arbre_tiers = Arbre(nom="Arbre Tiers 2", proprietaire_id=tiers.id)
        db.session.add(arbre_tiers)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=arbre_tiers.id, user_id=tiers.id, role='proprietaire'))
        db.session.commit()

        rep404 = client.post('/arbre/selectionner', data={'arbre_id': arbre_tiers.id})
        self.assertEqual(rep404.status_code, 404)

        # Protection open redirect via next
        for hostile in ('//evil.example.com', '/\\evil.example.com', 'https://evil.example.com'):
            rep = client.post('/arbre/selectionner', data={'arbre_id': self.arbre1.id, 'next': hostile})
            self.assertEqual(rep.status_code, 302)
            self.assertEqual(rep.headers['Location'], '/arbre')

    def test_changement_arbre_sans_csrf_refuse(self):
        app.config['WTF_CSRF_ENABLED'] = True
        client = self.client_de(self.user1)
        # Requête POST sans CSRF token
        rep = client.post('/arbre/selectionner', data={'arbre_id': self.arbre2.id})
        self.assertEqual(rep.status_code, 400)

    def test_page_arbres_partages_bouton_ouvrir_et_sans_bandeau_bientot(self):
        client = self.client_de(self.user1)
        rep = client.get('/arbres-partages')
        html = rep.get_data(as_text=True)
        self.assertEqual(rep.status_code, 200)
        self.assertIn("Ouvrir", html)
        self.assertNotIn("arrive bientôt", html)

    def test_bandeau_arbre_partage_affiche_si_arbre_partage_actif(self):
        client = self.client_de(self.user1)
        # Quand arbre 1 (possédé) est actif : pas de bandeau arbre partagé
        rep = client.get('/')
        html = rep.get_data(as_text=True)
        self.assertNotIn("bandeau-arbre-partage", html)

        # Quand arbre 2 (partagé) est actif : bandeau discret affiché
        with client.session_transaction() as sess:
            sess['arbre_id'] = self.arbre2.id
        rep = client.get('/')
        html = rep.get_data(as_text=True)
        self.assertIn("bandeau-arbre-partage", html)
        self.assertIn("Arbre 2", html)
        self.assertIn("lecteur", html)
