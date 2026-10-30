import os
from app import app, db, creer_admin_par_defaut, creer_demo_par_defaut

# Chemin vers la base SQLite dans le dossier instance
db_path = os.path.join(app.instance_path, 'famiya.db')

with app.app_context():
    db.drop_all()
    db.create_all()
    creer_admin_par_defaut()
    creer_demo_par_defaut()
    print("[OK] Base de donnees reinitialisee (admin@famiya.fr / demo@famiya.fr) !")
