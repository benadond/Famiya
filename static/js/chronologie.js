function filtrerEvents(type, btn) {
    document.querySelectorAll('.chrono-filter-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');

    const items = document.querySelectorAll('.stream-item');
    items.forEach(it => {
        if (type === 'all' || it.dataset.type === type) {
            it.style.display = 'block';
        } else {
            it.style.display = 'none';
        }
    });

    // Masquer les sections de décennie vides
    document.querySelectorAll('.decade-section').forEach(sec => {
        const visible = sec.querySelectorAll('.stream-item[style*="display: block"], .stream-item:not([style*="display: none"])');
        sec.style.display = visible.length > 0 ? 'block' : 'none';
    });
}
