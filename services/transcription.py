"""Service de transcription paléographique d'actes anciens avec l'IA Gemini."""
import base64
import json
import mimetypes
import os
import urllib.error
import urllib.request

PALEOGRAPHIE_SYSTEM_PROMPT = """Tu es un paléographe et généalogiste expert, spécialiste reconnu des écritures manuscrites françaises du XVIIIe, XIXe et début du XXe siècle (registres paroissiaux d'Ancien Régime, état civil républicain et moderne, minutes notariales).

Ta mission est d'analyser cette image d'acte d'archive et d'en fournir une transcription rigoureuse et une extraction généalogique complète.

Présente ta réponse avec la structure Markdown suivante :

### 1. Nature & Contexte de l'acte
- **Type d'acte** : (Baptême / Naissance / Mariage / Sépulture / Décès / Contrat notarié / etc.)
- **Date** : Date exacte en calendrier grégorien (avec équivalent en calendrier républicain si entre 1792 et 1805)
- **Lieu** : Paroisse ou commune, juridiction, département

### 2. Transcription diplomatique intégrale
*(Transcription fidèle mot à mot, respectant l'ordre du texte et la graphie ancienne)*
- Développe les abréviations usuelles entre crochets droits (ex: *led[it]*, *bapt[isé]*, *mil sept cens [soixante]*).
- Indique `[illisible]` ou `[lacune]` pour les passages effacés ou déchirés.
- Conserve les signatures mentionnées au bas de l'acte.

### 3. Fiche récapitulative généalogique
- **Individu principal** : Nom, prénom(s), date et lieu de naissance / baptême, profession, domicile
- **Père** : Nom, prénom, profession, mention vivant ou décédé
- **Mère** : Nom de jeune fille, prénom, mention vivante ou décédée
- **Conjoint(e)** (le cas échéant) : Nom, prénom, profession, filiation
- **Témoins / Parrains & Marraines / Déclarants** : Noms, âges, liens de parenté ou qualités
- **Officiant** : Nom et qualité du curé, vicaire ou officier de l'état civil

### 4. Texte modernisé
*(Une version fluide en français contemporain pour faciliter la compréhension rapide par les proches)*

Règle absolue : reste scrupuleusement fidèle à ce qui est écrit, sans extrapoler ni inventer ce qui ne figure pas sur le document."""


def transcrire_acte_image(image_path, mimetype=None):
    """Transcrit une image d'archive via l'API Gemini.

    Retourne un dict {'success': True, 'transcription': str}
    ou {'success': False, 'error': str}.
    """
    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key:
        return {
            'success': False,
            'error': "Service de transcription IA non configuré (clé API manquante).",
        }

    if not os.path.isfile(image_path):
        return {
            'success': False,
            'error': f"Fichier introuvable sur le serveur : {os.path.basename(image_path)}",
        }

    if not mimetype:
        guessed_type, _ = mimetypes.guess_type(image_path)
        mimetype = guessed_type or 'image/jpeg'

    # Vérification du type MIME supporté
    if not (mimetype.startswith('image/') or mimetype == 'application/pdf'):
        return {
            'success': False,
            'error': f"Format non pris en charge ({mimetype}). Utilisez un fichier image (JPG, PNG, WebP).",
        }

    try:
        with open(image_path, 'rb') as f:
            raw_bytes = f.read()

        # Limite de sécurité (20 Mo)
        if len(raw_bytes) > 20 * 1024 * 1024:
            return {
                'success': False,
                'error': "L'image est trop volumineuse (limite max : 20 Mo). Veuillez la redimensionner.",
            }

        img_b64 = base64.b64encode(raw_bytes).decode('utf-8')

        url = 'https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent'
        payload = {
            'contents': [{
                'parts': [
                    {'text': PALEOGRAPHIE_SYSTEM_PROMPT},
                    {
                        'inline_data': {
                            'mime_type': mimetype,
                            'data': img_b64,
                        }
                    },
                ]
            }],
            'generationConfig': {
                'temperature': 0.1,  # Faible température pour favoriser l'exactitude de transcription
                'maxOutputTokens': 4096,
            },
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'x-goog-api-key': api_key,
            },
        )

        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            candidates = data.get('candidates', [])
            if not candidates:
                return {
                    'success': False,
                    'error': "Aucune réponse générée par l'IA pour cette image.",
                }

            parts = candidates[0].get('content', {}).get('parts', [])
            text_result = ''.join(p.get('text', '') for p in parts).strip()

            return {
                'success': True,
                'transcription': text_result,
            }

    except urllib.error.HTTPError as e:
        err_msg = e.read().decode('utf-8', errors='ignore')
        return {
            'success': False,
            'error': f"Erreur du service IA (HTTP {e.code}) : {err_msg[:200]}",
        }
    except urllib.error.URLError as e:
        return {
            'success': False,
            'error': f"Erreur réseau lors de l'appel à l'API : {e.reason}",
        }
    except Exception as e:
        return {
            'success': False,
            'error': f"Erreur inattendue lors de la transcription : {str(e)}",
        }
