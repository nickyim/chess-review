"""Reminder to bump CLASSIFIER_VERSION when labelling code changes.

Saved analyses are re-labelled only when their stored classifier_version is
older than CLASSIFIER_VERSION, so changing the rules without bumping it would
leave old games with stale labels.

The fingerprint is a hash of the labelling modules' syntax tree, so comments,
docstrings and formatting don't count, but any code change (a threshold, a
rule) does. When this test fails:

  - If labelling behaviour changed: bump CLASSIFIER_VERSION in
    analysis/labelling.py, then refresh the snapshot.
  - If it didn't (pure refactor): just refresh the snapshot.

Refresh with:  UPDATE_CLASSIFIER_FINGERPRINT=1 pytest tests/test_classifier_version.py
"""

import ast
import hashlib
import json
import os
from pathlib import Path

from analysis.labelling import CLASSIFIER_VERSION

BACKEND = Path(__file__).resolve().parent.parent
MODULES = ["analysis/classifier.py", "analysis/labelling.py"]
SNAPSHOT = Path(__file__).with_name("classifier_fingerprint.json")


class _StripDocsAndVersion(ast.NodeTransformer):
    def _strip_docstring(self, node):
        body = getattr(node, "body", None)
        if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                and isinstance(body[0].value.value, str):
            node.body = body[1:] or [ast.Pass()]
        return node

    def visit_Module(self, node):
        self.generic_visit(node)
        node = self._strip_docstring(node)
        node.body = [
            n for n in node.body
            if not (isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "CLASSIFIER_VERSION" for t in n.targets))
        ]
        return node

    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        return self._strip_docstring(node)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef


def fingerprint() -> str:
    digest = hashlib.sha256()
    for rel in MODULES:
        tree = _StripDocsAndVersion().visit(ast.parse((BACKEND / rel).read_text()))
        digest.update(rel.encode())
        digest.update(ast.dump(tree, include_attributes=False).encode())
    return digest.hexdigest()


def test_classifier_version_bumped_when_labelling_changes():
    current = {"classifier_version": CLASSIFIER_VERSION, "fingerprint": fingerprint()}
    if os.environ.get("UPDATE_CLASSIFIER_FINGERPRINT"):
        SNAPSHOT.write_text(json.dumps(current, indent=2) + "\n")
    saved = json.loads(SNAPSHOT.read_text())

    if current["fingerprint"] != saved["fingerprint"]:
        assert current["classifier_version"] != saved["classifier_version"], (
            "Labelling code changed but CLASSIFIER_VERSION is still "
            f"{CLASSIFIER_VERSION}. If behaviour changed, bump it in analysis/labelling.py. "
            "Then refresh the snapshot: UPDATE_CLASSIFIER_FINGERPRINT=1 pytest tests/test_classifier_version.py"
        )
        raise AssertionError(
            "CLASSIFIER_VERSION was bumped; refresh the snapshot: "
            "UPDATE_CLASSIFIER_FINGERPRINT=1 pytest tests/test_classifier_version.py"
        )
    assert current["classifier_version"] == saved["classifier_version"], (
        "CLASSIFIER_VERSION changed without a labelling code change; refresh the snapshot "
        "(UPDATE_CLASSIFIER_FINGERPRINT=1 pytest tests/test_classifier_version.py) or revert the bump."
    )
