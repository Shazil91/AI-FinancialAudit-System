
# AI Financial Audit System

**An AI-powered financial auditing and accounting platform that helps businesses manage financial documents, review transactions, reconcile records, maintain accounting journals, and analyze financial information.**

<p align="center">
  <strong>FastAPI · React · TypeScript · PostgreSQL · Qdrant · Gemini AI</strong>
</p>

---

## Overview

AI Financial Audit System is a full-stack application designed to bring financial document processing, accounting workflows, and AI-assisted auditing into one platform.

The system combines traditional accounting functionality with AI-powered document understanding. Users can upload financial documents, extract and review transaction information, ask questions about uploaded documents, manage accounting records, and examine audit activity through a centralized interface.

The goal is to make financial auditing workflows more organized, traceable, and efficient while keeping important accounting decisions under human control.

## Key Features

### 1. AI-Powered Document Processing

- Upload financial documents.
- Process uploaded documents to extract relevant financial information.
- Review extracted transaction information.
- Track document processing status.
- Access uploaded documents through the document management interface.

### 2. AI Document Question Answering

Ask questions about uploaded financial documents using natural language.

- Retrieve relevant information from uploaded documents.
- Generate answers using Gemini AI.
- Display supporting document sources.
- Identify the source document and page associated with retrieved information.

The system uses vector-based document retrieval with Qdrant to help locate relevant document content.

### 3. Transaction Review

Manage extracted financial transactions before they enter the accounting workflow.

- View transaction candidates.
- Inspect transaction details.
- Correct transaction information.
- Approve or reject transactions.
- Request additional information when necessary.

Human review is an important part of the workflow: extracted information should be checked before accounting records are created.

### 4. Transaction Reconciliation

A dedicated reconciliation interface helps users review transaction reconciliation information and identify items that require attention.

### 5. Accounting Management

Manage core accounting records through the application.

- Organizations
- Chart of Accounts
- Accounting Periods
- General Ledger
- Financial Statements

### 6. Journal Entries

Support the accounting journal workflow:

1. Select an approved transaction.
2. Create a journal entry draft.
3. Review the debit and credit lines.
4. Post the journal entry when it has been properly reviewed.

Journal entries should be checked for accounting accuracy before posting.

### 7. AI Audit Center

The Audit Center provides access to audit analysis and audit report information for accounting periods.

### 8. Audit Findings

Review findings generated through the audit analysis workflow and investigate items that may require attention.

### 9. Audit Trail

Maintain a record of important system activities.

Examples of recorded events include:

- Organization creation
- Accounting period creation and closure
- Document uploads and processing
- Transaction approvals and rejections
- Transaction corrections
- Requests for additional information
- Journal draft creation
- Journal entry posting

This helps provide traceability across important accounting operations.

### 10. Financial Analytics

View financial statement information and financial analytics through a dedicated interface.

### 11. Settings and Organization Management

Manage organization information and accounting periods from the Settings section.

---

## Application Modules

The frontend currently contains the following main sections:

| Module | Purpose |
|---|---|
| Overview | Organization and accounting-period overview |
| Financial Analytics | Financial statement analysis |
| Documents | Upload, process, and query financial documents |
| Transactions | Review extracted transactions |
| Reconciliation | Review reconciliation information |
| Accounting | Chart of Accounts and General Ledger |
| Journal Posting | Create and post journal entries |
| AI Audit Center | Audit analysis and reports |
| Audit Findings | Review audit findings |
| Audit Trail | View recorded system activities |
| Settings | Organization and accounting-period management |

---

## Technology Stack

### Backend

- **Python** — Backend programming language
- **FastAPI** — REST API framework
- **SQLAlchemy** — Database ORM
- **PostgreSQL** — Relational database
- **Gemini AI** — AI-powered document understanding and question answering
- **Qdrant** — Vector database for document retrieval
- **uv** — Python dependency and project management

### Frontend

- **React** — User interface
- **TypeScript** — Type-safe frontend development
- **Vite** — Frontend development and build tooling

### Infrastructure

- **Docker** — Container management
- **Neon PostgreSQL** — Hosted PostgreSQL database
- **Qdrant** — Vector search infrastructure

---

## System Architecture

The application follows a frontend/backend architecture.

