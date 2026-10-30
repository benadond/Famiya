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

### 2. Initialiser la base de données & jeux d'essai
Pour réinitialiser complètement la base SQLite avec tous les comptes et arbres d'essai (recommandé pour tester les correspondances et fonctionnalités) :
```bash
uv run python init_db.py
```

### Comptes par défaut & Comptes de test

> **Note :** Tous ces comptes sont des comptes fictifs de développement uniquement.

| Compte | Email | Mot de passe | Rôle dans les tests | Partage correspondances |
|---|---|---|---|---|
| Admin | `admin@famiya.fr` | `password` | Administrateur global de la plateforme | — |
| Démo | `demo@famiya.fr` | `demo1234` | Arbre de référence (Famille Martin, 6 personnes, 2 unions, sources) | Activé |
| Cousin | `cousin@famiya.fr` | `cousin1234` | Correspondances **fortes** avec Démo (score Vert ≥80% / Orange haut) | Activé |
| Voisin | `voisin@famiya.fr` | `voisin1234` | Correspondances **faibles** avec Démo (variantes orthographiques, dates décalées : Orange/Rouge) | Activé |
| Privé | `prive@famiya.fr` | `prive1234` | Mêmes personnes que Démo mais `partage_correspondances=False` (vérifie l'absence de fuite/correspondance) | Désactivé |
| Étranger | `etranger@famiya.fr` | `etranger1234` | Famille totalement distincte (Lefebvre, 7 personnes) pour vérifier l'absence de faux positifs | Activé |

Pour réinitialiser ces comptes à tout moment :
```bash
uv run python init_db.py
```

### 3. Démarrer le serveur Flask
```bash
uv run python app.py
```

### 4. Consulter l'application
- Page d'accueil : [http://127.0.0.1:5000](http://127.0.0.1:5000)
- Liste des personnes : [http://127.0.0.1:5000/personnes](http://127.0.0.1:5000/personnes)
