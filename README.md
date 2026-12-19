# Daily-MF-Posts

Automated social content for K-Invest.app (ARN-366802).

## v1 (live): `generate_and_render_illustrated.py` + `publish.py`
Single notebook-style image, daily cron (`daily-post.yml`).

## v2 (in progress): `agent_v2/`
Agent that writes, checks, publishes and (from Phase 2) learns from results.

- `hooks.py`: positive-framed engagement hook library (no lust, no hard fear/anger/greed)
- `content.py`: Claude writes a 3-slide carousel + caption for one hook and topic
- `compliance.py`: linter the agent can never relax (banned phrases, required footer)
- `render.py`: modern fintech theme, HTML to 1440x1800 JPEG, bundled Inter font, layout QA
- `pipeline.py`: hook -> write -> lint -> render -> QA gate -> metadata JSON
- `../publish_v2.py`: Instagram carousel + Facebook multi-photo post; stores media ids for the learner
- `.github/workflows/daily-post-v2.yml`: manual trigger (`publish` input) until approved

Offline preview (no API keys): `python -m agent_v2.pipeline --sample`

Roadmap: Phase 2 insights logging, Phase 3 learner/strategist, Phase 4 Reel + royalty-free audio, Phase 5 trend scan.

## How the agent runs (conservative on API credits)
- **Daily** (`daily-post-v2.yml`): takes the next post from `content_queue/` and publishes it. No API call. Only if the queue is empty does it write one post (max 2 calls).
- **Weekly** (`weekly-planner.yml`): the strategist (plain code) reads `data/metrics.jsonl`, ranks hooks by score per 1,000 reached and plans the next 7 posts (70% best hooks, 30% new tests). One call writes the batch, one cheap call reviews it, one call rewrites only failures. At most 3 calls.
- **Guardrails** (`agent_v2/llm.py`): per-run call cap, monthly budget cap (`MONTHLY_BUDGET_USD`, default $3, estimated from reported tokens), every call logged in `data/api_usage.jsonl`. Check real spend in the Anthropic Console.
- **Models**: writer `WRITER_MODEL` (default Sonnet, falls back to Haiku), reviewer `REVIEW_MODEL` (default Haiku).
- Posts in `content_queue/*.json` are used in filename order; a post counts as used once `public/posts_v2/<date>.json` records its `queue_id`.

## v3: autonomous growth agent (see `docs/v3-plan.md`)
- **Clock** (`clock.yml`, `config/clock.json`): fires every workflow on time; GitHub's own cron runs hours late here.
- **Kill switch**: create a `PAUSE` file in the repo root, or set the repository variable `AGENT_PAUSED=true`. Nothing publishes.
- **Alerts**: API errors go to `data/api_errors.jsonl`; new ones fail the run and open an `agent-alert` issue.
- **Measurement**: Instagram + Facebook per-post snapshots in `data/metrics.jsonl`, daily follower/non-follower reach in `data/account_metrics.jsonl`.
- **Memory**: `data/agent_journal.md`. **Experiments**: `data/experiments.json`.
- **Compliance guard**: `tests/test_compliance_guard.py` + `compliance-guard.yml`; agent PRs cannot loosen the rules.

## Instagram autopilot (`src/`)

A second, simpler path that generates and publishes one post a day from a brand brief. It is built on the same
safety layers as v2/v3 (compliance linter and fund rules, kill switch, profile disclosure check, API budget cap,
alert issues) and is **dry-run by default**.

```
generate (Anthropic) -> validate (schema, compliance, duplicate topic, image size) -> publish (Graph API) -> log
```

| File | What it does |
|------|--------------|
| `config/brand_voice.md` | Niche, audience, tone, visual style, forbidden phrases and hashtag limits (front matter is machine-read) |
| `data/post_history.json` | Ledger: `date`, `topic`, `caption`, `media_urls`, `ig_media_id`, `status` (`dry_run`, `published`, `failed`, `unknown_timeout`) |
| `src/generate_content.py` | One capped Claude call (two at most) for topic, caption, hashtags, image prompts and slides; renders 1080x1350 JPEGs to `output/<date>/` |
| `src/validate_output.py` | Fails on bad JSON, compliance issues, a repeated topic, or images that are not 1080x1350 / 1080x1080 |
| `src/publish_instagram.py` | Single image or carousel through the Instagram Graph API; `media_publish` is called once and never retried |
| `src/refresh_token.py` | Monthly token check (alerts 14 days before expiry); local refresh for Instagram-Login tokens |
| `.github/workflows/instagram_autopilot.yml` | Daily cron (11:41 UTC) + manual run |
| `.github/workflows/refresh_ig_token.yml` | Monthly token check |

