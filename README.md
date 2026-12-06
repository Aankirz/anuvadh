# Anuvadh

Anuvadh is a two-device customer support demo. The rep calls the customer from the browser (a direct browser-to-browser voice call), and each side's speech is captioned live in the chosen language. Typing still works. The rep sees the conversation, order details, relevant company policies, and suggested replies. The rep can confirm a demo refund request or escalation. Demo actions save a case reference for the call.

The company, customer records, orders, and policies in this repo are fictional. Speech turns are shown as transcripts in the spoken language. The two people can hear each other in person or on a separate call.

## Architecture

![Anuvadh architecture: two browsers on a WebRTC call, the Cloud Run backend sending each microphone to Gemini Live for captions and spoken translation, Gemini Flash Lite and ADK for text translation and next steps, DLP and Gemini for hiding personal data, and the QuickBite CRM](docs/architecture.png)

### System overview

```mermaid
flowchart LR
    subgraph Browsers["Browsers"]
        Rep["Rep desk<br/>/support"]
        Cust["Customer call<br/>/customer"]
        Mgr["Insights<br/>/insights"]
        Mic["pcm-worklet.js<br/>mic → 16-bit PCM, 100 ms chunks"]
    end

    subgraph Vercel["Vercel (Next.js static export)"]
        Web["web/ pages and components<br/>polls the call every 0.8 s"]
        Proxy["/api/* rewrite"]
    end

    subgraph CloudRun["Cloud Run: anuvadh (asia-south1), FastAPI"]
        API["server/app.py<br/>REST endpoints + audio WebSocket"]
        Speech["speech.py<br/>live captions"]
        Lookup["lookup.py + intents.py<br/>intent → evidence"]
        Food["food_safety.py"]
        Guide["guidance.py<br/>next step, reply draft, case actions"]
        Gem["gemini.py<br/>ADK fallback agent"]
        Wrap["wrapup.py<br/>summary, outcome, scorecard"]
        Ins["insights.py<br/>manager metrics"]
        Sess["sessions.py<br/>call state"]
        Evid["evidence.py<br/>customers, orders, policies"]
    end

    subgraph Google["Google Cloud"]
        GLive["Gemini Live API<br/>gemini-3.5-transcribe-live"]
        STT["Speech-to-Text V2<br/>chirp_3 (fallback)"]
        GFlash["Vertex AI Gemini<br/>gemini-3.5-flash-lite"]
        FS[("Firestore<br/>anuvadh_calls<br/>anuvadh_call_history")]
        SQL[("Cloud SQL PostgreSQL<br/>customers, orders")]
        VAS[("Vertex AI Search<br/>policy documents")]
    end

    Rep & Cust & Mgr --> Web
    Web --> Proxy --> API
    Rep <-. "WebRTC voice (STUN), signalled via /voice" .-> Cust
    Mic -- "WebSocket /api/calls/{code}/audio<br/>(direct to Cloud Run)" --> API

    API --> Speech
    Speech -- "SPEECH_MODEL=gemini-*" --> GLive
    Speech -. "SPEECH_MODEL=chirp_3" .-> STT
    Speech -- "order-number fix (rare)" --> GFlash
    API --> Lookup --> Food
    Lookup --> Evid
    Lookup -- "no keyword match" --> Gem --> GFlash
    Gem -- "tools: customer, order, policy" --> Evid
    API --> Guide
    API --> Wrap
    API --> Ins
    API --> Sess --> FS
    Evid --> SQL
    Evid --> VAS
    Ins --> Sess
```

Local mode (`ANUVADH_MODE=local`) swaps the Google services for in-memory sessions and the JSON files in `data/`, uses keyword search instead of the Gemini fallback agent, and turns live captions off. No support key is needed.

### A live call, step by step

