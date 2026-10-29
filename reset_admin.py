from app import app, db, User

# Mets ici le nouveau mot de passe que tu veux
NOUVEAU_MDP = "MonNouveauMotDePasse"

with app.app_context():
    user = User.query.filter_by(email="admin@famiya.fr").first()
    if user is None:
        print("Compte admin introuvable.")
    else:
        user.set_password(NOUVEAU_MDP)
        db.session.commit()
        print(f"Mot de passe de {user.email} reinitialise avec succes.")