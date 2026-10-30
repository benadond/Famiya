"""Isole la suite de tests sur une base SQLite temporaire (jamais instance/famiya.db).

À importer AVANT `app` dans chaque fichier de test : `import tests.db_isolee  # noqa: F401`.
"""
import atexit
import os
import tempfile

if not os.environ.get('FAMIYA_DATABASE_URL'):
    _dossier = tempfile.mkdtemp(prefix='famiya-tests-')
    _chemin = os.path.join(_dossier, 'test.db')
    os.environ['FAMIYA_DATABASE_URL'] = f'sqlite:///{_chemin}'

    def _nettoyer():
        for nom in os.listdir(_dossier):
            os.remove(os.path.join(_dossier, nom))
        os.rmdir(_dossier)

    atexit.register(_nettoyer)

    from app import app, db, creer_admin_par_defaut, creer_demo_par_defaut
    from init_db import creer_comptes_test

    assert app.config['SQLALCHEMY_DATABASE_URI'] == os.environ['FAMIYA_DATABASE_URL']
    with app.app_context():
        creer_admin_par_defaut()
        creer_demo_par_defaut()
        creer_comptes_test()
