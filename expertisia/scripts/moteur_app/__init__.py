"""Port Python du moteur résidentiel de l'application Expertisia (même payload, mêmes euros).

  moteur.calculer_expertise(entree, maintenant_ms)   JS : calculerExpertise (bloc moteur)
  selection.ventes_rayon / filtrer / plafonner        JS : /api/dvf-comparables + _autoFilterDvfComps + _compsPlafonner
  decotes.appliquer_grille(entree, r, maintenant_ms)  JS : suggestDecotes + recalcDecotes + getValeurRetenueFinale
  pont.evaluer(dossier, …)                            dossier du skill → formulaire, état et ventes de l'application
  rapport                                             mise en forme du résultat pour le rapport du skill
"""
from .moteur import calculer_expertise  # noqa: F401
