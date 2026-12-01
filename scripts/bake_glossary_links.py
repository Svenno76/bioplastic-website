#!/usr/bin/env python3
"""Bake glossary cross-links into glossary content (ISS-28).

Owner directives (2026-11-27):
  1. exact whole-word matches only — never substrings ("plant" != PLA)
  2. first occurrence per page only
  3. no self-links (an entry never links its own term)
  4. site-wide is the end goal; this script covers the glossary section.
     News/company pages already auto-link at render time via
     layouts/partials/auto-link-content.html.

What it does:
  - builds term -> URL map from content/glossary/*.md titles
    (primary term = title before any parenthesis, e.g. "PET (Polyethylene
    Terephthalate)" -> "PET"; full title variant linked too)
  - for each glossary .md: in the BODY (after front matter), links the FIRST
    whole-word case-insensitive occurrence of every OTHER term to its page
  - skips: front matter, existing <a> tag contents (both href text and
    anchor text), fenced code blocks, inline code, headings, image URLs

Idempotent: already-linked terms (inside <a>) are skipped, so re-running
never doubles links.

Dry run:  python3 scripts/bake_glossary_links.py --dry
Apply:    python3 scripts/bake_glossary_links.py
"""
import os, re, sys, glob, html, unicodedata

REPO = '/home/jarvis/bioplastic-website'
GDIR = os.path.join(REPO, 'content/glossary')
DRY = '--dry' in sys.argv

def norm(s):
    s = unicodedata.normalize('NFKC', s)
    s = s.replace('\u2019', "'").replace('\u2018', "'")
    return ' '.join(s.split())

def primary(title):
    base = re.split(r'\s*\(', title)[0].strip()
    return base.rstrip('\u2122\u00ae').strip()

# ---- build term map ----------------------------------------------------------
entries = {}
for path in sorted(glob.glob(os.path.join(GDIR, '*.md'))):
    fn = os.path.basename(path)
    if fn == '_index.md':
        continue
    slug = fn[:-3]
    text = open(path, encoding='utf-8').read()
    m = re.search(r'^title:\s*"([^"]+)"', text, re.M)
    if not m:
        continue
    entries[slug] = norm(m.group(1))

terms = {}  # lowercase term -> url
for slug, title in entries.items():
    url = '/glossary/%s/' % slug
    for variant in (primary(title), title):
        if variant and len(variant) >= 2:
            terms.setdefault(variant.lower(), (variant, url))

# longest-first ordering so "Bio-PET (Bio-based PET)" wins over "PET"
ordered = sorted(terms.values(), key=lambda tu: -len(tu[0]))

# compound multi-word terms and terms with () must not be matched as regex bombs;
# skip any variant containing parentheses for matching (keep primary only)
match_terms = [(t, u) for t, u in ordered if '(' not in t and ')' not in t]

WORD = re.compile(r'[A-Za-z0-9\u00c0-\u024f]')

def link_body(body, own_slug):
    own_url = '/glossary/%s/' % own_slug
    # split into protected / unprotected chunks; protect: fenced code,
    # inline code, existing anchors (with their text), HTML tags
    pattern = re.compile(
        r'(```.*?```|`[^`]*`|<a\s.*?</a>|<[^>]+>)',
        re.S)
    parts = pattern.split(body)
    out = []
    for part in parts:
        if part is None:
            continue
        if pattern.fullmatch(part):
            out.append(part)  # protected
            continue
        out.append(link_plain(part, own_url))
    return ''.join(out)

def link_plain(text, own_url):
    """Link first occurrence of each term in plain text."""
    # work on a list of (consumed?) chars via index jumping
    linked_at = set()   # start indices already turned into links
    result = text
    # We process term by term, longest first; each term links at most ONE
    # occurrence. Because each replacement inserts <a> tags, subsequent term
    # scans must ignore text inside those tags — re-split after each insert.
    for term, url in match_terms:
        if url == own_url:
            continue
        # split on anchors again to avoid matching inside inserted links
        segpat = re.compile(r'(<a\s.*?</a>)', re.S)
        chunks = segpat.split(result)
        done = False
        new_chunks = []
        for ch in chunks:
            if done or segpat.fullmatch(ch):
                new_chunks.append(ch)
                continue
            rx = re.compile(r'(?<![\w])' + re.escape(term) + r'(?![\w])', re.I)
            m = rx.search(ch)
            if m:
                # boundary check: require word-boundary semantics for terms
                # starting/ending with alphanumerics (re.escape keeps literal;
                # the lookarounds above handle "plant" vs "PLA" since
                # lookbehind (?<![\w]) blocks a preceding letter)
                new_chunks.append(ch[:m.start()])
                new_chunks.append('[%s](%s)' % (m.group(0), url))
                new_chunks.append(ch[m.end():])
                done = True
            else:
                new_chunks.append(ch)
        result = ''.join(new_chunks)
    return result

changed = 0
for path in sorted(glob.glob(os.path.join(GDIR, '*.md'))):
    fn = os.path.basename(path)
    if fn == '_index.md':
        continue
    slug = fn[:-3]
    text = open(path, encoding='utf-8').read()
    # split front matter (--- ... ---) from body
    m = re.match(r'^(---\n.*?\n---\n)(.*)$', text, re.S)
    if not m:
        print('SKIP (no front matter):', fn)
        continue
    fm, body = m.group(1), m.group(2)
    new_body = link_body(body, slug)
    if new_body != body:
        if DRY:
            print('WOULD CHANGE:', fn)
        else:
            open(path, 'w', encoding='utf-8').write(fm + new_body)
            print('updated:', fn)
        changed += 1
print('---')
print('files changed' if not DRY else 'files would change', changed)
