const lieuxDataEl = document.getElementById('lieux-data');
const lieuxData = lieuxDataEl ? JSON.parse(lieuxDataEl.textContent || '[]') : [];
const markers = [];
let map;

document.addEventListener('DOMContentLoaded', () => {
    if (document.getElementById('famiya-map')) {
        initMap();
    }
});

function initMap() {
    // Centre par défaut sur la France / Europe
    map = L.map('famiya-map', {
        center: [46.603354, 1.888334],
        zoom: 5,
        zoomControl: true
    });

    // Fond de carte OpenStreetMap standard (sans clé d'API requise, rendu sombre via CSS)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributeurs',
        maxZoom: 19
    }).addTo(map);

    geocodeAndPlotLieux();
}

async function geocodeAndPlotLieux() {
    const bounds = [];
    let unlocated = 0;
    const toFetch = [];

    // 1. Charger ce qui est déjà en cache localStorage
    lieuxData.forEach((lieu, idx) => {
        const cacheKey = 'famiya_geo_' + encodeURIComponent(lieu.nom.toLowerCase().trim());
        const cached = localStorage.getItem(cacheKey);
        if (cached) {
            try {
                const coords = JSON.parse(cached);
                lieu.lat = coords.lat;
                lieu.lon = coords.lon;
            } catch (e) {}
        }
        if (lieu.lat && lieu.lon) {
            addMarker(lieu, idx, bounds);
        } else {
            toFetch.push({ lieu, idx });
        }
    });

    // 2. Si bounds non vide, ajuster la vue
    if (bounds.length > 0) {
        map.fitBounds(bounds, { padding: [40, 40], maxZoom: 12 });
    }

    // 3. Géocoder les lieux manquants un par un avec un délai respectueux de Nominatim
    if (toFetch.length > 0) {
        const statusEl = document.getElementById('geo-status');
        if (statusEl) statusEl.style.display = 'flex';

        for (let i = 0; i < toFetch.length; i++) {
            const item = toFetch[i];
            if (statusEl) statusEl.innerText = `🛰️ Localisation : ${i + 1} / ${toFetch.length}...`;

            const coords = await fetchCoords(item.lieu.nom);
            if (coords) {
                item.lieu.lat = coords.lat;
                item.lieu.lon = coords.lon;
                const cacheKey = 'famiya_geo_' + encodeURIComponent(item.lieu.nom.toLowerCase().trim());
                try { localStorage.setItem(cacheKey, JSON.stringify(coords)); } catch (e) {}
                addMarker(item.lieu, item.idx, bounds);
                if (bounds.length === 1) {
                    map.setView([coords.lat, coords.lon], 9);
                } else {
                    map.fitBounds(bounds, { padding: [40, 40], maxZoom: 12 });
                }
            }
            // Pause de 400ms entre les requêtes Nominatim
            await new Promise(r => setTimeout(r, 400));
        }
        if (statusEl) statusEl.style.display = 'none';
    }
}

async function fetchCoords(nomLieu) {
    try {
        const url = `https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(nomLieu)}`;
        const res = await fetch(url, { headers: { 'Accept-Language': 'fr' } });
        if (!res.ok) return null;
        const data = await res.json();
        if (data && data.length > 0) {
            return { lat: parseFloat(data[0].lat), lon: parseFloat(data[0].lon) };
        }
    } catch (err) {
        console.error("Erreur géocodage :", err);
    }
    return null;
}

function addMarker(lieu, idx, bounds) {
    bounds.push([lieu.lat, lieu.lon]);

    // Custom icon marker
    const markerColor = '#38bdf8';
    const iconHtml = `<div style="
        background: #0284c7;
        color: #fff;
        border: 2px solid #38bdf8;
        border-radius: 50%;
        width: 24px;
        height: 24px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 11px;
        font-weight: bold;
        box-shadow: 0 0 10px rgba(56, 189, 248, 0.5);
    ">${lieu.total}</div>`;

    const icon = L.divIcon({
        html: iconHtml,
        className: '',
        iconSize: [24, 24],
        iconAnchor: [12, 12]
    });

    const marker = L.marker([lieu.lat, lieu.lon], { icon: icon }).addTo(map);

    // Contenu du popup
    let popupContent = `
        <div style="font-size: 0.95rem; font-weight: 700; color: #38bdf8; margin-bottom: 6px;">
            📍 ${escapeHtml(lieu.nom)}
        </div>
        <div style="font-size: 0.75rem; color: #94a3b8; margin-bottom: 8px;">
            ${lieu.total} événement${lieu.total > 1 ? 's' : ''} enregistré${lieu.total > 1 ? 's' : ''}
        </div>
        <ul style="margin: 0; padding-left: 14px; font-size: 0.82rem; color: #cbd5e1;">
    `;
    lieu.evenements.slice(0, 15).forEach(ev => {
        const link = ev.personne_id ? `<a href="/personne/${ev.personne_id}" style="color: #38bdf8; text-decoration: none;">${escapeHtml(ev.description)}</a>` : escapeHtml(ev.description);
        const dateTxt = ev.date ? ` <span style="color: #64748b;">(${escapeHtml(ev.date)})</span>` : '';
        popupContent += `<li style="margin-bottom: 4px;">${link}${dateTxt}</li>`;
    });
    if (lieu.evenements.length > 15) {
        popupContent += `<li style="color: #64748b; font-style: italic;">… et ${lieu.evenements.length - 15} autre(s)</li>`;
    }
    popupContent += '</ul>';

    marker.bindPopup(popupContent);
    markers[idx] = marker;
}

function focusLieu(idx) {
    document.querySelectorAll('.lieu-card').forEach(c => c.classList.remove('active'));
    const card = document.getElementById(`card-lieu-${idx}`);
    if (card) card.classList.add('active');

    const m = markers[idx];
    if (m) {
        map.flyTo(m.getLatLng(), Math.max(map.getZoom(), 10), { duration: 0.8 });
        m.openPopup();
    }
}

function filtrerLieux(query) {
    const q = query.toLowerCase().trim();
    lieuxData.forEach((lieu, idx) => {
        const card = document.getElementById(`card-lieu-${idx}`);
        if (!card) return;
        const match = lieu.nom.toLowerCase().includes(q);
        card.style.display = match ? 'block' : 'none';
    });
}

function escapeHtml(text) {
    if (!text) return '';
    const map = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' };
    return text.replace(/[&<>"']/g, m => map[m]);
}
