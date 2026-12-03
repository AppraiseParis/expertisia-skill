# Expertisia (skill)

Expertise en valeur vénale d'un appartement ou d'une maison, à faire tourner dans Claude, ChatGPT ou en ligne de commande. Il s'adresse aux notaires, aux fiscalistes et aux experts qui savent régler un barème et signent leurs rapports.

L'utilisateur dépose ses pièces : titre, certificat de surface, DPE, diagnostics, bail, PV d'assemblée générale. Le skill relève ce qui y est écrit, avec la page et la citation de chaque information. Il pose ensuite les questions qui manquent et cherche les ventes comparables dans DVF (DGFiP). Le calcul applique le barème de plus-values et moins-values, puis les décotes saisies par l'expert, la capitalisation si le bien est loué et le barème de l'article 669 du CGI en cas de démembrement. Il en sort un rapport PDF ou Excel sur la trame du cabinet.

Le rapport suit la trame d'une expertise complète : synthèse, mission, pièces communiquées, désignation, situation et environnement (plan, urbanisme, risques), situation locative, marché local, méthodes, ajustements et décotes, synthèse pondérée des méthodes, appréciation, conclusion, réserves, certification. En annexe : les extraits justificatifs, la traçabilité des informations lues et les ventes de comparaison avec leur carte.

Chaque information lue dans une pièce est montrée en annexe sous forme de vignette : la zone de la page d'où elle vient, surlignée, avec le nom de la pièce et la page. Dans un PDF qui a une couche texte, la citation est retrouvée sur la page ; c'est la page retrouvée qui fait foi. Pour une photo ou un scan, le lecteur indique la zone et la vignette l'encadre.

Les cartes sont dessinées sur le Plan IGN de la Géoplateforme, l'urbanisme vient du Géoportail de l'urbanisme et les risques de Géorisques. Ces trois services publics s'interrogent sans inscription ni clé.

Le modèle de langage ne donne jamais de valeur. Les nombres sortent de `scripts/expertise.py`, et le même dossier donne toujours la même valeur.

## Ce qui est dans le dossier

