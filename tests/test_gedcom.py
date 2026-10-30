import os
import tempfile
import unittest
import tests.db_isolee  # noqa: F401  (doit précéder l'import de app)
from app import (
    app,
    db,
    User,
    Personne,
    Union,
    Source,
    convert_french_date_to_gedcom,
    convert_gedcom_date_to_french,
    generate_gedcom_content,
    parse_and_import_gedcom,
)


class TestGedcom(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()

    def tearDown(self):
        self.app_ctx.pop()

    def test_convert_french_date_to_gedcom(self):
        # Date exacte
        self.assertEqual(convert_french_date_to_gedcom("12 décembre 1960"), "12 DEC 1960")
        self.assertEqual(convert_french_date_to_gedcom("12/12/1960"), "12 DEC 1960")
        self.assertEqual(convert_french_date_to_gedcom("15 mai 1880"), "15 MAY 1880")

        # Année seule et mois/année
        self.assertEqual(convert_french_date_to_gedcom("1960"), "1960")
        self.assertEqual(convert_french_date_to_gedcom("décembre 1960"), "DEC 1960")

        # Approximations (vers / avant / après)
        self.assertEqual(convert_french_date_to_gedcom("vers 1885"), "ABT 1885")
        self.assertEqual(convert_french_date_to_gedcom("environ 1885"), "ABT 1885")
        self.assertEqual(convert_french_date_to_gedcom("avant 1914"), "BEF 1914")
        self.assertEqual(convert_french_date_to_gedcom("après 1945"), "AFT 1945")

        # Forme phrase (non interprétable par parse_fuzzy_date)
        self.assertEqual(convert_french_date_to_gedcom("date inconnue"), "(date inconnue)")
        self.assertEqual(convert_french_date_to_gedcom("(déjà entre parenthèses)"), "(déjà entre parenthèses)")

    def test_convert_gedcom_date_to_french(self):
        self.assertEqual(convert_gedcom_date_to_french("12 DEC 1960"), "12 décembre 1960")
        self.assertEqual(convert_gedcom_date_to_french("ABT 1885"), "vers 1885")
        self.assertEqual(convert_gedcom_date_to_french("BEF 1914"), "avant 1914")
        self.assertEqual(convert_gedcom_date_to_french("AFT 1945"), "après 1945")
        self.assertEqual(convert_gedcom_date_to_french("(date inconnue)"), "date inconnue")

    def test_export_structure_and_links(self):
        # Utilise le compte de démo existant
        demo = User.query.filter_by(email="demo@famiya.fr").first()
        self.assertIsNotNone(demo)

        ged = generate_gedcom_content(user_id=demo.id)

        # En-tête standard et soumissionnaire
        self.assertIn("0 HEAD", ged)
        self.assertIn("1 SOUR Famiya", ged)
        self.assertIn("1 SUBM @U1@", ged)
        self.assertIn("2 VERS 5.5.1", ged)
        self.assertIn("1 CHAR UTF-8", ged)
        self.assertIn("0 @U1@ SUBM", ged)
        self.assertIn("1 NAME Famiya", ged)

        # Individus et nom de jeune fille
        self.assertIn("1 NAME Jean /Martin/", ged)
        self.assertIn("1 NAME Marie Louise /Bernard/", ged)
        self.assertIn("2 _MARNM Martin", ged)

        # Dates converties
        self.assertIn("2 DATE 15 MAY 1880", ged)
        self.assertIn("2 DATE ABT 1885", ged)
        self.assertIn("2 DATE 12 DEC 1960", ged)

        # Liens familiaux
        self.assertIn("1 FAMC @F", ged)
        self.assertIn("1 FAMS @F", ged)
        self.assertIn("0 @F", ged)
        self.assertIn("1 HUSB @I", ged)
        self.assertIn("1 WIFE @I", ged)
        self.assertIn("1 CHIL @I", ged)

        # Sources (PUBL et NOTE de consultation) et fin de fichier
        self.assertIn("0 @S", ged)
        self.assertIn("1 PUBL Archives de Paris", ged)
        self.assertIn("1 NOTE Consulté le 15 JAN 2026", ged)
        self.assertIn("0 TRLR", ged)

    def test_export_masquer_vivants(self):
        user = User(email="test_export_prive@famiya.fr", nom_affichage="Test Privé")
        user.set_password("test1234")
        db.session.add(user)
        db.session.flush()

        try:
            p_decede = Personne(
                user_id=user.id,
                nom="Martin",
                prenom="Ancêtre",
                sexe="M",
                date_naissance="1850",
                date_deces="1920",
            )
            p_vivant = Personne(
                user_id=user.id,
                nom="Martin",
                prenom="Jeune",
                sexe="F",
                date_naissance="2000",
                lieu_naissance="Paris",
                profession="Ingénieur",
                notes="Donnée privée",
            )
            db.session.add_all([p_decede, p_vivant])
            db.session.flush()

            u = Union(user_id=user.id, conjoint1_id=p_decede.id)
            db.session.add(u)
            db.session.flush()
            p_vivant.union_parentale_id = u.id

            src = Source(user_id=user.id, personne_id=p_vivant.id, titre="Source confidentielle")
            db.session.add(src)
            db.session.commit()

            ged_public = generate_gedcom_content(user_id=user.id, masquer_vivants=True)

            # L'ancêtre décédé apparaît normalement
            self.assertIn("Ancêtre /Martin/", ged_public)
            self.assertIn("1850", ged_public)

            # La personne vivante est masquée
            self.assertNotIn("Jeune", ged_public)
            self.assertNotIn("Ingénieur", ged_public)
            self.assertNotIn("Donnée privée", ged_public)
            self.assertNotIn("Source confidentielle", ged_public)
            self.assertIn("1 NAME Privé /PRIVÉ/", ged_public)
            self.assertIn("1 SEX F", ged_public)

            # Mais son lien de filiation FAMC est préservé
            self.assertIn("1 FAMC @F1@", ged_public)

        finally:
            Source.query.filter_by(user_id=user.id).delete()
            Personne.query.filter_by(user_id=user.id).delete()
            Union.query.filter_by(user_id=user.id).delete()
            User.query.filter_by(id=user.id).delete()
            db.session.commit()

    def test_roundtrip_demo_tree(self):
        demo = User.query.filter_by(email="demo@famiya.fr").first()
        demo_p = Personne.query.filter_by(user_id=demo.id).count()
        demo_u = Union.query.filter_by(user_id=demo.id).count()
        demo_s = Source.query.filter_by(user_id=demo.id).count()

        ged_data = generate_gedcom_content(user_id=demo.id)

        target_user = User(email="test_roundtrip_unit@famiya.fr", nom_affichage="Test Roundtrip")
        target_user.set_password("test1234")
        db.session.add(target_user)
        db.session.commit()

        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".ged", delete=False, encoding="utf-8") as f:
                f.write(ged_data)
                fpath = f.name

            try:
                nb_p, nb_f, nb_u, nb_s = parse_and_import_gedcom(fpath, user_id=target_user.id)
            finally:
                os.remove(fpath)

            self.assertEqual(nb_p, demo_p)
            self.assertEqual(nb_u, demo_u)
            self.assertEqual(nb_s, demo_s)

            # Vérifie les comptes en base
            self.assertEqual(Personne.query.filter_by(user_id=target_user.id).count(), demo_p)
            self.assertEqual(Union.query.filter_by(user_id=target_user.id).count(), demo_u)
            self.assertEqual(Source.query.filter_by(user_id=target_user.id).count(), demo_s)

            # Vérifie le contenu précis des sources réimportées
            imported_src = Source.query.filter_by(user_id=target_user.id, titre="Acte de naissance de Jean Martin").first()
            self.assertIsNotNone(imported_src)
            self.assertEqual(imported_src.reference, "Archives de Paris - V4E 4512, acte n° 142")
            self.assertEqual(imported_src.date_consultation, "15 janvier 2026")
            self.assertEqual(imported_src.notes, "Acte original conservé aux archives départementales.")

        finally:
            Source.query.filter_by(user_id=target_user.id).delete()
            Personne.query.filter_by(user_id=target_user.id).delete()
            Union.query.filter_by(user_id=target_user.id).delete()
            User.query.filter_by(id=target_user.id).delete()
            db.session.commit()

    def test_admin_export_permissions(self):
        demo = User.query.filter_by(email="demo@famiya.fr").first()
        cousin = User.query.filter_by(email="cousin@famiya.fr").first()
        admin = User.query.filter_by(email="admin@famiya.fr").first()

        self.assertIsNotNone(demo)
        self.assertIsNotNone(cousin)
        self.assertIsNotNone(admin)

        demo_id = demo.id

        # Libérer temporairement l'app_context pour que chaque test_client ait son propre contexte de requête propre
        self.app_ctx.pop()

        prev_csrf = app.config.get("WTF_CSRF_ENABLED", True)
        prev_testing = app.config.get("TESTING", False)
        app.config["WTF_CSRF_ENABLED"] = False
        app.config["TESTING"] = True

        try:
            # 1. Utilisateur non connecté -> redirection login (302)
            client_anon = app.test_client()
            res_anon = client_anon.get(f"/admin/user/{demo_id}/export")
            self.assertEqual(res_anon.status_code, 302)

            # 2. Utilisateur connecté non-admin (cousin) -> refus 403 Forbidden
            client_user = app.test_client()
            client_user.post("/connexion", data={"email": "cousin@famiya.fr", "mot_de_passe": "cousin1234"})
            res_user = client_user.get(f"/admin/user/{demo_id}/export")
            self.assertEqual(res_user.status_code, 403)

            # 3. Administrateur connecté -> 200 OK avec fichier GEDCOM valide
            client_admin = app.test_client()
            client_admin.post("/connexion", data={"email": "admin@famiya.fr", "mot_de_passe": "password"})
            res_admin = client_admin.get(f"/admin/user/{demo_id}/export")
            self.assertEqual(res_admin.status_code, 200)

            # Vérification des headers et du nom de fichier
            cd = res_admin.headers.get("Content-Disposition", "")
            self.assertIn(f"famiya-user{demo_id}-", cd)
            self.assertIn(".ged", cd)
            self.assertNotIn("demo@famiya.fr", cd)

            # Vérification du contenu GEDCOM
            content = res_admin.data.decode("utf-8")
            self.assertIn("0 HEAD", content)
            self.assertIn("1 SOUR Famiya", content)
            self.assertIn("Jean /Martin/", content)
            self.assertIn("0 TRLR", content)
        finally:
            app.config["WTF_CSRF_ENABLED"] = prev_csrf
            app.config["TESTING"] = prev_testing
            self.app_ctx = app.app_context()
            self.app_ctx.push()

    def test_subm_and_sources_publ_note_roundtrip_and_compat(self):
        # 1. Vérification de l'export sur le compte demo
        demo = User.query.filter_by(email="demo@famiya.fr").first()
        self.assertIsNotNone(demo)
        ged = generate_gedcom_content(user_id=demo.id)

        # Enregistrement SUBM et référence dans l'en-tête
        self.assertIn("1 SUBM @U1@", ged)
        self.assertIn("0 @U1@ SUBM", ged)
        self.assertIn("1 NAME Famiya", ged)

        # Vérification du format des sources : 1 PUBL et 1 NOTE Consulté le
        self.assertIn("1 PUBL Archives de Paris", ged)
        self.assertIn("1 NOTE Consulté le 15 JAN 2026", ged)
        self.assertNotIn("1 REFN Archives de Paris", ged)

        # 2. Test d'import du nouveau format (PUBL + NOTE Consulté le)
        test_user = User(email="test_source_format@famiya.fr", nom_affichage="Test Format")
        test_user.set_password("pass1234")
        db.session.add(test_user)
        db.session.commit()

        try:
            new_format_ged = (
                "0 HEAD\n"
                "1 SOUR Famiya\n"
                "1 SUBM @U1@\n"
                "1 GEDC\n"
                "2 VERS 5.5.1\n"
                "2 FORM LINEAGE-LINKED\n"
                "1 CHAR UTF-8\n"
                "0 @U1@ SUBM\n"
                "1 NAME Famiya\n"
                "0 @I1@ INDI\n"
                "1 NAME Albert /Camus/\n"
                "1 SEX M\n"
                "1 SOUR @S1@\n"
                "0 @S1@ SOUR\n"
                "1 TITL Acte de naissance\n"
                "1 PUBL ARCH-1913-B12\n"
                "1 NOTE Consulté le 7 NOV 2025\n"
                "2 CONT Document certifié conforme par la mairie.\n"
                "0 TRLR\n"
            )
            with tempfile.NamedTemporaryFile(mode="w", suffix=".ged", delete=False, encoding="utf-8") as f:
                f.write(new_format_ged)
                fpath_new = f.name

            try:
                parse_and_import_gedcom(fpath_new, user_id=test_user.id)
            finally:
                if os.path.exists(fpath_new):
                    os.remove(fpath_new)

            src = Source.query.filter_by(user_id=test_user.id).first()
            self.assertIsNotNone(src)
            self.assertEqual(src.titre, "Acte de naissance")
            self.assertEqual(src.reference, "ARCH-1913-B12")
            self.assertEqual(src.date_consultation, "7 novembre 2025")
            self.assertEqual(src.notes, "Document certifié conforme par la mairie.")

            # Nettoyage intermédiaire
            Source.query.filter_by(user_id=test_user.id).delete()
            Personne.query.filter_by(user_id=test_user.id).delete()
            Union.query.filter_by(user_id=test_user.id).delete()
            db.session.commit()

            # 3. Test de rétro-compatibilité (ancien export avec REFN et DATA/DATE)
            legacy_format_ged = (
                "0 HEAD\n"
                "1 SOUR OldApp\n"
                "1 GEDC\n"
                "2 VERS 5.5.1\n"
                "2 FORM LINEAGE-LINKED\n"
                "1 CHAR UTF-8\n"
                "0 @I1@ INDI\n"
                "1 NAME Victor /Hugo/\n"
                "1 SEX M\n"
                "1 SOUR @S1@\n"
                "0 @S1@ SOUR\n"
                "1 TITL Registre paroissial\n"
                "1 REFN REG-1802-VH\n"
                "1 DATA\n"
                "2 DATE 26 FEB 2024\n"
                "1 NOTE Note ancienne d'archive.\n"
                "0 TRLR\n"
            )
            with tempfile.NamedTemporaryFile(mode="w", suffix=".ged", delete=False, encoding="utf-8") as f:
                f.write(legacy_format_ged)
                fpath_leg = f.name

            try:
                parse_and_import_gedcom(fpath_leg, user_id=test_user.id)
            finally:
                if os.path.exists(fpath_leg):
                    os.remove(fpath_leg)

            src_leg = Source.query.filter_by(user_id=test_user.id).first()
            self.assertIsNotNone(src_leg)
            self.assertEqual(src_leg.titre, "Registre paroissial")
            self.assertEqual(src_leg.reference, "REG-1802-VH")
            self.assertEqual(src_leg.date_consultation, "26 février 2024")
            self.assertEqual(src_leg.notes, "Note ancienne d'archive.")

        finally:
            Source.query.filter_by(user_id=test_user.id).delete()
            Personne.query.filter_by(user_id=test_user.id).delete()
            Union.query.filter_by(user_id=test_user.id).delete()
            User.query.filter_by(id=test_user.id).delete()
            db.session.commit()


if __name__ == "__main__":
    unittest.main()
