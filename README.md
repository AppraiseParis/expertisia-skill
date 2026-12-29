<p align="center"><img src="docs/banniere.png" alt="Expertisia : pour les experts, notaires et fiscalistes" width="100%"></p>

# Expertisia

Expertisia conduit une expertise en valeur vénale, de la lecture des pièces au rapport, pour onze types de biens, selon les méthodes de la Charte de l'expertise.

> Avant usage, lisez [l'avertissement](AVERTISSEMENT.md).

## Pour qui

Les experts immobiliers, les notaires et les fiscalistes qui signent leurs rapports : succession, donation, IFI, partage, divorce, contentieux.

## Le rapport en images

Rapport du dossier d'exemple `expertisia/exemples/dossier-exemple.json`, un trois-pièces fictif à Paris 11e, avec un certificat de surface fictif. Les ventes et les données publiques sont réelles. Cliquez pour agrandir.

<table>
<tr>
<td width="33%" valign="top"><a href="docs/captures/environnement.jpg"><img src="docs/captures/environnement.jpg" alt="Plan de situation avec les ventes comparables, risques, urbanisme et bruit"></a></td>
<td width="33%" valign="top"><a href="docs/captures/ajustements.png"><img src="docs/captures/ajustements.png" alt="Tableau des ajustements : facteur, pourcentage, impact en euros, justification"></a></td>
<td width="33%" valign="top"><a href="docs/captures/extraits.png"><img src="docs/captures/extraits.png" alt="Extrait d'une pièce avec la surface surlignée"></a></td>
</tr>
<tr>
<td valign="top"><b>La situation</b> : le bien et les ventes retenues sur le Plan IGN, les risques, l'urbanisme, le bruit.</td>
<td valign="top"><b>Les ajustements</b> : chaque curseur avec son pourcentage, son effet en euros et sa justification.</td>
<td valign="top"><b>Les extraits</b> : la surface retenue, surlignée dans la pièce d'où elle vient.</td>
</tr>
</table>


## Ce que fait le skill

**Les biens.** Onze types, ceux de l'application : appartement, maison, immeuble de rapport en bloc, terrain à bâtir, murs de commerce (boutique, moyenne et grande surface, centre commercial, retail park, entrepôt, local d'activité), bureaux, murs d'hôtel, murs d'EHPAD, de clinique ou de résidence gérée, bien d'exception, bien rural, viager. Une maison sans valeur d'usage peut s'évaluer en récupération foncière (terrain nu moins démolition). Studio, duplex, triplex, loft et souplex comptent comme appartements (loft et souplex marqués atypiques), pavillon et villa comme maisons. Tout autre type est refusé, avec la liste des types calculés.

**Le calcul.** C'est le moteur de l'application Expertisia 2.28.7, recopié en Python dans `expertisia/scripts/moteur_app/`, pour tous les types. Sur les 100 cas de test de l'application et les 8 dossiers d'exemple, le résultat est identique à l'euro et sur l'objet complet rendu par le moteur. Il n'y a pas d'autre calcul dans le skill.

**Les méthodes.** Celles de la Charte de l'expertise, type par type (tableau « Biens couverts » plus bas) : comparaison directe, capitalisation du revenu, coût de remplacement (sol + construction), compte à rebours promoteur, méthode hôtelière, somme des composantes pour un bien rural, actualisation des flux (DCF) pour un bien de rapport, en recoupement ou en méthode principale. Le droit évalué peut être la pleine propriété, la nue-propriété, l'usufruit (viager ou temporaire), un droit d'usage et d'habitation, une indivision ou un bail à construction ; le barème de l'article 669 du CGI s'applique au démembrement.

**La pondération des méthodes.** Celle de l'application. Pour un appartement : libre, comparaison seule ; loué au marché, 60 % comparaison et 40 % capitalisation ; loué sous le marché (loyer sous 90 % du marché), 50/50 ; très sous le marché (sous 75 %), 40/60. Pour une maison libre, comparaison seule, le coût de remplacement servant de contrôle. Pour un bien loué, l'expert peut choisir la valeur libre moins un abattement d'occupation, ou la capitalisation au taux des ventes occupées. Il peut aussi imposer ses propres poids. Un écart de plus de 20 % entre deux méthodes est signalé au rapport.

**Les critères et les curseurs.** Pour un logement, la description du bien (étage, ascenseur, état, DPE, luminosité, bruit, vis-à-vis, vue, exposition, côté rue ou cour, standing, parties communes, qualité de la rue, hauteur sous plafond, copropriété, travaux, annexes, occupation, diagnostics) pré-remplit les curseurs de la grille de l'application : commercialité (étage, bruit, vis-à-vis, luminosité, vue, plan, standing, exposition, typologie, localisation), coûts objectivables (état du bien, état de l'immeuble, DPE, copropriété), droit et risque (occupation, risque juridique, risques techniques, liquidité). L'expert garde chaque curseur ou le règle, dans les bornes de l'application, et sa justification passe au rapport. Les facteurs corrélés ne se cumulent pas en entier ; la commercialité est bornée à −45 % et +30 %. Tout autre champ du formulaire de l'application peut être saisi tel quel.

**Le choix des comparables.** Celui de l'application : ventes à 1 km sur deux ans, surface de 55 à 145 % de celle du bien, puis les 12 plus pertinentes, le quartier IRIS avant la distance. Dans Paris, les ventes viennent des fichiers DVF publics du carré de 1 km ; ailleurs, de l'API DVF du Cerema, avec des rayons croissants (1, 2 puis 5 km, puis la commune). Pour un terrain ou une maison, les ventes de terrains à bâtir du secteur sont lues à part. L'expert décoche ou recoche une vente. Avec moins de trois ventes, le moteur passe à la médiane DVF de la commune ; sans aucune donnée de prix, le calcul s'arrête et le dit.

