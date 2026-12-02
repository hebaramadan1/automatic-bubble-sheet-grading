# Testing and evaluation

## Method

The synthetic harness renders the actual A4 PDF at double its native resolution and resamples to 1000 × 1414 pixels. It draws known marks into the shared template coordinates. Every supported sheet contains 16 correct answers, one wrong answer, one unanswered question, one multiple response and one partial response intended for review. Distortion cases change one capture condition at a time. Gaussian noise uses seed 3821.

A response matches when both the detected choices and the classification match the ground truth. An exact automated grade matches the expected provisional score of 16/20 before manual review. Processing time covers decoding through registration and mark detection, including score comparison. It excludes fixture generation, browser rendering, file upload, and human review.

## Measured synthetic results

| Case | Expected | Observed | Seconds | Outcome |
| --- | --- | --- | ---: | --- |
| Aligned | 20 matches and score 16/20 | 20 matches, exact score | 0.662 | Pass |
| 90° rotation | Same grade after orientation correction | 20 matches, exact score | 0.356 | Pass |
| 11° tilted and scaled | Same grade after registration | 20 matches, exact score | 0.273 | Pass |
| Projective skew | Same grade after rectification | 20 matches, exact score | 0.230 | Pass |
| 560 × 792 | Same grade at reduced resolution | 20 matches, exact score | 0.158 | Pass |
| Brightness gradient | Same grade under uneven brightness | 20 matches, exact score | 0.270 | Pass |
| Hard shadow | Same grade with a darkened left region | 20 matches, exact score | 0.276 | Pass |
| Gaussian noise | Same grade with seed 3821 and sigma 8 | 20 matches, exact score | 0.431 | Pass |
| Missing corner marker | Reject with registration error | Rejected | 0.388 | Pass |
| Corrupted file | Reject with decode error | Rejected | 0.494 | Pass |

- **Answer detection accuracy:** 160 / 160 = **100%**, meeting the 95% target on this controlled set.
- **Exact provisional grading accuracy:** 8 / 8 = **100%**.
- **Successfully processed:** 8. **Rejected:** 2 expected rejections.
- **Answers requiring review:** 8, one partial mark per supported sheet.
- **Mean processing time:** 0.332 seconds per accepted sheet in this Windows run. Accepted times ranged from 0.158 to 0.662 seconds.

The mixed-state workflow also checks the post-review score of 17/20 after assigning the correct option to question 5. The SQLite record retains that original scoring revision.

## Automated coverage

The complete suite passed **25 tests** on Windows with Python 3.14.6, Streamlit 1.62.0, OpenCV 4.14.0, and ReportLab 4.5.1. The local Streamlit server returned a healthy response. The PDF layout was visually checked using the rasterized demonstration sheet.

| Area | Expected behavior |
| --- | --- |
| Classification and scoring | Single, blank, multiple and borderline fills get the intended state. Mark totals and percentage match the key |
| Template geometry | Question positions remain within the A4 coordinate plane at supported boundary sizes |
| Registration | Correct orientation with EXIF and image-space transformation. Reject a mismatched layout and corrupted images |
| Morphology | Remove a thresholded speck while preserving a marker-scale region |
| Persistence | Reject identical image submissions for the same exam, preserve historical scoring, and allow metadata correction and deletion |
| Exports | PDF, PNG, CSV and XLSX artifacts are generated and spreadsheet text is preserved safely |
| Streamlit pages | Exercise dashboard, exam creation, printable preview, batch isolation, grading review, finalization, analytics and lab |

## Reproduce

Run `python -m pytest` after installing the development requirements. Run `python -m scripts.generate_test_samples` to generate the fixtures and JSON evaluation. The checkout includes demonstration copies of the aligned and perspective samples.

## Scope of the evidence

These inputs are derived from one clean 20-question template with controlled marks. An additional automated test exercises an 80-question, six-choice layout. This run used synthetic samples only. Capture from real printers and phones, heavy glare, page curvature, rough erasures, and different writing implements need separate evaluation. Timing depends on the machine and workload.
