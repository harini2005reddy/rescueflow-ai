# RescueFlow AI — System Architecture

## 1. Overview

RescueFlow AI is an AI-assisted Non-Delivery Report (NDR) recovery platform.

It connects a Transport Management System (TMS), customer conversation workflows, shipment recovery operations, and an operations dashboard.

The system is designed to help logistics operations teams identify failed deliveries, understand customer responses, execute supported recovery actions, and escalate cases that require human attention.

### Main architectural goals

Automate repetitive NDR recovery workflows.

Understand customer intent through an AI-assisted conversation workflow.

Keep consequential shipment actions connected to TMS operations.

Require confirmation where appropriate.

Maintain conversation and shipment history.

Support human intervention.

Handle API failures and retries safely.

Provide visibility through operational analytics.

## 2. High-Level Architecture

```text
                 +----------------------+
                 |       TMS API        |
                 | NDRs, Shipments,     |
                 | Pincode, Actions     |
                 +----------+-----------+
                            |
                            v
+----------------+   +------+-----------+
| React Frontend |<->|   FastAPI Backend |
| Operations UI  |   |                  |
+----------------+   +------+-----------+
                            |
              +-------------+-------------+
              |             |             |
              v             v             v
       +-------------+ +-----------+ +-------------+
       | LangGraph   | | TMS Client| | API Routes  |
       | AI Workflow | |           | |             |
       +------+------+ +-----------+ +-------------+
              |
     +--------+---------+
     |        |         |
     v        v         v
  Intent   Extraction  Safety
 Detection  & State   & Opt-out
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

### Main components

| Component | Responsibility |
|---|---|
| React frontend | Operations dashboard and customer conversation interface |
| FastAPI | API layer and application orchestration |
| LangGraph | Conversation workflow orchestration |
| AI processing | Intent understanding and message handling |
| Safety layer | Confirmation, opt-out, abuse and PII handling |
| TMS client | External logistics API communication |
| PostgreSQL | Persistent application state |
| NDR polling worker | Background discovery and conversation creation |
| Analytics APIs | Operational metrics and dashboard data |

## 3. Frontend Architecture

**Technology:** React, TypeScript, Vite, Tailwind CSS, Shadcn UI and Recharts.

The frontend provides the operational interface for interacting with the backend.

### Main responsibilities

- Display NDR and shipment information.
- Display and manage conversations.
- Present customer and AI message history.
- Allow human operators to take over conversations.
- Display shipment timelines.
- Present operational analytics.
- Communicate with backend APIs.

### Main interface areas

1. Overview dashboard.
2. NDR management.
3. Conversations.
4. Human review.
5. Analytics.
6. Shipment timelines.

The frontend communicates with the FastAPI backend through HTTP APIs.

It does not directly execute TMS recovery operations. Those operations are handled by the backend.

## 4. Backend Architecture

**Technology:** Python and FastAPI.

The backend coordinates the main application components.

### Responsibilities

- Expose REST APIs.
- Validate incoming requests.
- Retrieve and persist application data.
- Process customer messages.
- Invoke the AI workflow.
- Communicate with the TMS.
- Manage human handover.
- Schedule reminders.
- Run background NDR polling.
- Provide analytics data.

### Main backend responsibilities by module

| Area | Responsibility |
|---|---|
| API routes | Receive and process frontend requests |
| AI workflow | Coordinate conversation handling |
| Contracts | Define structured application inputs and outputs |
| TMS client | Communicate with the external logistics API |
| Models | Represent persistent application entities |
| Polling | Discover and process open NDR records |
| Evaluation | Test expected workflow behavior |
| Tests | Validate backend functionality |

## 5. AI Conversation Workflow

**Technology: LangGraph**

LangGraph is used to orchestrate the conversation workflow and manage its execution state.

At a conceptual level, a customer message moves through the following processing stages:

```mermaid
flowchart TD
    A[Receive Customer Message] --> B[Load Conversation Context]
    B --> C[Process Message]
    C --> D[Understand Customer Intent]
    D --> E[Extract Relevant Information]
    E --> F[Apply Safety and Opt-out Checks]
    F --> G{Is Action Safe and Clear?}

    G -->|No| H[Ask for Clarification or Human Handover]
    G -->|Yes| I{Does Action Need Confirmation?}

    I -->|Yes| J[Request Customer Confirmation]
    I -->|No| K[Prepare Supported Action]

    J --> L{Confirmation Received?}
    L -->|No| H
    L -->|Yes| K

    K --> M[Execute TMS Operation]
    M --> N[Store Result and Update State]
    N --> O[Generate Customer Response]
    O --> P[Persist Conversation]
