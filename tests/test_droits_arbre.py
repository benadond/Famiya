import os
import unittest
import uuid

import tests.db_isolee  # noqa: F401
from app import (
    Arbre,
    ArbreMembre,
    Personne,
    Source,
    User,
    app,
    arbre_courant,
    db,
)
from models import Document


class TestDroitsArbre(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.csrf_backup = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False
        self.users = []

        # Propriétaire de l'arbre partagé
        self.owner = self.creer_user('owner')
        self.arbre_partage = Arbre(nom="Arbre Partagé", proprietaire_id=self.owner.id)
        db.session.add(self.arbre_partage)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre_partage.id, user_id=self.owner.id, role='proprietaire'))

        # Membres avec différents rôles
        self.u_validateur = self.creer_user('validateur')
        self.u_contributeur = self.creer_user('contributeur')
        self.u_lecteur = self.creer_user('lecteur')
        self.u_etranger = self.creer_user('etranger')

        # Arbre propre pour chacun des membres
        for u in [self.u_validateur, self.u_contributeur, self.u_lecteur, self.u_etranger]:
            a = Arbre(nom=f"Arbre {u.nom_affichage}", proprietaire_id=u.id)
            db.session.add(a)
            db.session.flush()
            db.session.add(ArbreMembre(arbre_id=a.id, user_id=u.id, role='proprietaire'))

        db.session.add(ArbreMembre(arbre_id=self.arbre_partage.id, user_id=self.u_validateur.id, role='validateur'))
        db.session.add(ArbreMembre(arbre_id=self.arbre_partage.id, user_id=self.u_contributeur.id, role='contributeur'))
        db.session.add(ArbreMembre(arbre_id=self.arbre_partage.id, user_id=self.u_lecteur.id, role='lecteur'))

        # Créer des personnes dans l'arbre partagé
        self.p1 = Personne(
            nom="Dupont", prenom="Jean", sexe="M", statut_vital="decede",
            date_naissance="1850", date_deces="1920", arbre_id=self.arbre_partage.id,
            user_id=self.owner.id, confidentialite="publique"
        )
        self.p2 = Personne(
            nom="Dupont", prenom="Jeanne", sexe="F", statut_vital="decede",
            date_naissance="1855", date_deces="1925", arbre_id=self.arbre_partage.id,
            user_id=self.owner.id, confidentialite="publique"
        )
        # Personne vivante / contemporaine avec photo
        self.p_vivante = Personne(
            nom="Dupont", prenom="Lucas", sexe="M", statut_vital="vivant",
            date_naissance="2010", arbre_id=self.arbre_partage.id,
            user_id=self.owner.id, confidentialite="privee", photo="test_photo_lucas.jpg"
        )
        db.session.add_all([self.p1, self.p2, self.p_vivante])
        db.session.commit()

        # Document joint à une source sur p1 (décédé, public)
        self.src = Source(user_id=self.owner.id, arbre_id=self.arbre_partage.id, personne_id=self.p1.id, titre="Archive test")
        db.session.add(self.src)
        db.session.flush()
        self.doc = Document(
            user_id=self.owner.id, arbre_id=self.arbre_partage.id, source_id=self.src.id,
            nom_fichier="test_doc_archive.pdf", nom_original="acte.pdf", mimetype="application/pdf"
        )
        db.session.add(self.doc)
        db.session.commit()

        # Fichiers upload de test
        self.upload_dir = app.config['UPLOAD_FOLDER']
        os.makedirs(self.upload_dir, exist_ok=True)
        self.test_photo_path = os.path.join(self.upload_dir, "test_photo_lucas.jpg")
        with open(self.test_photo_path, "wb") as f:
            f.write(b"test image content")
        self.test_doc_path = os.path.join(self.upload_dir, "test_doc_archive.pdf")
        with open(self.test_doc_path, "wb") as f:
            f.write(b"%PDF-test-document")

    def tearDown(self):
        db.session.rollback()
        for p in [self.test_photo_path, self.test_doc_path]:
            if os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass
        for u in self.users:
            if db.session.get(User, u.id):
                ArbreMembre.query.filter_by(user_id=u.id).delete()
                for a in Arbre.query.filter_by(proprietaire_id=u.id).all():
                    Personne.query.filter_by(arbre_id=a.id).delete()
                    db.session.delete(a)
                db.session.delete(u)
        db.session.commit()
        app.config['WTF_CSRF_ENABLED'] = self.csrf_backup
        self.app_ctx.pop()

    def creer_user(self, suffix):
        user = User(email=f'perm_{suffix}_{uuid.uuid4().hex[:6]}@famiya.fr', nom_affichage=f'User {suffix}')
        user.set_password('pass1234')
        db.session.add(user)
        db.session.flush()
        self.users.append(user)
        return user

    def client_sur_arbre(self, user, arbre_id=None):
        from flask import g
        g.pop('_login_user', None)
        client = app.test_client()
        with client.session_transaction() as sess:
            sess['_user_id'] = str(user.id)
            sess['_fresh'] = True
            if arbre_id:
                sess['arbre_id'] = arbre_id
        return client

    # 1. Matrice Rôle x Action
    def test_matrice_voir_personne(self):
        for u in [self.owner, self.u_validateur, self.u_contributeur, self.u_lecteur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.get(f'/personne/{self.p1.id}')
            self.assertEqual(res.status_code, 200, f"Erreur 'lecture' pour {u.nom_affichage}")

    def test_matrice_creer_personne(self):
        # proprietaire, validateur, contributeur -> OK (302) ; lecteur -> 403
        data = {'nom': 'Nouveau', 'prenom': 'Paul', 'sexe': 'M', 'statut_vital': 'inconnu', 'confidentialite': 'publique'}
        for u in [self.owner, self.u_validateur, self.u_contributeur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.post('/personne/ajouter', data=data)
            self.assertEqual(res.status_code, 302, f"Erreur 'ajout' pour {u.nom_affichage}")

        c_lecteur = self.client_sur_arbre(self.u_lecteur, self.arbre_partage.id)
        res_lecteur = c_lecteur.post('/personne/ajouter', data=data)
        self.assertEqual(res_lecteur.status_code, 403, "Le lecteur ne doit pas pouvoir ajouter une personne")

    def test_matrice_modifier_personne(self):
        # proprietaire, validateur, contributeur -> OK (302) ; lecteur -> 403
        data = {'nom': 'Dupont', 'prenom': 'Jean-Modif', 'sexe': 'M', 'statut_vital': 'décédé', 'confidentialite': 'publique'}
        for u in [self.owner, self.u_validateur, self.u_contributeur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.post(f'/personne/{self.p1.id}/modifier', data=data)
            self.assertEqual(res.status_code, 302, f"Erreur 'modification' pour {u.nom_affichage}")

        c_lecteur = self.client_sur_arbre(self.u_lecteur, self.arbre_partage.id)
        res_lecteur = c_lecteur.post(f'/personne/{self.p1.id}/modifier', data=data)
        self.assertEqual(res_lecteur.status_code, 403, "Le lecteur ne doit pas pouvoir modifier une personne")

    def test_matrice_supprimer_personne(self):
        # proprietaire, validateur -> OK ; contributeur, lecteur -> 403
        for u in [self.u_contributeur, self.u_lecteur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.post(f'/personne/{self.p2.id}/supprimer')
            self.assertEqual(res.status_code, 403, f"{u.nom_affichage} ne doit pas pouvoir supprimer une personne")

        c_val = self.client_sur_arbre(self.u_validateur, self.arbre_partage.id)
        res_val = c_val.post(f'/personne/{self.p2.id}/supprimer')
        self.assertEqual(res_val.status_code, 302, "Le validateur doit pouvoir supprimer une personne")

    def test_matrice_ajouter_source(self):
        # proprietaire, validateur, contributeur -> OK (302) ; lecteur -> 403
        data = {'titre': 'Acte de naissance', 'type_source': 'acte'}
        for u in [self.owner, self.u_validateur, self.u_contributeur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.post(f'/personne/{self.p1.id}/source/ajouter', data=data)
            self.assertEqual(res.status_code, 302, f"Erreur 'ajout' source pour {u.nom_affichage}")

        c_lecteur = self.client_sur_arbre(self.u_lecteur, self.arbre_partage.id)
        res_lecteur = c_lecteur.post(f'/personne/{self.p1.id}/source/ajouter', data=data)
        self.assertEqual(res_lecteur.status_code, 403, "Le lecteur ne doit pas pouvoir ajouter une source")

    def test_matrice_fusionner_doublons(self):
        # proprietaire, validateur -> 200 ; contributeur, lecteur -> 403
        for u in [self.u_contributeur, self.u_lecteur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.get(f'/doublon/fusionner?p1_id={self.p1.id}&p2_id={self.p2.id}')
            self.assertEqual(res.status_code, 403, f"{u.nom_affichage} ne doit pas pouvoir fusionner")

        for u in [self.owner, self.u_validateur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.get(f'/doublon/fusionner?p1_id={self.p1.id}&p2_id={self.p2.id}')
            self.assertEqual(res.status_code, 200, f"{u.nom_affichage} doit pouvoir accéder au formulaire de fusion")

    def test_matrice_exporter_gedcom(self):
        # tous les membres ont 'lecture' -> 200
        for u in [self.owner, self.u_validateur, self.u_contributeur, self.u_lecteur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            res = c.get('/export')
            self.assertEqual(res.status_code, 200, f"Erreur export pour {u.nom_affichage}")

    def test_matrice_gestion_membres(self):
        # proprietaire -> 200 ; validateur, contributeur, lecteur -> 403
        c_owner = self.client_sur_arbre(self.owner, self.arbre_partage.id)
        self.assertEqual(c_owner.get('/arbre/membres').status_code, 200)

        for u in [self.u_validateur, self.u_contributeur, self.u_lecteur]:
            c = self.client_sur_arbre(u, self.arbre_partage.id)
            self.assertEqual(c.get('/arbre/membres').status_code, 403, f"{u.nom_affichage} ne doit pas gérer les membres")

    # 2. Non-membre -> 404 sur ressources d'un autre arbre
    def test_non_membre_ressource_autre_arbre_404(self):
        c_etranger = self.client_sur_arbre(self.u_etranger)
        # Tente d'accéder à une personne de l'arbre partagé (dont il n'est pas membre)
        res = c_etranger.get(f'/personne/{self.p1.id}')
        self.assertEqual(res.status_code, 404)

    def test_changement_arbre_non_membre_refuse(self):
        c_etranger = self.client_sur_arbre(self.u_etranger)
        res = c_etranger.post('/arbre/selectionner', data={'arbre_id': self.arbre_partage.id})
        self.assertEqual(res.status_code, 404)

    # 3. Sécurité des fichiers uploadés
    def test_upload_servir_membre_ok(self):
        # Membre de l'arbre avec 'lecture' accède à la photo de p_vivante
        c = self.client_sur_arbre(self.u_lecteur, self.arbre_partage.id)
        res = c.get('/uploads/test_photo_lucas.jpg')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data, b"test image content")

    def test_upload_non_membre_refuse(self):
        c_etranger = self.client_sur_arbre(self.u_etranger)
        res = c_etranger.get('/uploads/test_photo_lucas.jpg')
        self.assertEqual(res.status_code, 404)

    def test_upload_anonyme_vivant_refuse(self):
        # Utilisateur non connecté sur photo d'une personne vivante
        c_anon = app.test_client()
        res = c_anon.get('/uploads/test_photo_lucas.jpg')
        self.assertEqual(res.status_code, 404)

    def test_upload_path_traversal_refuse(self):
        c = self.client_sur_arbre(self.owner, self.arbre_partage.id)
        for bad in ['../test.txt', '..%2ftest.txt', '/etc/passwd']:
            res = c.get(f'/uploads/{bad}', follow_redirects=True)
            self.assertEqual(res.status_code, 404)

    def test_upload_redirection_static_uploads(self):
        c = self.client_sur_arbre(self.u_lecteur, self.arbre_partage.id)
        res = c.get('/static/uploads/test_photo_lucas.jpg')
        self.assertEqual(res.status_code, 302)
        self.assertIn('/uploads/test_photo_lucas.jpg', res.headers.get('Location', ''))

    def test_upload_document_source_non_public(self):
        # Membre de l'arbre peut lire le document joint à la source
        c_membre = self.client_sur_arbre(self.u_lecteur, self.arbre_partage.id)
        res_membre = c_membre.get('/uploads/test_doc_archive.pdf')
        self.assertEqual(res_membre.status_code, 200)

        # Anonyme ne peut JAMAIS lire un document source (pièce d'archive privée)
        from flask import g
        g.pop('_login_user', None)
        c_anon = app.test_client()
        res_anon = c_anon.get('/uploads/test_doc_archive.pdf')
        self.assertEqual(res_anon.status_code, 404)

    def test_export_gedcom_arbre_courant_contenu(self):
        # L'export par un lecteur sur l'arbre partagé doit contenir les données de l'arbre partagé
        c = self.client_sur_arbre(self.u_lecteur, self.arbre_partage.id)
        res = c.get('/export')
        self.assertEqual(res.status_code, 200)
        content = res.get_data(as_text=True)
        self.assertIn('Dupont', content)
        self.assertIn('Jean', content)

    # 4. Balayage url_map : aucune route privée ne répond 200 à un anonyme
    def test_balayage_routes_anonyme(self):
        from flask import g
        g.pop('_login_user', None)
        c_anon = app.test_client()
        routes_publiques_attendues = {
            '/': 200,
            '/accueil': 200,
            '/connexion': 200,
            '/inscription': 200,
            '/mot-de-passe-oublie': 200,
            '/recherche': 200,
            '/favicon.ico': 200,
            '/arbre/public': 302,  # Redirection vers /recherche car aucune racine spécifiée sans argument
        }
        for rule in app.url_map.iter_rules():
            # Ne tester que les routes GET sans arguments nécessaires (ou simples)
            if 'GET' in rule.methods and len(rule.arguments) == 0:
                res = c_anon.get(rule.rule)
                if rule.rule in routes_publiques_attendues:
                    expected_status = routes_publiques_attendues[rule.rule]
                    self.assertEqual(
                        res.status_code,
                        expected_status,
                        f"La route publique {rule.rule} devrait répondre {expected_status}"
                    )
                else:
                    self.assertNotEqual(
                        res.status_code, 200,
                        f"La route privée {rule.rule} (endpoint {rule.endpoint}) ne doit JAMAIS répondre 200 à un anonyme (reçu {res.status_code})"
                    )
