<p align="center"><img src="docs/banniere.png" alt="Expertisia : pour les experts, notaires et fiscalistes" width="100%"></p>

# Expertisia

Expertisia conduit une expertise en valeur vénale, de la lecture des pièces au rapport, pour onze types de biens, selon les méthodes de la Charte de l'expertise.

> Avant usage, lisez [l'avertissement](AVERTISSEMENT.md).

## Pour qui

Les experts immobiliers, les notaires et les fiscalistes qui signent leurs rapports et savent régler un barème : succession, donation, IFI, partage, divorce, contentieux.

## Ce que vous pouvez en faire

- Déposer les pièces (titre, diagnostics, bail, PV d'assemblée) et retrouver chaque information lue avec sa page et sa citation.
- Évaluer un logement, un immeuble de rapport, des murs de commerce, des bureaux, un hôtel, un terrain à bâtir, un bien d'exception, un bien rural ou un viager.
- Choisir les ventes comparables dans DVF, chacune avec son score et son motif, puis écarter ou réintégrer une vente.
- Recouper la comparaison par la capitalisation, et par les flux actualisés pour les biens de rapport.
- Traiter l'occupation et le démembrement (barème de l'article 669 du CGI).
- Sortir le rapport en PDF ou en Excel, sur la trame de votre cabinet.

## Installation

Le dépôt est privé : il faut y avoir accès et que `git` sache s'identifier sur GitHub (`gh auth login` puis `gh auth setup-git`).

**Claude Code, ce skill seul.** Dans une session :

```
/plugin marketplace add AppraiseParis/immo-skills
/plugin install expertisia@immo-skills
```

**Claude Code, les trois skills d'un coup**, copiés dans `~/.claude/skills/` (macOS, Linux) :

```bash
gh api repos/AppraiseParis/immo-skills/contents/installer.sh -H "Accept: application/vnd.github.raw" | bash
```

Sous Windows, dans PowerShell :

```powershell
gh api repos/AppraiseParis/immo-skills/contents/installer.ps1 -H "Accept: application/vnd.github.raw" | Out-String | Invoke-Expression
```

Relancer la même commande met les skills à jour sans toucher à vos fichiers propres (barème, modèle, marque, sources).

**Claude (application web ou de bureau) et ChatGPT.** Ces plateformes n'ont pas d'installation en une commande. Téléchargez `expertisia.zip` dans la dernière [release](https://github.com/AppraiseParis/expertisia-skill/releases) (ou produisez-le avec `bash outils/empaqueter.sh`), puis ajoutez-le dans Réglages, Capacités, Skills. ChatGPT lit le même format `SKILL.md` et importe le même `.zip`.

## La famille de skills

| Skill | Pour qui | Ce qu'il fait | Dépôt |
|---|---|---|---|
| Renta | particuliers investisseurs | rentabilité locative, impôt, revente, TRI | [AppraiseParis/renta-skill](https://github.com/AppraiseParis/renta-skill) |
| AVM | agents et mandataires | avis de valeur d'un appartement ou d'une maison | [AppraiseParis/avm-skill](https://github.com/AppraiseParis/avm-skill) |
| Expertisia | experts, notaires et fiscalistes | expertise en valeur vénale, onze types de biens | [AppraiseParis/expertisia-skill](https://github.com/AppraiseParis/expertisia-skill) |

Les trois s'installent d'un coup depuis [AppraiseParis/immo-skills](https://github.com/AppraiseParis/immo-skills).

## Auteur

Anthony Aouate, expert immobilier, cabinet [Appraise Paris](https://www.appraiseparis.com). Pour le joindre, passez par le formulaire de contact du site.

## En détail

Le skill tourne dans Claude, ChatGPT ou en ligne de commande. Pour un logement, le déroulé est le suivant ; les autres types de biens ont leurs propres méthodes, décrites plus bas.

L'utilisateur dépose ses pièces : titre, certificat de surface, DPE, diagnostics, bail, PV d'assemblée générale. Le skill relève ce qui y est écrit, avec la page et la citation de chaque information. Il pose ensuite les questions qui manquent et cherche les ventes comparables dans DVF (DGFiP). Le calcul est celui du moteur de l'application : la comparaison tient compte de l'étage, du DPE et de la localisation, puis une grille de curseurs, pré-remplis d'après la description du bien et réglables par l'expert, mène à la valeur retenue sans cumuler les facteurs corrélés. La capitalisation du revenu sert de contrôle, et le barème de l'article 669 du CGI s'applique en cas de démembrement. Il en sort un rapport PDF ou Excel sur la trame du cabinet.

Le rapport suit la trame d'une expertise complète : synthèse, mission, pièces communiquées, désignation, situation et environnement (plan, urbanisme, risques), situation locative, marché local, méthodes, ajustements et décotes, synthèse pondérée des méthodes, appréciation, conclusion, réserves, certification. En annexe : les extraits justificatifs, la traçabilité des informations lues et les ventes de comparaison avec leur carte.

Chaque information lue dans une pièce est montrée en annexe sous forme de vignette : la zone de la page d'où elle vient, surlignée, avec le nom de la pièce et la page. Dans un PDF qui a une couche texte, la citation est retrouvée sur la page ; c'est la page retrouvée qui fait foi. Pour une photo ou un scan, le lecteur indique la zone et la vignette l'encadre.

Les cartes sont dessinées sur le Plan IGN de la Géoplateforme, l'urbanisme vient du Géoportail de l'urbanisme et les risques de Géorisques. Ces trois services publics s'interrogent sans inscription ni clé.

Le modèle de langage ne donne jamais de valeur. Les nombres sortent de `scripts/expertise.py`, et le même dossier donne toujours la même valeur.

## Le moteur de l'application

Depuis la version 1.1, un appartement ou une maison (viager compris) est évalué par le moteur de l'application Expertisia, recopié ligne à ligne en Python dans `scripts/moteur_app/` : choix des ventes, ajustements, pondération des méthodes, grille de décotes avec non-cumul, décotes d'environnement. Chaque fonction cite en commentaire la fonction JavaScript qu'elle reprend.

Trois bancs le vérifient (`tests/test_moteur_app.py`) :

- les 30 dossiers de référence de l'application, dont le témoin à 541 935 € : 30 sur 30 à l'euro, détails de calcul compris ;
- le 10 rue Oberkampf tel que l'application l'a calculé, ventes figées : 723 555 € au moteur, 595 233 € après la grille, à l'euro ;
- le choix des ventes sur les mêmes lignes DVF : les 100 ventes gardées, leur score et les 12 retenues sont ceux de l'application.

Sur un même dossier, l'écart qui reste entre l'application et le skill vient seulement des données :

- les ventes : le skill interroge geo-dvf en ligne, l'application lit sa propre copie de DVF ;
- la tendance du secteur, les loyers d'annonce, le zonage, les risques et les nuisances sont lus le jour du calcul ;
- l'emplacement chiffré (équipements, desserte) vient d'un service privé de l'application : le skill laisse les curseurs « transport » et « commerces » à leur valeur par défaut, sauf saisie dans le dossier.

Le dossier d'exemple, recalculé le 6 décembre 2026 sur les ventes en ligne, donne 552 981 €. L'application avait trouvé 595 233 € le 4 décembre sur ses propres ventes, avant sa version 2.26.1 ; avec ses ventes et son état de ce jour-là, le skill retrouve 595 233 € à l'euro. L'écart tient aux données : les ventes de geo-dvf ne sont pas celles de la copie DVF de l'application, et la tendance du secteur est relue le jour du calcul.

Deux comportements de l'application sont reproduits tels quels, parce qu'ils changent la valeur :

- la recherche des ventes à 1 km s'arrête à 600 lignes, sans ordre imposé ; la base les rend dans l'ordre de son index (latitude, longitude), si bien qu'en ville dense seule la partie sud du carré est lue ;
- à la saisie de l'adresse, le loyer d'annonce est lu pour un T1-T2 quel que soit le nombre de pièces du bien, faute de lire celui du formulaire d'expertise.

`"moteur": "skill"` dans le dossier rend l'ancien calcul du skill (barème YAML, décotes saisies, pondération 80/20). Les passages de ce README qui le décrivent le disent.

### Où la méthode du skill cédait à celle de l'application

| Point | Ancien calcul du skill | Application, désormais retenue |
|---|---|---|
| Pondération d'un bien libre | 80 % comparaison, 20 % capitalisation | comparaison seule ; la capitalisation reste au rapport en contrôle, sans poids |
| Loyer de marché | saisi par l'expert, sinon loyer de référence de l'encadrement, sinon loyer d'annonce DHUP ; sans loyer, le calcul s'arrête | saisi par l'expert, sinon loyer d'annonce DHUP de la commune ; jamais d'arrêt |
| Décotes | valeurs saisies par l'expert, justification obligatoire, plafond par famille | curseurs pré-remplis d'après la description (bruit, luminosité, exposition, vis-à-vis, environnement…), réglables ; non-cumul sur les valeurs ; commercialité bornée à −45 % et +30 % |
| Coefficients | barème YAML appliqué à la médiane (état, étage, vue, vis-à-vis, côté, DPE) | étage, DPE et localisation dans la comparaison ; le reste passe par la grille |
| Ventes | 10 à 15 ventes notées, 500 m, 24 mois, surface à ± 15 %, cinq ans interrogés | 1 km, deux ans, surface de 55 à 145 %, filtre de l'écran, puis les 12 plus pertinentes, le quartier IRIS avant la distance |
| Indexation | tendance mesurée sur les ventes du secteur | médianes trimestrielles de l'observatoire DVF (toutes les ventes publiées, 24 mois comptés depuis la dernière, trimestres de moins de 15 ventes écartés), sinon indice Notaires-INSEE du département ; bornée à ± 5 % par an |
| Finalité fiscale | seules les ventes antérieures à la date de valeur | pas de filtre propre à la finalité |
| Valeur et fourchette | arrondies au millier | à l'euro, fourchette à ± 8 % (± 15 % pour un bien atypique) |
| Annexes | coefficients et forfaits du barème YAML | surface utile pondérée de la Charte (balcon × 0,2…), cave et parking au forfait de zone |

## Ce qui est dans le dossier

| Fichier | Rôle |
|---|---|
| `SKILL.md` | le déroulé que suit l'assistant |
| `bareme/bareme.yaml` | ancien calcul (`"moteur": "skill"`) : coefficients par critère (état, étage, ascenseur, vue, vis-à-vis, rue ou cour, DPE national et régional), annexes pondérées, forfaits, taux de capitalisation |
| `bareme/decotes.yaml` | ancien calcul et biens autres que les logements : curseurs de l'expert (bruit, luminosité, plan, standing, copropriété, risques), plafonds par famille, non-cumul |
| `bareme/ponderation.yaml` | ancien calcul : poids des méthodes par profil d'occupation (libre, loué au marché, sous le marché, très sous le marché), plage admise pour un bien libre, ordre des loyers capitalisés, seuil d'écart entre méthodes |
| `bareme/demembrement.yaml` | barème fiscal de l'usufruit (CGI art. 669) |
| `bareme/normes.yaml` | définitions, mentions de conformité et réserves selon le référentiel (Charte de l'expertise, RICS, TEGoVA, USPAP) |
| `modeles/` | trame du rapport et identité du cabinet |
| `references/` | champs à lire dans les pièces, pièces à demander par type de bien, reproduction d'un modèle de rapport, envoi par e-mail |
| `exemples/dossier-exemple.json` | un dossier complet pour essayer |

## Le barème

Pour un appartement, une maison ou un viager, le barème est celui de l'application, recopié dans `scripts/moteur_app/` (`bareme.py`, `defauts.json`) ; les fichiers YAML ne s'y appliquent pas. L'étage, le DPE et la localisation corrigent la comparaison ; le reste passe par la grille de décotes. Ses curseurs sont pré-remplis d'après la description du bien (bruit, luminosité, exposition, vis-à-vis, environnement…). L'expert en règle un dans `"decotes": {"bruit": {"valeur": -0.03, "justification": "…"}}` : sa valeur remplace la suggestion, sa justification est reprise au rapport (« réglé par l'expert » s'il n'en donne pas). Les facteurs corrélés ne se cumulent pas : le plus sévère compte à 100 %, le suivant à 50 %. La commercialité est bornée à −45 % et +30 %.

Ce qui suit vaut pour l'ancien calcul (`"moteur": "skill"`). Chaque option du barème a une valeur par défaut, une plage dans laquelle l'expert peut l'ajuster, une justification et une source. Exemple :

```yaml
vue:
  options:
    degagee: {coef: 1.05, plage: [1.02, 1.10], justification: "Vue lointaine sans obstacle proche.", source: "Barème d'experts"}
```

Un coefficient sorti de sa plage est refusé s'il n'est pas justifié par écrit. Une décote non nulle aussi. Pour adapter le barème à votre cabinet, écrivez `bareme/mon-bareme.yaml` avec les seuls critères qui changent : il est fusionné par-dessus le barème livré.

## Biens couverts

| Bien | Noms reconnus | Méthode principale | Recoupements | Flux actualisés (DCF) | Contrôle |
|---|---|---|---|---|---|
| Appartement | studio, duplex, triplex ; loft et souplex classés atypiques | comparaison directe (ventes DVF), moteur de l'application | capitalisation (sans poids si libre), contrôle par la pièce principale | recoupement, sans poids | parité à l'euro, 30 dossiers + Oberkampf |
| Maison | pavillon, villa | comparaison directe (ventes DVF), moteur de l'application | capitalisation, coût de remplacement | recoupement, sans poids | parité à l'euro, 30 dossiers |
| Bien atypique (loft, souplex, ou `bien.atypique`) | — | comme l'appartement ou la maison | fourchette élargie et réserve au rapport | recoupement, sans poids | tests |
| Immeuble de rapport (en bloc) | immeuble de rapport | capitalisation du revenu net de l'état locatif | comparaison d'immeubles entiers, contrôle par la découpe | recoupement ou méthode principale, au choix de l'expert | parité à l'euro, 3 dossiers |
| Terrain à bâtir | terrain | comparaison des terrains à bâtir (DVF) ; compte à rebours promoteur dès qu'une surface de plancher est saisie | l'autre méthode, sans poids | non | parité à l'euro, 3 dossiers |
| Murs de commerce, boutique, local d'activité, entrepôt | local commercial, boutique, local d'activité, entrepôt | capitalisation de la valeur locative de renouvellement (surfaces pondérées, six cas selon le bail) | comparaison de murs, taux d'effort ; droit au bail et indemnité d'éviction chiffrés à part | recoupement ou méthode principale | parité à l'euro, 6 dossiers |
| Bureaux | bureau | capitalisation du loyer de marché, corrigée du surloyer ou sous-loyer jusqu'à l'échéance | comparaison | recoupement ou méthode principale | parité à l'euro, 5 dossiers |
| Hôtel (murs) | hôtel | capitalisation du loyer de la méthode hôtelière (chiffre d'affaires hébergement × taux d'effort, recettes annexes) | résultat brut d'exploitation, prix par chambre | recoupement ou méthode principale | parité à l'euro, 5 dossiers (avec la ligne suivante) |
| EHPAD, clinique, résidence gérée (murs) | EHPAD, clinique, résidence gérée | capitalisation du loyer normatif (chiffre d'affaires × taux d'effort de la branche) | résultat brut d'exploitation, prix par unité | recoupement ou méthode principale | parité à l'euro |
| Bien d'exception | château, demeure | comparaison élargie (offres ramenées de la négociation, dépendances, parc, coût de portage) | sol + construction sans poids, écartée pour un château | non | parité à l'euro, 3 dossiers |
| Bien rural | ferme, terres, vignes, forêt | somme des composantes (terres libres et louées, vignes, forêt, chasse, habitation, bâtiments) | capitalisation des fermages, sans poids | non | parité à l'euro, 3 dossiers |
| Viager (appartement ou maison) | viager | valeur libre du logement, moins le droit d'usage et d'habitation actualisé (table de mortalité INSEE, une ou deux têtes) | bouquet et rente viagère ; barème fiscal de l'usufruit sans poids | non | parité à l'euro, 4 dossiers |

Les onze types de l'application sont calculés. La « parité à l'euro » veut dire que le moteur de l'application, exécuté sur les mêmes saisies, rend la même valeur à l'euro près ; ces dossiers sont repris dans les tests. Les flux actualisés reprennent eux aussi le module de l'application, à l'euro près sur quatre jeux d'hypothèses. Pour un logement, ils ne servent qu'en contrôle : la Charte fait de la comparaison la référence. Pour les biens de rapport, l'expert peut en faire la méthode principale (`dcf.mode: principal`) en saisissant la durée, le taux d'actualisation, la croissance des loyers, le taux de sortie, les frais de cession et la provision pour travaux.

Le type de bien est la première question du skill (« Qualifier la mission ») : `bien.type` est obligatoire, un type absent ou inconnu arrête le calcul avec la liste des types calculés. Les pièces à demander pour chaque type sont dans `references/pieces-par-type.yaml`. Un changement de type en cours de mission se note dans `type_historique` et apparaît au rapport.

## Immeuble de rapport

L'immeuble entier s'évalue en bloc (`scripts/moteurs/immeuble.py`). Le revenu net de l'état locatif, c'est-à-dire les loyers en place plus le loyer de marché des lots vacants, moins la vacance, les impayés et les charges non récupérables, est capitalisé au taux des ventes d'immeubles entiers (Charte III-1.2.3). Trois recoupements restent sans poids : la comparaison avec des immeubles entiers vendus, la découpe (le prix qu'un opérateur pourrait payer pour revendre lot par lot, pas la valeur vénale) et l'actualisation des flux. L'expert peut faire de cette dernière la méthode principale. Au-delà de cinq lots, le rapport rappelle le droit de préemption des locataires (loi du 31 décembre 1975, art. 10-1). Un bail à construction ramène la valeur aux revenus perçus jusqu'à l'échéance, redevance déduite. Le moteur reprend celui de l'application Expertisia, avec une parité vérifiée à l'euro sur trois dossiers.

## Terrain à bâtir

Le terrain s'évalue d'abord par comparaison avec les ventes de terrains à bâtir du secteur (`scripts/moteurs/terrain.py`). Ce sont les ventes DVF de nature « terrains à bâtir » sans local bâti, sur les trois années précédant la date de valeur : la commune d'abord, puis environ 5 km autour si elle en compte moins de cinq. Le prix retenu est la médiane au m², calculée sur les parcelles de taille voisine quand il y en a assez. L'expert peut saisir son propre prix de référence. Un terrain plus d'une fois et demie plus grand que la parcelle courante s'évalue par zones de valeur décroissante s'il n'est pas divisible : l'expert dit s'il l'est et donne le coefficient du surplus. Dès qu'une surface de plancher est saisie, le compte à rebours promoteur (Charte III-2.8) devient la méthode principale et la comparaison reste en contrôle. L'expert fournit le prix de vente du neuf, le coût de construction, le rendement plancher/habitable, les honoraires, les frais généraux, la marge, les taxes et les frais d'acquisition. Un champ manquant arrête le calcul. Un bilan négatif est signalé et la valeur repose alors sur la comparaison. Parité vérifiée à l'euro avec l'application sur trois dossiers.

## Murs de commerce, locaux d'activité, entrepôts

Les murs s'évaluent par le revenu (`scripts/moteurs/commerce.py`). Le revenu retenu est la valeur locative de renouvellement (C. com. L.145-33), pas un loyer de marché. Un loyer plus élevé y revient au renouvellement ; un loyer plus bas n'y monte qu'en cas de déplafonnement. Les surfaces sont pondérées zone par zone selon le format : boutique, moyenne ou grande surface, centre commercial, retail park, entrepôt, local d'activité. Le moteur signale un coefficient hors de la fourchette usuelle et ne l'accepte qu'avec une justification. La valeur suit la grille des six cas :
- local libre en secteur actif, droit d'entrée obtenable compris ;
- local libre en secteur secondaire, vacance déduite ;
- local occupé à un loyer proche de la valeur locative ;
- local occupé à un loyer supérieur, le surloyer étant actualisé jusqu'à l'échéance ;
- local occupé à un loyer inférieur avec déplafonnement probable, le sous-loyer étant déduit, avec l'étalement de 10 % par an de l'article L.145-34 si le bail ne l'écarte pas ;
- local occupé à un loyer inférieur et plafonné.

Trois recoupements restent sans poids : le prix de murs comparables, le taux d'effort de l'exploitant pour les moyennes et grandes surfaces, et l'actualisation des flux. Le droit au bail et l'indemnité d'éviction (C. com. L.145-14 : perte ou transfert du fonds, remploi, trouble commercial, déménagement) sont chiffrés à part et ne modifient pas la valeur des murs. L'expert saisit la valeur locative de 1re zone, les coefficients, le taux et le coefficient de situation. Parité vérifiée à l'euro près avec l'application sur six dossiers, un par cas.

## Bureaux

Les bureaux ne relèvent pas du plafonnement : on capitalise le loyer de marché (`scripts/moteurs/bureaux.py`), places de stationnement comprises. Pour des locaux occupés, on corrige ensuite de l'écart entre le loyer en place et ce loyer jusqu'à l'échéance. Cet écart, surloyer ou sous-loyer, est indexé et actualisé, et la franchise restant à courir est déduite. Pour des locaux libres, on déduit la vacance et la franchise à consentir. La valeur est donnée hors droits. Un taux « acte en main » se ramène hors droits avec les droits et frais que l'expert saisit. La comparaison avec des ventes de bureaux et l'actualisation des flux servent de recoupement. Parité vérifiée à l'euro près avec l'application sur cinq dossiers.

## Hôtels et établissements en exploitation

Les murs d'un hôtel, d'un EHPAD, d'une clinique ou d'une résidence gérée sont des locaux monovalents : leur loyer n'est pas plafonné (C. com. R.145-10) et se déduit de l'exploitation (`scripts/moteurs/exploitation.py`). Pour un hôtel, on applique la méthode hôtelière : le chiffre d'affaires hébergement théorique (chambres × 365 nuits × occupation × prix moyen, commissions déduites) est multiplié par le taux d'effort, puis on ajoute les recettes annexes multipliées par leur propre taux. Pour un établissement, le chiffre d'affaires des comptes, ou à défaut un chiffre théorique, est multiplié par le taux d'effort de la branche. Ce loyer normatif, net des charges du bailleur, est capitalisé hors droits. Un loyer en place différent rejoint ce niveau au renouvellement : l'écart est actualisé jusqu'à l'échéance. Le résultat brut d'exploitation, le prix par chambre ou par unité et l'actualisation des flux servent de recoupement. Parité vérifiée à l'euro près avec l'application sur cinq dossiers.

## Bien d'exception

Le marché est étroit, la comparaison est donc élargie (`scripts/moteurs/exception.py`). L'expert donne son prix de référence au m² et le nombre de références. Les offres sont admises, avec la marge de négociation déduite (Charte III-2.1.2 et 2.1.5). Les dépendances (avec leur coefficient) et le parc ou les terres (à l'hectare) sont valorisés à part. Un délai de vente excédentaire devient un coût de portage. La vérification sol + construction (III-2.7) reste sans poids, et elle est écartée pour un château, qu'on ne reconstruit plus. La valeur de convenance est écartée et la fourchette élargie à ±15 %. Parité vérifiée à l'euro près avec l'application sur trois dossiers.

## Bien rural

Le bien rural vaut la somme de ses composantes, chacune comparée à son propre marché (`scripts/moteurs/rural.py`, EVGN 4) :
- terres et prés libres et loués, à l'hectare ;
- vignes ;
- forêt, décomposée en fonds et peuplement, avec un abattement sur le peuplement fixé par l'expert ;
- chasse capitalisée ;
- habitation et bâtiments d'exploitation au m².

Les prix à l'hectare viennent de l'expert, à partir du barème indicatif annuel de la valeur vénale des terres agricoles et des ventes Safer. La capitalisation des fermages des terres louées sert de recoupement, sans poids. La fourchette est de ±15 %. Parité vérifiée à l'euro près avec l'application sur trois dossiers.

## Viager

Le viager n'a pas de moteur propre : il s'applique à un appartement ou une maison (`bien.type: viager`, `bien.nature: appartement` ou `maison`), d'abord évalué libre par le moteur de l'application (`scripts/moteur_app/`), le calcul du viager étant dans `scripts/moteurs/viager.py`. Pour un viager occupé, on retire le droit d'usage et d'habitation du crédirentier : le loyer de marché mensuel saisi par l'expert, multiplié par 12 et par le facteur de rente. Ce facteur se calcule sur la table de mortalité de l'INSEE 2020-2022 (`bareme/mortalite-insee-2020-2022.json`) au taux technique choisi par l'expert, en paiements mensuels. Avec deux crédirentiers, la rente est réversible et la probabilité retenue est celle du dernier survivant. Le bouquet est déduit de la valeur occupée et le reste est converti en rente. Le barème fiscal (CGI art. 669 et 762 II) est donné en recoupement, sans effet sur la valeur. La valeur retenue est la valeur occupée, ou la valeur libre pour un viager libre. Le viager se calcule en pleine propriété : un autre droit est refusé. Parité vérifiée à l'euro près avec l'application sur quatre dossiers, dont un à deux têtes.

## La pondération des méthodes

Pour un appartement, une maison ou un viager, les poids sont ceux du moteur de l'application : un bien libre est évalué par la seule comparaison, la capitalisation (loyer de l'expert, sinon loyer d'annonce DHUP) restant au rapport en contrôle, sans poids. L'expert peut imposer ses poids de la même façon (`"ponderation"`, justification obligatoire). Ce qui suit décrit l'ancien calcul (`"moteur": "skill"`).

La comparaison directe est la méthode principale. La capitalisation du revenu est calculée dès qu'un loyer est connu. Pour une maison, la méthode sol + construction l'est aussi quand l'expert donne le prix du terrain, le coût de construction et la vétusté. Les poids dépendent de l'occupation (`bareme/ponderation.yaml`). Un bien libre est évalué à 80 % par la comparaison et à 20 % par la capitalisation d'un loyer de marché ; l'expert peut aller jusqu'à 90/10 en le justifiant. Ce loyer est, dans l'ordre : celui que l'expert saisit ; à défaut, en zone d'encadrement, le loyer de référence de l'arrêté pour le secteur, les pièces, l'époque et le meublé du bien (le loyer majoré sur réglage) ; à défaut, le loyer d'annonce moyen de la carte des loyers de la DHUP pour le segment du bien. Le rapport cite la source retenue. Le modèle de langage ne propose jamais de loyer. Un bien libre s'évalue toujours par deux méthodes : sans aucun de ces loyers, le calcul s'arrête et demande à l'expert son loyer de marché (`bien.loyer_marche_m2_mensuel`). Seule exception, l'expert peut demander la comparaison seule (`"methode_unique": {"justification": "…"}`) ; sa justification figure alors en réserve au rapport. Un bien loué mêle aussi les deux méthodes, et le revenu pèse davantage quand le loyer est sous le marché. Le rapport donne les deux valeurs, leurs poids et l'écart entre elles. Une méthode à 0 % reste au rapport comme contrôle, avec son écart à la comparaison. L'expert peut imposer ses propres poids (`"ponderation": {"comparaison": 85, "capitalisation": 15, "justification": "…"}`), avec une phrase qui les justifie. Pour un appartement, un contrôle par la pièce principale donne une seconde lecture, qui n'entre pas dans la valeur.

L'actualisation des flux (DCF, `scripts/dcf.py`) projette les revenus nets sur la durée de détention, ajoute la revente au taux de sortie, frais de cession déduits, et actualise le tout au taux exigé. Toutes les hypothèses viennent de l'expert ; il en manque une, le calcul s'arrête et dit laquelle. L'horizon recommandé va de 6 à 10 ans, et au-delà le rapport émet une réserve. Le rapport donne le tableau des flux année par année et la part de la revente dans la valeur. Pour un logement, le DCF reste un recoupement sans poids ; pour un immeuble de rapport, l'expert peut en faire la méthode principale. Le module reprend à l'euro près celui de l'application Expertisia, vérifié sur quatre jeux d'hypothèses.

## Personnaliser le rapport

Le PDF reprend par défaut la présentation du rapport que l'application Expertisia exporte : même page de garde, mêmes polices, mêmes couleurs, mêmes tableaux. Vous n'avez rien à régler pour l'obtenir. Trois fichiers permettent de le mettre à votre image.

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

Le fichier de modèle (`modeles/modele-defaut.yaml`) règle ce que contient le rapport : quelles rubriques, dans quel ordre, avec quels intitulés, et les textes qui reviennent à chaque fois (réserves, mentions). Copiez-le sous le nom `modeles/mon-modele.yaml` pour le modifier. Vous pouvez aussi donner au skill un rapport que vous avez déjà rendu : il en recopie la trame dans ce fichier, réserves comprises, mot pour mot (méthode dans `references/reproduire-un-modele.md`).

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

Pour un logement, c'est la sélection de l'application qui s'applique (voir « Le moteur de l'application ») : ventes à 1 km sur deux ans, puis les 12 plus pertinentes. L'expert y décoche ou recoche une vente par sa clé (`date|prix|surface|adresse`, donnée dans `resultat.json`) avec le même `comparables_choix`. Le motif n'y est pas exigé, `nombre` est sans effet et la vente décochée sort sans être remplacée. Ce qui suit vaut pour l'ancien calcul du skill.

Les ventes du quartier se comptent souvent par centaines. Le skill n'en garde que les 10 à 15 ventes les plus semblables au bien :

1. Il écarte celles qui ne se comparent pas : vente de plus de 24 mois, surface hors de ± 15 %,
   écart de plus d'une pièce, vente avec cave ou parking quand le bien n'en a pas, prix au m²
   aberrant. En zone peu dense, les seuils passent à 36 mois et ± 30 %.
2. Il note les autres de 0 à 100 selon la distance, la date, l'écart de surface, les pièces, et
   l'étage quand il est connu (DVF ne le donne pas).
3. Il garde les meilleures notes. S'il en manque, il élargit le rayon, puis l'ancienneté, puis la
   surface, et l'écrit.

Poids et seuils sont dans le barème, sous `selection:`, chacun avec sa justification. Le même
dossier donne toujours la même sélection. Le rapport montre en annexe les ventes retenues sur une carte numérotée, avec leur score et la raison de leur choix, puis les ventes proches non retenues avec leur motif. La rubrique « Marché local » décrit l'ensemble des ventes du rayon comme contexte.

L'expert peut écarter ou imposer une vente par son identifiant de mutation :

```json
"comparables_choix": {
  "exclure": {"2025-1382686": "vente entre apparentés, acte consulté"},
  "inclure": {"2026-607766": "même immeuble, même étage"},
  "nombre": [10, 15]
}
```
Une exclusion sans motif est refusée.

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
locales). Le fichier se modifie à la main ou en le demandant à l'assistant ; un `mes-sources.yaml`
posé à côté est fusionné par-dessus (même nom : remplacée ; `retirer: true` : écartée).
`python -m immo_commun.marche verifier` contrôle le tout.

Sans clé d'API, la commande ne fait rien et affiche la consigne. Une note dont un chiffre n'a pas
de source, ou qui estime le bien, est refusée. Sans `marche.json`, la rubrique est omise.

## Données publiques

Le script interroge aussi, autour du bien, des sources publiques en accès libre, sans clé ni inscription. Elles alimentent la rubrique « Données publiques » du rapport.

| Donnée | Source | Ce qu'en fait le skill |
|---|---|---|
| Taux global de taxe foncière | DGFiP, fiscalité locale (data.gouv.fr) | pour information |
| Zone tendue (zonage TLV) | décret n° 2025-1267 (data.gouv.fr) | qualifie la tension de la zone pour le taux de capitalisation, sauf si l'expert saisit `tension` |
| Encadrement du niveau des loyers | loyers de référence de la Ville de Paris (opendata.paris.fr) ; ailleurs, référentiel national des loyers de référence (data.gouv.fr, ODbL), chaque ligne renvoyant à son arrêté préfectoral | pour information : loyer de référence majoré du secteur |
| Loyer d'annonce de la commune | carte des loyers de la DHUP (data.gouv.fr) | référence affichée ; pour un logement, loyer de la capitalisation de contrôle quand l'expert n'en saisit pas |
| DPE publié à l'adresse | base des DPE de l'ADEME | prérempli si le dossier n'en donne pas et qu'un seul DPE correspond à la surface ; une pièce fournie l'emporte toujours |
| Retrait-gonflement des argiles | BRGM | contexte |
| Bruit des routes et voies ferrées (Lden) | cartes de bruit stratégiques de l'État | contexte |
| Antennes de téléphonie à moins de 500 m | ANFR | contexte |
| Ventes et prix médian de la commune | statistiques DVF (data.gouv.fr) | contexte |
| Vacance du parc privé | LOVAC (data.gouv.fr) | contexte |
| Population et son évolution | INSEE | contexte |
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
- Pour un logement, le moteur de l'application recopié à l'euro : le skill et l'application rendent la même valeur sur les mêmes entrées.
- Décote = position du curseur : pré-rempli d'après la description du bien, réglable par l'expert, sa justification reprise au rapport ; les facteurs corrélés ne se cumulent pas.
- Pour l'ancien calcul, barème YAML séparé du code, chaque coefficient avec sa plage et sa justification : il se relit et s'adapte sans programmer.
- Cartes sur la Géoplateforme de l'IGN, sans clé ni inscription : le PDF les embarque et ne dépend plus d'aucun service une fois produit.
- Pour un logement, le choix des ventes est celui de l'application, sans filtre propre à la finalité. L'ancien calcul (`"moteur": "skill"`) écarte, en finalité fiscale (succession, donation, IFI), les ventes postérieures à la date de valeur.
- Export PDF et Excel, sans interface graphique : le skill tourne dans un assistant ou en ligne de commande, sans serveur à maintenir.
- Aucun e-mail ne part sans confirmation de l'utilisateur, qui tape lui-même l'adresse.

## Limites

Les types calculés sont ceux du tableau « Biens couverts » ; les autres arrêtent le calcul en le disant. Pour un logement, le moteur est celui de l'application, à l'euro près sur les mêmes entrées ; les écarts qui restent viennent des données (voir « Le moteur de l'application »). Quand il y a moins de trois ventes à 1 km, l'application passe à une autre source de ventes que le skill n'a pas : le skill reprend alors son ancien calcul et le signale. DVF ne couvre ni l'Alsace-Moselle ni Mayotte.

## Le socle commun

`expertisia/scripts/immo_commun/` est partagé par les trois skills (Renta, AVM, Expertisia) et recopié à l'identique dans chacun pour qu'ils s'installent seuls. Il contient l'interrogation des ventes DVF, le géocodage, le chargement du barème YAML, la consigne de lecture des pièces, l'export PDF (thèmes `rapport_html.py` et `themes/`, polices sous licence OFL) et Excel et l'envoi par e-mail. Il porte aussi le choix des comparables (`selection.py`) l'étude de marché (`marche.py`) et les données publiques (`donnees.py`). Sa version est dans `immo_commun/VERSION`. Une correction faite ici doit être reportée dans les deux autres dépôts.

## Tests

```bash
IMMO_SCRIPTS=expertisia/scripts python -m unittest discover -s tests
```

Les tests tournent sans réseau, sur des ventes fictives et sur les bancs figés du moteur de l'application (`tests/moteur_app/`). Ils passent aussi à chaque push (GitHub Actions).

## Licence

AGPL-3.0, voir `LICENSE`. Lisez aussi [l'avertissement](AVERTISSEMENT.md) : absence de garantie, responsabilité de l'utilisateur, données personnelles et obligations de la licence.
