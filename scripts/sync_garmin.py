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

# Maps Garmin's activityType keys to this tracker's sport ids.
# Garmin's exact key strings may differ slightly (check a real response and
# adjust) -- these are the commonly documented ones.
GARMIN_TYPE_MAP = {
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
    "basketball": "basketball",
    "volleyball": "volleyball",
    "beach_volleyball": "volleyball",
    "pickleball": "pickleball",
    "padel": "padel",
    "tennis": "tennis",
    "golf": "golf",
    "strength_training": "weightlifting",
    "indoor_cardio": "weightlifting",
    "soccer": "soccer",
    "hiking": "hike",
    "resort_skiing_snowboarding_ws": "ski",
    "backcountry_skiing": "ski",
    "cross_country_skiing": "ski",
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


def fetch_recent_activities(access_token: str, limit: int = 50):
    """Fetch the most recent activities. There's no confirmed date-filter
    param on this endpoint, so we just pull the latest page each run and
    let the garmin_id dedupe in main() skip ones we've already synced."""
    resp = requests.get(
        ACTIVITIES_ENDPOINT,
        headers={"Authorization": f"Bearer {access_token}"},
        params={"start": 0, "limit": limit},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()  # expected: a list of activity summary objects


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
    skipped_types = {}
    for act in activities:
        garmin_id = str(act.get("activityId") or act.get("id"))
        if garmin_id in existing_ids:
            continue  # already synced, skip

        raw_type = extract_type_key(act)
        sport = GARMIN_TYPE_MAP.get(raw_type)
        if not sport:
            # Unrecognized Garmin activity type -- not one of the tracked
            # sports, so it's skipped rather than guessed at. Logged below
            # so the real type names can be added to GARMIN_TYPE_MAP.
            skipped_types[raw_type] = skipped_types.get(raw_type, 0) + 1
            continue

        start = act.get("startTimeLocal") or act.get("startTimeGMT") or ""
        date = start[:10] if start else datetime.now(timezone.utc).strftime("%Y-%m-%d")

        data["entries"].append({
            "id": f"garmin-{garmin_id}",
            "date": date,
            "sport": sport,
            "source": "garmin",
            "garminId": garmin_id,
        })
        added += 1

    data["lastSync"] = datetime.now(timezone.utc).isoformat()
    save_data(data)
    print(f"Sync complete. Added {added} new activity(ies).")
    if skipped_types:
        print("Skipped activity types not in GARMIN_TYPE_MAP (add these to fix):")
        for t, count in sorted(skipped_types.items(), key=lambda x: -x[1]):
            print(f"  '{t}': seen {count} time(s)")


if __name__ == "__main__":
    main()
