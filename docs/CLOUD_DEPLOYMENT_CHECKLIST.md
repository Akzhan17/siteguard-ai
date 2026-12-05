# Qorgan-AI cloud deployment checklist

Use this runbook after the repository owner approves the push and deployment. Keep the existing GitHub repository and Python 3.11. The competition Streamlit app runs photo inspection and short MP4 Live Demo without private credentials. Configure Python 3.11, FFmpeg from packages.txt and the pinned model download. The separate hosts below remain optional for dedicated processing and other integrations. For authorized operations, the management app and processing API share PostgreSQL and private object storage. Qorgan-AI Live is a separate HTTPS site. Its server proxies inference to the hosted API.

## 1. Choose one hosting option

Prices and limits checked 5 December 2026. Estimates are in USD and exclude tax, chargeable traffic and any dedicated hosting for the private management app. The existing deployment uses three Python services. A static web host cannot run the Live server or the processing queue.

| Option | Services | Estimated cost and trade-off |
| --- | --- | --- |
| **Free demonstration** | Streamlit Community Cloud for the anonymous dashboard and photo demo. For a short rehearsal of all three URLs, add two Google Cloud Run services and Supabase Free. | **$0** for the Streamlit-only demo. Three-service rehearsal can fit the Cloud Run free allowances, but needs a billing account and can incur registry, build, network or overage costs. This is a time-boxed option, with shorter video uploads and cold starts outside the warm rehearsal window. |
| **Lowest-cost always-on option reviewed** | Streamlit Community Cloud, Supabase Free, and two Fly.io Machines. Use one shared vCPU and 2 GB for the API and one shared vCPU and 512 MB for Live. | **About $16–17/month** for compute in a low-price region. Shared CPU performance and pricing vary by region. This option requires CLI setup and acceptance of camera latency, memory and video completion. |
| **Recommended competition setup** | Streamlit Community Cloud, Supabase Free and two paid Render Docker Web Services. Use plan `1c-2g` for the API and `0.5c-512mb` for Live. | **About $32/month** for compute. Dashboard setup, disabled commit-triggered deployment and warm Python services. Use a region with good measured latency from Qyzylorda. Upgrade only if the rehearsal shows a resource limit. Supabase Pro is optional from $25/month. |

### Provider compatibility

