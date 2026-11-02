from sqlalchemy import text

from extensions import db
from models import Arbre, ArbreMembre, User


def migrer_arbres():
    db.create_all()
    for table_name in ('personne', 'union', 'source', 'document', 'fusion_historique', 'correspondance_statut'):
        columns = {row[1] for row in db.session.execute(text(f'PRAGMA table_info("{table_name}")'))}
        if 'arbre_id' not in columns:
            db.session.execute(text(f'ALTER TABLE "{table_name}" ADD COLUMN arbre_id INTEGER REFERENCES arbre(id)'))
    db.session.commit()

    for user in User.query.order_by(User.id):
        arbre = Arbre.query.filter_by(proprietaire_id=user.id).order_by(Arbre.id).first()
        if arbre is None:
            arbre = Arbre(nom=f"Arbre de {user.nom_affichage}", proprietaire_id=user.id)
            db.session.add(arbre)
            db.session.flush()
        membre = ArbreMembre.query.filter_by(arbre_id=arbre.id, user_id=user.id).first()
        if membre is None:
            db.session.add(ArbreMembre(arbre_id=arbre.id, user_id=user.id, role='proprietaire'))
        for table_name in ('personne', 'union', 'source', 'document', 'fusion_historique', 'correspondance_statut'):
            db.session.execute(
                text(f'UPDATE "{table_name}" SET arbre_id = :arbre_id WHERE user_id = :user_id AND arbre_id IS NULL'),
                {'arbre_id': arbre.id, 'user_id': user.id},
            )
    db.session.commit()


def appliquer_migrations():
    migrer_arbres()
    try:
        db.session.execute(text("ALTER TABLE personne ADD COLUMN photo VARCHAR(255)"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN arbre_tout_prive BOOLEAN DEFAULT 0"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN masquer_contemporains BOOLEAN DEFAULT 0"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN mode_confidentialite VARCHAR(30) DEFAULT 'prive'"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE user ADD COLUMN confidentialite_arbre VARCHAR(30) DEFAULT 'prive'"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE source ADD COLUMN created_at DATETIME"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE personne ADD COLUMN modifie_par_id INTEGER REFERENCES user(id)"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE personne ADD COLUMN date_modification DATETIME"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("UPDATE source SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("UPDATE personne SET modifie_par_id = user_id WHERE modifie_par_id IS NULL"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("UPDATE personne SET date_modification = CURRENT_TIMESTAMP WHERE date_modification IS NULL"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        db.session.execute(text("ALTER TABLE document ADD COLUMN transcription TEXT"))
        db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        source_columns = {row[1] for row in db.session.execute(text('PRAGMA table_info("source")'))}
        if 'url_acte' not in source_columns:
            db.session.execute(text("ALTER TABLE source ADD COLUMN url_acte VARCHAR(500)"))
            db.session.commit()
    except Exception:
        db.session.rollback()
