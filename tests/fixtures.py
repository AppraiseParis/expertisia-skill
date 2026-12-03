"""Ventes DVF FICTIVES pour les tests (aucune donnée réelle) : même format que geo-dvf."""
import csv
import random

COLS = ("id_mutation,date_mutation,numero_disposition,nature_mutation,valeur_fonciere,adresse_numero,adresse_suffixe,"
        "adresse_nom_voie,adresse_code_voie,code_postal,code_commune,nom_commune,code_departement,ancien_code_commune,"
        "ancien_nom_commune,id_parcelle,ancien_id_parcelle,numero_volume,lot1_numero,lot1_surface_carrez,lot2_numero,"
        "lot2_surface_carrez,lot3_numero,lot3_surface_carrez,lot4_numero,lot4_surface_carrez,lot5_numero,"
        "lot5_surface_carrez,nombre_lots,code_type_local,type_local,surface_reelle_bati,nombre_pieces_principales,"
        "code_nature_culture,nature_culture,code_nature_culture_speciale,nature_culture_speciale,surface_terrain,"
        "longitude,latitude").split(",")
LAT, LON = 48.8600, 2.3700


def ligne(mid, date, prix, type_local, surface, pieces, lat, lon, parcelle="P1", lot="1"):
    d = {c: "" for c in COLS}
    d.update(id_mutation=mid, date_mutation=date, numero_disposition="000001", nature_mutation="Vente",
             valeur_fonciere=str(prix), adresse_numero="1", adresse_nom_voie="RUE DE TEST", code_postal="75011",
             code_commune="75111", nom_commune="Paris 11e Arrondissement", code_departement="75",
             id_parcelle=parcelle, lot1_numero=lot, type_local=type_local,
             code_type_local={"Appartement": "2", "Maison": "1", "Dépendance": "3"}[type_local],
             surface_reelle_bati=str(surface) if surface else "", nombre_pieces_principales=str(pieces),
             longitude=f"{lon:.6f}", latitude=f"{lat:.6f}")
    return d


def fabriquer(chemin, n=40, graine=7):
    rnd = random.Random(graine)
    lignes = []
    for i in range(n):
        an = 2022 + i % 4
        s = rnd.randint(50, 75)
        pm2 = 10000 * (1 - 0.027) ** (an - 2022) * rnd.uniform(0.9, 1.1)
        lat, lon = LAT + rnd.uniform(-0.002, 0.002), LON + rnd.uniform(-0.002, 0.002)
        lignes.append(ligne(f"M{i}", f"{an}-0{1 + i % 9}-15", round(s * pm2), "Appartement", s, 3, lat, lon, f"P{i}"))
        if i % 3 == 0:  # même vente : une cave sur la même mutation
            lignes.append(ligne(f"M{i}", f"{an}-0{1 + i % 9}-15", round(s * pm2), "Dépendance", None, 0, lat, lon, f"P{i}", "99"))
    # vente de deux logements d'un seul prix : doit être écartée
    lignes.append(ligne("MULTI", "2024-05-01", 900000, "Appartement", 60, 3, LAT, LON, "PX", "1"))
    lignes.append(ligne("MULTI", "2024-05-01", 900000, "Appartement", 55, 2, LAT, LON, "PX", "2"))
    # prix anormalement bas : doit être écarté et listé
    lignes.append(ligne("BAS", "2024-06-01", 60000, "Appartement", 60, 3, LAT, LON, "PB"))
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(lignes)
    return chemin
