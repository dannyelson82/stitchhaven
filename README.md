# StitchHaven

Self-hosted cross-stitch chart tracker and pattern maker for your own server, part of
the Haven suite (PlanHaven, ReelHaven, BackupHaven). StitchHaven turns PDF charts into
interactive charts you stitch from on iPhone, iPad or a computer, and (coming in later
versions) makes DMC patterns from your own pictures.

- Works in Safari and installs to the home screen; works offline over HTTPS.
- Everything stays on your server. No account with anyone, no telemetry.
- Fork of [CrossStitchHelper](https://github.com/matthieuEv/CrossStitchHelper) (MIT);
  StitchHaven is GPL-3.0-or-later (see `NOTICE`).

> **Status:** early development (phase 0.1 of `docs/plans/ROADMAP.md`). Expect changes.

## Install on Unraid

1. In Unraid, open **Docker** → **Add Container**.
2. In **Template**, paste
   `https://raw.githubusercontent.com/dannyelson82/stitchhaven/main/unraid/stitchhaven.xml`
   (or fill the fields by hand from that file): image
   `ghcr.io/dannyelson82/stitchhaven:latest`, port **7373**, path `/config` →
   `/mnt/user/appdata/stitchhaven`.
3. Click **Apply**, then open the **Web UI**.
4. Create the admin account on the first screen. Do this before exposing StitchHaven to
   the internet: until then, whoever opens it first can create the admin.

## Install with Docker Compose

```yaml
services:
  stitchhaven:
    image: ghcr.io/dannyelson82/stitchhaven:latest
    container_name: stitchhaven
    restart: unless-stopped
    ports:
      - "7373:7373"
    volumes:
      - ./data:/config
```

`docker compose up -d`, then open `http://<server>:7373/`.

## Offline use needs HTTPS

iPhone and iPad only allow offline mode and a proper home-screen app over HTTPS. Over
plain `http://` StitchHaven still works, online only. See
[docs/guide/remote-access.md](docs/guide/remote-access.md) (Tailscale Serve is the
easiest).

## Updating and backups

- Update: pull the new image and recreate the container (Unraid: **Check for Updates**).
  Database migrations run automatically at start.
- Everything lives in `/config` (database, backups). Back up that folder; StitchHaven
  also keeps 14 daily backups in `/config/backups`.

## Tags

- `latest`: the newest release. `X.Y.Z`: a specific release.
- `edge`: built from `main` after every merge (for testing).

## For developers

Read [CLAUDE.md](CLAUDE.md), [ARCHITECTURE.md](ARCHITECTURE.md),
[SECURITY.md](SECURITY.md) and [docs/adr/](docs/adr/). The plan is in
[docs/plans/](docs/plans/). Upstream's original README is kept in
[docs/upstream/](docs/upstream/).
