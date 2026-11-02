import os
import tempfile
import unittest
import uuid
from sqlalchemy import text

import tests.db_isolee  # noqa: F401
from app import (
    Arbre,
    ArbreMembre,
    Personne,
    Source,
    User,
    app,
    db,
    generate_gedcom_content,
    parse_and_import_gedcom,
)
from migrations import appliquer_migrations


class TestSourceUrlActe(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.csrf_backup = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False
        self.users = []

        # Création du propriétaire et de l'arbre
        self.owner = self.creer_user('owner')
        self.arbre = Arbre(nom="Arbre URL Acte", proprietaire_id=self.owner.id)
        db.session.add(self.arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.owner.id, role='proprietaire'))

        # Membres avec rôles lecteur et contributeur
        self.u_lecteur = self.creer_user('lecteur')
        self.u_contributeur = self.creer_user('contributeur')
        self.u_etranger = self.creer_user('etranger')

        for u in [self.u_lecteur, self.u_contributeur, self.u_etranger]:
            a = Arbre(nom=f"Arbre {u.nom_affichage}", proprietaire_id=u.id)
            db.session.add(a)
            db.session.flush()
            db.session.add(ArbreMembre(arbre_id=a.id, user_id=u.id, role='proprietaire'))

        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.u_lecteur.id, role='lecteur'))
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.u_contributeur.id, role='contributeur'))

        # Personne décédée (publique)
        self.personne = Personne(
            nom="Martin", prenom="Paul", sexe="M", statut_vital="decede",
            date_naissance="1870", date_deces="1940", arbre_id=self.arbre.id,
            user_id=self.owner.id, confidentialite="publique"
        )
        # Personne vivante (anonymisée pour le public)
        self.personne_vivante = Personne(
            nom="Martin", prenom="Claire", sexe="F", statut_vital="vivant",
            date_naissance="2015", arbre_id=self.arbre.id,
            user_id=self.owner.id, confidentialite="privee"
        )
        db.session.add_all([self.personne, self.personne_vivante])
        db.session.commit()

        # Source de départ
        self.source = Source(
            user_id=self.owner.id, arbre_id=self.arbre.id, personne_id=self.personne.id,
            titre="Acte de naissance", type_source="acte", reference="AD75 1870/123",
            url_acte="https://archives.paris.fr/acte/123"
        )
        db.session.add(self.source)
        db.session.commit()

    def tearDown(self):
        db.session.rollback()
        for u in self.users:
            if db.session.get(User, u.id):
                Source.query.filter_by(user_id=u.id).delete()
                Personne.query.filter_by(user_id=u.id).delete()
                ArbreMembre.query.filter_by(user_id=u.id).delete()
                Arbre.query.filter_by(proprietaire_id=u.id).delete()
                db.session.delete(u)
        db.session.commit()
        app.config['WTF_CSRF_ENABLED'] = self.csrf_backup
        self.app_ctx.pop()

    def creer_user(self, suffix):
        user = User(
            email=f'url_acte_{suffix}_{uuid.uuid4().hex[:6]}@famiya.fr',
            nom_affichage=f'User {suffix}',
            partage_correspondances=True,
            mode_confidentialite='public',
            confidentialite_arbre='public'
        )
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

    # 1. Migration idempotente
    def test_migration_idempotente(self):
        # Exécuter deux fois de suite
        appliquer_migrations()
        appliquer_migrations()

        # Vérifier que la colonne existe exactement une seule fois
        cols = [row[1] for row in db.session.execute(text('PRAGMA table_info("source")')).fetchall()]
        self.assertEqual(cols.count('url_acte'), 1)

        # Vérifier que les données existantes sont préservées
        src = db.session.get(Source, self.source.id)
        self.assertIsNotNone(src)
        self.assertEqual(src.titre, "Acte de naissance")
        self.assertEqual(src.url_acte, "https://archives.paris.fr/acte/123")

    # 2. URL valide enregistrée
    def test_url_valide_enregistree_ajout_et_modification(self):
        c = self.client_sur_arbre(self.owner, self.arbre.id)
        # Ajout avec URL valide
        res = c.post(f'/personne/{self.personne.id}/source/ajouter', data={
            'titre': 'Acte de mariage',
            'type_source': 'acte',
            'reference': '1895/MAR/45',
            'url_acte': 'https://archives.culture.gouv.fr/acte/mariage/45'
        })
        self.assertEqual(res.status_code, 302)
        nouvelle_source = Source.query.filter_by(titre='Acte de mariage').first()
        self.assertIsNotNone(nouvelle_source)
        self.assertEqual(nouvelle_source.url_acte, 'https://archives.culture.gouv.fr/acte/mariage/45')

        # Modification avec une autre URL valide (http)
        res_mod = c.post(f'/source/{nouvelle_source.id}/modifier', data={
            'titre': 'Acte de mariage modifié',
            'type_source': 'acte',
            'url_acte': 'http://archives.departement.fr/viewer/999'
        })
        self.assertEqual(res_mod.status_code, 302)
        db.session.refresh(nouvelle_source)
        self.assertEqual(nouvelle_source.url_acte, 'http://archives.departement.fr/viewer/999')

        # Modification avec schéma en majuscules (RFC 3986)
        res_maj = c.post(f'/source/{nouvelle_source.id}/modifier', data={
            'titre': 'Acte de mariage majuscule',
            'type_source': 'acte',
            'url_acte': 'HTTPS://archives.paris.fr/acte/majuscule'
        })
        self.assertEqual(res_maj.status_code, 302)
        db.session.refresh(nouvelle_source)
        self.assertEqual(nouvelle_source.url_acte, 'HTTPS://archives.paris.fr/acte/majuscule')

        # Modification avec valeur vide autorisée
        res_vide = c.post(f'/source/{nouvelle_source.id}/modifier', data={
            'titre': 'Acte de mariage sans url',
            'type_source': 'acte',
            'url_acte': ''
        })
        self.assertEqual(res_vide.status_code, 302)
        db.session.refresh(nouvelle_source)
        self.assertIsNone(nouvelle_source.url_acte)

    # 3. Validation : URLs invalides refusées
    def test_urls_invalides_refusees(self):
        c = self.client_sur_arbre(self.owner, self.arbre.id)
        invalides = [
            'javascript:alert(1)',
            'data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==',
            'file:///etc/passwd',
            'http://',
            'https://',
            'http:///etc/passwd',
            'https://' + ('a' * 501),
            'ftp://archives.fr/acte',
            'http://example.com/test\n0 @I999@ INDI',
            'http://example.com/test space'
        ]

        for u in invalides:
            res = c.post(f'/personne/{self.personne.id}/source/ajouter', data={
                'titre': f'Source invalide {u[:10]}',
                'type_source': 'acte',
                'url_acte': u
            })
            # Doit renvoyer le formulaire avec erreur (200) sans enregistrer
            self.assertEqual(res.status_code, 200, f"L'URL {u} n'a pas été refusée")
            html_err = res.get_data(as_text=True)
            self.assertTrue("L'URL" in html_err or "L&#39;URL" in html_err)
            src_cree = Source.query.filter_by(titre=f'Source invalide {u[:10]}').first()
            self.assertIsNone(src_cree, f"La source avec {u} ne devait pas être créée")

            # Même refus lors de la modification
            res_mod = c.post(f'/source/{self.source.id}/modifier', data={
                'titre': self.source.titre,
                'type_source': self.source.type_source,
                'url_acte': u
            })
            self.assertEqual(res_mod.status_code, 200)
            db.session.refresh(self.source)
            self.assertEqual(self.source.url_acte, "https://archives.paris.fr/acte/123")

    # 4. Rôle lecteur refusé (403)
    def test_role_lecteur_refuse_modification(self):
        c_lecteur = self.client_sur_arbre(self.u_lecteur, self.arbre.id)
        # Modification refusée (403)
        res = c_lecteur.post(f'/source/{self.source.id}/modifier', data={
            'titre': 'Hacked',
            'type_source': 'acte',
            'url_acte': 'https://hacked.fr'
        })
        self.assertEqual(res.status_code, 403)
        # Ajout refusé (403)
        res_ajout = c_lecteur.post(f'/personne/{self.personne.id}/source/ajouter', data={
            'titre': 'Ajout pirate',
            'type_source': 'acte'
        })
        self.assertEqual(res_ajout.status_code, 403)

    # 5. Non-membre -> 404
    def test_non_membre_404(self):
        c_etranger = self.client_sur_arbre(self.u_etranger)
        # Accès à la source d'un arbre dont il n'est pas membre
        res = c_etranger.get(f'/source/{self.source.id}/modifier')
        self.assertEqual(res.status_code, 404)

        res_post = c_etranger.post(f'/source/{self.source.id}/modifier', data={
            'titre': 'Tentative',
            'type_source': 'acte'
        })
        self.assertEqual(res_post.status_code, 404)

        res_ajout = c_etranger.post(f'/personne/{self.personne.id}/source/ajouter', data={
            'titre': 'Tentative ajout',
            'type_source': 'acte'
        })
        self.assertEqual(res_ajout.status_code, 404)

    # 6. Fiche publique & anonymisation
    def test_fiche_publique_anonymisation(self):
        c = app.test_client()

        # Personne publique décédée : la fiche et le lien sont visibles
        res_pub = c.get(f'/arbre/public/personne/{self.personne.id}')
        self.assertEqual(res_pub.status_code, 200)
        html_pub = res_pub.get_data(as_text=True)
        self.assertIn("Voir l'acte en ligne", html_pub)
        self.assertIn('target="_blank"', html_pub)
        self.assertIn('rel="noopener noreferrer"', html_pub)
        self.assertIn(self.source.url_acte, html_pub)

        # Personne vivante : source attachée
        src_vivante = Source(
            user_id=self.owner.id, arbre_id=self.arbre.id, personne_id=self.personne_vivante.id,
            titre="Acte confidentiel", type_source="acte",
            url_acte="https://confidentiel.fr/acte"
        )
        db.session.add(src_vivante)
        db.session.commit()

        # La fiche publique de la personne vivante est bloquée (403)
        res_viv = c.get(f'/arbre/public/personne/{self.personne_vivante.id}')
        self.assertEqual(res_viv.status_code, 403)
        self.assertNotIn("https://confidentiel.fr/acte", res_viv.get_data(as_text=True))

    # 7. Test d'échappement XSS
    def test_echappement_xss_url(self):
        xss_url = 'https://example.com/test?param="><script>alert("XSS")</script>'
        self.source.url_acte = xss_url
        db.session.commit()

        c_auth = self.client_sur_arbre(self.owner, self.arbre.id)
        res_p = c_auth.get(f'/personne/{self.personne.id}')
        html_p = res_p.get_data(as_text=True)
        # Pas d'injection brute du tag <script>
        self.assertNotIn('<script>alert("XSS")</script>', html_p)
        # Mais l'URL échappée est présente (guillemets et chevrons encodés)
        self.assertIn('&#34;&gt;&lt;script&gt;alert(&#34;XSS&#34;)&lt;/script&gt;', html_p)

        c_public = app.test_client()
        res_pub = c_public.get(f'/arbre/public/personne/{self.personne.id}')
        html_pub = res_pub.get_data(as_text=True)
        self.assertNotIn('<script>alert("XSS")</script>', html_pub)
        self.assertIn('&#34;&gt;&lt;script&gt;alert(&#34;XSS&#34;)&lt;/script&gt;', html_pub)

    # 8. GEDCOM : aller-retour avec _URL (niveau 1 et rétrocompatibilité niveau 2)
    def test_gedcom_aller_retour_url(self):
        gedcom_content = generate_gedcom_content(arbre_id=self.arbre.id, user_id=self.owner.id)
        # Vérifie que la balise exportée est au niveau 1
        self.assertIn("1 _URL https://archives.paris.fr/acte/123", gedcom_content)
        self.assertNotIn("2 _URL", gedcom_content)

        # Import dans un nouvel arbre/utilisateur
        dest_user = self.creer_user('dest')
        dest_arbre = Arbre(nom="Arbre Dest", proprietaire_id=dest_user.id)
        db.session.add(dest_arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=dest_arbre.id, user_id=dest_user.id, role='proprietaire'))
        db.session.commit()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".ged", delete=False, encoding="utf-8") as f:
            f.write(gedcom_content)
            fpath = f.name

        try:
            parse_and_import_gedcom(fpath, user_id=dest_user.id, arbre_id=dest_arbre.id)
        finally:
            if os.path.exists(fpath):
                os.remove(fpath)

        src_imported = Source.query.filter_by(arbre_id=dest_arbre.id).first()
        self.assertIsNotNone(src_imported)
        self.assertEqual(src_imported.url_acte, "https://archives.paris.fr/acte/123")

        # Rétrocompatibilité : un fichier avec l'ancien « 2 _URL » s'importe toujours
        ged_legacy = """0 HEAD
1 GEDC
2 VERS 5.5.1
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Marie /Martin/
1 SEX F
1 SOUR @S1@
0 @S1@ SOUR
1 TITL Source legacy
2 _URL https://archives.paris.fr/acte/legacy
0 TRLR
"""
        legacy_user = self.creer_user('dest_legacy')
        legacy_arbre = Arbre(nom="Arbre Legacy", proprietaire_id=legacy_user.id)
        db.session.add(legacy_arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=legacy_arbre.id, user_id=legacy_user.id, role='proprietaire'))
        db.session.commit()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".ged", delete=False, encoding="utf-8") as f:
            f.write(ged_legacy)
            fpath_leg = f.name

        try:
            parse_and_import_gedcom(fpath_leg, user_id=legacy_user.id, arbre_id=legacy_arbre.id)
        finally:
            if os.path.exists(fpath_leg):
                os.remove(fpath_leg)

        src_legacy = Source.query.filter_by(arbre_id=legacy_arbre.id).first()
        self.assertIsNotNone(src_legacy)
        self.assertEqual(src_legacy.url_acte, "https://archives.paris.fr/acte/legacy")

    # 9. GEDCOM : import avec _URL invalide ignoré
    def test_gedcom_import_url_invalide_ignoree(self):
        ged_invalid = """0 HEAD
1 GEDC
2 VERS 5.5.1
1 CHAR UTF-8
0 @I1@ INDI
1 NAME Jean /Dupont/
1 SEX M
1 SOUR @S1@
0 @S1@ SOUR
1 TITL Source suspecte
2 _URL javascript:alert(document.cookie)
0 TRLR
"""
        dest_user = self.creer_user('dest2')
        dest_arbre = Arbre(nom="Arbre Dest 2", proprietaire_id=dest_user.id)
        db.session.add(dest_arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=dest_arbre.id, user_id=dest_user.id, role='proprietaire'))
        db.session.commit()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".ged", delete=False, encoding="utf-8") as f:
            f.write(ged_invalid)
            fpath = f.name

        try:
            nb_p, nb_f, nb_u, nb_s = parse_and_import_gedcom(fpath, user_id=dest_user.id, arbre_id=dest_arbre.id)
        finally:
            if os.path.exists(fpath):
                os.remove(fpath)

        self.assertEqual(nb_s, 1)
        src_imported = Source.query.filter_by(arbre_id=dest_arbre.id).first()
        self.assertIsNotNone(src_imported)
        self.assertEqual(src_imported.titre, "Source suspecte")
        # L'URL malveillante doit avoir été ignorée
        self.assertIsNone(src_imported.url_acte)
