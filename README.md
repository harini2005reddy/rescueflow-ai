# RescueFlow AI

**AI-assisted Non-Delivery Report (NDR) recovery platform**

RescueFlow AI helps operations teams recover failed deliveries by connecting to a Transport Management System (TMS), supporting multilingual customer conversations, and coordinating shipment recovery actions.

## Overview

When a shipment receives a Non-Delivery Report, RescueFlow AI helps identify the delivery issue, communicate with the customer, and support an appropriate next action.

The platform combines a React operations console, FastAPI backend, AI conversation workflow, PostgreSQL persistence, and TMS integration.

## Architecture

```text
                  +----------------------+
                  |        TMS API       |
                  | NDRs, Shipments,     |
                  | Pincode, Actions     |
                  +----------+-----------+
                             |
                             v
+------------------+   +-----+-------------+
|  React Frontend  |<->|   FastAPI Backend |
| Operations UI    |   |                   |
+------------------+   +-----+-------------+
                             |
              +--------------+--------------+
              |              |              |
              v              v              v
        +-----------+  +-----------+  +-------------+
        | LangGraph |  | TMS Client|  | API Routes  |
        | AI Workflow| |           |  |             |
        +-----+-----+  +-----------+  +-------------+
              |
      +-------+----------+
      |       |          |
      v       v          v
    Intent  Extraction  Safety &
    Detection & State   Opt-out
              |
              v
        +-------------+
        | Confirmation|
        | & Actions   |
        +------+------+
               |
               v
        +-------------+
        | PostgreSQL  |
        | Shipments,  |
        | Conversations|
        | Messages,   |
        | Reminders   |
        +-------------+

## Key capabilities

- **TMS integration:** Retrieve NDR and shipment information and support shipment recovery operations.
- **Multilingual conversations:** Response templates for English, Hindi, Hinglish, and Tamil.
- **Reason-based handling:** Support customer conversations based on delivery failure reasons.
- **Customer confirmation:** Check customer responses before proceeding with supported actions.
- **Recovery actions:** Support reattempt scheduling, address updates, and COD-to-prepaid changes.
- **Pincode serviceability:** Check whether a delivery pincode is serviceable.
- **Safety controls:** PII masking, STOP/opt-out handling, abuse detection, and human handover.
- **Human takeover:** Allow an operations user to take over a conversation, send a reply, and resume the automated workflow.
- **Shipment timeline:** View conversation and recovery-action events associated with a shipment.
- **Operations analytics:** View conversation and intervention metrics, including available live TMS NDR counts.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| UI and charts | Tailwind CSS, Shadcn UI, Recharts, Lucide |
| Backend | Python, FastAPI |
| AI workflow | LangGraph |
| Database | PostgreSQL |
| TMS integration | REST API, HTTPX |
| Testing | Pytest |
| Deployment | Render, Vercel |

## Project structure

```text
rescueflow-ai/
├── backend/
│   ├── app/
│   │   ├── ai/
│   │   └── main.py
│   ├── evaluation/
│   └── tests/
├── docs/
│   ├── discovery.md
│   └── evaluation.md
├── frontend/
│   ├── src/
│   └── package.json
├── ARCHITECTURE.md
├── .env.example
└── README.md
```

## Local setup

### Prerequisites

- Python 3.12+
- Node.js and npm
- PostgreSQL
- TMS API credentials
- LLM provider API credentials

### 1. Configure environment

`cp .env.example .env`

Configure your local database, TMS, and LLM credentials in `.env`. Never commit this file.

### 2. Set up the backend

Create and activate a virtual environment, then install dependencies:

`python3 -m venv .venv`

`source .venv/bin/activate`

`pip install -r backend/requirements.txt`

Run migrations and start the API:

`alembic upgrade head`

`uvicorn backend.app.main:app --reload`

Backend: `http://127.0.0.1:8000`

Health check: `http://127.0.0.1:8000/health`

### 3. Set up the frontend

In another terminal, run:

`cd ~/rescueflow-ai/frontend`

`npm install`

`npm run dev`

Open the local URL printed by Vite, usually `http://localhost:5173`.

## Evaluation and testing

Run the backend test suite from the repository root:

`PYTHONPATH=. python -m pytest -q`

Run the evaluation harness:

`python backend/evaluation/generate_dataset.py`

`python backend/evaluation/run_evaluation.py`

The evaluation harness generates 300 scenarios covering confirmation, safety, PII masking, response templates, and classifier fixtures.

The current report records 300/300 passing scenarios. Classifier fixtures use mocked outputs, so this result does not represent real-world AI accuracy.

See [Evaluation documentation](docs/evaluation.md) for methodology and limitations.

## Documentation

- [System architecture](ARCHITECTURE.md)
- [Discovery notes](docs/discovery.md)
- [Evaluation report](docs/evaluation.md)

## Security

- Keep API keys and database credentials in environment variables.
- Never commit `.env` files or production secrets.
- Mask personally identifiable information before sending customer information to an LLM or writing sensitive information to logs.
- Do not promise refunds, discounts, or unsupported delivery outcomes.
- Respect customer opt-out requests.

## Project status

RescueFlow AI is an active hackathon project. Features and integrations are evolving as the workflow, operations console, and evaluation coverage are improved.
