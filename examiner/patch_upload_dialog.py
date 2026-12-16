"""
Makes the upload-error popup a true modal: drops the `open` attribute (which only faked a
backdrop via box-shadow, with no focus trap and no Escape-to-close) and opens it with
.showModal() instead, via a CSP-nonce'd script. Also adds a red error icon.

Idempotent. Run from the `examiner` project root:

    python patch_upload_dialog.py
    python -m pytest -q
"""
from pathlib import Path

TEMPLATE = Path("app/templates/project_detail.html")
CSS = Path("app/static/style.css")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        print(f"skip (already applied): {label}")
        return text
    count = text.count(old)
    assert count == 1, f"expected exactly 1 match for {label!r}, found {count}"
    return text.replace(old, new, 1)


# ---------------------------------------------------------------- template

src = TEMPLATE.read_text()
src = replace_once(
    src,
    '<dialog open id="upload-help-dialog" class="upload-dialog" role="alertdialog" '
    'aria-labelledby="upload-help-title" aria-describedby="upload-help-body">\n'
    '    <h2 id="upload-help-title">We couldn\u2019t accept that file</h2>\n'
    '    <div id="upload-help-body">\n'
    '        <p>{{ upload_messages[upload_error] }}</p>\n'
    '        {% if upload_steps.get(upload_error) %}\n'
    '        <p><strong>How to fix it</strong></p>\n'
    '        <ol>\n'
    '            {% for step in upload_steps[upload_error] %}<li>{{ step }}</li>\n'
    '            {% endfor %}\n'
    '        </ol>\n'
    '        {% endif %}\n'
    '    </div>\n'
    '    <form method="dialog" class="upload-dialog-actions">\n'
    '        <button type="submit" class="button button-primary" autofocus>OK</button>\n'
    '    </form>\n'
    '</dialog>\n'
    '{% endif %}\n',
    '<dialog id="upload-help-dialog" class="upload-dialog" role="alertdialog" '
    'aria-labelledby="upload-help-title" aria-describedby="upload-help-body">\n'
    '    <svg class="upload-dialog-icon" viewBox="0 0 24 24" width="48" height="48" aria-hidden="true" focusable="false">\n'
    '        <circle cx="12" cy="12" r="11" fill="#dc2626"></circle>\n'
    '        <path d="M8 8l8 8M16 8l-8 8" stroke="#fff" stroke-width="2" stroke-linecap="round"></path>\n'
    '    </svg>\n'
    '    <h2 id="upload-help-title">We couldn\u2019t accept that file</h2>\n'
    '    <div id="upload-help-body">\n'
    '        <p>{{ upload_messages[upload_error] }}</p>\n'
    '        {% if upload_steps.get(upload_error) %}\n'
    '        <p><strong>How to fix it</strong></p>\n'
    '        <ol>\n'
    '            {% for step in upload_steps[upload_error] %}<li>{{ step }}</li>\n'
    '            {% endfor %}\n'
    '        </ol>\n'
    '        {% endif %}\n'
    '    </div>\n'
    '    <form method="dialog" class="upload-dialog-actions">\n'
    '        <button type="submit" class="button button-primary" autofocus>OK</button>\n'
    '    </form>\n'
    '</dialog>\n'
    '<script nonce="{{ request.state.csp_nonce }}">\n'
    '    document.getElementById("upload-help-dialog").showModal();\n'
    '</script>\n'
    '{% endif %}\n',
    "project_detail.html: true modal + error icon",
)
TEMPLATE.write_text(src)

# ---------------------------------------------------------------- css

src = CSS.read_text()
src = replace_once(
    src,
    '.upload-dialog h2 { text-align: center; margin-bottom: var(--space-md); }\n',
    '.upload-dialog-icon { display: block; margin: 0 auto var(--space-md); }\n'
    '.upload-dialog h2 { text-align: center; margin-bottom: var(--space-md); }\n',
    "style.css: .upload-dialog-icon",
)
CSS.write_text(src)

print("done.")
