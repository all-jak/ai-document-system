"""No test may ask a real AI model, not even on a computer where the app is set up for one."""

import os

for name in [name for name in os.environ if name.upper().startswith("DOCINTEL_AI_")]:
    del os.environ[name]
