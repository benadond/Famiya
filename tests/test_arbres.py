import unittest

import tests.db_isolee  # noqa: F401  (doit précéder l'import de app)
from app import (
    Arbre,
    ArbreMembre,
    DROITS_PAR_ROLE,
    Personne,
    Union,
    ROLES_ARBRE,
    User,
    app,
    arbre_courant,
    db,
    migrer_arbres,
    peut,
    role_dans_arbre,
)


class TestArbres(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.client = app.test_client()
        self.csrf_enabled = app.config.get('WTF_CSRF_ENABLED', True)
        app.config['WTF_CSRF_ENABLED'] = False
        self.users = []

    def tearDown(self):
        db.session.rollback()
        for user in self.users:
            if db.session.get(User, user.id):
                Personne.query.filter_by(user_id=user.id).delete()
                db.session.delete(user)
        db.session.commit()
        app.config['WTF_CSRF_ENABLED'] = self.csrf_enabled
        self.app_ctx.pop()

    def creer_user(self, suffix):
        user = User(email=f'test_arbre_{suffix}@famiya.fr', nom_affichage=f'Test {suffix}')
        user.set_password('test1234')
        db.session.add(user)
        db.session.flush()
        self.users.append(user)
        return user

    def test_migration_cree_un_arbre_et_rattache_les_donnees(self):
        user = self.creer_user('migration')
        db.session.add(Personne(user_id=user.id, nom='Martin', prenom='Jean'))
        db.session.commit()

        migrer_arbres()
        arbre = Arbre.query.filter_by(proprietaire_id=user.id).one()
        self.assertEqual(Personne.query.filter_by(user_id=user.id).one().arbre_id, arbre.id)
        self.assertEqual(role_dans_arbre(user, arbre), 'proprietaire')

        migrer_arbres()
        self.assertEqual(Arbre.query.filter_by(proprietaire_id=user.id).count(), 1)
        self.assertEqual(ArbreMembre.query.filter_by(arbre_id=arbre.id, user_id=user.id).count(), 1)

    def test_matrice_des_droits(self):
        owner = self.creer_user('owner')
        arbre = Arbre(nom='Test', proprietaire_id=owner.id)
        db.session.add(arbre)
        db.session.flush()

        actions = set().union(*DROITS_PAR_ROLE.values())
        for role in ROLES_ARBRE:
            user = owner if role == 'proprietaire' else self.creer_user(role)
            db.session.add(ArbreMembre(arbre_id=arbre.id, user_id=user.id, role=role))
            db.session.flush()
            self.assertEqual(role_dans_arbre(user, arbre), role)
            for action in actions:
                self.assertEqual(peut(user, arbre, action), action in DROITS_PAR_ROLE[role])
            self.assertFalse(peut(user, arbre, 'action_inconnue'))

    def test_arbre_courant_est_l_arbre_possede(self):
        user = self.creer_user('courant')
        db.session.commit()
        migrer_arbres()
        arbre = Arbre.query.filter_by(proprietaire_id=user.id).one()

        with app.test_request_context('/'):
            from flask_login import login_user
            login_user(user)
            self.assertEqual(arbre_courant().id, arbre.id)

    def test_creation_union_refuse_un_parent_d_un_autre_arbre(self):
        owner = self.creer_user('route_owner')
        stranger = self.creer_user('route_stranger')
        db.session.commit()
        migrer_arbres()
        owner_arbre = Arbre.query.filter_by(proprietaire_id=owner.id).one()
        stranger_arbre = Arbre.query.filter_by(proprietaire_id=stranger.id).one()
        enfant = Personne(user_id=owner.id, arbre_id=owner_arbre.id, nom='Martin', prenom='Enfant')
        parent = Personne(user_id=stranger.id, arbre_id=stranger_arbre.id, nom='Durand', prenom='Parent')
        db.session.add_all([enfant, parent])
        db.session.commit()

        with self.client.session_transaction() as session:
            session['_user_id'] = str(owner.id)
            session['_fresh'] = True
        response = self.client.post(
            f'/personne/{enfant.id}/parents',
            data={'action': 'creer_union', 'pere_id': parent.id, 'type_union': 'mariage'},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(Union.query.filter_by(arbre_id=owner_arbre.id).count(), 0)


if __name__ == '__main__':
    unittest.main()
