"""Grab the latest Bar Beach webcam photo and add it to the timeline.

Runs every 5 minutes on GitHub Actions. Saves frames into site/frames/<date>/<HHMM>.jpg,
keeps the last KEEP_DAYS days, and rebuilds site/frames.json for the viewer.
"""
import datetime
import hashlib
import io
import json
import os
import shutil
import sys
import urllib.request
import zoneinfo

from PIL import Image

CAM_URL = "https://webcams.splashinternet.com.au/barbeach/current.jpg"
SITE = "site"
KEEP_DAYS = 5          # keep today + the 4 days before (oldest day is deleted when a new day's first photo arrives)
START_HOUR = 4         # only save between these local hours (4am ...
END_HOUR = 20          # ... to 8pm)
MAX_WIDTH = 1280       # shrink photos so the timeline loads fast on a phone
TZ = zoneinfo.ZoneInfo("Australia/Sydney")


def output(changed: bool) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"changed={'true' if changed else 'false'}\n")


def main() -> None:
    now = datetime.datetime.now(TZ)
    if not (START_HOUR <= now.hour < END_HOUR):
        print("Outside capture hours, skipping.")
        return output(False)

    req = urllib.request.Request(
        f"{CAM_URL}?t={int(now.timestamp())}",
        headers={"User-Agent": "Mozilla/5.0 (barbeach timeline)"},
    )
    raw = urllib.request.urlopen(req, timeout=30).read()

    # Skip if the camera hasn't uploaded a new photo since last time.
    digest = hashlib.md5(raw).hexdigest()
    last_file = os.path.join(SITE, "last.txt")
    if os.path.exists(last_file) and open(last_file).read().strip() == digest:
        print("Same photo as last time, skipping.")
        return output(False)

    day = now.strftime("%Y-%m-%d")
    folder = os.path.join(SITE, "frames", day)
    os.makedirs(folder, exist_ok=True)
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    if img.width > MAX_WIDTH:
        img = img.resize((MAX_WIDTH, round(img.height * MAX_WIDTH / img.width)))
    img.save(os.path.join(folder, now.strftime("%H%M") + ".jpg"), quality=72, optimize=True)
    with open(last_file, "w") as f:
        f.write(digest)

    # Drop old days.
    frames_root = os.path.join(SITE, "frames")
    all_days = sorted(d for d in os.listdir(frames_root) if os.path.isdir(os.path.join(frames_root, d)))
    for old in all_days[:-KEEP_DAYS]:
        shutil.rmtree(os.path.join(frames_root, old))

    # Rebuild the index the viewer reads.
    index = {"updated": now.isoformat(timespec="seconds"), "days": {}}
    for d in sorted(os.listdir(frames_root)):
        times = sorted(f[:-4] for f in os.listdir(os.path.join(frames_root, d)) if f.endswith(".jpg"))
        if times:
            index["days"][d] = times
    with open(os.path.join(SITE, "frames.json"), "w") as f:
        json.dump(index, f)

    print(f"Saved {day} {now:%H:%M}")
    output(True)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # camera offline etc. – don't fail loudly every 5 min
        print(f"Capture failed: {e}", file=sys.stderr)
        output(False)