```

### Workflow responsibilities

**1. Message processing**

The backend receives a customer message and loads the relevant conversation context.

**2. Intent understanding**

The AI processing layer determines what the customer is communicating, such as:

- Requesting another delivery attempt.
- Providing a new address.
- Asking to change payment mode.
- Confirming a proposed action.
- Declining delivery.
- Requesting human assistance.

**3. Information extraction**

Relevant information is extracted from the customer's message, such as delivery preferences, address details, or requested delivery slots.

**4. Safety and opt-out**

The system applies supported safety checks, handles opt-out requests, and identifies cases that need human intervention.

**5. Confirmation**

Where required, the system requests customer confirmation before executing a consequential recovery action.

**6. Action execution**

The backend invokes the relevant TMS operation.

**7. State persistence**

Conversation messages, status changes, and supported action results are persisted in PostgreSQL.

**8. Response generation**

The customer receives an application-generated response reflecting the workflow result.

The exact processing path depends on the message, conversation state, and supported action.

## 6. TMS Integration Architecture

The TMS is the external system responsible for shipment and delivery operations.

RescueFlow AI communicates with it through a backend TMS client using REST APIs.

### TMS capabilities used

| Operation | Purpose |
|---|---|
| Retrieve NDR records | Discover failed deliveries |
| Retrieve shipment details | Obtain shipment context |
| Pincode serviceability | Check delivery availability |
| Schedule reattempt | Request another delivery attempt |
| Update address | Correct delivery information |
| Change payment mode | Change eligible COD shipments to prepaid |

### TMS interaction flow

```mermaid
sequenceDiagram
    participant UI as Frontend
    participant API as FastAPI
    participant AI as LangGraph
    participant TMS as TMS API
    participant DB as PostgreSQL

    UI->>API: Customer message
    API->>DB: Load conversation
    API->>AI: Process message
    AI->>AI: Understand intent and validate
    AI-->>API: Proposed action or response

    alt Confirmation required
        API-->>UI: Request confirmation
        UI->>API: Customer confirmation
        API->>AI: Continue workflow
    end

    API->>TMS: Execute supported operation
    TMS-->>API: Operation result
    API->>DB: Persist action and conversation state
    API-->>UI: Updated response
