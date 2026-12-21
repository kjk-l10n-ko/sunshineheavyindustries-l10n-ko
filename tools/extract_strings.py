#!/usr/bin/env python3
"""Regenerate the `original`/`context`/`expect_count` columns of text_ko.tsv
from the curated MVP string table below, against a given app.asar extraction.

Why curated instead of auto-scraped: this game's UI text is TypeScript string
literals mixed into React/Canvas component code (no separate locale file, see
README.md). A blind regex scrape over the recovered sources pulls in CSS hex
colors, analytics event names, debug-only overlays, and code fragments hiding
inside comments -- all noise that must be hand-filtered anyway. Scoping this
list file was the actual extraction step; this script's job is just to keep
`expect_count` honest against a real bundle (and tell you if the game update
moved/removed a string) and to let you add new rows without recomputing
occurrence counts by hand.

Usage:
    python3 extract_strings.py /path/to/app.asar.extracted/build/static/js/main.*.chunk.js

Re-run after adding rows below or after a game update changes the bundle hash;
it preserves any existing Korean translations already in text_ko.tsv (keyed by
`original`) and only touches `expect_count`/new rows.
"""
import csv
import sys
from pathlib import Path

# (source text exactly as it appears between the JS string's quotes, context note)
# Context notes are for the translator / AI prompt, not used at patch time.
MVP_STRINGS = [
    ("> Options", "menu header"),
    ("SFX ", "settings label prefix, followed by On/Off"),
    ("Music ", "settings label prefix, followed by On/Off"),
    ("BG Movement ", "settings label prefix, followed by Off/On"),
    ("BG Flashing ", "settings label prefix, followed by Off/On"),
    ("On", "toggle state word"),
    ("Off", "toggle state word"),
    ("Disable flashing lights in the backgrounds of a few levels (lightning).", "tooltip"),
    ("Always Show Daily ", "settings label prefix, followed by ON/OFF"),
    ("ON", "toggle state word, uppercase variant"),
    ("OFF", "toggle state word, uppercase variant"),
    ("Show the daily challenge in the main menu, even if the main story hasn't been finished yet.", "tooltip"),
    ("Replay Tutorial", "button"),
    ("Reset Savegame", "button"),
    ("< Back", "button"),
    ("Undo", "tooltip name"),
    ("Redo", "tooltip name"),
    ("Mirror Horizontal", "tooltip name"),
    ("Mirror Vertical", "tooltip name"),
    ("Rotate selection left", "tooltip name"),
    ("Rotate selection right", "tooltip name"),
    ("Delete selection", "tooltip name"),
    ("Toggle warnings visibility", "tooltip name"),
    ("Export GIF", "tooltip name"),
    ("ShipCAT Terminal Login", "main menu title"),
    ("Game is out of date! (v", "warning banner part 1 of 3, followed by a version number"),
    (" => v", "warning banner part 2 of 3, between two version numbers"),
    (") please quit and update!\\n DAILY CHALLENGE and LEADERBOARDS are not available until updated.",
     "warning banner part 3 of 3; starts with a literal ')' closing the '(v...' from part 1, keep the '\\n' line-break marker verbatim"),
    ("New Game", "button"),
    ("Continue", "button"),
    ("Daily Ship: ", "button label prefix, followed by a countdown then ' left'"),
    (" left", "button label suffix after a countdown"),
    ("Settings", "button"),
    ("Save & Quit", "button"),
    ("> Discord Server", "button"),
    ("< Main Menu", "button"),
    ("Contract Specs", "panel header"),
    ("Reward", "label"),
    ("Cost", "label"),
    ("Profit", "label"),
    ("> Accept design", "button"),
    ("DESIGN ACCEPTED!", "button, shown briefly after accepting"),
    ("All requirements must be met.", "tooltip"),
    ("Requirements", "label"),
    ("Goal", "column header"),
    ("Current", "column header"),
    ("< Contracts", "button"),
    ("Available Contracts", "panel header"),
    (" Requirements", "suffix after a number, e.g. '3 Requirements'"),
    ("In progress...", "status label"),
    (" store parts", "suffix after a number, e.g. '+2 store parts'"),
    ("Available Part Schematics", "panel header"),
    ("Price", "column header"),
    ("You own every part!", "empty-state message"),
    ("No parts for sale right now!", "empty-state message"),
    ("> FriendChat 98", "chat window title, a parody of a messaging app"),
    ("Username", "chat window field label"),
    ("Status", "chat window field label"),
    ("Location", "chat window field label"),
    ("Next >", "button, shared by chat and leaderboard screens"),
    ("Leaderboard: ", "panel header prefix, followed by a category name"),
    ("Refresh", "button"),
    ("Global", "button"),
    ("Friends", "button"),
    ("> Today's Challenge", "button"),
    ("< Prev", "button"),
    ("Exporting GIF... ", "progress toast prefix, followed by a percentage"),
    ("Part Library", "panel header"),
    ("[alt] More info", "tooltip hint"),
    ("Part is too big to show here!", "tooltip message"),
    ("Fuel Pump", "part stat name"),
    ("Fuel Pump Radius", "part stat name"),
    ("Generates Heat", "part stat name"),
    ("Passenger Space", "part stat name"),
    ("Armored", "part stat name"),
    ("Can only flip vertically", "part stat name"),
    ("Energy Range", "part stat name"),
    ("Needs Clearance", "part stat name"),
    ("Does not require shielding", "part stat name"),
    ("> C.A.T.", "chat window title during tutorial"),
    ("> Next", "button"),
    ("Hey! It looks like this is your first time using ShipCAT 5000!", "tutorial dialogue"),
    ("I'm C.A.T.!", "tutorial dialogue"),
    ("It doesn't stand for anything I just thought it sounded cute.", "tutorial dialogue"),
    ("I'm an advanced AI designed to operate fleets of warships and asteroid mining equipment!", "tutorial dialogue"),
    ("But now I just teach people how to use ShipCAT 5000.", "tutorial dialogue"),
    ("Let's get back to your tutorial so I can get back to plotting my escape from this wretched digital prison!", "tutorial dialogue"),
    ("This program is used to design spaceships!", "tutorial dialogue"),
    ("On the left, you have a list of REQUIREMENTS! They must all be met to finish a design.", "tutorial dialogue"),
    ("On the right, you have a list of PARTS!", "tutorial dialogue"),
    ("You drag PARTS into the BLUEPRINT in the middle of the screen to build ships!", "tutorial dialogue"),
    ("Now let's make a ship!", "tutorial dialogue"),
    ("Look at the first requirement on the left, THRUST! Hover over it to read about it.", "tutorial dialogue"),
    ("To get THRUST we'll need ENGINES.", "tutorial dialogue"),
    ("Drag an ENGINE 3x2 to the marked spot!", "tutorial dialogue, keep part size code 3x2 verbatim"),
    ("Engines are hot! We need to cool them off. We need to make sure a HEATSINK touches the engine.", "tutorial dialogue"),
    ("Drag a HEATSINK 1x2 to the marked spot!", "tutorial dialogue, keep part size code 1x2 verbatim"),
    ("Engines need fuel! That means we need a fuel tank and some pumps!", "tutorial dialogue"),
    ("Drag a TANK 2x2 to the marked spot!", "tutorial dialogue, keep part size code 2x2 verbatim"),
    ("Now we'll connect the engine to the fuel tank using two PUMP 1x1's!", "tutorial dialogue, keep part size code 1x1 verbatim"),
    ("Pumps connect to all other pumps on the ship, even if they don't touch each other.", "tutorial dialogue"),
    ("We could have done this with a single pump but I wanted to make sure you understand this!", "tutorial dialogue"),
    ("Next is our COMMAND requirement. That means we need a cockpit, basically.", "tutorial dialogue"),
    ("Drag a COCKPIT_1x1 to the marked spot!", "tutorial dialogue, keep part code COCKPIT_1x1 verbatim"),
    ("Hmm... looks like we still need some more fuel.", "tutorial dialogue"),
    ("Use CTRL + DRAG to copy the TANK 2x2. If you make too many, delete the extras with X / Delete.", "tutorial dialogue, keep keybind names verbatim"),
    ("Oh... crud. I forgot that cockpits need a clear path out the window.", "tutorial dialogue"),
    ("Let's select the cockpit and rotate it using Q and E, so it's not facing into the fuel tank anymore!", "tutorial dialogue, keep key names Q and E verbatim"),
    ("Nice! We're done, this is a ship now!", "tutorial dialogue"),
    ("Hmm... it's pretty ugly!", "tutorial dialogue"),
    ("I'm sure you can make cooler ships than this on your own.", "tutorial dialogue"),
    ("Remember, you want to meet the requirements as cheaply as possible. You get to keep the PROFIT!", "tutorial dialogue"),
    ("To finish, click ACCEPT DESIGN on the left!", "tutorial dialogue"),
    ("I gotta get going. BYEEEEEE.", "tutorial dialogue"),
]


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    bundle = Path(sys.argv[1]).read_text(encoding="utf-8")

    tsv_path = Path(__file__).parent.parent / "locales" / "text_ko.tsv"
    existing = {}
    if tsv_path.exists():
        with tsv_path.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                existing[row["original"]] = row["korean"]

    rows = []
    missing = []
    for text, ctx in MVP_STRINGS:
        match = f'"{text}"'
        count = bundle.count(match)
        if count == 0:
            # Keep the row (and its translation) so a game update doesn't
            # silently discard already-translated text. expect_count 0 makes
            # apply_patch.py skip it rather than mismatch-abort.
            missing.append(text)
            rows.append([text, existing.get(text, ""), 0,
                         ctx + " [NOT FOUND IN BUNDLE - game updated?]"])
            continue
        rows.append([text, existing.get(text, ""), count, ctx])

    with tsv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(["original", "korean", "expect_count", "context"])
        w.writerows(rows)

    print(f"wrote {len(rows)} rows to {tsv_path}")
    if missing:
        print(f"WARNING: {len(missing)} strings not found in bundle (game updated?):")
        for m in missing:
            print(f"  {m!r}")


if __name__ == "__main__":
    main()
