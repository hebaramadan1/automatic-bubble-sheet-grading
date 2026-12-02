# Automatic Bubble Sheet Grading System
## Final academic report

### 1. Abstract
This project implements a local optical mark recognition workflow for multiple-choice examinations. A shared deterministic template connects printable PDFs with computer vision. Contour analysis and projective registration align each photograph. A fill-ratio classifier and review queue turn mark measurements into traceable grades.

### 2. Introduction
Optical mark recognition is an application of digital image processing in which a known paper layout turns a recognition problem into measurement at expected regions. Registration lets the same coordinates be applied to images captured under different orientations and perspectives.

### 3. Problem statement
Instructors repeatedly compare physical marks against an answer key and transfer scores to a gradebook. Manual handling consumes time and can introduce transcription errors. A digital workflow should preserve evidence for difficult grading decisions.

### 4. Project objectives
The system generates compatible exam forms, interprets marks in images, computes scores, and stores the results with the scoring revision. A processing lab exposes intermediate images and threshold settings for teaching and examination.

### 5. Background and related concepts
Gaussian filtering treats image noise as high-frequency variation. Thresholding segments dark foreground into a binary mask. Contour tests recover geometric structure. A homography describes the projection between a nearly planar sheet and its normalized coordinates. See the [methodology](methodology.md) for the operational details.

### 6. Requirements analysis
Instructors need exam configuration, single and batch processing, uncertainty review, durable local records, and exports. Demonstrators need both a reproducible benchmark and visible processing stages. The numbered acceptance conditions appear in the [requirements document](requirements.md).

### 7. System design
The system separates examination and grading models, template definition, image processing, storage, reporting, and UI. The [system design](design.md) contains the data flow and entity relationships.

### 8. Image processing methodology
The scanner preprocesses the image, finds candidate marker quadrilaterals, verifies the template signature, and rectifies the page. It tests outline coverage and obtains the foreground fraction inside each expected bubble. A strong fill and adequate separation support a single selection, while less decisive evidence is sent to review.

### 9. Implementation
Streamlit provides the instructor workflow. OpenCV and NumPy handle the image pipeline. ReportLab renders printable forms and student reports. SQLite stores exam versions and finalized question outcomes. Pandas and OpenPyXL support summaries and exports.

### 10. Testing and evaluation
The [testing report](testing.md) lists expected outcomes, observed metrics, rejection cases, and the test commands. The synthetic fixture generator rasterizes the actual printable PDF, applies known marks, and uses deterministic image transformations.

### 11. Results and discussion
The benchmark compares both detected choices and classification with the known marks. Comparing exact score separately reveals whether a detection difference affected a grade. Review counts quantify cases deliberately deferred to an instructor. The [testing report](testing.md) records the measured results.

The scanner matched all 160 labeled answers on eight supported synthetic sheets. All eight provisional grades were exact. The missing-marker and corrupted-file cases were rejected, and one partial mark per accepted sheet was flagged for review. Mean processing time for accepted inputs was 0.332 seconds in the Windows benchmark.

### 12. Limitations
The capture must show the four registration markers and printed layout code. The code identifies compatible geometry. The instructor selects the exam and key revision. Printed or photographed forms with heavy blur, glare, or curvature can fail registration or produce uncertain marks. Real-world capture performance needs a separate evaluation.

### 13. Future work
Collect anonymized single-device and multi-device captures across printers and writing instruments. Compare confidence margin settings on a held-out sample, measure rejection and review costs, and study local geometric correction for curved pages.

### References

- Nobuyuki Otsu (1979). [A Threshold Selection Method from Gray-Level Histograms](https://ieeexplore.ieee.org/document/4310076).
- John Canny (1986). [A Computational Approach to Edge Detection](https://ieeexplore.ieee.org/document/4767851).