```text
                 USER
                   |
                   v
          REACT + TYPESCRIPT
             FRONTEND
                   |
                   | REST API
                   v
              FASTAPI
              BACKEND
                   |
       +-----------+-----------+
       |           |           |
       v           v           v
  PostgreSQL    Gemini AI    Qdrant
   Database     Services    Vector DB
       |           |           |
       v           v           v
 Accounting    Document     Document
  Records     Understanding Retrieval
       |
       v
 Transaction Review
       |
       v
 Journal Entries
       |
       v
 Financial Statements
       |
       v
 Audit Analysis & Trail
```

### Document Processing Workflow

```text
Financial Document
        |
        v
   Document Upload
        |
        v
  Document Processing
        |
        v
 Information Extraction
        |
        v
 Transaction Candidate
        |
        v
   Human Review
        |
        +------> Correction
        |
        +------> Request Information
        |
        +------> Rejection
        |
        v
     Approval
        |
        v
  Journal Draft Creation
        |
        v
   Accounting Review
        |
        v
   Journal Posting
```

### Document Question Answering Workflow

```text
User Question
      |
      v
Document Q&A API
      |
      v
Relevant Document Retrieval
      |
      v
     Qdrant
      |
      v
Relevant Document Context
      |
      v
    Gemini AI
      |
      v
Generated Answer + Sources
      |
      v
Frontend Display
```

---

## Project Structure

The project is organized into backend and frontend applications.

```text
ai-FinancialAudit-agent/
│
├── app/
│   ├── main.py
│   │
│   ├── api/
│   │   └── routes/
│   │       ├── audit_analysis.py
│   │       ├── audit_report.py
│   │       ├── audit_trail.py
│   │       ├── auth.py
│   │       ├── chart_of_accounts.py
│   │       ├── document.py
│   │       ├── document_qa.py
│   │       ├── financial_statement.py
│   │       ├── general_ledger.py
│   │       ├── organization.py
│   │       ├── transaction_journal.py
│   │       ├── transaction_reconciliation.py
│   │       └── transaction_review.py
│   │
│   └── models/
│       ├── accounting.py
│       ├── audit_log.py
│       ├── auth.py
│       ├── extracted_document.py
│       ├── financial_statement.py
│       ├── source_document.py
│       ├── source_document_file.py
│       └── transaction_candidate.py
│
├── frontend/
│   └── src/
│       ├── AccountingPage.tsx
│       ├── App.tsx
│       ├── AuditCenterPage.tsx
│       ├── AuditFindingsPage.tsx
│       ├── AuditTrailPage.tsx
│       ├── DocumentsPage.tsx
│       ├── FinancialAnalyticsPage.tsx
│       ├── JournalPostingPage.tsx
│       ├── ReconciliationPage.tsx
│       ├── SettingsPage.tsx
│       └── TransactionReviewPage.tsx
│
├── README.md
├── .env
└── ...
```

*Note: This is a simplified overview of the main application files, not an exhaustive listing of every project file.*

---

## Getting Started

### Prerequisites

Make sure the following tools are installed:

- Python
- uv
- Node.js and npm
- Docker Desktop
- PostgreSQL database access
- Gemini API credentials

You will also need a running Qdrant instance.

### 1. Clone the Repository

```bash
git clone YOUR_REPOSITORY_URL
cd AI-FinancialAudit-System
```

Replace `YOUR_REPOSITORY_URL` with your actual repository URL.

### 2. Configure Environment Variables

Create or configure your `.env` file in the project root using the environment variables required by the application.

The configuration must include the appropriate database connections and AI/vector database credentials, including:

- `DATABASE_URL`
- `TEST_DATABASE_URL`
- Gemini API credentials
- Qdrant connection settings

Use your existing project configuration as the source of truth for exact variable names and values.

**Important:**
- Never commit your `.env` file.
- Never expose API keys, database passwords, or connection strings.
- Use a separate test database when testing application workflows.
- Do not point development or testing commands at a production database.

### 3. Install Backend Dependencies

From the project root:

```bash
uv sync
```

### 4. Start Qdrant

Make sure Docker Desktop is running.

Start the existing Qdrant container:

```bash
docker start financial-audit-qdrant
```

Check that it is running:

```bash
docker ps
```

Check the Qdrant collections endpoint:

```bash
curl http://localhost:6333/collections
```

### 5. Start the Backend

For local development using the test database, open a terminal in the project root and run:

```bash
uv run python -c "import os; from dotenv import load_dotenv; load_dotenv(); os.environ['DATABASE_URL']=os.environ['TEST_DATABASE_URL']; import uvicorn; uvicorn.run('app.main:app', host='127.0.0.1', port=8000)"
```

The backend will be available at:

```text
http://127.0.0.1:8000
```

