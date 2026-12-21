# F1 2026 season dataset and analysis

Race, qualifying, lap, pit and weather data for all 23 rounds of the 2026 Formula 1 season, plus an EDA notebook.

## How to get the data
The data files are not in this repo. Run the scripts and they fetch it from the two APIs (takes a while, the scripts are safe to re-run):

```
cd src
python step1_calendar.py
python step2_fetch_raw.py
python step3_clean.py
```

Then open `notebooks/season_2026_eda.ipynb`.

## Layout
- `src/` the three scripts above, plus `common.py`.
- `data/raw/` tables exactly as fetched (created by step 2). Never edited.
- `data/clean/` cleaned tables (created by step 3): races, race_results, qualifying_results, sprint_results, standings, laps, pit_stops, stints, neutralised_periods, race_context
- `notebooks/season_2026_eda.ipynb` the analysis, `charts/` the saved figures

## Cleaning rules
- Team is taken from each race row, because drivers change teams.
- Bad laps are flagged, not deleted. `valid_pace_lap` excludes laps with no time, pit in/out laps, safety car and VSC laps, lap 1, and laps over 107% of the race's fastest valid lap.
- The two cancelled weekends (Bahrain, Saudi Arabia) are excluded.

## Sources and licence
Data from the [OpenF1 API](https://openf1.org) and the [Jolpica F1 API](https://github.com/jolpica/jolpica-f1). Both sources state CC BY-NC-SA 4.0 and non-commercial use (OpenF1 site, Jolpica TERMS.md, read 2026-12-21). The data is not redistributed here. If you fetch it with these scripts, keep to those terms and credit OpenF1 and Jolpica. This is an unofficial project and is not associated with Formula 1 or the FIA.
