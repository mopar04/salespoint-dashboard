# Desktop launcher — one-time setup

`Launch Sales Extract.command` is a double-click button that starts the tool.
It needs **one 30-second setup** the first time, because files lose their
"executable" permission when they travel through OneDrive.

---

## Setup (once)

**1. Copy the launcher to your Desktop.**
Drag `Launch Sales Extract.command` from
`Cowork 1 / Data Intake Studio / tools / sales-extract /` onto your Desktop.

**2. Make it clickable.** Open Terminal, type `chmod +x ` (with the trailing
space), then drag the file from your Desktop into the Terminal window and press
Return:

```bash
chmod +x ~/Desktop/"Launch Sales Extract.command"
```

**3. Double-click it.**

The first launch takes about a minute — it builds a private Python environment
and installs Streamlit. Later launches start in seconds.

> **If macOS says "unidentified developer":** right-click the file → **Open** →
> **Open**. You only do that once. (This happens because the file came from
> another machine — it's Gatekeeper, not a problem with the file.)

---

## Using it

Double-click → a Terminal window opens → your browser opens the tool.

- **Leave the Terminal window open** while you work. It's running the app.
- **To stop:** press **Ctrl+C** in that window, or just close it.

The launcher finds the tool folder automatically and remembers where it is. If
it can't find it, it asks you to drag the folder in — once.

It also **picks a free port automatically**. If 8501 is busy (a stale instance,
or another Streamlit app), it moves to 8502 and up, and prints the address it
actually used. Always open the address printed in the Terminal window rather
than a saved bookmark.

---

## Troubleshooting

| What you see | What it means |
|---|---|
| Terminal opens, closes instantly | Step 2 wasn't run — the file isn't executable yet |
| "unidentified developer" | Right-click → Open → Open (once) |
| "Python 3 isn't installed" | Install from python.org, then re-launch |
| "I couldn't find the sales-extract folder" | Drag the folder in when prompted; it remembers next time |
| Install failed | Needs internet for the first run only |
| Browser opens the wrong/old page | Use the address printed in Terminal; hard-refresh with Cmd+Shift+R |

---

## Note for the GitHub repo

The dashboard repo's `.gitignore` excludes `*.command` files (they're
machine-specific launchers). That's intentional and doesn't affect this tool —
the Data Intake Studio lives outside the app repo, and the launcher is meant to
stay on your machine.