```mermaid
sequenceDiagram
    autonumber
    actor C as Customer browser
    participant W as Web app (Vercel)
    participant A as FastAPI (Cloud Run)
    participant G as Gemini Live
    participant F as Firestore
    participant E as Cloud SQL + Vertex AI Search
    participant L as Gemini Flash Lite
    actor R as Rep browser

    R->>A: POST /api/calls (customer, support key)
    A->>F: create call (code, tokens)
    A-->>R: call code
    C->>A: POST /api/join (code)
    R->>A: POST /api/calls/{code}/voice (WebRTC offer)
    C->>A: POST /api/calls/{code}/voice (WebRTC answer)
    Note over R,C: direct voice call (WebRTC, browser to browser)

    C->>A: WebSocket /audio: start (token, language, 48 kHz)
    A->>E: customer's latest order (for hints)
    A->>G: open session (SMART mode, hints)
    loop every 100 ms while the mic is on
        C->>A: PCM chunk
        A->>G: audio
        G-->>A: interim words
        A-->>C: {"type":"interim"} grey preview
    end
    G-->>A: finished phrase (after a pause)
    A->>F: save turn
    A-->>C: {"type":"saved"}
    A->>E: lookup: intent → order, refund and policy evidence
    opt no keyword intent
        A->>L: ADK agent with customer, order and policy tools
    end
    A->>F: save lookup + guidance
    R->>W: poll GET /api/calls/{code} every 0.8 s
    W->>A: proxied request
    A-->>R: turns, Agent assist (next step, reply draft), live checklist
    R->>A: POST /actions (demo refund / escalation)
    R->>A: POST /wrapup (confirmed outcome, notes)
    A->>F: save call history (feeds /insights)
```

## Choose how to run it

| Goal | Mode | What you need |
| --- | --- | --- |
| Develop the screens or run the scripted test cases | Local | Git, Python 3.12, Node.js 22 or later, and npm. No Google account or key required. |
| Try a real microphone with your phone and laptop | Team Cloud Run deployment | The service URL and the support access key from the team project. |
| Run the real Google services from your workstation | Local app with Google Cloud | Project access, Google Cloud CLI, Application Default Credentials, database access, and the support access key. |
| Deploy to a different Google Cloud project | New cloud deployment | Project and billing access, the resources and permissions below, and the support access key. |

## Run locally

From a terminal, clone the repository and open it.

