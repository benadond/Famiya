var treeInitEl = document.getElementById("tree-init-data");
var treeConfig = treeInitEl ? JSON.parse(treeInitEl.textContent || '{}') : {};
var currentTargetId = treeConfig.personneId;
var adminUserId = treeConfig.adminUserId || null;
var genHaut = treeConfig.genHaut || 2;
var genBas = treeConfig.genBas || 2;
        var isFetchingTree = false;
        var personMap = {};

        // Gestion de l'escamotage automatique des barres au scroll (molette)
        var topBars = document.getElementById("top-bars-wrapper");
        var btnShowHeader = document.getElementById("btn-show-header");
        var lastWheelDirectionTime = 0;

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

        // --- 1. GESTION DE L'AGRANDISSEMENT DE L'ARBRE DANS LA FENÊTRE (SANS F11 NATIVENET) ---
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
                    floatingBtn.title = "Réafficher la barre de navigation et les réglages (Échap)";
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
            var nextState = !isTreeWindowMaximized();
            if (nextState) {
                updateWindowMaximizeUI(true);
            } else {
                revealTopBars();
            }
        }

        // --- 2. GESTION DU VRAI PLEIN ÉCRAN NAVEGATEUR (F11 NAF) ---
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
        document.addEventListener("webkitfullscreenchange", function() {
            updateNativeFullscreenUI(isNativeFullscreen());
        });

        // Touche Échap : menu d'actions + mode agrandi fenêtre + fermeture drawer
        document.addEventListener("keydown", function(e) {
            if (e.key === "Escape" || e.keyCode === 27) {
                // 0. Si une modale de formulaire est ouverte, la modale gère son propre Échap
                var formModal = document.getElementById("tree-form-modal");
                if (formModal && formModal.style.display !== "none") {
                    return;
                }
                // 1. Fermer le menu d'actions radial s'il est ouvert
                var actionMenu = document.getElementById("famiya-radial-root") || document.getElementById("tree-action-menu");
                if (actionMenu) {
                    closeTreeRadialMenu();
                    return;
                }
                // 2. Fermer le drawer s'il est ouvert
                var drawer = document.getElementById("side-drawer");
                if (drawer && drawer.classList.contains("open")) {
                    closeSideDrawer();
                    return;
                }
                // 3. Sinon, réduire le mode agrandi fenêtre
                if (isTreeWindowMaximized()) {
                    revealTopBars();
                }
            }
        });

        // Empêcher la propagation du scroll de la fiche latérale et de la modale vers l'arbre
        var sideDrawerEl = document.getElementById("side-drawer");
        if (sideDrawerEl) {
            sideDrawerEl.addEventListener("wheel", function(e) {
                e.stopPropagation();
            }, { passive: true });
        }
        var formModalBodyEl = document.getElementById("tree-form-modal-body");
        if (formModalBodyEl) {
            formModalBodyEl.addEventListener("wheel", function(e) {
                e.stopPropagation();
            }, { passive: true });
        }

        // Fonction de conversion vers le format family-chart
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

                var datesStr = "";
                if (p.date_naissance) datesStr += "° " + p.date_naissance;
                if (p.date_deces) datesStr += (datesStr ? " — " : "") + "† " + p.date_deces;

                var fullName = (p.prenom || '') + ' ' + (p.nom ? p.nom.toUpperCase() : '');
                if (p.nom_jeune_fille) {
                    fullName += ' (' + (p.ne_accord || 'née') + ' ' + p.nom_jeune_fille + ')';
                }

                nodesMap[p.id] = {
                    id: p.id,
                    data: {
                        "first name": p.prenom || '',
                        "last name": (p.nom || '').toUpperCase(),
                        "birthday": datesStr,
                        "avatar": p.photo_url || null,
                        "gender": (p.sexe === 'F') ? 'F' : 'M',
                        "full_name": fullName,
                        "is_target": !!p.is_target,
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

        // Chargement AJAX en arrière-plan des ancêtres et descendants sans rechargement de page
        function loadTreeDataAjax(personId) {
            if (isFetchingTree) return;
            isFetchingTree = true;
            activeSelectedPersonId = personId;
            closeTreeActionMenu();

            var selectRoot = document.getElementById("select-root");
            if (selectRoot) {
                selectRoot.value = personId;
            }

            var loader = document.getElementById("tree-loader");
            if (loader) loader.style.display = "flex";

            // adminUserId defined from treeConfig in outer scope
            var apiUrl = "/api/arbre/data?id=" + personId + "&gen_haut=" + genHaut + "&gen_bas=" + genBas;
            if (adminUserId) {
                apiUrl += "&user_id=" + adminUserId;
            }

            fetch(apiUrl)
                .then(function(res) {
                    if (!res.ok) throw new Error("Code HTTP " + res.status);
                    return res.json();
                })
                .then(function(data) {
                    isFetchingTree = false;
                    if (loader) loader.style.display = "none";

                    if (!data || !Array.isArray(data.tree_persons) || data.tree_persons.length === 0) {
                        return;
                    }

                    currentTargetId = personId;
                    var newF3Data = convertToF3Data(data.tree_persons);

                    if (window.f3Chart) {
                        window.f3Chart.updateData(newF3Data);
                        window.f3Chart.updateMainId(personId);
                        window.f3Chart.updateTree({ transition_time: 800 });
                        updateCardTriggerButtons();

                        setTimeout(function() {
                            updateCardTriggerButtons();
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
                    console.error("Erreur AJAX chargement arbre:", err);
                });
        }

        function openSideDrawer(p) {
            if (!p) return;

            var drawer = document.getElementById("side-drawer");
            if (!drawer) return;

            var avatarImg = document.getElementById("drawer-avatar-img");
            var nameEl = document.getElementById("drawer-person-name");
            var maidenEl = document.getElementById("drawer-person-maiden");
            
            var birthDateEl = document.getElementById("drawer-birth-date");
            var birthPlaceEl = document.getElementById("drawer-birth-place");
            
            var deathDateEl = document.getElementById("drawer-death-date");
            var deathPlaceEl = document.getElementById("drawer-death-place");

            var unionContainer = document.getElementById("drawer-unions-list");

            var btnModify = document.getElementById("drawer-btn-modify");
            var btnView = document.getElementById("drawer-btn-view");
            var btnRecenter = document.getElementById("drawer-btn-recenter");

            if (avatarImg) {
                avatarImg.src = p.photo_url || ((p.sexe === 'F') ? '/static/img/avatar_female.svg' : '/static/img/avatar_male.svg');
            }

            if (nameEl) {
                nameEl.innerText = (p.prenom || '') + ' ' + (p.nom ? p.nom.toUpperCase() : '');
            }
            if (maidenEl) {
                if (p.nom_jeune_fille) {
                    maidenEl.innerText = (p.ne_accord || 'née') + ' ' + p.nom_jeune_fille;
                    maidenEl.style.display = 'block';
                } else {
                    maidenEl.style.display = 'none';
                }
            }

            if (birthDateEl) birthDateEl.innerText = p.date_naissance || 'Non renseignée';
            if (birthPlaceEl) {
                birthPlaceEl.innerText = p.lieu_naissance || '';
                birthPlaceEl.style.display = p.lieu_naissance ? 'block' : 'none';
            }

            if (deathDateEl) deathDateEl.innerText = p.date_deces || (p.statut_vital === 'decede' ? 'Décédé(e)' : 'Vivant(e) / Inconnu');
            if (deathPlaceEl) {
                deathPlaceEl.innerText = p.lieu_deces || '';
                deathPlaceEl.style.display = p.lieu_deces ? 'block' : 'none';
            }

            if (unionContainer) {
                if (p.unions && p.unions.length > 0) {
                    var html = '';
                    p.unions.forEach(function(u) {
                        var spousePerson = personMap[u.id];
                        var spouseName = spousePerson ? (spousePerson.prenom + ' ' + spousePerson.nom) : ('Conjoint #' + u.id);
                        var unionDetails = u.type || 'Mariage';
                        if (u.date) unionDetails += ' (' + u.date + ')';
                        if (u.lieu) unionDetails += ' à ' + u.lieu;
                        html += '<div style="margin-bottom:6px; font-size:0.875rem; color:#f8fafc;">💍 ' + spouseName + ' <div style="font-size:0.75rem; color:#94a3b8;">' + unionDetails + '</div></div>';
                    });
                    unionContainer.innerHTML = html;
                } else {
                    unionContainer.innerHTML = '<div style="font-size:0.85rem; color:#94a3b8; font-style:italic;">Aucune union enregistrée</div>';
                }
            }

            if (btnView) {
                btnView.href = adminUserId ? ("/admin/user/" + adminUserId + "/personne/" + p.id) : ("/personne/" + p.id);
            }
            if (btnModify) {
                if (adminUserId) {
                    btnModify.style.display = "none";
                } else {
                    btnModify.style.display = "";
                    btnModify.href = "/personne/" + p.id + "/modifier";
                }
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

            // Sur mobile uniquement (<= 768px) : afficher l'overlay semi-transparent
            if (window.innerWidth <= 768) {
                var overlay = document.getElementById("drawer-overlay");
                if (overlay) overlay.classList.add("open");
            }
        }

        function closeSideDrawer() {
            var drawer = document.getElementById("side-drawer");
            if (drawer) drawer.classList.remove("open");
            // Fermer aussi l'overlay mobile
            var overlay = document.getElementById("drawer-overlay");
            if (overlay) overlay.classList.remove("open");
        }

        // ---- Menu d'actions radial façon Geneanet ----
        var SVG_ICONS = {
            'trigger_pencil_plus': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/><line x1="19" y1="9" x2="19" y2="15"/><line x1="16" y1="12" x2="22" y2="12"/></svg>',
            'modifier': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>',
            'ajouter_parent': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><line x1="19" y1="8" x2="19" y2="14"/><line x1="16" y1="11" x2="22" y2="11"/></svg>',
            'ajouter_frere_soeur': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
            'ajouter_conjoint': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="12" r="5"/><circle cx="15" cy="12" r="5"/></svg>',
            'ajouter_enfant': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="7" r="4"/><path d="M6 21v-2a6 6 0 0 1 12 0v2"/><polyline points="8 17 12 21 16 17"/><line x1="12" y1="12" x2="12" y2="21"/></svg>',
            'ajouter_photo': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>',
            'modifier_unions': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="8" cy="12" r="4"/><circle cx="16" cy="12" r="4"/><path d="M12 3v4"/></svg>',
            'fusionner': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 7h12m0 0l-4-4m4 4l-4 4m-4 6H4m0 0l4 4m-4-4l4-4"/></svg>',
            'voir_fiche': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/><line x1="10" y1="9" x2="8" y2="9"/></svg>',
            'default': '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/></svg>'
        };

        var RADIAL_SLOTS = {
            'ajouter_parent':      { dx: 0,    dy: -85, align: 'top' },
            'ajouter_frere_soeur': { dx: 155,  dy: -55, align: 'right' },
            'ajouter_conjoint':    { dx: 165,  dy: 0,   align: 'right' },
            'ajouter_enfant':      { dx: 155,  dy: 55,  align: 'right' },
            'modifier':            { dx: -155, dy: -55, align: 'left' },
            'ajouter_photo':       { dx: -165, dy: 0,   align: 'left' },
            'voir_fiche':          { dx: -155, dy: 55,  align: 'left' },
            'modifier_unions':     { dx: -140, dy: 105, align: 'left' }
        };

        var svgDomParser = (typeof DOMParser !== 'undefined') ? new DOMParser() : null;
        var svgIconTemplateCache = {};

        function createSvgIcon(name) {
            if (svgIconTemplateCache[name]) {
                return svgIconTemplateCache[name].cloneNode(true);
            }
            var svgCode = SVG_ICONS[name] || SVG_ICONS['default'];
            if (svgCode.indexOf('xmlns=') === -1) {
                svgCode = svgCode.replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ');
            }
            if (svgDomParser) {
                var doc = svgDomParser.parseFromString(svgCode, 'image/svg+xml');
                if (doc && doc.documentElement && doc.documentElement.tagName.toLowerCase() === 'svg') {
                    var el = document.importNode(doc.documentElement, true);
                    svgIconTemplateCache[name] = el;
                    return el.cloneNode(true);
                }
            }
            var span = document.createElement('span');
            span.textContent = '⚡';
            return span;
        }

        var cachedTreeActions = null;
        function getTreeActionsData() {
            if (cachedTreeActions !== null) return cachedTreeActions;
            var scriptEl = document.getElementById("tree-actions-data");
            if (scriptEl && scriptEl.textContent) {
                try {
                    cachedTreeActions = JSON.parse(scriptEl.textContent);
                } catch (err) {
                    cachedTreeActions = {};
                }
            } else {
                cachedTreeActions = {};
            }
            return cachedTreeActions;
        }

        function getPersonActions(personId, personRaw) {
            if (personRaw && Array.isArray(personRaw.actions)) {
                return personRaw.actions;
            }
            var allActions = getTreeActionsData();
            if (allActions && allActions[String(personId)]) {
                return allActions[String(personId)];
            }
            return [];
        }

        var activeSelectedPersonId = null;
        var activeSelectedCardEl = null;

        function hasPersonEditActions(personId, personRaw) {
            var actions = getPersonActions(personId, personRaw);
            if (!actions || !actions.length) return false;
            return actions.some(function(a) {
                return a && a.action && a.action !== 'voir_fiche';
            });
        }

        function attachCardTriggerButton(cardEl, personId, personRaw) {
            if (!cardEl || !personId) return;
            var canEdit = hasPersonEditActions(personId, personRaw);
            var existingBtn = cardEl.querySelector('.famiya-card-trigger-btn');
            if (!canEdit) {
                if (existingBtn) existingBtn.remove();
                return;
            }
            var personName = (personRaw && personRaw.prenom) ? personRaw.prenom : 'cette personne';
            if (!existingBtn) {
                var btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'famiya-card-trigger-btn';
                btn.setAttribute('data-person-id', String(personId));
                btn.setAttribute('aria-label', 'Actions pour ' + personName);
                btn.title = 'Modifier / ajouter des proches';
                btn.appendChild(createSvgIcon('trigger_pencil_plus'));
                cardEl.appendChild(btn);
            } else {
                existingBtn.setAttribute('data-person-id', String(personId));
                existingBtn.setAttribute('aria-label', 'Actions pour ' + personName);
            }
        }

        function updateCardTriggerButtons() {
            var targetId = activeSelectedPersonId ? String(activeSelectedPersonId) : (currentTargetId ? String(currentTargetId) : null);
            var cards = document.querySelectorAll('.card');
            cards.forEach(function(cardEl) {
                var personId = cardEl.getAttribute('data-id');
                if (!personId) {
                    var parentCont = cardEl.closest('.card_cont');
                    if (parentCont && parentCont.__data__ && parentCont.__data__.data) {
                        personId = parentCont.__data__.data.id;
                    }
                }
                if (!personId) return;
                var strId = String(personId);
                var isSelected = (targetId && strId === targetId);

                if (isSelected) {
                    cardEl.classList.add('famiya-card-selected');
                    var personRaw = (personMap && personMap[strId]) || null;
                    if (!personRaw && cardEl.parentElement && cardEl.parentElement.__data__) {
                        var contD = cardEl.parentElement.__data__;
                        personRaw = contD && contD.data && contD.data.data ? contD.data.data.raw : null;
                    }
                    attachCardTriggerButton(cardEl, strId, personRaw);
                } else {
                    cardEl.classList.remove('famiya-card-selected');
                    var existingBtn = cardEl.querySelector('.famiya-card-trigger-btn');
                    if (existingBtn) existingBtn.remove();
                }
            });
        }

        function deselectCurrentCard() {
            closeTreeRadialMenu();
        }

        var activeRadialKeyHandler = null;

        function closeTreeRadialMenu() {
            if (activeRadialKeyHandler) {
                document.removeEventListener('keydown', activeRadialKeyHandler);
                activeRadialKeyHandler = null;
            }
            var oldMenu = document.getElementById('famiya-radial-root');
            if (oldMenu) {
                oldMenu.remove();
            }
            var allBtns = document.querySelectorAll('.famiya-card-trigger-btn');
            allBtns.forEach(function(b) {
                if (b.style.visibility === 'hidden') {
                    b.style.visibility = '';
                }
            });
            if (activeSelectedCardEl) {
                var triggerBtn = activeSelectedCardEl.querySelector('.famiya-card-trigger-btn');
                if (triggerBtn) {
                    try { triggerBtn.focus(); } catch (e) {}
                }
            }
        }

        function selectCard(cardEl, d, personRaw) {
            closeTreeRadialMenu();
            if (!cardEl || !personRaw) return;
            activeSelectedPersonId = personRaw.id;
            activeSelectedCardEl = cardEl;
            attachCardTriggerButton(cardEl, personRaw.id, personRaw);
        }

        function openTreeRadialMenu(cardEl, personRaw) {
            closeTreeRadialMenu();
            if (!personRaw) return;

            var actions = getPersonActions(personRaw.id, personRaw);
            if (!actions || !actions.length) return;

            var visibleActions = actions.filter(function(a) {
                return a && a.url && a.action !== 'fusionner';
            });
            if (!visibleActions.length) return;

            if (cardEl) {
                var triggerBtn = cardEl.querySelector('.famiya-card-trigger-btn');
                if (triggerBtn) triggerBtn.style.visibility = 'hidden';
            }

            var isMobile = (window.innerWidth <= 600);
            var MODAL_ACTIONS = ['ajouter_parent', 'ajouter_conjoint', 'ajouter_frere_soeur', 'ajouter_enfant', 'modifier', 'ajouter_photo'];

            var root = document.createElement('div');
            root.id = 'famiya-radial-root';
            root.setAttribute('role', 'dialog');
            root.setAttribute('aria-modal', 'true');
            root.setAttribute('aria-label', "Menu d'actions pour " + ((personRaw.prenom || '') + ' ' + (personRaw.nom || '')).trim());

            // 1. Fond assombri légèrement
            var backdrop = document.createElement('div');
            backdrop.className = 'famiya-radial-backdrop';
            backdrop.addEventListener('click', function(ev) {
                ev.stopPropagation();
                closeTreeRadialMenu();
            });
            root.appendChild(backdrop);

            var nomAffiche = ((personRaw.prenom || '') + ' ' + (personRaw.nom || '')).trim() || 'Personne';

            if (isMobile) {
                // Version Mobile : carte modale verticale centrée avec boutons 44px
                var mobileCard = document.createElement('div');
                mobileCard.className = 'famiya-radial-mobile-card';

                var mHeader = document.createElement('div');
                mHeader.className = 'famiya-radial-mobile-header';

                var mTitle = document.createElement('div');
                mTitle.className = 'famiya-radial-mobile-title';
                mTitle.textContent = nomAffiche;

                var mClose = document.createElement('button');
                mClose.type = 'button';
                mClose.className = 'famiya-radial-mobile-close';
                mClose.setAttribute('aria-label', 'Fermer');
                mClose.textContent = '✕';
                mClose.addEventListener('click', function(ev) {
                    ev.stopPropagation();
                    closeTreeRadialMenu();
                });

                mHeader.appendChild(mTitle);
                mHeader.appendChild(mClose);
                mobileCard.appendChild(mHeader);

                var mList = document.createElement('div');
                mList.className = 'famiya-radial-mobile-list';

                visibleActions.forEach(function(act) {
                    var a = document.createElement('a');
                    a.className = 'famiya-radial-mobile-item';
                    a.setAttribute('href', act.url);

                    var btn = document.createElement('span');
                    btn.className = 'famiya-radial-btn';
                    btn.appendChild(createSvgIcon(act.action));

                    var lbl = document.createElement('span');
                    lbl.className = 'famiya-radial-label';
                    lbl.textContent = act.label || act.action;

                    a.appendChild(btn);
                    a.appendChild(lbl);

                    if (act.action === 'voir_fiche') {
                        a.addEventListener('click', function(ev) {
                            if (!ev.ctrlKey && !ev.metaKey) {
                                ev.preventDefault();
                                openSideDrawer(personRaw);
                                closeTreeRadialMenu();
                            }
                        });
                    } else if (MODAL_ACTIONS.indexOf(act.action) !== -1) {
                        a.addEventListener('click', function(ev) {
                            if (!ev.ctrlKey && !ev.metaKey) {
                                ev.preventDefault();
                                var title = getModalTitleForAction(act.action, act.label, personRaw);
                                openFormModal(act.url, title, personRaw.id);
                                closeTreeRadialMenu();
                            }
                        });
                    }

                    mList.appendChild(a);
                });

                mobileCard.appendChild(mList);
                root.appendChild(mobileCard);
            } else {
                // Version Desktop : menu radial autour de la carte
                var wrapper = document.createElement('div');
                wrapper.className = 'famiya-radial-wrapper';

                // Calcul du centre de la carte par rapport au viewport (position: fixed)
                var cardRect = cardEl ? cardEl.getBoundingClientRect() : { left: window.innerWidth/2 - 100, top: window.innerHeight/2 - 35, width: 200, height: 70 };
                var cx = cardRect.left + cardRect.width / 2;
                var cy = cardRect.top + cardRect.height / 2;

                // Marges de sécurité pour ne jamais déborder de la fenêtre
                var marginX = 220;
                var marginY = 90;
                cx = Math.max(marginX, Math.min(window.innerWidth - marginX, cx));
                cy = Math.max(marginY, Math.min(window.innerHeight - marginY, cy));

                // Bouton central avec croix pour fermer
                var centerBtn = document.createElement('button');
                centerBtn.type = 'button';
                centerBtn.className = 'famiya-radial-center-btn';
                centerBtn.setAttribute('aria-label', 'Fermer le menu');
                centerBtn.textContent = '✕';
                centerBtn.style.left = Math.round(cx) + 'px';
                centerBtn.style.top = Math.round(cy) + 'px';
                centerBtn.addEventListener('click', function(ev) {
                    ev.stopPropagation();
                    closeTreeRadialMenu();
                });
                wrapper.appendChild(centerBtn);

                var hasModifierUnions = visibleActions.some(function(a) { return a.action === 'modifier_unions'; });

                visibleActions.forEach(function(act) {
                    var slot = RADIAL_SLOTS[act.action];
                    if (!slot) {
                        slot = { dx: 150, dy: 50, align: 'right' };
                    }
                    if (act.action === 'voir_fiche' && hasModifierUnions) {
                        slot = { dx: 0, dy: 85, align: 'bottom' };
                    }
                    if (visibleActions.length === 1) {
                        slot = { dx: 150, dy: 0, align: 'right' };
                    }

                    var node = document.createElement('a');
                    node.className = 'famiya-radial-node align-' + slot.align;
                    node.setAttribute('href', act.url);
                    node.style.left = Math.round(cx + slot.dx) + 'px';
                    node.style.top = Math.round(cy + slot.dy) + 'px';

                    var btn = document.createElement('span');
                    btn.className = 'famiya-radial-btn';
                    btn.appendChild(createSvgIcon(act.action));

                    var lbl = document.createElement('span');
                    lbl.className = 'famiya-radial-label';
                    lbl.textContent = act.label || act.action;

                    if (slot.align === 'left' || slot.align === 'top') {
                        node.appendChild(lbl);
                        node.appendChild(btn);
                    } else {
                        node.appendChild(btn);
                        node.appendChild(lbl);
                    }

                    if (act.action === 'voir_fiche') {
                        node.addEventListener('click', function(ev) {
                            if (!ev.ctrlKey && !ev.metaKey) {
                                ev.preventDefault();
                                openSideDrawer(personRaw);
                                closeTreeRadialMenu();
                            }
                        });
                    } else if (MODAL_ACTIONS.indexOf(act.action) !== -1) {
                        node.addEventListener('click', function(ev) {
                            if (!ev.ctrlKey && !ev.metaKey) {
                                ev.preventDefault();
                                var title = getModalTitleForAction(act.action, act.label, personRaw);
                                openFormModal(act.url, title, personRaw.id);
                                closeTreeRadialMenu();
                            }
                        });
                    }

                    wrapper.appendChild(node);
                });

                root.appendChild(wrapper);
            }

            document.body.appendChild(root);

            // Gestion de la touche Échap
            activeRadialKeyHandler = function(ke) {
                if (ke.key === 'Escape' || ke.keyCode === 27) {
                    ke.preventDefault();
                    if (ke.stopImmediatePropagation) ke.stopImmediatePropagation();
                    if (ke.stopPropagation) ke.stopPropagation();
                    closeTreeRadialMenu();
                }
            };
            document.addEventListener('keydown', activeRadialKeyHandler);

            // Accessibilité : focaliser le bouton fermer
            setTimeout(function() {
                var initialFocus = root.querySelector('.famiya-radial-center-btn') || root.querySelector('.famiya-radial-mobile-close');
                if (initialFocus) {
                    try { initialFocus.focus(); } catch (e) {}
                }
            }, 50);
        }

        // Fermer / désélectionner au clic ailleurs sur l'arbre
        document.addEventListener("pointerdown", function(e) {
            var radialRoot = document.getElementById("famiya-radial-root");
            if (radialRoot && radialRoot.contains(e.target)) {
                return;
            }
            if (e.target && typeof e.target.closest === "function") {
                if (e.target.closest(".famiya-card-trigger-btn") || e.target.closest(".card") || e.target.closest(".f3-card")) {
                    return;
                }
            }
            deselectCurrentCard();
        });

        // Rétrocompatibilité : fonctions globales attendues
        window.openTreeActionMenu = function(event, d, personRaw) {
            var cardEl = (event && event.target && typeof event.target.closest === "function") ? event.target.closest('.card') : null;
            if (!cardEl && personRaw) {
                cardEl = document.querySelector('.card[data-id="' + personRaw.id + '"]');
            }
            if (cardEl && personRaw) {
                selectCard(cardEl, d, personRaw);
                openTreeRadialMenu(cardEl, personRaw);
            }
        };
        window.closeTreeActionMenu = function() {
            closeTreeRadialMenu();
        };

        // Toggle sections générations + actions (mobile)
        var toolbarCollapsibleOpen = true;
        function toggleToolbarCollapsible() {
            var el = document.getElementById("toolbar-collapsible");
            var lbl = document.getElementById("toolbar-toggle-label");
            if (!el) return;
            toolbarCollapsibleOpen = !toolbarCollapsibleOpen;
            if (toolbarCollapsibleOpen) {
                el.classList.remove("collapsed");
                if (lbl) lbl.innerText = "Réduire";
            } else {
                el.classList.add("collapsed");
                if (lbl) lbl.innerText = "Réglages";
            }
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

        (function() {
            var errorDiv = document.getElementById("tree-error");
            
            function showError(msg) {
                if (errorDiv) {
                    errorDiv.style.display = "block";
                    errorDiv.innerText = "⚠️ Erreur lors du chargement de l'arbre : " + msg;
                }
                console.error("Erreur Arbre FamilyChart:", msg);
            }

            try {
                if (typeof f3 === 'undefined') {
                    showError("La bibliothèque family-chart (f3) n'a pas pu être chargée depuis le CDN.");
                    return;
                }

                var rawPersons = treeConfig.treePersons || [];

                if (!Array.isArray(rawPersons) || rawPersons.length === 0) {
                    showError("Aucune personne à afficher dans cet arbre.");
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

                var familyChartContainer = document.getElementById("FamilyChart");
                if (familyChartContainer && !familyChartContainer._famiyaRadialBound) {
                    familyChartContainer._famiyaRadialBound = true;
                    familyChartContainer.addEventListener("click", function(ev) {
                        var triggerBtn = (ev.target && typeof ev.target.closest === "function") ? ev.target.closest(".famiya-card-trigger-btn") : null;
                        if (!triggerBtn) return;
                        ev.stopPropagation();
                        ev.preventDefault();

                        var personId = triggerBtn.getAttribute("data-person-id");
                        var cardEl = triggerBtn.closest(".card") || document.querySelector('.card[data-id="' + personId + '"]');
                        var personRaw = (personMap && personMap[personId]) || null;
                        if (!personRaw && cardEl && cardEl.parentElement && cardEl.parentElement.__data__) {
                            var contD = cardEl.parentElement.__data__;
                            personRaw = contD && contD.data && contD.data.data ? contD.data.data.raw : null;
                        }
                        if (personRaw && cardEl) {
                            activeSelectedCardEl = cardEl;
                            activeSelectedPersonId = personRaw.id;
                            openTreeRadialMenu(cardEl, personRaw);
                        }
                    }, true);
                }

                var f3Card = f3Chart.setCardHtml();
                f3Card.setCardDisplay([
                    function(d) { return d.data.full_name; },
                    function(d) { return d.data.birthday; }
                ]);

                f3Card.setOnCardUpdate(function(d) {
                    var cardEl = this.querySelector('.card');
                    if (cardEl && d && d.data) {
                        var personId = d.data.id;
                        var targetId = activeSelectedPersonId ? String(activeSelectedPersonId) : (currentTargetId ? String(currentTargetId) : null);
                        var isSelected = (targetId && String(personId) === targetId);
                        if (isSelected) {
                            cardEl.classList.add('famiya-card-selected');
                            var personRaw = (d.data.data && d.data.data.raw) || (personId && personMap ? personMap[personId] : null);
                            attachCardTriggerButton(cardEl, personId, personRaw);
                        } else {
                            cardEl.classList.remove('famiya-card-selected');
                            var existingBtn = cardEl.querySelector('.famiya-card-trigger-btn');
                            if (existingBtn) existingBtn.remove();
                        }
                    }
                });

                f3Card.setOnCardClick(function(e, d) {
                    if (e && e.stopPropagation) e.stopPropagation();
                    if (!d || !d.data || d.data.to_add) return;
                    if (e && e.target && typeof e.target.closest === "function" && e.target.closest('.famiya-card-trigger-btn')) {
                        return;
                    }
                    var personId = d.data.id;
                    if (!personId) return;

                    var p = d && d.data && d.data.data ? d.data.data.raw : null;

                    closeTreeRadialMenu();

                    activeSelectedPersonId = personId;
                    activeSelectedCardEl = (e && e.target && typeof e.target.closest === "function") ? e.target.closest('.card') : document.querySelector('.card[data-id="' + personId + '"]');
                    updateCardTriggerButtons();

                    // 1. Ouvrir immédiatement la fiche résumée latérale droite
                    if (p) {
                        openSideDrawer(p);
                    }

                    // 2. Si c'est une nouvelle personne principale, recharger sa lignée AJAX et recentrer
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
                activeSelectedPersonId = currentTargetId;
                updateCardTriggerButtons();

                // Ouvrir automatiquement le panneau latéral pour la personne cible initiale (sur desktop uniquement pour ne pas masquer l'arbre sur mobile)
                var initialPerson = personMap[currentTargetId];
                if (initialPerson && window.innerWidth > 768) {
                    openSideDrawer(initialPerson);
                }

            } catch (err) {
                showError((err && err.message) ? err.message : err);
            }
        })();

        function zoomIn() {
            closeTreeActionMenu();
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
            closeTreeActionMenu();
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
            closeTreeActionMenu();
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

        function openExportModal() {
            var m = document.getElementById('modal-export-gedcom');
            if (m) m.style.display = 'flex';
        }

        function closeExportModal() {
            var m = document.getElementById('modal-export-gedcom');
            if (m) m.style.display = 'none';
        }

        // ==========================================
        // GESTIONNAIRE MODALE DE FORMULAIRE (AJAX)
        // ==========================================
        var modalFormIsDirty = false;
        var activeModalKeyHandler = null;
        var lastFocusedElementBeforeModal = null;

        function getModalTitleForAction(action, label, personRaw) {
            var nomComplet = ((personRaw.prenom || '') + ' ' + (personRaw.nom || '')).trim();
            if (action === 'modifier') return 'Modifier ' + nomComplet;
            if (action === 'ajouter_photo') return 'Ajouter une photo de ' + nomComplet;
            if (action === 'ajouter_parent') return 'Ajouter un parent de ' + nomComplet;
            if (action === 'ajouter_conjoint') return 'Ajouter un conjoint de ' + nomComplet;
            if (action === 'ajouter_frere_soeur') return 'Ajouter un frère ou une sœur de ' + nomComplet;
            if (action === 'ajouter_enfant') return 'Ajouter un enfant de ' + nomComplet;
            return (label || 'Formulaire') + (nomComplet ? ' de ' + nomComplet : '');
        }

        function canCloseFormModal() {
            if (!modalFormIsDirty) return true;
            return window.confirm("Des modifications ont été apportées. Voulez-vous vraiment fermer sans enregistrer ?");
        }

        function closeFormModal(force) {
            if (!force && !canCloseFormModal()) {
                return false;
            }
            var modal = document.getElementById('tree-form-modal');
            if (modal) {
                modal.style.display = 'none';
            }
            var body = document.getElementById('tree-form-modal-body');
            if (body) {
                while (body.firstChild) {
                    body.removeChild(body.firstChild);
                }
            }
            modalFormIsDirty = false;
            if (activeModalKeyHandler) {
                document.removeEventListener('keydown', activeModalKeyHandler, true);
                activeModalKeyHandler = null;
            }
            if (lastFocusedElementBeforeModal) {
                try { lastFocusedElementBeforeModal.focus(); } catch (e) {}
                lastFocusedElementBeforeModal = null;
            }
            return true;
        }

        function openFormModal(url, title, refPersonId) {
            lastFocusedElementBeforeModal = document.activeElement;
            var modal = document.getElementById('tree-form-modal');
            var titleEl = document.getElementById('form-modal-title');
            var bodyEl = document.getElementById('tree-form-modal-body');
            if (!modal || !bodyEl) return;

            if (titleEl) titleEl.textContent = title || 'Formulaire';

            while (bodyEl.firstChild) bodyEl.removeChild(bodyEl.firstChild);
            var loader = document.createElement('div');
            loader.className = 'tree-form-modal-loading';
            loader.textContent = 'Chargement du formulaire...';
            bodyEl.appendChild(loader);

            modal.style.display = 'flex';

            if (activeModalKeyHandler) {
                document.removeEventListener('keydown', activeModalKeyHandler, true);
                activeModalKeyHandler = null;
            }

            activeModalKeyHandler = function(ev) {
                if (ev.key === 'Escape' || ev.keyCode === 27) {
                    ev.preventDefault();
                    if (ev.stopImmediatePropagation) ev.stopImmediatePropagation();
                    if (ev.stopPropagation) ev.stopPropagation();
                    closeFormModal();
                }
            };
            document.addEventListener('keydown', activeModalKeyHandler, true);

            var fetchUrl = url + (url.indexOf('?') === -1 ? '?modal=1' : '&modal=1');
            if (currentTargetId && fetchUrl.indexOf('racine=') === -1) {
                fetchUrl += '&racine=' + encodeURIComponent(currentTargetId);
            }

            fetch(fetchUrl, {
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            })
            .then(function(res) {
                if (!res.ok && res.status !== 422) {
                    throw new Error("Code HTTP " + res.status);
                }
                return res.text();
            })
            .then(function(html) {
                renderModalFragment(bodyEl, html, url);
            })
            .catch(function(err) {
                console.error("Erreur chargement formulaire modale:", err);
                while (bodyEl.firstChild) bodyEl.removeChild(bodyEl.firstChild);
                var errDiv = document.createElement('div');
                errDiv.className = 'flash-message flash-danger';
                errDiv.textContent = 'Erreur lors du chargement du formulaire.';
                bodyEl.appendChild(errDiv);
            });
        }

        function renderModalFragment(container, htmlString, fallbackActionUrl) {
            var parser = new DOMParser();
            var doc = parser.parseFromString(htmlString, 'text/html');

            while (container.firstChild) {
                container.removeChild(container.firstChild);
            }

            var alerts = doc.querySelectorAll('.flash-message, .alert');
            alerts.forEach(function(alertEl) {
                var importedAlert = document.importNode(alertEl, true);
                container.appendChild(importedAlert);
            });

            var formEl = doc.querySelector('form');
            if (formEl) {
                var importedForm = document.importNode(formEl, true);
                if (fallbackActionUrl && (!importedForm.getAttribute('action') || importedForm.getAttribute('action') === '')) {
                    importedForm.setAttribute('action', fallbackActionUrl);
                }
                container.appendChild(importedForm);
                setupModalForm(importedForm);
            } else {
                var errMsg = document.createElement('div');
                errMsg.className = 'flash-message flash-danger';
                errMsg.textContent = 'Impossible de charger le formulaire.';
                container.appendChild(errMsg);
            }
        }

        function setupModalForm(formEl) {
            modalFormIsDirty = false;

            formEl.addEventListener('input', function() {
                modalFormIsDirty = true;
            });
            formEl.addEventListener('change', function() {
                modalFormIsDirty = true;
            });

            var cancelBtn = formEl.querySelector('.btn-modal-cancel');
            if (cancelBtn) {
                cancelBtn.addEventListener('click', function(ev) {
                    ev.preventDefault();
                    closeFormModal();
                });
            }

            formEl.addEventListener('submit', function(ev) {
                ev.preventDefault();
                submitModalForm(formEl);
            });

            setTimeout(function() {
                var firstInput = formEl.querySelector('input:not([type="hidden"]), select, textarea');
                if (firstInput) {
                    try { firstInput.focus(); } catch (e) {}
                }
            }, 50);
        }

        function submitModalForm(formEl) {
            var submitBtn = formEl.querySelector('button[type="submit"], input[type="submit"]');
            if (submitBtn) {
                submitBtn.disabled = true;
            }

            var formData = new FormData(formEl);
            if (!formData.has('modal')) {
                formData.append('modal', '1');
            }

            var actionUrl = formEl.getAttribute('action') || window.location.href;

            fetch(actionUrl, {
                method: 'POST',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: formData
            })
            .then(function(res) {
                var contentType = res.headers.get('content-type') || '';
                if (contentType.indexOf('application/json') !== -1) {
                    return res.json().then(function(data) {
                        return { isJson: true, status: res.status, data: data };
                    });
                } else {
                    return res.text().then(function(html) {
                        return { isJson: false, status: res.status, html: html };
                    });
                }
            })
            .then(function(result) {
                if (result.isJson && result.data && result.data.success) {
                    modalFormIsDirty = false;
                    closeFormModal(true);
                    showTreeToast(result.data.message || 'Enregistrement réussi');

                    var targetToCenter = result.data.racine_id || result.data.ref_personne_id || currentTargetId;
                    loadTreeDataAjax(targetToCenter);
                } else if (!result.isJson) {
                    var body = document.getElementById('tree-form-modal-body');
                    if (body) {
                        renderModalFragment(body, result.html, actionUrl);
                    }
                } else {
                    alert(result.data.message || 'Une erreur est survenue lors de l\'enregistrement.');
                    if (submitBtn) submitBtn.disabled = false;
                }
            })
            .catch(function(err) {
                console.error("Erreur soumission formulaire:", err);
                alert("Erreur de communication avec le serveur.");
                if (submitBtn) submitBtn.disabled = false;
            });
        }

        function showTreeToast(msg) {
            var toast = document.getElementById('tree-toast');
            if (!toast) return;
            toast.textContent = msg;
            toast.classList.add('show');
            setTimeout(function() {
                toast.classList.remove('show');
            }, 3500);
        }

        // Événements boutons de fermeture de la modale
        var btnCloseModal = document.getElementById('btn-close-form-modal');
        if (btnCloseModal) {
            btnCloseModal.addEventListener('click', function(ev) {
                ev.stopPropagation();
                closeFormModal();
            });
        }

        var modalBackdrop = document.getElementById('tree-form-modal-backdrop');
        if (modalBackdrop) {
            modalBackdrop.addEventListener('click', function(ev) {
                ev.stopPropagation();
                closeFormModal();
            });
        }