Rendered images are uploaded as a run artifact (`autopilot-<date>`) so you can review dry runs. Topics already
used by the daily pipeline (`public/posts_v2/`) count as used, so the autopilot never repeats them.

### 1. Meta setup (once)

1. Make the Instagram account a **Business** or **Creator** account and link it to the K-Invest Facebook Page
   (Instagram app: Settings, Account type and tools).
2. In [Meta for Developers](https://developers.facebook.com/), create (or reuse) an app of type **Business** and
   add the **Instagram Graph API** product.
3. Get a token with `instagram_basic`, `instagram_content_publish`, `pages_show_list` and `pages_read_engagement`:
   - **Recommended (what this repository already uses):** a Business Manager **system user** token. It usually
     does not expire. Business settings, Users, System users, Generate token.
   - Or a **long-lived user token** (60 days): get a short-lived token in the Graph API Explorer, then exchange it
     for a long-lived one (`/oauth/access_token?grant_type=fb_exchange_token`).
4. Find the **Instagram user id**: `GET /me/accounts` (find the Page), then
   `GET /{page-id}?fields=instagram_business_account`. The `id` inside is `IG_USER_ID`.

### 2. GitHub secrets and variables

Repository Settings, Secrets and variables, Actions.

| Name | Kind | Needed | Notes |
|------|------|--------|-------|
| `ANTHROPIC_API_KEY` | secret | yes | already used by the weekly planner |
| `IG_USER_ID` | secret | optional | falls back to the existing `META_IG_USER_ID` |
| `IG_ACCESS_TOKEN` | secret | optional | falls back to the existing `META_ACCESS_TOKEN` |
| `META_APP_ID`, `META_APP_SECRET` | secret | optional | lets the token check read the exact expiry date |
| `DRY_RUN` | variable | no | default `true` |
| `AUTO_POST` | variable | no | default `false` |
| `ALLOW_SECOND_DAILY_POST` | variable | no | default `false`: live mode skips days the daily pipeline already posted |
| `IG_TOKEN_KIND` | variable | no | `system_user` (default), `facebook_login` or `instagram_login` |
| `IG_TOKEN_ISSUED_ON` | variable | no | `YYYY-MM-DD` of a 60-day token, to estimate its expiry without app credentials |

Credentials are never printed: they are sent in the `Authorization` header or the form body (never in a URL), and
are redacted from every error message.

### 3. Test, then go live

1. Actions, **instagram-autopilot**, Run workflow. With the defaults it generates, validates, renders, records a
   `dry_run` entry and uploads the images as an artifact. Check them.
2. To go live, set **both** variables: `AUTO_POST=true` and `DRY_RUN=false`. Either one alone stays a dry run.
3. To stop at once: add a `PAUSE` file or set `AGENT_PAUSED=true` (stops every publishing path), or set
   `AUTO_POST=false`.
4. If a run reports `unknown_timeout`, open Instagram and check whether the post went out before running again.
   The run never retries `media_publish`, so it cannot post twice, and later runs that day do nothing.

### 4. Token

`refresh-ig-token` runs on the 1st of each month and opens an `agent-alert` issue (emailed to you) if the token
does not work or expires within 14 days. It cannot update the secret itself. For an Instagram-Login token you can
refresh locally: `IG_TOKEN_KIND=instagram_login IG_ACCESS_TOKEN=... python -m src.refresh_token --refresh --out token.txt`,
then paste the file's contents into the `IG_ACCESS_TOKEN` secret and delete the file.

### Tests

`pip install -r requirements.txt && python -m pytest tests/test_autopilot.py` (Anthropic and Graph API mocked).
