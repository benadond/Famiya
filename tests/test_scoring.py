import unittest
import tests.db_isolee  # noqa: F401  (doit précéder l'import de app)
from app import (
    app,
    parse_fuzzy_date,
    dates_match,
    normalize_place,
    places_match,
    normalize_prenom,
    compare_prenoms,
    compare_persons,
    Personne,
    User,
)


class TestScoringAndNormalization(unittest.TestCase):
    def test_fuzzy_date_parsing(self):
        # Année simple avec préfixe
        d1 = parse_fuzzy_date("vers 1885")
        self.assertEqual(d1["year"], 1885)
        self.assertEqual(d1["precision"], "year")

        # Date texte complète
        d2 = parse_fuzzy_date("12 décembre 1960")
        self.assertEqual(d2["year"], 1960)
        self.assertEqual(d2["month"], 12)
        self.assertEqual(d2["day"], 12)
        self.assertEqual(d2["precision"], "exact")

        # Format slash
        d3 = parse_fuzzy_date("12/12/1960")
        self.assertEqual(d3["year"], 1960)
        self.assertEqual(d3["month"], 12)
        self.assertEqual(d3["day"], 12)
        self.assertEqual(d3["precision"], "exact")

        # Format ISO
        d4 = parse_fuzzy_date("1960-12-12")
        self.assertEqual(d4["year"], 1960)
        self.assertEqual(d4["month"], 12)
        self.assertEqual(d4["day"], 12)

        # Mois et année
        d5 = parse_fuzzy_date("décembre 1960")
        self.assertEqual(d5["year"], 1960)
        self.assertEqual(d5["month"], 12)
        self.assertIsNone(d5["day"])
        self.assertEqual(d5["precision"], "month")

    def test_dates_match(self):
        # Même date sous deux formats distincts -> concorde
        match, status, precis = dates_match("12 décembre 1960", "12/12/1960")
        self.assertTrue(match)
        self.assertEqual(status, "concorde")

        # Vers 1885 vs 1885 -> concorde
        match, status, precis = dates_match("vers 1885", "1885")
        self.assertTrue(match)
        self.assertEqual(status, "concorde")

        # Même année mais précision différente -> concorde, plus_precis='other'
        match, status, precis = dates_match("1885", "15 mai 1885")
        self.assertTrue(match)
        self.assertEqual(status, "concorde")
        self.assertEqual(precis, "other")

        # 1 an d'écart -> proche
        match, status, precis = dates_match("1915", "1916")
        self.assertTrue(match)
        self.assertEqual(status, "proche")

        # Grand écart -> diffère
        match, status, precis = dates_match("1915", "1930")
        self.assertFalse(match)
        self.assertEqual(status, "diffère")

    def test_places_match(self):
        # Lieu avec complément entre parenthèses
        match, status, precis = places_match("Bordeaux", "Bordeaux (Gironde)")
        self.assertTrue(match)
        self.assertEqual(status, "concorde")
        self.assertEqual(precis, "other")

        # Lieu avec arrondissement ou précision
        match, status, precis = places_match("Paris 4e", "Paris")
        self.assertTrue(match)
        self.assertEqual(status, "concorde")
        self.assertEqual(precis, "my")

        # Lieux distincts
        match, status, precis = places_match("Nantes", "Bordeaux")
        self.assertFalse(match)
        self.assertEqual(status, "diffère")

    def test_compare_prenoms(self):
        # Prénoms composés avec tiret vs espace
        sim, match, incomp = compare_prenoms("Marie-Louise", "Marie Louise")
        self.assertTrue(match)
        self.assertFalse(incomp)
        self.assertGreaterEqual(sim, 0.9)

        # Variantes orthographiques (Jean / Jehan)
        sim, match, incomp = compare_prenoms("Jean", "Jehan")
        self.assertTrue(match)
        self.assertFalse(incomp)

        # Prénoms incompatibles (Anne / Jacques)
        sim, match, incomp = compare_prenoms("Anne", "Jacques")
        self.assertFalse(match)
        self.assertTrue(incomp)

    def test_anne_dupont_vs_jacques_martins(self):
        with app.app_context():
            u_demo = User.query.filter_by(email="demo@famiya.fr").first()
            u_voisin = User.query.filter_by(email="voisin@famiya.fr").first()

            anne = Personne.query.filter_by(user_id=u_demo.id, prenom="Anne").first()
            jacques = Personne.query.filter_by(user_id=u_voisin.id, prenom="Jacques").first()

            res = compare_persons(anne, jacques)
            self.assertIsNotNone(res)
            # Doit passer en rouge (< 55%)
            self.assertLess(res["score"], 55)
            self.assertEqual(res["confiance_code"], "rouge")
            # Doit identifier le risque de fratrie ou incompatibilité
            self.assertTrue(res["is_potential_sibling"])

    def test_marie_louise_martin_demo_vs_cousin(self):
        with app.app_context():
            u_demo = User.query.filter_by(email="demo@famiya.fr").first()
            u_cousin = User.query.filter_by(email="cousin@famiya.fr").first()

            ml_demo = Personne.query.filter_by(user_id=u_demo.id, prenom="Marie Louise").first()
            ml_cousin = Personne.query.filter_by(user_id=u_cousin.id, prenom="Marie Louise").first()

            res = compare_persons(ml_demo, ml_cousin)
            self.assertIsNotNone(res)
            # Doit être vert (>= 90%)
            self.assertGreaterEqual(res["score"], 90)
            self.assertEqual(res["confiance_code"], "vert")
            # Écritures équivalentes ne doivent pas générer de fausses divergences
            self.assertEqual(len(res["differences"]), 0)


if __name__ == "__main__":
    unittest.main()
