# Envoyer le rapport par e-mail

Rien ne part sans que l'utilisateur l'ait vu et l'ait dit.

1. **Avec un connecteur de messagerie** (Gmail, Outlook) branché dans Claude : préparez un
   brouillon (destinataire tapé par l'utilisateur, objet, message court), montrez-le, et
   n'envoyez qu'après son accord. Si le connecteur ne sait pas joindre de fichier, dites-le
   et proposez le téléchargement ou l'envoi par le script ci-dessous.
2. **En ligne de commande**, par le serveur d'envoi de l'utilisateur (SMTP). Variables
   d'environnement : `IMMO_SMTP_HOTE`, `IMMO_SMTP_PORT`, `IMMO_SMTP_UTILISATEUR`,
   `IMMO_SMTP_MOT_DE_PASSE`, `IMMO_SMTP_EXPEDITEUR`. Depuis `scripts/` :

   ```bash
   python -m immo_commun.envoi --a client@exemple.fr --objet "Votre avis de valeur" \
       --corps message.txt --piece ../sortie/rapport.pdf          # aperçu, rien n'est envoyé
   python -m immo_commun.envoi … --confirmer                      # envoi réel
   ```

N'utilisez que des adresses que l'utilisateur a écrites lui-même. Le mot de passe SMTP ne
s'écrit jamais dans un fichier du dépôt.
