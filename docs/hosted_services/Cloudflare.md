# Cloudflare

<!-- What, Why, How? History -->

WPILib Cloudflare account. It hosts the `wpilib.org` DNS zone and the packages download
site, https://packages.wpilib.org: a Worker serving large installer downloads (WPILib
installers, NI game tools) from R2, which has free egress.

The packages site used to run on a personal account at `packages.wpilib.workers.dev`.

## Ways to access it

https://dash.cloudflare.com

https://packages.wpilib.org

## Services in use

| Service | Name | Purpose |
| --- | --- | --- |
| DNS | `wpilib.org` | wpilib.org zone |
| Workers | `packages` | Directory listing and downloads for packages.wpilib.org |
| R2 | `packages-bucket` | Download files (installers, game tools) |
| D1 | `packages-bucket-logs` | Download log: path, colo, country, HTTP protocol, file size, AS organization, timestamp |

Source, tests and deployment: [`cloudflare/packages`](../../cloudflare/packages/README.md).
Pushes to `main` that touch that folder deploy automatically through GitHub Actions
(`.github/workflows/cloudflare-packages.yml`), using the `CLOUDFLARE_API_TOKEN` and
`CLOUDFLARE_ACCOUNT_ID` repository secrets.

## Cloudflare Status page

https://www.cloudflarestatus.com

## Common CLI commands that are useful

Run these from `cloudflare/packages` after `npm install` and `npx wrangler login`.

```sh
# Upload a file (up to 300 MiB; larger files need rclone or an S3 client with R2 API credentials)
npx wrangler r2 object put packages-bucket/<path> --remote --file <local file>

# Downloads per file
npx wrangler d1 execute packages-bucket-logs --remote --command \
  "SELECT path, COUNT(*) n FROM downloads GROUP BY path ORDER BY n DESC LIMIT 20"

# Live worker logs
npx wrangler tail packages
```

## Backup

<!-- Why, when, how -->
