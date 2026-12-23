// GExplore : thème clair / sombre, menus déroulants, boîtes de dialogue et alertes refermables.
// Chargé sur toutes les pages (layouts/base.html). Le thème est posé dans <head> avant l'affichage.
(function () {
    'use strict';
    var root = document.documentElement;

    function currentTheme() {
        return root.getAttribute('data-theme') === 'sombre' ? 'sombre' : 'clair';
    }
    window.gxTheme = currentTheme;

    function updateThemeButtons() {
        var label = currentTheme() === 'sombre' ? 'Passer au thème clair' : 'Passer au thème sombre';
        document.querySelectorAll('[data-gx-theme-toggle]').forEach(function (button) {
            button.setAttribute('aria-label', label);
            button.title = label;
        });
    }

    function setTheme(theme, save) {
        root.setAttribute('data-theme', theme);
        if (save) {
            try { localStorage.setItem('gx-theme', theme); } catch (e) {}
        }
        updateThemeButtons();
        // les graphiques (echarts) se redessinent avec les couleurs du thème
        document.dispatchEvent(new CustomEvent('gx-theme', { detail: theme }));
    }

    // Thème du système suivi tant qu'aucun choix n'est enregistré
    if (window.matchMedia) {
        var media = window.matchMedia('(prefers-color-scheme: dark)');
        var follow = function (event) {
            var saved = null;
            try { saved = localStorage.getItem('gx-theme'); } catch (e) {}
            if (saved !== 'clair' && saved !== 'sombre') {
                setTheme(event.matches ? 'sombre' : 'clair', false);
            }
        };
        if (media.addEventListener) {
            media.addEventListener('change', follow);
        }
    }

    function closeMenus(except) {
        document.querySelectorAll('details.gx-close-outside[open]').forEach(function (details) {
            if (details !== except && !details.contains(except)) {
                details.removeAttribute('open');
            }
        });
    }

    document.addEventListener('click', function (event) {
        var target = event.target;
        if (!(target instanceof Element)) {
            return;
        }
        if (target.closest('[data-gx-theme-toggle]')) {
            setTheme(currentTheme() === 'sombre' ? 'clair' : 'sombre', true);
        }
        // un seul menu ouvert ; un clic à côté le referme
        closeMenus(target.closest('details.gx-close-outside'));

        // <button data-gx-dialog="id"> ouvre <dialog id="id"> ; l'évènement gx-open donne le bouton
        var opener = target.closest('[data-gx-dialog]');
        if (opener) {
            var dialog = document.getElementById(opener.getAttribute('data-gx-dialog'));
            if (dialog) {
                dialog.dispatchEvent(new CustomEvent('gx-open', { detail: opener }));
                dialog.showModal();
            }
        }
        // <button data-gx-dismiss> retire l'élément [data-gx-dismissible] qui le contient
        var dismiss = target.closest('[data-gx-dismiss]');
        if (dismiss) {
            var box = dismiss.closest('[data-gx-dismissible]');
            if (box) {
                box.remove();
            }
        }
    });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            closeMenus(null);
        }
    });

    updateThemeButtons();
})();
