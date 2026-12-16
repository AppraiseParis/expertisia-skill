# Ce qui sépare encore le skill de l'application

Le skill calcule avec le moteur de l'application Expertisia 2.26.1, recopié dans `scripts/moteur_app/` : mêmes types de bien, mêmes méthodes, même pondération, mêmes curseurs, même choix des comparables, même fourchette. Sur les 100 cas de test de l'application et les 8 dossiers d'exemple, le résultat est identique à l'euro et sur l'objet complet rendu par le moteur (tests `tests/test_moteur_app.py` et `tests/test_expertisia.py`).

Il reste cinq différences. Aucune ne vient d'une formule : elles portent sur les données que le moteur reçoit.

## 1. L'emplacement chiffré

L'application interroge un service privé (équipements à pied, desserte en transports) pour pré-régler les curseurs « transport » et « commerces ». Le skill n'y a pas accès. Ces deux curseurs gardent leur valeur par défaut, sauf si le dossier les renseigne (`bien.transport`, `bien.commerces`). Si vous les connaissez, saisissez-les : le moteur les lit comme dans l'application.

## 2. Les données lues le jour du calcul

Tendance du secteur, loyers d'annonce de l'État (DHUP), zonage, risques, IRIS : l'application les lit le jour où l'adresse est saisie, le skill le jour où il calcule. Les ventes suivent la même règle. Dans Paris, l'application lit sa base DVF interne ; le skill lit les mêmes ventes publiques dans les fichiers DVF du carré de 1 km autour du bien. Ailleurs, les deux interrogent l'API DVF du Cerema avec la même cascade de rayons (1, 2 puis 5 km, puis la commune). Une base qui n'a pas été mise à jour le même jour peut rendre une vente de plus ou de moins.

Pour qu'une relance donne le même chiffre, le skill garde ce qu'il a lu dans le dossier de sortie (`dvf-application.json`, `cerema.json`) et le relit.

## 3. Les réglages du cabinet

La page Paramètres de l'application permet à un cabinet de changer la pondération des méthodes, le taux de capitalisation et la grille de vétusté par défaut. Le skill part des valeurs d'origine de l'application. Pour un dossier, l'expert peut régler la pondération (`ponderation`) ou tout champ du formulaire de l'application (`formulaire`).

## 4. Les annonces en vente

Dans l'application, la recherche d'annonces en vente est déclenchée à la main (service payant) ; une fois lancée, les annonces comptent pour 10 % de la base de prix. Le skill ne fait pas cette recherche. Il rend donc la valeur de l'application quand cette recherche n'a pas été lancée, ce qui est le cas par défaut.

## 5. La lecture des pièces

Dans l'application, les pièces (titre, diagnostics, bail) sont lues par son IA, deux fois pour les champs chiffrés. Dans le skill, c'est le modèle de la conversation qui les lit, avec la page et la citation de chaque valeur. Dans les deux cas, la valeur lue reste une saisie que l'expert valide ; elle ne change pas le calcul.
