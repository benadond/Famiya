import os
from datetime import datetime
from app import app, db, User, Personne, Union, Source, creer_admin_par_defaut, creer_arbre_par_defaut, creer_demo_par_defaut


def creer_comptes_test():
    """
    Crée les comptes de test pour valider le moteur de correspondances :
    - cousin@famiya.fr   : correspondances FORTES (Vert / Orange haut) avec demo
    - voisin@famiya.fr   : correspondances FAIBLES (Orange / Rouge) avec demo
    - prive@famiya.fr    : mêmes personnes que demo, mais partage_correspondances=False (aucun résultat attendu)
    - etranger@famiya.fr : famille totalement distincte (0 correspondance, aucun faux positif)
    """

    # =========================================================================
    # 1. COUSIN (correspondances fortes avec la famille Martin)
    # =========================================================================
    if User.query.filter_by(email="cousin@famiya.fr").first() is None:
        cousin = User(
            email="cousin@famiya.fr",
            nom_affichage="Famille Martin-Cousin",
            partage_correspondances=True
        )
        cousin.set_password("cousin1234")
        db.session.add(cousin)
        db.session.flush()
        creer_arbre_par_defaut(cousin)
        db.session.commit()

        # Grands-parents
        c_p0_pere = Personne(
            user_id=cousin.id,
            nom="Martin",
            prenom="François",
            profession="Menuisier",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1852",
            lieu_naissance="Paris 4e",
            date_deces="1920",
            lieu_deces="Paris",
            notes="Grand-père de la branche cousine.",
            modifie_par_id=cousin.id,
            date_modification=datetime.utcnow()
        )
        c_p0_mere = Personne(
            user_id=cousin.id,
            nom="Martin",
            prenom="Jeanne",
            nom_jeune_fille="Leroy",
            profession="Lingère",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1855",
            lieu_naissance="Paris",
            date_deces="1925",
            lieu_deces="Paris",
            notes="Grand-mère de la branche cousine.",
            modifie_par_id=cousin.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([c_p0_pere, c_p0_mere])
        db.session.commit()

        c_u0 = Union(
            user_id=cousin.id,
            conjoint1_id=c_p0_pere.id,
            conjoint2_id=c_p0_mere.id,
            type_union="mariage",
            date_union="1878",
            lieu_union="Paris"
        )
        db.session.add(c_u0)
        db.session.commit()

        # Jean Martin (même que demo avec date écrite 15/05/1880) & Marie Louise Bernard
        c_jean = Personne(
            user_id=cousin.id,
            nom="Martin",
            prenom="Jean",
            profession="Menuisier ébéniste",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="15/05/1880",
            lieu_naissance="Paris",
            date_deces="1945",
            lieu_deces="Lyon",
            notes="Oncle Jean, artisan réputé à Paris et Lyon.",
            union_parentale_id=c_u0.id,
            modifie_par_id=cousin.id,
            date_modification=datetime.utcnow()
        )
        c_marie = Personne(
            user_id=cousin.id,
            nom="Martin",
            prenom="Marie Louise",
            nom_jeune_fille="Bernard",
            profession="Couturière",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1885",
            lieu_naissance="Bordeaux (Gironde)",
            date_deces="12/12/1960",
            lieu_deces="Paris",
            notes="Tante Marie Louise, née en Gironde.",
            modifie_par_id=cousin.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([c_jean, c_marie])
        db.session.commit()

        c_u1 = Union(
            user_id=cousin.id,
            conjoint1_id=c_jean.id,
            conjoint2_id=c_marie.id,
            type_union="mariage",
            date_union="20/10/1908",
            lieu_union="Bordeaux"
        )
        db.session.add(c_u1)
        db.session.commit()

        # Enfants connus du cousin (fratrie enrichie)
        c_emile = Personne(
            user_id=cousin.id,
            nom="Martin",
            prenom="Émile",
            profession="Cheminot",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="18 août 1912",
            lieu_naissance="Nantes",
            date_deces="1978",
            lieu_deces="Rennes",
            notes="Fils de Jean et Marie Louise, cheminot à la Compagnie des chemins de fer.",
            union_parentale_id=c_u1.id,
            modifie_par_id=cousin.id,
            date_modification=datetime.utcnow()
        )
        c_henriette = Personne(
            user_id=cousin.id,
            nom="Martin",
            prenom="Henriette",
            profession="Employée de poste",
            sexe="F",
            statut_vital="vivant",
            confidentialite="publique",
            date_naissance="1920",
            lieu_naissance="Rennes",
            notes="Fille cadette de la famille Martin.",
            union_parentale_id=c_u1.id,
            modifie_par_id=cousin.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([c_emile, c_henriette])
        db.session.commit()

        # Sources traçabilité
        s_c1 = Source(
            user_id=cousin.id,
            personne_id=c_jean.id,
            titre="Livret de famille Martin-Bernard",
            type_source="acte",
            reference="LIV-1908-BDX, délivré le 20/10/1908",
            date_consultation="10/02/2026",
            notes="Livret original conservé dans les archives familiales du cousin.",
            created_at=datetime.utcnow()
        )
        s_c2 = Source(
            user_id=cousin.id,
            personne_id=c_p0_pere.id,
            titre="Fiche matricule militaire de François Martin",
            type_source="militaire",
            reference="Archives de Paris - D4R1 215, classe 1872",
            date_consultation="12/02/2026",
            notes="Engagement et livret militaire.",
            created_at=datetime.utcnow()
        )
        s_c3 = Source(
            user_id=cousin.id,
            personne_id=c_emile.id,
            titre="Acte de naissance d'Émile Martin",
            type_source="acte",
            reference="Archives de Nantes - État civil 1912, acte n° 112",
            date_consultation="15/02/2026",
            notes="Mention marginale du mariage en 1938.",
            created_at=datetime.utcnow()
        )
        db.session.add_all([s_c1, s_c2, s_c3])
        db.session.commit()

    # =========================================================================
    # 2. VOISIN (correspondances faibles : orthographe variante, dates décalées)
    # =========================================================================
    if User.query.filter_by(email="voisin@famiya.fr").first() is None:
        voisin = User(
            email="voisin@famiya.fr",
            nom_affichage="Famille Martins",
            partage_correspondances=True
        )
        voisin.set_password("voisin1234")
        db.session.add(voisin)
        db.session.flush()
        creer_arbre_par_defaut(voisin)
        db.session.commit()

        v_pere = Personne(
            user_id=voisin.id,
            nom="Martins",
            prenom="Pierre",
            profession="Forgeron",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1850",
            lieu_naissance="Marseille",
            date_deces="1918",
            lieu_deces="Marseille",
            notes="Forgeron aux chantiers navals.",
            modifie_par_id=voisin.id,
            date_modification=datetime.utcnow()
        )
        v_mere = Personne(
            user_id=voisin.id,
            nom="Martins",
            prenom="Marguerite",
            nom_jeune_fille="Roux",
            profession="Ménagère",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1856",
            lieu_naissance="Aix-en-Provence",
            date_deces="1922",
            lieu_deces="Marseille",
            notes="Épouse de Pierre Martins.",
            modifie_par_id=voisin.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([v_pere, v_mere])
        db.session.commit()

        v_u0 = Union(
            user_id=voisin.id,
            conjoint1_id=v_pere.id,
            conjoint2_id=v_mere.id,
            type_union="mariage",
            date_union="1876",
            lieu_union="Marseille"
        )
        db.session.add(v_u0)
        db.session.commit()

        # Jehan Martins (variante prénom/nom + date 1882) -> match Orange (~60%)
        v_jehan = Personne(
            user_id=voisin.id,
            nom="Martins",
            prenom="Jehan",
            profession="Charron",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1882",
            lieu_naissance="Paris",
            date_deces="1952",
            lieu_deces="Paris",
            notes="Charron itinérant.",
            union_parentale_id=v_u0.id,
            modifie_par_id=voisin.id,
            date_modification=datetime.utcnow()
        )
        # Jeanne Martins (homonyme partiel avec divergence de dates) -> match Rouge (~45%)
        v_jeanne = Personne(
            user_id=voisin.id,
            nom="Martin",
            prenom="Jeanne",
            profession="Couturière",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1883",
            lieu_naissance="Paris",
            date_deces="1950",
            lieu_deces="Lyon",
            notes="Couturière à Paris et Lyon.",
            union_parentale_id=v_u0.id,
            modifie_par_id=voisin.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([v_jehan, v_jeanne])
        db.session.commit()

        # Union Jehan avec Marie Bernard
        v_epouse = Personne(
            user_id=voisin.id,
            nom="Martins",
            prenom="Marie",
            nom_jeune_fille="Bernard",
            profession="Blanchisseuse",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1888",
            lieu_naissance="Bordeaux",
            date_deces="1965",
            lieu_deces="Toulouse",
            notes="Originaire de Bordeaux.",
            modifie_par_id=voisin.id,
            date_modification=datetime.utcnow()
        )
        db.session.add(v_epouse)
        db.session.commit()

        v_u1 = Union(
            user_id=voisin.id,
            conjoint1_id=v_jehan.id,
            conjoint2_id=v_epouse.id,
            type_union="mariage",
            date_union="1914",
            lieu_union="Bordeaux"
        )
        db.session.add(v_u1)
        db.session.commit()

        v_enfant = Personne(
            user_id=voisin.id,
            nom="Martins",
            prenom="Jacques",
            profession="Mécanicien",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1916",
            lieu_naissance="Bordeaux",
            date_deces="1990",
            lieu_deces="Bordeaux",
            notes="Fils de Jehan et Marie.",
            union_parentale_id=v_u1.id,
            modifie_par_id=voisin.id,
            date_modification=datetime.utcnow()
        )
        db.session.add(v_enfant)
        db.session.commit()

        # Sources traçabilité
        s_v1 = Source(
            user_id=voisin.id,
            personne_id=v_jehan.id,
            titre="Recensement de la population 1906",
            type_source="recensement",
            reference="AD13 - 6M 452, Marseille quartier Saint-Barnabé",
            date_consultation="05/01/2026",
            notes="Mentionné comme apprenti charron.",
            created_at=datetime.utcnow()
        )
        s_v2 = Source(
            user_id=voisin.id,
            personne_id=v_pere.id,
            titre="Registre des ouvriers des forges",
            type_source="registre",
            reference="Archives industrielles MRS-1885",
            date_consultation="06/01/2026",
            notes="Employé aux Forges et Chantiers de la Méditerranée.",
            created_at=datetime.utcnow()
        )
        db.session.add_all([s_v1, s_v2])
        db.session.commit()

    # =========================================================================
    # 3. PRIVÉ (mêmes données que Martin MAIS partage_correspondances=False)
    # =========================================================================
    if User.query.filter_by(email="prive@famiya.fr").first() is None:
        prive = User(
            email="prive@famiya.fr",
            nom_affichage="Famille Martin (Branche privée)",
            partage_correspondances=False
        )
        prive.set_password("prive1234")
        db.session.add(prive)
        db.session.flush()
        creer_arbre_par_defaut(prive)
        db.session.commit()

        p_p0_pere = Personne(
            user_id=prive.id,
            nom="Martin",
            prenom="François",
            profession="Charpentier",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1852",
            lieu_naissance="Paris",
            date_deces="1920",
            lieu_deces="Paris",
            notes="Branche privée.",
            modifie_par_id=prive.id,
            date_modification=datetime.utcnow()
        )
        p_p0_mere = Personne(
            user_id=prive.id,
            nom="Martin",
            prenom="Jeanne",
            nom_jeune_fille="Leroy",
            profession="Lingère",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="1855",
            lieu_naissance="Paris",
            date_deces="1925",
            lieu_deces="Paris",
            notes="Branche privée.",
            modifie_par_id=prive.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([p_p0_pere, p_p0_mere])
        db.session.commit()

        p_u0 = Union(
            user_id=prive.id,
            conjoint1_id=p_p0_pere.id,
            conjoint2_id=p_p0_mere.id,
            type_union="mariage",
            date_union="1878",
            lieu_union="Paris"
        )
        db.session.add(p_u0)
        db.session.commit()

        p_jean = Personne(
            user_id=prive.id,
            nom="Martin",
            prenom="Jean",
            profession="Artisan menuisier",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="15 mai 1880",
            lieu_naissance="Paris",
            date_deces="vers 1945",
            lieu_deces="Lyon",
            notes="Identique à demo mais compte privé.",
            union_parentale_id=p_u0.id,
            modifie_par_id=prive.id,
            date_modification=datetime.utcnow()
        )
        p_marie = Personne(
            user_id=prive.id,
            nom="Martin",
            prenom="Marie Louise",
            nom_jeune_fille="Bernard",
            profession="Couturière",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="vers 1885",
            lieu_naissance="Bordeaux",
            date_deces="12 décembre 1960",
            lieu_deces="Paris",
            notes="Identique à demo mais compte privé.",
            modifie_par_id=prive.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([p_jean, p_marie])
        db.session.commit()

        p_u1 = Union(
            user_id=prive.id,
            conjoint1_id=p_jean.id,
            conjoint2_id=p_marie.id,
            type_union="mariage",
            date_union="20 octobre 1908",
            lieu_union="Bordeaux"
        )
        db.session.add(p_u1)
        db.session.commit()

        p_pierre = Personne(
            user_id=prive.id,
            nom="Martin",
            prenom="Pierre",
            profession="Cultivateur",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="10 mars 1910",
            lieu_naissance="Nantes",
            date_deces="1985",
            lieu_deces="Nantes",
            notes="Fils de Jean et Marie Louise.",
            union_parentale_id=p_u1.id,
            modifie_par_id=prive.id,
            date_modification=datetime.utcnow()
        )
        p_anne = Personne(
            user_id=prive.id,
            nom="Martin",
            prenom="Anne",
            profession="Institutrice",
            sexe="F",
            statut_vital="vivant",
            confidentialite="publique",
            date_naissance="4 juin 1915",
            lieu_naissance="Nantes",
            notes="Fille de Jean et Marie Louise.",
            union_parentale_id=p_u1.id,
            modifie_par_id=prive.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([p_pierre, p_anne])
        db.session.commit()

        s_p1 = Source(
            user_id=prive.id,
            personne_id=p_jean.id,
            titre="Arbre généalogique privé - Carnet manuscrit",
            type_source="autre",
            reference="ARCH-FAMILLE-01",
            date_consultation="01/01/2026",
            notes="Document privé conservé par la branche familiale.",
            created_at=datetime.utcnow()
        )
        db.session.add(s_p1)
        db.session.commit()

    # =========================================================================
    # 4. ÉTRANGER (famille totalement différente, aucun faux positif attendu)
    # =========================================================================
    if User.query.filter_by(email="etranger@famiya.fr").first() is None:
        etranger = User(
            email="etranger@famiya.fr",
            nom_affichage="Famille Lefebvre-Dubois",
            partage_correspondances=True
        )
        etranger.set_password("etranger1234")
        db.session.add(etranger)
        db.session.flush()
        creer_arbre_par_defaut(etranger)
        db.session.commit()

        e_p0_pere = Personne(
            user_id=etranger.id,
            nom="Lefebvre",
            prenom="Arthur",
            profession="Maître tisserand",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="12 janvier 1870",
            lieu_naissance="Lille",
            date_deces="24 mars 1935",
            lieu_deces="Roubaix",
            notes="Artisan textile dans le Nord.",
            modifie_par_id=etranger.id,
            date_modification=datetime.utcnow()
        )
        e_p0_mere = Personne(
            user_id=etranger.id,
            nom="Lefebvre",
            prenom="Hélène",
            nom_jeune_fille="Vasseur",
            profession="Filatrice",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="5 septembre 1874",
            lieu_naissance="Arras",
            date_deces="18 novembre 1940",
            lieu_deces="Lille",
            notes="Originaire du Pas-de-Calais.",
            modifie_par_id=etranger.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([e_p0_pere, e_p0_mere])
        db.session.commit()

        e_u0 = Union(
            user_id=etranger.id,
            conjoint1_id=e_p0_pere.id,
            conjoint2_id=e_p0_mere.id,
            type_union="mariage",
            date_union="14 juin 1898",
            lieu_union="Lille"
        )
        db.session.add(e_u0)
        db.session.commit()

        e_louis = Personne(
            user_id=etranger.id,
            nom="Lefebvre",
            prenom="Louis",
            profession="Docker",
            sexe="M",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="22 avril 1900",
            lieu_naissance="Lille",
            date_deces="10 juillet 1970",
            lieu_deces="Dunkerque",
            notes="Docker au port de Dunkerque.",
            union_parentale_id=e_u0.id,
            modifie_par_id=etranger.id,
            date_modification=datetime.utcnow()
        )
        e_cecile = Personne(
            user_id=etranger.id,
            nom="Lefebvre",
            prenom="Cécile",
            nom_jeune_fille="Dubois",
            profession="Commerçante",
            sexe="F",
            statut_vital="décédé",
            confidentialite="publique",
            date_naissance="3 mai 1903",
            lieu_naissance="Douai",
            date_deces="15 août 1980",
            lieu_deces="Dunkerque",
            notes="Commerçante en mercerie.",
            modifie_par_id=etranger.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([e_louis, e_cecile])
        db.session.commit()

        e_u1 = Union(
            user_id=etranger.id,
            conjoint1_id=e_louis.id,
            conjoint2_id=e_cecile.id,
            type_union="mariage",
            date_union="28 septembre 1925",
            lieu_union="Dunkerque"
        )
        db.session.add(e_u1)
        db.session.commit()

        e_marc = Personne(
            user_id=etranger.id,
            nom="Lefebvre",
            prenom="Marc",
            profession="Électricien naval",
            sexe="M",
            statut_vital="vivant",
            confidentialite="publique",
            date_naissance="11 février 1928",
            lieu_naissance="Dunkerque",
            notes="Électricien naval aux chantiers navals de France-Dunkerque.",
            union_parentale_id=e_u1.id,
            modifie_par_id=etranger.id,
            date_modification=datetime.utcnow()
        )
        e_sylvie = Personne(
            user_id=etranger.id,
            nom="Lefebvre",
            prenom="Sylvie",
            profession="Secrétaire",
            sexe="F",
            statut_vital="vivant",
            confidentialite="publique",
            date_naissance="1932",
            lieu_naissance="Dunkerque",
            notes="Fille cadette de Louis et Cécile.",
            union_parentale_id=e_u1.id,
            modifie_par_id=etranger.id,
            date_modification=datetime.utcnow()
        )
        db.session.add_all([e_marc, e_sylvie])
        db.session.commit()

        s_e1 = Source(
            user_id=etranger.id,
            personne_id=e_p0_pere.id,
            titre="Registre d'état civil de Lille - Naissances 1870",
            type_source="acte",
            reference="Archives départementales du Nord - 5Mi044R088, acte n° 145",
            date_consultation="20/02/2026",
            notes="Acte de naissance original numérisé.",
            created_at=datetime.utcnow()
        )
        s_e2 = Source(
            user_id=etranger.id,
            personne_id=e_louis.id,
            titre="Fiche matricule militaire de Louis Lefebvre",
            type_source="militaire",
            reference="AD59 - 1R 3214, bureau de Dunkerque, classe 1920",
            date_consultation="22/02/2026",
            notes="Parcours militaire et mobilisations.",
            created_at=datetime.utcnow()
        )
        db.session.add_all([s_e1, s_e2])
        db.session.commit()


if __name__ == '__main__':
    with app.app_context():
        db.drop_all()
        db.create_all()
        creer_admin_par_defaut()
        creer_demo_par_defaut()
        creer_comptes_test()
        print("[OK] Base de données réinitialisée avec succès !")
        print("  - admin@famiya.fr (Admin)")
        print("  - demo@famiya.fr (Famille Martin - Arbre de référence)")
        print("  - cousin@famiya.fr (Correspondances fortes : Vert/Orange)")
        print("  - voisin@famiya.fr (Correspondances faibles : Orange/Rouge)")
        print("  - prive@famiya.fr (Arbre identique mais partage=False : 0 correspondance)")
        print("  - etranger@famiya.fr (Famille distincte : 0 fausse correspondance)")
