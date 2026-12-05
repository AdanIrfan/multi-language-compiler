import contextlib
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from c_compiler import CCompiler  # noqa: E402
from cpp_compiler import CppCompiler  # noqa: E402
from python_compiler import PythonCompiler  # noqa: E402

COMPILERS = {"C": CCompiler, "C++": CppCompiler, "Python": PythonCompiler}


def compile_source(language, code, stdin=""):
    """Run the full pipeline in-process; returns (analysis, execution, log)."""
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        analysis, execution = COMPILERS[language](code, stdin).compile()
    return analysis, execution, log.getvalue()
