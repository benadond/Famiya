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
from services.arbre import actions_autorisees_pour_personne


class TestAjoutProches(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.csrf_backup = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False

        self.users = []

        # Arbre 1 : principal
        self.owner = self.creer_user('owner_proches')
        self.arbre1 = Arbre(nom="Arbre Proches 1", proprietaire_id=self.owner.id)
        db.session.add(self.arbre1)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre1.id, user_id=self.owner.id, role='proprietaire'))

        # Membres dans arbre 1
        self.u_validateur = self.creer_user('validateur_proches')
        self.u_contributeur = self.creer_user('contributeur_proches')
        self.u_lecteur = self.creer_user('lecteur_proches')

        db.session.add(ArbreMembre(arbre_id=self.arbre1.id, user_id=self.u_validateur.id, role='validateur'))
        db.session.add(ArbreMembre(arbre_id=self.arbre1.id, user_id=self.u_contributeur.id, role='contributeur'))
        db.session.add(ArbreMembre(arbre_id=self.arbre1.id, user_id=self.u_lecteur.id, role='lecteur'))

        # Arbre 2 : étranger
        self.u_autre = self.creer_user('autre_proches')
        self.arbre2 = Arbre(nom="Arbre Proches 2", proprietaire_id=self.u_autre.id)
        db.session.add(self.arbre2)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre2.id, user_id=self.u_autre.id, role='proprietaire'))

        # Personne de référence dans arbre 1
        self.p_ref = Personne(
            user_id=self.owner.id,
            arbre_id=self.arbre1.id,
            nom="Martin",
            prenom="Jean",
            sexe="M",
            statut_vital="vivant",
            confidentialite="publique"
        )
        db.session.add(self.p_ref)

        # Personne dans arbre 2
        self.p_autre = Personne(
            user_id=self.u_autre.id,
            arbre_id=self.arbre2.id,
            nom="Dubois",
            prenom="Claire",
            sexe="F",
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
        user.set_password("secret123")
        db.session.add(user)
        db.session.flush()
        self.users.append(user)
        return user

    def client_sur_arbre(self, user, arbre_id):
        from flask import g
        g.pop('_login_user', None)
        client = app.test_client()
        with client.session_transaction() as sess:
            sess['_user_id'] = str(user.id)
            sess['_fresh'] = True
            if arbre_id:
                sess['arbre_id'] = arbre_id
        return client

    # 1. Chaque relation crée les bons liens
    def test_ajout_parent_cree_et_complete_union_parentale(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)

        # Ajouter un père
        res = c.post(
            f'/personne/ajouter?relation=parent&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Antoine', 'sexe': 'M', 'statut_vital': 'décédé', 'confidentialite': 'publique'}
        )
        self.assertEqual(res.status_code, 302)
        self.assertIn(f'/personne/{self.p_ref.id}/arbre', res.headers.get('Location', ''))

        db.session.refresh(self.p_ref)
        self.assertIsNotNone(self.p_ref.union_parentale_id)
        self.assertIsNotNone(self.p_ref.pere)
        self.assertEqual(self.p_ref.pere.prenom, 'Antoine')
        self.assertIsNone(self.p_ref.mere)

        # Compléter avec une mère
        res2 = c.post(
            f'/personne/ajouter?relation=parent&de={self.p_ref.id}',
            data={'nom': 'Durand', 'prenom': 'Sophie', 'sexe': 'F', 'statut_vital': 'décédé', 'confidentialite': 'publique'}
        )
        self.assertEqual(res2.status_code, 302)

        db.session.refresh(self.p_ref)
        self.assertIsNotNone(self.p_ref.pere)
        self.assertIsNotNone(self.p_ref.mere)
        self.assertEqual(self.p_ref.pere.prenom, 'Antoine')
        self.assertEqual(self.p_ref.mere.prenom, 'Sophie')

    def test_ajout_conjoint(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        res = c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}',
            data={
                'nom': 'Leroy',
                'prenom': 'Camille',
                'sexe': 'F',
                'statut_vital': 'vivant',
                'confidentialite': 'publique',
                'type_union': 'mariage',
                'date_union': '15/06/1910',
                'lieu_union': 'Bordeaux'
            }
        )
        self.assertEqual(res.status_code, 302)
        self.assertIn(f'/personne/{self.p_ref.id}/arbre', res.headers.get('Location', ''))

        db.session.refresh(self.p_ref)
        self.assertEqual(len(self.p_ref.unions), 1)
        u = self.p_ref.unions[0]
        self.assertEqual(u.type_union, 'mariage')
        self.assertEqual(u.date_union, '15/06/1910')
        self.assertEqual(u.lieu_union, 'Bordeaux')
        conjoint = u.autre_conjoint(self.p_ref.id)
        self.assertIsNotNone(conjoint)
        self.assertEqual(conjoint.prenom, 'Camille')
        self.assertEqual(conjoint.nom, 'Leroy')

    def test_ajout_frere_soeur(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # Créer d'abord un parent
        c.post(
            f'/personne/ajouter?relation=parent&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Antoine', 'sexe': 'M', 'statut_vital': 'décédé', 'confidentialite': 'publique'}
        )
        db.session.refresh(self.p_ref)
        up_id = self.p_ref.union_parentale_id
        self.assertIsNotNone(up_id)

        # Ajouter une sœur
        res = c.post(
            f'/personne/ajouter?relation=frere_soeur&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Jeanne', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        self.assertEqual(res.status_code, 302)

        soeur = Personne.query.filter_by(arbre_id=self.arbre1.id, prenom='Jeanne').first()
        self.assertIsNotNone(soeur)
        self.assertEqual(soeur.union_parentale_id, up_id)

    def test_ajout_enfant_unique_union(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # Créer une union pour p_ref
        c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}',
            data={'nom': 'Leroy', 'prenom': 'Camille', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        db.session.refresh(self.p_ref)
        self.assertEqual(len(self.p_ref.unions), 1)
        union_id = self.p_ref.unions[0].id

        # Ajouter un enfant sans spécifier union_id (unique union)
        res = c.post(
            f'/personne/ajouter?relation=enfant&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Lucas', 'sexe': 'M', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        self.assertEqual(res.status_code, 302)

        enfant = Personne.query.filter_by(arbre_id=self.arbre1.id, prenom='Lucas').first()
        self.assertIsNotNone(enfant)
        self.assertEqual(enfant.union_parentale_id, union_id)

    def test_ajout_enfant_sans_union_existante(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        self.assertEqual(len(self.p_ref.unions), 0)

        # Ajouter enfant sans union préalable (conjoint inconnu)
        res = c.post(
            f'/personne/ajouter?relation=enfant&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Paul', 'sexe': 'M', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        self.assertEqual(res.status_code, 302)

        enfant = Personne.query.filter_by(arbre_id=self.arbre1.id, prenom='Paul').first()
        self.assertIsNotNone(enfant)
        self.assertIsNotNone(enfant.union_parentale_id)
        db.session.refresh(self.p_ref)
        self.assertEqual(len(self.p_ref.unions), 1)
        self.assertEqual(self.p_ref.unions[0].id, enfant.union_parentale_id)

    # 2. Refus d'un troisième parent
    def test_refus_troisieme_parent(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # Créer père et mère
        c.post(
            f'/personne/ajouter?relation=parent&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Antoine', 'sexe': 'M', 'statut_vital': 'décédé', 'confidentialite': 'publique'}
        )
        c.post(
            f'/personne/ajouter?relation=parent&de={self.p_ref.id}',
            data={'nom': 'Durand', 'prenom': 'Sophie', 'sexe': 'F', 'statut_vital': 'décédé', 'confidentialite': 'publique'}
        )
        db.session.refresh(self.p_ref)
        self.assertIsNotNone(self.p_ref.pere)
        self.assertIsNotNone(self.p_ref.mere)

        count_before = Personne.query.filter_by(arbre_id=self.arbre1.id).count()

        # Tentative d'ajout d'un 3ème parent
        res = c.post(
            f'/personne/ajouter?relation=parent&de={self.p_ref.id}',
            data={'nom': 'Autre', 'prenom': 'Troisieme', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'},
            follow_redirects=True
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("a déjà deux parents enregistrés", res.get_data(as_text=True))
        count_after = Personne.query.filter_by(arbre_id=self.arbre1.id).count()
        self.assertEqual(count_before, count_after)

    # 3. Frère/sœur sans parents -> message et aucune donnée créée
    def test_frere_soeur_sans_parents_refus(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        self.assertIsNone(self.p_ref.union_parentale_id)

        count_before = Personne.query.filter_by(arbre_id=self.arbre1.id).count()

        res = c.post(
            f'/personne/ajouter?relation=frere_soeur&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Louis', 'sexe': 'M', 'statut_vital': 'vivant', 'confidentialite': 'publique'},
            follow_redirects=True
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("Ajoutez d&#39;abord ses parents", res.get_data(as_text=True))
        count_after = Personne.query.filter_by(arbre_id=self.arbre1.id).count()
        self.assertEqual(count_before, count_after)

    # 4. Enfant avec plusieurs unions sans union_id -> redemande
    def test_enfant_plusieurs_unions_sans_union_id_redemande(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # Créer deux conjoints
        c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}',
            data={'nom': 'Leroy', 'prenom': 'Camille', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}',
            data={'nom': 'Moreau', 'prenom': 'Juliette', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        db.session.refresh(self.p_ref)
        self.assertEqual(len(self.p_ref.unions), 2)
        u1, u2 = self.p_ref.unions[0], self.p_ref.unions[1]

        count_before = Personne.query.filter_by(arbre_id=self.arbre1.id).count()

        # Envoi POST sans union_id
        res = c.post(
            f'/personne/ajouter?relation=enfant&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'EnfantIncertain', 'sexe': 'M', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("sélectionner avec quel conjoint", res.get_data(as_text=True))
        self.assertEqual(Personne.query.filter_by(arbre_id=self.arbre1.id).count(), count_before)

        # Envoi POST avec union_id valide
        res2 = c.post(
            f'/personne/ajouter?relation=enfant&de={self.p_ref.id}&union_id={u2.id}',
            data={'nom': 'Martin', 'prenom': 'EnfantChoisi', 'sexe': 'M', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        self.assertEqual(res2.status_code, 302)
        enfant = Personne.query.filter_by(arbre_id=self.arbre1.id, prenom='EnfantChoisi').first()
        self.assertIsNotNone(enfant)
        self.assertEqual(enfant.union_parentale_id, u2.id)

    # 5. union_id d'une autre personne ou d'un autre arbre refusé
    def test_union_id_invalide_refuse(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)

        # Union dans un autre arbre
        u_autre = Union(
            user_id=self.u_autre.id,
            arbre_id=self.arbre2.id,
            conjoint1_id=self.p_autre.id
        )
        db.session.add(u_autre)

        # Autre personne et son union dans arbre1 (mais ne concerne pas p_ref)
        p_tierce = Personne(
            user_id=self.owner.id,
            arbre_id=self.arbre1.id,
            nom="Tierce",
            prenom="Personne",
            sexe="F",
            statut_vital="vivant",
            confidentialite="publique"
        )
        db.session.add(p_tierce)
        db.session.flush()

        u_tierce = Union(
            user_id=self.owner.id,
            arbre_id=self.arbre1.id,
            conjoint1_id=p_tierce.id
        )
        db.session.add(u_tierce)
        db.session.commit()

        # Union d'un autre arbre -> 400
        res = c.get(f'/personne/ajouter?relation=enfant&de={self.p_ref.id}&union_id={u_autre.id}')
        self.assertEqual(res.status_code, 400)

        # Union d'une autre personne dans le même arbre -> 400
        res2 = c.get(f'/personne/ajouter?relation=enfant&de={self.p_ref.id}&union_id={u_tierce.id}')
        self.assertEqual(res2.status_code, 400)

        # union_id non entier -> 400
        res3 = c.get(f'/personne/ajouter?relation=enfant&de={self.p_ref.id}&union_id=abc')
        self.assertEqual(res3.status_code, 400)

    # 6. Lecteur -> 403
    def test_lecteur_interdit_403(self):
        c = self.client_sur_arbre(self.u_lecteur, self.arbre1.id)
        res_get = c.get(f'/personne/ajouter?relation=parent&de={self.p_ref.id}')
        self.assertEqual(res_get.status_code, 403)

        res_post = c.post(
            f'/personne/ajouter?relation=parent&de={self.p_ref.id}',
            data={'nom': 'Martin', 'prenom': 'Test', 'sexe': 'M', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        self.assertEqual(res_post.status_code, 403)

    # 7. Personne d'un autre arbre -> 404
    def test_personne_autre_arbre_404(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # p_autre est dans arbre2
        res = c.get(f'/personne/ajouter?relation=parent&de={self.p_autre.id}')
        self.assertEqual(res.status_code, 404)

        # ID inexistant
        res_inexistant = c.get('/personne/ajouter?relation=parent&de=999999')
        self.assertEqual(res_inexistant.status_code, 404)

    # 8. Relation invalide -> pas de 500 (400)
    def test_relation_invalide_pas_de_500(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)

        # Relation inconnue
        res1 = c.get(f'/personne/ajouter?relation=cousin&de={self.p_ref.id}')
        self.assertEqual(res1.status_code, 400)

        # 'de' non numérique
        res2 = c.get('/personne/ajouter?relation=parent&de=non_entier')
        self.assertEqual(res2.status_code, 400)

        # 'relation' sans 'de'
        res3 = c.get('/personne/ajouter?relation=parent')
        self.assertEqual(res3.status_code, 400)

        # 'de' sans 'relation'
        res4 = c.get(f'/personne/ajouter?de={self.p_ref.id}')
        self.assertEqual(res4.status_code, 400)

    # 9. Fonction d'actions autorisées par rôle
    def test_actions_autorisees_par_role(self):
        # Pour le lecteur : seulement 'voir_fiche'
        actions_lecteur = actions_autorisees_pour_personne(self.p_ref, self.u_lecteur, self.arbre1)
        self.assertEqual(len(actions_lecteur), 1)
        self.assertEqual(actions_lecteur[0]['action'], 'voir_fiche')

        # Pour le contributeur : modification, ajout, mais PAS fusionner
        actions_contrib = actions_autorisees_pour_personne(self.p_ref, self.u_contributeur, self.arbre1)
        actions_noms_contrib = [a['action'] for a in actions_contrib]
        self.assertIn('voir_fiche', actions_noms_contrib)
        self.assertIn('modifier', actions_noms_contrib)
        self.assertIn('ajouter_photo', actions_noms_contrib)
        self.assertIn('ajouter_parent', actions_noms_contrib)
        self.assertIn('ajouter_conjoint', actions_noms_contrib)
        self.assertIn('ajouter_enfant', actions_noms_contrib)
        self.assertNotIn('fusionner', actions_noms_contrib)
        # Pas de frere_soeur car p_ref n'a pas encore de parents
        self.assertNotIn('ajouter_frere_soeur', actions_noms_contrib)

        # Pour le validateur et proprietaire : toutes les actions dont fusionner
        actions_validateur = actions_autorisees_pour_personne(self.p_ref, self.u_validateur, self.arbre1)
        actions_noms_val = [a['action'] for a in actions_validateur]
        self.assertIn('fusionner', actions_noms_val)

        actions_owner = actions_autorisees_pour_personne(self.p_ref, self.owner, self.arbre1)
        actions_noms_owner = [a['action'] for a in actions_owner]
        self.assertIn('fusionner', actions_noms_owner)

        # Règle frère/sœur : dès qu'il y a un parent, ajouter_frere_soeur devient disponible
        u_p = Union(user_id=self.owner.id, arbre_id=self.arbre1.id, conjoint1_id=self.p_ref.id)
        db.session.add(u_p)
        db.session.flush()
        self.p_ref.union_parentale_id = u_p.id
        db.session.commit()

        actions_avec_parents = actions_autorisees_pour_personne(self.p_ref, self.owner, self.arbre1)
        self.assertIn('ajouter_frere_soeur', actions_avec_parents)

        # Règle 2 parents : quand les deux parents sont renseignés, ajouter_parent disparaît
        p_mere = Personne(user_id=self.owner.id, arbre_id=self.arbre1.id, nom="Mère", prenom="Test", sexe="F")
        p_pere = Personne(user_id=self.owner.id, arbre_id=self.arbre1.id, nom="Père", prenom="Test", sexe="M")
        db.session.add_all([p_mere, p_pere])
        db.session.flush()
        u_p.conjoint1_id = p_pere.id
        u_p.conjoint2_id = p_mere.id
        db.session.commit()

        actions_deux_parents = actions_autorisees_pour_personne(self.p_ref, self.owner, self.arbre1)
        self.assertNotIn('ajouter_parent', actions_deux_parents)

    def test_actions_autorisees_personne_autre_arbre_vide(self):
        # p_autre est dans arbre2, user owner a les droits sur arbre1 : doit renvoyer liste vide
        actions = actions_autorisees_pour_personne(self.p_autre, self.owner, self.arbre1)
        self.assertEqual(len(actions), 0)

    def test_conjoint_conservation_champs_apres_erreur_validation(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # Soumission sans 'nom' obligatoire pour déclencher une erreur WTForms
        res = c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}',
            data={
                'nom': '',
                'prenom': 'Camille',
                'type_union': 'union_libre',
                'date_union': '12/03/1930',
                'lieu_union': 'Marseille'
            }
        )
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn('value="12/03/1930"', html)
        self.assertIn('value="Marseille"', html)
        self.assertIn('value="union_libre" selected', html)

    def test_enfant_pas_de_hidden_union_id_si_plusieurs_unions(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # Créer deux conjoints
        c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}',
            data={'nom': 'Leroy', 'prenom': 'Camille', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}',
            data={'nom': 'Moreau', 'prenom': 'Juliette', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        db.session.refresh(self.p_ref)
        u1, u2 = self.p_ref.unions[0], self.p_ref.unions[1]

        # Soumission avec union_id mais nom vide -> pas de doublon hidden union_id
        res = c.post(
            f'/personne/ajouter?relation=enfant&de={self.p_ref.id}&union_id={u1.id}',
            data={'nom': '', 'prenom': 'Lucas', 'union_id': str(u1.id)}
        )
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertNotIn(f'<input type="hidden" name="union_id" value="{u1.id}">', html)
        self.assertIn(f'<option value="{u1.id}" selected>', html)

    def test_racine_autre_arbre_ignoree(self):
        c = self.client_sur_arbre(self.owner, self.arbre1.id)
        # Passer la racine d'un autre arbre (p_autre dans arbre2)
        res = c.post(
            f'/personne/ajouter?relation=conjoint&de={self.p_ref.id}&racine={self.p_autre.id}',
            data={'nom': 'Test', 'prenom': 'Valide', 'sexe': 'F', 'statut_vital': 'vivant', 'confidentialite': 'publique'}
        )
        self.assertEqual(res.status_code, 302)
        # Ne doit pas inclure racine dans la redirection car appartenant à un autre arbre
        self.assertNotIn('racine=', res.headers.get('Location', ''))

    def test_page_arbre_expose_actions_par_role(self):
        # 1. Éditeur (contributeur) sur arbre 1 : actions de modification et d'ajout présentes
        c_contrib = self.client_sur_arbre(self.u_contributeur, self.arbre1.id)
        res_contrib = c_contrib.get(f'/personne/{self.p_ref.id}/arbre')
        self.assertEqual(res_contrib.status_code, 200)
        html_contrib = res_contrib.get_data(as_text=True)

        self.assertIn('"action": "voir_fiche"', html_contrib)
        self.assertIn('"action": "modifier"', html_contrib)
        self.assertIn('"action": "ajouter_parent"', html_contrib)
        self.assertIn('"action": "ajouter_conjoint"', html_contrib)
        self.assertIn('"action": "ajouter_enfant"', html_contrib)
        self.assertIn('"action": "ajouter_photo"', html_contrib)
        self.assertIn(f'/personne/{self.p_ref.id}', html_contrib)
        self.assertIn(f'/personne/{self.p_ref.id}/modifier', html_contrib)

        # Vérification également sur l'endpoint AJAX /api/arbre/data pour l'éditeur
        res_api_contrib = c_contrib.get(f'/api/arbre/data?id={self.p_ref.id}')
        self.assertEqual(res_api_contrib.status_code, 200)
        api_data_contrib = res_api_contrib.get_json()
        actions_contrib = api_data_contrib['tree_persons'][0]['actions']
        act_noms_contrib = [a['action'] for a in actions_contrib]
        self.assertIn('voir_fiche', act_noms_contrib)
        self.assertIn('modifier', act_noms_contrib)
        self.assertIn('ajouter_parent', act_noms_contrib)

        # 2. Lecteur sur arbre 1 : seulement 'voir_fiche'
        c_lecteur = self.client_sur_arbre(self.u_lecteur, self.arbre1.id)
        res_lecteur = c_lecteur.get(f'/personne/{self.p_ref.id}/arbre')
        self.assertEqual(res_lecteur.status_code, 200)
        html_lecteur = res_lecteur.get_data(as_text=True)

        self.assertIn('"action": "voir_fiche"', html_lecteur)
        self.assertIn(f'/personne/{self.p_ref.id}', html_lecteur)
        self.assertNotIn('"action": "modifier"', html_lecteur)
        self.assertNotIn('"action": "ajouter_parent"', html_lecteur)
        self.assertNotIn('"action": "ajouter_conjoint"', html_lecteur)
        self.assertNotIn('"action": "ajouter_enfant"', html_lecteur)
        self.assertNotIn('"action": "ajouter_photo"', html_lecteur)
        self.assertNotIn(f'/personne/{self.p_ref.id}/modifier', html_lecteur)

        # Vérification également sur l'endpoint AJAX /api/arbre/data pour le lecteur
        res_api_lecteur = c_lecteur.get(f'/api/arbre/data?id={self.p_ref.id}')
        self.assertEqual(res_api_lecteur.status_code, 200)
        api_data_lecteur = res_api_lecteur.get_json()
        actions_lecteur = api_data_lecteur['tree_persons'][0]['actions']
        self.assertEqual(len(actions_lecteur), 1)
        self.assertEqual(actions_lecteur[0]['action'], 'voir_fiche')

