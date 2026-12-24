"""LearnTour: learning-aware code tours that co-evolve with the code. See cli.py for the commands."""
VERSION = "0.3.0.dev0"  # defined before the imports below, which use it

from .author import (  # noqa: E402,F401
    CI_WORKFLOW, CODETOUR_DIRS, add_step, ask, ask_objectives, ci_workflow, init, init_vscode, interactive,
    new_tour, repo_path, slug, why_not_reviewed, write_new)
from .check import (  # noqa: E402,F401
    SEVERITY, annotation, change_size, check_step, check_tours, count_statuses, fingerprint, list_tours,
    mark_reviewed, overview, replay, report)
from .cli import _entry, fail, main, run_command  # noqa: E402,F401
from .explain import STATUSES, explain_status  # noqa: E402,F401
from .git import Git, Reader, find_root  # noqa: E402,F401
from .suggest import recorded_at, suggest_anchor, suggest_anchors, tour_history  # noqa: E402,F401
from .symbols import (  # noqa: E402,F401
    LANG_BY_EXT, NOT_NAMES, declarations_braced, declarations_python, declared, enclosing_symbol, resolve,
    resolve_braced, resolve_python)
from .tours import (  # noqa: E402,F401
    FADE_PROMPT, LEVELS, UserError, checkpoint_text, default_tours, find_tour, load_tours, ordered, render,
    save_tour, validate)
