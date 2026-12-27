# RescueFlow AI

**AI-Powered Non-Delivery Report (NDR) Recovery Platform**

RescueFlow AI helps logistics companies recover failed deliveries through intelligent customer conversations, automated shipment recovery workflows, and an operations dashboard.

**Live Application:** https://rescueflow-ai-blond.vercel.app/  
**Backend API:** https://rescueflow-api.onrender.com  
**Backend Health:** https://rescueflow-api.onrender.com/health

---

## 1. The Problem

When an online order cannot be delivered, the logistics provider generates a Non-Delivery Report (NDR).

Common reasons include:

- Customer unavailable.
- Incorrect or incomplete delivery address.
- Customer requests another delivery attempt.
- Customer is unable to receive the shipment.
- Delivery location or pincode issues.

Without an effective recovery process, shipments can experience repeated failed attempts and eventually become Return to Origin (RTO).

Traditional recovery processes often require manual calls, messages, and coordination between customers and operations teams.

## 2. Our Solution

RescueFlow AI introduces an AI-assisted NDR recovery workflow that connects customer conversations with real shipment operations.

The platform:

1. Retrieves open NDR records and shipment information from a Transport Management System (TMS).
2. Creates and manages customer conversations.
3. Processes customer responses using an AI conversation workflow.
4. Handles delivery preferences, confirmations, and supported recovery actions.
5. Updates shipment information through TMS APIs.
6. Escalates uncertain or complex conversations to human operators.
7. Provides shipment timelines and operational analytics.

The goal is to reduce manual intervention and make failed-delivery recovery more structured and efficient.

## 3. Key Features

### AI-Powered Customer Conversations
- LangGraph-based conversation workflow.
- Customer intent understanding.
- Context-aware response handling.
- Conversation state management.
- Support for English, Hindi, Hinglish, and Tamil response templates.

### NDR and Shipment Management
- Retrieve open NDR records from the TMS.
- Retrieve shipment information.
- Associate shipments with customer conversations.
- Track conversation and shipment status.

### Shipment Recovery Actions
- Schedule delivery reattempts.
- Update delivery addresses.
- Change eligible shipments from Cash on Delivery (COD) to prepaid.
- Check pincode serviceability.
- Require customer confirmation where appropriate.
- Record supported recovery actions and their results.

### Customer Safety and Reliability
- Personally identifiable information (PII) masking.
- Customer opt-out and STOP handling.
- Abuse detection.
- Confirmation and uncertainty handling.
- Human escalation for complex situations.
- Idempotent handling of supported TMS write operations.
- Retry handling for recoverable API failures.

### Human-in-the-Loop Operations
Operations users can:
- View conversations requiring human attention.
- Take over an AI-managed conversation.
- Send human replies.
- Resume automated handling when appropriate.
- Review conversation history and shipment events.

### Automatic NDR Polling
- Background polling of open NDR records.
- Configurable polling interval and batch size.
- Persistent pagination state in PostgreSQL.
- Duplicate-conversation prevention.
- Retry behavior that preserves the cursor when an individual record fails.

### Operations Dashboard and Analytics
- NDR and shipment visibility.
- Conversation status tracking.
- Human handover monitoring.
- Recovery intervention metrics.
- Shipment timelines.
- Analytics based on available application and TMS data.

## 4. Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| UI | Tailwind CSS, Shadcn UI, Lucide |
| Charts | Recharts |
| Backend | Python, FastAPI |
| AI orchestration | LangGraph |
| Database | PostgreSQL |
| Database migrations | Alembic |
| TMS communication | REST APIs, HTTPX |
| Testing | Pytest |
| Deployment | Vercel, Render |

## 5. System Architecture

```mermaid
flowchart TD
    A[Customer / Operations User] --> B[React Frontend]
    B --> C[FastAPI Backend]

    C --> D[Conversation APIs]
    C --> E[NDR Polling Worker]
    C --> F[Analytics APIs]

    D --> G[LangGraph Workflow]
    G --> H[Intent and Message Processing]
    H --> I[Confirmation and Safety Checks]
    I --> J[Recovery Action Handling]

    J --> K[TMS Client]
    K --> L[External TMS API]

    D --> M[(PostgreSQL)]
    E --> L
    E --> M
    G --> M
    F --> M

    M --> B
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the detailed component design and workflows.

## 6. Project Structure

```text
rescueflow-ai/
│
├── backend/
│   ├── app/
│   │   ├── ai/
│   │   │   ├── planner/
│   │   │   ├── contracts/
│   │   │   └── ...
│   │   ├── ...
│   │   └── main.py
│   │
│   ├── evaluation/
│   │   ├── scenarios.json
│   │   ├── evaluation_report.json
│   │   ├── generate_dataset.py
│   │   └── run_evaluation.py
│   │
│   └── tests/
│
├── frontend/
│   ├── src/
│   └── package.json
│
├── docs/
│   ├── discovery.md
│   └── evaluation.md
│
├── ARCHITECTURE.md
├── .env.example
├── .gitignore
├── alembic.ini
├── render.yaml
└── README.md
```

## 7. Local Setup

### Prerequisites

- Python 3.12 or later.
- Node.js and npm.
- PostgreSQL.
- TMS API credentials.
- LLM provider API credentials.

### Step 1: Clone the repository

```bash
git clone https://github.com/harini2005reddy/rescueflow-ai.git
cd rescueflow-ai
```

### Step 2: Configure environment variables

```bash
cp .env.example .env
```

Configure the required database, TMS, and LLM provider settings in `.env`.

Never commit actual credentials or production secrets.

### Step 3: Set up the backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
```

