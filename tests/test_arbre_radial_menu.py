import json
import re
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


class TestArbreRadialMenu(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.csrf_backup = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False
        self.users = []

        # Arbre partagé de test
        self.owner = self.creer_user('owner_radial')
        self.arbre = Arbre(nom="Arbre Radial Test", proprietaire_id=self.owner.id)
        db.session.add(self.arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.owner.id, role='proprietaire'))

        self.u_lecteur = self.creer_user('lecteur_radial')
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.u_lecteur.id, role='lecteur'))

        self.u_contributeur = self.creer_user('contributeur_radial')
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.u_contributeur.id, role='contributeur'))

        self.p_pere = Personne(
            user_id=self.owner.id,
            arbre_id=self.arbre.id,
            nom="Martin",
            prenom="François",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique"
        )
        self.p_mere = Personne(
            user_id=self.owner.id,
            arbre_id=self.arbre.id,
            nom="Leroy",
            prenom="Jeanne",
            sexe="F",
            statut_vital="décédé",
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
            nom="Martin",
            prenom="Jean",
            sexe="M",
            union_parentale_id=self.union_parents.id,
            statut_vital="vivant",
            confidentialite="publique"
        )
        db.session.add(self.p_enfant)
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

    def test_radial_menu_template_structures(self):
        """Vérifie la présence des classes et fonctions du menu radial Geneanet dans arbre.html."""
        c = self.client_sur_arbre(self.owner)
        res = c.get('/arbre')
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)

        # Classes de sélection et d'éléments radiaux
        self.assertIn('famiya-card-selected', html)
        self.assertIn('famiya-card-trigger-btn', html)
        self.assertIn('famiya-radial-backdrop', html)
        self.assertIn('famiya-radial-wrapper', html)
        self.assertIn('famiya-radial-center-btn', html)
        self.assertIn('famiya-radial-node', html)
        self.assertIn('famiya-radial-btn', html)
        self.assertIn('famiya-radial-label', html)
        self.assertIn('famiya-radial-mobile-card', html)

        # Référence au fichier JS dédié et fonctions JS attendues
        self.assertIn('/static/js/arbre.js', html)
        res_js = c.get('/static/js/arbre.js')
        self.assertEqual(res_js.status_code, 200)
        js = res_js.get_data(as_text=True)

        self.assertIn('selectCard', js)
        self.assertIn('openTreeRadialMenu', js)
        self.assertIn('closeTreeRadialMenu', js)
        self.assertIn('createSvgIcon', js)
        self.assertIn('updateCardTriggerButtons', js)
        self.assertIn('hasPersonEditActions', js)

    def test_permanent_trigger_button_and_touch_target(self):
        """Vérifie le style du bouton crayon sur la sélection (34px visuel, >=44px tactile, espacement 10px) et repère discret."""
        c = self.client_sur_arbre(self.owner)
        res = c.get('/arbre')
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)

        # Repère visuel discret pour la carte sélectionnée
        self.assertIn('.card.famiya-card-selected', html)
        self.assertIn('outline: none !important;', html)
        self.assertIn('rgba(56, 189, 248, 0.45)', html)

        # Bouton crayon avec espacement sous la carte sélectionnée
        self.assertIn('.famiya-card-trigger-btn', html)
        self.assertIn('top: calc(100% + 10px);', html)
        self.assertIn('width: 34px;', html)
        self.assertIn('height: 34px;', html)

        # Cible tactile mobile étendue (>= 44px via ::before avec inset: -6px soit 34+12=46px)
        self.assertIn('.famiya-card-trigger-btn::before', html)
        self.assertIn('inset: -6px;', html)

        # Navigation au clic sur carte : rechargement AJAX et ouverture fiche résumée dans arbre.js
        self.assertIn('/static/js/arbre.js', html)
        res_js = c.get('/static/js/arbre.js')
        self.assertEqual(res_js.status_code, 200)
        js = res_js.get_data(as_text=True)

        self.assertIn('f3Card.setOnCardClick', js)
        self.assertIn('loadTreeDataAjax', js)
        self.assertIn('openSideDrawer', js)
        self.assertIn('closeTreeRadialMenu()', js)

        # L'arbre public ne doit comporter aucun bouton crayon ni menu radial
        self.owner.partage_correspondances = True
        self.owner.confidentialite_arbre = 'public'
        self.owner.mode_confidentialite = 'public'
        self.owner.arbre_tout_prive = False
        db.session.commit()
        c_pub = app.test_client()
        res_pub = c_pub.get(f'/arbre/public/{self.p_pere.id}')
        self.assertEqual(res_pub.status_code, 200)
        html_pub = res_pub.get_data(as_text=True)
        self.assertNotIn('famiya-card-trigger-btn', html_pub)
        self.assertNotIn('openTreeRadialMenu', html_pub)

    def test_tree_actions_isolation_editor_vs_reader(self):
        """Vérifie que les actions exposées dans l'arbre respectent strictement les droits du rôle."""
        # 1. Propriétaire / éditeur
        c_owner = self.client_sur_arbre(self.owner)
        res_owner = c_owner.get('/arbre')
        self.assertEqual(res_owner.status_code, 200)
        html_owner = res_owner.get_data(as_text=True)

        match_owner = re.search(r'<script id="tree-actions-data" type="application/json">\s*({.*?})\s*</script>', html_owner, re.DOTALL)
        self.assertIsNotNone(match_owner, "Le script tree-actions-data doit être présent dans arbre.html")
        actions_owner = json.loads(match_owner.group(1))

        # Enfant (a déjà ses 2 parents) -> a ajouter_frere_soeur mais pas ajouter_parent
        enfant_actions = [a['action'] for a in actions_owner.get(str(self.p_enfant.id), [])]
        self.assertIn('modifier', enfant_actions)
        self.assertNotIn('ajouter_parent', enfant_actions)
        self.assertIn('ajouter_conjoint', enfant_actions)
        self.assertIn('ajouter_enfant', enfant_actions)
        self.assertIn('ajouter_frere_soeur', enfant_actions)
        self.assertIn('voir_fiche', enfant_actions)

        # Père (pas de parents) -> a ajouter_parent mais pas ajouter_frere_soeur
        pere_actions = [a['action'] for a in actions_owner.get(str(self.p_pere.id), [])]
        self.assertIn('ajouter_parent', pere_actions)
        self.assertNotIn('ajouter_frere_soeur', pere_actions)

        # 2. Lecteur (droits de lecture seule)
        c_lecteur = self.client_sur_arbre(self.u_lecteur)
        res_lecteur = c_lecteur.get('/arbre')
        self.assertEqual(res_lecteur.status_code, 200)
        html_lecteur = res_lecteur.get_data(as_text=True)

        match_lecteur = re.search(r'<script id="tree-actions-data" type="application/json">\s*({.*?})\s*</script>', html_lecteur, re.DOTALL)
        self.assertIsNotNone(match_lecteur)
        actions_lecteur = json.loads(match_lecteur.group(1))

        # Le lecteur n'a que 'voir_fiche' pour chaque personne, aucune modification possible
        for p_id in [self.p_enfant.id, self.p_pere.id, self.p_mere.id]:
            acts = actions_lecteur.get(str(p_id), [])
            action_names = [a['action'] for a in acts]
            self.assertEqual(action_names, ['voir_fiche'], f"Lecteur ne doit avoir que 'voir_fiche' sur person {p_id}")

        # Le contributeur a les droits d'ajout et de modification, mais PAS de validation de fusion
        c_contributeur = self.client_sur_arbre(self.u_contributeur)
        res_contrib = c_contributeur.get('/arbre')
        self.assertEqual(res_contrib.status_code, 200)
        html_contrib = res_contrib.get_data(as_text=True)

        match_contrib = re.search(r'<script id="tree-actions-data" type="application/json">\s*({.*?})\s*</script>', html_contrib, re.DOTALL)
        self.assertIsNotNone(match_contrib)
        actions_contrib = json.loads(match_contrib.group(1))

        acts_enfant = [a['action'] for a in actions_contrib.get(str(self.p_enfant.id), [])]
        self.assertIn('voir_fiche', acts_enfant)
        self.assertIn('modifier', acts_enfant)
        self.assertIn('ajouter_enfant', acts_enfant)
        self.assertNotIn('fusionner', acts_enfant)
