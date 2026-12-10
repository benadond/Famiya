# Famiya

**Application web de généalogie collaborative** : construire son arbre, le partager avec sa famille, retrouver les cousins qui cherchent les mêmes ancêtres et transcrire les actes anciens.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.1-000000?logo=flask)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.0-D71F00)
![Tests](https://img.shields.io/badge/tests-122-2ea44f)

---

## Fonctionnalités

### Arbre généalogique
- **Arbre interactif** (family-chart, D3) avec menu radial pour ajouter parents, conjoints et enfants directement depuis l'arbre.
- Fiches personnes, unions, sources et documents (actes, photos), avec lien vers l'acte en ligne.
- **Dates en texte libre** (« vers 1895 », « 15 MAR 1880 », « avant 1920 ») interprétées pour les comparaisons et la chronologie.
- **Chronologie** d'une famille et **carte** des lieux de vie (Leaflet).
- **Import / export GEDCOM 5.5.1**, compatible avec les logiciels de généalogie courants.

### Collaboration
- Plusieurs arbres par compte, et plusieurs membres par arbre.
- **Rôles** : propriétaire, validateur, contributeur, lecteur.
- **Invitations** par lien : usage unique, expiration après 7 jours, révocables. Seul le hash SHA-256 du jeton est stocké.
- Traçabilité : qui a créé et modifié chaque fiche, et quand.

### Correspondances entre arbres
- Détection des personnes communes entre arbres différents, avec un **score de 0 à 100 %** (vert, orange, rouge).
- Détection des **doublons** dans un même arbre et **fusion** de fiches, annulable pendant 30 jours.
- Les valeurs rejetées par l'utilisateur sont mémorisées pour ne pas être reproposées.

### Atelier de transcription
- Transcription paléographique d'actes anciens (latin, allemand Kurrentschrift, grec, etc.) par des modèles de vision multimodaux via API.
- Mode rapide ou approfondi, avec le contexte de l'acte (lieu, époque, langue).

### Espace public
- Recherche publique et consultation des arbres partagés.
- **Anonymisation** automatique selon les réglages du propriétaire : arbre privé, personne privée, ou masquage des personnes contemporaines.

---

## Score des correspondances

Deux fiches ne sont comparées que si leurs noms et prénoms sont déjà assez proches. Le score combine ensuite :

| Critère | Poids |
|---|---|
| Nom (similarité textuelle, sans accents ni casse) | jusqu'à 30 |
| Prénom (variantes et prénoms composés gérés) | jusqu'à 25 |
| Sexe identique | +5 |
| Date de naissance : identique / proche / différente | +15 / +10 / −15 |
| Lieu de naissance : concordant / différent | +10 / −10 |
| Date de décès : identique / proche / différente | +10 / +6 / −10 |
| Lieu de décès : concordant / différent | +5 / −5 |
| Père et mère concordants / différents | +10 / −10 chacun |

Les parents ne comptent que si l'identité propre concorde déjà, pour éviter qu'un homonyme gagne des points grâce à sa famille. Les dates floues (« vers », « avant », mois en lettres) sont normalisées avant la comparaison.

---

## Sécurité et confidentialité

- **Isolation stricte par arbre** : toute lecture ou écriture passe par l'arbre courant.
- **Contrôle des droits centralisé** (`peut(user, arbre, action)`) : 403 si le rôle est insuffisant, 404 si l'utilisateur n'est pas membre, pour ne pas révéler l'existence d'une ressource.
- **Protection CSRF** sur tous les formulaires (Flask-WTF).
- **Fichiers uploadés hors de `static/`**, servis uniquement par une route qui vérifie les droits.
- La confidentialité publique suit toujours les réglages du **propriétaire** de l'arbre, jamais ceux du visiteur.
- La base de données et les fichiers des utilisateurs ne sont jamais versionnés.

---

## Stack technique

| Couche | Outils |
|---|---|
| Back-end | Python, Flask 3, Flask-Login, Flask-WTF |
| Données | SQLite, SQLAlchemy 2, migrations de schéma légères |
| Généalogie | python-gedcom |
| Front-end | Jinja2, JavaScript, family-chart, D3, Leaflet, thème sombre |
| Tests | unittest, base temporaire isolée |
| Déploiement | Passenger (hébergement mutualisé), gestion de projet avec uv |

```text
famiya/
├── app.py              configuration Flask et enregistrement des routes
├── models.py           modèles SQLAlchemy (User, Arbre, Personne, Union, Source…)
├── forms.py            formulaires WTForms
├── migrations.py       migrations de schéma
├── routes/             auth, arbre, correspondances, partage, admin, public
├── services/           permissions, scoring, gedcom, arbre, transcription
├── templates/          gabarits Jinja2
├── static/             CSS et JavaScript
├── tests/              tests unitaires et d'intégration
└── init_db.py          création de la base et des comptes de démonstration
```

---

## Lancer le projet en local

Prérequis : Python 3.10 ou plus et [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run python init_db.py
uv run python app.py
```

Puis ouvrir http://127.0.0.1:5000.

`init_db.py` réinitialise la base et crée des comptes et des arbres fictifs pour tester les correspondances :

| Compte | E-mail | Mot de passe | Sert à tester |
|---|---|---|---|
| Admin | `admin@famiya.fr` | `password` | l'administration |
| Démo | `demo@famiya.fr` | `demo1234` | l'arbre de référence (famille Martin) |
| Cousin | `cousin@famiya.fr` | `cousin1234` | des correspondances fortes avec Démo |
| Voisin | `voisin@famiya.fr` | `voisin1234` | des correspondances faibles (orthographes et dates décalées) |
| Privé | `prive@famiya.fr` | `prive1234` | l'absence de fuite quand le partage est désactivé |
| Étranger | `etranger@famiya.fr` | `etranger1234` | l'absence de faux positifs (famille Lefebvre) |

> Ces comptes sont réservés au développement local et ne doivent jamais être créés sur un serveur en ligne.

Pour l'atelier de transcription, définir la clé d'API du fournisseur choisi dans les variables d'environnement.

## Tests

```bash
uv run python -W ignore -m unittest discover -s tests
```

122 tests couvrent notamment les droits par arbre, les invitations, l'import GEDCOM, le score des correspondances, la chronologie et la carte. Ils tournent sur une base temporaire isolée, jamais sur la base réelle.

---

## Auteur

David Benadon
