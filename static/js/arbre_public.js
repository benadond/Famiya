var arbreDataEl = document.getElementById("arbre-public-data");
var arbreConfig = arbreDataEl ? JSON.parse(arbreDataEl.textContent || '{}') : {};
var currentTargetId = arbreConfig.personneId;
var genHaut = arbreConfig.genHaut || 2;
var genBas = arbreConfig.genBas || 2;
var isFetchingTree = false;
var personMap = {};

var topBars = document.getElementById("top-bars-wrapper");
var btnShowHeader = document.getElementById("btn-show-header");

function hideTopBars() {
    if (topBars && !topBars.classList.contains("hidden-header")) {
        topBars.classList.add("hidden-header");
        if (btnShowHeader) btnShowHeader.style.display = "block";
    }
}

function revealTopBars() {
    if (topBars && topBars.classList.contains("hidden-header")) {
        topBars.classList.remove("hidden-header");
        if (btnShowHeader) btnShowHeader.style.display = "none";
    }
    if (document.body.classList.contains("tree-window-maximized")) {
        updateWindowMaximizeUI(false);
    }
}

// Mode Agrandir l'arbre dans la fenêtre
function isTreeWindowMaximized() {
    return document.body.classList.contains("tree-window-maximized");
}

function updateWindowMaximizeUI(isMaximized) {
    var toolbarBtnText = document.getElementById("maximize-toolbar-text");
    var toolbarBtnIcon = document.getElementById("maximize-toolbar-icon");
    var floatingBtn = document.getElementById("btn-maximize-floating");
    var toolbarBtn = document.getElementById("btn-maximize-toolbar");

    if (isMaximized) {
        document.body.classList.add("tree-window-maximized");
        if (floatingBtn) {
            floatingBtn.innerHTML = "👁️";
            floatingBtn.title = "Réafficher la barre de navigation (Échap)";
            floatingBtn.classList.add("active");
        }
        if (toolbarBtnIcon) toolbarBtnIcon.innerHTML = "👁️";
        if (toolbarBtnText) toolbarBtnText.innerText = "Réafficher menus";
        if (toolbarBtn) toolbarBtn.classList.add("active");
        hideTopBars();
    } else {
        document.body.classList.remove("tree-window-maximized");
        if (floatingBtn) {
            floatingBtn.innerHTML = "👁️";
            floatingBtn.title = "Agrandir l'arbre / Masquer les menus (Échap)";
            floatingBtn.classList.remove("active");
        }
        if (toolbarBtnIcon) toolbarBtnIcon.innerHTML = "👁️";
        if (toolbarBtnText) toolbarBtnText.innerText = "Agrandir l'arbre";
        if (toolbarBtn) toolbarBtn.classList.remove("active");
    }
}

function toggleWindowMaximizeTree() {
    if (!isTreeWindowMaximized()) {
        updateWindowMaximizeUI(true);
    } else {
        revealTopBars();
    }
}

// Mode Vrai Plein Écran Navigateur
function isNativeFullscreen() {
    return !!(document.fullscreenElement ||
              document.webkitFullscreenElement ||
              document.msFullscreenElement);
}

function updateNativeFullscreenUI(isFS) {
    var toolbarBtnText = document.getElementById("fullscreen-toolbar-text");
    var toolbarBtnIcon = document.getElementById("fullscreen-toolbar-icon");
    var floatingBtn = document.getElementById("btn-fullscreen-floating");
    var toolbarBtn = document.getElementById("btn-fullscreen-toolbar");

    if (isFS) {
        document.body.classList.add("fullscreen-native-active");
        if (floatingBtn) {
            floatingBtn.innerHTML = "🗗";
            floatingBtn.title = "Quitter le plein écran F11 (Échap)";
            floatingBtn.classList.add("active");
        }
        if (toolbarBtnIcon) toolbarBtnIcon.innerHTML = "🗗";
        if (toolbarBtnText) toolbarBtnText.innerText = "Quitter F11";
        if (toolbarBtn) toolbarBtn.classList.add("active");
        hideTopBars();
    } else {
        document.body.classList.remove("fullscreen-native-active");
        if (floatingBtn) {
            floatingBtn.innerHTML = "⛶";
            floatingBtn.title = "Vrai plein écran navigateur (F11)";
            floatingBtn.classList.remove("active");
        }
        if (toolbarBtnIcon) toolbarBtnIcon.innerHTML = "⛶";
        if (toolbarBtnText) toolbarBtnText.innerText = "Plein écran (F11)";
        if (toolbarBtn) toolbarBtn.classList.remove("active");
        if (!isTreeWindowMaximized()) {
            revealTopBars();
        }
    }
}

