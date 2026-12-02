# User manual

## Installation and startup

Use the platform-specific commands in the [README](../README.md). Start the app from the project directory and open the local URL printed by Streamlit.

## Create and print an exam

In **Create Examination**, enter a title and subject, configure the questions, choices, and marks, and select the correct choice for each row. Save the configuration. To edit it, select the existing exam. The app saves a new revision for future grading. In **Bubble Sheet Generator**, select the exam, preview the layout, and download the A4 PDF. Print at actual size and preserve the corner markers and layout code.

## Capture, grade, and review

Photograph the flat sheet with the whole page visible. Use diffuse light and avoid glare. In **Grade Answer Sheets**, select the examination and answer-key revision, import a JPEG or PNG, preview it, and process. If a file fails, inspect the message and replace the file in the uploader. In **Grading Results**, select the draft, enter student details, switch among the sheet views, and resolve any ambiguous marks. Save with **Finalize grade**. Drafts are held in the browser session.

## Saved records and exports

In **Saved results**, filter by exam or search by name or ID. Open a record to download its annotation or PDF report, correct student metadata, or delete the result after checking the confirmation box. Download consolidated CSV and Excel from saved results or analytics.

## Troubleshooting

- Registration fails when a corner or the layout code is clipped, obscured, or incompatible with the chosen layout. Reposition the camera and check the selected exam.
- Faint or blurry marks can trigger review or a scan rejection. Rescan in adequate light and inspect the threshold image in the lab.
- Use **Processing Lab** to compare thresholds. Return to the grading page to apply chosen settings to a new batch.
- A duplicate message indicates that the same image bytes already produced a finalized grade for the exam.
