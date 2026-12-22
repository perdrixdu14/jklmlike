"""Règles de Bomb Party, sans print ni input : le serveur pilote ces classes."""
import random
import unicodedata
from collections import Counter


def normaliser(mot):
    decompose = unicodedata.normalize("NFD", mot.strip().lower())
    sans_accents = "".join(c for c in decompose if unicodedata.category(c) != "Mn")
    return sans_accents.replace("œ", "oe").replace("æ", "ae").upper()


def sequences(mot):
    return {mot[i:i + n] for n in (2, 3) for i in range(len(mot) - n + 1)}


class Dictionnaire:
    """Chargé une seule fois, partagé par tous les salons."""

    def __init__(self, mots):
        self.mots = frozenset(m for m in (normaliser(x) for x in mots) if m)
        self.comptes = Counter()
        for mot in self.mots:
            self.comptes.update(sequences(mot))

    @classmethod
    def depuis_fichier(cls, chemin):
        with open(chemin, encoding="utf-8") as f:
            return cls(f)


class Partie:
    def __init__(self, dictionnaire, secondes=10, vies=3, min_mots=1, max_mots=None):
        self.dictionnaire = dictionnaire
        self.secondes = secondes  # le serveur s'en sert pour son minuteur
        self.vies_initiales = vies
        self.min_mots = max(min_mots or 1, 1)
        self.max_mots = max_mots
        self.vies = {}  # joueur -> vies, dans l'ordre d'arrivée
        self.en_cours = False
        self.joueur_actuel = None
        self.syllabe = None
        self.gagnant = None

    def ajouter_joueur(self, joueur):
        if self.en_cours or joueur in self.vies:
            return False
        self.vies[joueur] = self.vies_initiales
        return True

    def retirer_joueur(self, joueur):
        if joueur not in self.vies:
            return
        if self.en_cours and joueur == self.joueur_actuel:
            self.vies[joueur] = 0
            self._tour_suivant()
        del self.vies[joueur]
        if self.en_cours:
            self._verifier_fin()

    def demarrer(self):
        if self.en_cours or not self.vies:
            return False
        self.vies = dict.fromkeys(self.vies, self.vies_initiales)
        self.mots = set(self.dictionnaire.mots)
        self.comptes = self.dictionnaire.comptes.copy()
        self.solo = len(self.vies) == 1
        self.en_cours = True
        self.gagnant = None
        self.joueur_actuel = next(iter(self.vies))
        self._nouvelle_syllabe()
        return self.en_cours

    def proposer(self, joueur, saisie):
        """Renvoie 'ok' ou la raison du refus."""
        if not self.en_cours or joueur != self.joueur_actuel:
            return "pas_ton_tour"
        mot = normaliser(saisie)
        if mot not in self.mots:
            return "deja_utilise" if mot in self.dictionnaire.mots else "inconnu"
        if self.syllabe not in mot:
            return "sans_syllabe"
        self.mots.remove(mot)
        self.comptes.subtract(sequences(mot))
        self._tour_suivant()
        self._nouvelle_syllabe()
        return "ok"

    def temps_ecoule(self):
        """À appeler par le serveur quand le minuteur expire."""
        if not self.en_cours:
            return
        self.vies[self.joueur_actuel] -= 1
        self._tour_suivant()
        self._verifier_fin()
        if self.en_cours:
            self._nouvelle_syllabe()

    def etat(self):
        """Ce que le serveur envoie aux joueurs (compatible JSON)."""
        return {
            "en_cours": self.en_cours,
            "syllabe": self.syllabe,
            "joueur_actuel": self.joueur_actuel,
            "vies": dict(self.vies),
            "gagnant": self.gagnant,
            "secondes": self.secondes,
        }

    def _tour_suivant(self):
        ordre = list(self.vies)
        i = ordre.index(self.joueur_actuel)
        for joueur in ordre[i + 1:] + ordre[:i + 1]:
            if self.vies[joueur] > 0:
                self.joueur_actuel = joueur
                return

    def _nouvelle_syllabe(self):
        candidates = [
            s for s, n in self.comptes.items()
            if n >= self.min_mots and (self.max_mots is None or n <= self.max_mots)
        ]
        if candidates:
            self.syllabe = random.choice(candidates)
        else:
            self._terminer()

    def _verifier_fin(self):
        vivants = [j for j, v in self.vies.items() if v > 0]
        if len(vivants) <= (0 if self.solo else 1):
            self._terminer(vivants[0] if vivants else None)

    def _terminer(self, gagnant=None):
        self.en_cours = False
        self.gagnant = gagnant
        self.joueur_actuel = None
        self.syllabe = None
