// Display-only derivatives. Never save a changed course or regenerate artwork.
export function prepareComicImages(source) {
  if (typeof source !== 'string' || !/data-comic-course=["']v3["']/.test(source) ||
      !/id=["']comic-(?:presentation-v3|reader-v4)["']/.test(source)) return source;
  // Scripts and inert examples may contain image-looking strings, not images.
  return source.split(/(<(?:script|style|textarea|pre|code|template)\b[^>]*>[\s\S]*?<\/(?:script|style|textarea|pre|code|template)\s*>)/gi)
    .map((part, index) => index % 2 ? part : part.replace(/<img\b[^>]*>/gi, tag => {
      const attribute = /\bsrc=(["'])([^"']+)\1/i.exec(tag);
      if (!attribute) return tag;
      const url = attribute[2];
      const match = /^(https:\/\/[^/]+)?(\/api\/projects\/[A-Za-z0-9_-]+\/assets\/(?:ai_img|leonardo|gemini)_[a-f0-9]{8,32}\.(?:png|jpe?g|webp))$/i.exec(url);
      if (!match) return tag;
      return tag.replace(attribute[0], 'src=' + attribute[1] + url + '?astryx_image=v1' + attribute[1]);
    })).join('');
}
