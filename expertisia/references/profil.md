# Profil de l'utilisateur (marque)

Le profil porte l'identité imprimée sur chaque rapport : nom, coordonnées, numéros, assurance,
logos, couleurs, signataire. Il s'écrit **une seule fois** dans `~/.config/immo-skills/marque.yaml`
et sert ensuite aux trois skills (avm, expertisia, renta), sans le redemander.

Le petit fichier d'état `~/.config/immo-skills/etat.yaml` retient seulement si la
personnalisation a déjà été proposée (`personnalisation_proposee: true`).

Ordre de recherche du fichier : l'option `--marque`, puis la variable `IMMO_MARQUE`, puis
`~/.config/immo-skills/marque.yaml`. Sans aucun des trois, le rapport sort au thème par défaut,
sans en-tête d'identité.

## Première utilisation : proposer la personnalisation, une seule fois

Avant le premier rapport, si `~/.config/immo-skills/marque.yaml` n'existe pas, lisez
`~/.config/immo-skills/etat.yaml`. S'il contient `personnalisation_proposee: true`, la question a
déjà été posée : ne la reposez pas, produisez le rapport au thème par défaut. Sinon, demandez :

> Voulez-vous personnaliser vos rapports maintenant (votre nom, logo, coordonnées, assurance,
> couleurs, ou le style d'un de vos rapports en PDF) ?

- **Non** : produisez le rapport au thème par défaut et écrivez `personnalisation_proposee: true`
  dans `~/.config/immo-skills/etat.yaml` (créez le dossier au besoin). À la livraison du rapport,
  ajoutez une ligne : « Vous pourrez personnaliser vos rapports à tout moment en me le demandant. »
- **Oui** : posez les questions ci-dessous et enregistrez le profil. Si l'utilisateur propose un
  PDF de ses rapports pour le style, dites que la reprise automatique du style arrive bientôt ;
  relevez en attendant ses couleurs et son logo à la main.

Posez les questions en une fois, en disant que tout est facultatif sauf le nom :

1. Nom de l'agence, du cabinet ou le vôtre ; adresse ; téléphone ; e-mail ; site.
2. Numéros : SIRET ; carte professionnelle (agent, CPI) ou RSAC et qualification (expert).
3. Assurance responsabilité civile professionnelle : compagnie, numéro de police, montant de la
   garantie, logo de l'assureur s'il doit figurer.
4. Logo (fichier PNG ou JPG) ; couleurs (titres, fonds de tableau) si vous en avez.
5. Signataire : nom, titre, ville ; signature scannée (facultatif).

Écrivez le fichier sur le patron de `modeles/marque-exemple.yaml`, copiez les images à côté
(`~/.config/immo-skills/logo.png`…) et indiquez-les par leur nom de fichier : les chemins
relatifs se lisent depuis le dossier du profil. Montrez le fichier écrit à l'utilisateur.

N'inventez rien : un champ sans réponse reste absent. Ne mettez jamais ce profil dans un dépôt
ni dans un dossier partagé.

## Ensuite

Chaque rapport reprend le profil sans rien redemander. Quand l'utilisateur le demande
(« change mon adresse », « nouveau logo », « mets la garantie de l'assurance »), modifiez
seulement le champ concerné dans `~/.config/immo-skills/marque.yaml` et dites ce qui a changé.
Pour un rapport ponctuel sous une autre identité, `--marque autre-marque.yaml` prime sur le profil.

## Champs reconnus

| Champ | Effet |
|---|---|
| `nom`, `adresse`, `telephone`, `email`, `site` | page de garde |
| `siret`, `carte_professionnelle`, `numero_rsac`, `qualification` | page de garde, sous les coordonnées |
| `assurance` : `compagnie`, `numero_police`, `garantie`, `logo` | ligne « Assurance RCP » et logo de l'assureur |
| `mentions_legales` | texte libre ajouté après les autres mentions |
| `logo` | page de garde |
| `couleur_principale`, `couleur_secondaire` | remplacent les couleurs du thème |
| `police` | nom d'une police installée sur l'ordinateur, à la place de celle du thème |
| `css` | feuille de style supplémentaire, chargée après le thème |
| `signataire` : `nom`, `titre`, `lieu`, `image` | bloc de signature |
