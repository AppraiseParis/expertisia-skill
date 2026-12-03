# Ventes DVF : interroger, ne pas télécharger

Les ventes viennent du jeu « Demandes de valeurs foncières géolocalisées » (DGFiP, publié sur
data.gouv.fr), une ressource par année. Le skill ne télécharge aucun fichier : il interroge
l'API tabulaire de data.gouv.fr et ne reçoit que les lignes qui l'intéressent.

## Voie 1 : le script interroge l'API (cas normal)

Le script calcule un carré autour du bien (500 m au départ) et demande, pour chaque année,
les ventes dont les coordonnées tombent dedans. S'il trouve moins de 8 ventes comparables, il
élargit le carré par paliers jusqu'à 2 km. Les communes voisines sont prises d'office. Il n'y
a ni clé, ni compte, ni quota à gérer. Compter quelques secondes ; dans le centre de Paris, de
l'ordre de dix secondes pour quatre ans de ventes.

La liste des ressources par année est relue dans le catalogue de data.gouv.fr à chaque
usage : un nouveau millésime est pris en compte sans modifier le skill.

En ligne de commande :

```bash
python -m immo_commun.dvf --lat 48.863 --lon 2.3685 --type appartement --surface 62 --annees 2022-2025
```

## Voie 2 : le MCP public de data.gouv.fr (pas d'internet dans l'environnement d'exécution)

Si le script ne peut pas joindre data.gouv.fr (ChatGPT, poste fermé), passez par le serveur
MCP public de data.gouv.fr (`https://mcp.data.gouv.fr/mcp`), s'il est connecté.

1. `list_dataset_resources` avec le jeu `5cc1b94a634f4165e96436c1` donne l'identifiant de
   chaque année (« DVF 2025 », etc.). Ignorez le « fichier unique » et la ligne d'archive.
2. Pour chaque année utile, `query_resource_data` sur cette ressource, filtrée sur la commune :
   `filter_column` = `nom_commune`, `filter_value` = le nom tel que DVF l'écrit (« Paris 11 »,
   « Ahun »), `page_size` = 200. Si le client transforme un code INSEE en nombre, filtrez sur
   le nom plutôt que sur `code_commune`. Le MCP n'accepte qu'un filtre à la fois.
3. Enregistrez chaque réponse telle quelle dans un fichier (`dvf-2025-p1.txt`…), une page par
   fichier, et suivez les pages tant que la réponse annonce « More data available ».
4. Donnez ces fichiers au script avec `"dvf_fichiers": ["dvf-2025-p1.txt", …]` dans le JSON du
   dossier. Le script relit le format texte du MCP comme le JSON de l'API, puis applique les
   mêmes règles (recomposition des ventes, distance, prix aberrants listés à part).

Une grande commune compte des milliers de lignes par an. Limitez-vous alors aux deux ou trois
années les plus récentes, et dites à l'utilisateur sur quelle période portent les ventes.

## Voie 3 : fichier fourni par l'utilisateur

Un CSV au format geo-dvf déjà en sa possession se donne de la même façon, dans
`"dvf_fichiers"`. Le skill ne le télécharge pas lui-même.

## Ce que DVF ne couvre pas

L'Alsace-Moselle et Mayotte ne sont pas dans DVF. Le jeu paraît deux fois par an, avec
environ six mois de retard : en septembre, aucune vente de l'année en cours.