| Provider | Current limits and compatibility |
| --- | --- |
| **Streamlit Community Cloud** | Free HTTPS dashboard with selectable Python 3.11. Streamlit publishes indicative limits of roughly 0.078–2 CPU cores and 690 MB–2.7 GB RAM, subject to change. The app can sleep after 12 hours without traffic. Image inference loads the verified model on demand and caches it for the life of the host. The app renders saved evaluation files directly. Use a separate Python container host for the API and Live. [Deploy](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Resources and hibernation](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app#app-resources-and-limits) |
| **Supabase Free** | Hosted PostgreSQL and HTTPS object storage. Free includes 500 MB database, 1 GB file storage and a 50 MB file cap. The plan lists shared CPU and 500 MB RAM for database compute and pauses inactive projects after one week. Qorgan is configured for a verified-TLS session pooler and a private bucket. [Pricing](https://supabase.com/pricing) · [File limits](https://supabase.com/docs/guides/storage/uploads/file-limits) |
| **Hugging Face Docker Spaces** | CPU Basic has 2 CPU cores, 16 GB RAM and 50 GB ephemeral disk. New personal Docker Spaces now require PRO at $9/month even though CPU Basic has zero hourly compute fees. The container can include Python 3.11 and FFmpeg, serve HTTPS and run the in-process queue while awake. CPU Basic sleeps after 48 hours of inactivity. Runtime egress is documented for ports 80, 443 and 8080, so the existing PostgreSQL session pooler on 5432 does not fit the documented rules. A Docker Space could serve Live by calling an HTTPS API elsewhere. [Spaces overview](https://huggingface.co/docs/hub/spaces-overview) · [Docker](https://huggingface.co/docs/hub/spaces-sdks-docker) · [Sleep](https://huggingface.co/docs/hub/spaces-gpus#set-a-custom-sleep-time) · [PRO pricing](https://huggingface.co/pro) |
| **Render** | Free Web Services have 0.1 CPU and 512 MB, sleep after 15 minutes and take roughly a minute to restart. Use Free only for a low-traffic Live fallback. Paid Docker services supply HTTPS, long-lived processes and adjustable compute. Current starting rates are $25 for 1 CPU/2 GB and $7 for 0.5 CPU/512 MB. The platform documents an HTTP timeout up to 100 minutes, while this application uses shorter request timeouts. [Compute plans](https://render.com/docs/compute-plans) · [Pricing](https://render.com/pricing?trk=article-ssr-frontend-pulse_little-text-block) · [Free](https://render.com/docs/free) · [Web Services](https://render.com/docs/web-services) · [HTTP timeout](https://render.com/articles/why-does-my-render-app-time-out-after-30-seconds) |
| **Fly.io** | Docker on Machines with managed HTTPS and controllable idle timeout. Keep both Machines running during the event and run one API replica. In Ashburn and Secaucus, the published rounded estimate is $3.69 at 512 MB and about $12.70 at 2 GB for one shared vCPU, plus regional egress. Shared CPU is burstable. [Updated pricing](https://fly.io/pricing-update/) · [Shared sizing examples](https://fly.io/learn/heroku-alternatives/) · [App configuration](https://fly.io/docs/reference/configuration/) |
| **Google Cloud Run** | Linux amd64 Docker services with managed HTTPS, injected PORT and configurable CPU and RAM. At Tier 1 rates, the instance-based monthly allowance is 240,000 vCPU-seconds and 450,000 GiB-seconds. The API needs instance-based billing and one warm instance during rehearsal so the queue can run between requests. An API using 1 CPU and 2 GiB would have up to about 62 hours within the RAM allowance if it were the only instance-based workload on the billing account. The HTTP/1 ingress cap is 32 MiB. Live may use request-based billing. [Pricing](https://cloud.google.com/run/pricing) · [Runtime contract](https://cloud.google.com/run/docs/container-contract) · [Billing settings](https://cloud.google.com/run/docs/configuring/billing-settings) · [HTTP limits](https://cloud.google.com/run/quotas) |
| **Railway** | Free allows up to 1 vCPU and 512 MB per service, a $1 monthly usage allowance and idle sleep. This is insufficient as the starting inference tier. Hobby can host Docker services with public HTTPS and always-on processes, starting at $5/month including $5 of metered usage. Sustained cost depends on CPU, RAM and network usage. [Free](https://docs.railway.com/pricing/free-plan) · [Pricing](https://docs.railway.com/pricing) |

On the Docker paths the API uses Debian Bookworm and Python 3.11, with FFmpeg installed in the image. The build downloads and verifies the pinned checkpoint. Running containers load it from their image and cache the loaded model in memory. The Live container uses Python 3.11 and proxies inference without loading the model. Completed attachments and records use cloud storage and PostgreSQL. The queue is in memory, so restarts can interrupt work in progress. Keep the API at one instance and one worker and avoid rotating deployments while a video is processing. None of these paths depends on the presenter’s computer after deployment. The code and local tests establish compatibility, with provider build, latency, capacity and external credentials still to verify.

## 2. Create accounts and Supabase

The free photo-only demo needs GitHub and Streamlit accounts. For the full competition setup, use the existing GitHub account with repository access, a Streamlit Community Cloud account connected to that GitHub account, a Supabase account, and an account with the selected container host. The default container-host walkthrough below uses Render. Keep test data and demo media separate from real operational records.


1. Open the [Supabase Dashboard](https://supabase.com/dashboard), choose **Sign up** if needed, then sign in. Choose **New project**, select a nearby region and use a dedicated database.
2. Open **SQL Editor → New query**, paste and run [deploy/supabase.sql](../deploy/supabase.sql). Set a distinct high-entropy password for `qorgan_app` in a private SQL Editor query using `ALTER ROLE qorgan_app PASSWORD '<generated-role-password>';`. Store the password privately and keep the `qorgan` schema out of the Data API's exposed schemas.
3. Open **Connect → Session pooler**. Copy the IPv4 pooler URI. Change the username's `postgres` prefix to `qorgan_app`, retain the period and project reference, and insert the role password. Configure verified TLS with `?sslmode=verify-full&sslrootcert=system` where the platform trusts the chain. Use the provider CA with an explicit `sslrootcert` path if needed.
4. Open **Storage → New bucket**. Enter `qorgan-evidence`, keep **Public bucket** off, allow JPEG, PNG and MP4, and set the object limit to 50 MB for the Free plan. The API accepts up to 48,000,000 video bytes. Use short videos during acceptance.
5. In project **Settings → API Keys** obtain the legacy service-role JWT for this dedicated project. Keep it in server-side settings. Copy your project HTTPS URL from the project's connection settings. Review database backups and storage-object retention separately. [Supabase Dashboard](https://supabase.com/dashboard) · [Connection modes](https://supabase.com/docs/guides/database/connecting-to-postgres) · [Private buckets](https://supabase.com/docs/guides/storage/buckets/fundamentals)

## 3. Prepare GitHub and deploy Render

1. After approval, publish the reviewed source and retained light assets to the existing repository. Review local ignore rules and confirm no secrets, private databases, weights, archives or raw validation images are part of the changes. Generate distinct random API, Live and management credentials using a password manager.
2. Open the [Render Dashboard](https://dashboard.render.com), choose **Sign up** if needed, and authorize the GitHub integration for the existing repository. In **New → Web Service**, connect the approved branch. Choose **Docker**, repo-root context, Dockerfile `./deploy/api.Dockerfile`, health path `/health`, and a single `1c-2g` instance. Set Auto-Deploy to **Off**. Under **Environment**, enter `QORGAN_API_KEY`, `QORGAN_DATABASE_URL`, `QORGAN_STORAGE_URL`, `QORGAN_STORAGE_BUCKET=qorgan-evidence`, and `QORGAN_STORAGE_TOKEN`. Deploy after approval. Copy the assigned HTTPS origin.
3. Create the second Docker web service using `./deploy/live.Dockerfile`, repo-root context, plan `0.5c-512mb`, `/health` and Auto-Deploy **Off**. In **Environment**, enter `QORGAN_AI_URL` with the API HTTPS origin, the same `QORGAN_API_KEY`, and a separate `QORGAN_LIVE_KEY`. Open the assigned Live HTTPS URL and authenticate with an operator label and Live password. Supabase secrets belong on the API and authorized Streamlit instance.
4. [render.yaml](../render.yaml) records the same service definitions and disables commit-triggered deployment. Use the dashboard steps for first setup because Live needs the API's assigned HTTPS origin. [Render Dashboard](https://dashboard.render.com) · [Web Services](https://render.com/docs/web-services) · [Blueprint reference](https://render.com/docs/blueprint-spec)

## 4. Deploy Streamlit

1. Open [Streamlit Community Cloud](https://share.streamlit.io/), sign in or create an account, and connect GitHub under the initial setup prompts. Click **Create app → Yup, I have an app** and select the existing GitHub repository, approved branch and `app.py`. In **Advanced settings**, choose Python 3.11. Use Streamlit's assigned HTTPS URL.
2. For the anonymous demonstration, leave **Secrets** empty and click **Deploy**. In **App settings → Sharing → Who can view this app**, select **This app is public and searchable** for the jury URL. This instance has its own isolated demo sessions and uses the pinned local CPU model for photos. For the competition workflow, open Live Demo, upload an MP4 or choose the credited sample, edit the preset on the first frame and start analysis. Check H.264 playback, then open Risk Management for the saved observations and report.
3. For real operational records, provision authorized management access at the hosting layer first. If the jury URL is public, use an independently approved branch of the same commit for a separate private Streamlit instance. Select that branch and the same `app.py` in **Create app**. In **App settings → Sharing**, select **Only specific people can view this app**, then use **Share → Invite viewers** for approved operators. Community Cloud allows one private app at a time. In the authorized deployment's **Settings → Secrets**, enter top-level TOML strings for `QORGAN_ADMIN_KEY`, `QORGAN_DATABASE_URL`, `QORGAN_STORAGE_URL`, `QORGAN_STORAGE_BUCKET`, `QORGAN_STORAGE_TOKEN`, `QORGAN_AI_URL` and the same `QORGAN_API_KEY`. Leave local evidence off. Use a host identity gate on all paths including Streamlit's media and download endpoints. Community Cloud tracks its deployment branch, so coordinate any later push with release approval. [Streamlit Dashboard](https://share.streamlit.io/) · [Sharing settings](https://docs.streamlit.io/deploy/streamlit-community-cloud/share-your-app) · [App coordinates](https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/rename-your-app) · [Deployment](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

## 5. Configure required and optional settings

Use each host's secret manager or private environment settings. In Streamlit's Secrets editor each entry is a top-level TOML string. On Render enter each variable as its own name and value. Enter database credentials and service passwords only in the relevant host's secret form or the private Supabase SQL Editor.

| Required for | Where | Settings |
| --- | --- | --- |
| Public management demo | Streamlit app → **Settings → Secrets** | No secrets required. Python 3.11 is selected in **Advanced settings**. |
| API authentication | API service → **Environment** | `QORGAN_API_KEY` with a random secret shared only by the API, Live and the authorized management service. |
| Durable API storage | API service → **Environment** | `QORGAN_DATABASE_URL`, `QORGAN_STORAGE_URL`, `QORGAN_STORAGE_BUCKET=qorgan-evidence`, and `QORGAN_STORAGE_TOKEN`. |
| Live | Live service → **Environment** | `QORGAN_AI_URL` set to the API HTTPS origin, the API's `QORGAN_API_KEY`, and an independent `QORGAN_LIVE_KEY`. |
| Private management and video upload | Private Streamlit app → **Settings → Secrets** | The same four database and storage settings, `QORGAN_AI_URL`, `QORGAN_API_KEY`, and an independent `QORGAN_ADMIN_KEY`. Restrict viewer access and use host-level authorization for media routes too. |

Optional settings include `SITEGUARD_DEVICE=cpu` to pin the main app's inference device, a separate test workspace token in API-only `QORGAN_WORKSPACE_TOKENS`, and Telegram variables after approval. Leave CORS disabled for the jury setup because Live calls the API server-to-server. Hosted instances use the published checkpoint and private bucket. The local database path, checkpoint override, local evidence directory, and FFmpeg override are for explicitly managed environments.

## 6. Alternative container hosts

### Fly.io always-on setup

1. Open the [Fly.io dashboard](https://fly.io/dashboard), sign in or create an account, install the official `flyctl` CLI, and use `fly auth login`. Run setup from a clean export of the approved GitHub commit. Create two named apps in the approved organization using `fly apps create APP_NAME`, substituting distinct available names. [Fly launch](https://fly.io/docs/launch/create/) · [CLI](https://fly.io/docs/flyctl/)
2. Create separate local Fly config files for each app. Use the template below and set the Live file's Dockerfile to `deploy/live.Dockerfile` and memory to `512mb`. Start with a region validated from the presentation network. `iad` is the low-price example.

   ```toml
   app = "your-available-api-app-name"
   primary_region = "iad"

   [build]
   dockerfile = "deploy/api.Dockerfile"

   [env]
   PORT = "10000"

   [http_service]
   internal_port = 10000
   force_https = true
   auto_stop_machines = "off"
   auto_start_machines = true
   min_machines_running = 1

   [http_service.http_options]
   idle_timeout = 125

   [[http_service.checks]]
   interval = "30s"
   timeout = "5s"
   grace_period = "30s"
   method = "GET"
   path = "/health"

   [[vm]]
   cpu_kind = "shared"
   cpus = 1
   memory = "2gb"
   ```

3. Import the API variables from section 5 using `fly secrets import --stage -a API_APP` through a private command input stream. Deploy from the repository root with `fly deploy --remote-only --ha=false --config fly.api.toml`. Verify the assigned API HTTPS origin. Import the Live variables with that API origin, then run the equivalent deploy command for `fly.live.toml`. Check **Machines** in each app for one running instance and **Certificates** for HTTPS. No developer process is needed after the remote build. [Secrets](https://fly.io/docs/apps/secrets/) · [Configuration](https://fly.io/docs/reference/configuration/)

### Cloud Run free-allowance rehearsal

1. Open [Google Cloud Console](https://console.cloud.google.com/), sign in with a Google account, select **New project** and choose an approved billing account. Set a budget alert under **Billing → Budgets & alerts**. Alerts notify and do not impose a hard spending cap.
2. Open **Cloud Shell** (the terminal icon in the console), choose the approved Google Cloud project, and clone the reviewed GitHub branch there. From the repo root, make two clean temporary build contexts using the commands below. Using a root Dockerfile in each clean export keeps the Docker build context outside the original repository while preserving its relative paths.

   ```sh
   qorgan_api_src=$(mktemp -d)
   qorgan_live_src=$(mktemp -d)
   git archive HEAD | tar -x -C "$qorgan_api_src"
   git archive HEAD | tar -x -C "$qorgan_live_src"
   cp "$qorgan_api_src/deploy/api.Dockerfile" "$qorgan_api_src/Dockerfile"
   cp "$qorgan_live_src/deploy/live.Dockerfile" "$qorgan_live_src/Dockerfile"
   gcloud run deploy qorgan-ai-api --source "$qorgan_api_src" --region us-central1 \
     --allow-unauthenticated --port 8080 --cpu 1 --memory 2Gi --timeout 120 \
     --no-cpu-throttling --min-instances 1 --max-instances 1
   gcloud run deploy qorgan-ai-live --source "$qorgan_live_src" --region us-central1 \
     --allow-unauthenticated --port 8080 --cpu 1 --memory 512Mi --timeout 120 \
     --cpu-throttling --min-instances 0 --max-instances 1
   ```

3. Open **Cloud Run → Services**, click each service, then **Edit & deploy new revision → Variables & Secrets**. Use Secret Manager references for the required variables from section 5 and grant the service identity access to its referenced secrets. The ingress must accept requests so Qorgan's application-level bearer and operator controls can authenticate them. Copy the API's assigned `run.app` HTTPS origin into Live's `QORGAN_AI_URL`. Keep inputs and completed MP4 files below 32 MiB and lower the API minimum back to zero when finished. Check build, registry and egress usage separately. [Source deployment](https://docs.cloud.google.com/run/docs/deploying-source-code) · [Secret setup](https://docs.cloud.google.com/run/docs/configuring/services/secrets)

## 7. Accept the deployment from a second device

- Open the three assigned HTTPS origins. Check public photo inference, Live Demo upload and playback, Kazakh by default, and Russian and English navigation. Confirm separate anonymous browser sessions have separate history.
- Visit the API's HTTPS `/health` URL and expect HTTP 200 with `{"status":"ok"}`. An unauthenticated request to `/api/v1/models` should return HTTP 401 once the API key is configured. Confirm Live asks for operator authentication and the browser receives no API or Supabase secrets.
- Unlock the authorized management workspace and create clearly labeled acceptance records. Reopen the browser, re-authenticate and check the same IDs. Repeat after restarting and redeploying both the management app and API. Confirm a separate API token cannot access the first workspace's job, results or evidence.
- Submit a short authorized MP4. Test progress, annotated replay and report downloads. After completion, restart the API and verify the completed video and report can still be obtained. Verify 202 submission and recovery of completed jobs at the chosen plan size.
- Run **Construction video** in Live and check that the sampled overlay and counters update. Stop and check media cleanup. Test an authorized HTTPS webcam, select a registered site, enable saved proposals and verify they can be selected as evidence in the management risk register. Confirm demo replay creates no operational rows.

### Optional Telegram acceptance

- Test the optional Telegram configuration only after the approved users have opted in and the owner authorizes an actual send. Open [@BotFather](https://t.me/BotFather), send `/newbot`, choose the bot name and username, and store its token in the authorized management app's Secrets. Ask recipients to start the bot or add it to the approved private group. Retrieve only those numeric chat IDs using [getUpdates](https://core.telegram.org/bots/api#getupdates) on a trusted machine without putting the token in a browser URL or shell history. Set `QORGAN_TELEGRAM_TOKEN` and comma-separated `QORGAN_TELEGRAM_CHAT_IDS`. Set `QORGAN_WEBSITE_URL` to the public HTTPS URL. Set `QORGAN_TELEGRAM_MEDIUM=1` only if the approved scope also includes medium-risk alerts. Set `QORGAN_TELEGRAM_COOLDOWN` in seconds if the default 300 needs changing. In **Risk Management → Telegram**, use **Test bot connection** to verify the token. To send an approved message, explicitly authorize delivery in the panel and verify the notification history. [Telegram bot setup](https://core.telegram.org/bots/features)

Local verification is recorded in [Recovery status](RECOVERY_STATUS.md). Cloud acceptance starts after approval and configured credentials.