Run database migrations:

```bash
alembic upgrade head
```

Start the backend:

```bash
uvicorn backend.app.main:app --reload
```

Backend:

http://127.0.0.1:8000

Health check:

http://127.0.0.1:8000/health

### Step 4: Set up the frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local URL provided by Vite, usually:

http://localhost:5173

## 8. Automatic NDR Polling Configuration

The background polling worker can be enabled through environment variables.

| Variable | Purpose | Example |
|---|---|---|
| `NDR_POLLING_ENABLED` | Enables or disables polling | `true` |
| `NDR_POLL_INTERVAL_SECONDS` | Polling interval | `300` |
| `NDR_POLL_BATCH_SIZE` | Maximum conversations created per run | `5` |
| `NDR_POLL_MAX_PAGES` | Maximum NDR pages scanned per run | `5` |
| `NDR_POLL_ADMIN_KEY` | Internal polling authentication key | Secret value |

The polling worker uses persistent database state to continue scanning and avoid repeatedly creating conversations for the same shipment.

Polling runs only when enabled and configured with the required admin key.

Background execution also depends on the hosting instance remaining active. Hosting plans that suspend inactive services can pause background polling.

## 9. API Capabilities

The backend exposes APIs for:

| API | Purpose |
|---|---|
| `GET /health` | Backend health check |
| `GET /api/conversations` | Retrieve conversations |
| `GET /api/conversations/{id}` | Retrieve conversation details |
| `POST /api/conversations/{id}/messages` | Process a customer message |
| `POST /api/conversations/{id}/takeover` | Transfer conversation to a human |
| `POST /api/conversations/{id}/human-messages` | Send a human operator reply |
| `POST /api/conversations/{id}/resume` | Resume automated handling |
| `GET /api/analytics/overview` | Retrieve analytics overview |
| `POST /api/admin/ndr/poll` | Trigger an authenticated NDR polling run |

The polling endpoint requires the configured `X-NDR-Admin-Key` header.

## 10. Testing and Evaluation

Run the backend tests:

```bash
PYTHONPATH=. python -m pytest -q
```

Run the evaluation dataset generator:

```bash
python backend/evaluation/generate_dataset.py
```

Run the evaluation harness:

```bash
python backend/evaluation/run_evaluation.py
```

### Evaluation Results

The current evaluation report records:

**300/300 passing scenarios**

The evaluation covers:
- Customer confirmation.
- Safety and opt-out handling.
- PII masking.
- Response templates.
- Classifier fixtures.

Important: The classifier fixtures use mocked outputs. The evaluation result demonstrates that the tested deterministic scenarios pass; it does not establish 100% real-world AI accuracy.

The backend test suite also covers application behavior, including polling retry and cursor persistence.

See [docs/evaluation.md](docs/evaluation.md) for evaluation methodology and limitations.

## 11. Deployment

| Component | Hosting |
|---|---|
| React frontend | Vercel |
| FastAPI backend | Render |
| Database | PostgreSQL |
| External logistics integration | TMS API |

- Frontend: https://rescueflow-ai-blond.vercel.app/
- Backend: https://rescueflow-api.onrender.com/
- Health: https://rescueflow-api.onrender.com/health

## 12. Messaging Integration Scope

The current implementation provides a web-based customer conversation interface.

Conversation messages are processed and persisted within the application. Outbound customer delivery through Meta WhatsApp Cloud API is not connected.

The project should therefore be understood as an AI-assisted NDR recovery application with a web-based conversation channel, not as a production WhatsApp messaging integration.

## 13. Security and Responsible Handling

- Store API keys and database credentials in environment variables.
- Do not commit `.env` files or production secrets.
- Protect administrative endpoints with authentication.
- Mask personally identifiable information where appropriate.
- Respect customer opt-out requests.
- Require confirmation before supported consequential recovery actions.
- Escalate uncertain or complex cases to human operators.
- Do not promise unsupported refunds, discounts, or delivery outcomes.

## 14. Current Project Status and Limitations

Implemented:
- AI-assisted customer conversation workflow.
- Multilingual response handling.
- TMS integration and shipment recovery actions.
- Human takeover and conversation management.
- Shipment timelines and analytics.
- Persistent NDR polling and retry handling.
- Backend test suite and evaluation harness.
- Deployed frontend and backend.

Current limitations:
- Meta WhatsApp Cloud API outbound delivery is not connected.
- Evaluation classifier outputs are mocked in the deterministic evaluation harness.
---

## 15. Project

**RescueFlow AI — AI-Assisted NDR Recovery Platform**

Built for the Dellivery NDR Rescue challenge.

Repository: https://github.com/harini2005reddy/rescueflow-ai

Live Demo: https://rescueflow-ai-blond.vercel.app/
