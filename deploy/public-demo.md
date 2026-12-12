# Public demo deployment

Use a Linux host with Docker Compose and an HTTPS reverse proxy. Deploy from a private checkout or a source archive made with `git archive`. Keep this deployment separate from company instances and use synthetic data in it.

```bash
umask 077
cp .env.public-demo.example .env.public-demo
python3 -c 'import secrets; [print(secrets.token_hex(32)) for _ in range(4)]'
```

Put a different generated value in each empty secret field. Keep `.env.public-demo` on the host.

```bash
docker compose --env-file .env.public-demo -f docker-compose.public-demo.yml up -d --build --wait
curl --fail http://127.0.0.1:58080/health
```

Point the demo hostname at the host and proxy it to `127.0.0.1:58080`. This Caddy configuration serves the demo through that proxy. [Caddy reverse proxy guide](https://caddyserver.com/docs/quick-starts/reverse-proxy)

```caddyfile
demo.example.com {
    reverse_proxy 127.0.0.1:58080
}
```

The demo uses a dedicated PostgreSQL volume. Only the web service binds a host port. Visitors can sign in as Procurement, Warehouse, Admin, or Viewer. Registration and team management are disabled in this build so visitors cannot change the seeded account roles.

## Verify a release

Run the buyer and warehouse scenario from the `frontend` directory after installing dependencies and Playwright Chromium. It creates a synthetic PO, receives 60 units, retries the receipt, closes the other 40, and checks the stock delta and receipt history. Use the actual HTTPS URL in both variables.

```bash
E2E_BASE_URL=https://demo.example.com \
E2E_API_URL=https://demo.example.com/api/v1 \
npm run test:e2e -- --grep 'buyer and warehouse complete a 100-unit PO' --retries=0
```
