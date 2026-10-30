# Famiya 🧬

Famiya est une application web de généalogie développée avec Flask et SQLite en Python.

## Structure du projet

```text
famiya/
│
├── app.py                # Fichier principal Flask, modèle SQLAlchemy et routes
├── init_db.py            # Script d'initialisation de la base SQLite avec données d'exemple
├── requirements.txt      # Dépendances Python nécessaires au projet
├── README.md             # Documentation d'installation et de démarrage
│
├── instance/             # Contient la base de données SQLite (générée au premier lancement)
│   └── famiya.db
│
├── static/               # Fichiers statiques (CSS, images)
│   └── css/
│       └── style.css     # Feuille de style du projet
│
└── templates/            # Fichiers de templates HTML (Jinja2)
    ├── index.html        # Page d'accueil
    └── personnes.html    # Affichage de la liste des personnes
```

## Lancer l'application

### 1. Installer les dépendances
```bash
pip install -r requirements.txt
```

### 2. Initialiser la base de données
(Optionnel) Cette étape n'est plus nécessaire : la base est créée au lancement. Cette commande réinitialise la base (admin + démo) et remet les tables et insérer 3 personnes d'exemple :
```bash
python init_db.py
```
*(Alternative possible via Flask CLI : `flask init-db`)*

### Comptes par défaut
Au démarrage de `app.py`, la base est créée automatiquement si elle est absente ou vide, avec ces deux comptes (le compte démo contient un petit arbre d'exemple) :

| Compte | Email | Mot de passe | Rôle |
|---|---|---|---|
| Admin | `admin@famiya.fr` | `password` | Administrateur |
| Démo | `demo@famiya.fr` | `demo1234` | Utilisateur standard |

Pensez à changer le mot de passe admin en production.

### 3. Démarrer le serveur Flask
```bash
python app.py
```

### 4. Consulter l'application
- Page d'accueil : [http://127.0.0.1:5000](http://127.0.0.1:5000)
- Liste des personnes : [http://127.0.0.1:5000/personnes](http://127.0.0.1:5000/personnes)
