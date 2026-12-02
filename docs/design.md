# System design

| Module | Responsibility |
| --- | --- |
| `model.py` | Validate examinations and implement the classification and grade rules |
| `sheet.py` | Define the A4 coordinate system, marker locations, code, answer grid, and printable PDF |
| `preview.py` | Draw a template preview using shared geometry |
| `vision.py` | Decode, segment, register, measure, and annotate |
| `storage.py` | Maintain revisions, student metadata, results and transactional persistence |
| `reports.py` | Produce exports and aggregate statistics |
| `screens.py`, `review_ui.py` | Provide instructor workflows and the processing lab |

```mermaid
flowchart TD
  A[Upload JPEG or PNG] --> B[Validate and apply EXIF orientation]
  B --> C[Resize, grayscale and blur]
  C --> D[Canny, Otsu and adaptive segmentation]
  D --> E[Close and open adaptive mask]
  E --> F[Find square contours and test quadrilaterals]
  F --> G{Marker arrangement and code valid?}
  G -- No --> H[Reject with registration error]
  G -- Yes --> I[Warp to template coordinates]
  I --> J[Validate outlines and measure interior fill]
  J --> K[Classify and score]
  K --> L[Annotate and inspect]
  L --> M[Resolve ambiguity]
  M --> N[Finalize SQLite transaction]
  N --> O[Reports and analytics]
```

```mermaid
erDiagram
  EXAMS ||--o{ VERSIONS : has
  VERSIONS ||--|{ QUESTIONS : defines
  VERSIONS ||--o{ RESULTS : scores
  EXAMS ||--o{ RESULTS : groups
  STUDENTS ||--|| RESULTS : identifies
  RESULTS ||--|{ QUESTION_RESULTS : contains
```

A new version stores the current title, subject, scoring configuration, template version, and key. Result rows reference that immutable version and contain a snapshot of score totals. Question results store one row per question, including classification, awarded mark, fill measurements, and review status. Each result owns its editable student metadata. The image SHA-256 and exam ID form a unique pair. Finalization writes student, result and detail in one transaction. Confirmed deletion cascades question rows and removes the owned student record.