### 6. Open API Documentation

FastAPI automatically provides interactive API documentation.

```text
http://127.0.0.1:8000/docs
```

Alternative API documentation:

```text
http://127.0.0.1:8000/redoc
```

### 7. Install Frontend Dependencies

Open another terminal:

```bash
cd frontend
npm install
```

### 8. Start the Frontend

```bash
npm run dev
```

Open the application in your browser:

```text
http://localhost:5173
```

---

## API Overview

The backend exposes REST API endpoints under:

```text
/api/v1
```

Main API groups include:

| API Group | Endpoint |
|---|---|
| Authentication | `/api/v1/auth/login` |
| Organizations | `/api/v1/organizations` |
| Chart of Accounts | `/api/v1/organizations/{organization_id}/accounts` |
| Accounting Periods | `/api/v1/organizations/{organization_id}/periods` |
| Documents | `/api/v1/documents` |
| Document Q&A | `/api/v1/documents/ask` |
| Financial Statements | `/api/v1/financial-statements/{period_id}` |
| General Ledger | `/api/v1/general-ledger/{account_id}` |
| Transaction Review | `/api/v1/transaction-review` |
| Reconciliation | `/api/v1/transaction-reconciliation` |
| Journal Entries | `/api/v1/transaction-journal` |
| Audit Analysis | `/api/v1/audit-analysis/{period_id}` |
| Audit Reports | `/api/v1/audit-reports/{period_id}` |
| Audit Trail | `/api/v1/audit-trail/{organization_id}` |

For complete request parameters, response schemas, and available operations, use the interactive Swagger documentation at `/docs`.

---

## Development Checks

### Frontend TypeScript Check

From the frontend directory:

```bash
npx tsc --noEmit
```

### Frontend Production Build

```bash
npm run build
```

### Backend Health Check

With the backend running:

```bash
curl http://127.0.0.1:8000/health
```

### API Schema

The OpenAPI schema is available at:

```text
http://127.0.0.1:8000/openapi.json
```

---

## Important Accounting Considerations

This application supports accounting workflows, but AI-generated information should not automatically be treated as verified financial information.

- Always review extracted transaction data.
- Verify account classifications before approving transactions.
- Check debit and credit balances before posting journal entries.
- Confirm applicable tax treatment.
- Review financial statements before relying on them.
- Preserve audit records and investigate unexpected changes.

The application is designed to support financial review and auditing, not replace professional accounting judgment.

---

## Current Development Status

<details>
<summary><strong>Implemented and tested functionality</strong></summary>

- Backend API routes and frontend integration points
- Organization and accounting-period management
- Document upload and processing workflow
- Gemini-powered document question answering
- Qdrant-based document retrieval
- Transaction review and correction workflow
- Transaction approval and rejection
- Journal draft creation
- Journal posting workflow
- General Ledger interface
- Financial statement interface
- Audit analysis and report interfaces
- Audit trail event recording and display
- Reconciliation interface

</details>

<details>
<summary><strong>Verification still in progress</strong></summary>

The next stage is comprehensive live application testing, including:

- Browser testing of all application pages
- End-to-end testing of user workflows
- Form validation and error handling
- Backend/frontend integration checks
- Accounting data consistency checks
- Production-readiness review

A successful frontend build and registered API routes do not, by themselves, establish production readiness.

</details>

---

## Security and Data Handling

Financial information is sensitive. Before deploying this application for real business use:

- Configure secure production database credentials.
- Keep secrets outside source control.
- Use HTTPS in production.
- Review authentication and authorization behavior.
- Restrict access to organization data.
- Configure database backups and recovery procedures.
- Review file upload validation and storage security.
- Test audit trail integrity.
- Perform security and deployment reviews.

Use test data during development. Do not use production financial records for experimental testing.

---

## Future Improvements

Potential areas for future development include:

- More advanced financial anomaly detection
- Automated reconciliation assistance
- Additional audit rules and configurable checks
- Expanded financial dashboards
- Exportable audit reports
- Improved document extraction accuracy
- More comprehensive automated testing
- Production deployment and monitoring

---

## Project Goal

The goal of AI Financial Audit System is to combine AI-powered document intelligence with structured accounting and auditing workflows.

By connecting document processing, transaction review, accounting records, journal entries, financial analytics, and audit trails, the platform aims to provide a centralized environment for more efficient and traceable financial operations.

---

**AI Financial Audit System**  
*AI-powered document intelligence. Structured accounting. Traceable auditing.*
