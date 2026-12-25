"""Everything an invoice can look like in the tests and in the evaluation.

Whoever changes a prompt until it works on some layouts finds it better than it is. So a few
layouts are kept aside, and how well those are read says more.
"""

from evaluation.drawing import Layout
from evaluation.layouts.others_1 import OTHERS_1
from evaluation.layouts.others_2 import OTHERS_2
from evaluation.layouts.others_3 import OTHERS_3
from evaluation.layouts.own import OWN
from evaluation.layouts.unseen import UNSEEN

KNOWN: dict[str, Layout] = OWN | OTHERS_1 | OTHERS_2 | OTHERS_3
"""Prompts may be tried out on these, and never on the unseen ones."""
LAYOUTS = KNOWN | UNSEEN
