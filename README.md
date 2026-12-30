<p align="center"><img src="docs/banniere.png" alt="Expertisia : pour les experts, notaires et fiscalistes" width="100%"></p>

# Expertisia

**Quelle est la valeur vénale de ce bien ?** Joignez les pièces du dossier : Expertisia les lit, calcule la valeur avec les méthodes de la Charte de l'expertise et rédige un rapport justifié, en PDF et en Excel.

Pour les experts immobiliers, les notaires et les fiscalistes.

[Installer](#installer) · [Première demande](#première-demande) · [Guide complet](docs/guide.md) · [Avertissement](AVERTISSEMENT.md)

## Le rapport en images

<p align="center"><a href="docs/captures/environnement.jpg"><img src="docs/captures/environnement.jpg" alt="Plan de situation avec les ventes comparables, risques, urbanisme et bruit" width="720"></a></p>

**La situation** : le bien et les ventes retenues sur le Plan IGN, les risques, l'urbanisme, le bruit.

<table>
<tr>
<td width="50%" valign="top"><a href="docs/captures/ajustements.png"><img src="docs/captures/ajustements.png" alt="Tableau des ajustements : facteur, pourcentage, impact en euros, justification" width="100%"></a><br><br><b>Les ajustements</b> : chaque curseur, son effet en euros et sa justification.</td>
<td width="50%" valign="top"><a href="docs/captures/extraits.png"><img src="docs/captures/extraits.png" alt="Extrait d'une pièce avec la surface surlignée" width="100%"></a><br><br><b>Les extraits</b> : la surface retenue, surlignée dans la pièce d'où elle vient.</td>
</tr>
</table>

<sub>Rapport du dossier d'exemple expertisia/exemples/dossier-exemple.json : bien et certificat de surface fictifs, ventes et données publiques réelles. Cliquez pour agrandir.</sub>

## Ce qu'il fait

- **Lit les pièces** (titre, diagnostics, bail, PV d'assemblée, plans) et cite la page de chaque information.
- **Trouve les ventes comparables** dans DVF. L'expert décoche ou recoche chaque vente.
- **Applique les méthodes** : comparaison, capitalisation, coût de remplacement, compte à rebours, flux actualisés.
- **Justifie chaque décote.** L'expert règle les curseurs et la pondération des méthodes.
- **Traite les droits démembrés** : usufruit, nue-propriété, viager, indivision.

**Biens couverts.** Onze types : appartement, maison, immeuble de rapport, terrain, commerce, bureaux, hôtel, exploitation (EHPAD, clinique), bien d'exception, bien rural, viager. [Méthodes par type](docs/guide.md#biens-couverts).

**Le rôle de l'IA.** L'assistant ne propose jamais ni valeur, ni loyer, ni taux : il lit les pièces et rédige. La valeur vient du moteur de l'application Expertisia, et le même dossier donne toujours la même valeur.

## Installer

**Comme plugin**, pour rester à jour sans réinstaller. À faire une seule fois :

- **Claude (web, bureau, Cowork)** : ouvrez [la page des plugins](https://claude.ai/customize/plugins), Add, Add marketplace, saisissez `AppraiseParis/immo-skills`, puis ajoutez expertisia. Activez « Sync automatically » si l'option vous est proposée ; sinon, « Check for updates » récupère la dernière version.
- **Claude Code** : les deux commandes ci-dessous, puis `/plugin`, onglet Marketplaces, immo-skills, et activez la mise à jour automatique (elle est coupée par défaut).

```
/plugin marketplace add AppraiseParis/immo-skills
/plugin install expertisia@immo-skills
```

<details>
<summary><b>En une ligne de commande</b> (macOS, Linux, Windows)</summary>

Sous macOS et Linux. Si Claude Code est présent, la commande installe le plugin et active sa mise à jour automatique ; sinon, elle copie le skill dans `~/.claude/skills/` :

```bash
curl -fsSL https://raw.githubusercontent.com/AppraiseParis/immo-skills/main/installer.sh | bash -s -- expertisia
```

Sans `-s -- expertisia`, la commande installe les trois skills (renta, avm, expertisia).

Sous Windows, dans PowerShell :

```powershell
$env:IMMO_SKILLS="expertisia"; irm https://raw.githubusercontent.com/AppraiseParis/immo-skills/main/installer.ps1 | iex
```

Aucun compte GitHub n'est nécessaire. Un skill copié se met à jour en relançant la commande. Gardez une seule méthode par ordinateur, pour ne pas avoir le skill en double.

</details>

<details>
<summary><b>Par le zip, pour ChatGPT</b> ou Claude sans plugin</summary>

Le zip ne se met pas à jour seul, il faut réimporter chaque version. Téléchargez `expertisia.zip` dans la dernière [release](https://github.com/AppraiseParis/expertisia-skill/releases), ou produisez-le avec `bash outils/empaqueter.sh`, puis ajoutez-le dans Réglages, Capacités, Skills. ChatGPT lit le même format et importe le même `.zip`. ChatGPT n'a pas d'accès à internet pour les scripts : ajoutez-y le connecteur public de data.gouv.fr (`https://mcp.data.gouv.fr/mcp`) pour les ventes DVF (voir `expertisia/references/dvf.md`).

</details>

## Première demande

> Expertise en valeur vénale pour une succession, date de valeur au 15 octobre 2026, d'un appartement de 62 m² au 10 rue Oberkampf à Paris 11e. Je joins le titre, le certificat Carrez et le DPE. Visite faite le 12 octobre.

1. L'assistant précise la mission : finalité, date de valeur, référentiel, visite.
2. Il montre ce qu'il a relevé dans les pièces et pose les questions qui restent.
3. Vous réglez un curseur, une pondération ou une vente, il relance le calcul.
4. Vous récupérez le rapport. L'envoi par e-mail attend votre accord.

Au premier rapport, l'assistant vous propose d'ajouter votre nom, votre logo et vos couleurs. Ce profil sert aux trois skills.

## Aller plus loin

- [Tout ce que fait le skill](docs/guide.md#ce-que-fait-le-skill)
- [Biens couverts et méthodes](docs/guide.md#biens-couverts)
- [Les curseurs de décote](docs/guide.md#les-curseurs-de-décote)
- [Personnaliser le rapport (logo, couleurs, rubriques)](docs/guide.md#personnaliser-le-rapport)
- [Ligne de commande et données DVF](docs/guide.md#ligne-de-commande-et-données-dvf)
- [Limites](docs/guide.md#limites)

## Les trois skills

| Skill | Pour qui | Ce qu'il fait |
|---|---|---|
| [Renta](https://github.com/AppraiseParis/renta-skill) | particuliers investisseurs | rentabilité locative, impôt, revente |
| [AVM](https://github.com/AppraiseParis/avm-skill) | agents et mandataires | avis de valeur, appartement ou maison |
| [Expertisia](https://github.com/AppraiseParis/expertisia-skill) | experts, notaires, fiscalistes | expertise en valeur vénale |

Le [tableau comparatif](https://github.com/AppraiseParis/immo-skills#ce-que-fait-chaque-skill) et l'installation des trois d'un coup sont dans [immo-skills](https://github.com/AppraiseParis/immo-skills).

## Auteur et licence

Anthony Aouate, expert immobilier, cabinet [Appraise Paris](https://www.appraiseparis.com). Pour le joindre, passez par le formulaire de contact du site.

AGPL-3.0, voir `LICENSE`. Lisez aussi [l'avertissement](AVERTISSEMENT.md) : absence de garantie, responsabilité de l'utilisateur, données personnelles et obligations de la licence.
