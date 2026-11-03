// Desktop dropdown
function toggleFamiyaDropdown(event) {
    event.preventDefault();
    event.stopPropagation();
    var container = event.currentTarget.closest('.famiya-dropdown');
    if (container) {
        var wasOpen = container.classList.contains('open');
        document.querySelectorAll('.famiya-dropdown.open').forEach(function(d) {
            d.classList.remove('open');
        });
        if (!wasOpen) {
            container.classList.add('open');
        }
    }
}

document.addEventListener('click', function(e) {
    var dropdowns = document.querySelectorAll('.famiya-dropdown.open');
    dropdowns.forEach(function(d) {
        if (!d.contains(e.target)) {
            d.classList.remove('open');
        }
    });
});

// Mobile nav
function openMobileNav() {
    var overlay = document.getElementById('mobile-nav-overlay');
    var btn = document.getElementById('hamburger-btn');
    if (overlay) {
        overlay.classList.add('open');
        document.body.style.overflow = 'hidden';
    }
    if (btn) btn.setAttribute('aria-expanded', 'true');
}

function closeMobileNav() {
    var overlay = document.getElementById('mobile-nav-overlay');
    var btn = document.getElementById('hamburger-btn');
    if (overlay) {
        overlay.classList.remove('open');
        document.body.style.overflow = '';
    }
    if (btn) btn.setAttribute('aria-expanded', 'false');
}

function closeMobileNavOnOverlay(event) {
    // Close only if clicking directly on the overlay (not the panel)
    if (event.target === document.getElementById('mobile-nav-overlay')) {
        closeMobileNav();
    }
}

// Close on Escape
document.addEventListener('keydown', function(e) {
    var overlay = document.getElementById('mobile-nav-overlay');
    if ((e.key === 'Escape' || e.keyCode === 27) && overlay && overlay.classList.contains('open')) {
        closeMobileNav();
    }
});
