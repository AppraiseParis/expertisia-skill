"""Envoi d'un rapport par e-mail (SMTP), pièce jointe comprise.

Dans Claude, préférez le connecteur de messagerie s'il est branché (brouillon à relire,
puis envoi). Ce script sert en ligne de commande. Il lit sa configuration dans
l'environnement et n'envoie RIEN sans --confirmer : par défaut il montre le message.

  IMMO_SMTP_HOTE, IMMO_SMTP_PORT (587), IMMO_SMTP_UTILISATEUR, IMMO_SMTP_MOT_DE_PASSE,
  IMMO_SMTP_EXPEDITEUR (sinon l'utilisateur)

  python -m immo_commun.envoi --a client@exemple.fr --objet "Avis de valeur" \
      --corps corps.txt --piece avis.pdf [--cc agence@exemple.fr] --confirmer
"""
import argparse
import mimetypes
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage


def construire(a, objet, corps, pieces, cc=None, expediteur=None):
    m = EmailMessage()
    m["From"] = expediteur
    m["To"] = ", ".join(a)
    if cc:
        m["Cc"] = ", ".join(cc)
    m["Subject"] = objet
    m.set_content(corps)
    for p in pieces:
        ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
        maj, sous = ctype.split("/", 1)
        with open(p, "rb") as f:
            m.add_attachment(f.read(), maintype=maj, subtype=sous, filename=os.path.basename(p))
    return m


def envoyer(m):
    hote = os.environ.get("IMMO_SMTP_HOTE")
    if not hote:
        raise RuntimeError("IMMO_SMTP_HOTE non défini")
    port = int(os.environ.get("IMMO_SMTP_PORT", "587"))
    u, mdp = os.environ.get("IMMO_SMTP_UTILISATEUR"), os.environ.get("IMMO_SMTP_MOT_DE_PASSE")
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(hote, port, context=ctx) as s:
            if u:
                s.login(u, mdp)
            s.send_message(m)
    else:
        with smtplib.SMTP(hote, port) as s:
            s.starttls(context=ctx)
            if u:
                s.login(u, mdp)
            s.send_message(m)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Envoyer un rapport par e-mail")
    ap.add_argument("--a", nargs="+", required=True)
    ap.add_argument("--cc", nargs="*")
    ap.add_argument("--objet", required=True)
    ap.add_argument("--corps", required=True, help="fichier texte du message")
    ap.add_argument("--piece", nargs="*", default=[])
    ap.add_argument("--confirmer", action="store_true", help="envoie réellement (sinon aperçu)")
    a = ap.parse_args(argv)
    with open(a.corps, encoding="utf-8") as f:
        corps = f.read()
    exp = os.environ.get("IMMO_SMTP_EXPEDITEUR") or os.environ.get("IMMO_SMTP_UTILISATEUR") or "(expéditeur)"
    m = construire(a.a, a.objet, corps, a.piece, a.cc, exp)
    if not a.confirmer:
        print(f"APERÇU — rien n'est envoyé.\nDe : {exp}\nÀ : {m['To']}\nObjet : {a.objet}\n"
              f"Pièces : {', '.join(a.piece) or 'aucune'}\n\n{corps}\n\nRelancez avec --confirmer pour envoyer.")
        return
    envoyer(m)
    print(f"Envoyé à {m['To']}.")


if __name__ == "__main__":
    main()
