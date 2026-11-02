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
        # Test avec mode rapide et injection de repères généalogiques et indices utilisateur
        res = self.client.post(
            f'/document/{self.doc.id}/transcrire-ia',
            json={'mode': 'rapide', 'indices': 'Mariage Benadon et Alvo à Thessalonique'}
        )
        self.assertEqual(res.status_code, 200)
        json_data = res.get_json()
        self.assertTrue(json_data['success'])
        self.assertIn("Antoine Moreau", json_data['transcription'])

        # Vérifier que les arguments passés à transcrire_acte_image contiennent les repères et indices
        _, kwargs = mock_transcrire.call_args
        self.assertEqual(kwargs.get('mode'), 'rapide')
        self.assertIn("Antoine", kwargs.get('contexte', ''))
        self.assertIn("Moreau", kwargs.get('contexte', ''))
        self.assertIn("Mariage Benadon et Alvo à Thessalonique", kwargs.get('contexte', ''))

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

    def test_creer_et_rattacher_nouvelle_personne(self):
        self.login(self.u)
        res = self.client.post(f'/document/{self.doc.id}/rattacher', data={
            'action': 'creer',
            'nom': 'Weill',
            'prenom': 'Barbe',
            'sexe': 'F',
            'date_naissance': '05/03/1847',
            'lieu_naissance': 'Wattwiller'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        db.session.refresh(self.source)
        self.assertNotEqual(self.source.personne_id, 0)
        p = db.session.get(Personne, self.source.personne_id)
        self.assertIsNotNone(p)
        self.assertEqual(p.nom, 'Weill')
        self.assertEqual(p.prenom, 'Barbe')
        self.assertEqual(p.sexe, 'F')
        self.assertEqual(p.date_naissance, '05/03/1847')
        self.assertEqual(p.lieu_naissance, 'Wattwiller')
        self.assertEqual(p.arbre_id, self.arbre.id)

    def test_supprimer_document_avec_redirection_next(self):
        self.login(self.u)
        res = self.client.post(
            f'/document/{self.doc.id}/supprimer',
            data={'next': '/transcription'},
            follow_redirects=True
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Acte supprim\xc3\xa9 avec succ\xc3\xa8s", res.data)
        doc = db.session.get(Document, self.doc.id)
        self.assertIsNone(doc)

    def test_supprimer_document_autonome_nettoie_source(self):
        # Créer un document autonome (personne_id = 0)
        source_auto = Source(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            personne_id=0,
            titre="Acte autonome test",
            type_source="acte"
        )
        db.session.add(source_auto)
        db.session.flush()

        doc_auto = Document(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            source_id=source_auto.id,
            nom_fichier="doc_auto_test.jpg",
            nom_original="acte_auto.jpg",
            mimetype="image/jpeg",
            date_upload="01/11/2026 à 10:00"
        )
        db.session.add(doc_auto)
        db.session.commit()

        self.login(self.u)
        res = self.client.post(f'/document/{doc_auto.id}/supprimer', follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Atelier de transcription", res.data)
        self.assertIsNone(db.session.get(Document, doc_auto.id))
        self.assertIsNone(db.session.get(Source, source_auto.id))

    def test_supprimer_document_interdit_pour_lecteur(self):
        self.login(self.lecteur)
        with self.client.session_transaction() as sess:
            sess['arbre_id'] = self.arbre.id

        res = self.client.post(f'/document/{self.doc.id}/supprimer')
        self.assertEqual(res.status_code, 403)
        self.assertIsNotNone(db.session.get(Document, self.doc.id))

    def test_prompt_paleographie_multilingue(self):
        from services.transcription import PALEOGRAPHIE_SYSTEM_PROMPT
        self.assertIn("Kurrentschrift", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("Latin", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("Alsace", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("Grec", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("Solitréo", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("Thessalonique", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("Saragoussi", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("Traduction fidèle en français", PALEOGRAPHIE_SYSTEM_PROMPT)
        self.assertIn("signatures", PALEOGRAPHIE_SYSTEM_PROMPT)

    def test_transcrire_sans_cle_api(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': '', 'ANTHROPIC_API_KEY': ''}, clear=True):
            res = transcrire_acte_image(self.test_filepath)
            self.assertFalse(res['success'])
            self.assertIn("non configuré", res['error'])

    def test_transcrire_fichier_inexistant(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'dummy_key'}):
            res = transcrire_acte_image('/tmp/fichier_qui_nexiste_pas_12345.jpg')
            self.assertFalse(res['success'])
            self.assertIn("Fichier introuvable", res['error'])

    def test_transcrire_format_invalide(self):
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'dummy_key'}):
            res = transcrire_acte_image(self.test_filepath, mimetype='text/plain')
            self.assertFalse(res['success'])
            self.assertIn("Format non pris en charge", res['error'])

    @patch('services.transcription.urllib.request.urlopen')
    def test_transcrire_gemini_mode_approfondi_modele_pro(self, mock_urlopen):
        import io
        fake_response = io.BytesIO(b'{"candidates": [{"content": {"parts": [{"text": "Transcription test"}]}}]}')
        mock_urlopen.return_value.__enter__.return_value = fake_response

        with patch.dict(os.environ, {'GEMINI_API_KEY': 'dummy_gemini', 'ANTHROPIC_API_KEY': ''}):
            res = transcrire_acte_image(self.test_filepath, mode='approfondi')
            self.assertTrue(res['success'])
            self.assertEqual(res['transcription'], "Transcription test")
            req = mock_urlopen.call_args[0][0]
            self.assertTrue(
                "gemini-pro-latest" in req.full_url or "gemini-2.5-pro" in req.full_url,
                f"L'URL doit cibler un modèle pro : {req.full_url}"
            )

    @patch('services.transcription.urllib.request.urlopen')
    def test_transcrire_anthropic_si_cle_presente(self, mock_urlopen):
        import io
        fake_response = io.BytesIO(b'{"content": [{"type": "text", "text": "Transcription Claude test"}]}')
        mock_urlopen.return_value.__enter__.return_value = fake_response

        with patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'sk-ant-test', 'GEMINI_API_KEY': 'dummy_gemini'}):
            res = transcrire_acte_image(self.test_filepath)
            self.assertTrue(res['success'])
            self.assertEqual(res['transcription'], "Transcription Claude test")
            req = mock_urlopen.call_args[0][0]
            self.assertIn("api.anthropic.com", req.full_url)

