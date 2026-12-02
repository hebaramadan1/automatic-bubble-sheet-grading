# Image processing methodology

## Acquisition and enhancement

Pillow validates image type and dimensions and applies the embedded EXIF orientation. RGB pixels are converted to OpenCV BGR. Registration runs on at most 1,800 pixels along the longer side to bound computation. OpenCV converts BGR to luminance using approximately 0.114 B + 0.587 G + 0.299 R. A 5 × 5 Gaussian kernel attenuates local noise before segmentation. The rectified page uses a smaller 3 × 3 filter to preserve compact marks.

## Segmentation and contour analysis

Otsu chooses the global threshold that maximizes foreground/background between-class variance. Gaussian adaptive thresholding compares each pixel with a local weighted average minus an offset and is more tolerant of lighting gradients. Canny thresholds gradients with hysteresis and produces a supplementary edge map. [Otsu (1979)](https://ieeexplore.ieee.org/document/4310076) · [Canny (1986)](https://ieeexplore.ieee.org/document/4767851)

A 3 × 3 close connects narrow gaps in the adaptive foreground, followed by an open that removes tiny islands. Closing is dilation followed by erosion. Opening reverses that order.

Contours are filtered by area, polygon vertex count, convexity, aspect ratio and rectangular fill. The candidate centers form convex quadrilaterals. The algorithm verifies the four dark centers, orientation marker geometry, and printed template bit pattern before accepting a registration. The code records template revision, question count and choice count. The instructor still selects the correct examination when different exams use the same layout.

## Perspective and mark recognition

Four point pairs determine a planar homography up to scale. After transforming homogeneous points, Cartesian coordinates are obtained by dividing by the third component. A warp resamples the photograph into a 1000 × 1414 coordinate plane. The PDF renderer and scanner use the same template coordinates. Regional outline coverage detects faint or misaligned scans.

For each bubble, a radius-8 circular mask samples the interior of a radius-12 printed outline. The fill ratio equals the number of foreground pixels in the mask divided by its pixel count. At defaults, 0.55 is a strong fill and 0.15 is the review margin. Multiple strong fills are recorded as multiple. A strong leader with sufficient separation becomes a single selection. Rows below 0.40 are blank, while borderline evidence requires review. The reported top-two margin is a heuristic measurement.

## Alternatives and limits

Page-edge-only detection can be useful for borderless scans but is vulnerable to tabletop edges and clipped paper. Grid-based bubble discovery using Hough circles can account for layout changes, but fixed registered positions produce stable question numbering when filled marks deform the contours. Hard global thresholding is fast but less suitable for shadows. Planar correction assumes a flat sheet. Creases, severe blur, glare, and mismatched templates can reduce usable contrast or registration accuracy.