function toggleNativeFullscreenTree() {
    if (!isNativeFullscreen()) {
        var elem = document.documentElement;
        if (elem.requestFullscreen) {
            elem.requestFullscreen().catch(function(err) {});
        } else if (elem.webkitRequestFullscreen) {
            elem.webkitRequestFullscreen();
        } else if (elem.msRequestFullscreen) {
            elem.msRequestFullscreen();
        }
        updateNativeFullscreenUI(true);
    } else {
        if (document.exitFullscreen) {
            document.exitFullscreen().catch(function(err) {});
        } else if (document.webkitExitFullscreen) {
            document.webkitExitFullscreen();
        } else if (document.msExitFullscreen) {
            document.msExitFullscreen();
        }
        updateNativeFullscreenUI(false);
    }
}

document.addEventListener("fullscreenchange", function() {
    updateNativeFullscreenUI(isNativeFullscreen());
});

document.addEventListener("keydown", function(e) {
    if (e.key === "Escape" || e.keyCode === 27) {
        if (isTreeWindowMaximized()) {
            revealTopBars();
        }
    }
});

var sideDrawerEl = document.getElementById("side-drawer");
if (sideDrawerEl) {
    sideDrawerEl.addEventListener("wheel", function(e) {
        e.stopPropagation();
    }, { passive: true });
}

// Conversion vers le format family-chart (Même algorithme éprouvé que la vue connectée)
function convertToF3Data(rawPersonsList) {
    personMap = {};
    rawPersonsList.forEach(function(p) {
        if (p && p.id != null) {
            personMap[p.id] = p;
        }
    });

    var nodesMap = {};
    rawPersonsList.forEach(function(p) {
        if (!p || p.id == null) return;

        var isPrivate = !!p.is_private;
        var datesStr = "";
        if (!isPrivate) {
            if (p.date_naissance) datesStr += "° " + p.date_naissance;
            if (p.date_deces) datesStr += (datesStr ? " — " : "") + "† " + p.date_deces;
        }

        var fullName = isPrivate ? "🔒 Personne privée" : ((p.prenom || '') + ' ' + (p.nom ? p.nom.toUpperCase() : ''));
        if (!isPrivate && p.nom_jeune_fille) {
            fullName += ' (' + (p.ne_accord || 'née') + ' ' + p.nom_jeune_fille + ')';
        }

        nodesMap[p.id] = {
            id: p.id,
            data: {
                "first name": isPrivate ? "Personne" : (p.prenom || ''),
                "last name": isPrivate ? "PRIVÉE" : (p.nom || '').toUpperCase(),
                "birthday": datesStr,
                "avatar": isPrivate ? "/static/img/avatar_neutral.svg" : (p.photo_url || null),
                "gender": (p.sexe === 'F') ? 'F' : 'M',
                "full_name": fullName,
                "is_target": !!p.is_target,
                "is_private": isPrivate,
                "raw": p
            },
            rels: {
                spouses: [],
                children: []
            }
        };
    });

    rawPersonsList.forEach(function(p) {
        if (!p || p.id == null || !nodesMap[p.id]) return;
        var node = nodesMap[p.id];

        var fId = p.pere_id;
        var mId = p.mere_id;

        if (fId != null && nodesMap[fId]) {
            var fGender = nodesMap[fId].data.gender;
            if (fGender === 'F' && !mId) {
                node.rels.mother = fId;
            } else {
                node.rels.father = fId;
            }
        }

        if (mId != null && nodesMap[mId]) {
            var mGender = nodesMap[mId].data.gender;
            if (mGender === 'M' && !node.rels.father) {
                node.rels.father = mId;
            } else {
                node.rels.mother = mId;
            }
        }

        if (p.unions && Array.isArray(p.unions)) {
            p.unions.forEach(function(u) {
                if (u && u.id != null && nodesMap[u.id]) {
                    if (node.rels.spouses.indexOf(u.id) === -1) {
                        node.rels.spouses.push(u.id);
                    }
                }
            });
        }
    });

    Object.keys(nodesMap).forEach(function(key) {
        var nId = nodesMap[key].id;
        var node = nodesMap[nId];

        node.rels.spouses.forEach(function(spId) {
            if (nodesMap[spId] && nodesMap[spId].rels.spouses.indexOf(nId) === -1) {
                nodesMap[spId].rels.spouses.push(nId);
            }
        });

        if (node.rels.father != null && nodesMap[node.rels.father]) {
            var fNode = nodesMap[node.rels.father];
            if (fNode.rels.children.indexOf(nId) === -1) {
                fNode.rels.children.push(nId);
            }
        }

        if (node.rels.mother != null && nodesMap[node.rels.mother]) {
            var mNode = nodesMap[node.rels.mother];
            if (mNode.rels.children.indexOf(nId) === -1) {
                mNode.rels.children.push(nId);
            }
        }
    });

    return Object.keys(nodesMap).map(function(k) { return nodesMap[k]; });
}

