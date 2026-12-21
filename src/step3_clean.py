"""Step 3: clean the raw tables into data/clean/.

- reads data/raw, never edits it
- one grain per table (race_results = one row per driver per race)
- team comes from the row's own race, since drivers change teams
- bad laps are flagged, not deleted
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW, CLEAN = ROOT / "data" / "raw", ROOT / "data" / "clean"
CLEAN.mkdir(exist_ok=True)
rd = lambda n: pd.read_csv(RAW / f"{n}.csv", low_memory=False)
cal = pd.read_csv(ROOT / "data" / "calendar.csv")

TEAM_MAP = {"Alpine": "alpine", "Aston Martin": "aston_martin", "Audi": "audi", "Cadillac": "cadillac",
            "Ferrari": "ferrari", "Haas F1 Team": "haas", "McLaren": "mclaren", "Mercedes": "mercedes",
            "Racing Bulls": "rb", "Red Bull Racing": "red_bull", "Williams": "williams"}
TEAM_NAME = {v: k for k, v in TEAM_MAP.items()}


def to_seconds(s):
    """'1:23.456' -> 83.456 ; '1:27:36.635' -> 5256.635 ; blank -> NaN"""
    if pd.isna(s) or str(s).strip() == "":
        return np.nan
    parts = str(s).replace("+", "").replace("s", "").split(":")
    try:
        return sum(float(p) * 60 ** i for i, p in enumerate(reversed(parts)))
    except ValueError:
        return np.nan


# races
races = cal[["round", "race_name", "circuit_id", "country", "race_date", "meeting_key"]].copy()
races["has_sprint"] = cal["sprint_key"].notna()
races.to_csv(CLEAN / "races.csv", index=False)

# race results
res = rd("jolpica_results")
res["finish_pos"] = pd.to_numeric(res["position"], errors="coerce")
res["grid"] = pd.to_numeric(res["grid"], errors="coerce")
res["pit_lane_start"] = res["grid"] == 0          # Jolpica uses 0 for a pit lane start
res["dns"] = res["status"].eq("Did not start")
res["dnf_jolpica"] = res["position_text"].eq("R")  # 'R' only marks cars not classified
# OpenF1 flags every retirement, including cars classified because they covered 90% of the distance.
# It matches published DNF tallies, so it is the column we call dnf.
of1 = rd("openf1_session_result")
of1 = of1[of1.session_name == "Race"][["round", "driver_number", "dnf"]].rename(columns={"dnf": "dnf_openf1"})
res = res.merge(of1, on=["round", "driver_number"], how="left")
assert res["dnf_openf1"].notna().all()
res["dnf"] = res["dnf_openf1"].astype(bool)
res["classified"] = res["position_text"].astype(str).str.fullmatch(r"\d+")  # Jolpica gives retirees a position too, so test the text
res["points"] = pd.to_numeric(res["points"])
res["laps"] = pd.to_numeric(res["laps"])
win_ms = res[res.finish_pos == 1].set_index("round")["millis"].astype(float)
res["gap_to_winner_s"] = (res["millis"].astype(float) - res["round"].map(win_ms)) / 1000
# places gained only makes sense for a driver who started from the grid, not the pit lane
res["places_gained"] = np.where(res.pit_lane_start | res.dns, np.nan, res["grid"] - res["finish_pos"])
res["fastest_lap_s"] = res["fastest_lap_time"].map(to_seconds)
res["fastest_lap_rank"] = pd.to_numeric(res["fastest_lap_rank"], errors="coerce")
keep = ["round", "race_name", "code", "driver_number", "constructor_id", "grid", "pit_lane_start", "finish_pos",
        "classified", "dnf", "dnf_jolpica", "dns", "status", "laps", "points", "gap_to_winner_s", "fastest_lap_s", "fastest_lap_rank",
        "places_gained"]
res[keep].to_csv(CLEAN / "race_results.csv", index=False)

# qualifying
q = rd("jolpica_qualifying")
q["quali_pos"] = pd.to_numeric(q["position"], errors="coerce")
for c in ["q1", "q2", "q3"]:
    q[c + "_s"] = q[c].map(to_seconds)
q["best_s"] = q[["q1_s", "q2_s", "q3_s"]].min(axis=1)
q["reached"] = np.select([q.q3_s.notna(), q.q2_s.notna()], ["Q3", "Q2"], "Q1")
# gap = driver's best qualifying lap minus the pole lap
pole = q[q.quali_pos == 1].set_index("round")["best_s"]
q["gap_to_pole_s"] = q["best_s"] - q["round"].map(pole)
q[["round", "race_name", "code", "driver_number", "constructor_id", "quali_pos", "q1_s", "q2_s", "q3_s",
   "best_s", "reached", "gap_to_pole_s"]].to_csv(CLEAN / "qualifying_results.csv", index=False)

sp = rd("jolpica_sprint")
sp["finish_pos"] = pd.to_numeric(sp["position"], errors="coerce")
sp["grid"] = pd.to_numeric(sp["grid"], errors="coerce")
sp["points"] = pd.to_numeric(sp["points"])
sp[["round", "race_name", "code", "driver_number", "constructor_id", "grid", "finish_pos", "status", "points"]] \
    .to_csv(CLEAN / "sprint_results.csv", index=False)

# standings
ds = rd("jolpica_driver_standings")
ds["position"] = pd.to_numeric(ds["position"], errors="coerce")
ds[["round", "code", "constructor_id", "position", "points", "wins"]].to_csv(CLEAN / "driver_standings.csv", index=False)
cs = rd("jolpica_constructor_standings")
cs["position"] = pd.to_numeric(cs["position"], errors="coerce")
cs[["round", "constructor_id", "constructor_name", "position", "points", "wins"]].to_csv(CLEAN / "constructor_standings.csv", index=False)

# entries: who drove for which team in which race
dr = rd("openf1_drivers")
dr = dr[dr.session_name == "Race"][["round", "driver_number", "name_acronym", "team_name"]].drop_duplicates()
dr["constructor_id"] = dr["team_name"].map(TEAM_MAP)
assert dr["constructor_id"].notna().all(), dr[dr.constructor_id.isna()]
dr = dr.rename(columns={"name_acronym": "code"})

# neutralised periods from race control
rc = rd("openf1_race_control")
rc["date"] = pd.to_datetime(rc["date"], format="ISO8601", utc=True)
race_rc = rc[rc.session_name.isin(["Race", "Sprint"])].sort_values("date")
periods = []
for (rnd, sess), g in race_rc.groupby(["round", "session_name"]):
    start, kind = None, None
    for r in g.itertuples():
        m = str(r.message).upper()
        if m.startswith("SAFETY CAR DEPLOYED"):
            start, kind = r.date, "SC"
        elif m.startswith("VSC DEPLOYED"):
            start, kind = r.date, "VSC"
        elif start is not None and ((kind == "SC" and m.startswith("SAFETY CAR IN THIS LAP")) or (kind == "VSC" and m.startswith("VSC ENDING"))):
            periods.append({"round": rnd, "session_name": sess, "kind": kind, "start": start, "end": r.date, "lap_start": r.lap_number})
            start = None
neutral = pd.DataFrame(periods)
neutral.to_csv(CLEAN / "neutralised_periods.csv", index=False)

# laps with flags
laps = rd("openf1_laps")
laps["date_start"] = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True)
laps = laps.merge(dr[["round", "driver_number", "code", "constructor_id"]], on=["round", "driver_number"], how="left")
pit = rd("openf1_pit")
pit_in = set(zip(pit["round"], pit["session_name"], pit["driver_number"], pit["lap_number"]))  # in-lap = lap the stop was recorded on
laps["is_pit_in_lap"] = [(a, b, c, d) in pit_in for a, b, c, d in zip(laps["round"], laps.session_name, laps.driver_number, laps.lap_number)]
laps["is_pit_out_lap"] = laps["is_pit_out_lap"].fillna(False).astype(bool)
laps["lap_end"] = laps["date_start"] + pd.to_timedelta(laps["lap_duration"], unit="s")
laps["neutralised"] = False
for p in neutral.itertuples():
    m = (laps["round"] == p.round) & (laps.session_name == p.session_name) & (laps.date_start < p.end) & (laps.lap_end > p.start)
    laps.loc[m, "neutralised"] = True
race_laps = laps.session_name.isin(["Race", "Sprint"])
base_ok = race_laps & laps.lap_duration.notna() & ~laps.is_pit_in_lap & ~laps.is_pit_out_lap & ~laps.neutralised & (laps.lap_number > 1)
fastest = laps[base_ok].groupby(["round", "session_name"])["lap_duration"].transform("min")
laps["fastest_in_session"] = fastest
laps["valid_pace_lap"] = base_ok & (laps.lap_duration <= 1.07 * laps.groupby(["round", "session_name"])["lap_duration"].transform(lambda s: s[base_ok.loc[s.index]].min()))
cols = ["round", "session_name", "code", "driver_number", "constructor_id", "lap_number", "lap_duration", "duration_sector_1",
        "duration_sector_2", "duration_sector_3", "i1_speed", "i2_speed", "st_speed", "is_pit_out_lap", "is_pit_in_lap",
        "neutralised", "valid_pace_lap"]
laps[cols].to_csv(CLEAN / "laps.csv", index=False)

# pit stops and stints
pit = pit.merge(dr[["round", "driver_number", "code", "constructor_id"]], on=["round", "driver_number"], how="left")
pit[["round", "session_name", "code", "constructor_id", "lap_number", "lane_duration", "stop_duration", "pit_duration"]] \
    .to_csv(CLEAN / "pit_stops.csv", index=False)
st = rd("openf1_stints").merge(dr[["round", "driver_number", "code", "constructor_id"]], on=["round", "driver_number"], how="left")
st["stint_laps"] = st["lap_end"] - st["lap_start"] + 1
st[["round", "session_name", "code", "constructor_id", "stint_number", "compound", "lap_start", "lap_end", "stint_laps",
    "tyre_age_at_start"]].to_csv(CLEAN / "stints.csv", index=False)

# per-race context: weather and race control
wx = rd("openf1_weather")
wxs = wx[wx.session_name == "Race"].groupby("round").agg(air_temp=("air_temperature", "mean"), track_temp=("track_temperature", "mean"),
        humidity=("humidity", "mean"), wind_speed=("wind_speed", "mean"), rain_minutes=("rainfall", "sum")).reset_index()
rcs = race_rc[race_rc.session_name == "Race"]
ctx = rcs.groupby("round").agg(red_flags=("flag", lambda s: (s == "RED").sum()),
                               penalties=("message", lambda s: (s.str.upper().str.contains("PENALTY") & ~s.str.upper().str.contains("PENALTY SERVED")).sum())).reset_index()
if len(neutral):
    n = neutral[neutral.session_name == "Race"].groupby(["round", "kind"]).size().unstack(fill_value=0).reset_index()
else:
    n = pd.DataFrame({"round": []})
context = races[["round", "race_name"]].merge(wxs, on="round", how="left").merge(ctx, on="round", how="left").merge(n, on="round", how="left")
for c in ["SC", "VSC", "red_flags", "penalties"]:
    context[c] = context[c].fillna(0).astype(int) if c in context else 0
context = context.rename(columns={"SC": "safety_cars", "VSC": "virtual_safety_cars"})
context.to_csv(CLEAN / "race_context.csv", index=False)

# checks (fail loudly)
assert res.groupby("round").size().eq(22).all(), "every race should have 22 result rows"
assert (res.groupby("round")["points"].sum() >= 100).all()
# rounds 1 and 14 have fewer qualifying rows: some drivers never set a time (Jolpica omits them), so this is data, not an error
assert q.groupby("round").size().le(22).all()
print("rounds with <22 qualifying rows:", q.groupby("round").size()[lambda x: x < 22].to_dict())
print({p.stem: len(pd.read_csv(p)) for p in sorted(CLEAN.glob("*.csv"))})
print("valid pace laps per race (min/max):", laps[laps.valid_pace_lap].groupby("round").size().agg(["min", "max"]).tolist())
print("neutralised periods:", neutral.groupby(["session_name", "kind"]).size().to_dict())
