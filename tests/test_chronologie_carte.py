import unittest
import uuid

import tests.db_isolee  # noqa: F401
from app import Arbre, ArbreMembre, Personne, Union, User, app, db
from services.arbre import get_person_timeline, get_tree_chronology, get_tree_places


class TestChronologieCarte(unittest.TestCase):
    def setUp(self):
        self.app_ctx = app.app_context()
        self.app_ctx.push()
        self.client = app.test_client()
        app.config['WTF_CSRF_ENABLED'] = False

        self.u = User(email=f"chrono_{uuid.uuid4().hex[:6]}@famiya.fr", nom_affichage="Test Chrono")
        self.u.set_password("pass1234")
        db.session.add(self.u)
        db.session.flush()

        self.arbre = Arbre(nom="Arbre Chrono", proprietaire_id=self.u.id)
        db.session.add(self.arbre)
        db.session.flush()
        db.session.add(ArbreMembre(arbre_id=self.arbre.id, user_id=self.u.id, role='proprietaire'))

        # Père
        self.pere = Personne(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            nom="Martin",
            prenom="Jean",
            sexe="M",
            date_naissance="15 mai 1880",
            lieu_naissance="Paris",
            date_deces="20 octobre 1950",
            lieu_deces="Lyon"
        )
        # Mère
        self.mere = Personne(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            nom="Dupont",
            prenom="Marie",
            sexe="F",
            date_naissance="1885",
            lieu_naissance="Bordeaux",
            date_deces="1960",
            lieu_deces="Paris"
        )
        db.session.add_all([self.pere, self.mere])
        db.session.flush()

        # Mariage
        self.union = Union(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            conjoint1_id=self.pere.id,
            conjoint2_id=self.mere.id,
            type_union="mariage",
            date_union="12 juin 1905",
            lieu_union="Bordeaux"
        )
        db.session.add(self.union)
        db.session.flush()

        # Enfant
        self.enfant = Personne(
            user_id=self.u.id,
            arbre_id=self.arbre.id,
            nom="Martin",
            prenom="Paul",
            sexe="M",
            union_parentale_id=self.union.id,
            date_naissance="10 mars 1910",
            lieu_naissance="Paris",
            date_deces="1990",
            lieu_deces="Marseille"
        )
        db.session.add(self.enfant)
        db.session.commit()

    def tearDown(self):
        self.app_ctx.pop()

    def client_connecte(self):
        with self.client.session_transaction() as sess:
            sess['_user_id'] = str(self.u.id)
            sess['arbre_id'] = self.arbre.id
        return self.client

    def test_timeline_personne(self):
        tl = get_person_timeline(self.pere)
        types = [e['type'] for e in tl]
        self.assertIn('naissance', types)
        self.assertIn('union', types)
        self.assertIn('enfant', types)
        self.assertIn('deces', types)

        ev_naissance = next(e for e in tl if e['type'] == 'naissance')
        self.assertEqual(ev_naissance['annee'], 1880)
        self.assertEqual(ev_naissance['lieu'], 'Paris')

        ev_union = next(e for e in tl if e['type'] == 'union')
        self.assertEqual(ev_union['annee'], 1905)
        self.assertEqual(ev_union['age'], 25)

        ev_enfant = next(e for e in tl if e['type'] == 'enfant')
        self.assertEqual(ev_enfant['annee'], 1910)
        self.assertEqual(ev_enfant['age'], 30)

        ev_deces = next(e for e in tl if e['type'] == 'deces')
        self.assertEqual(ev_deces['annee'], 1950)
        self.assertEqual(ev_deces['age'], 70)

    def test_chronologie_arbre(self):
        chrono = get_tree_chronology(self.arbre)
        self.assertGreaterEqual(chrono['total_events'], 4)
        self.assertEqual(chrono['annees_min'], 1880)
        self.assertEqual(chrono['annees_max'], 1990)

        decennies = [g['decennie'] for g in chrono['groupes']]
        self.assertIn(1880, decennies)
        self.assertIn(1900, decennies)
        self.assertIn(1910, decennies)
        self.assertIn(1950, decennies)

    def test_places_arbre(self):
        places = get_tree_places(self.arbre)
        noms = [p['nom'] for p in places]
        self.assertIn('Paris', noms)
        self.assertIn('Bordeaux', noms)
        self.assertIn('Lyon', noms)
        self.assertIn('Marseille', noms)

        paris = next(p for p in places if p['nom'] == 'Paris')
        # Paris : naissance père, décès mère, naissance enfant -> 3
        self.assertEqual(paris['total'], 3)
        self.assertEqual(paris['naissances'], 2)
        self.assertEqual(paris['deces'], 1)

        bordeaux = next(p for p in places if p['nom'] == 'Bordeaux')
        # Bordeaux : naissance mère, mariage -> 2
        self.assertEqual(bordeaux['total'], 2)
        self.assertEqual(bordeaux['naissances'], 1)
        self.assertEqual(bordeaux['unions'], 1)

    def test_routes_chronologie_et_carte_ok(self):
        c = self.client_connecte()
        res_chrono = c.get('/chronologie')
        self.assertEqual(res_chrono.status_code, 200)
        self.assertIn(b"Chronologie de l'arbre", res_chrono.data)
        self.assertIn(b"Ann\xc3\xa9es 1880", res_chrono.data)

        res_carte = c.get('/carte')
        self.assertEqual(res_carte.status_code, 200)
        self.assertIn(b"Carte des lieux", res_carte.data)
        self.assertIn(b"Paris", res_carte.data)

        # Fiche personne avec chronologie intégrée
        res_pers = c.get(f'/personne/{self.pere.id}')
        self.assertEqual(res_pers.status_code, 200)
        self.assertIn(b"Chronologie de vie", res_pers.data)

    def test_routes_refusees_anonyme(self):
        self.assertEqual(self.client.get('/chronologie').status_code, 302)
        self.assertEqual(self.client.get('/carte').status_code, 302)