function loadTreeDataAjax(personId) {
    if (isFetchingTree) return;
    isFetchingTree = true;

    var loader = document.getElementById("tree-loader");
    if (loader) loader.style.display = "flex";

    var apiUrl = "/api/arbre/public/data?id=" + personId + "&gen_haut=" + genHaut + "&gen_bas=" + genBas;

    fetch(apiUrl)
        .then(function(res) {
            if (!res.ok) {
                return res.json().then(function(errData) {
                    throw new Error(errData.error || ("Erreur HTTP " + res.status));
                });
            }
            return res.json();
        })
        .then(function(data) {
            isFetchingTree = false;
            if (loader) loader.style.display = "none";

            if (!data || !Array.isArray(data.tree_persons) || data.tree_persons.length === 0) {
                showError("Aucune personne publique à afficher dans cet arbre.");
                return;
            }

            currentTargetId = personId;
            var newF3Data = convertToF3Data(data.tree_persons);

            if (window.f3Chart) {
                window.f3Chart.updateData(newF3Data);
                window.f3Chart.updateMainId(personId);
                window.f3Chart.updateTree({ transition_time: 800 });

                setTimeout(function() {
                    try {
                        var mainDatum = window.f3Chart.store ? window.f3Chart.store.getTreeMainDatum() : null;
                        if (mainDatum && typeof f3.cardToMiddle === 'function') {
                            f3.cardToMiddle({
                                datum: mainDatum,
                                svg: window.f3Chart.svg,
                                svg_dim: window.f3Chart.svg.getBoundingClientRect(),
                                scale: 1,
                                transition_time: 500
                            });
                        }
                    } catch (err) {
                        console.warn("cardToMiddle error:", err);
                    }
                }, 50);
            }
        })
        .catch(function(err) {
            isFetchingTree = false;
            if (loader) loader.style.display = "none";
            showError("Erreur lors du chargement de l'arbre public : " + err.message);
        });
}

