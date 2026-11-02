from urllib.parse import urlparse

from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileRequired, FileAllowed
from wtforms import StringField, SelectField, TextAreaField, SubmitField, PasswordField, BooleanField
from wtforms.validators import DataRequired, Optional, Email, Length, EqualTo, ValidationError


def valider_url_acte(url):
    """Valide une URL d'acte en ligne : commence par http:// ou https://, longueur <= 500, hôte non vide."""
    if not url:
        return True, ""
    u = str(url).strip()
    if not u:
        return True, ""
    if len(u) > 500:
        return False, "L'URL ne doit pas dépasser 500 caractères."
    if any(c in u for c in ['\r', '\n', '\t', ' ']):
        return False, "L'URL ne doit pas contenir d'espaces ou de sauts de ligne."
    u_lower = u.lower()
    if not (u_lower.startswith('http://') or u_lower.startswith('https://')):
        return False, "L'URL doit commencer par http:// ou https://"
    try:
        parsed = urlparse(u)
        if not parsed.netloc or not parsed.netloc.strip():
            return False, "L'URL doit comporter un nom d'hôte valide."
    except Exception:
        return False, "L'URL est invalide."
    return True, ""

class InscriptionForm(FlaskForm):
    nom_affichage = StringField("Nom d'affichage", validators=[DataRequired(message="Le nom d'affichage est obligatoire."), Length(min=2, max=100)])
    email = StringField("Adresse e-mail", validators=[DataRequired(message="L'adresse e-mail est obligatoire."), Email(message="Adresse e-mail invalide.")])
    mot_de_passe = PasswordField("Mot de passe", validators=[DataRequired(message="Le mot de passe est obligatoire."), Length(min=6, message="Le mot de passe doit contenir au moins 6 caractères.")])
    confirmer_mot_de_passe = PasswordField("Confirmer le mot de passe", validators=[DataRequired(message="Veuillez confirmer le mot de passe."), EqualTo('mot_de_passe', message="Les deux mots de passe ne correspondent pas.")])
    submit = SubmitField("S'inscrire")


class ConnexionForm(FlaskForm):
    email = StringField("Adresse e-mail", validators=[DataRequired(message="L'adresse e-mail est obligatoire."), Email(message="Adresse e-mail invalide.")])
    mot_de_passe = PasswordField("Mot de passe", validators=[DataRequired(message="Le mot de passe est obligatoire.")])
    se_souvenir = BooleanField("Se souvenir de moi")
    submit = SubmitField("Se connecter")

class ProfilForm(FlaskForm):
    nom_affichage = StringField("Nom d'affichage", validators=[DataRequired(message="Le nom d'affichage est obligatoire."), Length(min=2, max=100)])
    partage_correspondances = BooleanField("Participer aux correspondances entre arbres")
    confidentialite_arbre = SelectField(
        "Confidentialité de mon arbre",
        choices=[
            ('public', 'Public — mes fiches publiques sont consultables'),
            ('contemporains_masques', 'Masquer les personnes contemporaines — les personnes potentiellement vivantes sont masquées/anonymisées'),
            ('prive', 'Tout mon arbre privé — rien n\'apparaît dans le public')
        ],
        default='prive'
    )
    submit = SubmitField("Enregistrer les modifications")

class PersonneForm(FlaskForm):
    nom = StringField('Nom de famille', validators=[DataRequired(message="Le nom est obligatoire.")])
    prenom = StringField('Prénom(s)', validators=[DataRequired(message="Le prénom est obligatoire.")])
    nom_jeune_fille = StringField('Nom de jeune fille / naissance', validators=[Optional()])
    surnom = StringField('Surnom / Sobriquet', validators=[Optional()])
    profession = StringField('Profession', validators=[Optional()])
    
    sexe = SelectField('Sexe', choices=[
        ('', 'Non renseigné'),
        ('M', 'Masculin'),
        ('F', 'Féminin'),
        ('Autre', 'Autre')
    ], validators=[Optional()])
    
    statut_vital = SelectField('Statut vital', choices=[
        ('décédé', 'Décédé'),
        ('vivant', 'Vivant'),
        ('inconnu', 'Inconnu')
    ], default='inconnu')
    
    confidentialite = SelectField('Confidentialité', choices=[
        ('publique', 'Publique'),
        ('privee', 'Privée')
    ], default='publique')
    
    date_naissance = StringField('Date de naissance (ex: 15 mai 1880, vers 1895)', validators=[Optional()])
    lieu_naissance = StringField('Lieu de naissance', validators=[Optional()])
    
    date_deces = StringField('Date de décès (ex: 1945, avant 1920)', validators=[Optional()])
    lieu_deces = StringField('Lieu de décès', validators=[Optional()])
    
    photo = FileField('Photo de profil (JPG, PNG, WEBP)', validators=[
        Optional(),
        FileAllowed(['jpg', 'jpeg', 'png', 'webp'], 'Seules les images JPG, PNG et WEBP sont autorisées !')
    ])
    
    notes = TextAreaField('Notes libres', validators=[Optional()])
    
    submit = SubmitField('Enregistrer')


class UnionForm(FlaskForm):
    conjoint_id = SelectField('Conjoint(e)', coerce=int, validators=[Optional()])
    type_union = SelectField('Type d\'union', choices=[
        ('mariage', 'Mariage'),
        ('union_libre', 'Union libre'),
        ('pacte', 'PACS / Pacte'),
        ('autre', 'Autre')
    ], default='mariage')
    date_union = StringField('Date de l\'union (ex: 20 octobre 1908, vers 1900)', validators=[Optional()])
    lieu_union = StringField('Lieu de l\'union', validators=[Optional()])
    notes = TextAreaField('Notes libres sur l\'union', validators=[Optional()])
    
    submit = SubmitField('Enregistrer l\'union')


class SourceForm(FlaskForm):
    titre = StringField('Titre de la source', validators=[DataRequired(message="Le titre est obligatoire.")])
    type_source = SelectField('Type de source', choices=[
        ('acte', 'Acte d\'état civil'),
        ('recensement', 'Recensement'),
        ('photo', 'Photo / Document visuel'),
        ('temoignage', 'Témoignage oral'),
        ('site_web', 'Site web / Lien'),
        ('autre', 'Autre')
    ], default='acte')
    reference = StringField('Référence / Cote / URL', validators=[Optional()])
    date_consultation = StringField('Date de consultation (ex: 12/04/2026)', validators=[Optional()])
    notes = TextAreaField('Notes & Extrait de la source', validators=[Optional()])
    url_acte = StringField('Lien vers l\'acte en ligne (optionnel)', validators=[Optional(), Length(max=500, message="L'URL ne doit pas dépasser 500 caractères.")])

    submit = SubmitField('Enregistrer la source')

    def validate_url_acte(self, field):
        valide, message = valider_url_acte(field.data)
        if not valide:
            raise ValidationError(message)


class DocumentForm(FlaskForm):
    fichier = FileField('Fichier (JPG, PNG ou PDF)', validators=[
        FileRequired(message="Veuillez choisir un fichier à joindre."),
        FileAllowed(['jpg', 'jpeg', 'png', 'pdf'], 'Seules les images JPG, PNG et les fichiers PDF sont autorisés !')
    ])
    submit = SubmitField('Joindre le fichier')


class GedcomImportForm(FlaskForm):
    fichier = FileField('Fichier GEDCOM (.ged)', validators=[
        FileRequired(message="Veuillez choisir un fichier GEDCOM."),
        FileAllowed(['ged', 'gedcom'], 'Seuls les fichiers .ged sont autorisés !')
    ])
    submit = SubmitField('Importer le fichier GEDCOM')