```

### Reliability considerations

- External API calls are handled by the backend.
- Recoverable failures use retry handling where implemented.
- Supported write operations use idempotency protections.
- Failed polling records do not advance the persistent cursor.
- API results are reflected in application state.
- Human escalation is available for cases requiring manual attention.

The TMS remains the source of truth for external shipment operations.

## 7. Database Architecture

**Database:** PostgreSQL

PostgreSQL stores the application state needed to manage conversations, shipments, recovery workflows, and polling progress.

### Main logical entities

| Entity | Purpose |
|---|---|
| Shipment | Stores shipment information |
| Conversation | Associates a customer interaction with a shipment |
| Message | Stores conversation messages |
| Reminder | Tracks scheduled reminder information |
| NDR polling state | Stores persistent polling progress |

### Logical relationships

```mermaid
erDiagram
    SHIPMENT ||--o{ CONVERSATION : has
    CONVERSATION ||--o{ MESSAGE : contains
    CONVERSATION ||--o{ REMINDER : schedules

    SHIPMENT {
        int id
        string awb
        string status
    }

    CONVERSATION {
        int id
        int shipment_id
        string status
    }

    MESSAGE {
        int id
        int conversation_id
        string content
        string role
    }

    REMINDER {
        int id
        int conversation_id
    }

    NDR_POLLING_STATE {
        int id
        int next_page
        int next_record_index
        datetime last_polled_at
        string last_status
    }
```

The diagram represents the logical relationships and principal fields, not a complete database schema.

### Database migrations

Alembic manages database schema changes.

The NDR polling implementation includes a persistent polling-state table so that progress can survive application restarts.

## 8. Automatic NDR Polling

The application includes a configurable background worker for discovering open NDR records.

### Polling configuration

| Environment variable | Purpose |
|---|---|
| `NDR_POLLING_ENABLED` | Enables or disables the worker |
| `NDR_POLL_INTERVAL_SECONDS` | Time between polling runs |
| `NDR_POLL_BATCH_SIZE` | Maximum conversations created per run |
| `NDR_POLL_MAX_PAGES` | Maximum pages scanned per run |
| `NDR_POLL_ADMIN_KEY` | Authentication key for polling |

### Polling workflow

```mermaid
flowchart TD
    A[Application Startup] --> B{Polling Enabled and Key Configured?}
    B -->|No| C[Worker Remains Disabled]
    B -->|Yes| D[Start Background Worker]

    D --> E[Read Persistent Cursor]
    E --> F[Fetch Open NDR Records]
    F --> G[Check Existing Conversation]
    G --> H{Already Processed?}

    H -->|Yes| I[Skip Duplicate]
    H -->|No| J[Fetch Shipment Details]

    J --> K[Create Shipment and Conversation]
    K --> L[Persist Opening Message and Reminder]
    L --> M[Advance Persistent Cursor]

    I --> M
    M --> N{More Records in Batch?}
    N -->|Yes| G
    N -->|No| O[Persist Polling Status]
    O --> P[Wait Configured Interval]
    P --> E
```

### Polling reliability

The polling implementation includes:

- Persistent pagination state.
- Duplicate-conversation prevention.
- Configurable batch limits.
- A configurable polling interval.
- Per-record failure handling.
- Cursor preservation when a record fails.
- Retry on a later polling run.

The background worker uses a process-local asynchronous lock to avoid overlapping polling runs within one application process.

This implementation assumes a single backend worker process. A multi-worker or multi-instance deployment would require distributed coordination.

### Deployment consideration

Background polling depends on the hosting instance remaining active. If the hosting plan suspends an inactive service, polling pauses until the service starts again.

Polling creates and persists application conversations. It does not itself send outbound WhatsApp messages.

## 9. Human-in-the-Loop Architecture

Human handover is used when an automated conversation needs manual intervention.

### Human review workflow

```mermaid
flowchart TD
    A[Customer Message] --> B[AI Workflow]
    B --> C{Needs Human Assistance?}
    C -->|No| D[Continue Automated Conversation]
    C -->|Yes| E[Set Human Handover Status]
    E --> F[Operations Dashboard]
    F --> G[Human Operator Takes Over]
    G --> H[Operator Sends Reply]
    H --> I[Persist Human Message]
    I --> J{Resume Automation?}
    J -->|Yes| K[Resume Automated Handling]
    J -->|No| L[Keep Human Ownership]
```

### Human review APIs

| Endpoint | Purpose |
|---|---|
| `GET /api/conversations` | List conversations |
| `GET /api/conversations/{id}` | Retrieve conversation details |
| `POST /api/conversations/{id}/takeover` | Take over a conversation |
| `POST /api/conversations/{id}/human-messages` | Send a human reply |
| `POST /api/conversations/{id}/resume` | Resume automated handling |

The conversation history is retained so that an operator can understand the context before responding.

## 10. Safety and Customer Protection

The application includes safety-related handling to reduce incorrect or inappropriate actions.

### Controls

- PII masking.
- Customer STOP and opt-out handling.
- Abuse detection.
- Confirmation handling.
- Uncertainty and clarification handling.
- Human escalation.
- Restrictions on unsupported recovery promises.

The system should not claim that an external shipment action succeeded unless the corresponding TMS operation reports success.

## 11. Operations Analytics

The analytics API supplies operational information to the frontend.

### Endpoint

`GET /api/analytics/overview`

The dashboard presents available metrics related to:

- NDR volume.
- Conversation status.
- Human intervention.
- Recovery actions.
- Shipment activity.

Some metrics depend on the data available from the TMS and application database.

In particular, a confirmed delivery outcome or resolution timestamp cannot be assumed when the source systems do not provide it.

## 12. Evaluation and Testing

The project uses Pytest and a deterministic evaluation harness.

### Backend tests

Run:

```bash
PYTHONPATH=. python -m pytest -q
```

The current backend test suite has 146 passing tests.

### Evaluation harness

Generate the dataset:

```bash
python backend/evaluation/generate_dataset.py
```

Run evaluation:

```bash
python backend/evaluation/run_evaluation.py
```

The current evaluation report records 300/300 passing scenarios.

The scenarios cover confirmation handling, safety, PII masking, response templates, and classifier fixtures.

**Evaluation limitation:** Classifier outputs are mocked in the deterministic evaluation harness. The result validates the tested application behavior under those fixtures; it is not a measurement of real-world model accuracy.

See `docs/evaluation.md` for the methodology and limitations.

## 13. Deployment Architecture

| Component | Deployment |
|---|---|
| Frontend | Vercel |
| Backend | Render |
| Database | PostgreSQL |
| Logistics integration | External TMS API |

### Production URLs

- Frontend: https://rescueflow-ai-blond.vercel.app/
- Backend: https://rescueflow-api.onrender.com/
- Health endpoint: https://rescueflow-api.onrender.com/health

Environment variables are configured in the deployment environment rather than committed to source control.

## 14. Current Integration Scope and Limitations

### Implemented

- React-based web interface.
- FastAPI backend.
- LangGraph conversation orchestration.
- PostgreSQL persistence.
- TMS API integration.
- Supported shipment recovery operations.
- Human takeover.
- Shipment timelines.
- Analytics.
- Persistent NDR polling.
- Retry handling and automated tests.

### Not currently connected

**Meta WhatsApp Cloud API:** The application does not currently deliver outbound messages through Meta WhatsApp Cloud API. Customer conversations are handled and persisted through the web application.

### Operational limitations

- Background polling requires the backend service to remain active.
- The polling lock is process-local.
- Some delivery outcome metrics are unavailable when the source system does not provide confirmed resolution data.
- Evaluation classifier outputs are mocked.

## 15. Design Summary

RescueFlow AI combines an AI-assisted conversation workflow with real logistics-system operations.

The architecture separates the frontend, backend orchestration, AI workflow, TMS communication, and persistent storage.

This separation supports maintainability, operational visibility, safer shipment recovery, and human intervention when automated handling is insufficient.
