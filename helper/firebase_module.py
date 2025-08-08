import firebase_admin
from firebase_admin import credentials, firestore

if not firebase_admin._apps:
    cred = credentials.Certificate(
        "secret_files/pevita-firebase.json"
    )

    firebase_admin.initialize_app(cred)

    DB_FB = firestore.client()