import os
from app import app, db, User, Personne, Union, Source

# Chemin vers la base SQLite dans le dossier instance
db_path = os.path.join(app.instance_path, 'famiya.db')

if os.path.exists(db_path):
    try:
        os.remove(db_path)
        print(f"Ancienne base de données supprimée : {db_path}")
    except Exception as e:
        print(f"Note: Impossible de supprimer le fichier {db_path}.")

with app.app_context():
    db.create_all()

    # Création d'un utilisateur démo avec le partage d'arbre activé
    demo_user = User(
        email="demo@famiya.fr",
        nom_affichage="Famille Martin",
        partage_correspondances=True
    )
    demo_user.set_password("demo1234")
    db.session.add(demo_user)
    db.session.commit()

    # 1. Parents
    p1 = Personne(
        user_id=demo_user.id,
        nom="Martin",
        prenom="Jean",
        nom_jeune_fille=None,
        surnom="Le Grand Jean",
        profession="Artisan menuisier",
        sexe="M",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="15 mai 1880",
        lieu_naissance="Paris",
        date_deces="vers 1945",
        lieu_deces="Lyon",
        notes="Grand-père passionné par le travail du bois."
    )
    p2 = Personne(
        user_id=demo_user.id,
        nom="Martin",
        prenom="Marie Louise",
        nom_jeune_fille="Bernard",
        surnom="Louison",
        profession="Couturière",
        sexe="F",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="vers 1885",
        lieu_naissance="Bordeaux",
        date_deces="12 décembre 1960",
        lieu_deces="Paris",
        notes="A vécu à Bordeaux puis Paris."
    )
    
    db.session.add_all([p1, p2])
    db.session.commit()

    # 2. Union (Mariage) entre Jean et Marie Louise
    u1 = Union(
        user_id=demo_user.id,
        conjoint1_id=p1.id,
        conjoint2_id=p2.id,
        type_union="mariage",
        date_union="20 octobre 1908",
        lieu_union="Bordeaux",
        notes="Mariage célébré à la mairie de Bordeaux."
    )
    db.session.add(u1)
    db.session.commit()

    # 3. Enfants
    p3 = Personne(
        user_id=demo_user.id,
        nom="Martin",
        prenom="Pierre",
        nom_jeune_fille=None,
        surnom="Pierrot",
        profession="Cultivateur",
        sexe="M",
        statut_vital="décédé",
        confidentialite="publique",
        date_naissance="10 mars 1910",
        lieu_naissance="Nantes",
        date_deces="1985",
        lieu_deces="Nantes",
        notes="Fils aîné de Jean et Marie Louise.",
        union_parentale_id=u1.id
    )

    p4 = Personne(
        user_id=demo_user.id,
        nom="Dupont",
        prenom="Anne",
        nom_jeune_fille="Martin",
        surnom=None,
        profession="Institutrice",
        sexe="F",
        statut_vital="vivant",
        confidentialite="publique",
        date_naissance="4 juin 1915",
        lieu_naissance="Nantes",
        date_deces=None,
        lieu_deces=None,
        notes="Fille de Jean et Marie Louise.",
        union_parentale_id=u1.id
    )

    db.session.add_all([p3, p4])
    db.session.commit()

    # 4. Source d'exemple pour Jean Martin
    s1 = Source(
        user_id=demo_user.id,
        personne_id=p1.id,
        titre="Acte de naissance de Jean Martin",
        type_source="acte",
        reference="Archives de Paris - V4E 4512, acte n° 142",
        date_consultation="15/01/2026",
        notes="Acte original conservé aux archives départementales."
    )
    db.session.add(s1)
    db.session.commit()

    print("[OK] Base de donnees reinitialisee avec un utilisateur demo (partage public active) !")
