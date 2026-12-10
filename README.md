# Efekt tiltu v League of Legends

Semestrální práce DBM2. Zkoumá, zda série proher zhoršuje individuální výkon a šanci
na výhru v další ranked hře (Ranked Solo/Duo, data z Riot Games API).

## Struktura

```
├── data/
│   ├── raw/          # surové JSONy z API (obsahují PUUID → necommitují se)
│   ├── interim/      # zploštělá tabulka hráč × hra (před anonymizací, neverzuje se) + cleaning_report.json
│   └── processed/    # anonymizovaný dataset + featury (verzováno)
├── notebooks/
│   ├── 01_eda.ipynb                 # explorace, volba prahu session, normalizace výkonu
│   ├── 02_hypothesis_tests.ipynb    # H1–H3 + selection bias
│   ├── 03_models.ipynb              # predikce z pre-game featur, profily hráčů, clustering
│   └── 04_method_validation.ipynb   # simulace: kalibrace a síla testů
├── src/tilt/
│   ├── config.py      # cesty, API routing, parametry
│   ├── riot_api.py    # API klient s rate limitingem
│   ├── collect.py     # 1. stažení dat
│   ├── preprocess.py  # 2. zploštění + čištění
│   ├── anonymize.py   # 3. hashování identifikátorů
│   ├── features.py    # 4. lag atributy, sessions, z-score výkonu
│   ├── stats_tests.py # testy: sdružené, párové přes hráče, permutační, bootstrap CI, regrese
│   ├── models.py      # prediktivní modely (GroupKFold podle hráče)
│   ├── profiles.py    # profily hráčů, reliabilita, clustering
│   ├── simulate.py    # syntetická data se známým efektem (validace metodiky)
│   ├── plotting.py    # jednotný styl grafů
│   └── run_all.py     # pipeline + spuštění všech notebooků
├── reports/figures/   # grafy (generují notebooky)
├── docs/dokumentace.md
└── presentation/
```

## Spuštění

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env            # doplnit RIOT_API_KEY

$env:PYTHONPATH = "src"
python -m tilt.collect            # 120 hráčů × 80 her ≈ 3,2 h (dev key rate limit), lze přerušit a navázat
python -m tilt.preprocess         # JSON -> tabulka hráč × hra, čištění (report v data/interim/cleaning_report.json)
python -m tilt.anonymize          # hashování PUUID / matchId
python -m tilt.features           # lag atributy, sessions, z-score výkonu

python -m jupyter lab             # notebooky 01 → 04

# nebo vše po stažení dat najednou (pipeline + notebooky s uloženými výstupy, ~25 min):
python -m tilt.run_all
```

Pro reprodukci analýzy bez API klíče stačí pseudonymizovaný dataset v `data/processed/`
(notebooky čtou `features.parquet`, 02 pro citlivostní analýzu i `games_anon.parquet`,
01_eda navíc `data/interim/cleaning_report.json`). Surová data z API (`data/raw/`) obsahují
skutečná PUUID, proto nejsou součástí repozitáře:

```powershell
$env:PYTHONPATH = "src"
python -m tilt.run_all --skip-pipeline   # jen notebooky 01 → 04 nad data/processed/
```

## Zdroj dat

Riot Games API (LEAGUE-V4, MATCH-V5), Development API key, server EUNE, tier Emerald I–IV.
Data jsou použita v souladu s [Riot Developer Policies](https://developer.riotgames.com/policies/general);
identifikátory hráčů a zápasů jsou nahrazeny solenými SHA-256 hashi (sůl není součástí repozitáře).
