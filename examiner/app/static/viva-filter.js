// Client-side category filter for Viva Prep questions - pure show/hide via the existing
// .hidden utility class, no server round-trip. CSP-safe: no inline handlers.
document.addEventListener('DOMContentLoaded', () => {
    const buttons = document.querySelectorAll('.viva-filter-btn');
    const cards = document.querySelectorAll('[data-category]');
    if (!buttons.length) return;
    buttons.forEach((btn) => {
        btn.addEventListener('click', () => {
            const filter = btn.getAttribute('data-filter');
            buttons.forEach((b) => {
                b.classList.toggle('button-primary', b === btn);
                b.classList.toggle('button-ghost', b !== btn);
            });
            cards.forEach((card) => {
                const show = filter === 'all' || card.getAttribute('data-category') === filter;
                card.classList.toggle('hidden', !show);
            });
        });
    });
});
