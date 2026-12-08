# Putting SignCoach online

## Now: GitHub Pages + this Mac

The page is published at **https://mikefinest.github.io/signcoach/** (GitHub Pages, from this repository).
Mike's calls need the Tavus key, which can't go on a public page, so the page asks `server.py` on the Mac,
reached through a Cloudflare tunnel. `backend.json` holds that tunnel address. The Mac must stay on.

The sharing copy runs with:

```
SIGNCOACH_ALLOW_ORIGIN=https://mikefinest.github.io  # the GitHub page may start lessons without a key
SIGNCOACH_MAX_LIVE=3          # lessons at once
SIGNCOACH_MAX_PER_DAY=30      # lessons per 24 hours
SIGNCOACH_PORT=8002
```

If the tunnel restarts, its address changes: put the new one in `backend.json` and push.

## Later: Render (works with the Mac off)

SignCoach runs on [Render](https://render.com) as a small Python web service, at an address like
`https://signcoach-xxxx.onrender.com`. The Tavus API key stays on Render and never reaches the browser.

### The share link is the password

With `SIGNCOACH_ACCESS_KEY` set, the site only opens from a link that carries the key:

```
https://<your-app>.onrender.com/?key=<SIGNCOACH_ACCESS_KEY>
```

Opening it once remembers that browser for 90 days and hides the key from the address bar.
Anyone without the key sees "This SignCoach link is private" and can't start calls on your
Tavus minutes. To cut off everyone, change `SIGNCOACH_ACCESS_KEY` in Render and send the new link.

### One-time setup

1. Put this folder (`signcoach/`) in a GitHub repository. A private repository is fine.
   `.env` and `.signcoach.json` are in `.gitignore` and never go to GitHub.
2. In Render: **New > Blueprint**, connect GitHub, and pick the repository. Render reads `render.yaml`.
3. Render asks for two values:
   - `API_KEY`: your Tavus API key.
   - `SIGNCOACH_ACCESS_KEY`: any long random string. It becomes the secret part of the share link.
4. Click **Apply**. When the deploy says **Live**, open the share link above.

`REPLICA_ID` (Mike's face) and `SIGNCOACH_PAL_ID` (the coach persona) are already in `render.yaml`.

### Updating

Push to the repository's main branch and Render redeploys on its own.
If both your Mac and Render run SignCoach, run the same version on both. Each one updates the shared
coach persona to match its own code when it starts.

### Good to know

- **Free plan:** the site sleeps after about 15 minutes with no visitors, and the next visit takes
  about a minute to wake. The Starter plan ($7/month) stays awake.
- **Calls:** each browser gets its own lesson. Several people can have lessons at once, up to your
  Tavus plan's limit of simultaneous calls.
- **Mike's photo:** replace `public/mike-avatar.jpg` in the repository and push.
