# research/

Notebooks and exploratory analysis (feature research, walk-forward sweeps,
model selection per §7).

**Hard rule (Appendix A):** `research/` may import `src/`, never the reverse.
Production code must not depend on notebook artifacts. Trained models move to
production only through the model registry (§7.4), never by pickling from here.
