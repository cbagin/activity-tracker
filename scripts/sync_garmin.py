"""
Pulls recent Garmin activities and merges them into data/entries.json.

Confirmed against Garmin's Personal API docs (personal-faq page) and the
Garmin Connect Personal API page, both dated October 2026:
  https://developer.garmin.com/gc-developer-program/personal/personal-faq/
  https://developer.garmin.com/gc-developer-program/personal/personal-api/

Two things that are easy to get wrong here, called out because they'd break
a naive implementation:
  1. The token request uses "Authorization: ApiKey <key>", not "Bearer".
  2. The token endpoint returns the token as plain text (it starts with
     "eyJ..."), NOT as JSON -- do not call .json() on that response.
Only the activity *data* calls use "Authorization: Bearer <token>".
"""

import json
import os
import sys
from datetime import datetime, timezone
import requests

DATA_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "entries.json")

TOKEN_ENDPOINT = "https://personal.connectapi.garmin.com/personalapitoken-service/personal-api/personal-api-key/token"
ACTIVITIES_ENDPOINT = "https://personal.connectapi.garmin.com/activitylist-service/activities/search/activities"

# Aliases: Garmin sometimes has multiple internal names for one real sport
# (or an oddly-versioned one, like tennis_v2). List those here to merge them
# onto the sport id you actually use. Anything Garmin sends that ISN'T
# listed here is NOT dropped -- it becomes its own new sport automatically,
# using a cleaned-up version of Garmin's name (see prettify() on the site
# side). Add to this list over time as you spot more aliases worth merging.
SPORT_ALIASES = {
    "running": "run",
    "trail_running": "run",
    "treadmill_running": "run",
    "cycling": "bike",
    "mountain_biking": "bike",
    "road_biking": "bike",
    "indoor_cycling": "bike",
    "swimming": "swim",
    "lap_swimming": "swim",
    "open_water_swimming": "swim",
    "beach_volleyball": "volleyball",
    "tennis_v2": "tennis",
    "strength_training": "weightlifting",
    "indoor_cardio": "weightlifting",
    "hiking": "hike",
    "resort_skiing_snowboarding_ws": "ski",
    "resort_skiing": "ski",
    "skate_skiing_ws": "ski",
    "backcountry_skiing": "ski",
    "cross_country_skiing": "ski",
    "stop_watch": "other",
}


def get_access_token(personal_key: str) -> str:
    """Exchange the long-lived personal key for a 24h access token.
    The response body IS the token, as plain text -- not JSON."""
    resp = requests.post(
        TOKEN_ENDPOINT,
        headers={"Authorization": f"ApiKey {personal_key}"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.text.strip()


def fetch_recent_activities(access_token: str, page_size: int = 50, max_pages: int = 20):
    """Pages through activities (Garmin returns 50 per page) until it runs
    out of activities or hits max_pages. 20 pages = up to 1000 activities,
    plenty to backfill full history once; cheap enough to run every sync
    since dedupe in main() skips anything already saved."""
    all_activities = []
    for page in range(max_pages):
        resp = requests.get(
            ACTIVITIES_ENDPOINT,
            headers={"Authorization": f"Bearer {access_token}"},
            params={"start": page * page_size, "limit": page_size},
            timeout=30,
        )
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        all_activities.extend(batch)
        if len(batch) < page_size:
            break  # last page was partial, nothing more to fetch
    return all_activities


def extract_type_key(activity: dict) -> str:
    """Garmin's activityType is usually a nested object like
    {"typeKey": "running", ...} but some clients report it as a plain
    string -- handle both so a schema quirk doesn't silently drop activities."""
    raw = activity.get("activityType")
    if isinstance(raw, dict):
        return (raw.get("typeKey") or "").lower()
    if isinstance(raw, str):
        return raw.lower()
    return ""


def extract_metrics(activity: dict):
    """Pull duration/distance/calories out of an activity summary, trying
    several possible key names since the exact shape of the new Personal
    API's response isn't fully confirmed yet. Returns None for any metric
    that genuinely isn't present (e.g. distance on a weightlifting
    session) rather than guessing. Units: minutes, miles, kcal."""
    duration_sec = activity.get("duration") or activity.get("elapsedDuration") or activity.get("movingDuration")
    distance_m = activity.get("distance")
    calories = activity.get("calories")

    duration_min = round(duration_sec / 60, 1) if isinstance(duration_sec, (int, float)) else None
    distance_mi = round(distance_m / 1609.34, 2) if isinstance(distance_m, (int, float)) and distance_m > 0 else None
    calories_val = round(calories) if isinstance(calories, (int, float)) else None

    return duration_min, distance_mi, calories_val


def load_data():
    with open(DATA_FILE, "r") as f:
        return json.load(f)


def save_data(data):
    with open(DATA_FILE, "w") as f:
        json.dump(data, f, indent=2)


def main():
    personal_key = os.environ.get("GARMIN_PERSONAL_API_KEY")
    if not personal_key:
        print("GARMIN_PERSONAL_API_KEY not set — skipping sync.", file=sys.stderr)
        sys.exit(1)

    data = load_data()
    existing_ids = {e.get("garminId") for e in data["entries"] if e.get("garminId")}

    token = get_access_token(personal_key)
    activities = fetch_recent_activities(token)

    added = 0
    new_types_seen = {}
    missing_duration = 0
    missing_calories = 0
    for act in activities:
        garmin_id = str(act.get("activityId") or act.get("id"))
        if garmin_id in existing_ids:
            continue  # already synced, skip

        raw_type = extract_type_key(act)
        if not raw_type:
            continue  # no activity type at all -- nothing to log as
        sport = SPORT_ALIASES.get(raw_type, raw_type)
        if raw_type not in SPORT_ALIASES:
            new_types_seen[raw_type] = new_types_seen.get(raw_type, 0) + 1

        start = act.get("startTimeLocal") or act.get("startTimeGMT") or ""
        date = start[:10] if start else datetime.now(timezone.utc).strftime("%Y-%m-%d")

        duration_min, distance_mi, calories = extract_metrics(act)
        if duration_min is None:
            missing_duration += 1
        if calories is None:
            missing_calories += 1

        data["entries"].append({
            "id": f"garmin-{garmin_id}",
            "date": date,
            "sport": sport,
            "source": "garmin",
            "garminId": garmin_id,
            "durationMin": duration_min,
            "distanceMi": distance_mi,
            "calories": calories,
        })
        added += 1

    data["lastSync"] = datetime.now(timezone.utc).isoformat()
    save_data(data)
    print(f"Sync complete. Added {added} new activity(ies).")
    if added and (missing_duration == added or missing_calories == added):
        print("Note: some metrics came back empty for every new activity this run.")
        print(f"Sample raw field names from one activity: {sorted(activities[0].keys())}")
    if new_types_seen:
        print("New Garmin activity types added as their own sport (add to SPORT_ALIASES to rename/merge instead):")
        for t, count in sorted(new_types_seen.items(), key=lambda x: -x[1]):
            print(f"  '{t}': seen {count} time(s)")


if __name__ == "__main__":
    main()
