import os
import unittest
import uuid
from unittest.mock import patch

import tests.db_isolee  # noqa: F401
from app import Arbre, ArbreMembre, Document, Personne, Source, User, app, db
from services.transcription import transcrire_acte_image


class TestTranscription(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.client = app.test_client()
        app.config['WTF_CSRF_ENABLED'] = False

        self.u = User(email=f"trans_{uuid.uuid4().hex[:6]}@famiya.fr", nom_affichage="User Trans")
        self.u.set_password("pass1234")
        db.session.add(self.u)
        db.session.flush()

        self.arbre = Arbre(nom="Arbre Trans", proprietaire_id=self.u.id)
        db.session.add(self.arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.u.id, role='proprietaire'))

        self.personne = Personne(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            nom="Moreau",
            prenom="Antoine",
            sexe="M",
            date_naissance="vers 1780"
        )
        db.session.add(self.personne)
        db.session.flush()

        self.source = Source(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            personne_id=self.personne.id,
            titre="Acte de baptême",
            type_source="acte"
        )
        db.session.add(self.source)
        db.session.flush()

        # Fichier test dans uploads
        self.test_filename = f"test_doc_{uuid.uuid4().hex[:8]}.jpg"
        self.test_filepath = os.path.join(app.config['UPLOAD_FOLDER'], self.test_filename)
        with open(self.test_filepath, 'wb') as f:
            f.write(b"dummy image data")

        self.doc = Document(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            source_id=self.source.id,
            nom_fichier=self.test_filename,
            nom_original="bapteme_1780.jpg",
            mimetype="image/jpeg",
            date_upload="31/10/2026 à 18:00"
        )
        db.session.add(self.doc)
        db.session.commit()

        # Deuxième utilisateur (lecteur)
        self.lecteur = User(email=f"lecteur_{uuid.uuid4().hex[:6]}@famiya.fr", nom_affichage="User Lecteur")
        self.lecteur.set_password("pass1234")
        db.session.add(self.lecteur)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.lecteur.id, role='lecteur'))
        db.session.commit()

        # Utilisateur étranger (non membre)
        self.etranger = User(email=f"etranger_{uuid.uuid4().hex[:6]}@famiya.fr", nom_affichage="User Etranger")
        self.etranger.set_password("pass1234")
        db.session.add(self.etranger)
        db.session.commit()

    def tearDown(self):
        if os.path.exists(self.test_filepath):
            try:
                os.remove(self.test_filepath)
            except Exception:
                pass
        self.app_ctx.pop()

    def login(self, user):
        return self.client.post('/connexion', data={
            'email': user.email,
            'mot_de_passe': 'pass1234'
        }, follow_redirects=True)

    def test_document_transcription_persistance(self):
        self.doc.transcription = "L'an mil sept cent quatre-vingt..."
        db.session.commit()
        reloaded = db.session.get(Document, self.doc.id)
        self.assertEqual(reloaded.transcription, "L'an mil sept cent quatre-vingt...")

    def test_atelier_transcription_proprietaire(self):
        self.login(self.u)
        res = self.client.get(f'/document/{self.doc.id}/transcription')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Atelier de transcription", res.data)
        self.assertIn(b"bapteme_1780.jpg", res.data)

    def test_atelier_transcription_lecteur_acces_et_droits(self):
        self.login(self.lecteur)
        with self.client.session_transaction() as sess:
            sess['arbre_id'] = self.arbre.id

        # Le lecteur peut consulter
        res = self.client.get(f'/document/{self.doc.id}/transcription')
        self.assertEqual(res.status_code, 200)

        # Mais ne peut pas modifier (403)
        res_post = self.client.post(f'/document/{self.doc.id}/transcription', data={
            'transcription': 'Tentative non autorisée'
        })
        self.assertEqual(res_post.status_code, 403)

        # Et ne peut pas déclencher l'IA (403)
        res_ia = self.client.post(f'/document/{self.doc.id}/transcrire-ia')
        self.assertEqual(res_ia.status_code, 403)

    def test_atelier_transcription_non_membre_404(self):
        self.login(self.etranger)
        res = self.client.get(f'/document/{self.doc.id}/transcription')
        self.assertEqual(res.status_code, 404)

    def test_save_transcription_manuelle(self):
        self.login(self.u)
        res = self.client.post(f'/document/{self.doc.id}/transcription', data={
            'transcription': "Transcription diplomatique vérifiée."
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)

        db.session.refresh(self.doc)
        self.assertEqual(self.doc.transcription, "Transcription diplomatique vérifiée.")

    @patch('routes.arbre.transcrire_acte_image')
    def test_transcription_ia_ajax(self, mock_transcrire):
        mock_transcrire.return_value = {
            'success': True,
            'transcription': "### 1. Baptême\nDate: 15 mai 1780\nIndividu: Antoine Moreau"
        }

        self.login(self.u)
        res = self.client.post(f'/document/{self.doc.id}/transcrire-ia')
        self.assertEqual(res.status_code, 200)
        json_data = res.get_json()
        self.assertTrue(json_data['success'])
        self.assertIn("Antoine Moreau", json_data['transcription'])

        db.session.refresh(self.doc)
        self.assertEqual(self.doc.transcription, json_data['transcription'])

    def test_hub_transcription(self):
        self.login(self.u)
        res = self.client.get('/transcription')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Atelier de transcription", res.data)
        self.assertIn(b"bapteme_1780.jpg", res.data)

    def test_transcription_autonome_sans_personne(self):
        import io
        self.login(self.u)
        data = {
            'personne_id': '0',
            'fichier': (io.BytesIO(b"fake image content"), 'acte_inconnu.png')
        }
        res = self.client.post('/transcription', data=data, content_type='multipart/form-data', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Acte autonome", res.data)
        self.assertIn(b"acte_inconnu.png", res.data)

        # Vérifier en DB que la source a bien personne_id == 0
        doc = Document.query.filter_by(nom_original='acte_inconnu.png').first()
        self.assertIsNotNone(doc)
        self.assertEqual(doc.source.personne_id, 0)

        # Nettoyage fichier créé
        f_path = os.path.join(app.config['UPLOAD_FOLDER'], doc.nom_fichier)
        if os.path.exists(f_path):
            os.remove(f_path)

    def test_rattacher_et_dissocier_document(self):
        self.login(self.u)
        # Rattacher le document à self.personne
        res = self.client.post(f'/document/{self.doc.id}/rattacher', data={
            'personne_id': str(self.personne.id)
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        db.session.refresh(self.source)
        self.assertEqual(self.source.personne_id, self.personne.id)

        # Dissocier le document (rendre autonome)
        res2 = self.client.post(f'/document/{self.doc.id}/rattacher', data={
            'personne_id': '0'
        }, follow_redirects=True)
        self.assertEqual(res2.status_code, 200)
        db.session.refresh(self.source)
        self.assertEqual(self.source.personne_id, 0)
