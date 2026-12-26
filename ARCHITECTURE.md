# RescueFlow AI — System Architecture

## 1. Overview

RescueFlow AI is an AI-assisted Non-Delivery Report (NDR) recovery platform. It connects to a Transport Management System (TMS), engages customers through a multilingual conversation workflow, and supports shipment recovery actions.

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
