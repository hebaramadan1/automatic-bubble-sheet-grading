# Project status

The application includes all seven instructor screens, the printable A4 generator, OpenCV registration and grading, manual ambiguity review, saved SQLite grades, downloads, analytics, and the intermediate-stage Processing Lab.

The benchmark matched all 160 labeled answers on eight supported synthetic sheets and rejected both intentionally invalid inputs. Each accepted sheet contained one deliberate ambiguous mark. See the [testing report](docs/testing.md) for per-case latency and accuracy. The [user manual](docs/user-manual.md) covers installation and operation. Demonstration samples are in `assets/demo`.

The demonstrated operating environment is local Windows. The project uses portable Python paths and dependencies. Physical capture, macOS and Linux testing were outside this verification run.
