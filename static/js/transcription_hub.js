function showFilename(input) {
    const display = document.getElementById('selectedFilename');
    if (input.files && input.files[0]) {
        display.style.display = 'block';
        display.textContent = 'Fichier sélectionné : ' + input.files[0].name;
    } else {
        display.style.display = 'none';
    }
}

// Sélecteur avec recherche intégrée au menu déroulant
function initHubPersonSelect() {
    const wrap = document.getElementById('hubPersonSelectWrap');
    if (!wrap) return;
    const trigger = document.getElementById('hubCustomSelectTrigger');
    const menu = document.getElementById('hubCustomSelectMenu');
    const searchInput = document.getElementById('hubCustomSelectSearch');
    const labelEl = document.getElementById('hubCustomSelectLabel');
    const hiddenId = document.getElementById('hubPersonneId');
    const items = wrap.querySelectorAll('.custom-option-item');
    const emptyMsg = document.getElementById('hubCustomOptionsEmpty');

    function filterItems(query) {
        const q = query.trim().toLowerCase();
        let visibleCount = 0;
        items.forEach(item => {
            const id = item.dataset.id;
            const searchTxt = (item.dataset.search || item.dataset.label || '').toLowerCase();
            if (id === '0' || !q || searchTxt.includes(q)) {
                item.style.display = 'flex';
                visibleCount++;
            } else {
                item.style.display = 'none';
            }
        });
        if (emptyMsg) {
            emptyMsg.style.display = visibleCount === 0 ? 'block' : 'none';
        }
    }

    if (trigger) {
        trigger.addEventListener('click', (e) => {
            e.stopPropagation();
            const isOpen = menu.classList.contains('open');
            if (isOpen) {
                menu.classList.remove('open');
                trigger.classList.remove('active');
            } else {
                menu.classList.add('open');
                trigger.classList.add('active');
                searchInput.value = '';
                filterItems('');
                setTimeout(() => searchInput.focus(), 50);
            }
        });
    }

    if (searchInput) {
        searchInput.addEventListener('input', (e) => {
            filterItems(e.target.value);
        });

        searchInput.addEventListener('click', (e) => {
            e.stopPropagation();
        });
    }

    items.forEach(item => {
        item.addEventListener('click', (e) => {
            e.stopPropagation();
            const id = item.dataset.id;
            const label = item.dataset.label;
            hiddenId.value = id;
            labelEl.textContent = label;
            items.forEach(it => it.classList.remove('selected'));
            item.classList.add('selected');
            menu.classList.remove('open');
            trigger.classList.remove('active');
        });
    });

    document.addEventListener('click', (e) => {
        if (!wrap.contains(e.target)) {
            menu.classList.remove('open');
            if (trigger) trigger.classList.remove('active');
        }
    });
}

document.addEventListener('DOMContentLoaded', initHubPersonSelect);
