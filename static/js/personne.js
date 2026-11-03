function toggleEnfants(btn) {
    var caches = document.querySelectorAll('.enfant-cache');
    var visible = caches.length > 0 && caches[0].style.display !== 'none' && caches[0].classList.contains('enfant-visible');
    caches.forEach(function(el) {
        if (visible) {
            el.classList.remove('enfant-visible');
        } else {
            el.classList.add('enfant-visible');
        }
    });
    if (visible) {
        btn.innerHTML = btn.getAttribute('data-label-show');
    } else {
        if (!btn.getAttribute('data-label-show')) {
            btn.setAttribute('data-label-show', btn.innerHTML);
        }
        btn.innerHTML = 'Replier ▴';
    }
}
