"""
Updates the two test assertions that checked for the literal `<dialog open ...>` string -
the `open` attribute is intentionally gone now (the dialog opens via .showModal() instead).

Idempotent. Run from the `examiner` project root:

    python patch_upload_dialog_tests.py
    python -m pytest -q
"""
from pathlib import Path

TEST = Path("tests/security/test_upload_route.py")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        print(f"skip (already applied): {label}")
        return text
    count = text.count(old)
    assert count == 1, f"expected exactly 1 match for {label!r}, found {count}"
    return text.replace(old, new, 1)


src = TEST.read_text()

src = replace_once(
    src,
    '    assert \'<dialog open id="upload-help-dialog"\' in first.text\n',
    '    assert \'<dialog id="upload-help-dialog"\' in first.text\n',
    "test_upload_route.py: shows-once assertion",
)

src = replace_once(
    src,
    "    start = page.index('<dialog open id=\"upload-help-dialog\"')\n",
    "    start = page.index('<dialog id=\"upload-help-dialog\"')\n",
    "test_upload_route.py: stylesheet-class assertion",
)

TEST.write_text(src)
print("done.")
