"""Step 2: download the 2026 season and save raw tables to data/raw/.

Rows are saved as the APIs returned them, plus round and session_key for joining.
Nothing is cleaned here.
"""
from pathlib import Path

import pandas as pd

from common import get_json

YEAR = 2026
OUT = Path(__file__).resolve().parent.parent / "data" / "raw"
OUT.mkdir(parents=True, exist_ok=True)
cal = pd.read_csv(OUT.parent / "calendar.csv")
JOLPICA = f"https://api.jolpi.ca/ergast/f1/{YEAR}"
OPENF1 = "https://api.openf1.org/v1"


def save(name, rows):
    df = pd.DataFrame(rows)
    df.to_csv(OUT / f"{name}.csv", index=False)
    print(f"saved {name}: {len(df)} rows", flush=True)


def jolpica_pages(path, key):
    """Jolpica returns at most 100 rows per call, so page with an offset."""
    rows, offset = [], 0
    while True:
        d = get_json(f"{JOLPICA}/{path}.json", {"limit": 100, "offset": offset})["MRData"]
        table = d[key + "Table"][key + "s"]
        rows += table
        offset += 100
        if offset >= int(d["total"]):
            return rows


# ---------------------------------------------------------------- Jolpica
def flatten_results(races, result_key):
    """One race has a list of results; flip it to one row per driver with the race round attached."""
    out = []
    for race in races:
        for res in race[result_key]:
            out.append({
                "round": int(race["round"]), "race_name": race["raceName"],
                "driver_id": res["Driver"]["driverId"], "code": res["Driver"].get("code"),
                "driver_number": res.get("number"), "constructor_id": res["Constructor"]["constructorId"],
                "position": res.get("position"), "position_text": res.get("positionText"),
                "grid": res.get("grid"), "laps": res.get("laps"), "status": res.get("status"),
                "points": res.get("points"), "time": res.get("Time", {}).get("time"),
                "millis": res.get("Time", {}).get("millis"),
                "fastest_lap_rank": res.get("FastestLap", {}).get("rank"),
                "fastest_lap_time": res.get("FastestLap", {}).get("Time", {}).get("time"),
                "q1": res.get("Q1"), "q2": res.get("Q2"), "q3": res.get("Q3"),
            })
    return out


save("jolpica_results", flatten_results(jolpica_pages("results", "Race"), "Results"))
save("jolpica_qualifying", flatten_results(jolpica_pages("qualifying", "Race"), "QualifyingResults"))
try:
    save("jolpica_sprint", flatten_results(jolpica_pages("sprint", "Race"), "SprintResults"))
except KeyError:
    print("no sprint table")

# standings are per round, so ask once per round
ds, cs = [], []
for rnd in cal["round"]:
    for s in get_json(f"{JOLPICA}/{rnd}/driverStandings.json")["MRData"]["StandingsTable"]["StandingsLists"]:
        for x in s["DriverStandings"]:
            ds.append({"round": rnd, "driver_id": x["Driver"]["driverId"], "code": x["Driver"].get("code"),
                       "position": x.get("position"), "position_text": x.get("positionText"),
                       "points": x.get("points"), "wins": x.get("wins"),
                       "constructor_id": x["Constructors"][-1]["constructorId"]})
    for s in get_json(f"{JOLPICA}/{rnd}/constructorStandings.json")["MRData"]["StandingsTable"]["StandingsLists"]:
        for x in s["ConstructorStandings"]:
            cs.append({"round": rnd, "constructor_id": x["Constructor"]["constructorId"],
                       "constructor_name": x["Constructor"]["name"], "position": x.get("position"),
                       "position_text": x.get("positionText"), "points": x.get("points"), "wins": x.get("wins")})
save("jolpica_driver_standings", ds)
save("jolpica_constructor_standings", cs)

# ---------------------------------------------------------------- OpenF1
sessions = get_json(f"{OPENF1}/sessions", {"year": YEAR})
save("openf1_sessions", sessions)
by_key = {s["session_key"]: s for s in sessions}
round_of_meeting = dict(zip(cal["meeting_key"], cal["round"]))

# which endpoints make sense for which kind of session
RACE_LIKE = ["session_result", "drivers", "laps", "stints", "pit", "position", "weather", "race_control"]
QUALI_LIKE = ["session_result", "drivers", "laps", "weather", "race_control"]
WANTED = {"Race": RACE_LIKE, "Sprint": RACE_LIKE, "Qualifying": QUALI_LIKE, "Sprint Qualifying": QUALI_LIKE}

tables = {}
for s in sorted(sessions, key=lambda s: s["date_start"]):
    endpoints = WANTED.get(s["session_name"])
    if not endpoints or s["meeting_key"] not in round_of_meeting:
        continue
    rnd = round_of_meeting[s["meeting_key"]]
    for ep in endpoints:
        rows = get_json(f"{OPENF1}/{ep}", {"session_key": s["session_key"]})
        for r in rows:
            r["round"] = rnd
            r["session_name"] = s["session_name"]
            r["session_key"] = s["session_key"]
        tables.setdefault(ep, []).extend(rows)
    print(f"round {rnd} {s['session_name']} done", flush=True)

for ep, rows in tables.items():
    save(f"openf1_{ep}", rows)
print("ALL DONE")