function openSideDrawer(p) {
    if (!p) return;

    var drawer = document.getElementById("side-drawer");
    if (!drawer) return;

    var isPrivate = !!p.is_private;

    var avatarImg = document.getElementById("drawer-avatar-img");
    var nameEl = document.getElementById("drawer-person-name");
    var maidenEl = document.getElementById("drawer-person-maiden");

    var birthDateEl = document.getElementById("drawer-birth-date");
    var birthPlaceEl = document.getElementById("drawer-birth-place");

    var deathDateEl = document.getElementById("drawer-death-date");
    var deathPlaceEl = document.getElementById("drawer-death-place");

    var unionContainer = document.getElementById("drawer-unions-list");
    var btnRecenter = document.getElementById("drawer-btn-recenter");

    if (avatarImg) {
        avatarImg.src = isPrivate ? '/static/img/avatar_neutral.svg' : (p.photo_url || ((p.sexe === 'F') ? '/static/img/avatar_female.svg' : '/static/img/avatar_male.svg'));
    }

    if (nameEl) {
        nameEl.innerText = isPrivate ? '🔒 Personne privée' : ((p.prenom || '') + ' ' + (p.nom ? p.nom.toUpperCase() : ''));
    }
    if (maidenEl) {
        if (!isPrivate && p.nom_jeune_fille) {
            maidenEl.innerText = (p.ne_accord || 'née') + ' ' + p.nom_jeune_fille;
            maidenEl.style.display = 'block';
        } else {
            maidenEl.style.display = 'none';
        }
    }

    if (birthDateEl) birthDateEl.innerText = isPrivate ? 'Confidentiel' : (p.date_naissance || 'Non renseignée');
    if (birthPlaceEl) {
        birthPlaceEl.innerText = isPrivate ? 'Masqué par le propriétaire' : (p.lieu_naissance || '');
        birthPlaceEl.style.display = (isPrivate || p.lieu_naissance) ? 'block' : 'none';
    }

    if (deathDateEl) deathDateEl.innerText = isPrivate ? 'Confidentiel' : (p.date_deces || (p.statut_vital === 'decede' ? 'Décédé(e)' : 'Vivant(e) / Inconnu'));
    if (deathPlaceEl) {
        deathPlaceEl.innerText = isPrivate ? 'Masqué par le propriétaire' : (p.lieu_deces || '');
        deathPlaceEl.style.display = (isPrivate || p.lieu_deces) ? 'block' : 'none';
    }

    if (unionContainer) {
        if (p.unions && p.unions.length > 0) {
            var html = '';
            p.unions.forEach(function(u) {
                var spousePerson = personMap[u.id];
                var spouseIsPrivate = spousePerson ? !!spousePerson.is_private : false;
                var spouseName = spouseIsPrivate ? 'Personne privée' : (spousePerson ? (spousePerson.prenom + ' ' + (spousePerson.nom || '').toUpperCase()) : ('Conjoint #' + u.id));
                var unionDetails = u.type || 'Mariage';
                if (!isPrivate && !spouseIsPrivate) {
                    if (u.date) unionDetails += ' (' + u.date + ')';
                    if (u.lieu) unionDetails += ' à ' + u.lieu;
                } else {
                    unionDetails = 'Masqué';
                }
                html += '<div style="margin-bottom:6px; font-size:0.875rem; color:#f8fafc;">💍 ' + spouseName + ' <div style="font-size:0.75rem; color:#94a3b8;">' + unionDetails + '</div></div>';
            });
            unionContainer.innerHTML = html;
        } else {
            unionContainer.innerHTML = '<div style="font-size:0.85rem; color:#94a3b8; font-style:italic;">Aucune union enregistrée</div>';
        }
    }

    var btnDetail = document.getElementById("drawer-btn-detail");
    if (btnDetail) {
        btnDetail.href = '/arbre/public/personne/' + p.id;
        btnDetail.style.display = isPrivate ? 'none' : '';
    }

    if (btnRecenter) {
        btnRecenter.onclick = function() {
            if (p.id !== currentTargetId) {
                loadTreeDataAjax(p.id);
            } else {
                resetZoom();
            }
        };
    }

    drawer.classList.add("open");
}

function closeSideDrawer() {
    var drawer = document.getElementById("side-drawer");
    if (drawer) drawer.classList.remove("open");
}

function setGenHaut(g) {
    genHaut = g;
    [1, 2, 3, 4].forEach(function(val) {
        var el = document.getElementById("badge-gen-haut-" + val);
        if (el) el.classList.toggle("active", val === g);
    });
    loadTreeDataAjax(currentTargetId);
}

function setGenBas(g) {
    genBas = g;
    [1, 2, 3, 4].forEach(function(val) {
        var el = document.getElementById("badge-gen-bas-" + val);
        if (el) el.classList.toggle("active", val === g);
    });
    loadTreeDataAjax(currentTargetId);
}

function onSelectRootChange(personId) {
    var id = Number(personId);
    if (id && id !== currentTargetId) {
        loadTreeDataAjax(id);
    }
}