**Les données publiques.** Plan de situation et carte des comparables (Plan IGN), zonage du PLU (Géoportail de l'urbanisme), risques (Géorisques), taxe foncière, zone tendue, encadrement des loyers, loyer d'annonce de la commune, DPE publié à l'adresse, argiles, bruit, antennes, ventes de la commune, vacance, population et son âge (dynamique démographique), IRL. Chaque donnée porte sa source et sa date.

**La lecture des pièces.** Titre, certificat de surface, DPE, diagnostics, bail, PV d'assemblée, taxe foncière, plans, comptes d'exploitation : l'assistant relève les champs de `expertisia/references/fiche-lecture.yaml`, chacun avec sa page et sa citation. Le rapport montre en annexe la zone de la page d'où vient chaque information, surlignée. La liste des pièces à demander par type est dans `expertisia/references/pieces-par-type.yaml`.

**L'étude de marché.** Si l'assistant a une recherche web, une note sourcée sur le marché local s'ajoute au rapport. Elle n'entre pas dans le calcul.

**La note de secteur renta.immo.** Facultative : avec `"note_secteur": true` dans le dossier, la rubrique Marché local reprend les critères de secteur de la notation de renta.immo (évolution de la population, âge, chômage, logements sociaux, logements vacants), calculés sur le recensement de l'INSEE. L'expert l'affiche ou non, et peut la donner à l'étude de marché (`--note-secteur sortie/donnees_publiques.json`). Elle n'entre jamais dans la valeur.

**Le rapport.** Un PDF sur la trame du rapport d'expertise de l'application (synthèse, mission, pièces, désignation, situation, marché, méthodes, décotes, synthèse pondérée, conclusion, réserves, certification, annexes), ou au format court de l'avis de valeur, et un fichier Excel avec tous les comparables. Le référentiel se choisit : Charte de l'expertise, RICS, TEGoVA ou USPAP (définitions et mentions ; le calcul reste celui de la Charte).

**Le profil et la personnalisation.** Nom, coordonnées, numéros, assurance, logo, couleurs et signataire du cabinet, enregistrés une fois et repris à chaque rapport. Un rapport du cabinet peut servir de trame (rubriques, intitulés, réserves recopiées mot pour mot).

**L'envoi.** Par e-mail, depuis un connecteur de messagerie ou votre serveur SMTP, seulement après votre accord.

## Mode d'emploi

### 1. Installer le skill

**Comme plugin**, pour rester à jour sans réinstaller. À faire une seule fois :

- **Claude (web, bureau, Cowork)** : ouvrez [la page des plugins](https://claude.ai/customize/plugins), Add, Add marketplace, saisissez `AppraiseParis/immo-skills`, puis ajoutez expertisia. Activez « Sync automatically » si l'option vous est proposée ; sinon, « Check for updates » récupère la dernière version.
- **Claude Code** : les deux commandes ci-dessous, puis `/plugin`, onglet Marketplaces, immo-skills, et activez la mise à jour automatique (elle est coupée par défaut).

```
/plugin marketplace add AppraiseParis/immo-skills
/plugin install expertisia@immo-skills
```

**En une ligne de commande** (macOS, Linux). Si Claude Code est présent, elle installe le plugin et active sa mise à jour automatique ; sinon, elle copie le skill dans `~/.claude/skills/` :

```bash
curl -fsSL https://raw.githubusercontent.com/AppraiseParis/immo-skills/main/installer.sh | bash -s -- expertisia
```

Sans `-s -- expertisia`, la commande installe les trois skills (renta, avm, expertisia). Sous Windows, dans PowerShell :

```powershell
$env:IMMO_SKILLS="expertisia"; irm https://raw.githubusercontent.com/AppraiseParis/immo-skills/main/installer.ps1 | iex
```

Aucun compte GitHub n'est nécessaire. Un skill copié se met à jour en relançant la commande. Gardez une seule méthode par ordinateur, pour ne pas avoir le skill en double.

**Par le zip, pour ChatGPT** (ou Claude sans plugin) : le zip ne se met pas à jour seul, il faut réimporter chaque version. Téléchargez `expertisia.zip` dans la dernière [release](https://github.com/AppraiseParis/expertisia-skill/releases), ou produisez-le avec `bash outils/empaqueter.sh`, puis ajoutez-le dans Réglages, Capacités, Skills. ChatGPT lit le même format et importe le même `.zip`. ChatGPT n'a pas d'accès à internet pour les scripts : ajoutez-y le connecteur public de data.gouv.fr (`https://mcp.data.gouv.fr/mcp`) pour les ventes DVF (voir `expertisia/references/dvf.md`).

### 2. Faire une première demande

Dites la mission et joignez les pièces dont vous disposez. Par exemple :

> Expertise en valeur vénale pour une succession, date de valeur au 15 octobre 2026, d'un appartement de 62 m² au 10 rue Oberkampf à Paris 11e. Je joins le titre, le certificat Carrez et le DPE. Visite faite le 12 octobre.

### 3. Répondre aux questions

L'assistant qualifie d'abord la mission : type de bien (déduit des pièces, et qu'il vous fait confirmer), finalité, date de valeur, référentiel, visite, mandant. Il lit les pièces et vous montre ce qu'il a relevé, avec la page et la citation. Il pose ensuite en une fois les questions propres au type de bien. Pour un logement : description (luminosité, bruit, exposition, standing, état…), occupation, loyer s'il est loué, droits démembrés et âge de l'usufruitier. Pour un bien de rapport, un terrain ou un commerce : les surfaces, les loyers et les taux de vos références (valeur locative, taux de capitalisation, prix à l'hectare…). L'assistant ne propose jamais ni valeur, ni loyer, ni taux.

### 4. Lire le résultat et régler

L'assistant rend compte : valeur retenue et fourchette, méthodes et leurs poids, ventes retenues et rayon, curseurs qui pèsent le plus, indice de fiabilité, réserves. Vous pouvez régler un curseur (« le bruit à −3 %, rue passante en façade »), changer la pondération, décocher une vente ; il relance le calcul à chaque changement.

### 5. Accepter ou non la personnalisation

Au premier rapport, l'assistant vous demande si vous voulez personnaliser vos rapports. Si vous répondez oui, il vous demande le nom du cabinet, l'adresse, le téléphone, l'e-mail, le site, le SIRET, la qualification, l'assurance RCP, le logo, les couleurs et le signataire (tout est facultatif sauf le nom), et enregistre le profil dans `~/.config/immo-skills/marque.yaml`. Si vous répondez non, le rapport sort au thème par défaut et la question n'est plus reposée. Le profil sert aux trois skills.

### 6. Récupérer le PDF ou l'Excel

L'assistant produit `rapport.pdf` et, si vous le demandez, `rapport.xlsx`, et vous propose de les télécharger.

### 7. Envoyer le rapport

Demandez l'envoi. L'assistant prépare un brouillon (destinataire que vous tapez, objet, message court), vous le montre, et n'envoie qu'après votre accord. En ligne de commande, l'envoi passe par votre serveur SMTP et ne part qu'avec l'option `--confirmer`.

### 8. Modifier le profil ou le modèle

Dites ce qui change : « change mon adresse », « voici mon nouveau logo ». Seul le champ concerné est modifié. Pour reprendre la trame de votre cabinet, donnez un de vos rapports à l'assistant : il en recopie les rubriques, les intitulés et les réserves dans `~/.config/immo-skills/mon-modele-expertisia.yaml`. Il n'y a pas de barème à modifier : critères, curseurs et pondération sont ceux de l'application, et l'expert les règle dossier par dossier.

## La famille de skills

| Skill | Pour qui | Ce qu'il fait | Dépôt |
|---|---|---|---|
| Renta | particuliers investisseurs | rentabilité locative, impôt, revente, TRI | [AppraiseParis/renta-skill](https://github.com/AppraiseParis/renta-skill) |
| AVM | agents et mandataires | avis de valeur d'un appartement ou d'une maison | [AppraiseParis/avm-skill](https://github.com/AppraiseParis/avm-skill) |
| Expertisia | experts, notaires et fiscalistes | expertise en valeur vénale, onze types de biens | [AppraiseParis/expertisia-skill](https://github.com/AppraiseParis/expertisia-skill) |

Les trois s'installent d'un coup depuis [AppraiseParis/immo-skills](https://github.com/AppraiseParis/immo-skills).

## Ce que fait chaque skill

| | Renta | AVM | Expertisia |
|---|---|---|---|
| Pour qui | particuliers investisseurs | agents et mandataires | experts, notaires, fiscalistes |
| Question posée | l'investissement locatif est-il rentable ? | à quel prix mettre le bien en vente ? | quelle est la valeur vénale, défendable ? |
| Biens | appartement, maison, immeuble, commerce, bureaux | appartement, maison | onze types : logement, immeuble, terrain, commerce, bureaux, hôtel, exploitation, exception, rural, viager |
| Calcul | rentabilité, crédit, fiscalité (4 régimes), revente, TRI, notation sur 100 | moteur de l'application Expertisia, réglages par questions fermées | moteur de l'application Expertisia, curseurs réglés par l'expert |
| Méthodes de valeur | prix comparé aux ventes DVF du quartier | comparaison, capitalisation si loué | toutes celles de la Charte de l'expertise, pondérées |
| Résultat | cash-flow, rendements, DSCR, scénarios, note | valeur, fourchette ± 8 %, prix de présentation, fiabilité | valeur vénale, fourchette, décotes justifiées, réserves |
| Données publiques | taxe foncière, zone tendue, encadrement, loyers, DPE, vacance, population et dynamique démographique, logements et emploi, ventes, IRL | taxe foncière, DPE, argiles, bruit, antennes, ventes, population et dynamique démographique, logements et emploi, zone tendue, encadrement | les mêmes, plus PLU, risques, IRL |
| Âge de la population | note : malus si plus de seniors que de jeunes | ligne de contexte | ligne de contexte |
| Logements, emploi, revenus (INSEE) | note : chômage réel, malus si chômage ou vacance élevés | ligne de contexte | ligne de contexte |
| Note de secteur renta.immo | dans la note sur 100 | rubrique facultative, au choix de l'agent | rubrique facultative, au choix de l'expert |
| Lecture des pièces | annonce, dossier d'investisseur | annonce, DPE, titre, plans, notes de visite | titre, diagnostics, bail, PV d'AG, plans, comptes ; extraits surlignés en annexe |
| Rapport | PDF d'étude d'investissement + Excel | PDF d'avis de valeur + Excel | PDF de rapport d'expertise ou d'avis court + Excel |
| Envoi par e-mail | oui, après accord | oui, au vendeur, après accord | oui, après accord |

L'IA ne fixe jamais la valeur ni le loyer : elle lit les pièces et rédige, le calcul est déterministe.

## Auteur

Anthony Aouate, expert immobilier, cabinet [Appraise Paris](https://www.appraiseparis.com). Pour le joindre, passez par le formulaire de contact du site.

## En détail

Le skill tourne dans Claude, ChatGPT ou en ligne de commande. Pour un logement, le déroulé est le suivant ; les autres types de biens ont leurs propres méthodes, décrites plus bas.

L'utilisateur dépose ses pièces : titre, certificat de surface, DPE, diagnostics, bail, PV d'assemblée générale. Le skill relève ce qui y est écrit, avec la page et la citation de chaque information. Il pose ensuite les questions qui manquent et cherche les ventes comparables dans DVF (DGFiP). Le calcul est celui du moteur de l'application : la comparaison tient compte de l'étage, du DPE et de la localisation, puis une grille de curseurs, pré-remplis d'après la description du bien et réglables par l'expert, mène à la valeur retenue sans cumuler les facteurs corrélés. La capitalisation du revenu sert de contrôle pour un bien libre et compte dans la valeur pour un bien loué ; le barème de l'article 669 du CGI s'applique en cas de démembrement. Il en sort un rapport PDF ou Excel sur la trame du cabinet.

Le rapport suit la trame d'une expertise complète : synthèse, mission, pièces communiquées, désignation, situation et environnement (plan, urbanisme, risques), situation locative, marché local, méthodes, ajustements et décotes, synthèse pondérée des méthodes, appréciation, conclusion, réserves, certification. En annexe : les extraits justificatifs, la traçabilité des informations lues et les ventes de comparaison avec leur carte.

Chaque information lue dans une pièce est montrée en annexe sous forme de vignette : la zone de la page d'où elle vient, surlignée, avec le nom de la pièce et la page. Dans un PDF qui a une couche texte, la citation est retrouvée sur la page ; c'est la page retrouvée qui fait foi. Pour une photo ou un scan, le lecteur indique la zone et la vignette l'encadre.

Les cartes sont dessinées sur le Plan IGN de la Géoplateforme, l'urbanisme vient du Géoportail de l'urbanisme et les risques de Géorisques. Ces trois services publics s'interrogent sans inscription ni clé.

Le modèle de langage ne donne jamais de valeur. Les nombres sortent du moteur de l'application (`scripts/moteur_app/`), et le même dossier donne toujours la même valeur.

## Le moteur de l'application

`expertisia/scripts/moteur_app/` est le moteur de l'application Expertisia, recopié en Python : choix des ventes, ajustements, grille de décotes, pondération, et les calculs propres à chaque type de bien (`autres_biens.py`). Chaque fonction cite en commentaire la fonction JavaScript qu'elle reprend. Le pont (`pont.py`) remplit le formulaire de l'application à partir du dossier.

Les tests le vérifient (`tests/test_moteur_app.py`, `tests/test_expertisia.py`) :

- les 30 dossiers de référence de l'application, dont le témoin à 541 935 €, et ses 100 cas de test des autres types de biens : à l'euro, détails de calcul compris ;
- les 8 dossiers d'exemple (commerce, bureaux, hôtel, exploitation, immeuble, terrain, exception, rural) passés par le pont : même résultat que le moteur de l'application, sur l'objet complet ;
- le 10 rue Oberkampf tel que l'application l'a calculé, ventes figées : 595 233 € après la grille, à l'euro ;
- le choix des ventes sur les mêmes lignes DVF : les ventes gardées, leur score et les 12 retenues sont ceux de l'application.

Deux règles de l'application sont reproduites telles quelles, parce qu'elles changent la valeur :

- la recherche des ventes part du bien et élargit le cercle jusqu'à réunir 30 ventes semblables (même type, surface à ±15 %, moins de deux ans), 1 km au plus ;
- pour un bien libre, la capitalisation de contrôle prend le loyer d'annonce de la DHUP, lu pour un T1-T2 quel que soit le nombre de pièces du bien.

Ce qui sépare encore le skill de l'application (emplacement chiffré, données lues le jour du calcul, réglages du cabinet, annonces en vente, lecture des pièces) est détaillé dans [expertisia/ECARTS-APPLICATION.md](expertisia/ECARTS-APPLICATION.md).

## Ce qui est dans le dossier

| Fichier | Rôle |
|---|---|
| `SKILL.md` | le déroulé que suit l'assistant |
| `ECARTS-APPLICATION.md` | ce qui sépare encore le skill de l'application |
| `scripts/expertise.py` | le calcul et le contenu du rapport |
| `scripts/moteur_app/` | moteur de l'application Expertisia |
| `bareme/normes.yaml` | définitions, mentions de conformité et réserves selon le référentiel (Charte de l'expertise, RICS, TEGoVA, USPAP) |
| `modeles/` | trame du rapport et identité du cabinet |
| `references/` | champs à lire dans les pièces, pièces à demander par type de bien, profil, reproduction d'un modèle de rapport, envoi par e-mail, DVF sans réseau |
| `exemples/` | un dossier complet par type de bien |

## Les curseurs de décote

Pour un logement, l'étage, le DPE et la localisation corrigent la comparaison ; le reste passe par la grille de décotes de l'application. Ses curseurs sont pré-remplis d'après la description du bien (bruit, luminosité, exposition, vis-à-vis, environnement…). L'expert en règle un dans `"decotes": {"bruit": {"valeur": -0.03, "justification": "…"}}` : sa valeur remplace la suggestion, sa justification est reprise au rapport (« réglé par l'expert » s'il n'en donne pas). Les facteurs corrélés ne se cumulent pas : le plus sévère compte en entier, le suivant à moitié. La commercialité est bornée à −45 % et +30 %.

## Biens couverts

| Bien | Noms reconnus | Méthode principale | Recoupements | Flux actualisés (DCF) |
|---|---|---|---|---|
| Appartement | studio, duplex, triplex ; loft et souplex classés atypiques | comparaison directe (ventes DVF), moteur de l'application | capitalisation (sans poids si libre) | non |
| Maison | pavillon, villa | comparaison directe (ventes DVF), moteur de l'application | capitalisation, coût de remplacement | non |
| Bien atypique (loft, souplex, ou `bien.atypique`) | — | comme l'appartement ou la maison | fourchette élargie et réserve au rapport | non |
| Immeuble de rapport (en bloc) | immeuble de rapport | capitalisation du revenu net de l'état locatif | comparaison d'immeubles entiers, contrôle par la découpe | recoupement ou méthode principale, au choix de l'expert |
| Terrain à bâtir | terrain | comparaison des terrains à bâtir (DVF) ; compte à rebours promoteur dès qu'une surface de plancher est saisie | l'autre méthode, sans poids | non |
| Murs de commerce, boutique, local d'activité, entrepôt | local commercial, boutique, local d'activité, entrepôt | capitalisation de la valeur locative de renouvellement (surfaces pondérées, six cas selon le bail) | comparaison de murs, taux d'effort ; droit au bail et indemnité d'éviction chiffrés à part | recoupement ou méthode principale |
| Bureaux | bureau | capitalisation du loyer de marché, corrigée du surloyer ou sous-loyer jusqu'à l'échéance | comparaison | recoupement ou méthode principale |
| Hôtel (murs) | hôtel | capitalisation du loyer de la méthode hôtelière (chiffre d'affaires hébergement × taux d'effort, recettes annexes) | résultat brut d'exploitation, prix par chambre | recoupement ou méthode principale |
| EHPAD, clinique, résidence gérée (murs) | EHPAD, clinique, résidence gérée | capitalisation du loyer normatif (chiffre d'affaires × taux d'effort de la branche) | résultat brut d'exploitation, prix par unité | recoupement ou méthode principale |
| Bien d'exception | château, demeure | comparaison élargie (offres ramenées de la négociation, dépendances, parc, coût de portage) | sol + construction sans poids, écartée pour un château | non |
| Bien rural | ferme, terres, vignes, forêt | somme des composantes (terres libres et louées, vignes, forêt, chasse, habitation, bâtiments) | capitalisation des fermages, sans poids | non |
| Viager (appartement ou maison) | viager | valeur libre du logement, moins le droit d'usage et d'habitation actualisé (table de mortalité INSEE, une ou deux têtes) | bouquet et rente viagère ; barème fiscal de l'usufruit sans poids | non |

Les onze types de l'application sont calculés par son moteur. Les flux actualisés reprennent son module ; comme l'application, le skill ne les calcule pas pour un logement. Pour les biens de rapport, l'expert peut en faire la méthode principale (`dcf.mode: principal`) en saisissant la durée, le taux d'actualisation, la croissance des loyers, le taux de sortie, les frais de cession et la provision pour travaux.

Le type de bien est la première question du skill (« Qualifier la mission ») : `bien.type` est obligatoire, un type absent ou inconnu arrête le calcul avec la liste des types calculés. Les pièces à demander pour chaque type sont dans `references/pieces-par-type.yaml`. Un changement de type en cours de mission se note dans `type_historique` et apparaît au rapport.

## Immeuble de rapport

L'immeuble entier s'évalue en bloc. Le revenu net de l'état locatif, c'est-à-dire les loyers en place plus le loyer de marché des lots vacants, moins la vacance, les impayés et les charges non récupérables, est capitalisé au taux des ventes d'immeubles entiers (Charte III-1.2.3). Trois recoupements restent sans poids : la comparaison avec des immeubles entiers vendus, la découpe (le prix qu'un opérateur pourrait payer pour revendre lot par lot, pas la valeur vénale) et l'actualisation des flux. L'expert peut faire de cette dernière la méthode principale. Au-delà de cinq lots, le rapport rappelle le droit de préemption des locataires (loi du 31 décembre 1975, art. 10-1). Un bail à construction ramène la valeur aux revenus perçus jusqu'à l'échéance, redevance déduite.

## Terrain à bâtir

Le terrain s'évalue d'abord par comparaison avec les ventes de terrains à bâtir du secteur. Ce sont les ventes DVF de nature « terrains à bâtir » sans local bâti, sur les trois années précédant la date de valeur : la commune d'abord, puis environ 5 km autour si elle en compte moins de cinq. Le prix retenu est la médiane au m², calculée sur les parcelles de taille voisine quand il y en a assez. L'expert peut saisir son propre prix de référence. Un terrain plus d'une fois et demie plus grand que la parcelle courante s'évalue par zones de valeur décroissante s'il n'est pas divisible : l'expert dit s'il l'est et donne le coefficient du surplus. Dès qu'une surface de plancher est saisie, le compte à rebours promoteur (Charte III-2.8) devient la méthode principale et la comparaison reste en contrôle. L'expert fournit le prix de vente du neuf, le coût de construction, le rendement plancher/habitable, les honoraires, les frais généraux, la marge, les taxes et les frais d'acquisition. Un champ manquant arrête le calcul. Un bilan négatif est signalé et la valeur repose alors sur la comparaison.

## Murs de commerce, locaux d'activité, entrepôts

Les murs s'évaluent par le revenu. Le revenu retenu est la valeur locative de renouvellement (C. com. L.145-33), pas un loyer de marché. Un loyer plus élevé y revient au renouvellement ; un loyer plus bas n'y monte qu'en cas de déplafonnement. Les surfaces sont pondérées zone par zone selon le format : boutique, moyenne ou grande surface, centre commercial, retail park, entrepôt, local d'activité. Le moteur signale un coefficient hors de la fourchette usuelle et ne l'accepte qu'avec une justification. La valeur suit la grille des six cas :
- local libre en secteur actif, droit d'entrée obtenable compris ;
- local libre en secteur secondaire, vacance déduite ;
- local occupé à un loyer proche de la valeur locative ;
- local occupé à un loyer supérieur, le surloyer étant actualisé jusqu'à l'échéance ;
- local occupé à un loyer inférieur avec déplafonnement probable, le sous-loyer étant déduit, avec l'étalement de 10 % par an de l'article L.145-34 si le bail ne l'écarte pas ;
- local occupé à un loyer inférieur et plafonné.

Trois recoupements restent sans poids : le prix de murs comparables, le taux d'effort de l'exploitant pour les moyennes et grandes surfaces, et l'actualisation des flux. Le droit au bail et l'indemnité d'éviction (C. com. L.145-14 : perte ou transfert du fonds, remploi, trouble commercial, déménagement) sont chiffrés à part et ne modifient pas la valeur des murs. L'expert saisit la valeur locative de 1re zone, les coefficients, le taux et le coefficient de situation.

## Bureaux

Les bureaux ne relèvent pas du plafonnement : on capitalise le loyer de marché, places de stationnement comprises. Pour des locaux occupés, on corrige ensuite de l'écart entre le loyer en place et ce loyer jusqu'à l'échéance. Cet écart, surloyer ou sous-loyer, est indexé et actualisé, et la franchise restant à courir est déduite. Pour des locaux libres, on déduit la vacance et la franchise à consentir. La valeur est donnée hors droits. Un taux « acte en main » se ramène hors droits avec les droits et frais que l'expert saisit. La comparaison avec des ventes de bureaux et l'actualisation des flux servent de recoupement.

## Hôtels et établissements en exploitation

Les murs d'un hôtel, d'un EHPAD, d'une clinique ou d'une résidence gérée sont des locaux monovalents : leur loyer n'est pas plafonné (C. com. R.145-10) et se déduit de l'exploitation. Pour un hôtel, on applique la méthode hôtelière : le chiffre d'affaires hébergement théorique (chambres × 365 nuits × occupation × prix moyen, commissions déduites) est multiplié par le taux d'effort, puis on ajoute les recettes annexes multipliées par leur propre taux. Pour un établissement, le chiffre d'affaires des comptes, ou à défaut un chiffre théorique, est multiplié par le taux d'effort de la branche. Ce loyer normatif, net des charges du bailleur, est capitalisé hors droits. Un loyer en place différent rejoint ce niveau au renouvellement : l'écart est actualisé jusqu'à l'échéance. Le résultat brut d'exploitation, le prix par chambre ou par unité et l'actualisation des flux servent de recoupement.

## Bien d'exception

Le marché est étroit, la comparaison est donc élargie. L'expert donne son prix de référence au m² et le nombre de références. Les offres sont admises, avec la marge de négociation déduite (Charte III-2.1.2 et 2.1.5). Les dépendances (avec leur coefficient) et le parc ou les terres (à l'hectare) sont valorisés à part. Un délai de vente excédentaire devient un coût de portage. La vérification sol + construction (III-2.7) reste sans poids, et elle est écartée pour un château, qu'on ne reconstruit plus. La valeur de convenance est écartée et la fourchette élargie à ±15 %.

## Bien rural

Le bien rural vaut la somme de ses composantes, chacune comparée à son propre marché (EVGN 4) :
- terres et prés libres et loués, à l'hectare ;
- vignes ;
- forêt, décomposée en fonds et peuplement, avec un abattement sur le peuplement fixé par l'expert ;
- chasse capitalisée ;
- habitation et bâtiments d'exploitation au m².

Les prix à l'hectare viennent de l'expert, à partir du barème indicatif annuel de la valeur vénale des terres agricoles et des ventes Safer. La capitalisation des fermages des terres louées sert de recoupement, sans poids. La fourchette est de ±15 %.

## Viager

Le viager s'applique à un appartement ou une maison (`bien.type: viager`, `bien.nature: appartement` ou `maison`), d'abord évalué libre par le moteur de l'application. Pour un viager occupé, on retire le droit d'usage et d'habitation du crédirentier : le loyer de marché mensuel saisi par l'expert, multiplié par 12 et par le facteur de rente. Ce facteur se calcule sur la table de mortalité de l'INSEE 2020-2022, reprise de l'application, au taux technique choisi par l'expert, en paiements mensuels. Avec deux crédirentiers, la rente est réversible et la probabilité retenue est celle du dernier survivant. Le bouquet est déduit de la valeur occupée et le reste est converti en rente. Le barème fiscal (CGI art. 669 et 762 II) est donné en recoupement, sans effet sur la valeur. La valeur retenue est la valeur occupée, ou la valeur libre pour un viager libre. Le viager se calcule en pleine propriété : un autre droit est refusé.

## La pondération des méthodes

Les poids sont ceux du moteur de l'application. Pour un appartement, ils suivent l'occupation : libre, comparaison seule, la capitalisation (loyer de l'expert, sinon loyer d'annonce DHUP) restant au rapport en contrôle, sans poids ; loué au marché, 60 % comparaison et 40 % capitalisation ; loué sous le marché (loyer sous 90 % du loyer de marché), 50/50 ; très sous le marché (sous 75 %), 40/60. Pour une maison libre, comparaison seule, le coût de remplacement en contrôle. Pour un bien loué, l'expert peut retenir la valeur libre moins un abattement d'occupation, ou la capitalisation au taux des ventes occupées (`"location": {"methode": "abattement" | "revenu", "taux": …, "annees_restantes": …}`). Il peut aussi imposer ses poids : `"ponderation": {"comparaison": 70, "capitalisation": 30, "cout": 0}`. Le rapport donne chaque méthode, son poids et son écart à la comparaison ; au-delà de 20 % d'écart, il le signale.

L'actualisation des flux (DCF) projette les revenus nets sur la durée de détention, ajoute la revente au taux de sortie, frais de cession déduits, et actualise le tout au taux exigé. Toutes les hypothèses viennent de l'expert. Le rapport donne le tableau des flux année par année et la part de la revente dans la valeur. Il sert aux biens de rapport (immeuble, commerce, bureaux, hôtel, établissement), en recoupement ou, au choix de l'expert, en méthode principale (`"dcf": {"mode": "principal", …}`).

## Personnaliser le rapport

Le PDF reprend par défaut la présentation du rapport que l'application Expertisia exporte : même page de garde, mêmes polices, mêmes couleurs, mêmes tableaux. Vous n'avez rien à régler pour l'obtenir. Deux fichiers permettent de le mettre à votre image : votre profil et le modèle.

### Votre profil, enregistré une fois

Votre nom, vos coordonnées, vos numéros (SIRET, carte professionnelle ou RSAC), votre assurance RCP, vos logos et votre signature vivent dans un seul fichier : `~/.config/immo-skills/marque.yaml`, c'est-à-dire le dossier `.config/immo-skills` de votre dossier personnel. Au premier rapport, le skill vous demande si vous voulez personnaliser vos rapports. Si vous répondez oui, il vous pose les questions et enregistre le profil. Si vous répondez non, il utilise le thème par défaut, ne vous reposera plus la question (il le note dans `~/.config/immo-skills/etat.yaml`) et vous rappelle d'une ligne que vous pouvez personnaliser à tout moment en le demandant. Une fois le profil créé, chaque rapport le reprend sans rien redemander, et les trois skills (avm, expertisia, renta) partagent le même profil. Pour le changer, dites-le simplement : « change mon adresse », « voici mon nouveau logo ». Le patron du fichier est `expertisia/modeles/marque-exemple.yaml` (données fictives).

### Couleurs, logo, police et style

Dans ce même fichier :

- `logo` : l'image de votre logo (PNG ou JPG) ;
- `couleur_principale` et `couleur_secondaire` : vos couleurs, à la place de celles du thème (titres, fonds de tableau) ;
- `police` : le nom d'une police installée sur votre ordinateur ;
- `css` : une feuille de style à vous, appliquée après le thème, pour aller plus loin (marges, tailles, encadrés).

Sans ces lignes, le thème par défaut s'applique tel quel.

### Les rubriques et leur ordre

Le fichier de modèle (`modeles/modele-defaut.yaml`) règle ce que contient le rapport : quelles rubriques, dans quel ordre, avec quels intitulés, et les textes qui reviennent à chaque fois (réserves, mentions). Copiez-le sous le nom `~/.config/immo-skills/mon-modele-expertisia.yaml` pour le modifier : hors du dossier du skill, il survit aux mises à jour. Vous pouvez aussi donner au skill un rapport que vous avez déjà rendu : il en recopie la trame dans ce fichier, réserves comprises, mot pour mot (méthode dans `references/reproduire-un-modele.md`).

### Reprendre le style d'un de vos rapports

À venir : vous donnerez au skill un PDF de vos rapports, et il en reprendra la mise en page (couleurs, polices, disposition) dans une feuille de style à votre nom.

### Mise en page du PDF

Par défaut, le PDF reproduit le rapport d'expertise de l'application Expertisia : mêmes rubriques dans le même ordre, mêmes titres, mêmes tableaux. Les gabarits Jinja2 sont dans `expertisia/scripts/immo_commun/gabarits/`, une rubrique par fichier, et chacun cite la fonction de l'application qu'il recopie. Votre marque (`--marque`) remplace le nom de l'application : nom, logo, couleur des titres, police. L'option `--generique` revient à la mise en page du modèle (`--modele`).

### Ce qu'il faut pour le PDF

Le PDF est produit à partir d'une page HTML. Le moteur utilisé est WeasyPrint, installé par `requirements.txt` ; sur Mac, il a besoin de la bibliothèque Pango (`brew install pango`), et sur Linux des paquets Pango habituels. À défaut, le skill se sert de Chrome ou Chromium s'il en trouve un sur l'ordinateur (la variable `IMMO_CHROME` peut indiquer son chemin). Sans aucun des deux, il produit une version plus simple de la mise en page avec reportlab, et le dit. L'option `--html fichier.html` garde aussi la page HTML, qui s'ouvre dans un navigateur.

## Ligne de commande et données DVF

Les ventes DVF ne sont jamais téléchargées. Le script interroge l'API de data.gouv.fr et ne demande que les ventes du secteur du bien, année par année. Quand l'environnement d'exécution n'a pas accès à internet (c'est le cas de ChatGPT), l'assistant passe par le serveur MCP public de data.gouv.fr (`https://mcp.data.gouv.fr/mcp`), à ajouter comme connecteur. La marche à suivre est dans `expertisia/references/dvf.md`.

En ligne de commande, sans assistant :

```bash
cd expertisia
pip install -r requirements.txt
python scripts/expertise.py exemples/dossier-exemple.json --sortie sortie/
cd scripts && python -m immo_commun.rapport ../sortie/rapport.json \
    --modele ../modeles/modele-defaut.yaml --marque ../modeles/marque-exemple.yaml --pdf ../sortie/rapport.pdf
```

La lecture automatique des pièces en ligne de commande demande une clé d'API, facultative, et le fournisseur de votre choix : voir « Modèle d'IA testé et politique d'usage ». Dans Claude ou ChatGPT, aucune clé n'est nécessaire : le modèle de votre abonnement lit les pièces.

## Choix des comparables

Les ventes sont celles que retient l'application : 1 km, deux ans, surface de 55 à 145 % de celle du bien, filtre de l'écran, puis les 12 plus pertinentes, le quartier IRIS avant la distance. Hors de Paris, le rayon s'élargit à 2 puis 5 km, puis à la commune, et le rapport le dit en réserve. Il n'y a pas de filtre propre à la finalité. Le même dossier donne toujours la même sélection : les ventes lues restent dans la sortie (`dvf-application.json`, `cerema.json`) et sont relues à chaque relance. La liste est dans `sortie/resultat.json` (`moteur_application.ventes`) : ventes gardées, retenues, score et quartier. Le rapport montre en annexe les ventes retenues sur une carte numérotée.

L'expert décoche ou recoche une vente par sa clé (`cle` dans `resultat.json`) :

```json
"comparables_choix": {
  "exclure": {"<cle>": "vente entre apparentés, acte consulté"},
  "inclure": {"<cle>": "même immeuble, même étage"}
}
```
Le motif figure au dossier s'il est donné. La vente décochée sort sans être remplacée, comme à l'écran de l'application.

## Étude de marché

Une note sur la commune ou le quartier (tendance des prix, délais de vente, tension locative, projets urbains) peut s'ajouter au rapport, rubrique
« Analyse du marché ». Chaque chiffre y renvoie à une source nommée, datée, avec son adresse
web. La note n'entre pas dans le calcul et ne donne jamais la valeur du bien.

Dans Claude ou ChatGPT, l'assistant la rédige avec la recherche web de l'hôte et l'écrit dans
`marche.json`, à côté du dossier : `{"texte": "… [1] …", "sources": [{"titre", "url", "date"}]}`.
En ligne de commande, depuis `scripts/` :

```bash
python -m immo_commun.marche --skill expertisia --commune "Paris 11e" --sortie ../marche.json
```

Les sources à lire d'abord sont dans `marche/sources.yaml` : notaires (nationaux et chambres
régionales de Paris, Lyon, Marseille et Bordeaux), INSEE, Banque de France (taux moyens par durée,
taux d'usure), courtiers, ADIL et observatoires des loyers, logements vacants, permis de construire,
prix des terrains à bâtir, observatoires de l'immobilier d'entreprise, projets urbains, avec pour chacune sa portée (nationale ou liste de
départements), les skills et types de biens concernés, une priorité, une fraîcheur maximale et une
consigne de lecture. L'assistant les lit dans l'ordre et signale ce qu'il a trouvé ailleurs ; la
commande en ligne les transmet au modèle de la même façon (`--insee` pour retenir les sources
locales). Pour ajouter ou retirer une source, demandez-le à l'assistant ou écrivez
`~/.config/immo-skills/mes-sources.yaml` : il est fusionné par-dessus et survit aux mises à jour (même nom : remplacée ; `retirer: true` : écartée).
`python -m immo_commun.marche verifier` contrôle le tout.

Sans clé d'API, la commande ne fait rien et affiche la consigne. Une note dont un chiffre n'a pas
de source, ou qui estime le bien, est refusée. Sans `marche.json`, la rubrique est omise.

## Données publiques

Le script interroge aussi, autour du bien, des sources publiques en accès libre, sans clé ni inscription. Elles alimentent la rubrique « Données publiques » du rapport.

| Donnée | Source | Ce qu'en fait le skill |
|---|---|---|
| Taux global de taxe foncière | DGFiP, fiscalité locale (data.gouv.fr) | pour information |
| Zone tendue (zonage TLV) | décret n° 2025-1267 (data.gouv.fr) | avec le loyer d'annonce, fixe la tension du marché (taux de capitalisation, coût de construction), comme l'application |
| Encadrement du niveau des loyers | loyers de référence de la Ville de Paris (opendata.paris.fr) ; ailleurs, référentiel national des loyers de référence (data.gouv.fr, ODbL), chaque ligne renvoyant à son arrêté préfectoral | pour information : loyer de référence majoré du secteur |
| Loyer d'annonce de la commune | carte des loyers de la DHUP (data.gouv.fr) | loyer de la capitalisation quand l'expert n'en saisit pas ; fixe la tension du marché |
| DPE publié à l'adresse | base des DPE de l'ADEME | prérempli si le dossier n'en donne pas et qu'un seul DPE correspond à la surface ; une pièce fournie l'emporte toujours |
| Retrait-gonflement des argiles | BRGM | contexte |
| Bruit des routes et voies ferrées (Lden) | cartes de bruit stratégiques de l'État | contexte |
| Antennes de téléphonie à moins de 500 m | ANFR | contexte |
| Ventes et prix médian de la commune | statistiques DVF (data.gouv.fr) | contexte |
| Vacance du parc privé | LOVAC (data.gouv.fr) | contexte |
| Population et son évolution | INSEE | contexte |
| Âge de la population : seniors (65 ans et plus) pour 100 jeunes (moins de 20 ans), évolution annuelle, soldes naturel et migratoire | INSEE, recensement (API Melodi) | contexte |
| Indice de référence des loyers | INSEE | contexte |

Chaque donnée porte sa source, son adresse web, son millésime et sa date de consultation. Un appel qui échoue est écrit « indisponible » avec la raison : le script ne comble pas le trou et continue. En dehors des usages indiqués, ces données n'entrent pas dans le calcul.

Sans réseau, `--hors-ligne` les retire. Pour figer un dossier, recopiez `sortie/donnees_publiques.json` sous la clé `donnees_publiques` du dossier : il n'est plus interrogé.

L'encadrement couvre les neuf territoires concernés : Paris ; Lyon et Villeurbanne ; Lille, Hellemmes et Lomme ; Bordeaux ; Montpellier ; Plaine Commune ; Est Ensemble ; Grenoble-Alpes Métropole ; Pays basque. À Grenoble même, la carte des deux secteurs n'est pas publiée : le rapport donne le plafond le plus élevé et le signale.

Ne sont pas repris : la qualité de l'air (le service régional demande des identifiants), les indices des Notaires (publiés en PDF, sans interface de données), la délinquance (écartée volontairement) et les annonces immobilières.

## Modèle d'IA testé et politique d'usage

La lecture des pièces a été testée en conditions réelles avec `google/gemini-3.5-flash-lite`,
appelé par une clé OpenRouter, et `google/gemini-3.1-flash-lite` en secours. Pour l'étude de
marché, nous conseillons le même modèle, avec `mistralai/mistral-medium-3.1` en secours. Sonar a
été écarté parce qu'il ne figure pas au catalogue européen d'OpenRouter.

La clé est facultative : dans Claude ou ChatGPT, le modèle de votre abonnement fait ce travail.
En ligne de commande, chacun configure son propre fournisseur, compatible « chat completions ».
Le code n'a aucune valeur par défaut et n'est lié à aucune clé ni à aucun compte de l'auteur :

| Variable | Rôle |
|---|---|
| `IMMO_LLM_API_KEY` | votre clé ; sans elle, rien n'est appelé |
| `IMMO_LLM_URL` | adresse de l'API, obligatoire dès qu'une clé est posée |
| `IMMO_LLM_MODELE` | nom du modèle, obligatoire dès qu'une clé est posée |
| `IMMO_LLM_OPTIONS` | objet JSON ajouté tel quel à la requête (paramètres propres au fournisseur) |
| `IMMO_LLM_OPTIONS_MARCHE` | remplace le précédent pour l'étude de marché seule |

Pour notre propre usage, nous demandons au fournisseur de ne pas collecter les données
(`provider.data_collection = "deny"` : ni entraînement, ni journalisation) et de ne rien conserver
(`provider.zdr = true`), et nous ne choisissons que des modèles du catalogue européen
d'OpenRouter. Nous vous recommandons les mêmes réglages :

```bash
export IMMO_LLM_API_KEY="…"   # votre clé, jamais versionnée
export IMMO_LLM_URL="https://openrouter.ai/api/v1/chat/completions"
export IMMO_LLM_MODELE="google/gemini-3.5-flash-lite"
export IMMO_LLM_OPTIONS='{"provider": {"data_collection": "deny", "zdr": true}}'
# étude de marché : même politique, plus la recherche web
export IMMO_LLM_OPTIONS_MARCHE='{"provider": {"data_collection": "deny", "zdr": true}, "plugins": [{"id": "web"}]}'
```

Nous utilisons l'adresse mondiale d'OpenRouter parce que l'adresse européenne,
`eu.openrouter.ai`, est réservée à son offre Enterprise. Le lieu d'hébergement effectif dépend donc
du fournisseur que le routeur retient pour chaque requête : l'outil ne le garantit pas, et nous
n'affirmons pas que les données restent en Europe.

## Choix techniques et leurs raisons

- Données publiques interrogées en direct à leur source officielle, chacune avec son millésime ; une source muette est écrite « indisponible », jamais remplacée par une valeur par défaut.
- DVF interrogé par l'API publique de data.gouv.fr, sans téléchargement : seules les ventes du secteur du bien sont demandées, et les données sont celles du dernier millésime publié.
- Moteur de calcul déterministe. L'IA lit et met en forme ; elle ne donne jamais de valeur. Le même dossier donne toujours le même résultat.
- Comparables choisis par un score documenté, pas par l'IA : on sait pourquoi chaque vente est retenue ou écartée.
- Chaque information lue porte son document et sa page. Une citation introuvable dans la pièce est marquée « non vérifiée », jamais effacée.
- Le moteur de l'application recopié à l'euro, pour tous les types de biens : le skill et l'application rendent la même valeur sur les mêmes entrées.
- Décote = position du curseur : pré-rempli d'après la description du bien, réglable par l'expert, sa justification reprise au rapport ; les facteurs corrélés ne se cumulent pas.
- Cartes sur la Géoplateforme de l'IGN, sans clé ni inscription : le PDF les embarque et ne dépend plus d'aucun service une fois produit.
- Le choix des ventes est celui de l'application, sans filtre propre à la finalité.
- Export PDF et Excel, sans interface graphique : le skill tourne dans un assistant ou en ligne de commande, sans serveur à maintenir.
- Aucun e-mail ne part sans confirmation de l'utilisateur, qui tape lui-même l'adresse.

## Limites

Les types calculés sont ceux du tableau « Biens couverts » ; les autres arrêtent le calcul en le disant. Une saisie qui manque à un type (un taux, une valeur locative) arrête le calcul avec le message de l'application, qui dit laquelle. DVF ne couvre ni l'Alsace-Moselle ni Mayotte. Les écarts qui restent avec l'application viennent des données : voir [expertisia/ECARTS-APPLICATION.md](expertisia/ECARTS-APPLICATION.md).

## Le socle commun

`expertisia/scripts/immo_commun/` est partagé par les trois skills (Renta, AVM, Expertisia) et recopié à l'identique dans chacun pour qu'ils s'installent seuls. Il contient l'interrogation des ventes DVF, le géocodage, la consigne de lecture des pièces, l'export PDF (thèmes `rapport_html.py` et `themes/`, polices sous licence OFL) et Excel et l'envoi par e-mail. Il porte aussi l'étude de marché (`marche.py`) et les données publiques (`donnees.py`). Sa version est dans `immo_commun/VERSION`. Une correction faite ici doit être reportée dans les deux autres dépôts. `expertisia/scripts/moteur_app/` suit la même règle avec le skill AVM.

## Tests

```bash
IMMO_SCRIPTS=expertisia/scripts python -m unittest discover -s tests
```

Les tests tournent sans réseau, sur des ventes fictives et sur les bancs figés du moteur de l'application (`tests/moteur_app/`). Ils passent aussi à chaque push (GitHub Actions).

## Licence

AGPL-3.0, voir `LICENSE`. Lisez aussi [l'avertissement](AVERTISSEMENT.md) : absence de garantie, responsabilité de l'utilisateur, données personnelles et obligations de la licence.
