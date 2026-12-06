(function(root) {
    'use strict';
    var cache = new WeakMap();
    function safe(value) {
        if (typeof value !== 'string' || !value.trim()) return '';
        value = value.trim();
        if (/^data:/i.test(value)) return /^data:image\/(png|jpe?g|webp|gif|avif|svg\+xml)[;,]/i.test(value) ? value : '';
        try {
            var url = new URL(value, document.baseURI);
            return /^(https?:|file:|blob:)$/.test(url.protocol) ? value : '';
        } catch (_) { return ''; }
    }
    function source(slide) {
        if (cache.has(slide)) return cache.get(slide);
        var elements = Array.isArray(slide.elements) ? slide.elements : [];
        var linked = elements.find(function(e) { return e.type === 'image' && slide.gammaSource && e.id === slide.gammaSource.elementId; });
        var images = elements.filter(function(e) { return e.type === 'image' && safe(e.src); }).slice().sort(function(a,b) {
            return (Number(b.width)||0)*(Number(b.height)||0)-(Number(a.width)||0)*(Number(a.height)||0);
        });
        var result = safe(linked && linked.src) || safe(slide.backgroundImage) || safe(images[0] && images[0].src);
        if (!result) elements.some(function(e) {
            var questions = e.assessmentConfig && e.assessmentConfig.questions;
            if (Array.isArray(questions)) questions.some(function(q) {
                result = safe(q.media && q.media.kind === 'image' && q.media.url);
                return !!result;
            });
            if (!result && e.type === 'html' && typeof e.htmlContent === 'string') {
                // Parse only. Never insert imported HTML, scripts, frames or media players.
                var template = document.createElement('template');
                template.innerHTML = e.htmlContent;
                var img = template.content.querySelector('img[src]');
                result = safe(img && img.getAttribute('src'));
            }
            return !!result;
        });
        cache.set(slide, result);
        return result;
    }
    function create(slide) {
        var box = document.createElement('div');
        box.className = 'export-slide-thumbnail';
        box.setAttribute('aria-hidden', 'true');
        var fallback = document.createElement('span');
        fallback.className = 'export-thumbnail-fallback';
        fallback.textContent = slide.title || 'Slide';
        box.appendChild(fallback);
        var src = source(slide);
        if (src) {
            var img = document.createElement('img');
            img.alt = ''; img.loading = 'lazy'; img.decoding = 'async';
            img.addEventListener('error', function() { img.remove(); });
            img.src = src;
            box.appendChild(img);
        }
        return box;
    }
    root.ScormifySidebarThumbnails = {create:create, source:source};
})(window);
