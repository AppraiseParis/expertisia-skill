# Reproduire le rapport d'un professionnel

L'utilisateur vous confie un rapport qu'il a déjà rendu (PDF ou Word). Le but : que les
prochains rapports aient la même trame, les mêmes intitulés, les mêmes textes fixes et les
mêmes réserves. Les chiffres, eux, viendront toujours du calcul.

## Ce que vous en tirez

`~/.config/immo-skills/mon-modele-expertisia.yaml` porte la structure (hors du dossier du
skill, qu'une mise à jour remplace), sur le patron de `modeles/modele-defaut.yaml` :

- `sections` : une entrée par rubrique du rapport source, dans son ordre. Rattachez chacune à
  l'`id` de rubrique calculée qui lui correspond (liste en tête du modèle par défaut) et
  reprenez son intitulé exact dans `titre`.
- Une rubrique du rapport source qui n'a pas d'équivalent calculé (présentation du cabinet,
  méthodologie générale, définitions) devient une entrée avec un `id` nouveau et son texte
  dans `fixe`.
- `texte_avant` / `texte_apres` : les paragraphes types qui reviennent d'un rapport à l'autre.
- `reserves` : recopiez **mot pour mot** les réserves légales et techniques du professionnel
  dans une entrée `{id: reserves, titre: "…", fixe: [ … ]}`. Ne reformulez pas, ne résumez
  pas : c'est sa responsabilité qui est engagée. Les réserves que le calcul ajoute selon le
  dossier (pas de visite, rayon élargi, finalité fiscale…) s'ajoutent à la suite.
- `pied_de_page`, `numerotation`, `couverture.titre` : comme dans l'original.
- Une rubrique calculée que le professionnel ne veut pas voir : `masquer: true`.

L'identité (nom, adresse, numéros, assurance, logo, couleurs, signataire) va dans le profil
enregistré `~/.config/immo-skills/marque.yaml`, voir `references/profil.md`. Relevez les couleurs
sur le document (titres, bandeaux) et demandez le logo en image séparée si vous ne pouvez pas
l'extraire proprement. Pour une identité propre à un client ou à une enseigne, écrivez plutôt un
fichier à part et passez-le avec `--marque`.

## Ce que vous ne reprenez pas

- Les données du dossier source (adresse, nom du client, valeurs, comparables) : elles ne
  doivent jamais réapparaître dans un autre rapport.
- Une mise en page que le moteur ne sait pas produire (colonnes multiples, encadrés
  décoratifs) : rapprochez-vous-en et dites ce qui diffère.

## Vérifier

Produisez un rapport sur le dossier d'exemple avec le nouveau modèle, montrez-le à
l'utilisateur à côté de son original, et corrigez jusqu'à ce qu'il valide. Listez ce qui n'a
pas pu être reproduit.
