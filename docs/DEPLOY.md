# Deployment

[中文详细部署](DEPLOY.zh-CN.md)

The Kodi client needs an authorized API supporting `POST /api/v2/match`, `GET /api/v2/search/episodes`, and `GET /api/v2/comment/{episodeId}?format=json`. If you already operate a compatible service, skip the deployment step.

The [LogVar example](../examples/logvar/compose.yaml) uses Docker Compose v2 on a NAS/Linux host. Download the compose file and [.env.example](../examples/logvar/.env.example) to a dedicated directory.

```sh
cp .env.example .env
chmod 600 .env
mkdir -p config cache
```

Set the actual LAN bind IP, upstream image, and two distinct random client/admin tokens (e.g. generate each using `openssl rand -hex 24`). Do not use example values. Verify the upstream image, pin a tested tag/digest for production, and do not expose the container to the public internet. Start with:

```sh
docker compose config -q
docker compose pull
docker compose up -d
docker compose ps
```

Configure Kodi with the client's base URL, e.g. `http://<NAS-LAN-IP>:9321/<DANMU_TOKEN>`, not the admin token or API suffix. Use HTTPS on untrusted networks. Numeric addresses are supported by default; DNS names require opt-in. Use the addon connection check while playback is stopped. Never expose `.env`, logs or configuration. Detailed troubleshooting and NAS UI notes are in the Chinese guide. See [Installation](INSTALL.md).
