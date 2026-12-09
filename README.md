# SignCoach

Learn basic American Sign Language with a live Tavus video coach: 43 everyday signs in 9 short
lessons, then the alphabet and numbers 1–10 (79 signs in 13 lessons), each shown as a looping GIF.

## Run

```bash
python3 signcoach/server.py
```

Then open http://localhost:8001, click **Start lesson** and allow camera and microphone.
Use **Previous Sign** / **Next Sign** (or the arrow keys), or click the lesson pill at the top to
jump to a lesson. The page remembers where you left off. If you change signs during a call, the
coach (Mike) gets the lesson, sign and tip now on screen and moves on with you. The speaker button
at the top turns the sound effects on or off.

**Mike's photo:** replace `public/mike-avatar.jpg` with your own (a square photo looks best) and
reload the page. Anything in `public/` is served at `/public/<file name>`.

## The course (`lessons.json`)

One file drives both the page and the coach. Each sign has a `name`, a `tip` (shown under the
GIF and given to the coach as the description of the sign) and a `gif`: a GIPHY id from the
[Sign with Robert](https://giphy.com/signwithrobert) channel. The GIFs stream from GIPHY, so an
internet connection is needed. To add a sign, find it on that channel and copy the id from the
end of its URL.

The alphabet and number lessons use local GIFs instead: a sign with `src` (a path under
`art/gifs/`) plays that file, and its `credit` / `creditUrl` replace the GIPHY credit on the demo.
They were made from public-domain and CC BY-SA hand drawings; see [art/README.md](art/README.md)
for sources, licenses and how to rebuild them.

After editing `lessons.json`, restart the server. The next lesson you start updates the coach.

Each sign's spoken line (`say` in `lessons.json`) plays from a pre-made clip in `public/voice/`.
After changing a `say` line, remake its clip with `tools/make_voice.py` (setup is in that file).

## Putting it online

Live at https://mikefinest.github.io/signcoach/ (the page on GitHub Pages; Mike's calls go through this Mac).
Keep `python3 keep_online.py` running on the Mac: it runs the server and the tunnel and repairs the link on its own.
See [DEPLOY.md](DEPLOY.md), which also covers moving to Render.

## Settings (`.env`)

Read from `signcoach/.env` first, then the project's `.env`.

- `API_KEY` (or `TAVUS_API_KEY`): required.
- `REPLICA_ID`: the face to use. Falls back to `SUPER_MIKE_REPLICA_ID`.
- `PERSONA_ID`: optional. If unset, the server creates a "SignCoach" coach persona once,
  saves its id in `.signcoach.json`, and keeps it in sync with `server.py` and `lessons.json`.
- `SIGNCOACH_PORT`: optional, default 8001.
- `SIGNCOACH_ACCESS_KEY`: optional. When set, the site only opens from `/?key=<this value>`
  (see DEPLOY.md). Leave it unset on your own Mac.
- `SIGNCOACH_PAL_ID`: optional, for hosts that wipe their disk: the SignCoach persona to keep in sync.
