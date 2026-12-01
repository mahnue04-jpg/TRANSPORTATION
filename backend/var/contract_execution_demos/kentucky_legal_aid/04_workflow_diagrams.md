# Editable workflow diagrams (fictional)
FICTIONAL DEMONSTRATION PACKAGE. Not a completed client project, historical AMICOR reference, or authorized tender submission. All organization details, inventories, and figures are invented for capability demonstration.

## Current state
```mermaid
flowchart LR
  Intake[Client intake desk] --> Case[Case management spreadsheet]
  Case --> Docs[Shared network folders]
  Docs --> Report[Monthly Word reports]
  Report --> Board[Board PDF email]
  Legacy[Legacy Access DB] -.-> Case
```

## Proposed state
```mermaid
flowchart LR
  Intake[Structured intake form] --> CRM[Case CRM]
  CRM --> Docs[Versioned document store]
  Docs --> BI[Automated reporting views]
  BI --> Board[Board-ready dashboard export]
  CRM --> Gov[Retention and access controls]
```

Diagrams are Mermaid source — editable in any Markdown/Mermaid tool.