| Fichier | Rôle |
|---|---|
| `SKILL.md` | le déroulé que suit l'assistant |
| `bareme/bareme.yaml` | coefficients par critère (état, étage, ascenseur, vue, vis-à-vis, rue ou cour, DPE national et régional), annexes pondérées, forfaits, taux de capitalisation |
| `bareme/decotes.yaml` | curseurs de l'expert (bruit, luminosité, plan, standing, copropriété, risques), plafonds par famille, non-cumul, poids des méthodes par profil (libre, loué au marché, sous le marché) |
| `bareme/demembrement.yaml` | barème fiscal de l'usufruit (CGI art. 669) |
| `bareme/normes.yaml` | définitions, mentions de conformité et réserves selon le référentiel (Charte de l'expertise, RICS, TEGoVA, USPAP) |
| `modeles/` | trame du rapport et identité du cabinet |
| `references/` | champs à lire dans les pièces, reproduction d'un modèle de rapport, envoi par e-mail |
| `exemples/dossier-exemple.json` | un dossier complet pour essayer |

## Le barème

Chaque option du barème a une valeur par défaut, une plage dans laquelle l'expert peut l'ajuster, une justification et une source. Exemple :

```yaml
vue:
  options:
    degagee: {coef: 1.05, plage: [1.02, 1.10], justification: "Vue lointaine sans obstacle proche.", source: "Barème d'experts"}
```

Un coefficient sorti de sa plage est refusé s'il n'est pas justifié par écrit. Une décote non nulle aussi. Pour adapter le barème à votre cabinet, écrivez `bareme/mon-bareme.yaml` avec les seuls critères qui changent : il est fusionné par-dessus le barème livré.

## La pondération des méthodes

La comparaison directe est la méthode principale. La capitalisation du revenu est calculée dès qu'un loyer est connu. Pour une maison, la méthode sol + construction l'est aussi quand l'expert donne le prix du terrain, le coût de construction et la vétusté. Les poids dépendent de l'occupation (`bareme/decotes.yaml`) : un bien libre s'évalue par la comparaison seule, parce que capitaliser un loyer qu'il ne perçoit pas donnerait une valeur occupée. Un bien loué mêle les deux méthodes, et le revenu pèse davantage quand le loyer est sous le marché. Une méthode à 0 % reste au rapport comme contrôle, avec son écart à la comparaison. L'expert peut imposer ses propres poids (`"ponderation": {"comparaison": 3, "capitalisation": 1, "justification": "…"}`), avec une phrase qui les justifie. Pour un appartement, un contrôle par la pièce principale donne une seconde lecture, qui n'entre pas dans la valeur.

## Reproduire votre rapport

Donnez au skill un rapport que vous avez déjà rendu. Il en tire deux fichiers : `modeles/mon-modele.yaml` (rubriques et leur ordre, intitulés, textes fixes, réserves recopiées mot pour mot) et `modeles/ma-marque.yaml` (coordonnées, logo, couleurs, signataire). Les rapports suivants reprennent cette trame. La méthode est décrite dans `references/reproduire-un-modele.md`.

## Installer le skill

Le dossier `expertisia/` est le skill : un fichier `SKILL.md`, des scripts Python et des fichiers YAML. Il s'installe tel quel.

Dans Claude (application web ou de bureau) : compressez le dossier `expertisia/` en `.zip` (ou lancez `bash outils/empaqueter.sh`, qui produit `dist/expertisia.zip`), puis ajoutez-le dans Réglages, Capacités, Skills.

Dans Claude Code : copiez le dossier dans `~/.claude/skills/` (pour tous vos projets) ou dans `.claude/skills/` d'un projet.

Dans ChatGPT : le format `SKILL.md` est le même, importez le même `.zip`.

Les ventes DVF ne sont jamais téléchargées. Le script interroge l'API de data.gouv.fr et ne demande que les ventes du secteur du bien, année par année. Quand l'environnement d'exécution n'a pas accès à internet (c'est le cas de ChatGPT), l'assistant passe par le serveur MCP public de data.gouv.fr (`https://mcp.data.gouv.fr/mcp`), à ajouter comme connecteur. La marche à suivre est dans `expertisia/references/dvf.md`.

En ligne de commande, sans assistant :

```bash
cd expertisia
pip install -r requirements.txt
python scripts/expertise.py exemples/dossier-exemple.json --sortie sortie/
cd scripts && python -m immo_commun.rapport ../sortie/rapport.json \
    --modele ../modeles/modele-defaut.yaml --marque ../modeles/marque-exemple.yaml --pdf ../sortie/rapport.pdf
```

La lecture automatique des pièces en ligne de commande demande une clé d'API compatible OpenAI, facultative : `IMMO_LLM_API_KEY`, et si besoin `IMMO_LLM_URL` et `IMMO_LLM_MODELE`. Le modèle par défaut est celui des applications d'origine. Dans Claude ou ChatGPT, aucune clé n'est nécessaire : le modèle de votre abonnement lit les pièces.

## Limites

Cette version traite les logements. Commerces, bureaux, terrains, immeubles entiers, biens ruraux et viager occupé n'y sont pas. La méthode reprend celle de l'outil Expertisia en la simplifiant : elle ne donne pas la même valeur à l'euro près. DVF ne couvre ni l'Alsace-Moselle ni Mayotte.

## Le socle commun

`expertisia/scripts/immo_commun/` est partagé par les trois skills (Renta, AVM, Expertisia) et recopié à l'identique dans chacun pour qu'ils s'installent seuls. Il contient l'interrogation des ventes DVF, le géocodage, le chargement du barème YAML, la consigne de lecture des pièces, l'export PDF et Excel et l'envoi par e-mail. Sa version est dans `immo_commun/VERSION`. Une correction faite ici doit être reportée dans les deux autres dépôts.

## Tests

```bash
IMMO_SCRIPTS=expertisia/scripts python -m unittest discover -s tests
```

Les tests tournent sur des ventes fictives et sans réseau. Ils passent aussi à chaque push (GitHub Actions).

## Licence

MIT, voir `LICENSE`.
