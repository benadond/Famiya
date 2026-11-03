// --- Visualiseur interactif de l'image (Pan, Zoom, Filtres) ---
let scale = 1;
let posX = 0;
let posY = 0;
let isDragging = false;
let startX = 0;
let startY = 0;
let rotation = 0;
let isInverted = false;

function applyTransform() {
    const img = document.getElementById('docImage');
    if (img) {
        img.style.transform = `translate(${posX}px, ${posY}px) scale(${scale}) rotate(${rotation}deg)`;
    }
}

function zoomIn() {
    scale = Math.min(scale * 1.25, 6);
    applyTransform();
}

function zoomOut() {
    scale = Math.max(scale / 1.25, 0.3);
    applyTransform();
}

function rotateImg() {
    rotation = (rotation + 90) % 360;
    applyTransform();
}

function resetTransform() {
    scale = 1;
    posX = 0;
    posY = 0;
    rotation = 0;
    isInverted = false;
    const contrastSlider = document.getElementById('contrastSlider');
    const brightSlider = document.getElementById('brightSlider');
    const invertBtn = document.getElementById('invertBtn');
    if (contrastSlider) contrastSlider.value = 100;
    if (brightSlider) brightSlider.value = 100;
    if (invertBtn) invertBtn.classList.remove('active');
    updateFilters();
    applyTransform();
}

function toggleInvert() {
    isInverted = !isInverted;
    const invertBtn = document.getElementById('invertBtn');
    if (invertBtn) invertBtn.classList.toggle('active', isInverted);
    updateFilters();
}

function updateFilters() {
    const img = document.getElementById('docImage');
    const contrastSlider = document.getElementById('contrastSlider');
    const brightSlider = document.getElementById('brightSlider');
    if (!img) return;
    const contrast = contrastSlider ? contrastSlider.value : 100;
    const brightness = brightSlider ? brightSlider.value : 100;
    const invert = isInverted ? 'invert(1)' : 'invert(0)';
    img.style.filter = `contrast(${contrast}%) brightness(${brightness}%) ${invert}`;
}

function handleWheel(e) {
    e.preventDefault();
    const delta = e.deltaY > 0 ? 0.9 : 1.1;
    scale = Math.min(Math.max(scale * delta, 0.3), 6);
    applyTransform();
}

function handleMouseDown(e) {
    isDragging = true;
    startX = e.clientX - posX;
    startY = e.clientY - posY;
}

window.addEventListener('mousemove', (e) => {
    if (!isDragging) return;
    posX = e.clientX - startX;
    posY = e.clientY - startY;
    applyTransform();
});

window.addEventListener('mouseup', () => {
    isDragging = false;
});

// --- Appel AJAX pour la transcription IA ---
async function lancerTranscriptionIA() {
    const btn = document.getElementById('btnLancerIA');
    const spinner = document.getElementById('aiBtnSpinner');
    const btnText = document.getElementById('aiBtnText');
    const statusMsg = document.getElementById('aiStatusMsg');
    const textarea = document.getElementById('transcriptionField');

    if (!btn) return;

    const modeSelect = document.getElementById('aiModeSelect');
    const mode = modeSelect ? modeSelect.value : 'equilibre';

    const indicesInput = document.getElementById('aiIndicesInput');
    const indices = indicesInput ? indicesInput.value.trim() : '';

    btn.disabled = true;
    if (modeSelect) modeSelect.disabled = true;
    if (indicesInput) indicesInput.disabled = true;
    if (spinner) spinner.style.display = 'inline-block';
    if (btnText) btnText.textContent = "Déchiffrage...";
    if (statusMsg) {
        statusMsg.style.display = 'block';
        statusMsg.style.color = '#38bdf8';
        if (mode === 'rapide') {
            statusMsg.textContent = "⚡ Déchiffrage express en cours...";
        } else if (mode === 'approfondi') {
            statusMsg.textContent = "🔍 Déchiffrage approfondi en cours (analyse minutieuse des graphies anciennes)...";
        } else {
            statusMsg.textContent = "⏳ Déchiffrage paléographique optimisé en cours...";
        }
    }

    const apiUrl = btn.getAttribute('data-url');
    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content')
        || document.querySelector('input[name="csrf_token"]')?.value;

    try {
        const response = await fetch(apiUrl, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrfToken
            },
            body: JSON.stringify({ mode: mode, indices: indices })
        });

        const data = await response.json();

        if (data.success) {
            if (textarea) textarea.value = data.transcription;
            if (statusMsg) {
                statusMsg.style.color = '#4ade80';
                statusMsg.textContent = "✓ Transcription effectuée avec succès ! Vous pouvez la relire, l'ajuster puis l'enregistrer.";
            }
        } else {
            if (statusMsg) {
                statusMsg.style.color = '#fca5a5';
                statusMsg.textContent = "❌ " + (data.error || "Une erreur est survenue lors de la transcription.");
            }
        }
    } catch (err) {
        if (statusMsg) {
            statusMsg.style.color = '#fca5a5';
            statusMsg.textContent = "❌ Erreur de communication avec le serveur : " + err.message;
        }
    } finally {
        btn.disabled = false;
        if (modeSelect) modeSelect.disabled = false;
        if (indicesInput) indicesInput.disabled = false;
        if (spinner) spinner.style.display = 'none';
        if (btnText) btnText.textContent = "✨ Relancer le déchiffrage IA";
    }
}

function copierTranscription() {
    const textarea = document.getElementById('transcriptionField');
    if (!textarea || !textarea.value) return;
    navigator.clipboard.writeText(textarea.value).then(() => {
        alert("Transcription copiée dans le presse-papiers !");
    }).catch(err => {
        console.error("Erreur copie :", err);
    });
}

// --- Logique du sélecteur avec recherche de personnes ---
function initPersonSelectDropdown() {
    const wrap = document.getElementById('rattacherCombobox');
    if (!wrap) return;
    const trigger = document.getElementById('customSelectTrigger');
    const menu = document.getElementById('customSelectMenu');
    const searchInput = document.getElementById('customSelectSearch');
    const labelEl = document.getElementById('customSelectLabel');
    const hiddenInput = document.getElementById('rattacherPersonneId');
    const items = wrap.querySelectorAll('.custom-option-item');
    const emptyMsg = document.getElementById('customOptionsEmpty');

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
            hiddenInput.value = id;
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

// --- Fonctions Modal Nouvelle Personne ---
function ouvrirModalNouvellePersonne() {
    const m = document.getElementById('modalNouvellePersonne');
    if (m) {
        m.style.display = 'flex';
        setTimeout(() => {
            const input = document.getElementById('quickNom');
            if (input) input.focus();
        }, 50);
    }
}

function fermerModalNouvellePersonne() {
    const m = document.getElementById('modalNouvellePersonne');
    if (m) m.style.display = 'none';
}

window.addEventListener('click', (e) => {
    const m = document.getElementById('modalNouvellePersonne');
    if (m && e.target === m) {
        fermerModalNouvellePersonne();
    }
});

document.addEventListener('DOMContentLoaded', initPersonSelectDropdown);