function showError(msg) {
    var errorDiv = document.getElementById("tree-error");
    if (errorDiv) {
        errorDiv.style.display = "block";
        errorDiv.innerText = "⚠️ Erreur lors du chargement de l'arbre public : " + msg;
    }
    console.error("Erreur Arbre Public FamilyChart:", msg);
}

// Initialisation globale de l'Arbre FamilyChart
(function() {
    try {
        if (typeof f3 === 'undefined') {
            showError("La bibliothèque family-chart (f3) n'a pas pu être chargée depuis le CDN.");
            return;
        }

        var rawPersons = arbreConfig.treePersons || [];

        if (!Array.isArray(rawPersons) || rawPersons.length === 0) {
            showError("Aucune personne publique à afficher dans cet arbre.");
            return;
        }

        var f3Data = convertToF3Data(rawPersons);

        var container = document.getElementById("FamilyChart");
        if (!container) {
            showError("Conteneur #FamilyChart introuvable dans le DOM.");
            return;
        }

        var f3Chart = f3.createChart('#FamilyChart', f3Data)
            .setSingleParentEmptyCard(false);
        window.f3Chart = f3Chart;

        if (currentTargetId && f3Data.some(function(d) { return d.id === currentTargetId; })) {
            f3Chart.updateMainId(currentTargetId);
        }

        var f3Card = f3Chart.setCardHtml();
        f3Card.setCardDisplay([
            function(d) { return d.data.full_name; },
            function(d) { return d.data.birthday; }
        ]);

        f3Card.setOnCardClick(function(e, d) {
            if (e) e.stopPropagation();
            if (!d || !d.data || d.data.to_add) return;
            var personId = d.data.id;
            if (!personId) return;

            var p = d && d.data && d.data.data ? d.data.data.raw : null;

            if (p) {
                openSideDrawer(p);
            }

            if (personId !== currentTargetId) {
                var selectRoot = document.getElementById("select-root");
                if (selectRoot) {
                    selectRoot.value = personId;
                }
                loadTreeDataAjax(personId);
            } else {
                resetZoom();
            }
        });

        f3Chart.updateTree({ initial: true });

        var initialPerson = personMap[currentTargetId];
        if (initialPerson) {
            openSideDrawer(initialPerson);
        }

    } catch (err) {
        showError((err && err.message) ? err.message : err);
    }
})();

function zoomIn() {
    if (!window.f3Chart || !window.f3Chart.svg) return;
    try {
        var zoomFn = f3.manualZoom || (f3.handlers && f3.handlers.manualZoom);
        if (typeof zoomFn === 'function') {
            zoomFn({ amount: 1.25, svg: window.f3Chart.svg, transition_time: 300 });
        }
    } catch (e) {
        console.error("Erreur zoomIn:", e);
    }
}

function zoomOut() {
    if (!window.f3Chart || !window.f3Chart.svg) return;
    try {
        var zoomFn = f3.manualZoom || (f3.handlers && f3.handlers.manualZoom);
        if (typeof zoomFn === 'function') {
            zoomFn({ amount: 0.8, svg: window.f3Chart.svg, transition_time: 300 });
        }
    } catch (e) {
        console.error("Erreur zoomOut:", e);
    }
}

function resetZoom() {
    if (!window.f3Chart || !window.f3Chart.svg || !window.f3Chart.store) return;
    try {
        var svg = window.f3Chart.svg;
        var svgDim = svg.getBoundingClientRect();
        var fitFn = f3.treeFit || (f3.handlers && f3.handlers.treeFit);
        var tree = window.f3Chart.store.getTree();

        if (tree && tree.dim && typeof fitFn === 'function') {
            fitFn({
                svg: svg,
                svg_dim: svgDim,
                tree_dim: tree.dim,
                transition_time: 400
            });
        } else {
            var midFn = f3.cardToMiddle || (f3.handlers && f3.handlers.cardToMiddle);
            var mainDatum = window.f3Chart.store.getTreeMainDatum();
            if (mainDatum && typeof midFn === 'function') {
                midFn({
                    datum: mainDatum,
                    svg: svg,
                    svg_dim: svgDim,
                    scale: 1,
                    transition_time: 400
                });
            }
        }
    } catch (e) {
        console.error("Erreur resetZoom:", e);
    }
}
