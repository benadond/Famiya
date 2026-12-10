# Famiya

Famiya est une application web de généalogie collaborative, développée en Python avec Flask.

Elle permet de construire un arbre généalogique, de le partager avec sa famille en attribuant des rôles, de retrouver automatiquement les personnes communes avec les arbres d'autres utilisateurs et de transcrire des actes anciens à l'aide de modèles d'intelligence artificielle.

L'interface est en français, avec un thème sombre.

> **Projet en cours de développement.** Certaines fonctionnalités sont encore en construction, et le code comme l'organisation du dépôt peuvent évoluer.

## Sommaire

1. [Fonctionnalités](#fonctionnalités)
2. [Correspondances entre arbres](#correspondances-entre-arbres)
3. [Rôles et partage](#rôles-et-partage)
4. [Confidentialité](#confidentialité)
5. [Atelier de transcription](#atelier-de-transcription)
6. [Import et export GEDCOM](#import-et-export-gedcom)
7. [Architecture](#architecture)
8. [Modèle de données](#modèle-de-données)
9. [Sécurité](#sécurité)
10. [Installation](#installation)
11. [Configuration](#configuration)
12. [Tests](#tests)
13. [Déploiement](#déploiement)

## Fonctionnalités

**Arbre généalogique**
- Arbre interactif (family-chart, D3) : navigation de génération en génération, menu radial sur chaque personne pour ajouter un parent, un conjoint ou un enfant sans quitter l'arbre, formulaire de modification dans une fenêtre.
- Fiche détaillée de chaque personne : nom, prénoms, nom de jeune fille, surnom, dates et lieux de naissance et de décès, profession, photo, notes.
- Unions (mariages, couples) et filiations, avec contrôle de cohérence lors de l'ajout de proches.
- Dates en texte libre, comme on les trouve dans les actes : « vers 1895 », « 15 MAR 1880 », « avant 1920 ». Elles sont interprétées pour les comparaisons, la chronologie et l'export.

**Sources et documents**
- Chaque information peut être justifiée par une source (acte, recensement, registre…), avec un lien vers l'acte en ligne.
- Les documents (scans d'actes, photos) sont rattachés aux sources et stockés en dehors des fichiers publics.

**Visualisation**
- Chronologie d'une famille, qui replace naissances, unions et décès dans l'ordre.
- Carte des lieux de vie (Leaflet), pour voir les migrations d'une famille.
- Recherche dans son propre arbre.

**Collaboration**
- Plusieurs arbres par compte et plusieurs membres par arbre, avec un sélecteur d'arbre courant.
- Invitations par lien et gestion des membres (changement de rôle, retrait).
- Chaque modification est tracée : qui a créé la fiche, qui l'a modifiée en dernier, et quand.

**Doublons et fusions**
- Détection des doublons à l'intérieur d'un même arbre.
- Fusion guidée de deux fiches, champ par champ.
- Historique des fusions, chacune pouvant être annulée pendant 30 jours.

**Espace public**
- Page d'accueil, recherche publique et consultation des arbres partagés, dans le respect des réglages de confidentialité de chaque propriétaire.

**Administration**
- Liste des utilisateurs, consultation et export de leurs arbres, gestion des droits d'administration, suppression de comptes.

## Correspondances entre arbres

Famiya compare les personnes de votre arbre avec celles des autres utilisateurs qui ont accepté le partage, pour repérer les ancêtres communs.

Le calcul se fait en deux temps :

1. **Filtre** : deux fiches ne sont comparées que si leurs noms et prénoms sont déjà assez proches. Les noms sont comparés sans accents ni majuscules, et les prénoms composés ou leurs variantes sont gérés.
2. **Score** sur 100, à partir des critères suivants :

| Critère | Points |
|---|---|
| Similarité du nom | jusqu'à 30 |
| Similarité du prénom | jusqu'à 25 |
| Même sexe | +5 |
| Date de naissance identique, proche ou différente | +15, +10 ou −15 |
| Lieu de naissance concordant ou différent | +10 ou −10 |
| Date de décès identique, proche ou différente | +10, +6 ou −10 |
| Lieu de décès concordant ou différent | +5 ou −5 |
| Père concordant ou différent | +10 ou −10 |
| Mère concordante ou différente | +10 ou −10 |

Les parents ne comptent que si l'identité de la personne concorde déjà. Un homonyme ne peut donc pas obtenir un bon score grâce à sa seule famille.

Les dates floues sont normalisées avant la comparaison : « vers », « avant », « environ », mois écrits en toutes lettres ou abrégés.

Le résultat est affiché en vert (correspondance forte), orange ou rouge. Depuis le détail d'une correspondance, on peut :
- copier un champ ou un parent de l'autre arbre vers le sien ;
- confirmer ou écarter la correspondance ;
- rejeter une valeur précise, qui ne sera plus proposée.

## Rôles et partage

| Action | Propriétaire | Validateur | Contributeur | Lecteur |
|---|:---:|:---:|:---:|:---:|
| Consulter l'arbre | oui | oui | oui | oui |
| Ajouter et modifier des fiches | oui | oui | oui | |
| Supprimer des fiches | oui | oui | | |
| Valider les fusions | oui | oui | | |
| Gérer les membres | oui | | | |
| Supprimer l'arbre | oui | | | |

Toutes les vérifications passent par une seule fonction, `peut(user, arbre, action)`, définie dans `services/permissions.py`.

Les invitations sont envoyées sous forme de lien :
- le rôle proposé est validateur, contributeur ou lecteur, jamais propriétaire ;
- le lien ne sert qu'une fois et expire après 7 jours ;
- il peut être révoqué à tout moment ;
- seule l'empreinte SHA-256 du jeton est enregistrée en base.

## Confidentialité

Chaque propriétaire choisit ce qui est visible publiquement :

| Mode | Effet |
|---|---|
| Public | l'arbre est consultable, sauf les personnes marquées privées |
| Contemporains masqués | les personnes sans date de décès, nées il y a moins de 80 ans ou de date de naissance inconnue, sont anonymisées |
| Privé | rien n'est visible publiquement ni proposé aux correspondances |

La confidentialité appliquée est toujours celle du **propriétaire de l'arbre**, jamais celle de la personne qui consulte.

## Atelier de transcription

L'atelier aide à lire des actes anciens difficiles. On y envoie le scan d'un acte, et un modèle de vision multimodal renvoie :
- une transcription diplomatique, mot à mot, sans invention ;
- l'analyse généalogique de l'acte : personnes, dates, lieux, liens familiaux.

Le texte obtenu peut être corrigé puis enregistré sur le document de l'arbre.

Écritures et langues prises en charge : français de toutes époques, latin d'église, allemand (Kurrentschrift, Sütterlin, Fraktur, état civil d'Alsace-Moselle), italien, espagnol et catalan, flamand et néerlandais, grec (actes d'état civil en katharévousa), hébreu et yiddish.

| Mode | Usage |
|---|---|
| Rapide | lecture simple, réponse immédiate |
| Équilibré | réglage par défaut |
| Approfondi | écritures difficiles, avec un raisonnement plus long |

Le fournisseur d'API dépend des clés configurées (Google Gemini ou Anthropic). Les images sont limitées à 20 Mo.

## Import et export GEDCOM

Famiya lit et écrit le format GEDCOM 5.5.1, standard d'échange entre logiciels de généalogie (Geneanet, Heredis, Gramps…).

À l'import :
- les individus (`INDI`), familles (`FAM`) et sources (`SOUR`) sont repris ;
- les filiations et les unions sont reconstruites ;
- les dates GEDCOM sont converties en dates françaises lisibles.

À l'export :
- les dates françaises sont reconverties au format GEDCOM ;
- une option anonymise les personnes vivantes et privées avant de partager le fichier.

## Architecture

```text
famiya/
├── app.py              configuration Flask, extensions, enregistrement des routes
├── extensions.py       instances partagées (base, connexion, CSRF)
├── models.py           modèles SQLAlchemy
├── forms.py            formulaires WTForms et leurs validations
├── migrations.py       migrations de schéma légères
├── init_db.py          création de la base et des comptes de démonstration
├── passenger_wsgi.py   point d'entrée pour le serveur de production
├── routes/
│   ├── auth.py             inscription, connexion, profil
│   ├── arbre.py            personnes, unions, sources, documents, arbre, GEDCOM, chronologie, carte, transcription
│   ├── correspondances.py  correspondances, doublons, fusions
│   ├── partage.py          invitations, membres, arbres partagés
│   ├── public.py           accueil, recherche et consultation publiques
│   └── admin.py            administration
├── services/
│   ├── permissions.py      rôles, droits, arbre courant, anonymisation
│   ├── scoring.py          score des correspondances, dates floues, similarités
│   ├── gedcom.py           import et export GEDCOM
│   ├── arbre.py            filiations, chronologie, carte
│   └── transcription.py    appel aux modèles de vision
├── templates/          pages Jinja2
├── static/             CSS et JavaScript
└── tests/              tests automatisés
```

Choix d'organisation :
- **Routes séparées de la logique métier.** Les routes reçoivent la requête, vérifient les droits et affichent la page. Les calculs (score, droits, GEDCOM) sont dans `services/`, ce qui permet de les tester seuls.
- **Routes enregistrées par module**, avec une fonction `register_routes(app)` par fichier plutôt que des Blueprints, pour garder des noms d'URL courts et stables dans les templates.
- **JavaScript dans des fichiers statiques dédiés**, séparé des templates.

## Modèle de données

| Modèle | Rôle |
|---|---|
| `User` | compte, réglages de confidentialité et de partage |
| `Arbre` | arbre généalogique, avec son propriétaire |
| `ArbreMembre` | lien entre un utilisateur et un arbre, avec son rôle |
| `Invitation` | lien d'invitation (empreinte du jeton, rôle, expiration) |
| `Personne` | individu d'un arbre, avec traçabilité des modifications |
| `Union` | couple ou mariage, parent des enfants communs |
| `Source` | justificatif rattaché à une personne |
| `Document` | fichier rattaché à une source, avec sa transcription |
| `FusionHistorique` | fusion de deux fiches, annulable 30 jours |
| `CorrespondanceStatut` | décision prise sur une correspondance |
| `ValeurRejetee` | valeur écartée, qui ne sera plus proposée |

Toutes les données généalogiques portent un `arbre_id`. Chaque requête est limitée à l'arbre courant de l'utilisateur.

## Sécurité

- Isolation stricte par arbre : une personne, une source ou un document d'un autre arbre est introuvable (erreur 404), pour ne pas révéler son existence.
- Rôle insuffisant : erreur 403.
- Toutes les pages privées exigent une connexion, et les pages d'administration un compte administrateur.
- Protection CSRF sur tous les formulaires.
- Mots de passe hachés, jamais stockés en clair.
- Les fichiers envoyés sont rangés hors du dossier public et servis par une route qui vérifie les droits.
- La base de données, les fichiers envoyés et les clés d'API ne sont jamais versionnés.

## Installation

Prérequis : Python 3.10 ou plus et [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/benadond/Famiya.git
cd Famiya
uv sync
uv run python init_db.py
uv run python app.py
```

L'application est ensuite disponible sur http://127.0.0.1:5000.

`init_db.py` crée une base de test avec des comptes et des arbres fictifs, pensés pour vérifier les correspondances :

| Compte | E-mail | Mot de passe | Sert à tester |
|---|---|---|---|
| Admin | `admin@famiya.fr` | `password` | l'administration |
| Démo | `demo@famiya.fr` | `demo1234` | l'arbre de référence (famille Martin, 6 personnes) |
| Cousin | `cousin@famiya.fr` | `cousin1234` | des correspondances fortes avec Démo |
| Voisin | `voisin@famiya.fr` | `voisin1234` | des correspondances faibles (orthographes et dates décalées) |
| Privé | `prive@famiya.fr` | `prive1234` | l'absence de fuite quand le partage est désactivé |
| Étranger | `etranger@famiya.fr` | `etranger1234` | l'absence de faux positifs (famille Lefebvre, 7 personnes) |

Ces comptes sont réservés au développement local.

## Configuration

Variables d'environnement :

| Variable | Rôle |
|---|---|
| `FAMIYA_SECRET_KEY` | clé secrète Flask (obligatoire en production) |
| `FAMIYA_DATABASE_PATH` ou `FAMIYA_DATABASE_URL` | emplacement de la base de données |
| `FAMIYA_UPLOAD_FOLDER` | dossier des fichiers envoyés |
| `FLASK_DEBUG` | mode débogage en développement |
| `AI_PROVIDER` | mettre `gemini` pour forcer Gemini quand les deux clés sont définies |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | clé et modèle Google Gemini |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | clé et modèle Anthropic |

## Tests

```bash
uv run python -W ignore -m unittest discover -s tests
```

Les 122 tests tournent sur une base temporaire isolée, jamais sur la base réelle. Ils couvrent :

| Fichier | Ce qui est vérifié |
|---|---|
| `test_droits_arbre.py` | droits de chaque rôle, isolation entre arbres |
| `test_invitations.py` | création, expiration, usage unique et révocation des invitations |
| `test_selecteur_arbre.py` | changement d'arbre courant |
| `test_arbres.py` | création et gestion des arbres |
| `test_ajout_proches.py` | ajout de parents, conjoints et enfants, validation des filiations |
| `test_arbre_modal_form.py`, `test_arbre_radial_menu.py` | édition depuis l'arbre interactif |
| `test_scoring.py` | score des correspondances et dates floues |
| `test_gedcom.py` | import et export GEDCOM |
| `test_chronologie_carte.py` | chronologie et carte |
| `test_source_url_acte.py` | liens vers les actes en ligne |
| `test_transcription.py` | atelier de transcription (appels d'API simulés) |

## Déploiement

L'application tourne en production sur un hébergement mutualisé avec Passenger (`passenger_wsgi.py`). Les dépendances figées pour la production sont dans `requirements.txt`.

## Auteur

David Benadon
