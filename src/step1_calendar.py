"""Step 1: race calendar, one row per weekend.

Jolpica gives round, race name and circuit. OpenF1 gives the session keys its other
endpoints need. The two are joined on the race date.
"""
import pandas as pd

from common import get_json

YEAR = 2026

# Jolpica schedule
sched = get_json(f"https://api.jolpi.ca/ergast/f1/{YEAR}/races.json", {"limit": 100})
rows = []
for r in sched["MRData"]["RaceTable"]["Races"]:
    rows.append({
        "round": int(r["round"]),
        "race_name": r["raceName"],
        "circuit_id": r["Circuit"]["circuitId"],
        "country": r["Circuit"]["Location"]["country"],
        "race_date": r["date"],
    })
races = pd.DataFrame(rows)

# OpenF1 sessions, one row per weekend
sess = pd.DataFrame(get_json("https://api.openf1.org/v1/sessions", {"year": YEAR}))
sess["date"] = sess["date_start"].str[:10]
# race date is the join key back to Jolpica
race_sess = sess[sess["session_name"] == "Race"][["meeting_key", "date"]]
race_sess = race_sess.rename(columns={"date": "race_date"})

# one column per session type
wide = (sess.assign(col=sess["session_name"].str.lower().str.replace(" ", "_") + "_key")
            .pivot(index="meeting_key", columns="col", values="session_key")
            .reset_index())

cal = races.merge(race_sess, on="race_date", how="left").merge(wide, on="meeting_key", how="left")
cal = cal.sort_values("round").reset_index(drop=True)

# checks
assert cal["round"].is_unique, "duplicate rounds"
assert cal["race_key"].notna().all(), f"rounds with no OpenF1 race session: {cal[cal.race_key.isna()]['race_name'].tolist()}"
print(f"{len(cal)} races, rounds {cal['round'].min()} to {cal['round'].max()}")

cal.to_csv("../data/calendar.csv", index=False)
print(cal[["round", "race_name", "race_date", "race_key", "qualifying_key"]].to_string(index=False))
