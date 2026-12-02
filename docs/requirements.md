# Requirements

| ID | Instructor need | Acceptance condition |
| --- | --- | --- |
| FR-01 | Configure an exam | Save and reopen a named, subject-specific exam with a complete key, 1–80 questions, 2–6 choices and marks per question |
| FR-02 | Print forms | A4 PDF contains identification fields, instructions, four markers, question bubbles and the layout code |
| FR-03 | Import sheets | Single and batch JPEG/PNG uploads, preview, replacement and readable validation errors |
| FR-04 | Register and digitize | Normalize orientation and perspective and reject unregistered or misaligned sheets |
| FR-05 | Interpret marks | Distinguish correct, incorrect, unanswered, multiple and ambiguous responses |
| FR-06 | Calculate grades | Correct responses earn the configured mark. Blanks, wrong and multiple responses earn zero. Review is required for ambiguity |
| FR-07 | Inspect outcomes | Compare original, registered and annotated views and inspect all question outcomes and fill ratios |
| FR-08 | Process a batch | Show progress and independent errors, and make valid drafts available for review |
| FR-09 | Maintain records | Search, filter, update metadata and confirm deletions. Store the original scoring revision |
| FR-10 | Export | A4 PDF, individual result PDF, annotated PNG, CSV and formatted XLSX |
| FR-11 | Analyze | Filter by exam revision and student, set passing percentage, and see summary and question statistics |

The English-language app runs locally on a CPU and keeps student data in SQLite. An image is limited to 20 MB, 28 megapixels and at least 450 pixels per side. A batch admits up to 20 images. The browser session retains drafts until replacement or session loss. Finalized results persist across restarts.