```text
git clone https://github.com/Yh010/anuvadh.git
cd anuvadh
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix web install
npm.cmd --prefix web run build
$env:ANUVADH_MODE = 'local'
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

If `py` is unavailable and `python --version` reports Python 3.12, use `python -m venv .venv` instead.

### macOS and Linux

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix web install
npm --prefix web run build
ANUVADH_MODE=local .venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

1. Open [the support desk](http://localhost:8000/support/) and [the customer screen](http://localhost:8000/customer/) in separate tabs. Open [the configuration endpoint](http://localhost:8000/api/config) to check that it reports `"mode": "local"`.
2. Select **Lakshmi Rao**, click **Start call**, then enter the displayed code on the customer screen and click **Join call**. You can also use **Copy join link**.
3. Type a message from the customer tab. The rep sees the transcript and simulated lookup results. The support desk’s **Play missing-order turn** and **Play refund follow-up** buttons can also populate a local conversation.
4. Send a reply from the support desk. Both tabs should show it. Agent notes, drafts, order facts, and case controls stay on the rep screen.
5. Rebuild the Next.js frontend after changes to `web/`. Restart Uvicorn after backend changes, or add `--reload` during development. The backend serves the built frontend from `web/out`.

Local mode is for typed and scripted turns. It stores calls in memory, so restarting the server clears them. A phone treats `localhost` as the phone itself. Use the shared **HTTPS** Cloud Run deployment for a two-device voice call.

## Deploy the frontend to Vercel

Same setup as simbian-internal-tools. Vercel's Git deploys are off (`web/vercel.json`).
- **Pull requests** run `.github/workflows/pull-request.yaml`: backend tests, `npm audit` and the frontend build, with no secrets and no preview deploy. One result comment on the PR is updated in place.
- **A push to `main`** runs `.github/workflows/production.yaml`, which builds and deploys `web/` with the Vercel CLI.

The backend stays on Cloud Run. Vercel forwards `/api/*` to it. Live captions connect to it directly, because Vercel does not forward WebSockets.

One-time setup, in the GitHub repository settings (needs admin):
1. Secrets: `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` (from `vercel link` in `web/`, then `web/.vercel/project.json`).
2. Variable: `ANUVADH_API_ORIGIN`, the Cloud Run URL, for example `https://anuvadh-xxxx.asia-south1.run.app` (no trailing slash).

## Use the team’s deployed app

1. Sign in to the [Google Cloud Console](https://console.cloud.google.com/) and select the team’s **anuvadh** project. Copy its actual **project ID** from the project picker.
2. Open **Cloud Run → Services → anuvadh**. Copy the **Service URL** and add `/support/` to open the rep screen.
3. Open **Security → Secret Manager → anuvadh-support-key → Versions**. Ask the project owner for permission to access this specific secret if you can see the secret but cannot access its value. Enter the enabled version’s value into **Support access key**. Anyone testing the customer side only needs the join link.
4. Start a call, click **Copy join link**, and open it on the phone. On each device, select the language you’ll speak. The rep clicks **Call customer**, the customer taps **Answer**, and both allow microphone access. Each finished phrase appears as a turn and updates Agent assist. Either side can hang up; the rep can call again.

   With either Hindi or English selected, you can switch between the two mid-sentence. The live preview comes from Google Speech-to-Text. After you tap **Finish speaking**, Gemini Transcribe checks the complete recording and saves the bilingual result. Hindi can appear in Roman script. Try saying “Maine payment kar diya hai but I still need my refund reference number” and check that both screens show both parts in the saved turn.

5. Under **Agent assist**, read **Recommended action** or **What to check**, then the suggested reply and its sources. **Use in reply** fills the composer. **Send reply** shares the message with the phone.

### Credentials and where to get them

| Credential or setting | Where to find it | How it’s used |
| --- | --- | --- |
| Google Cloud sign-in | Your team’s Google account with access to the project | The Console, Google Cloud CLI, and your local Cloud credentials. Signing in alone does not grant project roles. |
| Local Application Default Credentials (ADC) | Run `gcloud auth application-default login` on your own machine | Lets the local backend call Gemini on Vertex AI, Speech-to-Text, Firestore, Vertex AI Search, and Cloud SQL. |
| `SUPPORT_DEMO_KEY` | **Secret Manager → anuvadh-support-key → Versions** in the team project | Gates creation of cloud-mode support calls. Use it only in the rep’s form or your ignored local `.env`. |
| Cloud SQL IAM username | **Cloud SQL → instance → Users** | An IAM human user uses their Google email. A PostgreSQL service-account username is the service-account email with the `.gserviceaccount.com` suffix removed. |
| PostgreSQL owner credential | From the authorized project owner for a new database, or the password chosen when creating the instance | Used only to seed tables and grant read access. The app runtime uses IAM database authentication. |
| Gemini API key | No separate key needed for this setup | The app uses Vertex AI with ADC locally and a service account on Cloud Run. |

Keep secret values, ADC files, service-account keys, and database passwords out of Git, chat, screenshots, and build logs. The project owner can share access through Google Cloud IAM. [Google Cloud ADC setup](https://docs.cloud.google.com/docs/authentication/provide-credentials-adc) · [Cloud SQL IAM users](https://docs.cloud.google.com/sql/docs/postgres/add-manage-iam-users)

## Run locally with the real Google services

First finish the local frontend build above. For an existing Google Cloud project, ask its owner for the required access. You need permission to use the project as a quota project, to call the Google services, and to read the demo database through a matching Cloud SQL IAM database user. An account with permission to view the Console may still lack those permissions. [Set up local ADC](https://docs.cloud.google.com/docs/authentication/provide-credentials-adc)

Run the following commands, replacing `YOUR_PROJECT_ID`.

```text
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```

| Variable | Value to use |
| --- | --- |
| `ANUVADH_MODE` | `cloud` |
| `GOOGLE_CLOUD_PROJECT` | The project ID from the Console project picker. |
| `GOOGLE_CLOUD_LOCATION` | `global` for the demo Gemini setup. |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite`, the model used by the demo. |
| `CLOUD_SQL_INSTANCE` | **Cloud SQL → instance → Overview → Connection name**. Format `PROJECT_ID:REGION:INSTANCE_NAME`. |
| `CLOUD_SQL_USER` | The IAM database username corresponding to your local ADC identity. |
| `CLOUD_SQL_DATABASE` | `anuvadh` or the PostgreSQL database you seeded. |
| `SEARCH_LOCATION` | `global` if you used the provided provisioning script. |
| `SEARCH_SERVING_CONFIG` | The full serving config printed by `scripts/provision-search.py`. |
| `SPEECH_MODEL` | `gemini-3.5-transcribe-live` (default): live captions with word-by-word previews. `chirp_3` with `SPEECH_LOCATION=us` also works. |
| `TRANSLATE_MODEL` | `gemini-3.5-live-translate-preview` (default): each person hears the other interpreted into their language. Set it empty to turn spoken translation off; on-screen translations still use `GEMINI_MODEL`. |
| `PII_MASKER` | `google` (default): personal data in the saved call record and history is masked by Sensitive Data Protection (ids, cards, emails) plus `GEMINI_MODEL` (names, addresses) plus Indian-format rules. `dlp` skips Gemini; `regex` uses the rules only. The live call is not masked. Accuracy: [bench/results/pii.md](bench/results/pii.md). `DLP_LOCATION` (default `global`) can be set to `asia-south1`. |
| `SUPPORT_DEMO_KEY` | The team secret’s value. |

**Windows**

```powershell
Copy-Item .env.example .env
# Edit .env with the values above before running these commands.
Remove-Item Env:ANUVADH_MODE -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -m pip install -r requirements-cloud.txt
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000 --env-file .env
```

**macOS and Linux**

```bash
cp .env.example .env
# Edit .env with the values above before running these commands.
unset ANUVADH_MODE
.venv/bin/python -m pip install -r requirements-cloud.txt
.venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8000 --env-file .env
```

Check [the local configuration endpoint](http://localhost:8000/api/config) for `"mode": "cloud"`. Use separate tabs on that workstation. If a corporate network blocks the database connector or Google APIs, use the team’s Cloud Run deployment for end-to-end testing.

## Provision a new Google Cloud project

Use this section only when the team needs a new environment. Cloud services can incur charges. Google may offer a 30-day Cloud SQL trial for eligible projects. Keep this environment on fictional data. [Cloud SQL trial terms](https://docs.cloud.google.com/sql/docs/postgres/free-trial-instance)

### 1. Enable the APIs and create the runtime identity

Select the new project and enable billing. Run the following commands with the project selected in `gcloud`.

```text
gcloud services enable run.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com aiplatform.googleapis.com speech.googleapis.com firestore.googleapis.com sqladmin.googleapis.com discoveryengine.googleapis.com storage.googleapis.com secretmanager.googleapis.com iam.googleapis.com iamcredentials.googleapis.com dlp.googleapis.com
gcloud iam service-accounts create anuvadh-runtime --display-name="Anuvadh runtime"
gcloud iam service-accounts create anuvadh-builder --display-name="Anuvadh image builder"
```

In **IAM & Admin → IAM**, grant `anuvadh-runtime` the following project roles. Use the whole service-account email, `anuvadh-runtime@PROJECT_ID.iam.gserviceaccount.com`, when adding the Google Cloud IAM principal.

| Role | ID |
| --- | --- |
| Vertex AI User | `roles/aiplatform.user` |
| Cloud Speech Client | `roles/speech.client` |
| Datastore User | `roles/datastore.user` |
| Cloud SQL Client | `roles/cloudsql.client` |
| Cloud SQL Instance User | `roles/cloudsql.instanceUser` |
| Discovery Engine Viewer | `roles/discoveryengine.viewer` |
| DLP User | `roles/dlp.user` |

Grant the person deploying permission to use the build and runtime service accounts as appropriate. The runtime account gets **Secret Manager Secret Accessor** on the support key secret in step 5. [Cloud Build service-account setup](https://docs.cloud.google.com/build/docs/securing-builds/configure-user-specified-service-accounts) · [Cloud Run secrets](https://docs.cloud.google.com/run/docs/configuring/services/secrets)

### 2. Create Firestore

Create the **default** Firestore database in **Native mode**. Choose your demo region, for example Mumbai (`asia-south1`). In **Firestore → Time-to-live**, enable a TTL policy for collection group `anuvadh_calls`, field `expires_at`. The app rejects expired calls after 30 minutes. Firestore removes the stored session through the TTL policy.

### 3. Provision PostgreSQL and load the demo data

1. Create a Cloud SQL for **PostgreSQL** instance, ideally in the same region as Cloud Run. Enable the `cloudsql.iam_authentication=on` database flag. The default configuration here uses the Cloud SQL connector with the instance’s public IP. The connector handles the authenticated connection.
2. In the instance’s **Databases** tab, create a database named `anuvadh`.
3. Under **Users**, add `anuvadh-runtime@PROJECT_ID.iam.gserviceaccount.com` as an IAM service-account user. For a CLI setup, Cloud SQL for PostgreSQL takes the shortened database username.

```text
gcloud sql databases create anuvadh --instance=INSTANCE_NAME
gcloud sql users create anuvadh-runtime@PROJECT_ID.iam --instance=INSTANCE_NAME --type=cloud_iam_service_account
```

4. Install the cloud Python dependencies and authenticate with ADC. Run `python scripts/seed.py` from the repo root, using the project’s virtual environment. Execute the printed SQL as the database owner against `anuvadh`. You can use a PostgreSQL client or Cloud SQL Studio if enabled. The script creates and loads the fictional customer and order tables. It can be run again to update the fixtures.
5. Grant the runtime user read access, replacing `PROJECT_ID`. Run these statements in the `anuvadh` database.

```sql
GRANT CONNECT ON DATABASE anuvadh TO "anuvadh-runtime@PROJECT_ID.iam";
GRANT USAGE ON SCHEMA public TO "anuvadh-runtime@PROJECT_ID.iam";
GRANT SELECT ON customers, orders TO "anuvadh-runtime@PROJECT_ID.iam";
```

6. If your workstation supports direct connector access, `scripts/seed-cloud-sql.py` can run both the seed and the grants. Run it with `PROJECT_ID:REGION:INSTANCE_NAME anuvadh anuvadh-runtime@PROJECT_ID.iam --password-file PATH_OUTSIDE_THE_REPO`. The password file must contain the PostgreSQL `postgres` credential and stay outside the repo. The seed script gives the runtime account read access only. [Cloud SQL connectors](https://docs.cloud.google.com/sql/docs/postgres/connect-connectors)

### 4. Index the policy knowledge base

Authenticate as a principal allowed to create or update the search app and load documents. From the project root, run this with the virtual environment’s Python.

```text
python scripts/provision-search.py PROJECT_ID
```

The script creates the global `anuvadh-policies` data store and `anuvadh-policy-search` search app if needed, updates the schema, and indexes [the policy fixtures](data/policies.json). Copy the printed path into `SEARCH_SERVING_CONFIG`. If a new policy is missing right after import, wait for indexing to finish and confirm it in the Search app before testing the UI. [Create a search data store](https://docs.cloud.google.com/generative-ai-app-builder/docs/create-data-store-es)

### 5. Save the support key and deploy Cloud Run

1. In **Secret Manager**, create `anuvadh-support-key` with a strong, randomly generated value. Grant Secret Accessor on this secret to the runtime service account. Keep a value you can retrieve in Secret Manager for the rep’s sign-in form.
2. In **Artifact Registry**, create a Docker repository named `anuvadh` in your deployment region. Give `anuvadh-builder` **Artifact Registry Writer** on that repository and **Logs Writer** in the project. Give the builder **Storage Object Viewer** on the Cloud Build source bucket, typically `gs://PROJECT_ID_cloudbuild`. If the bucket doesn’t exist yet, create it first or specify an existing project-owned bucket with `--gcs-source-staging-dir`.
3. Create an ignored `cloud.env.yaml` in the repo root. Use the same settings table as above, with the runtime’s Cloud SQL IAM username. Use a YAML mapping, with one `KEY: value` per line. Leave `SUPPORT_DEMO_KEY` out of this file because Cloud Run injects it from Secret Manager. See [the env template](.env.example) for the variable names.
Example `cloud.env.yaml` for the default resource names:

```yaml
ANUVADH_MODE: "cloud"
GOOGLE_CLOUD_PROJECT: "YOUR_PROJECT_ID"
GOOGLE_CLOUD_LOCATION: "global"
GEMINI_MODEL: "gemini-3.5-flash-lite"
CLOUD_SQL_INSTANCE: "YOUR_PROJECT_ID:REGION:INSTANCE_NAME"
CLOUD_SQL_USER: "anuvadh-runtime@YOUR_PROJECT_ID.iam"
CLOUD_SQL_DATABASE: "anuvadh"
SEARCH_LOCATION: "global"
SEARCH_SERVING_CONFIG: "projects/YOUR_PROJECT_ID/locations/global/collections/default_collection/engines/anuvadh-policy-search/servingConfigs/default_search"
SPEECH_MODEL: "gemini-3.5-transcribe-live"
TRANSLATE_MODEL: "gemini-3.5-live-translate-preview"
```

4. In the commands below replace `PROJECT_ID`, `REGION`, and `RELEASE_TAG`. Run them from the repo root. Use a new release tag for each revision.

```text
gcloud builds submit --project=PROJECT_ID --config=cloudbuild.yaml --service-account=projects/PROJECT_ID/serviceAccounts/anuvadh-builder@PROJECT_ID.iam.gserviceaccount.com --substitutions=_IMAGE=REGION-docker.pkg.dev/PROJECT_ID/anuvadh/support:RELEASE_TAG
gcloud run deploy anuvadh --project=PROJECT_ID --region=REGION --image=REGION-docker.pkg.dev/PROJECT_ID/anuvadh/support:RELEASE_TAG --service-account=anuvadh-runtime@PROJECT_ID.iam.gserviceaccount.com --allow-unauthenticated --min-instances=0 --max-instances=2 --timeout=150 --memory=1Gi --env-vars-file=cloud.env.yaml --set-secrets=SUPPORT_DEMO_KEY=anuvadh-support-key:latest
```

5. Open the Cloud Run **Service URL** and check `/api/config`. It should report cloud mode and return the fictional customer list. Open `/support/` on the laptop and use the join link on the phone. The service URL is accessible to browsers. Starting a rep call requires the support key, and an active call uses distinct rep and customer session credentials.

## QuickBite CRM and order sandbox

`crm/` is a small stand-in for QuickBite’s CRM and order system, a separate FastAPI app. When Anuvadh is given its URL, customers and orders come from it instead of Cloud SQL (policies still come from Vertex AI Search), and actions taken on the call create real records in it:

- **Live orders.** Each order has a placed time and a status timeline (Placed → Preparing → Out for delivery → Delivered, or Marked delivered, or stuck on the road). Its status is worked out from the clock on every read, so an order changes during a demo call. Agent assist shows the status as of the latest lookup.
- **Refunds.** Confirming **Initiate refund** also creates a CRM refund. It starts as `pending_review` and is `approved` three minutes later.
- **Tickets.** Confirming **Escalate** creates a supervisor ticket, and saving the wrap-up creates the call’s ticket. The CRM id shows next to the record in Agent assist and on the wrap-up ticket.
- **CRM down.** The action or wrap-up is still saved in the call, marked `crm_status: "failed"` (shown as **Not sent to CRM**). Only the error type is logged.

The fixture customers and orders in `data/` are loaded on start-up with the same ids (`QB-C101`, `QB-1042`, …), so the scenarios below work unchanged. Every request needs `Authorization: Bearer CRM_API_KEY`.

| Endpoint | What it does |
| --- | --- |
| `GET /customers`, `GET /customers/{id}` | Customer list and profile. |
| `GET /customers/{id}/orders` | The customer’s orders, newest first, with live `status`, `status_at` and the `timeline` so far. |
| `GET /orders/{id}` | One order. |
| `POST /refunds` | `order_id`, `amount_inr`, `reason`, `call_code` → refund with `id` (`RFD-…`) and `status`. |
| `POST /tickets` | `customer_id`, `team`, `priority`, `sla_hours`, `title`, `orders`, `summary`, `call_code` → ticket with `id` (`TCK-…`). |
| `GET /tickets?call_code=` | Tickets raised from one call. |
| `GET /customers/{id}/history` | The customer’s `refunds` and `tickets`. |
| `POST /sandbox/orders` | `customer_id`, `scenario` (`new_order`, `on_the_way`, `delivered_missing`, `late`), optional `item` and `amount_inr` → a fresh live order that becomes the customer’s latest. |

Run both locally (two terminals, from the repo root):

```bash
CRM_API_KEY=dev-crm-key .venv/bin/python -m uvicorn crm.main:app --host 127.0.0.1 --port 8100
CRM_URL=http://127.0.0.1:8100 CRM_API_KEY=dev-crm-key ANUVADH_MODE=local .venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

Start a demo from a known state, then open a call for that customer:

```bash
curl -s -X POST http://127.0.0.1:8100/sandbox/orders -H 'Authorization: Bearer dev-crm-key' \
  -H 'Content-Type: application/json' -d '{"customer_id": "QB-C105", "scenario": "on_the_way"}'
```

| Variable | Where | Value |
| --- | --- | --- |
| `CRM_URL` | Anuvadh | The CRM base URL, no trailing slash. Unset keeps Cloud SQL (cloud) or the JSON fixtures (local). |
| `CRM_API_KEY` | Both | The shared bearer key. Production reads it from Secret Manager secret `anuvadh-crm-key`. The CRM refuses to start without it. |
| `ANUVADH_MODE`, `GOOGLE_CLOUD_PROJECT` | CRM | `cloud` and the project ID store rows in Firestore collections `crm_customers`, `crm_orders`, `crm_refunds`, `crm_tickets`. Otherwise rows live in memory. |
| `APP_MODULE` | CRM container | `crm.main:app`. The CRM runs from the same image as Anuvadh. |

## Test the app end to end

### Automated backend checks

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

On macOS or Linux, use `.venv/bin/python` in place of the Windows path. Run the tests with local mode selected and no cloud environment file loaded. The suite checks the shared transcript, call security, ordering, audio transport, lookup failures, policy decisions, and case actions.

### Manual scenarios

Start a fresh call for each row. Leave the previous call from both tabs before pairing again. Type the examples first, then repeat them with microphones on the hosted deployment. Check which language is selected before speaking.

| Scenario | Exact input or action | Expected behavior |
| --- | --- | --- |
| Two-way conversation | Phone says “My order didn’t arrive.” Laptop sends “I’ll check your delivery.” | Both screens show both turns. The rep sees the order and policy sources. |
| Eligible refund | Select **Lakshmi Rao**. Phone says “My order didn’t arrive and I paid for it.” Laptop says “I’ll initiate a refund.” | Agent assist shows order **QB-1042**, ₹349, and **Initiate refund**. Open it, check both verifications, and confirm to receive an **RF-…** reference. |
| Refund timing | After confirming the refund, the phone asks “When will I receive my refund?” or **मुझे रिफंड कब मिलेगा?** | The rep’s draft cites the saved reference and pending status. It gives a payment date only if one is confirmed. |
| Supervisor review | Select **Srinivas Reddy**. Phone reports a missing order. Laptop says “I’ll initiate a refund.” | Order **QB-2048**, ₹529, appears. The Standard-member case offers **Escalate matter**. Confirming records the demo case with an **ESC-…** reference. |
| Food-safety escalation | In a fresh call, phone says “I found a cockroach in my food.” | **Recommended action** says to escalate immediately and shows the food-safety policy and **Escalate matter**. |
| Withdraw the complaint | Phone says “I was just joking. I don’t want to escalate the matter.” | The action disappears and the draft acknowledges the correction and invites feedback. If an escalation was already confirmed, its record stays visible to the rep. |
| Direct order-number question | In Srinivas’s call, phone asks **मेरा ऑर्डर नंबर क्या है?** | The draft says “Your order number is QB-2048.” |
| Wrong customer’s order | In Srinivas’s call, phone types “Check order QB-1042.” | Lakshmi’s order is hidden and the rep is asked to confirm the number. |
| Unrelated turn | After an order lookup, phone asks “How far away is Mars?” | Context for the unrelated turn clears. Previously recorded cases remain visible to the rep. |
| Microphone pause | Say a phrase, pause for 5–8 seconds, say another phrase, then tap **Finish speaking**. Try both roles. | The mic continues through the pause, and both clauses appear in the transcript. |
| Live call checklist | During any call, watch **Call checklist** in Agent assist while the rep greets, apologises, reads the order number and records the action. | Items tick off as they happen (7/7 for a well-handled call). **Next:** names the first open item. |
| Wrap up and ticket | After the refund call, end the call or click **Wrap up**. Change the outcome, add a note, then **Save and raise ticket**. | The summary, outcome, ticket (team, priority, reply-within time) and quality score are drafted. Changing the outcome changes the ticket. The desk confirms the saved ticket. |
| Insights | Open **Insights** after saving a few calls with different outcomes. | Resolution rate, handle time, after-call work time, why calls stay open, coaching focus and languages come from the saved calls. Select a call to see its summary, ticket, checks and transcript. |
| Privacy and reconnect | Refresh both screens in the same tabs and try the join link in a third browser. | The original tabs resume. The phone has no internal cards or action buttons. A second customer cannot join the same call. |

Test refund and escalation controls with fictional orders only. A case is created when the rep clicks **Confirm**. The app records the demo request and does not transfer money.

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| Support page returns **503** locally | Build the frontend and restart Uvicorn so it mounts `web/out`. |
| No call button or access denied | `/api/config` must return cloud mode. Open via HTTPS for testing from a phone. Allow microphone access in the browser and choose the spoken language. |
| Google API returns **403** | Check project selection, enabled APIs, ADC, and quota project. Then check the specific permission for the call that failed. |
| Cloud SQL login fails | Ensure IAM database auth is enabled, the username matches the ADC or runtime identity, and database grants exist. Confirm the connector can reach the Cloud SQL API and the instance. |
| Search returns no policy | Verify `SEARCH_SERVING_CONFIG`, check that the script imported the documents, and confirm that indexing has completed. |
| Phone shows an earlier call | Click **Leave call** on both screens, then open the new join link. The app restores the current call from each tab’s session storage. |
| Rep cannot start a cloud call | Check the support key’s enabled version in Secret Manager and the Cloud Run secret configuration. |
| Cloud SQL demo stops returning data | Check the instance state and trial expiration in **Cloud SQL → instance → Overview**. |
| Agent assist fails or gives the wrong advice | In Cloud Run logs, check whether lookup failed or returned no match. Record the exact words, selected language, demo customer, order shown, suggested reply, and action buttons. |

## Speed and noise benchmark

`bench/latency.py` runs the production audio path: one microphone stream feeding Gemini Live captions and Gemini
Live Translate at the same time. It covers English, Hindi, Kannada and Telugu calls, clean and under made-up
call-center chatter and street traffic at 10, 5 and 0 dB. Each run goes through two audio paths: the raw
microphone, and the browser path (the app's 200 Hz rumble filter plus noise reduction like Chrome's).

```bash
GOOGLE_CLOUD_PROJECT=<project> .venv/bin/python -m bench.latency   # needs ffmpeg; writes bench/results/latency.md
```

Latest results, browser path (medians, times from the start of speech):

| Noise | First caption word | Phrase saved after speech ends | Translated voice starts | Caption error | Order no. kept in translation |
|---|---|---|---|---|---|
| clean | 1.1 s | 2.0 s | 3.4 s | 10.6% | 4/4 |
| call-center 5 dB | (background talk captured) | 2.0 s | 1.8 s | 6.1% | 3/4 |
| street 5 dB | 1.4 s | 1.9 s | 3.6 s | 17.0% | 4/4 |
| street 0 dB | 1.1 s | 1.6 s | 1.6 s | 1.2% | 2/4 |

Known gap: other people talking near the caller are captioned and translated as if they were the caller.

## Where to continue development

| Area | Start here |
| --- | --- |
| Rep desk and customer call screens | [web/components/desk/rep-desk.jsx](web/components/desk/rep-desk.jsx), [web/components/desk/customer-call.jsx](web/components/desk/customer-call.jsx) |
| Call state, polling and the reply composer | [web/hooks/use-call-session.js](web/hooks/use-call-session.js), [web/components/desk/conversation.jsx](web/components/desk/conversation.jsx), [web/lib/api.js](web/lib/api.js) |
| Agent assist panel and case controls | [web/components/desk/agent-panel.jsx](web/components/desk/agent-panel.jsx) |
| Agent orb (WebGL) | [web/components/agent-orb.jsx](web/components/agent-orb.jsx) |
| Theme tokens (Vercel / Geist, light and dark) | [web/app/globals.css](web/app/globals.css), shadcn components in [web/components/ui](web/components/ui) |
| Voice call (browser to browser) | [web/hooks/use-voice-call.js](web/hooks/use-voice-call.js), call setup in [server/sessions.py](server/sessions.py) |
| Live captions and PCM capture | [web/hooks/use-live-captions.js](web/hooks/use-live-captions.js), [web/public/pcm-worklet.js](web/public/pcm-worklet.js), [server/speech.py](server/speech.py) |
| API, mode setup, speech streaming, and call state | [server/app.py](server/app.py), [server/speech.py](server/speech.py), [server/sessions.py](server/sessions.py) |
| Reading intent from the conversation | [server/intents.py](server/intents.py), [server/food_safety.py](server/food_safety.py) |
| Finding evidence (keyword search locally, Gemini in cloud) | [server/lookup.py](server/lookup.py), [server/gemini.py](server/gemini.py), [server/evidence.py](server/evidence.py) |
| Advice, reply drafts, and refund/escalation rules | [server/guidance.py](server/guidance.py) |
| After-call summary, outcome, ticket and QA checks | [server/wrapup.py](server/wrapup.py), [web/components/desk/wrap-up.jsx](web/components/desk/wrap-up.jsx) |
| Insights over saved calls | [server/insights.py](server/insights.py), [web/components/insights/insights-page.jsx](web/components/insights/insights-page.jsx) |
| Market research behind the features | [docs/research.md](docs/research.md) |
| Demo records and policies | [data/](data/), [scripts/](scripts/) |
| Tests | [tests/](tests/) |

Before opening a pull request, run the backend tests, build the web app, and run the relevant manual scenario on both screens. Include the demo customer, language, and expected behavior in bug reports.
