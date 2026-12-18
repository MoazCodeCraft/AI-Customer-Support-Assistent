# Support Documentation — Developer API & Webhooks Reference

## Generating an API Token
Personal Access Tokens (PATs) are available on **Pro** and **Team** plans under **Account Settings > Developer > API Tokens**.
- Each token can be scoped to `devices:read`, `devices:write`, `automations:trigger`, or `logs:read`.
- Tokens are shown only once at creation. Store them in an environment variable (`NOVATECH_API_TOKEN`) and never commit them to source control.

## Rate Limits
- **Starter**: API access not included
- **Pro**: 120 requests per minute per workspace
- **Team**: 600 requests per minute per workspace

Requests exceeding the limit return HTTP `429 Too Many Requests` with a `Retry-After` header in seconds.

## Webhook Delivery & Retries
Webhooks send JSON `POST` payloads signed with an `X-Nova-Signature` HMAC-SHA256 header using your webhook secret.
- Target endpoints must respond with a `2xx` status code within **5 seconds**.
- Failed deliveries are retried with exponential backoff up to **5 times** over 2 hours (1m, 5m, 15m, 30m, 60m).
- After 10 consecutive failed events, the webhook is automatically paused and an alert email is sent to workspace admins.
