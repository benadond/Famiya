var visExplanations = {
    'public': '🌐 <strong>Public :</strong> Vos fiches publiques sont consultables sur le site et l\'arbre public par les visiteurs.',
    'contemporains_masques': '🛡️ <strong>Masquer les personnes contemporaines :</strong> Les personnes potentiellement vivantes (pas de date de décès et née il y a moins de 80 ans ou date de naissance inconnue) sont masquées/anonymisées ("Personne privée") dans le public.',
    'prive': '🔒 <strong>Tout mon arbre privé :</strong> Rien n\'apparaît dans le public (ni dans la recherche publique, ni dans l\'arbre public).'
};

function updateVisExplanation(val) {
    var box = document.getElementById("vis-explanation-box");
    if (box && visExplanations[val]) {
        box.innerHTML = visExplanations[val];
    }
}

document.addEventListener("DOMContentLoaded", function() {
    var selectEl = document.getElementById("select-confidentialite-arbre");
    if (selectEl) {
        updateVisExplanation(selectEl.value);
    }
});
