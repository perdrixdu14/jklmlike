"""Lancer avec : uvicorn serveur:app --reload   puis ouvrir http://127.0.0.1:8000"""
import asyncio
import random
import string
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse

from partie import Dictionnaire, Partie

app = FastAPI()
dictionnaire = Dictionnaire.depuis_fichier("dictionnaire_normalise.txt")
salons = {}  # code -> Salon

# difficulté -> (min, max) de mots contenant la syllabe
DIFFICULTES = {"facile": (500, None), "normal": (50, None), "difficile": (1, 50)}


def borner(valeur, mini, maxi, defaut):
    try:
        return min(max(int(valeur), mini), maxi)
    except (TypeError, ValueError, OverflowError):
        return defaut


def regler(partie, message):
    if partie.en_cours:
        return
    partie.secondes = borner(message.get("secondes"), 3, 60, 10)
    partie.vies_initiales = borner(message.get("vies"), 1, 10, 3)
    partie.min_mots, partie.max_mots = DIFFICULTES.get(
        str(message.get("difficulte")), DIFFICULTES["normal"])


class Salon:
    def __init__(self, code):
        self.code = code
        self.partie = Partie(dictionnaire, secondes=10, vies=3, min_mots=50)
        self.connexions = {}  # pseudo -> WebSocket
        self.minuteur = None
        self.fin = 0

    async def diffuser(self, message=None):
        if message is None:
            restant = max(0, self.fin - asyncio.get_running_loop().time())
            message = {"type": "etat", "code": self.code, "restant": restant,
                       **self.partie.etat()}
        for ws in list(self.connexions.values()):
            try:
                await ws.send_json(message)
            except Exception:
                pass  # la déconnexion est traitée par sa propre boucle

    def relancer_minuteur(self):
        if self.minuteur and self.minuteur is not asyncio.current_task():
            self.minuteur.cancel()
        self.minuteur = None
        if self.partie.en_cours:
            self.fin = asyncio.get_running_loop().time() + self.partie.secondes
            self.minuteur = asyncio.create_task(self._attendre())

    async def _attendre(self):
        await asyncio.sleep(self.partie.secondes)
        self.partie.temps_ecoule()
        self.relancer_minuteur()
        await self.diffuser()


def nouveau_code():
    while True:
        code = "".join(random.choices(string.ascii_uppercase, k=4))
        if code not in salons:
            return code


@app.websocket("/ws")
async def jeu(ws: WebSocket, pseudo: str, code: str = ""):
    await ws.accept()
    pseudo, code = pseudo.strip()[:20], code.strip().upper()
    salon = salons.get(code) if code else Salon(nouveau_code())

    if salon is None or not pseudo or not salon.partie.ajouter_joueur(pseudo):
        await ws.send_json({"type": "erreur", "message":
                            "Salon introuvable, pseudo pris ou partie en cours."})
        await ws.close()
        return

    salons[salon.code] = salon
    salon.connexions[pseudo] = ws
    try:
        await salon.diffuser()
        while True:
            message = await ws.receive_json()
            if message.get("type") == "demarrer":
                regler(salon.partie, message)
                if salon.partie.demarrer():
                    salon.relancer_minuteur()
                    await salon.diffuser()
            elif message.get("type") == "saisie":
                if pseudo == salon.partie.joueur_actuel:
                    await salon.diffuser({"type": "saisie", "joueur": pseudo,
                                          "texte": str(message.get("texte", ""))[:40]})
            elif message.get("type") == "mot":
                resultat = salon.partie.proposer(pseudo, str(message.get("mot", ""))[:40])
                if resultat == "ok":
                    salon.relancer_minuteur()
                    await salon.diffuser()
                else:
                    await ws.send_json({"type": "refus", "raison": resultat})
    except WebSocketDisconnect:
        pass
    finally:
        son_tour = salon.partie.joueur_actuel == pseudo
        salon.partie.retirer_joueur(pseudo)
        del salon.connexions[pseudo]
        if son_tour or not salon.partie.en_cours:
            salon.relancer_minuteur()
        if salon.connexions:
            await salon.diffuser()
        else:
            del salons[salon.code]


PAGE = Path(__file__).with_name("page.html")


@app.get("/")
def accueil():
    return HTMLResponse(PAGE.read_text(encoding="utf-8"))
