# Dastak — WhatsApp AI Ordering, Role-Based Store Ops & Road-Batched Dispatch

**AWSome Build Hackathon 1.0 (GIKI) · Theme: _Karobar, Redefined_**  
**Tracks Targeted:** `01 Orders & Operations` · `02 Customers` · `04 People & Teams`

> **Synthetic & Anonymised Data Notice:** All customer phones and IDs are automatically masked (`+92 XXX-XXXX069`) before reaching the console UI, and synthetic demo baselines are explicitly labelled (`is_synthetic: true`) so no real PII is exposed.

---

## Problem Solved
Pakistani SMBs around campus and Topi Bazaar (tuck shops, cafes, stationery stores, and outside restaurants) manage hundreds of messy **Roman Urdu & English** WhatsApp orders manually from memory:
- Concurrent chat messages risk overselling low-stock items.
- LLMs left unguarded hallucinate prices, swap brands, or invent fake confirmations.
- Sending separate motorbikes from Topi/Ghazi/Swabi duplicates delivery trips and fees.
- Single-role logins force owners, dispatch operators, and storekeepers ("Lalas") into the same screen.

---

## Core Architecture & Features

### 1. Three-Role RBAC Separation (`Admin` · `Operator` · `Lala`)
| Role | Access Scope | Financial Visibility |
| :--- | :--- | :--- |
| **Admin** (`admin`) | Full platform control: accounts (`Admin` / `Operator` / `Lala`), all vendors, pricing, policies, demo reset | Sees all stores + **Platform Fee Earned** |
| **Operator / OP** (`op2`) | Customer-facing & logistics: incoming WhatsApp approvals/rejections, AI decline polisher, customer moderation, riders, audit logs, adding stores & shop rules | Operational KPIs only (**hides earned profit/fees**) |
| **Lala** (`lala`) | Vendor-facing (`1` assigned store only): edits store inventory & prices, confirms store batching, views store reviews (`403 Forbidden` on other vendors, customer PII, or global rules) | Sees **only their own store's food revenue** |

### 2. Anti-Hallucination Bedrock Agent + Hybrid RRF RAG
- **Models:** `apac.amazon.nova-pro-v1:0` (tool-calling & Roman Urdu/English conversation) + `global.cohere.embed-v4:0` (RRF semantic catalog & policy retrieval).
- **7 Runtime Guardrails:** Enforces exact tool-returned prices, blocks uncarried brand substitutions (e.g. Red Bull -> Coke), blocks invented confirmations/feedback claims, detects multi-store ambiguity, enforces Roman Urdu replies when switched, and respects **PKT operating hours** (`Kitchen Cuisine (Breakfast Only)` 7 AM–12 PM).
- **AI Decline Polisher:** Operator writes a short rough note, clicks **AI Polish Draft**, reviews/edits the formatted message, and approves before sending.

### 3. DynamoDB Atomic 10-Min Holds & OSRM Road Batching
- Incoming orders execute DynamoDB `ConditionExpression: stock_available >= :q` holds with a background 10-minute expiry sweeper.
- **21 Stores · 123 Menu Items · 15 Campus & Regional Map Zones** (GIKI Tuc, Campus Kitchens, Topi Bazaar, Ghazi/Tarbela, Swabi Cheezious).
- **Pricing & Routing:** Fixed **Rs. 60** inside GIKI; **round-trip road distance** outside GIKI; default **Satellite** Leaflet + OSRM routing with expandable pin drops and **Amazon S3** rider dispatch manifests.
- **Console UX:** Light & **Dark Mode** persisted per user, `no-store` CDN root caching, live WhatsApp Web bridge with voice/call auto-reply handling.

---

## AWS Services Used (`ap-southeast-2` Sydney)
- **Amazon CloudFront & EC2:** HTTPS SPA delivery + FastAPI API + persistent `whatsapp-web.js` Chrome session
- **Amazon Bedrock:** `apac.amazon.nova-pro-v1:0` + `global.cohere.embed-v4:0`
- **Amazon DynamoDB (9 Tables):** `zones`, `vendors`, `items`, `policies`, `orders`, `batches`, `operators`, `feedback`, `audit`
- **Amazon S3:** Immutable JSON & rider-formatted `.txt` dispatch manifests (`manifests/{batch_id}.*`)

---

## Quick Start (Local Development)

1. Copy `.env.example` to `.env` and configure AWS region (`ap-southeast-2`), S3 bucket, and Bedrock models (`aws configure`).
2. Provision AWS tables & S3 bucket + seed data:
   ```powershell
   python -m venv backend\.venv
   .\backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
   .\backend\.venv\Scripts\python.exe backend\scripts\setup_aws.py
   ```
3. Install frontend & WhatsApp bridge dependencies:
   ```powershell
   npm --prefix frontend install
   npm --prefix frontend run build
   $env:PUPPETEER_SKIP_DOWNLOAD="true"; npm --prefix whatsapp-bridge install
   ```
4. Start services (`start-all.ps1` / `stop-all.ps1`) and run verification suites:
   ```powershell
   .\backend\.venv\Scripts\python.exe -u backend\scripts\test_parts.py
   .\backend\.venv\Scripts\python.exe -u backend\scripts\test_e2e.py
   ```

**Demo Credentials:** `admin / 1234` (Admin) · `op2 / 1234` (Operator) · `lala / 1234` (Lala — `Ayan (Tuc)`)

---

## Presentation & External Packages Disclosure
- Hackathon Pitch Deck: [Dastak_Hackathon_Presentation.pptx](Dastak_Hackathon_Presentation.pptx) · [Dastak_Hackathon_Presentation.pdf](Dastak_Hackathon_Presentation.pdf) (3-minute pitch format + speaker notes)
- Open-Source / Third-Party Libraries Used: FastAPI, Pydantic, Boto3, React, Vite, Tailwind CSS, Lucide Icons, Leaflet, OpenStreetMap & OSRM routing API, `whatsapp-web.js`, and `python-pptx`.
