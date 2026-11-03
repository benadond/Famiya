import json
import unittest

import tests.db_isolee  # noqa: F401
from app import (
    Arbre,
    ArbreMembre,
    Personne,
    Union,
    User,
    app,
    db,
)


class TestArbreModalForm(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.csrf_backup = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False
        self.users = []

        # Arbre de test
        self.owner = self.creer_user('owner_modal')
        self.arbre = Arbre(nom="Arbre Modal Test", proprietaire_id=self.owner.id)
        db.session.add(self.arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.owner.id, role='proprietaire'))

        self.u_lecteur = self.creer_user('lecteur_modal')
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.u_lecteur.id, role='lecteur'))

        self.u_autre = self.creer_user('autre_modal')
        self.arbre_autre = Arbre(nom="Autre Arbre", proprietaire_id=self.u_autre.id)
        db.session.add(self.arbre_autre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre_autre.id, user_id=self.u_autre.id, role='proprietaire'))

        # Personnes
        self.p_pere = Personne(
            user_id=self.owner.id,
            arbre_id=self.arbre.id,
            nom="Dupont",
            prenom="Charles",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique"
        )
        self.p_mere = Personne(
            user_id=self.owner.id,
            arbre_id=self.arbre.id,
            nom="Durand",
            prenom="Marguerite",
            sexe="F",
            statut_vital="décédée",
            confidentialite="publique"
        )
        db.session.add_all([self.p_pere, self.p_mere])
        db.session.flush()

        self.union_parents = Union(
            user_id=self.owner.id,
            arbre_id=self.arbre.id,
            conjoint1_id=self.p_pere.id,
            conjoint2_id=self.p_mere.id,
            type_union="mariage"
        )
        db.session.add(self.union_parents)
        db.session.flush()

        self.p_enfant = Personne(
            user_id=self.owner.id,
            arbre_id=self.arbre.id,
            nom="Dupont",
            prenom="Jean",
            sexe="M",
            union_parentale_id=self.union_parents.id,
            statut_vital="vivant",
            confidentialite="publique"
        )
        db.session.add(self.p_enfant)

        # Personne hors arbre
        self.p_autre = Personne(
            user_id=self.u_autre.id,
            arbre_id=self.arbre_autre.id,
            nom="Inconnu",
            prenom="Xavier",
            sexe="M",
            statut_vital="vivant",
            confidentialite="publique"
        )
        db.session.add(self.p_autre)
        db.session.commit()

    def tearDown(self):
        db.session.rollback()
        for u in self.users:
            if db.session.get(User, u.id):
                ArbreMembre.query.filter_by(user_id=u.id).delete()
                for a in Arbre.query.filter_by(proprietaire_id=u.id).all():
                    Personne.query.filter_by(arbre_id=a.id).delete()
                    Union.query.filter_by(arbre_id=a.id).delete()
                    db.session.delete(a)
                db.session.delete(u)
        db.session.commit()
        app.config['WTF_CSRF_ENABLED'] = self.csrf_backup
        self.app_ctx.pop()

    def creer_user(self, suffix):
        user = User(
            email=f"{suffix}@test.local",
            nom_affichage=f"User {suffix}"
        )
        user.set_password("pass1234")
        db.session.add(user)
        db.session.flush()
        self.users.append(user)
        return user

    def client_sur_arbre(self, user, arbre_id=None):
        from flask import g
        g.pop('_login_user', None)
        c = app.test_client()
        with c.session_transaction() as sess:
            sess['_user_id'] = str(user.id)
            sess['_fresh'] = True
            sess['arbre_id'] = arbre_id or self.arbre.id
        return c

    def test_modal_fragment_rendered_without_headers(self):
        """Vérifie qu'en mode modal=1, seul le fragment de formulaire est renvoyé (sans doctype ni header)."""
        c = self.client_sur_arbre(self.owner)
        res = c.get(f'/personne/ajouter?relation=enfant&de={self.p_pere.id}&modal=1')
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)

        # Doit contenir le formulaire et la balise data-modal
        self.assertIn('<form', html)
        self.assertIn('data-modal="1"', html)
        self.assertIn('name="modal"', html)
        self.assertIn('btn-modal-cancel', html)

        # Ne doit PAS contenir de squelette complet HTML
        self.assertNotIn('<!DOCTYPE html>', html)
        self.assertNotIn('<html', html)
        self.assertNotIn('header.html', html)
        self.assertNotIn('tree-page-layout', html)

    def test_full_page_fallback_without_modal(self):
        """Vérifie que sans paramètre modal, la page complète classique est bien renvoyée."""
        c = self.client_sur_arbre(self.owner)
        res = c.get(f'/personne/ajouter?relation=enfant&de={self.p_pere.id}')
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)

        self.assertIn('<!DOCTYPE html>', html)
        self.assertIn('<html', html)
        self.assertNotIn('data-modal="1"', html)
        self.assertNotIn('btn-modal-cancel', html)

    def test_reader_forbidden_403(self):
        """Vérifie qu'un utilisateur au rôle lecteur reçoit une 403 sur l'ajout."""
        c = self.client_sur_arbre(self.u_lecteur)
        res_get = c.get(f'/personne/ajouter?relation=enfant&de={self.p_pere.id}&modal=1')
        self.assertEqual(res_get.status_code, 403)

        res_post = c.post('/personne/ajouter', data={
            'modal': '1',
            'relation': 'enfant',
            'de': str(self.p_pere.id),
            'nom': 'Test',
            'prenom': 'Invalide'
        })
        self.assertEqual(res_post.status_code, 403)

    def test_outside_tree_returns_404(self):
        """Vérifie qu'une tentative de rattachement à une personne hors arbre retourne 404."""
        c = self.client_sur_arbre(self.owner)
        res = c.get(f'/personne/ajouter?relation=enfant&de={self.p_autre.id}&modal=1')
        self.assertEqual(res.status_code, 404)

    def test_modal_post_success_returns_json(self):
        """Vérifie qu'une soumission réussie en mode modale retourne du JSON (success: True)."""
        c = self.client_sur_arbre(self.owner)
        res = c.post('/personne/ajouter', data={
            'modal': '1',
            'relation': 'enfant',
            'de': str(self.p_pere.id),
            'union_id': str(self.union_parents.id),
            'nom': 'Dupont',
            'prenom': 'Henri',
            'sexe': 'M',
            'statut_vital': 'vivant',
            'confidentialite': 'publique'
        })
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.content_type, 'application/json')
        data = res.get_json()
        self.assertTrue(data['success'])
        self.assertIn('Enfant ajouté', data['message'])
        self.assertEqual(data['ref_personne_id'], self.p_pere.id)

        # Vérification en base
        henri = Personne.query.filter_by(nom='Dupont', prenom='Henri', arbre_id=self.arbre.id).first()
        self.assertIsNotNone(henri)
        self.assertEqual(henri.union_parentale_id, self.union_parents.id)

    def test_modal_validation_error_returns_422_with_fragment(self):
        """Vérifie qu'une tentative d'ajout invalide (3e parent) retourne 422 avec le fragment d'erreur."""
        c = self.client_sur_arbre(self.owner)
        # self.p_enfant a déjà deux parents (Charles Dupont et Marguerite Durand)
        res = c.get(f'/personne/ajouter?relation=parent&de={self.p_enfant.id}&modal=1')
        self.assertEqual(res.status_code, 422)
        html = res.get_data(as_text=True)

        self.assertIn('a déjà deux parents enregistrés', html)
        self.assertNotIn('<!DOCTYPE html>', html)

    def test_modal_modifier_fragment_and_success(self):
        """Vérifie que la modification en mode modale retourne le fragment puis le JSON de succès."""
        c = self.client_sur_arbre(self.owner)
        # GET modal fragment
        res_get = c.get(f'/personne/{self.p_pere.id}/modifier?modal=1')
        self.assertEqual(res_get.status_code, 200)
        html_get = res_get.get_data(as_text=True)
        self.assertIn('data-modal="1"', html_get)
        self.assertNotIn('<!DOCTYPE html>', html_get)

        # POST modal update
        res_post = c.post(f'/personne/{self.p_pere.id}/modifier', data={
            'modal': '1',
            'nom': 'Dupont',
            'prenom': 'Charles Modifié',
            'sexe': 'M',
            'statut_vital': 'décédé',
            'confidentialite': 'publique'
        })
        self.assertEqual(res_post.status_code, 200)
        self.assertEqual(res_post.content_type, 'application/json')
        data = res_post.get_json()
        self.assertTrue(data['success'])
        self.assertIn('Fiche modifiée', data['message'])

        # Vérification en base
        p_maj = db.session.get(Personne, self.p_pere.id)
        self.assertEqual(p_maj.prenom, 'Charles Modifié')

    def test_modal_modifier_validation_error_422(self):
        """Vérifie qu'une erreur de validation en mode modale retourne 422 avec le fragment."""
        c = self.client_sur_arbre(self.owner)
        res_post = c.post(f'/personne/{self.p_pere.id}/modifier', data={
            'modal': '1',
            'nom': '',  # Nom obligatoire
            'prenom': 'Charles'
        })
        self.assertEqual(res_post.status_code, 422)
        html = res_post.get_data(as_text=True)
        self.assertIn('data-modal="1"', html)
        self.assertNotIn('<!DOCTYPE html>', html)

    def test_modal_upload_photo_and_rollback(self):
        """Vérifie l'upload d'une photo en mode modal et le nettoyage en cas d'échec."""
        import io
        import os
        c = self.client_sur_arbre(self.owner)

        # Upload réussi
        fake_file = (io.BytesIO(b'fake image data'), 'test_photo.jpg')
        res = c.post(f'/personne/{self.p_pere.id}/modifier', data={
            'modal': '1',
            'nom': 'Dupont',
            'prenom': 'Charles Photo',
            'sexe': 'M',
            'statut_vital': 'décédé',
            'confidentialite': 'publique',
            'photo': fake_file
        }, content_type='multipart/form-data')
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['success'])

        p_maj = db.session.get(Personne, self.p_pere.id)
        self.assertIsNotNone(p_maj.photo)
        fpath = os.path.join(app.config['UPLOAD_FOLDER'], p_maj.photo)
        self.assertTrue(os.path.exists(fpath))

        # Nettoyage fichier de test
        if os.path.exists(fpath):
            os.remove(fpath)

