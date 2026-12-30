// CSP-safe replacement for inline onclick="return confirm(...)" / onsubmit="return confirm(...)".
// The app's CSP is script-src 'self' 'nonce-...' with no 'unsafe-inline', so inline event-handler
// attributes are silently dropped by the browser - this listens for a data-confirm attribute instead.
document.querySelectorAll('[data-confirm]').forEach((el) => {
    const handler = (event) => {
        if (!window.confirm(el.getAttribute('data-confirm'))) {
            event.preventDefault();
        }
    };
    el.addEventListener(el.tagName === 'FORM' ? 'submit' : 'click', handler);
});
