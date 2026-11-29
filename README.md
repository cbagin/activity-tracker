# Field Log + Garmin sync

A small static site that tracks your sports by hand *and* pulls in activities
from Garmin on a schedule.

## What's in here
- `index.html` — the site itself. Reads `data/entries.json` (Garmin-synced)
  and merges it with anything you've logged manually in your browser
  (stored locally, so manual entries are per-device).
- `data/entries.json` — the Garmin-synced data. The GitHub Action below
  updates this file; you shouldn't need to edit it by hand.
- `scripts/sync_garmin.py` — pulls recent activities from Garmin and merges
  them into `data/entries.json`.
- `.github/workflows/sync.yml` — runs the script every 30 minutes.

## Setup

### 1. Get a Garmin Personal API key
In Garmin Connect (the website, not the app): **Settings → Personal API
Key → Create Key**. Garmin shows it to you once — copy it somewhere safe
immediately. Keys last 30 days to a year depending on what you choose; set
a calendar reminder to make a new one before it expires (there's no
auto-renew).

### 2. Endpoints are already set — just double check the sport mapping
The token and activity endpoints are confirmed and already in
`scripts/sync_garmin.py`, so you shouldn't need to touch those. The one
thing worth skimming before your first run is `GARMIN_TYPE_MAP` near the
top of the script — it maps Garmin's activity-type strings to this
tracker's sport ids. After your first real sync, open `data/entries.json`
and check whether anything you expected is missing (if a Garmin activity
type isn't in the map, it's silently skipped rather than guessed at).
Tennis, pickleball, and padel are newer activity types on Garmin's side and
are the most likely to need a tweak.

### 3. Create the GitHub repo
- Create a new repo on GitHub (public or private both work for Pages).
- Upload everything in this folder, keeping the structure intact
  (`.github/workflows/sync.yml` has to stay at that exact path).

### 4. Add your Garmin key as a secret
In the repo: **Settings → Secrets and variables → Actions → New repository
secret**. Name it `GARMIN_PERSONAL_API_KEY` and paste the key from step 1.
This keeps it out of your code entirely.

### 5. Turn on GitHub Pages
**Settings → Pages → Source → Deploy from a branch → main → / (root)**.
GitHub gives you a URL like `https://yourname.github.io/reponame/` —
that's your Field Log link.

### 6. Run the sync once by hand
**Actions tab → Sync Garmin activities → Run workflow**. Check the run
logs — if the endpoints in step 2 are off, this is where you'll see the
error. Once it runs clean, it'll keep running every 30 minutes on its own.

## Notes on how this behaves
- Garmin's API is pull-only — there are no webhooks, so this is "synced
  every 30 minutes," not instant. Change the cron line in
  `sync.yml` if you want it checked more or less often.
- Manual taps on the site (for sports Garmin doesn't track, or to backfill)
  are stored in your browser's local storage, not in the repo. They won't
  show up on a different device or browser.
- Garmin-synced entries show a small "garmin" tag in the recent-activity
  list and can't be deleted from the site — they're owned by the data file,
  not the browser.
